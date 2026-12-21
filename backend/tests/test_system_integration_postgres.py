"""Phase 2: System-wide end-to-end integration verification on isolated local PostgreSQL 17.

Covers:
- Alembic migration chain 0001 -> 0013, downgrade 0013 -> 0009, re-upgrade 0009 -> 0013
- Stock ledger immutability trigger (UPDATE / DELETE blocked)
- Balance non-negativity constraints
- Workflow A: Procurement -> Inventory (multi-product PO, partial GRN w/ rejected, full GRN)
- Workflow B: Warehouse Transfers (create, submit, approve w/ no move, dispatch, partial receive w/ rejected, full receive)
- Workflow C: Sales & Fulfilment (customer, multi-product SO, approve w/ reservation, partial GI, full GI)
- Workflow D: Inventory Adjustments & Reversal (original immutable, reconciliation 0 mismatches)
- Full quantity reconciliation across ALL products & warehouses
- Reports & Analytics totals vs exact source transactions + CSV exports
- RBAC & CSRF enforcement across all 4 roles + cross-company isolation
"""

import os
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from urllib.parse import urlparse

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import get_db
from app.main import create_app
from app.models import (
    Category,
    Company,
    InventoryBalance,
    Product,
    PurchaseOrderLine,
    SalesOrderLine,
    StockLedgerEntry,
    StockTransferLine,
    Supplier,
    User,
    UserRole,
    UserWarehouseAssignment,
    Warehouse,
)

PG_URL = os.getenv("STOCKPILOT_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="STOCKPILOT_TEST_POSTGRES_URL not set")


def _assert_local(url: str) -> None:
    if (urlparse(url).hostname or "").lower() not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("Refusing non-local PostgreSQL test URL")


def _alembic_cfg(url: str) -> Config:
    base = Path(__file__).resolve().parents[1]
    cfg = Config(str(base / "alembic.ini"))
    cfg.set_main_option("script_location", str(base / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def _logout(client: TestClient, csrf: str) -> None:
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})


def test_phase2_full_system_integration_postgres():
    assert PG_URL is not None
    _assert_local(PG_URL)

    prev_db_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = PG_URL
    get_settings.cache_clear()
    cfg = _alembic_cfg(PG_URL)

    # 1. Migration chain verification: upgrade -> head, downgrade -> 0009, re-upgrade -> head
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0009_superadmin_nullable_company")
    command.upgrade(cfg, "head")

    engine = create_engine(PG_URL, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        pw = "StrongPass#123!"
        h = hash_password(pw)
        with SessionLocal() as db:
            c1 = Company(code=f"P2C1-{uuid.uuid4().hex[:4]}", name="Phase2 Co1", slug=f"p2c1-{uuid.uuid4().hex[:4]}", is_active=True)
            c2 = Company(code=f"P2C2-{uuid.uuid4().hex[:4]}", name="Phase2 Co2", slug=f"p2c2-{uuid.uuid4().hex[:4]}", is_active=True)
            db.add_all([c1, c2])
            db.flush()

            wh1 = Warehouse(company_id=c1.id, code="P2W1", name="Main WH", is_active=True)
            wh2 = Warehouse(company_id=c1.id, code="P2W2", name="East WH", is_active=True)
            wh_c2 = Warehouse(company_id=c2.id, code="C2W1", name="Other Co WH", is_active=True)
            cat1 = Category(company_id=c1.id, code="HW", name="Hardware", is_active=True)
            db.add_all([wh1, wh2, wh_c2, cat1])
            db.flush()

            p1 = Product(company_id=c1.id, category_id=cat1.id, sku="P2-BOLT", name="Hex Bolt", unit_of_measure="Piece (pcs)", is_active=True)
            p2 = Product(company_id=c1.id, category_id=cat1.id, sku="P2-NUT", name="Steel Nut", unit_of_measure="Piece (pcs)", is_active=True)
            sup1 = Supplier(company_id=c1.id, code="P2S1", name="Acme Vendor", is_active=True)
            db.add_all([p1, p2, sup1])
            db.flush()

            sa = User(company_id=None, full_name="SA", email=f"p2.sa.{uuid.uuid4().hex[:5]}@test.com", password_hash=h, role=UserRole.SUPERADMIN.value, is_active=True)
            ca = User(company_id=c1.id, full_name="CA", email=f"p2.ca.{uuid.uuid4().hex[:5]}@test.com", password_hash=h, role=UserRole.COMPANY_ADMIN.value, is_active=True)
            mgr1 = User(company_id=c1.id, full_name="MGR1", email=f"p2.m1.{uuid.uuid4().hex[:5]}@test.com", password_hash=h, role=UserRole.WAREHOUSE_MANAGER.value, is_active=True)
            st2 = User(company_id=c1.id, full_name="ST2", email=f"p2.s2.{uuid.uuid4().hex[:5]}@test.com", password_hash=h, role=UserRole.WAREHOUSE_STAFF.value, is_active=True)
            db.add_all([sa, ca, mgr1, st2])
            db.flush()

            db.add_all([
                UserWarehouseAssignment(user_id=mgr1.id, warehouse_id=wh1.id),
                UserWarehouseAssignment(user_id=st2.id, warehouse_id=wh2.id),
            ])
            db.commit()

            ids = {
                "c1": c1.id, "c2": c2.id,
                "wh1": wh1.id, "wh2": wh2.id, "wh_c2": wh_c2.id,
                "p1": p1.id, "p2": p2.id, "sup1": sup1.id,
                "sa_email": sa.email, "ca_email": ca.email,
                "mgr1_email": mgr1.email, "st2_email": st2.email,
            }

        app = create_app()

        def _override_db():
            s = SessionLocal()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _override_db
        client = TestClient(app)
        today = datetime.now(timezone.utc).date()

        # Verify unauthenticated 401
        assert client.get("/api/v1/inventory").status_code == 401
        assert client.get("/api/v1/reports/overview").status_code == 401

        csrf_ca = _login(client, ids["ca_email"], pw)

        # Verify CSRF required on mutating endpoints
        assert client.post(
            "/api/v1/inventory/opening-stock",
            json={"warehouse_id": str(ids["wh1"]), "product_id": str(ids["p1"]), "quantity": "10", "transaction_date": datetime.now(timezone.utc).isoformat()},
        ).status_code == 403

        # ------------------------------------------------------------------
        # WORKFLOW A: Procurement -> Inventory
        # ------------------------------------------------------------------
        po_r = client.post(
            "/api/v1/purchase-orders",
            json={
                "supplier_id": str(ids["sup1"]),
                "warehouse_id": str(ids["wh1"]),
                "po_date": str(today),
                "currency_code": "INR",
                "lines": [
                    {"product_id": str(ids["p1"]), "ordered_qty": "20", "unit_price": "100"},
                    {"product_id": str(ids["p2"]), "ordered_qty": "10", "unit_price": "50"},
                ],
            },
            headers={"X-CSRF-Token": csrf_ca},
        )
        assert po_r.status_code == 201, po_r.text
        po = po_r.json()
        po_id = po["id"]
        pol_by_prod = {ln.get("product_id") or ln["product"]["id"]: ln["id"] for ln in po["lines"]}

        assert client.post(f"/api/v1/purchase-orders/{po_id}/submit", headers={"X-CSRF-Token": csrf_ca}).status_code == 200
        assert client.post(f"/api/v1/purchase-orders/{po_id}/approve", json={}, headers={"X-CSRF-Token": csrf_ca}).status_code == 200

        # Incoming increased (20, 10), On-Hand STILL 0!
        with SessionLocal() as db:
            b1 = db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh1"], InventoryBalance.product_id == ids["p1"]))
            b2 = db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh1"], InventoryBalance.product_id == ids["p2"]))
            assert b1.on_hand_qty == Decimal("0.0000") and b1.incoming_qty == Decimal("20.0000")
            assert b2.on_hand_qty == Decimal("0.0000") and b2.incoming_qty == Decimal("10.0000")

        # Partial GRN: p1 = 12 accepted + 2 rejected; p2 = 10 accepted
        gr1 = client.post(
            f"/api/v1/purchase-orders/{po_id}/receipts",
            json={
                "lines": [
                    {"purchase_order_line_id": pol_by_prod[str(ids["p1"])], "accepted_qty": "12", "rejected_qty": "2", "rejection_reason": "Damaged"},
                    {"purchase_order_line_id": pol_by_prod[str(ids["p2"])], "accepted_qty": "10", "rejected_qty": "0"},
                ],
            },
            headers={"X-CSRF-Token": csrf_ca, "Idempotency-Key": str(uuid.uuid4())},
        )
        assert gr1.status_code == 201, gr1.text
        with SessionLocal() as db:
            b1 = db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh1"], InventoryBalance.product_id == ids["p1"]))
            b2 = db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh1"], InventoryBalance.product_id == ids["p2"]))
            # Rejected 2 MUST NOT increase on-hand; incoming drops by accepted + rejected (20 - 12 - 2 = 6)!
            assert b1.on_hand_qty == Decimal("12.0000") and b1.incoming_qty == Decimal("6.0000")
            assert b2.on_hand_qty == Decimal("10.0000") and b2.incoming_qty == Decimal("0.0000")

        # Complete remaining GRN for p1 (6 accepted) -> FULLY_RECEIVED
        gr2 = client.post(
            f"/api/v1/purchase-orders/{po_id}/receipts",
            json={"lines": [{"purchase_order_line_id": pol_by_prod[str(ids["p1"])], "accepted_qty": "6", "rejected_qty": "0"}]},
            headers={"X-CSRF-Token": csrf_ca},
        )
        assert gr2.status_code == 201, gr2.text
        assert client.get(f"/api/v1/purchase-orders/{po_id}").json()["status"] == "FULLY_RECEIVED"

        # ------------------------------------------------------------------
        # WORKFLOW B: Warehouse Transfers (WH1 -> WH2)
        # ------------------------------------------------------------------
        tr_r = client.post(
            "/api/v1/stock-transfers",
            json={
                "source_warehouse_id": str(ids["wh1"]),
                "destination_warehouse_id": str(ids["wh2"]),
                "transfer_date": str(today),
                "lines": [{"product_id": str(ids["p1"]), "requested_qty": "8"}],
            },
            headers={"X-CSRF-Token": csrf_ca},
        )
        assert tr_r.status_code == 201, tr_r.text
        tr = tr_r.json()
        tr_id = tr["id"]
        trl_id = tr["lines"][0]["id"]

        assert client.post(f"/api/v1/stock-transfers/{tr_id}/submit", headers={"X-CSRF-Token": csrf_ca}).status_code == 200
        assert client.post(f"/api/v1/stock-transfers/{tr_id}/approve", json={}, headers={"X-CSRF-Token": csrf_ca}).status_code == 200

        # Approval MUST NOT change balances
        with SessionLocal() as db:
            b1 = db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh1"], InventoryBalance.product_id == ids["p1"]))
            assert b1.on_hand_qty == Decimal("18.0000")
            assert db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh2"], InventoryBalance.product_id == ids["p1"])) is None
        _logout(client, csrf_ca)

        # Dispatch by WH1 Manager
        csrf_m1 = _login(client, ids["mgr1_email"], pw)
        # Staff/Manager from WH1 cannot receive at WH2
        d_r = client.post(
            f"/api/v1/stock-transfers/{tr_id}/dispatch",
            json={"lines": [{"transfer_line_id": trl_id, "dispatched_qty": "8"}]},
            headers={"X-CSRF-Token": csrf_m1},
        )
        assert d_r.status_code == 201, d_r.text
        assert client.post(
            f"/api/v1/stock-transfers/{tr_id}/receipts",
            json={"lines": [{"transfer_line_id": trl_id, "accepted_qty": "3", "rejected_qty": "0"}]},
            headers={"X-CSRF-Token": csrf_m1},
        ).status_code == 403
        _logout(client, csrf_m1)

        # WH2 Staff partially receives: 3 accepted, 1 rejected -> 4 in transit
        csrf_s2 = _login(client, ids["st2_email"], pw)
        rec1 = client.post(
            f"/api/v1/stock-transfers/{tr_id}/receipts",
            json={"lines": [{"transfer_line_id": trl_id, "accepted_qty": "3", "rejected_qty": "1", "rejection_reason": "Bent"}]},
            headers={"X-CSRF-Token": csrf_s2},
        )
        assert rec1.status_code == 201, rec1.text
        with SessionLocal() as db:
            b1 = db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh1"], InventoryBalance.product_id == ids["p1"]))
            b2 = db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh2"], InventoryBalance.product_id == ids["p1"]))
            assert b1.on_hand_qty == Decimal("10.0000")
            assert b2.on_hand_qty == Decimal("3.0000")

        # Complete remaining 4 accepted -> FULLY_RECEIVED
        rec2 = client.post(
            f"/api/v1/stock-transfers/{tr_id}/receipts",
            json={"lines": [{"transfer_line_id": trl_id, "accepted_qty": "4", "rejected_qty": "0"}]},
            headers={"X-CSRF-Token": csrf_s2},
        )
        assert rec2.status_code == 201, rec2.text
        _logout(client, csrf_s2)

        csrf_ca = _login(client, ids["ca_email"], pw)
        assert client.get(f"/api/v1/stock-transfers/{tr_id}").json()["status"] == "FULLY_RECEIVED"

        # ------------------------------------------------------------------
        # WORKFLOW C: Sales & Fulfilment (Customer -> SO -> Reserve -> GI)
        # ------------------------------------------------------------------
        cust_r = client.post(
            "/api/v1/customers",
            json={"code": "P2CU1", "name": "Beta Buyer", "is_active": True},
            headers={"X-CSRF-Token": csrf_ca},
        )
        assert cust_r.status_code == 201, cust_r.text
        cust_id = cust_r.json()["id"]

        so_r = client.post(
            "/api/v1/sales-orders",
            json={
                "customer_id": cust_id,
                "warehouse_id": str(ids["wh1"]),
                "order_date": str(today),
                "currency_code": "INR",
                "lines": [
                    {"product_id": str(ids["p1"]), "ordered_qty": "5", "unit_price": "150"},
                    {"product_id": str(ids["p2"]), "ordered_qty": "4", "unit_price": "80"},
                ],
            },
            headers={"X-CSRF-Token": csrf_ca},
        )
        assert so_r.status_code == 201, so_r.text
        so = so_r.json()
        so_id = so["id"]
        sol_by_prod = {ln.get("product_id") or ln["product"]["id"]: ln["id"] for ln in so["lines"]}

        assert client.post(f"/api/v1/sales-orders/{so_id}/submit", headers={"X-CSRF-Token": csrf_ca}).status_code == 200
        assert client.post(f"/api/v1/sales-orders/{so_id}/approve", json={}, headers={"X-CSRF-Token": csrf_ca}).status_code == 200

        # Reserved increased (5, 4), On-Hand STILL unchanged (10, 10)
        with SessionLocal() as db:
            b1 = db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh1"], InventoryBalance.product_id == ids["p1"]))
            b2 = db.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == ids["wh1"], InventoryBalance.product_id == ids["p2"]))
            assert b1.on_hand_qty == Decimal("10.0000") and b1.reserved_qty == Decimal("5.0000")
            assert b2.on_hand_qty == Decimal("10.0000") and b2.reserved_qty == Decimal("4.0000")

        # Partial GI: p1 = 2, p2 = 4
        gi1 = client.post(
            f"/api/v1/sales-orders/{so_id}/goods-issues",
            json={
                "lines": [
                    {"sales_order_line_id": sol_by_prod[str(ids["p1"])], "issued_qty": "2"},
                    {"sales_order_line_id": sol_by_prod[str(ids["p2"])], "issued_qty": "4"},
                ],
            },
            headers={"X-CSRF-Token": csrf_ca},
        )
        assert gi1.status_code == 201, gi1.text

        # Complete GI: p1 = 3 -> FULLY_FULFILLED
        gi2 = client.post(
            f"/api/v1/sales-orders/{so_id}/goods-issues",
            json={"lines": [{"sales_order_line_id": sol_by_prod[str(ids["p1"])], "issued_qty": "3"}]},
            headers={"X-CSRF-Token": csrf_ca},
        )
        assert gi2.status_code == 201, gi2.text
        assert client.get(f"/api/v1/sales-orders/{so_id}").json()["status"] == "FULLY_FULFILLED"

        # ------------------------------------------------------------------
        # WORKFLOW D: Inventory Adjustment & Reversal + Immutability Trigger
        # ------------------------------------------------------------------
        adj = client.post(
            "/api/v1/inventory/adjustments",
            json={
                "warehouse_id": str(ids["wh1"]),
                "product_id": str(ids["p2"]),
                "adjustment_type": "INCREASE",
                "quantity": "3",
                "reason_code": "CYCLE_COUNT",
                "transaction_date": datetime.now(timezone.utc).isoformat(),
            },
            headers={"X-CSRF-Token": csrf_ca},
        )
        assert adj.status_code == 201, adj.text
        ledger_id = adj.json()["ledger_entry"]["id"]

        rev = client.post(
            f"/api/v1/inventory/adjustments/{ledger_id}/reverse",
            json={"remarks": "Mistaken count"},
            headers={"X-CSRF-Token": csrf_ca},
        )
        assert rev.status_code == 201, rev.text

        # Verify immutable stock_ledger trigger rejects UPDATE & DELETE on PostgreSQL
        with SessionLocal() as db:
            with pytest.raises(DBAPIError):
                db.execute(text("UPDATE stock_ledger SET quantity_delta = 999 WHERE id = :id"), {"id": ledger_id})
                db.commit()
            db.rollback()
            with pytest.raises(DBAPIError):
                db.execute(text("DELETE FROM stock_ledger WHERE id = :id"), {"id": ledger_id})
                db.commit()
            db.rollback()

            # Verify non-negative constraint on inventory_balances
            with pytest.raises(IntegrityError):
                db.execute(text("UPDATE inventory_balances SET on_hand_qty = -1 WHERE warehouse_id = :w AND product_id = :p"), {"w": ids["wh1"], "p": ids["p1"]})
                db.commit()
            db.rollback()

        # ------------------------------------------------------------------
        # END-TO-END QUANTITY RECONCILIATION
        # ------------------------------------------------------------------
        assert client.get("/api/v1/inventory/reconciliation").json()["mismatched_count"] == 0
        assert client.get("/api/v1/purchase-orders/reconciliation").json()["mismatched_count"] == 0
        assert client.get("/api/v1/sales-orders/reconciliation").json()["mismatched_count"] == 0

        # Expected final balances:
        # WH1/p1: +12 +6 (PO) -8 (transfer out) -2 -3 (GI) = 5
        # WH2/p1: +3 +4 (transfer in) = 7
        # WH1/p2: +10 (PO) -4 (GI) +3 (adj) -3 (rev) = 6
        # Total across company = 5 + 7 + 6 = 18
        with SessionLocal() as db:
            bals = db.scalars(select(InventoryBalance).where(InventoryBalance.company_id == ids["c1"])).all()
            for b in bals:
                assert b.on_hand_qty >= 0 and b.reserved_qty >= 0 and b.incoming_qty >= 0
                assert b.available_qty == b.on_hand_qty - b.reserved_qty
            tr_lines = db.scalars(select(StockTransferLine).where(StockTransferLine.company_id == ids["c1"])).all()
            for tl in tr_lines:
                assert (tl.dispatched_qty - tl.received_accepted_qty - tl.received_rejected_qty) == Decimal("0.0000")

        # ------------------------------------------------------------------
        # REPORTS VERIFICATION AGAINST ACTUAL WORKFLOW TRANSACTIONS
        # ------------------------------------------------------------------
        inv_rep = client.get("/api/v1/reports/inventory/summary").json()
        assert inv_rep["total_active_products"] == 2
        assert inv_rep["total_on_hand_qty"] == "18.0000"
        assert inv_rep["total_reserved_qty"] == "0.0000"
        assert inv_rep["total_incoming_qty"] == "0.0000"
        assert inv_rep["valuation_available"] is False

        pur_rep = client.get("/api/v1/reports/purchases/summary").json()
        assert pur_rep["fully_received_orders"] == 1
        assert pur_rep["total_received_accepted_qty"] == "28.0000"
        assert pur_rep["total_rejected_qty"] == "2.0000"
        assert pur_rep["outstanding_qty"] == "0.0000"

        sal_rep = client.get("/api/v1/reports/sales/summary").json()
        assert sal_rep["fully_fulfilled_orders"] == 1
        assert sal_rep["total_fulfilled_qty"] == "9.0000"
        assert sal_rep["outstanding_fulfilment_qty"] == "0.0000"

        tr_rep = client.get("/api/v1/reports/transfers/summary").json()
        assert tr_rep["fully_received_transfers"] == 1
        assert tr_rep["total_dispatched_qty"] == "8.0000"
        assert tr_rep["total_accepted_received_qty"] == "7.0000"
        assert tr_rep["total_rejected_qty"] == "1.0000"
        assert tr_rep["outstanding_in_transit_qty"] == "0.0000"

        # CSV export check
        csv_r = client.get("/api/v1/reports/inventory/current-stock", params={"export": "csv"})
        assert csv_r.status_code == 200 and "P2-BOLT" in csv_r.text and "5.0000" in csv_r.text

        # Cross-company isolation check
        assert client.get("/api/v1/reports/inventory/summary", params={"company_id": str(ids["c2"])}).json()["total_on_hand_qty"] == "18.0000"
        _logout(client, csrf_ca)

        # Warehouse Staff scoped strictly to WH2
        csrf_s2 = _login(client, ids["st2_email"], pw)
        assert client.get("/api/v1/reports/inventory/summary", params={"warehouse_id": str(ids["wh1"])}).status_code == 403
        assert client.get("/api/v1/reports/inventory/summary").json()["total_on_hand_qty"] == "7.0000"
        assert client.post("/api/v1/inventory/adjustments", json={}, headers={"X-CSRF-Token": csrf_s2}).status_code == 403
        _logout(client, csrf_s2)

        # Super Admin sees platform-wide
        csrf_sa = _login(client, ids["sa_email"], pw)
        assert client.get("/api/v1/reports/inventory/summary", params={"company_id": str(ids["c1"])}).json()["total_on_hand_qty"] == "18.0000"
        assert client.get("/api/v1/reports/inventory/summary", params={"company_id": str(ids["c2"])}).json()["total_on_hand_qty"] == "0.0000"
        _logout(client, csrf_sa)
    finally:
        engine.dispose()
        if prev_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prev_db_url
        get_settings.cache_clear()
