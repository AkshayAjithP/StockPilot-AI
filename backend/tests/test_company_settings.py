"""Automated tests for Task G-03: Company & System Settings."""

from datetime import date
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    Customer,
    Product,
    Supplier,
    User,
    UserRole,
    Warehouse,
)
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _seed_two_companies(db: Session) -> dict[str, uuid.UUID]:
    co_a = Company(code="COALPHA", name="Alpha Logistics", slug="alpha-logistics", is_active=True)
    co_b = Company(code="COBETA", name="Beta Supply", slug="beta-supply", is_active=True)
    db.add_all([co_a, co_b])
    db.flush()

    wh_a1 = Warehouse(company_id=co_a.id, code="WH-A1", name="Alpha Main", is_active=True)
    wh_a2 = Warehouse(company_id=co_a.id, code="WH-A2", name="Alpha East", is_active=True)
    wh_a_inactive = Warehouse(company_id=co_a.id, code="WH-AO", name="Alpha Closed", is_active=False)
    wh_b1 = Warehouse(company_id=co_b.id, code="WH-B1", name="Beta Main", is_active=True)
    db.add_all([wh_a1, wh_a2, wh_a_inactive, wh_b1])
    db.flush()

    cat_a = Category(company_id=co_a.id, code="CAT-A", name="Parts", is_active=True)
    db.add(cat_a)
    db.flush()
    prod_a = Product(
        company_id=co_a.id,
        category_id=cat_a.id,
        name="Bolt",
        sku="SKU-A1",
        unit_of_measure="pcs",
        is_active=True,
    )
    sup_a = Supplier(company_id=co_a.id, code="SUP-A1", name="Vendor A", is_active=True)
    cust_a = Customer(company_id=co_a.id, code="CUS-A1", name="Client A", is_active=True)
    db.add_all([prod_a, sup_a, cust_a])

    pw_hash = hash_password("StrongPass!123")
    admin_a = User(
        company_id=co_a.id,
        email="ca-a@example.com",
        full_name="Company Admin A",
        password_hash=pw_hash,
        role=UserRole.COMPANY_ADMIN.value,
        is_active=True,
    )
    mgr_a = User(
        company_id=co_a.id,
        email="wm-a@example.com",
        full_name="Warehouse Manager A",
        password_hash=pw_hash,
        role=UserRole.WAREHOUSE_MANAGER.value,
        is_active=True,
    )
    staff_a = User(
        company_id=co_a.id,
        email="ws-a@example.com",
        full_name="Warehouse Staff A",
        password_hash=pw_hash,
        role=UserRole.WAREHOUSE_STAFF.value,
        is_active=True,
    )
    db.add_all([admin_a, mgr_a, staff_a])
    db.commit()
    return {
        "co_a": co_a.id,
        "co_b": co_b.id,
        "wh_a1": wh_a1.id,
        "wh_a2": wh_a2.id,
        "wh_a_inactive": wh_a_inactive.id,
        "wh_b1": wh_b1.id,
        "prod_a": prod_a.id,
        "sup_a": sup_a.id,
        "cust_a": cust_a.id,
    }


def test_company_admin_reads_updates_and_isolation_enforced(
    client: TestClient, test_db_session: Session
) -> None:
    ids = _seed_two_companies(test_db_session)
    csrf = _login(client, "ca-a@example.com", "StrongPass!123")

    # Safe defaults returned even before any settings row exists
    get_resp = client.get("/api/v1/settings/company")
    assert get_resp.status_code == 200
    body = get_resp.json()
    assert body["base_currency"] == "INR"
    assert body["purchase_order_prefix"] == "PO"
    assert body["sales_order_prefix"] == "SO"
    assert body["stock_transfer_prefix"] == "TR"
    assert body["negative_stock_policy"] == "BLOCK"
    assert body["costing_available"] is False
    assert body["security_policy"]["password_hashing"] == "Argon2id"

    # Cross-company read blocked
    assert client.get(f"/api/v1/settings/company?company_id={ids['co_b']}").status_code == 403
    assert client.get(f"/api/v1/settings/company/{ids['co_b']}").status_code == 403

    # Update requires CSRF
    payload = {
        "base_currency": "USD",
        "timezone": "Asia/Singapore",
        "fiscal_year_start_month": 1,
        "default_warehouse_id": str(ids["wh_a1"]),
        "negative_stock_policy": "BLOCK",
        "purchase_order_prefix": "ACQ",
        "sales_order_prefix": "ORD",
        "stock_transfer_prefix": "MOV",
    }
    assert client.put("/api/v1/settings/company", json=payload).status_code == 403

    # Valid update succeeds
    upd = client.put(
        "/api/v1/settings/company",
        json=payload,
        headers={"X-CSRF-Token": csrf},
    )
    assert upd.status_code == 200, upd.text
    updated = upd.json()
    assert updated["base_currency"] == "USD"
    assert updated["timezone"] == "Asia/Singapore"
    assert updated["default_warehouse"]["code"] == "WH-A1"
    assert updated["purchase_order_prefix"] == "ACQ"

    # Cross-company write blocked
    assert (
        client.put(
            "/api/v1/settings/company",
            json={**payload, "company_id": str(ids["co_b"])},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 403
    )


def test_settings_validation_rejects_invalid_values(
    client: TestClient, test_db_session: Session
) -> None:
    ids = _seed_two_companies(test_db_session)
    csrf = _login(client, "ca-a@example.com", "StrongPass!123")
    base = {
        "base_currency": "INR",
        "timezone": "UTC",
        "fiscal_year_start_month": 4,
        "default_warehouse_id": None,
        "negative_stock_policy": "BLOCK",
        "purchase_order_prefix": "PO",
        "sales_order_prefix": "SO",
        "stock_transfer_prefix": "TR",
    }
    headers = {"X-CSRF-Token": csrf}

    # Invalid currency
    assert client.put("/api/v1/settings/company", json={**base, "base_currency": "ZZZ"}, headers=headers).status_code == 422
    # Invalid timezone
    assert client.put("/api/v1/settings/company", json={**base, "timezone": "Mars/Olympus"}, headers=headers).status_code == 422
    # Invalid fiscal month
    assert client.put("/api/v1/settings/company", json={**base, "fiscal_year_start_month": 13}, headers=headers).status_code == 422
    # Unsupported negative stock policy
    assert client.put("/api/v1/settings/company", json={**base, "negative_stock_policy": "ALLOW"}, headers=headers).status_code == 422
    # Duplicate prefixes
    assert client.put("/api/v1/settings/company", json={**base, "sales_order_prefix": "PO"}, headers=headers).status_code == 422
    # Invalid prefix chars
    assert client.put("/api/v1/settings/company", json={**base, "purchase_order_prefix": "P-O"}, headers=headers).status_code == 422
    # Inactive warehouse rejected
    assert client.put("/api/v1/settings/company", json={**base, "default_warehouse_id": str(ids["wh_a_inactive"])}, headers=headers).status_code == 422
    # Cross-company warehouse rejected
    assert client.put("/api/v1/settings/company", json={**base, "default_warehouse_id": str(ids["wh_b1"])}, headers=headers).status_code == 422


def test_rbac_blocks_warehouse_manager_and_staff_and_allows_superadmin(
    client: TestClient, test_db_session: Session
) -> None:
    ids = _seed_two_companies(test_db_session)

    # Warehouse Manager blocked
    wm_csrf = _login(client, "wm-a@example.com", "StrongPass!123")
    assert client.get("/api/v1/settings/company").status_code == 403
    assert (
        client.put(
            "/api/v1/settings/company",
            json={
                "base_currency": "USD",
                "timezone": "UTC",
                "fiscal_year_start_month": 1,
                "default_warehouse_id": None,
                "negative_stock_policy": "BLOCK",
                "purchase_order_prefix": "PO",
                "sales_order_prefix": "SO",
                "stock_transfer_prefix": "TR",
            },
            headers={"X-CSRF-Token": wm_csrf},
        ).status_code
        == 403
    )

    # Warehouse Staff blocked
    ws_csrf = _login(client, "ws-a@example.com", "StrongPass!123")
    assert client.get("/api/v1/settings/company").status_code == 403
    assert client.put("/api/v1/settings/company", json={}, headers={"X-CSRF-Token": ws_csrf}).status_code == 403

    # Super Admin requires explicit company_id, and can manage both companies
    sa_csrf = _login(client, TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD)
    assert client.get("/api/v1/settings/company").status_code == 422
    r_a = client.get(f"/api/v1/settings/company/{ids['co_a']}")
    r_b = client.get(f"/api/v1/settings/company/{ids['co_b']}")
    assert r_a.status_code == 200 and r_b.status_code == 200
    assert (
        client.put(
            "/api/v1/settings/company",
            json={
                "company_id": str(ids["co_b"]),
                "base_currency": "EUR",
                "timezone": "Europe/Berlin",
                "fiscal_year_start_month": 1,
                "default_warehouse_id": str(ids["wh_b1"]),
                "negative_stock_policy": "BLOCK",
                "purchase_order_prefix": "BPO",
                "sales_order_prefix": "BSO",
                "stock_transfer_prefix": "BTR",
            },
            headers={"X-CSRF-Token": sa_csrf},
        ).status_code
        == 200
    )


def test_new_transactions_inherit_updated_currency_and_prefixes(
    client: TestClient, test_db_session: Session
) -> None:
    ids = _seed_two_companies(test_db_session)
    csrf = _login(client, "ca-a@example.com", "StrongPass!123")
    headers = {"X-CSRF-Token": csrf}

    # Create PO before changing settings -> uses default PO-000001 and INR
    po1 = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": str(ids["sup_a"]),
            "warehouse_id": str(ids["wh_a1"]),
            "po_date": str(date.today()),
            "lines": [
                {
                    "product_id": str(ids["prod_a"]),
                    "ordered_qty": "10",
                    "unit_price": "5.00",
                }
            ],
        },
        headers=headers,
    )
    assert po1.status_code == 201, po1.text
    assert po1.json()["po_number"] == "PO-000001"
    assert po1.json()["currency_code"] == "INR"

    # Update settings
    upd = client.put(
        "/api/v1/settings/company",
        json={
            "base_currency": "USD",
            "timezone": "America/New_York",
            "fiscal_year_start_month": 1,
            "default_warehouse_id": str(ids["wh_a1"]),
            "negative_stock_policy": "BLOCK",
            "purchase_order_prefix": "PRO",
            "sales_order_prefix": "SAL",
            "stock_transfer_prefix": "XFR",
        },
        headers=headers,
    )
    assert upd.status_code == 200, upd.text

    # New PO inherits PRO-000002 and USD
    po2 = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": str(ids["sup_a"]),
            "warehouse_id": str(ids["wh_a1"]),
            "po_date": str(date.today()),
            "lines": [
                {
                    "product_id": str(ids["prod_a"]),
                    "ordered_qty": "5",
                    "unit_price": "12.00",
                }
            ],
        },
        headers=headers,
    )
    assert po2.status_code == 201, po2.text
    assert po2.json()["po_number"] == "PRO-000002"
    assert po2.json()["currency_code"] == "USD"

    # Existing PO remains untouched
    po1_recheck = client.get(f"/api/v1/purchase-orders/{po1.json()['id']}")
    assert po1_recheck.status_code == 200
    assert po1_recheck.json()["po_number"] == "PO-000001"
    assert po1_recheck.json()["currency_code"] == "INR"

    # New SO inherits SAL-000001 and USD
    so1 = client.post(
        "/api/v1/sales-orders",
        json={
            "customer_id": str(ids["cust_a"]),
            "warehouse_id": str(ids["wh_a1"]),
            "order_date": str(date.today()),
            "lines": [
                {
                    "product_id": str(ids["prod_a"]),
                    "ordered_qty": "3",
                    "unit_price": "20.00",
                }
            ],
        },
        headers=headers,
    )
    assert so1.status_code == 201, so1.text
    assert so1.json()["so_number"] == "SAL-000001"
    assert so1.json()["currency_code"] == "USD"

    # New Stock Transfer inherits XFR-000001
    tr1 = client.post(
        "/api/v1/stock-transfers",
        json={
            "source_warehouse_id": str(ids["wh_a1"]),
            "destination_warehouse_id": str(ids["wh_a2"]),
            "transfer_date": str(date.today()),
            "lines": [
                {
                    "product_id": str(ids["prod_a"]),
                    "requested_qty": "2",
                }
            ],
        },
        headers=headers,
    )
    assert tr1.status_code == 201, tr1.text
    assert tr1.json()["transfer_number"] == "XFR-000001"
