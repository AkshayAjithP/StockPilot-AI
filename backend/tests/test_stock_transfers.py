import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    InventoryBalance,
    Product,
    StockLedgerEntry,
    User,
    UserRole,
    UserWarehouseAssignment,
    Warehouse,
)


def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def _logout(client: TestClient, csrf: str) -> None:
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})


def _seed(db: Session) -> dict:
    c1 = Company(code="TR-C1", name="TR Co One", slug="tr-c1", is_active=True)
    c2 = Company(code="TR-C2", name="TR Co Two", slug="tr-c2", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    wh1 = Warehouse(company_id=c1.id, code="SRC", name="Source WH", is_active=True)
    wh2 = Warehouse(company_id=c1.id, code="DST", name="Dest WH", is_active=True)
    wh3 = Warehouse(company_id=c2.id, code="C2W", name="Other WH", is_active=True)
    cat1 = Category(company_id=c1.id, code="CT", name="Cat", is_active=True)
    db.add_all([wh1, wh2, wh3, cat1])
    db.flush()

    p1 = Product(company_id=c1.id, category_id=cat1.id, sku="TR-SKU-1", name="Bolt", unit_of_measure="Piece (pcs)", is_active=True)
    db.add(p1)
    db.flush()

    pw = "StrongPass#123!"
    h = hash_password(pw)
    ca = User(company_id=c1.id, full_name="CA", email="tr.ca@test.com", password_hash=h, role=UserRole.COMPANY_ADMIN.value, is_active=True)
    mgr_src = User(company_id=c1.id, full_name="SrcMgr", email="tr.src@test.com", password_hash=h, role=UserRole.WAREHOUSE_MANAGER.value, is_active=True)
    st_src = User(company_id=c1.id, full_name="SrcStaff", email="tr.stsrc@test.com", password_hash=h, role=UserRole.WAREHOUSE_STAFF.value, is_active=True)
    st_dst = User(company_id=c1.id, full_name="DstStaff", email="tr.stdst@test.com", password_hash=h, role=UserRole.WAREHOUSE_STAFF.value, is_active=True)
    db.add_all([ca, mgr_src, st_src, st_dst])
    db.flush()

    db.add_all([
        UserWarehouseAssignment(user_id=mgr_src.id, warehouse_id=wh1.id),
        UserWarehouseAssignment(user_id=st_src.id, warehouse_id=wh1.id),
        UserWarehouseAssignment(user_id=st_dst.id, warehouse_id=wh2.id),
        InventoryBalance(company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id, on_hand_qty=Decimal("20.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000")),
        StockLedgerEntry(
            company_id=c1.id,
            warehouse_id=wh1.id,
            product_id=p1.id,
            movement_type="OPENING_STOCK",
            quantity_delta=Decimal("20.0000"),
            previous_on_hand=Decimal("0.0000"),
            new_on_hand=Decimal("20.0000"),
            previous_reserved=Decimal("0.0000"),
            new_reserved=Decimal("0.0000"),
            reference_type="opening_stock",
            created_by_id=ca.id,
            remarks="Seed opening balance",
        ),
    ])
    db.commit()
    return {"pw": pw, "c1": c1, "c2": c2, "wh1": wh1, "wh2": wh2, "wh3": wh3, "p1": p1, "ca": ca, "mgr_src": mgr_src, "st_src": st_src, "st_dst": st_dst}


def test_transfer_full_lifecycle_in_transit_ledger_and_rbac(client: TestClient, test_db_session: Session):
    w = _seed(test_db_session)
    csrf_ca = _login(client, w["ca"].email, w["pw"])

    # Same warehouse rejected (422)
    assert client.post(
        "/api/v1/stock-transfers",
        json={"source_warehouse_id": str(w["wh1"].id), "destination_warehouse_id": str(w["wh1"].id), "transfer_date": str(date.today()), "lines": [{"product_id": str(w["p1"].id), "requested_qty": "5"}]},
        headers={"X-CSRF-Token": csrf_ca},
    ).status_code == 422

    # Cross-company destination rejected (404)
    assert client.post(
        "/api/v1/stock-transfers",
        json={"source_warehouse_id": str(w["wh1"].id), "destination_warehouse_id": str(w["wh3"].id), "transfer_date": str(date.today()), "lines": [{"product_id": str(w["p1"].id), "requested_qty": "5"}]},
        headers={"X-CSRF-Token": csrf_ca},
    ).status_code == 404

    # Create draft transfer (10 pcs SRC -> DST)
    tr_resp = client.post(
        "/api/v1/stock-transfers",
        json={
            "source_warehouse_id": str(w["wh1"].id),
            "destination_warehouse_id": str(w["wh2"].id),
            "transfer_date": str(date.today()),
            "expected_arrival_date": str(date.today() + timedelta(days=2)),
            "reason": "Rebalance",
            "lines": [{"product_id": str(w["p1"].id), "requested_qty": "10"}],
        },
        headers={"X-CSRF-Token": csrf_ca},
    )
    assert tr_resp.status_code == 201, tr_resp.text
    tr = tr_resp.json()
    assert tr["transfer_number"] == "TR-000001"
    tr_id = tr["id"]
    line_id = tr["lines"][0]["id"]

    # Submit & Approve -> MUST NOT move stock or create ledger entries!
    assert client.post(f"/api/v1/stock-transfers/{tr_id}/submit", headers={"X-CSRF-Token": csrf_ca}).status_code == 200
    assert client.post(f"/api/v1/stock-transfers/{tr_id}/approve", json={}, headers={"X-CSRF-Token": csrf_ca}).status_code == 200

    src_bal = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == w["wh1"].id, InventoryBalance.product_id == w["p1"].id))
    assert Decimal(src_bal.on_hand_qty) == Decimal("20.0000")
    assert test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == w["wh2"].id, InventoryBalance.product_id == w["p1"].id)) is None
    _logout(client, csrf_ca)

    # Destination staff CANNOT dispatch (must be source WH!)
    csrf_dst = _login(client, w["st_dst"].email, w["pw"])
    assert client.post(f"/api/v1/stock-transfers/{tr_id}/dispatch", json={"lines": [{"transfer_line_id": line_id, "dispatched_qty": "10"}]}, headers={"X-CSRF-Token": csrf_dst}).status_code == 403
    _logout(client, csrf_dst)

    # Source staff dispatches 10 with Idempotency-Key
    csrf_src = _login(client, w["st_src"].email, w["pw"])
    disp_idem = str(uuid.uuid4())
    disp_payload = {"lines": [{"transfer_line_id": line_id, "dispatched_qty": "10"}]}
    d1 = client.post(f"/api/v1/stock-transfers/{tr_id}/dispatch", json=disp_payload, headers={"X-CSRF-Token": csrf_src, "Idempotency-Key": disp_idem})
    assert d1.status_code == 201, d1.text
    assert d1.json()["dispatch_number"] == "TRD-000001"
    # Replay
    d1_rep = client.post(f"/api/v1/stock-transfers/{tr_id}/dispatch", json=disp_payload, headers={"X-CSRF-Token": csrf_src, "Idempotency-Key": disp_idem})
    assert d1_rep.status_code == 201 and d1_rep.json()["replayed"] is True

    # Source staff CANNOT receive at destination
    assert client.post(f"/api/v1/stock-transfers/{tr_id}/receipts", json={"lines": [{"transfer_line_id": line_id, "accepted_qty": "4", "rejected_qty": "0"}]}, headers={"X-CSRF-Token": csrf_src}).status_code == 403
    _logout(client, csrf_src)

    # Verify source decreased (20 -> 10), destination still untouched, 10 in transit!
    test_db_session.expire_all()
    src_bal = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == w["wh1"].id, InventoryBalance.product_id == w["p1"].id))
    assert Decimal(src_bal.on_hand_qty) == Decimal("10.0000")
    assert test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == w["wh2"].id, InventoryBalance.product_id == w["p1"].id)) is None

    # Admin CANNOT cancel after dispatch!
    csrf_ca = _login(client, w["ca"].email, w["pw"])
    assert client.post(f"/api/v1/stock-transfers/{tr_id}/cancel", json={"reason": "too late"}, headers={"X-CSRF-Token": csrf_ca}).status_code == 409
    # Verify in-transit list shows 10
    it = client.get("/api/v1/stock-transfers/in-transit").json()
    assert len(it) == 1 and it[0]["in_transit_qty"] == "10.0000"
    _logout(client, csrf_ca)

    # Destination staff partially receives: 4 accepted, 2 rejected (reason required!)
    csrf_dst = _login(client, w["st_dst"].email, w["pw"])
    assert client.post(f"/api/v1/stock-transfers/{tr_id}/receipts", json={"lines": [{"transfer_line_id": line_id, "accepted_qty": "4", "rejected_qty": "2"}]}, headers={"X-CSRF-Token": csrf_dst}).status_code == 422

    r1 = client.post(
        f"/api/v1/stock-transfers/{tr_id}/receipts",
        json={"lines": [{"transfer_line_id": line_id, "accepted_qty": "4", "rejected_qty": "2", "rejection_reason": "Damaged"}]},
        headers={"X-CSRF-Token": csrf_dst},
    )
    assert r1.status_code == 201, r1.text
    assert r1.json()["receipt_number"] == "TRR-000001"

    # Destination has 4 on-hand (rejected 2 NOT added!), 4 remain in transit (10 - 4 - 2 = 4)
    test_db_session.expire_all()
    dst_bal = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.warehouse_id == w["wh2"].id, InventoryBalance.product_id == w["p1"].id))
    assert Decimal(dst_bal.on_hand_qty) == Decimal("4.0000")

    # Receive remaining 4 accepted -> FULLY_RECEIVED
    r2 = client.post(
        f"/api/v1/stock-transfers/{tr_id}/receipts",
        json={"lines": [{"transfer_line_id": line_id, "accepted_qty": "4", "rejected_qty": "0"}]},
        headers={"X-CSRF-Token": csrf_dst},
    )
    assert r2.status_code == 201
    _logout(client, csrf_dst)

    csrf_ca = _login(client, w["ca"].email, w["pw"])
    final_tr = client.get(f"/api/v1/stock-transfers/{tr_id}").json()
    assert final_tr["status"] == "FULLY_RECEIVED"
    assert final_tr["total_in_transit_qty"] == "0.0000"

    # Verify Stock Ledger search by transfer number returns TRANSFER_OUT and TRANSFER_IN entries!
    led = client.get("/api/v1/inventory/ledger", params={"search": "TR-000001"})
    assert led.status_code == 200, led.text
    mtypes = [row["movement_type"] for row in led.json()["items"]]
    assert "TRANSFER_OUT" in mtypes
    assert "TRANSFER_IN" in mtypes
    assert all("TR-000001" in (row["reference_label"] or "") for row in led.json()["items"])

    # Verify Inventory reconciliation passes (0 mismatches)
    recon = client.get("/api/v1/inventory/reconciliation")
    assert recon.status_code == 200
    assert recon.json()["mismatched_count"] == 0
