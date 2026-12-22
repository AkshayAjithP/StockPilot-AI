from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Category, Company, User
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _login(client: TestClient, email: str = TEST_ADMIN_EMAIL, password: str = TEST_ADMIN_PASSWORD) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


def test_unauthenticated_category_endpoints_return_401(client: TestClient) -> None:
    assert client.get("/api/v1/categories").status_code == 401
    assert (
        client.post(
            "/api/v1/categories",
            json={"name": "Electronics", "code": "ELEC"},
        ).status_code
        == 401
    )


def _primary_company_id(test_db_session: Session) -> str:
    company = test_db_session.scalar(select(Company).limit(1))
    assert company is not None
    return str(company.id)


def test_regular_user_cannot_manage_categories(
    client: TestClient, test_db_session: Session
) -> None:
    company_id = _primary_company_id(test_db_session)
    admin_csrf = _login(client)
    wh = client.post(
        "/api/v1/warehouses",
        json={"company_id": company_id, "name": "Seed Hub", "code": "SEED-CAT-WH"},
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
    assert client.get("/api/v1/categories").status_code == 200
    assert (
        client.post(
            "/api/v1/categories",
            json={"name": "Blocked Category", "code": "BLK"},
            headers={"X-CSRF-Token": user_csrf},
        ).status_code
        == 403
    )


def test_superadmin_creates_edits_and_toggles_categories(
    client: TestClient, test_db_session: Session
) -> None:
    company_id = _primary_company_id(test_db_session)
    csrf = _login(client)

    # Create category (lowercase code normalized to uppercase)
    create_1 = client.post(
        "/api/v1/categories",
        json={
            "company_id": company_id,
            "name": "Electronics",
            "code": "cat-elec",
            "description": "Consumer and industrial electronic items.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert create_1.status_code == 201
    cat_1 = create_1.json()
    assert cat_1["code"] == "CAT-ELEC"
    assert cat_1["description"] == "Consumer and industrial electronic items."
    assert cat_1["is_active"] is True

    # Create second category without description
    create_2 = client.post(
        "/api/v1/categories",
        json={"company_id": company_id, "name": "Packaging", "code": "CAT-PKG"},
        headers={"X-CSRF-Token": csrf},
    )
    assert create_2.status_code == 201
    assert create_2.json()["description"] is None

    # Duplicate code within same company -> 409
    dup = client.post(
        "/api/v1/categories",
        json={"company_id": company_id, "name": "Duplicate Elec", "code": "cat-elec"},
        headers={"X-CSRF-Token": csrf},
    )
    assert dup.status_code == 409

    # Edit category including description
    edit_resp = client.put(
        f"/api/v1/categories/{cat_1['id']}",
        json={
            "name": "Electronics & Hardware",
            "code": "CAT-ELEC",
            "description": "Hardware, cables, and electronic components.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert edit_resp.status_code == 200
    edited = edit_resp.json()
    assert edited["name"] == "Electronics & Hardware"
    assert edited["description"] == "Hardware, cables, and electronic components."

    # Deactivate and reactivate
    deact = client.patch(
        f"/api/v1/categories/{cat_1['id']}/status",
        json={"is_active": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    react = client.patch(
        f"/api/v1/categories/{cat_1['id']}/status",
        json={"is_active": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert react.status_code == 200
    assert react.json()["is_active"] is True

    # G-19 safe delete removes empty leaf categories
    assert (
        client.delete(
            f"/api/v1/categories/{cat_1['id']}",
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 204
    )

    listed = client.get("/api/v1/categories")
    assert listed.status_code == 200
    assert len(listed.json()) == 1


def test_category_validation_rejects_blank_and_invalid_code(
    client: TestClient, test_db_session: Session
) -> None:
    company_id = _primary_company_id(test_db_session)
    csrf = _login(client)

    assert (
        client.post(
            "/api/v1/categories",
            json={"company_id": company_id, "name": "   ", "code": "CAT-01"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/categories",
            json={"company_id": company_id, "name": "Bad Code", "code": "CAT 01!"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )


def test_company_isolation_prevents_cross_company_category_access(
    client: TestClient, test_db_session: Session
) -> None:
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
    other_cat = Category(
        company_id=other_company.id,
        name="Other Company Category",
        code="CAT-SHARED",
        description="Belongs to another company.",
        is_active=True,
    )
    test_db_session.add_all([primary_ca, other_admin, other_cat])
    test_db_session.commit()

    csrf = _login(client, "ca@northstar-test.com", "PrimaryAdmin123")

    # Same code is allowed in own company
    own_cat = client.post(
        "/api/v1/categories",
        json={"name": "Our Shared Code Cat", "code": "CAT-SHARED"},
        headers={"X-CSRF-Token": csrf},
    )
    assert own_cat.status_code == 201

    # List excludes other company's category
    listed = client.get("/api/v1/categories").json()
    assert len(listed) == 1
    assert listed[0]["id"] != str(other_cat.id)

    # Editing or toggling other company's category returns 404
    assert (
        client.put(
            f"/api/v1/categories/{other_cat.id}",
            json={"name": "Tampered", "code": "CAT-SHARED"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/categories/{other_cat.id}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )
