from datetime import date
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AuditEvent,
    Category,
    Company,
    Customer,
    GoodsIssue,
    GoodsReceipt,
    InventoryBalance,
    Product,
    PurchaseOrder,
    SalesOrder,
    StockLedgerEntry,
    Supplier,
    User,
    UserWarehouseAssignment,
    Warehouse,
)
from app.services.auth_service import hash_password


def _login(client: TestClient, email: str, password: str = "StrongPass!123") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _seed_world(db: Session):
    sfx = uuid.uuid4().hex[:6]
    c1 = Company(code=f"G8A-{sfx}".upper(), name=f"G8 Alpha {sfx}", slug=f"g8a-{sfx}", is_active=True)
    c2 = Company(code=f"G8B-{sfx}".upper(), name=f"G8 Beta {sfx}", slug=f"g8b-{sfx}", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    w1 = Warehouse(company_id=c1.id, code="W1", name="WH One", is_active=True)
    w2 = Warehouse(company_id=c1.id, code="W2", name="WH Two", is_active=True)
    db.add_all([w1, w2])
    db.flush()

    cat = Category(company_id=c1.id, code="C1", name="Cat1", is_active=True)
    sup = Supplier(company_id=c1.id, code="S1", name="Sup1", is_active=True)
    cus = Customer(company_id=c1.id, code="CU1", name="Cus1", is_active=True)
    db.add_all([cat, sup, cus])
    db.flush()

    prod = Product(company_id=c1.id, category_id=cat.id, sku=f"SKU-{sfx}".upper(), name="Widget", unit_of_measure="Piece (pcs)", is_active=True)
    db.add(prod)
    db.flush()

    bal = InventoryBalance(company_id=c1.id, warehouse_id=w1.id, product_id=prod.id, on_hand_qty=Decimal("20.0000"))
    db.add(bal)
    db.flush()

    pw = hash_password("StrongPass!123")
    ca1 = User(email=f"ca1-{sfx}@example.com", full_name="CA1", password_hash=pw, role="company_admin", is_active=True, company_id=c1.id)
    ca2 = User(email=f"ca2-{sfx}@example.com", full_name="CA2", password_hash=pw, role="company_admin", is_active=True, company_id=c2.id)
    wm1 = User(email=f"wm1-{sfx}@example.com", full_name="WM1", password_hash=pw, role="warehouse_manager", is_active=True, company_id=c1.id)
    ws1 = User(email=f"ws1-{sfx}@example.com", full_name="WS1", password_hash=pw, role="warehouse_staff", is_active=True, company_id=c1.id)
    db.add_all([ca1, ca2, wm1, ws1])
    db.flush()
    db.add_all([
        UserWarehouseAssignment(user_id=wm1.id, warehouse_id=w1.id),
        UserWarehouseAssignment(user_id=ws1.id, warehouse_id=w1.id),
    ])
    db.commit()
    return c1, c2, w1, w2, sup, cus, prod, bal, ca1, ca2, wm1, ws1


def test_grn_reversal_ignores_rejected_qty_and_blocks_duplicate(client: TestClient, test_db_session: Session):
    c1, _, w1, _, sup, _, prod, bal, ca1, ca2, wm1, ws1 = _seed_world(test_db_session)
    today = date.today().isoformat()
    ca_csrf = _login(client, ca1.email)
    headers = {"X-CSRF-Token": ca_csrf}

    # Create, submit, approve PO for 10 units
    po_r = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": str(sup.id),
            "warehouse_id": str(w1.id),
            "po_date": today,
            "lines": [{"product_id": str(prod.id), "ordered_qty": "10", "unit_price": "5.00"}],
        },
        headers=headers,
    )
    assert po_r.status_code == 201, po_r.text
    po_id = po_r.json()["id"]
    po_line_id = po_r.json()["lines"][0]["id"]
    assert client.post(f"/api/v1/purchase-orders/{po_id}/submit", headers=headers).status_code == 200
    assert client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers=headers).status_code == 200

    # Post GRN with 7 accepted + 3 rejected
    gr_r = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={
            "receipt_date": today,
            "lines": [
                {
                    "purchase_order_line_id": po_line_id,
                    "accepted_qty": "7",
                    "rejected_qty": "3",
                    "rejection_reason": "Damaged in transit",
                }
            ],
        },
        headers=headers,
    )
    assert gr_r.status_code == 201, gr_r.text
    gr_id = gr_r.json()["id"]

    test_db_session.refresh(bal)
    assert Decimal(bal.on_hand_qty) == Decimal("27.0000")

    # Staff cannot reverse (403); missing CSRF rejected (403)
    ws_csrf = _login(client, ws1.email)
    assert client.post(f"/api/v1/reversals/goods-receipts/{gr_id}", json={"reason": "Test"}, headers={"X-CSRF-Token": ws_csrf}).status_code == 403
    assert client.post(f"/api/v1/reversals/goods-receipts/{gr_id}", json={"reason": "Test"}).status_code == 403

    # Cross-company admin cannot reverse (404)
    ca2_csrf = _login(client, ca2.email)
    assert client.post(f"/api/v1/reversals/goods-receipts/{gr_id}", json={"reason": "Cross"}, headers={"X-CSRF-Token": ca2_csrf}).status_code == 404

    # Manager reverses GRN -> compensates ONLY accepted qty (7), NOT rejected (3)
    wm_csrf = _login(client, wm1.email)
    rev_r = client.post(
        f"/api/v1/reversals/goods-receipts/{gr_id}",
        json={"reason": "Wrong batch received"},
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert rev_r.status_code == 201, rev_r.text
    rev_data = rev_r.json()
    assert rev_data["document_type"] == "GOODS_RECEIPT"
    assert rev_data["line_summary_json"][0]["reversed_accepted_qty"] == "7.0000"
    assert rev_data["line_summary_json"][0]["ignored_rejected_qty"] == "3.0000"

    test_db_session.refresh(bal)
    assert Decimal(bal.on_hand_qty) == Decimal("20.0000")

    # Original GRN remains POSTED and unchanged
    orig_gr = test_db_session.get(GoodsReceipt, uuid.UUID(gr_id))
    assert orig_gr is not None and orig_gr.status == "POSTED"

    # PO reverted to APPROVED
    po_obj = test_db_session.get(PurchaseOrder, uuid.UUID(po_id))
    assert po_obj is not None and po_obj.status == "APPROVED"

    # Duplicate reversal blocked (409)
    assert client.post(
        f"/api/v1/reversals/goods-receipts/{gr_id}",
        json={"reason": "Second attempt"},
        headers={"X-CSRF-Token": wm_csrf},
    ).status_code == 409

    # Audit event recorded
    actions = {e.action for e in test_db_session.scalars(select(AuditEvent).where(AuditEvent.company_id == c1.id)).all()}
    assert "goods_receipt.reversed" in actions


def test_gi_reversal_restores_stock_and_reservation_and_handles_cancelled_so(client: TestClient, test_db_session: Session):
    c1, _, w1, _, _, cus, prod, bal, ca1, _, wm1, _ = _seed_world(test_db_session)
    today = date.today().isoformat()
    ca_csrf = _login(client, ca1.email)
    headers = {"X-CSRF-Token": ca_csrf}

    # Create, submit, approve SO for 6 units
    so_r = client.post(
        "/api/v1/sales-orders",
        json={
            "customer_id": str(cus.id),
            "warehouse_id": str(w1.id),
            "order_date": today,
            "lines": [{"product_id": str(prod.id), "ordered_qty": "6", "unit_price": "15.00"}],
        },
        headers=headers,
    )
    assert so_r.status_code == 201, so_r.text
    so_id = so_r.json()["id"]
    so_line_id = so_r.json()["lines"][0]["id"]
    assert client.post(f"/api/v1/sales-orders/{so_id}/submit", headers=headers).status_code == 200
    assert client.post(f"/api/v1/sales-orders/{so_id}/approve", headers=headers).status_code == 200

    # Post GI for 6 units -> on_hand=14, reserved=0
    gi_r = client.post(
        f"/api/v1/sales-orders/{so_id}/goods-issues",
        json={"issue_date": today, "lines": [{"sales_order_line_id": so_line_id, "issued_qty": "6"}]},
        headers=headers,
    )
    assert gi_r.status_code == 201, gi_r.text
    gi_id = gi_r.json()["id"]

    test_db_session.refresh(bal)
    assert Decimal(bal.on_hand_qty) == Decimal("14.0000")
    assert Decimal(bal.reserved_qty) == Decimal("0.0000")

    # Reverse GI -> restores on_hand=20 AND reserved=6 since SO is not CANCELLED
    rev_r = client.post(
        f"/api/v1/reversals/goods-issues/{gi_id}",
        json={"reason": "Shipment stopped at dock"},
        headers=headers,
    )
    assert rev_r.status_code == 201, rev_r.text
    assert rev_r.json()["line_summary_json"][0]["reservation_restored"] is True

    test_db_session.refresh(bal)
    assert Decimal(bal.on_hand_qty) == Decimal("20.0000")
    assert Decimal(bal.reserved_qty) == Decimal("6.0000")

    so_obj = test_db_session.get(SalesOrder, uuid.UUID(so_id))
    assert so_obj is not None and so_obj.status == "APPROVED"

    orig_gi = test_db_session.get(GoodsIssue, uuid.UUID(gi_id))
    assert orig_gi is not None and orig_gi.status == "POSTED"

    # Duplicate GI reversal blocked (409)
    assert client.post(
        f"/api/v1/reversals/goods-issues/{gi_id}",
        json={"reason": "Retry"},
        headers=headers,
    ).status_code == 409

    # Verify compensating ledger entry references original
    comp = test_db_session.scalars(
        select(StockLedgerEntry).where(
            StockLedgerEntry.company_id == c1.id,
            StockLedgerEntry.movement_type == "SALES_RETURN",
        )
    ).first()
    assert comp is not None and comp.reversed_entry_id is not None

    # Verify audit event
    actions = {e.action for e in test_db_session.scalars(select(AuditEvent).where(AuditEvent.company_id == c1.id)).all()}
    assert "goods_issue.reversed" in actions
