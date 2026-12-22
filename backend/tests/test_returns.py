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
    InventoryBalance,
    Product,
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
    c1 = Company(code=f"G9A-{sfx}".upper(), name=f"G9 Alpha {sfx}", slug=f"g9a-{sfx}", is_active=True)
    db.add(c1)
    db.flush()

    w1 = Warehouse(company_id=c1.id, code="W1", name="WH One", is_active=True)
    sup = Supplier(company_id=c1.id, code="S1", name="Sup1", is_active=True)
    cus = Customer(company_id=c1.id, code="CU1", name="Cus1", is_active=True)
    cat = Category(company_id=c1.id, code="C1", name="Cat1", is_active=True)
    db.add_all([w1, sup, cus, cat])
    db.flush()

    prod = Product(company_id=c1.id, category_id=cat.id, sku=f"SKU-{sfx}".upper(), name="Gadget", unit_of_measure="Piece (pcs)", is_active=True)
    db.add(prod)
    db.flush()

    bal = InventoryBalance(company_id=c1.id, warehouse_id=w1.id, product_id=prod.id, on_hand_qty=Decimal("20.0000"))
    db.add(bal)
    db.flush()

    pw = hash_password("StrongPass!123")
    ca1 = User(email=f"ca1-{sfx}@example.com", full_name="CA1", password_hash=pw, role="company_admin", is_active=True, company_id=c1.id)
    ws1 = User(email=f"ws1-{sfx}@example.com", full_name="WS1", password_hash=pw, role="warehouse_staff", is_active=True, company_id=c1.id)
    db.add_all([ca1, ws1])
    db.flush()
    db.add(UserWarehouseAssignment(user_id=ws1.id, warehouse_id=w1.id))
    db.commit()
    return c1, w1, sup, cus, prod, bal, ca1, ws1


def test_partial_purchase_return_and_limits(client: TestClient, test_db_session: Session):
    c1, w1, sup, _, prod, bal, ca1, ws1 = _seed_world(test_db_session)
    today = date.today().isoformat()
    ca_csrf = _login(client, ca1.email)
    headers = {"X-CSRF-Token": ca_csrf}

    # PO + GRN with 8 accepted + 2 rejected
    po_r = client.post(
        "/api/v1/purchase-orders",
        json={"supplier_id": str(sup.id), "warehouse_id": str(w1.id), "po_date": today, "lines": [{"product_id": str(prod.id), "ordered_qty": "10", "unit_price": "12.00"}]},
        headers=headers,
    )
    po_id = po_r.json()["id"]
    po_ln_id = po_r.json()["lines"][0]["id"]
    client.post(f"/api/v1/purchase-orders/{po_id}/submit", headers=headers)
    client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers=headers)
    gr_r = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={"receipt_date": today, "lines": [{"purchase_order_line_id": po_ln_id, "accepted_qty": "8", "rejected_qty": "2", "rejection_reason": "Broken"}]},
        headers=headers,
    )
    gr_id = gr_r.json()["id"]
    gr_ln_id = gr_r.json()["lines"][0]["id"]

    # Staff cannot create purchase return
    ws_csrf = _login(client, ws1.email)
    assert client.post(
        "/api/v1/returns/purchase",
        json={"goods_receipt_id": gr_id, "reason": "Test", "lines": [{"goods_receipt_line_id": gr_ln_id, "quantity": "2"}]},
        headers={"X-CSRF-Token": ws_csrf},
    ).status_code == 403

    # Create & post partial return of 3 (leaves 5 returnable; rejected 2 excluded!)
    ca_csrf = _login(client, ca1.email)
    headers = {"X-CSRF-Token": ca_csrf}
    pr1 = client.post(
        "/api/v1/returns/purchase",
        json={"goods_receipt_id": gr_id, "reason": "Wrong spec", "lines": [{"goods_receipt_line_id": gr_ln_id, "quantity": "3"}]},
        headers=headers,
    )
    assert pr1.status_code == 201, pr1.text
    pr1_id = pr1.json()["id"]
    assert pr1.json()["status"] == "DRAFT"

    p1 = client.post(f"/api/v1/returns/purchase/{pr1_id}/post", headers=headers)
    assert p1.status_code == 200, p1.text
    assert p1.json()["status"] == "POSTED"
    test_db_session.refresh(bal)
    assert Decimal(bal.on_hand_qty) == Decimal("25.0000")  # 20 + 8 - 3

    # Returning 6 exceeds remaining accepted qty (5) -> 409!
    assert client.post(
        "/api/v1/returns/purchase",
        json={"goods_receipt_id": gr_id, "reason": "Too many", "lines": [{"goods_receipt_line_id": gr_ln_id, "quantity": "6"}]},
        headers=headers,
    ).status_code == 409

    actions = {e.action for e in test_db_session.scalars(select(AuditEvent).where(AuditEvent.company_id == c1.id)).all()}
    assert {"purchase_return.created", "purchase_return.posted"}.issubset(actions)


def test_partial_sales_return_with_damaged_disposition(client: TestClient, test_db_session: Session):
    c1, w1, _, cus, prod, bal, ca1, _ = _seed_world(test_db_session)
    today = date.today().isoformat()
    ca_csrf = _login(client, ca1.email)
    headers = {"X-CSRF-Token": ca_csrf}

    # SO + GI for 6 units -> on_hand becomes 14
    so_r = client.post(
        "/api/v1/sales-orders",
        json={"customer_id": str(cus.id), "warehouse_id": str(w1.id), "order_date": today, "lines": [{"product_id": str(prod.id), "ordered_qty": "6", "unit_price": "25.00"}]},
        headers=headers,
    )
    so_id = so_r.json()["id"]
    so_ln_id = so_r.json()["lines"][0]["id"]
    client.post(f"/api/v1/sales-orders/{so_id}/submit", headers=headers)
    client.post(f"/api/v1/sales-orders/{so_id}/approve", headers=headers)
    gi_r = client.post(
        f"/api/v1/sales-orders/{so_id}/goods-issues",
        json={"issue_date": today, "lines": [{"sales_order_line_id": so_ln_id, "issued_qty": "6"}]},
        headers=headers,
    )
    gi_id = gi_r.json()["id"]
    gi_ln_id = gi_r.json()["lines"][0]["id"]

    # Return 2 accepted + 1 damaged/rejected -> ONLY 2 re-enter sellable on_hand (14 + 2 = 16)!
    sr1 = client.post(
        "/api/v1/returns/sales",
        json={"goods_issue_id": gi_id, "reason": "Customer return", "lines": [{"goods_issue_line_id": gi_ln_id, "accepted_qty": "2", "rejected_qty": "1"}]},
        headers=headers,
    )
    assert sr1.status_code == 201, sr1.text
    p1 = client.post(f"/api/v1/returns/sales/{sr1.json()['id']}/post", headers=headers)
    assert p1.status_code == 200
    assert p1.json()["status"] == "POSTED"

    test_db_session.refresh(bal)
    assert Decimal(bal.on_hand_qty) == Decimal("16.0000")
    assert Decimal(bal.reserved_qty) == Decimal("0.0000")  # Does not recreate invalid reservation!

    # Returning 4 more exceeds remaining 3 (6 - 2 - 1 = 3) -> 409!
    assert client.post(
        "/api/v1/returns/sales",
        json={"goods_issue_id": gi_id, "reason": "Over return", "lines": [{"goods_issue_line_id": gi_ln_id, "accepted_qty": "4", "rejected_qty": "0"}]},
        headers=headers,
    ).status_code == 409

    actions = {e.action for e in test_db_session.scalars(select(AuditEvent).where(AuditEvent.company_id == c1.id)).all()}
    assert {"sales_return.created", "sales_return.posted"}.issubset(actions)
