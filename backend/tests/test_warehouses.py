from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Company, User, Warehouse
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _login(client: TestClient, email: str = TEST_ADMIN_EMAIL, password: str = TEST_ADMIN_PASSWORD) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


def test_unauthenticated_warehouse_endpoints_return_401(client: TestClient) -> None:
    assert client.get("/api/v1/warehouses").status_code == 401
    assert (
        client.post(
            "/api/v1/warehouses",
            json={"name": "Main Hub", "code": "WH-01"},
        ).status_code
        == 401
    )


def _primary_company_id(test_db_session: Session) -> str:
    company = test_db_session.scalar(select(Company).limit(1))
    assert company is not None
    return str(company.id)


def test_regular_user_cannot_manage_warehouses(
    client: TestClient, test_db_session: Session
) -> None:
    company_id = _primary_company_id(test_db_session)
    admin_csrf = _login(client)
    wh = client.post(
        "/api/v1/warehouses",
        json={"company_id": company_id, "name": "Seed Hub", "code": "SEED-WH"},
        headers={"X-CSRF-Token": admin_csrf},
    ).json()
    create_user = client.post(
        "/api/v1/users",
        json={
            "full_name": "Regular User",
            "email": "regular@northstar-test.com",
            "password": "UserPassword123",
            "role": "warehouse_staff",
            "company_id": company_id,
            "warehouse_ids": [wh["id"]],
        },
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert create_user.status_code == 201
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": admin_csrf})

    user_csrf = _login(client, "regular@northstar-test.com", "UserPassword123")
    listed = client.get("/api/v1/warehouses")
    assert listed.status_code == 200
    assert [w["id"] for w in listed.json()] == [wh["id"]]
    assert (
        client.post(
            "/api/v1/warehouses",
            json={"name": "Blocked Hub", "code": "WH-99"},
            headers={"X-CSRF-Token": user_csrf},
        ).status_code
        == 403
    )


def test_superadmin_creates_edits_and_toggles_warehouses(
    client: TestClient, test_db_session: Session
) -> None:
    company_id = _primary_company_id(test_db_session)
    csrf = _login(client)

    # Create first warehouse with description
    create_1 = client.post(
        "/api/v1/warehouses",
        json={
            "company_id": company_id,
            "name": "Central Distribution Hub",
            "code": "wh-central-01",
            "address": "450 Industrial Pkwy, Austin, TX",
            "description": "Primary pallet storage and outbound staging.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert create_1.status_code == 201
    wh_1 = create_1.json()
    assert wh_1["code"] == "WH-CENTRAL-01"
    assert wh_1["description"] == "Primary pallet storage and outbound staging."
    assert wh_1["is_active"] is True

    # Create second warehouse
    create_2 = client.post(
        "/api/v1/warehouses",
        json={
            "company_id": company_id,
            "name": "East Coast Depot",
            "code": "WH-EAST-01",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert create_2.status_code == 201

    # Duplicate code within same company -> 409
    dup = client.post(
        "/api/v1/warehouses",
        json={"company_id": company_id, "name": "Duplicate Code WH", "code": "WH-CENTRAL-01"},
        headers={"X-CSRF-Token": csrf},
    )
    assert dup.status_code == 409

    # Edit warehouse including description
    edit_resp = client.put(
        f"/api/v1/warehouses/{wh_1['id']}",
        json={
            "name": "Central Distribution Hub Updated",
            "code": "WH-CENTRAL-01",
            "address": "460 Industrial Pkwy, Austin, TX",
            "description": "Expanded cold-chain and pallet racks.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert edit_resp.status_code == 200
    edited = edit_resp.json()
    assert edited["name"] == "Central Distribution Hub Updated"
    assert edited["description"] == "Expanded cold-chain and pallet racks."

    # Deactivate and reactivate
    deact = client.patch(
        f"/api/v1/warehouses/{wh_1['id']}/status",
        json={"is_active": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    react = client.patch(
        f"/api/v1/warehouses/{wh_1['id']}/status",
        json={"is_active": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert react.status_code == 200
    assert react.json()["is_active"] is True

    # No DELETE endpoint exists
    assert (
        client.delete(
            f"/api/v1/warehouses/{wh_1['id']}",
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 405
    )

    # List returns both company warehouses
    listed = client.get("/api/v1/warehouses")
    assert listed.status_code == 200
    assert len(listed.json()) == 2


def test_warehouse_validation_rejects_blank_and_invalid_code(
    client: TestClient, test_db_session: Session
) -> None:
    company_id = _primary_company_id(test_db_session)
    csrf = _login(client)

    assert (
        client.post(
            "/api/v1/warehouses",
            json={"company_id": company_id, "name": "   ", "code": "WH-01"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/warehouses",
            json={"company_id": company_id, "name": "Bad Code", "code": "WH 01!"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )


def test_company_isolation_prevents_cross_company_warehouse_access(
    client: TestClient, test_db_session: Session
) -> None:
    primary_company_id = _primary_company_id(test_db_session)
    other_company = Company(code="OTHER-LOGISTICS", name="Other Logistics", slug="other-logistics", is_active=True)
    test_db_session.add(other_company)
    test_db_session.flush()

    primary_ca = User(
        company_id=test_db_session.scalar(select(Company).limit(1)).id,
        email="ca@northstar-test.com",
        full_name="Primary Company Admin",
        password_hash=hash_password("PrimaryAdmin123"),
        role="company_admin",
        is_active=True,
    )
    other_admin = User(
        company_id=other_company.id,
        email="admin@other-logistics.com",
        full_name="Other Admin",
        password_hash=hash_password("OtherAdmin123"),
        role="company_admin",
        is_active=True,
    )
    other_wh = Warehouse(
        company_id=other_company.id,
        name="Other Company Warehouse",
        code="WH-SHARED-01",
        description="Belongs to another company.",
        is_active=True,
    )
    test_db_session.add_all([primary_ca, other_admin, other_wh])
    test_db_session.commit()

    # Super Admin can list across all companies and filter by company_id
    super_csrf = _login(client)
    assert len(client.get("/api/v1/warehouses").json()) == 1
    assert len(client.get(f"/api/v1/warehouses?company_id={primary_company_id}").json()) == 0
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": super_csrf})

    # Company Admin is strictly isolated to primary company
    csrf = _login(client, "ca@northstar-test.com", "PrimaryAdmin123")

    # Same code is allowed in the authenticated user's own company
    own_wh = client.post(
        "/api/v1/warehouses",
        json={"name": "Our Shared Code WH", "code": "WH-SHARED-01"},
        headers={"X-CSRF-Token": csrf},
    )
    assert own_wh.status_code == 201

    # List must NOT include the other company's warehouse
    listed = client.get("/api/v1/warehouses").json()
    assert len(listed) == 1
    assert listed[0]["id"] != str(other_wh.id)

    # Editing or toggling another company's warehouse returns 404
    assert (
        client.put(
            f"/api/v1/warehouses/{other_wh.id}",
            json={"name": "Hacked", "code": "WH-SHARED-01"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/warehouses/{other_wh.id}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )
