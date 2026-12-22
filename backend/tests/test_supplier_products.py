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
    Product,
    PurchaseOrder,
    Supplier,
    SupplierProduct,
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
    c1 = Company(code=f"G16A-{sfx}".upper(), name=f"G16 Alpha {sfx}", slug=f"g16a-{sfx}", is_active=True)
    c2 = Company(code=f"G16B-{sfx}".upper(), name=f"G16 Beta {sfx}", slug=f"g16b-{sfx}", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    w1 = Warehouse(company_id=c1.id, code="W1", name="WH One", is_active=True)
    s1 = Supplier(company_id=c1.id, code="SUPA", name="Supplier A", is_active=True)
    s2 = Supplier(company_id=c1.id, code="SUPB", name="Supplier B", is_active=True)
    s_other = Supplier(company_id=c2.id, code="SUPX", name="Supplier Other", is_active=True)
    cat = Category(company_id=c1.id, code="C1", name="Cat 1", is_active=True)
    db.add_all([w1, s1, s2, s_other, cat])
    db.flush()

    p1 = Product(company_id=c1.id, category_id=cat.id, sku="PROD-001", name="Valve", unit_of_measure="Piece (pcs)", is_active=True)
    db.add(p1)
    db.flush()

    pw = hash_password("StrongPass!123")
    ca1 = User(email=f"ca1-{sfx}@example.com", full_name="CA1", password_hash=pw, role="company_admin", is_active=True, company_id=c1.id)
    ca2 = User(email=f"ca2-{sfx}@example.com", full_name="CA2", password_hash=pw, role="company_admin", is_active=True, company_id=c2.id)
    wm1 = User(email=f"wm1-{sfx}@example.com", full_name="WM1", password_hash=pw, role="warehouse_manager", is_active=True, company_id=c1.id)
    ws1 = User(email=f"ws1-{sfx}@example.com", full_name="WS1", password_hash=pw, role="warehouse_staff", is_active=True, company_id=c1.id)
    db.add_all([ca1, ca2, wm1, ws1])
    db.commit()
    return c1, c2, w1, s1, s2, s_other, p1, ca1, ca2, wm1, ws1


def test_supplier_product_crud_preferred_switch_and_po_price_preservation(client: TestClient, test_db_session: Session):
    c1, _, w1, s1, s2, s_other, p1, ca1, ca2, wm1, ws1 = _seed_world(test_db_session)
    ca_csrf = _login(client, ca1.email)
    headers = {"X-CSRF-Token": ca_csrf}

    # Create link for Supplier A (preferred, default currency INR)
    r1 = client.post(
        "/api/v1/supplier-products",
        json={
            "supplier_id": str(s1.id),
            "product_id": str(p1.id),
            "supplier_sku": "supa-1001",
            "unit_price": "42.50",
            "min_order_qty": "10",
            "lead_time_days": 5,
            "is_preferred": True,
        },
        headers=headers,
    )
    assert r1.status_code == 201, r1.text
    sp1_id = r1.json()["id"]
    assert r1.json()["supplier_sku"] == "SUPA-1001"
    assert r1.json()["currency"] == "INR"
    assert r1.json()["is_preferred"] is True

    # Duplicate supplier-product link rejected (409)
    assert client.post(
        "/api/v1/supplier-products",
        json={"supplier_id": str(s1.id), "product_id": str(p1.id), "unit_price": "40.00"},
        headers=headers,
    ).status_code == 409

    # Cross-company supplier rejected (404)
    assert client.post(
        "/api/v1/supplier-products",
        json={"supplier_id": str(s_other.id), "product_id": str(p1.id), "unit_price": "10.00"},
        headers=headers,
    ).status_code == 404

    # Create link for Supplier B (non-preferred initially)
    r2 = client.post(
        "/api/v1/supplier-products",
        json={
            "supplier_id": str(s2.id),
            "product_id": str(p1.id),
            "supplier_sku": "SUPB-7782",
            "unit_price": "39.00",
            "currency": "USD",
            "is_preferred": False,
        },
        headers=headers,
    )
    assert r2.status_code == 201, r2.text
    sp2_id = r2.json()["id"]

    # Switch preferred atomically to Supplier B
    r_pref = client.post(f"/api/v1/supplier-products/{sp2_id}/preferred", headers=headers)
    assert r_pref.status_code == 200
    assert r_pref.json()["is_preferred"] is True
    assert test_db_session.get(SupplierProduct, uuid.UUID(sp1_id)).is_preferred is False

    # Create PO using Supplier A price snapshot, then update catalogue price -> PO price unchanged
    po_r = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": str(s1.id),
            "warehouse_id": str(w1.id),
            "po_date": date.today().isoformat(),
            "lines": [{"product_id": str(p1.id), "ordered_qty": "10", "unit_price": "42.50"}],
        },
        headers=headers,
    )
    assert po_r.status_code == 201
    po_id = po_r.json()["id"]

    r_upd = client.put(
        f"/api/v1/supplier-products/{sp1_id}",
        json={"unit_price": "99.00", "lead_time_days": 12},
        headers=headers,
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["unit_price"] == "99.000000"

    po_after = client.get(f"/api/v1/purchase-orders/{po_id}")
    assert Decimal(po_after.json()["lines"][0]["unit_price"]) == Decimal("42.50")

    # Deactivating preferred Supplier B clears is_preferred automatically
    r_deact = client.patch(
        f"/api/v1/supplier-products/{sp2_id}/status",
        json={"is_active": False},
        headers=headers,
    )
    assert r_deact.status_code == 200
    assert r_deact.json()["is_active"] is False
    assert r_deact.json()["is_preferred"] is False

    # Inactive relationship cannot be marked preferred or returned by lookup
    assert client.post(f"/api/v1/supplier-products/{sp2_id}/preferred", headers=headers).status_code == 409
    assert client.get(f"/api/v1/supplier-products/lookup?supplier_id={s2.id}&product_id={p1.id}").json() is None

    # RBAC: Warehouse Manager read-only; Staff blocked
    wm_csrf = _login(client, wm1.email)
    assert client.get("/api/v1/supplier-products").status_code == 200
    assert client.post(f"/api/v1/supplier-products/{sp1_id}/preferred", headers={"X-CSRF-Token": wm_csrf}).status_code == 403

    _login(client, ws1.email)
    assert client.get("/api/v1/supplier-products").status_code == 403

    # Audit events present
    actions = {e.action for e in test_db_session.scalars(select(AuditEvent).where(AuditEvent.company_id == c1.id)).all()}
    assert {
        "supplier_product.created",
        "supplier_product.updated",
        "supplier_product.preferred_changed",
        "supplier_product.deactivated",
    }.issubset(actions)
