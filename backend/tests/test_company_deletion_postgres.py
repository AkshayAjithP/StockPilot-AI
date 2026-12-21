"""PostgreSQL 17 integration test for permanent company deletion with full cascade."""

import os
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlparse

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import sessionmaker

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import get_db
from app.main import create_app
from app.models import (
    Category,
    Company,
    CompanyDeletionAudit,
    Customer,
    InventoryBalance,
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    SalesOrder,
    SalesOrderLine,
    StockAdjustment,
    StockAdjustmentLine,
    StockLedgerEntry,
    StockTransfer,
    StockTransferLine,
    Supplier,
    User,
    UserRole,
    UserSession,
    UserWarehouseAssignment,
    Warehouse,
)

PG_URL = os.getenv("STOCKPILOT_TEST_POSTGRES_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="STOCKPILOT_TEST_POSTGRES_URL not set")


def _assert_local(url: str) -> None:
    if (urlparse(url).hostname or "").lower() not in {"127.0.0.1", "localhost", "::1"}:
        raise RuntimeError("Refusing non-local PostgreSQL URL")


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


def test_company_deletion_cascade_ledger_guard_and_rollback_postgres():
    assert PG_URL is not None
    _assert_local(PG_URL)

    prev_db_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = PG_URL
    get_settings.cache_clear()
    cfg = _alembic_cfg(PG_URL)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0013_create_stock_transfers")
    command.upgrade(cfg, "head")

    engine = create_engine(PG_URL, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        pw = "StrongPass#123!"
        h = hash_password(pw)
        today = datetime.now(timezone.utc).date()
        now_dt = datetime.now(timezone.utc)

        with SessionLocal() as db:
            c1 = Company(code=f"PGDC1-{uuid.uuid4().hex[:4]}", name="PG Delete Corp", slug=f"pgdc1-{uuid.uuid4().hex[:4]}", is_active=True)
            c2 = Company(code=f"PGKC2-{uuid.uuid4().hex[:4]}", name="PG Keep Corp", slug=f"pgkc2-{uuid.uuid4().hex[:4]}", is_active=True)
            db.add_all([c1, c2])
            db.flush()

            wh1 = Warehouse(company_id=c1.id, code="W1", name="WH1", is_active=True)
            wh2 = Warehouse(company_id=c1.id, code="W2", name="WH2", is_active=True)
            wh_keep = Warehouse(company_id=c2.id, code="WK", name="KeepWH", is_active=True)
            cat1 = Category(company_id=c1.id, code="C1", name="Cat1", is_active=True)
            cat2 = Category(company_id=c2.id, code="C2", name="Cat2", is_active=True)
            db.add_all([wh1, wh2, wh_keep, cat1, cat2])
            db.flush()

            p1 = Product(company_id=c1.id, category_id=cat1.id, sku="PGD-1", name="Item 1", unit_of_measure="Piece (pcs)", is_active=True)
            p_keep = Product(company_id=c2.id, category_id=cat2.id, sku="PGK-1", name="Keep Item", unit_of_measure="Piece (pcs)", is_active=True)
            sup1 = Supplier(company_id=c1.id, code="S1", name="Sup 1", is_active=True)
            cust1 = Customer(company_id=c1.id, code="CU1", name="Cust 1", is_active=True)
            db.add_all([p1, p_keep, sup1, cust1])
            db.flush()

            sa = User(company_id=None, full_name="SA", email=f"pgd.sa.{uuid.uuid4().hex[:5]}@test.com", password_hash=h, role=UserRole.SUPERADMIN.value, is_active=True)
            ca1 = User(company_id=c1.id, full_name="CA1", email=f"pgd.ca1.{uuid.uuid4().hex[:5]}@test.com", password_hash=h, role=UserRole.COMPANY_ADMIN.value, is_active=True)
            ca2 = User(company_id=c2.id, full_name="CA2", email=f"pgd.ca2.{uuid.uuid4().hex[:5]}@test.com", password_hash=h, role=UserRole.COMPANY_ADMIN.value, is_active=True)
            db.add_all([sa, ca1, ca2])
            db.flush()

            db.add(UserWarehouseAssignment(user_id=ca1.id, warehouse_id=wh1.id))
            db.add(InventoryBalance(company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id, on_hand_qty=Decimal("10.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000")))
            db.add(InventoryBalance(company_id=c2.id, warehouse_id=wh_keep.id, product_id=p_keep.id, on_hand_qty=Decimal("50.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000")))

            # Reversal chain in stock_ledger (tests leaf-first deletion without UPDATE)
            l1 = StockLedgerEntry(company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id, movement_type="OPENING_STOCK", quantity_delta=Decimal("10.0000"), previous_on_hand=Decimal("0.0000"), new_on_hand=Decimal("10.0000"), previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"), reference_type="opening_stock", created_by_id=ca1.id, transaction_date=now_dt)
            db.add(l1)
            db.flush()
            l2 = StockLedgerEntry(company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id, movement_type="ADJUSTMENT_REVERSAL", quantity_delta=Decimal("-5.0000"), previous_on_hand=Decimal("10.0000"), new_on_hand=Decimal("5.0000"), previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"), reference_type="stock_adjustment", reversed_entry_id=l1.id, created_by_id=ca1.id, transaction_date=now_dt)
            db.add(l2)
            l_keep = StockLedgerEntry(company_id=c2.id, warehouse_id=wh_keep.id, product_id=p_keep.id, movement_type="OPENING_STOCK", quantity_delta=Decimal("50.0000"), previous_on_hand=Decimal("0.0000"), new_on_hand=Decimal("50.0000"), previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"), reference_type="opening_stock", created_by_id=ca2.id, transaction_date=now_dt)
            db.add(l_keep)

            po = PurchaseOrder(company_id=c1.id, supplier_id=sup1.id, warehouse_id=wh1.id, po_number="PO-000001", po_date=today, currency_code="INR", status="DRAFT", created_by_id=ca1.id)
            so = SalesOrder(company_id=c1.id, customer_id=cust1.id, warehouse_id=wh1.id, so_number="SO-000001", order_date=today, currency_code="INR", status="DRAFT", created_by_id=ca1.id)
            tr = StockTransfer(company_id=c1.id, source_warehouse_id=wh1.id, destination_warehouse_id=wh2.id, transfer_number="TR-000001", transfer_date=today, status="DRAFT", created_by_id=ca1.id)
            db.add_all([po, so, tr])
            db.flush()

            db.add_all([
                PurchaseOrderLine(company_id=c1.id, purchase_order_id=po.id, product_id=p1.id, line_number=1, uom="Piece (pcs)", ordered_qty=Decimal("5.0000"), unit_price=Decimal("10.000000")),
                SalesOrderLine(company_id=c1.id, sales_order_id=so.id, product_id=p1.id, line_number=1, uom="Piece (pcs)", ordered_qty=Decimal("2.0000"), unit_price=Decimal("20.000000")),
                StockTransferLine(company_id=c1.id, transfer_id=tr.id, product_id=p1.id, line_number=1, uom="Piece (pcs)", requested_qty=Decimal("3.0000")),
            ])
            db.commit()

            # Verify normal UPDATE & DELETE on stock_ledger STILL BLOCKED by trigger!
            with pytest.raises(DBAPIError):
                db.execute(text("DELETE FROM stock_ledger WHERE id = :id"), {"id": l1.id})
                db.commit()
            db.rollback()
            with pytest.raises(DBAPIError):
                db.execute(text("UPDATE stock_ledger SET quantity_delta = 999 WHERE id = :id"), {"id": l1.id})
                db.commit()
            db.rollback()

            ids = {"c1": c1.id, "c1_name": c1.name, "c2": c2.id, "sa_id": sa.id, "sa_email": sa.email, "ca1_id": ca1.id, "ca2_id": ca2.id, "l_keep_id": l_keep.id}

        app = create_app()

        def _override_db():
            s = SessionLocal()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _override_db
        client = TestClient(app)
        csrf_sa = _login(client, ids["sa_email"], pw)

        # Simulate midpoint failure -> verify full rollback on PostgreSQL
        with patch("app.services.company_service._delete_self_referential_by_company", side_effect=RuntimeError("boom")):
            fail_r = client.request("DELETE", f"/api/v1/companies/{ids['c1']}", json={"confirmation_name": ids["c1_name"]}, headers={"X-CSRF-Token": csrf_sa})
        assert fail_r.status_code == 409
        with SessionLocal() as db:
            assert db.get(Company, ids["c1"]) is not None
            assert len(db.scalars(select(StockLedgerEntry).where(StockLedgerEntry.company_id == ids["c1"])).all()) == 2

        # Real cascading deletion on PostgreSQL
        ok_r = client.request("DELETE", f"/api/v1/companies/{ids['c1']}", json={"confirmation_name": ids["c1_name"]}, headers={"X-CSRF-Token": csrf_sa})
        assert ok_r.status_code == 200, ok_r.text
        data = ok_r.json()
        assert data["result"] == "SUCCESS"
        assert data["deleted_counts"]["stock_ledger"] == 2
        assert data["deleted_counts"]["purchase_orders"] == 1
        assert data["deleted_counts"]["sales_orders"] == 1
        assert data["deleted_counts"]["stock_transfers"] == 1
        assert data["deleted_counts"]["users"] == 1
        assert data["deleted_counts"]["companies"] == 1

        # Verify C1 completely purged, C2 + SA + keep ledger + audit survive!
        with SessionLocal() as db:
            assert db.get(Company, ids["c1"]) is None
            assert db.get(Company, ids["c2"]) is not None
            assert db.get(User, ids["sa_id"]) is not None
            assert db.get(User, ids["ca2_id"]) is not None
            assert db.get(User, ids["ca1_id"]) is None
            assert db.get(StockLedgerEntry, ids["l_keep_id"]) is not None
            assert db.scalars(select(CompanyDeletionAudit).where(CompanyDeletionAudit.deleted_company_id == ids["c1"], CompanyDeletionAudit.result == "SUCCESS")).first() is not None

            # Verify ledger immutability trigger is STILL enforced normally after deletion!
            with pytest.raises(DBAPIError):
                db.execute(text("DELETE FROM stock_ledger WHERE id = :id"), {"id": ids["l_keep_id"]})
                db.commit()
            db.rollback()
    finally:
        engine.dispose()
        if prev_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prev_db_url
        get_settings.cache_clear()


def test_company_deletion_at_0013_rolls_back_and_succeeds_after_0014_upgrade(capsys):
    """Regression test for the exact production/Neon failure:
    at migration 0013, `company_deletion_audits` does not exist and
    `prevent_stock_ledger_mutation()` blocks ALL deletes without the
    transaction-local company-deletion guard added in 0014.
    """
    assert PG_URL is not None
    _assert_local(PG_URL)

    prev_db_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = PG_URL
    get_settings.cache_clear()
    cfg = _alembic_cfg(PG_URL)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0013_create_stock_transfers")

    engine = create_engine(PG_URL, pool_pre_ping=True)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        pw = "StrongPass#123!"
        h = hash_password(pw)
        now_dt = datetime.now(timezone.utc)
        with SessionLocal() as db:
            c = Company(code=f"R013-{uuid.uuid4().hex[:4]}", name="Pre0014 Corp", slug=f"r013-{uuid.uuid4().hex[:4]}", is_active=True)
            db.add(c)
            db.flush()
            wh = Warehouse(company_id=c.id, code="RW1", name="R WH", is_active=True)
            cat = Category(company_id=c.id, code="RC1", name="R Cat", is_active=True)
            db.add_all([wh, cat])
            db.flush()
            p = Product(company_id=c.id, category_id=cat.id, sku="R-SKU", name="R Item", unit_of_measure="Piece (pcs)", is_active=True)
            sa = User(company_id=None, full_name="SA", email=f"r013.sa.{uuid.uuid4().hex[:5]}@test.com", password_hash=h, role=UserRole.SUPERADMIN.value, is_active=True)
            ca = User(company_id=c.id, full_name="CA", email=f"r013.ca.{uuid.uuid4().hex[:5]}@test.com", password_hash=h, role=UserRole.COMPANY_ADMIN.value, is_active=True)
            db.add_all([p, sa, ca])
            db.flush()
            db.add(StockLedgerEntry(company_id=c.id, warehouse_id=wh.id, product_id=p.id, movement_type="OPENING_STOCK", quantity_delta=Decimal("5.0000"), previous_on_hand=Decimal("0.0000"), new_on_hand=Decimal("5.0000"), previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"), reference_type="opening_stock", created_by_id=ca.id, transaction_date=now_dt))
            db.commit()
            ids = {"c": c.id, "c_name": c.name, "sa_email": sa.email}

        app = create_app()

        def _override_db():
            s = SessionLocal()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _override_db
        client = TestClient(app)
        csrf_sa = _login(client, ids["sa_email"], pw)

        # At 0013: returns safe 409, logs sqlstate=P0001, and rolls back completely
        import logging
        svc_logger = logging.getLogger("app.services.company_service")
        svc_logger.disabled = False
        r_fail = client.request("DELETE", f"/api/v1/companies/{ids['c']}", json={"confirmation_name": ids["c_name"]}, headers={"X-CSRF-Token": csrf_sa})
        assert r_fail.status_code == 409
        captured = capsys.readouterr()
        assert "sqlstate=P0001" in captured.err
        assert "company_deletion_audits" in captured.err
        with SessionLocal() as db:
            assert db.get(Company, ids["c"]) is not None
            assert len(db.scalars(select(StockLedgerEntry).where(StockLedgerEntry.company_id == ids["c"])).all()) == 1

        # Upgrade to 0014 -> same DELETE now succeeds completely!
        command.upgrade(cfg, "head")
        r_ok = client.request("DELETE", f"/api/v1/companies/{ids['c']}", json={"confirmation_name": ids["c_name"]}, headers={"X-CSRF-Token": csrf_sa})
        assert r_ok.status_code == 200, r_ok.text
        with SessionLocal() as db:
            assert db.get(Company, ids["c"]) is None
            assert db.scalars(select(CompanyDeletionAudit).where(CompanyDeletionAudit.deleted_company_id == ids["c"], CompanyDeletionAudit.result == "SUCCESS")).first() is not None
    finally:
        engine.dispose()
        if prev_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = prev_db_url
        get_settings.cache_clear()
