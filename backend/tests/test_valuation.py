from datetime import date
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AuditEvent,
    Category,
    Company,
    Customer,
    InventoryBalance,
    InventoryValuationMovement,
    Product,
    Supplier,
    User,
    Warehouse,
)
from app.services.auth_service import hash_password


def _login(client: TestClient, email: str, password: str = "StrongPass!123") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _seed_world(db: Session):
    sfx = uuid.uuid4().hex[:6]
    c1 = Company(code=f"G6-{sfx}".upper(), name=f"G6 Co {sfx}", slug=f"g6-{sfx}", is_active=True)
    db.add(c1)
    db.flush()
    w1 = Warehouse(company_id=c1.id, code="W1", name="WH One", is_active=True)
    sup = Supplier(company_id=c1.id, code="S1", name="Sup1", is_active=True)
    cus = Customer(company_id=c1.id, code="CU1", name="Cus1", is_active=True)
    cat = Category(company_id=c1.id, code="C1", name="Cat1", is_active=True)
    db.add_all([w1, sup, cus, cat])
    db.flush()
    prod = Product(company_id=c1.id, category_id=cat.id, sku=f"SKU-{sfx}".upper(), name="Bearing", unit_of_measure="Piece (pcs)", is_active=True)
    db.add(prod)
    db.flush()
    pw = hash_password("StrongPass!123")
    ca1 = User(email=f"ca-{sfx}@example.com", full_name="CA", password_hash=pw, role="company_admin", is_active=True, company_id=c1.id)
    db.add(ca1)
    db.commit()
    return c1, w1, sup, cus, prod, ca1


def test_wac_calculation_cogs_immutability_and_opening_cost(client: TestClient, test_db_session: Session):
    c1, w1, sup, cus, prod, ca1 = _seed_world(test_db_session)
    today = date.today().isoformat()
    csrf = _login(client, ca1.email)
    headers = {"X-CSRF-Token": csrf}

    # Receipt #1: 10 units @ 100.00 -> WAC = 100.00, Value = 1000.00
    po1 = client.post(
        "/api/v1/purchase-orders",
        json={"supplier_id": str(sup.id), "warehouse_id": str(w1.id), "po_date": today, "lines": [{"product_id": str(prod.id), "ordered_qty": "10", "unit_price": "100.00"}]},
        headers=headers,
    ).json()
    client.post(f"/api/v1/purchase-orders/{po1['id']}/submit", headers=headers)
    client.post(f"/api/v1/purchase-orders/{po1['id']}/approve", headers=headers)
    assert client.post(
        f"/api/v1/purchase-orders/{po1['id']}/receipts",
        json={"receipt_date": today, "lines": [{"purchase_order_line_id": po1["lines"][0]["id"], "accepted_qty": "10", "rejected_qty": "0"}]},
        headers=headers,
    ).status_code == 201

    s1 = client.get("/api/v1/valuation/summary").json()
    assert Decimal(s1["items"][0]["average_unit_cost"]) == Decimal("100.000000")
    assert Decimal(s1["total_inventory_value"]) == Decimal("1000.000000")

    # Receipt #2: 10 units @ 200.00 -> WAC = (1000 + 2000) / 20 = 150.00, Value = 3000.00
    po2 = client.post(
        "/api/v1/purchase-orders",
        json={"supplier_id": str(sup.id), "warehouse_id": str(w1.id), "po_date": today, "lines": [{"product_id": str(prod.id), "ordered_qty": "10", "unit_price": "200.00"}]},
        headers=headers,
    ).json()
    client.post(f"/api/v1/purchase-orders/{po2['id']}/submit", headers=headers)
    client.post(f"/api/v1/purchase-orders/{po2['id']}/approve", headers=headers)
    assert client.post(
        f"/api/v1/purchase-orders/{po2['id']}/receipts",
        json={"receipt_date": today, "lines": [{"purchase_order_line_id": po2["lines"][0]["id"], "accepted_qty": "10", "rejected_qty": "0"}]},
        headers=headers,
    ).status_code == 201

    s2 = client.get("/api/v1/valuation/summary").json()
    assert Decimal(s2["items"][0]["average_unit_cost"]) == Decimal("150.000000")
    assert Decimal(s2["total_inventory_value"]) == Decimal("3000.000000")

    # Issue 4 units -> COGS = 4 * 150 = 600.00, remaining = 16 * 150 = 2400.00
    so = client.post(
        "/api/v1/sales-orders",
        json={"customer_id": str(cus.id), "warehouse_id": str(w1.id), "order_date": today, "lines": [{"product_id": str(prod.id), "ordered_qty": "4", "unit_price": "300.00"}]},
        headers=headers,
    ).json()
    client.post(f"/api/v1/sales-orders/{so['id']}/submit", headers=headers)
    client.post(f"/api/v1/sales-orders/{so['id']}/approve", headers=headers)
    assert client.post(
        f"/api/v1/sales-orders/{so['id']}/goods-issues",
        json={"issue_date": today, "lines": [{"sales_order_line_id": so["lines"][0]["id"], "issued_qty": "4"}]},
        headers=headers,
    ).status_code == 201

    s3 = client.get("/api/v1/valuation/summary").json()
    assert Decimal(s3["total_cogs"]) == Decimal("600.000000")
    assert Decimal(s3["total_inventory_value"]) == Decimal("2400.000000")

    # Receipt #3 at different cost (300.00) does NOT alter historical COGS (still 600.00)!
    po3 = client.post(
        "/api/v1/purchase-orders",
        json={"supplier_id": str(sup.id), "warehouse_id": str(w1.id), "po_date": today, "lines": [{"product_id": str(prod.id), "ordered_qty": "4", "unit_price": "300.00"}]},
        headers=headers,
    ).json()
    client.post(f"/api/v1/purchase-orders/{po3['id']}/submit", headers=headers)
    client.post(f"/api/v1/purchase-orders/{po3['id']}/approve", headers=headers)
    client.post(
        f"/api/v1/purchase-orders/{po3['id']}/receipts",
        json={"receipt_date": today, "lines": [{"purchase_order_line_id": po3["lines"][0]["id"], "accepted_qty": "4", "rejected_qty": "0"}]},
        headers=headers,
    )
    s4 = client.get("/api/v1/valuation/summary").json()
    assert Decimal(s4["total_cogs"]) == Decimal("600.000000")
    assert Decimal(s4["items"][0]["average_unit_cost"]) == Decimal("180.000000")  # (2400 + 1200) / 20


def test_unvalued_inventory_flagged_and_opening_cost_once_only(client: TestClient, test_db_session: Session):
    c1, w1, _, _, prod, ca1 = _seed_world(test_db_session)
    test_db_session.add(InventoryBalance(company_id=c1.id, warehouse_id=w1.id, product_id=prod.id, on_hand_qty=Decimal("5.0000")))
    test_db_session.commit()

    csrf = _login(client, ca1.email)
    headers = {"X-CSRF-Token": csrf}

    # Initially flagged as unvalued (never silently zero!)
    s = client.get("/api/v1/valuation/summary").json()
    assert s["unvalued_sku_count"] == 1
    assert s["items"][0]["is_valued"] is False
    assert s["items"][0]["average_unit_cost"] is None

    # Set opening cost once -> succeeds & emits audit event
    r_open = client.post(
        "/api/v1/valuation/opening-cost",
        json={"warehouse_id": str(w1.id), "product_id": str(prod.id), "unit_cost": "50.00", "notes": "Audited count"},
        headers=headers,
    )
    assert r_open.status_code == 201, r_open.text
    assert Decimal(r_open.json()["total_value"]) == Decimal("250.000000")

    # Second attempt rejected (409)
    assert client.post(
        "/api/v1/valuation/opening-cost",
        json={"warehouse_id": str(w1.id), "product_id": str(prod.id), "unit_cost": "60.00"},
        headers=headers,
    ).status_code == 409

    actions = {e.action for e in test_db_session.scalars(select(AuditEvent).where(AuditEvent.company_id == c1.id)).all()}
    assert "valuation.opening_cost.set" in actions
