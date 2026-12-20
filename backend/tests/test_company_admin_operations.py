import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Category, Company, Product, Supplier, User, Warehouse
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _login(
    client: TestClient,
    email: str = TEST_ADMIN_EMAIL,
    password: str = TEST_ADMIN_PASSWORD,
) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


def _logout(client: TestClient, csrf: str) -> None:
    resp = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 200


def test_company_admin_manages_own_company_master_data_and_is_isolated(
    client: TestClient, test_db_session: Session
) -> None:
    primary_co = test_db_session.scalar(select(Company).limit(1))
    assert primary_co is not None

    super_csrf = _login(client)

    # Super Admin creates Company B and records in Company A (primary_co)
    comp_b = client.post(
        "/api/v1/companies",
        json={"code": "PAC-B", "name": "Pacific B Corp", "is_active": True},
        headers={"X-CSRF-Token": super_csrf},
    )
    assert comp_b.status_code == 201
    comp_b_id = comp_b.json()["id"]

    wh_a = client.post(
        "/api/v1/warehouses",
        json={"company_id": str(primary_co.id), "name": "Alpha Hub", "code": "WH-ALPHA"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    cat_a = client.post(
        "/api/v1/categories",
        json={"company_id": str(primary_co.id), "name": "Alpha Electronics", "code": "ALPH"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    prod_a = client.post(
        "/api/v1/products",
        json={
            "company_id": str(primary_co.id),
            "name": "Alpha Router",
            "sku": "SKU-ALPHA-1",
            "category_id": cat_a["id"],
            "unit_of_measure": "Piece (pcs)",
        },
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    sup_a = client.post(
        "/api/v1/suppliers",
        json={"company_id": str(primary_co.id), "code": "SUP-ALPHA", "name": "Alpha Supply Co"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()

    # Create Company Admin for Company B
    ca_b = client.post(
        "/api/v1/users",
        json={
            "full_name": "Pacific Admin",
            "email": "admin@pacific-b.com",
            "password": "UserPassword123",
            "role": "company_admin",
            "company_id": comp_b_id,
        },
        headers={"X-CSRF-Token": super_csrf},
    )
    assert ca_b.status_code == 201
    _logout(client, super_csrf)

    # Login as Company Admin of Company B
    ca_csrf = _login(client, "admin@pacific-b.com", "UserPassword123")

    # Cannot access Super Admin-only Companies API
    assert client.get("/api/v1/companies").status_code == 403

    # Lists only Company B records (empty initially, never Company A's records)
    assert client.get("/api/v1/warehouses").json() == []
    assert client.get("/api/v1/categories").json() == []
    assert client.get("/api/v1/products").json() == []
    assert client.get("/api/v1/suppliers").json() == []

    # Creates Warehouse, Category, Product (with generate-sku), and Supplier in Company B
    # Even if an extra company_id is sent in payload, it is ignored / scoped to Company B
    wh_b_resp = client.post(
        "/api/v1/warehouses",
        json={
            "name": "Pacific Hub",
            "code": "WH-PAC-1",
            "company_id": str(primary_co.id),
        },
        headers={"X-CSRF-Token": ca_csrf},
    )
    assert wh_b_resp.status_code == 201
    wh_b = wh_b_resp.json()
    db_wh_b = test_db_session.scalar(select(Warehouse).where(Warehouse.id == uuid.UUID(wh_b["id"])))
    assert db_wh_b is not None and str(db_wh_b.company_id) == comp_b_id

    cat_b_resp = client.post(
        "/api/v1/categories",
        json={"name": "Pacific Hardware", "code": "PACHW"},
        headers={"X-CSRF-Token": ca_csrf},
    )
    assert cat_b_resp.status_code == 201
    cat_b = cat_b_resp.json()
    db_cat_b = test_db_session.scalar(select(Category).where(Category.id == uuid.UUID(cat_b["id"])))
    assert db_cat_b is not None and str(db_cat_b.company_id) == comp_b_id

    sku_resp = client.post(
        "/api/v1/products/generate-sku",
        json={"category_id": cat_b["id"]},
        headers={"X-CSRF-Token": ca_csrf},
    )
    assert sku_resp.status_code == 200
    generated_sku = sku_resp.json()["sku"]

    prod_b_resp = client.post(
        "/api/v1/products",
        json={
            "name": "Pacific Switch",
            "sku": generated_sku,
            "category_id": cat_b["id"],
            "unit_of_measure": "Piece (pcs)",
        },
        headers={"X-CSRF-Token": ca_csrf},
    )
    assert prod_b_resp.status_code == 201
    prod_b = prod_b_resp.json()
    db_prod_b = test_db_session.scalar(select(Product).where(Product.id == uuid.UUID(prod_b["id"])))
    assert db_prod_b is not None and str(db_prod_b.company_id) == comp_b_id

    sup_b_resp = client.post(
        "/api/v1/suppliers",
        json={"code": "SUP-PAC", "name": "Pacific Vendors"},
        headers={"X-CSRF-Token": ca_csrf},
    )
    assert sup_b_resp.status_code == 201
    sup_b = sup_b_resp.json()
    db_sup_b = test_db_session.scalar(select(Supplier).where(Supplier.id == uuid.UUID(sup_b["id"])))
    assert db_sup_b is not None and str(db_sup_b.company_id) == comp_b_id

    # Can update and toggle status of own Company B records
    assert (
        client.put(
            f"/api/v1/warehouses/{wh_b['id']}",
            json={"name": "Pacific Hub West", "code": "WH-PAC-1"},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/warehouses/{wh_b['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/categories/{cat_b['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/products/{prod_b['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 200
    )
    assert (
        client.patch(
            f"/api/v1/suppliers/{sup_b['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 200
    )

    # Cross-company ID manipulation: Company B admin cannot update or toggle Company A records
    assert (
        client.put(
            f"/api/v1/warehouses/{wh_a['id']}",
            json={"name": "Hijacked", "code": "WH-ALPHA"},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/warehouses/{wh_a['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/categories/{cat_a['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/products/{prod_a['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/suppliers/{sup_a['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 404
    )
    # Cross-company category reference on product create -> 404
    assert (
        client.post(
            "/api/v1/products",
            json={
                "name": "Cross Cat Product",
                "sku": "CROSS-1",
                "category_id": cat_a["id"],
                "unit_of_measure": "Piece (pcs)",
            },
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 404
    )

    # Warehouse Manager created in Company B is still rejected (403) on master-data APIs
    wh_b2 = client.post(
        "/api/v1/warehouses",
        json={"name": "Pacific Hub 2", "code": "WH-PAC-2"},
        headers={"X-CSRF-Token": ca_csrf},
    ).json()
    wm_resp = client.post(
        "/api/v1/users",
        json={
            "full_name": "Pacific Manager",
            "email": "wm@pacific-b.com",
            "password": "UserPassword123",
            "role": "warehouse_manager",
            "warehouse_ids": [wh_b2["id"]],
        },
        headers={"X-CSRF-Token": ca_csrf},
    )
    assert wm_resp.status_code == 201
    _logout(client, ca_csrf)

    wm_csrf = _login(client, "wm@pacific-b.com", "UserPassword123")
    assert [w["id"] for w in client.get("/api/v1/warehouses").json()] == [wh_b2["id"]]
    assert client.get("/api/v1/categories").status_code == 200
    assert client.get("/api/v1/products").status_code == 200
    assert client.get("/api/v1/suppliers").status_code == 200
    assert (
        client.post(
            "/api/v1/warehouses",
            json={"name": "Blocked", "code": "BLK"},
            headers={"X-CSRF-Token": wm_csrf},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/categories",
            json={"name": "Blocked", "code": "BLK"},
            headers={"X-CSRF-Token": wm_csrf},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/products",
            json={},
            headers={"X-CSRF-Token": wm_csrf},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/suppliers",
            json={"name": "Blocked", "code": "BLK"},
            headers={"X-CSRF-Token": wm_csrf},
        ).status_code
        == 403
    )


def test_superadmin_has_null_company_and_platform_wide_master_data_access(
    client: TestClient, test_db_session: Session
) -> None:
    # Seeded Super Admin has NULL company_id
    superadmin = test_db_session.scalar(
        select(User).where(User.email == TEST_ADMIN_EMAIL)
    )
    assert superadmin is not None
    assert superadmin.company_id is None

    # DB check constraint rejects operational role with NULL company_id
    bad_op = User(
        company_id=None,
        email="bad.ca@northstar-test.com",
        full_name="Bad CA",
        password_hash=hash_password("UserPassword123"),
        role="company_admin",
        is_active=True,
    )
    test_db_session.add(bad_op)
    try:
        test_db_session.commit()
        assert False, "Expected IntegrityError for company_admin with NULL company_id"
    except IntegrityError:
        test_db_session.rollback()

    super_csrf = _login(client)
    me = client.get("/api/v1/auth/me").json()
    assert me["user"]["company"] is None

    # Creating superadmin with a company_id is rejected (422)
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Another Super",
                "email": "super2@northstar-test.com",
                "password": "UserPassword123",
                "role": "superadmin",
                "company_id": str(test_db_session.scalar(select(Company).limit(1)).id),
            },
            headers={"X-CSRF-Token": super_csrf},
        ).status_code
        == 422
    )

    # Super Admin creates records across two companies and lists/filters/updates both
    co_a = test_db_session.scalar(select(Company).limit(1))
    assert co_a is not None
    co_b_resp = client.post(
        "/api/v1/companies",
        json={"code": "CO-B-PLAT", "name": "Company B Platform", "is_active": True},
        headers={"X-CSRF-Token": super_csrf},
    )
    assert co_b_resp.status_code == 201
    co_b_id = co_b_resp.json()["id"]

    wh_a = client.post(
        "/api/v1/warehouses",
        json={"company_id": str(co_a.id), "name": "Hub A", "code": "HUB-A"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    wh_b = client.post(
        "/api/v1/warehouses",
        json={"company_id": co_b_id, "name": "Hub B", "code": "HUB-B"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()

    all_whs = client.get("/api/v1/warehouses").json()
    assert {w["id"] for w in all_whs} >= {wh_a["id"], wh_b["id"]}
    filtered_b = client.get(f"/api/v1/warehouses?company_id={co_b_id}").json()
    assert [w["id"] for w in filtered_b] == [wh_b["id"]]

    # Super Admin can toggle status across any company
    assert (
        client.patch(
            f"/api/v1/warehouses/{wh_b['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": super_csrf},
        ).status_code
        == 200
    )
