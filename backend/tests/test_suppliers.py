from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import Company, Supplier, User
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _primary_company_id(test_db_session: Session) -> str:
    company = test_db_session.scalar(select(Company).limit(1))
    assert company is not None
    return str(company.id)


def _login(client: TestClient, email: str = TEST_ADMIN_EMAIL, password: str = TEST_ADMIN_PASSWORD) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


def test_unauthenticated_and_regular_user_rejected(
    client: TestClient, test_db_session: Session
) -> None:
    assert client.get("/api/v1/suppliers").status_code == 401
    assert (
        client.post(
            "/api/v1/suppliers",
            json={"code": "SUP-01", "name": "Unauth Supplier"},
        ).status_code
        == 401
    )

    company_id = _primary_company_id(test_db_session)
    admin_csrf = _login(client)
    wh = client.post(
        "/api/v1/warehouses",
        json={"company_id": company_id, "name": "Seed Hub", "code": "SEED-SUP-WH"},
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
    assert client.get("/api/v1/suppliers").status_code == 403
    assert (
        client.post(
            "/api/v1/suppliers",
            json={"code": "SUP-01", "name": "Blocked Supplier"},
            headers={"X-CSRF-Token": user_csrf},
        ).status_code
        == 403
    )


def test_superadmin_creates_searches_filters_edits_and_toggles_suppliers(
    client: TestClient, test_db_session: Session
) -> None:
    company_id = _primary_company_id(test_db_session)
    csrf = _login(client)

    # Create full supplier record
    s1_resp = client.post(
        "/api/v1/suppliers",
        json={
            "company_id": company_id,
            "code": "sup-apex-01",
            "name": "Apex Industrial Supplies",
            "contact_person": "Priya Nair",
            "email": "orders@apexsupplies.com",
            "phone": "+1-555-010-2000",
            "alternate_phone": "+1-555-010-2001",
            "address": "100 Commerce Way",
            "city": "Austin",
            "state": "TX",
            "postal_code": "78701",
            "country": "United States",
            "tax_id": "TAX-998877",
            "website": "https://apexsupplies.com",
            "notes": "Preferred hardware vendor.",
            "is_active": True,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert s1_resp.status_code == 201
    s1 = s1_resp.json()
    assert s1["code"] == "SUP-APEX-01"
    assert s1["name"] == "Apex Industrial Supplies"
    assert s1["tax_id"] == "TAX-998877"
    assert s1["is_active"] is True

    # Create second supplier initially inactive
    s2_resp = client.post(
        "/api/v1/suppliers",
        json={
            "company_id": company_id,
            "code": "SUP-BETA-02",
            "name": "Beta Packaging Co",
            "email": "sales@betapkg.com",
            "phone": "+1-555-020-3000",
            "is_active": False,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert s2_resp.status_code == 201
    s2 = s2_resp.json()
    assert s2["is_active"] is False

    # Search by name, code, email, phone
    assert len(client.get("/api/v1/suppliers?search=Apex").json()) == 1
    assert len(client.get("/api/v1/suppliers?search=SUP-BETA").json()) == 1
    assert len(client.get("/api/v1/suppliers?search=betapkg.com").json()) == 1
    assert len(client.get("/api/v1/suppliers?search=010-2000").json()) == 1

    # Filter by status
    assert len(client.get("/api/v1/suppliers?is_active=true").json()) == 1
    assert len(client.get("/api/v1/suppliers?is_active=false").json()) == 1

    # Edit supplier details
    edit_resp = client.put(
        f"/api/v1/suppliers/{s1['id']}",
        json={
            "code": "SUP-APEX-01",
            "name": "Apex Industrial Supplies LLC",
            "contact_person": "Priya Nair",
            "email": "procurement@apexsupplies.com",
            "phone": "+1-555-010-2000",
            "city": "Dallas",
            "notes": "Updated lead time: 3 days.",
            "is_active": True,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert edit_resp.status_code == 200
    edited = edit_resp.json()
    assert edited["name"] == "Apex Industrial Supplies LLC"
    assert edited["city"] == "Dallas"
    assert edited["notes"] == "Updated lead time: 3 days."

    # Deactivate and reactivate via status endpoint
    deact = client.patch(
        f"/api/v1/suppliers/{s1['id']}/status",
        json={"is_active": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    react = client.patch(
        f"/api/v1/suppliers/{s1['id']}/status",
        json={"is_active": True},
        headers={"X-CSRF-Token": csrf},
    )
    assert react.status_code == 200
    assert react.json()["is_active"] is True

    # No DELETE endpoint exists
    assert (
        client.delete(
            f"/api/v1/suppliers/{s1['id']}",
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 405
    )


def test_supplier_validation_and_duplicate_code(
    client: TestClient, test_db_session: Session
) -> None:
    company_id = _primary_company_id(test_db_session)
    csrf = _login(client)

    created = client.post(
        "/api/v1/suppliers",
        json={"company_id": company_id, "code": "SUP-UNIQ-1", "name": "Unique Supplier"},
        headers={"X-CSRF-Token": csrf},
    )
    assert created.status_code == 201

    # Duplicate code within company -> 409
    dup = client.post(
        "/api/v1/suppliers",
        json={"company_id": company_id, "code": "sup-uniq-1", "name": "Duplicate Code"},
        headers={"X-CSRF-Token": csrf},
    )
    assert dup.status_code == 409

    # Blank name, invalid code, invalid email, invalid website -> 422
    assert (
        client.post(
            "/api/v1/suppliers",
            json={"company_id": company_id, "code": "SUP-02", "name": "   "},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/suppliers",
            json={"company_id": company_id, "code": "SUP 02!", "name": "Bad Code"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/suppliers",
            json={"company_id": company_id, "code": "SUP-03", "name": "Bad Email", "email": "not-an-email"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/suppliers",
            json={"company_id": company_id, "code": "SUP-04", "name": "Bad Website", "website": "ftp://invalid.com"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )


def test_cross_company_isolation_for_suppliers(
    client: TestClient, test_db_session: Session
) -> None:
    other_company = Company(code="OTHER-CORP", name="Other Corp", slug="other-corp", is_active=True)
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
        email="owner@other-corp.com",
        full_name="Other Owner",
        password_hash=hash_password("OtherOwner123"),
        role="company_admin",
        is_active=True,
    )
    other_sup = Supplier(
        company_id=other_company.id,
        code="SUP-SHARED",
        name="Other Company Supplier",
        is_active=True,
    )
    test_db_session.add_all([primary_ca, other_admin, other_sup])
    test_db_session.commit()

    csrf = _login(client, "ca@northstar-test.com", "PrimaryAdmin123")

    # Same supplier code is allowed in own company
    own_sup = client.post(
        "/api/v1/suppliers",
        json={"code": "SUP-SHARED", "name": "Own Company Supplier"},
        headers={"X-CSRF-Token": csrf},
    )
    assert own_sup.status_code == 201

    # List excludes other company's supplier
    listed = client.get("/api/v1/suppliers").json()
    assert len(listed) == 1
    assert listed[0]["id"] != str(other_sup.id)

    # Editing or toggling other company's supplier returns 404
    assert (
        client.put(
            f"/api/v1/suppliers/{other_sup.id}",
            json={"code": "SUP-SHARED", "name": "Tampered"},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"/api/v1/suppliers/{other_sup.id}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 404
    )
