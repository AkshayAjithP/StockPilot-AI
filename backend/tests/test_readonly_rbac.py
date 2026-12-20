from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Company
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


def test_warehouse_manager_and_staff_readonly_master_data_access(
    client: TestClient, test_db_session: Session
) -> None:
    co_a = test_db_session.scalar(select(Company).limit(1))
    assert co_a is not None
    co_a_id = str(co_a.id)

    super_csrf = _login(client)

    co_b = client.post(
        "/api/v1/companies",
        json={"code": "CO-B-RO", "name": "Company B ReadOnly", "is_active": True},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    co_b_id = co_b["id"]

    # Company A warehouses, category, product, supplier
    wh_a1 = client.post(
        "/api/v1/warehouses",
        json={"company_id": co_a_id, "name": "Hub A1", "code": "WH-A1"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    wh_a2 = client.post(
        "/api/v1/warehouses",
        json={"company_id": co_a_id, "name": "Hub A2", "code": "WH-A2"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    cat_a = client.post(
        "/api/v1/categories",
        json={"company_id": co_a_id, "name": "Cat A", "code": "CATA"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    prod_a = client.post(
        "/api/v1/products",
        json={
            "company_id": co_a_id,
            "name": "Prod A",
            "sku": "PRODA-1",
            "category_id": cat_a["id"],
            "unit_of_measure": "Piece (pcs)",
        },
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    sup_a = client.post(
        "/api/v1/suppliers",
        json={"company_id": co_a_id, "code": "SUPA", "name": "Supplier A"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()

    # Company B records (must never be visible to Company A manager/staff)
    wh_b = client.post(
        "/api/v1/warehouses",
        json={"company_id": co_b_id, "name": "Hub B", "code": "WH-B"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    cat_b = client.post(
        "/api/v1/categories",
        json={"company_id": co_b_id, "name": "Cat B", "code": "CATB"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    prod_b = client.post(
        "/api/v1/products",
        json={
            "company_id": co_b_id,
            "name": "Prod B",
            "sku": "PRODB-1",
            "category_id": cat_b["id"],
            "unit_of_measure": "Piece (pcs)",
        },
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    sup_b = client.post(
        "/api/v1/suppliers",
        json={"company_id": co_b_id, "code": "SUPB", "name": "Supplier B"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()

    # Create Warehouse Manager assigned ONLY to wh_a1
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Manager A1",
                "email": "mgr.a1@northstar-test.com",
                "password": "UserPassword123",
                "role": "warehouse_manager",
                "company_id": co_a_id,
                "warehouse_ids": [wh_a1["id"]],
            },
            headers={"X-CSRF-Token": super_csrf},
        ).status_code
        == 201
    )

    # Create Warehouse Staff assigned ONLY to wh_a2
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Staff A2",
                "email": "staff.a2@northstar-test.com",
                "password": "UserPassword123",
                "role": "warehouse_staff",
                "company_id": co_a_id,
                "warehouse_ids": [wh_a2["id"]],
            },
            headers={"X-CSRF-Token": super_csrf},
        ).status_code
        == 201
    )
    _logout(client, super_csrf)

    # --- Warehouse Manager checks ---
    wm_csrf = _login(client, "mgr.a1@northstar-test.com", "UserPassword123")

    # Warehouses: assigned only (list & detail), unassigned & cross-company -> 404
    assert [w["id"] for w in client.get("/api/v1/warehouses").json()] == [wh_a1["id"]]
    assert [w["id"] for w in client.get(f"/api/v1/warehouses?company_id={co_b_id}").json()] == [wh_a1["id"]]
    assert client.get(f"/api/v1/warehouses/{wh_a1['id']}").status_code == 200
    assert client.get(f"/api/v1/warehouses/{wh_a2['id']}").status_code == 404
    assert client.get(f"/api/v1/warehouses/{wh_b['id']}").status_code == 404

    # Categories, Products, Suppliers: own company read-only, cross-company -> 404
    assert [c["id"] for c in client.get("/api/v1/categories").json()] == [cat_a["id"]]
    assert client.get(f"/api/v1/categories/{cat_a['id']}").status_code == 200
    assert client.get(f"/api/v1/categories/{cat_b['id']}").status_code == 404

    assert [p["id"] for p in client.get("/api/v1/products").json()] == [prod_a["id"]]
    assert client.get(f"/api/v1/products/{prod_a['id']}").status_code == 200
    assert client.get(f"/api/v1/products/{prod_b['id']}").status_code == 404

    assert [s["id"] for s in client.get("/api/v1/suppliers").json()] == [sup_a["id"]]
    assert client.get(f"/api/v1/suppliers/{sup_a['id']}").status_code == 200
    assert client.get(f"/api/v1/suppliers/{sup_b['id']}").status_code == 404

    # Companies & all mutations -> 403
    assert client.get("/api/v1/companies").status_code == 403
    assert client.post("/api/v1/warehouses", json={"name": "X", "code": "X"}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403
    assert client.put(f"/api/v1/warehouses/{wh_a1['id']}", json={"name": "X", "code": "WH-A1"}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403
    assert client.patch(f"/api/v1/warehouses/{wh_a1['id']}/status", json={"is_active": False}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403
    assert client.post("/api/v1/categories", json={"name": "X", "code": "X"}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403
    assert client.patch(f"/api/v1/categories/{cat_a['id']}/status", json={"is_active": False}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403
    assert client.post("/api/v1/products", json={}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403
    assert client.post("/api/v1/products/generate-sku", json={}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403
    assert client.patch(f"/api/v1/products/{prod_a['id']}/status", json={"is_active": False}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403
    assert client.post("/api/v1/suppliers", json={"name": "X", "code": "X"}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403
    assert client.patch(f"/api/v1/suppliers/{sup_a['id']}/status", json={"is_active": False}, headers={"X-CSRF-Token": wm_csrf}).status_code == 403

    _logout(client, wm_csrf)

    # --- Warehouse Staff checks ---
    ws_csrf = _login(client, "staff.a2@northstar-test.com", "UserPassword123")

    # Warehouses: assigned only (wh_a2), unassigned (wh_a1) & cross-company -> 404
    assert [w["id"] for w in client.get("/api/v1/warehouses").json()] == [wh_a2["id"]]
    assert client.get(f"/api/v1/warehouses/{wh_a2['id']}").status_code == 200
    assert client.get(f"/api/v1/warehouses/{wh_a1['id']}").status_code == 404
    assert client.get(f"/api/v1/warehouses/{wh_b['id']}").status_code == 404

    # Categories & Products: own company read-only, cross-company -> 404
    assert [c["id"] for c in client.get("/api/v1/categories").json()] == [cat_a["id"]]
    assert client.get(f"/api/v1/categories/{cat_b['id']}").status_code == 404
    assert [p["id"] for p in client.get("/api/v1/products").json()] == [prod_a["id"]]
    assert client.get(f"/api/v1/products/{prod_b['id']}").status_code == 404

    # Suppliers & Companies: completely blocked (403)
    assert client.get("/api/v1/suppliers").status_code == 403
    assert client.get(f"/api/v1/suppliers/{sup_a['id']}").status_code == 403
    assert client.get("/api/v1/companies").status_code == 403

    # All mutations -> 403
    assert client.post("/api/v1/warehouses", json={"name": "X", "code": "X"}, headers={"X-CSRF-Token": ws_csrf}).status_code == 403
    assert client.post("/api/v1/categories", json={"name": "X", "code": "X"}, headers={"X-CSRF-Token": ws_csrf}).status_code == 403
    assert client.post("/api/v1/products", json={}, headers={"X-CSRF-Token": ws_csrf}).status_code == 403
    assert client.post("/api/v1/suppliers", json={"name": "X", "code": "X"}, headers={"X-CSRF-Token": ws_csrf}).status_code == 403
