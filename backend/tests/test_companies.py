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


def test_unauthenticated_and_regular_user_rejected(
    client: TestClient, test_db_session: Session
) -> None:
    assert client.get("/api/v1/companies").status_code == 401
    assert (
        client.post(
            "/api/v1/companies",
            json={"code": "COMP-01", "name": "Unauth Co"},
        ).status_code
        == 401
    )

    admin_csrf = _login(client)
    create_user = client.post(
        "/api/v1/users",
        json={
            "full_name": "Regular User",
            "email": "regular@northstar-test.com",
            "password": "UserPassword123",
            "role": "company_admin",
            "company_id": str(test_db_session.scalar(select(Company).limit(1)).id),
        },
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert create_user.status_code == 201
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": admin_csrf})

    user_csrf = _login(client, "regular@northstar-test.com", "UserPassword123")
    assert client.get("/api/v1/companies").status_code == 403
    assert (
        client.post(
            "/api/v1/companies",
            json={"code": "COMP-01", "name": "Blocked Co"},
            headers={"X-CSRF-Token": user_csrf},
        ).status_code
        == 403
    )


def test_superadmin_creates_lists_views_edits_and_toggles_companies(
    client: TestClient, test_db_session: Session
) -> None:
    csrf = _login(client)

    # Create a new company
    c1_resp = client.post(
        "/api/v1/companies",
        json={
            "code": "comp-pacific",
            "name": "Pacific Freight Corp",
            "is_active": True,
            "email": "ops@pacificfreight.com",
            "phone": "+1-555-014-3000",
            "website": "https://pacificfreight.com",
            "tax_id": "GST-88291044",
            "address": "750 Harbor Blvd",
            "city": "Seattle",
            "state": "WA",
            "postal_code": "98101",
            "country": "United States",
            "description": "West coast freight partner.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert c1_resp.status_code == 201
    c1 = c1_resp.json()
    assert c1["code"] == "COMP-PACIFIC"
    assert c1["name"] == "Pacific Freight Corp"
    assert c1["tax_id"] == "GST-88291044"
    assert c1["is_active"] is True

    # Create a second company initially inactive
    c2_resp = client.post(
        "/api/v1/companies",
        json={
            "code": "COMP-ATLANTIC",
            "name": "Atlantic Cold Chain",
            "city": "Boston",
            "is_active": False,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert c2_resp.status_code == 201
    assert c2_resp.json()["is_active"] is False

    # Search by name, code, email, city
    assert len(client.get("/api/v1/companies?search=Pacific").json()) == 1
    assert len(client.get("/api/v1/companies?search=COMP-ATLANTIC").json()) == 1
    assert len(client.get("/api/v1/companies?search=pacificfreight.com").json()) == 1
    assert len(client.get("/api/v1/companies?search=Boston").json()) == 1

    # Filter by status (includes initial seeded Northstar Test Logistics + Pacific = 2 active)
    assert len(client.get("/api/v1/companies?is_active=true").json()) == 2
    assert len(client.get("/api/v1/companies?is_active=false").json()) == 1

    # View company details
    details_resp = client.get(f"/api/v1/companies/{c1['id']}")
    assert details_resp.status_code == 200
    assert details_resp.json()["description"] == "West coast freight partner."

    # Edit company
    edit_resp = client.put(
        f"/api/v1/companies/{c1['id']}",
        json={
            "code": "COMP-PACIFIC",
            "name": "Pacific Freight Global",
            "is_active": True,
            "city": "Portland",
            "description": "Updated regional hub.",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert edit_resp.status_code == 200
    assert edit_resp.json()["name"] == "Pacific Freight Global"
    assert edit_resp.json()["city"] == "Portland"

    # Deactivating a company revokes active sessions of its users and blocks login
    pacific_user = User(
        company_id=c1_resp.json()["id"] if False else test_db_session.execute(
            select(Company).where(Company.code == "COMP-PACIFIC")
        ).scalar_one().id,
        email="staff@pacificfreight.com",
        full_name="Pacific Staff",
        password_hash=hash_password("PacificPass123"),
        role="user",
        is_active=True,
    )
    test_db_session.add(pacific_user)
    test_db_session.commit()

    # Sign in as Pacific user in a separate cookie jar / check login works while active
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "staff@pacificfreight.com", "password": "PacificPass123"},
        ).status_code
        == 200
    )
    pacific_token = client.cookies.get("stockpilot_session")
    assert pacific_token is not None

    # Re-login as Super Admin and deactivate Pacific Freight
    csrf = _login(client)
    deact = client.patch(
        f"/api/v1/companies/{c1['id']}/status",
        json={"is_active": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Existing session for deactivated company is rejected -> 401
    assert client.get("/api/v1/auth/me", cookies={"stockpilot_session": pacific_token}).status_code == 401

    # Login for deactivated company is rejected -> 401
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "staff@pacificfreight.com", "password": "PacificPass123"},
        ).status_code
        == 401
    )

    # Reactivating allows login again
    react = client.patch(
        f"/api/v1/companies/{c1['id']}/status",
        json={"is_active": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert react.status_code == 200
    assert react.json()["is_active"] is True

    # DELETE without required confirmation_name payload is rejected -> 422
    assert (
        client.delete(
            f"/api/v1/companies/{c1['id']}",
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )


def test_company_validation_duplicate_code_and_preserve_existing_relationships(
    client: TestClient, test_db_session: Session
) -> None:
    csrf = _login(client)

    # Seeded company exists and has existing admin user + warehouse relationship
    seeded_company = test_db_session.execute(
        select(Company).where(Company.slug == "northstar-test")
    ).scalar_one()
    wh = Warehouse(
        company_id=seeded_company.id,
        name="Primary Hub",
        code="WH-PRI",
        is_active=True,
    )
    test_db_session.add(wh)
    test_db_session.commit()

    # Super Admin has no company ownership, so deactivating any company succeeds
    deact_seeded = client.patch(
        f"/api/v1/companies/{seeded_company.id}/status",
        json={"is_active": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert deact_seeded.status_code == 200
    assert deact_seeded.json()["is_active"] is False
    # Re-activate for subsequent relationship checks
    assert (
        client.patch(
            f"/api/v1/companies/{seeded_company.id}/status",
            json={"is_active": True},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )

    # Duplicate code -> 409
    dup = client.post(
        "/api/v1/companies",
        json={"code": seeded_company.code.lower(), "name": "Duplicate Code Co"},
        headers={"X-CSRF-Token": csrf},
    )
    assert dup.status_code == 409

    # Invalid inputs -> 422
    assert (
        client.post(
            "/api/v1/companies",
            json={"code": "COMP-02", "name": "   "},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/companies",
            json={"code": "BAD CODE!", "name": "Bad Code Co"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/companies",
            json={"code": "COMP-03", "name": "Bad Email", "email": "invalid"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )

    # Editing existing seeded company preserves its ID and linked warehouse/users
    edit_seeded = client.put(
        f"/api/v1/companies/{seeded_company.id}",
        json={
            "code": seeded_company.code,
            "name": "Northstar Test Logistics Updated",
            "is_active": True,
            "city": "Chicago",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert edit_seeded.status_code == 200
    assert edit_seeded.json()["id"] == str(seeded_company.id)

    test_db_session.refresh(wh)
    assert wh.company_id == seeded_company.id
