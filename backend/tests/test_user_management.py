import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import Company, User, UserRole, UserSession, Warehouse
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


def _seed_companies_and_warehouses(
    test_db_session: Session,
) -> tuple[Company, Company, Warehouse, Warehouse, Warehouse, Warehouse]:
    primary_company = test_db_session.scalar(select(Company).limit(1))
    assert primary_company is not None

    wh_a = Warehouse(
        company_id=primary_company.id,
        name="North Hub",
        code="WH-NORTH",
        is_active=True,
    )
    wh_b = Warehouse(
        company_id=primary_company.id,
        name="South Hub",
        code="WH-SOUTH",
        is_active=True,
    )
    wh_inactive = Warehouse(
        company_id=primary_company.id,
        name="Closed Hub",
        code="WH-CLOSED",
        is_active=False,
    )
    other_company = Company(
        name="Pacific Freight",
        slug="pacific-freight",
        code="PAC-01",
        is_active=True,
    )
    test_db_session.add_all([wh_a, wh_b, wh_inactive, other_company])
    test_db_session.flush()

    wh_other = Warehouse(
        company_id=other_company.id,
        name="Pacific Dock",
        code="PAC-WH-1",
        is_active=True,
    )
    test_db_session.add(wh_other)
    test_db_session.commit()
    return primary_company, other_company, wh_a, wh_b, wh_inactive, wh_other


def test_unauthenticated_user_management_returns_401(client: TestClient) -> None:
    assert client.get("/api/v1/users").status_code == 401
    assert client.get("/api/v1/users/metadata").status_code == 401
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Test User",
                "email": "user@northstar-test.com",
                "password": "UserPass123",
                "role": "warehouse_staff",
            },
        ).status_code
        == 401
    )


def test_generic_user_role_rejected_for_new_accounts(client: TestClient) -> None:
    csrf = _login(client)
    resp = client.post(
        "/api/v1/users",
        json={
            "full_name": "Legacy Role",
            "email": "legacy@northstar-test.com",
            "password": "UserPassword123",
            "role": "user",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 422


def test_superadmin_creates_all_roles_and_enforces_warehouse_rules(
    client: TestClient, test_db_session: Session
) -> None:
    primary_co, other_co, wh_a, wh_b, wh_inactive, wh_other = (
        _seed_companies_and_warehouses(test_db_session)
    )
    csrf = _login(client)

    # 1. Create Company Admin (no individual warehouse_ids)
    ca_resp = client.post(
        "/api/v1/users",
        json={
            "full_name": "  Jordan Lee  ",
            "email": "  Jordan.Lee@Northstar-Test.com  ",
            "password": "UserPassword123",
            "role": "company_admin",
            "company_id": str(primary_co.id),
            "warehouse_ids": [],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert ca_resp.status_code == 201
    ca_data = ca_resp.json()
    assert ca_data["email"] == "jordan.lee@northstar-test.com"
    assert ca_data["role"] == "company_admin"
    assert "password_hash" not in ca_data

    db_ca = test_db_session.scalar(
        select(User).where(User.email == "jordan.lee@northstar-test.com")
    )
    assert db_ca is not None
    assert verify_password("UserPassword123", db_ca.password_hash)

    # 2. Create Warehouse Manager with multiple warehouses
    wm_resp = client.post(
        "/api/v1/users",
        json={
            "full_name": "Maya Patel",
            "email": "maya.patel@northstar-test.com",
            "password": "UserPassword123",
            "role": "warehouse_manager",
            "company_id": str(primary_co.id),
            "warehouse_ids": [str(wh_a.id), str(wh_b.id)],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert wm_resp.status_code == 201
    assert set(wm_resp.json()["assigned_warehouse_ids"]) == {str(wh_a.id), str(wh_b.id)}

    # 3. Create Warehouse Staff with exactly one warehouse
    ws_resp = client.post(
        "/api/v1/users",
        json={
            "full_name": "Sam Rivera",
            "email": "sam.rivera@northstar-test.com",
            "password": "UserPassword123",
            "role": "warehouse_staff",
            "company_id": str(primary_co.id),
            "warehouse_ids": [str(wh_a.id)],
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert ws_resp.status_code == 201
    assert ws_resp.json()["assigned_warehouse_ids"] == [str(wh_a.id)]

    # 4. Warehouse Staff with 0 or 2 warehouses -> 422
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Bad Staff",
                "email": "bad1@northstar-test.com",
                "password": "UserPassword123",
                "role": "warehouse_staff",
                "company_id": str(primary_co.id),
                "warehouse_ids": [],
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Bad Staff 2",
                "email": "bad2@northstar-test.com",
                "password": "UserPassword123",
                "role": "warehouse_staff",
                "company_id": str(primary_co.id),
                "warehouse_ids": [str(wh_a.id), str(wh_b.id)],
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )

    # 5. Cross-company warehouse assignment -> 422
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Cross Co",
                "email": "crossco@northstar-test.com",
                "password": "UserPassword123",
                "role": "warehouse_staff",
                "company_id": str(primary_co.id),
                "warehouse_ids": [str(wh_other.id)],
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )

    # 6. Inactive warehouse assignment -> 422
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Inactive Wh",
                "email": "inactivewh@northstar-test.com",
                "password": "UserPassword123",
                "role": "warehouse_staff",
                "company_id": str(primary_co.id),
                "warehouse_ids": [str(wh_inactive.id)],
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )

    # 7. Company Admin with warehouse_ids -> 422
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Admin With Wh",
                "email": "adminwh@northstar-test.com",
                "password": "UserPassword123",
                "role": "company_admin",
                "company_id": str(primary_co.id),
                "warehouse_ids": [str(wh_a.id)],
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )

    # 8. Cross-company warehouse assignment rejected on PUT update too -> 422
    assert (
        client.put(
            f"/api/v1/users/{ws_resp.json()['id']}",
            json={
                "full_name": "Sam Rivera",
                "email": "sam.rivera@northstar-test.com",
                "role": "warehouse_staff",
                "company_id": str(other_co.id),
                "warehouse_ids": [str(wh_a.id)],
                "is_active": True,
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 422
    )


def test_role_hierarchy_company_isolation_and_escalation_prevention(
    client: TestClient, test_db_session: Session
) -> None:
    primary_co, other_co, wh_a, wh_b, _, wh_other = _seed_companies_and_warehouses(
        test_db_session
    )
    admin_csrf = _login(client)

    # Create Company Admin in primary_co
    ca = client.post(
        "/api/v1/users",
        json={
            "full_name": "Primary Company Admin",
            "email": "ca@northstar-test.com",
            "password": "UserPassword123",
            "role": "company_admin",
            "company_id": str(primary_co.id),
        },
        headers={"X-CSRF-Token": admin_csrf},
    ).json()

    # Create a user in other_co
    other_staff = client.post(
        "/api/v1/users",
        json={
            "full_name": "Other Staff",
            "email": "other@pacific-test.com",
            "password": "UserPassword123",
            "role": "warehouse_staff",
            "company_id": str(other_co.id),
            "warehouse_ids": [str(wh_other.id)],
        },
        headers={"X-CSRF-Token": admin_csrf},
    ).json()

    _logout(client, admin_csrf)

    # Login as Company Admin
    ca_csrf = _login(client, "ca@northstar-test.com", "UserPassword123")

    # Company Admin cannot see other_co user
    visible_ids = {u["id"] for u in client.get("/api/v1/users").json()}
    assert other_staff["id"] not in visible_ids
    assert client.get(f"/api/v1/users/{other_staff['id']}").status_code == 404

    # Company Admin cannot create Super Admin or Company Admin (403)
    for forbidden_role in ("superadmin", "company_admin"):
        assert (
            client.post(
                "/api/v1/users",
                json={
                    "full_name": "Escalation",
                    "email": f"{forbidden_role}@northstar-test.com",
                    "password": "UserPassword123",
                    "role": forbidden_role,
                    "company_id": str(primary_co.id),
                },
                headers={"X-CSRF-Token": ca_csrf},
            ).status_code
            == 403
        )

    # Company Admin cannot create user in other_co (403)
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Cross Co Create",
                "email": "crossco2@pacific-test.com",
                "password": "UserPassword123",
                "role": "warehouse_staff",
                "company_id": str(other_co.id),
                "warehouse_ids": [str(wh_other.id)],
            },
            headers={"X-CSRF-Token": ca_csrf},
        ).status_code
        == 403
    )

    # Company Admin creates Warehouse Manager on wh_a only
    wm = client.post(
        "/api/v1/users",
        json={
            "full_name": "North Manager",
            "email": "wm.north@northstar-test.com",
            "password": "UserPassword123",
            "role": "warehouse_manager",
            "warehouse_ids": [str(wh_a.id)],
        },
        headers={"X-CSRF-Token": ca_csrf},
    )
    assert wm.status_code == 201
    wm_data = wm.json()

    # Company Admin creates Warehouse Staff on wh_b (outside wm's warehouses)
    staff_b = client.post(
        "/api/v1/users",
        json={
            "full_name": "South Staff",
            "email": "staff.south@northstar-test.com",
            "password": "UserPassword123",
            "role": "warehouse_staff",
            "warehouse_ids": [str(wh_b.id)],
        },
        headers={"X-CSRF-Token": ca_csrf},
    ).json()

    _logout(client, ca_csrf)

    # Login as Warehouse Manager (assigned only to wh_a)
    wm_csrf = _login(client, "wm.north@northstar-test.com", "UserPassword123")

    # Can create Warehouse Staff in wh_a
    staff_a = client.post(
        "/api/v1/users",
        json={
            "full_name": "North Staff",
            "email": "staff.north@northstar-test.com",
            "password": "UserPassword123",
            "role": "warehouse_staff",
            "warehouse_ids": [str(wh_a.id)],
        },
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert staff_a.status_code == 201
    staff_a_data = staff_a.json()

    # Cannot create Warehouse Staff in wh_b (403)
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Blocked Staff",
                "email": "blocked@northstar-test.com",
                "password": "UserPassword123",
                "role": "warehouse_staff",
                "warehouse_ids": [str(wh_b.id)],
            },
            headers={"X-CSRF-Token": wm_csrf},
        ).status_code
        == 403
    )

    # Cannot create Warehouse Manager (403)
    assert (
        client.post(
            "/api/v1/users",
            json={
                "full_name": "Other Manager",
                "email": "wm2@northstar-test.com",
                "password": "UserPassword123",
                "role": "warehouse_manager",
                "warehouse_ids": [str(wh_a.id)],
            },
            headers={"X-CSRF-Token": wm_csrf},
        ).status_code
        == 403
    )

    # Cannot view or manage staff_b or Company Admin ca
    assert client.get(f"/api/v1/users/{staff_b['id']}").status_code == 403
    assert client.get(f"/api/v1/users/{ca['id']}").status_code == 403

    # Cannot escalate staff_a to warehouse_manager via PUT (403)
    assert (
        client.put(
            f"/api/v1/users/{staff_a_data['id']}",
            json={
                "full_name": "North Staff",
                "email": "staff.north@northstar-test.com",
                "role": "warehouse_manager",
                "warehouse_ids": [str(wh_a.id)],
                "is_active": True,
            },
            headers={"X-CSRF-Token": wm_csrf},
        ).status_code
        == 403
    )

    _logout(client, wm_csrf)

    # Login as Warehouse Staff -> cannot access user management
    staff_csrf = _login(client, "staff.north@northstar-test.com", "UserPassword123")
    assert client.get("/api/v1/users").status_code == 403
    assert client.get("/api/v1/users/metadata").status_code == 403
    assert (
        client.patch(
            f"/api/v1/users/{wm_data['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": staff_csrf},
        ).status_code
        == 403
    )


def test_deactivation_revokes_sessions_and_assignment_changes_take_effect(
    client: TestClient, test_db_session: Session
) -> None:
    primary_co, _, wh_a, wh_b, _, _ = _seed_companies_and_warehouses(test_db_session)
    admin_csrf = _login(client)

    wm = client.post(
        "/api/v1/users",
        json={
            "full_name": "Ops Manager",
            "email": "ops.mgr@northstar-test.com",
            "password": "UserPassword123",
            "role": "warehouse_manager",
            "company_id": str(primary_co.id),
            "warehouse_ids": [str(wh_a.id)],
        },
        headers={"X-CSRF-Token": admin_csrf},
    ).json()

    # Self-deactivation forbidden
    me = client.get("/api/v1/auth/me").json()["user"]
    assert (
        client.patch(
            f"/api/v1/users/{me['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code
        == 403
    )

    # Update wm's warehouse assignment to wh_b immediately
    update_resp = client.put(
        f"/api/v1/users/{wm['id']}",
        json={
            "full_name": "Ops Manager Updated",
            "email": "ops.mgr@northstar-test.com",
            "role": "warehouse_manager",
            "company_id": str(primary_co.id),
            "warehouse_ids": [str(wh_b.id)],
            "is_active": True,
        },
        headers={"X-CSRF-Token": admin_csrf},
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["assigned_warehouse_ids"] == [str(wh_b.id)]

    # Login as wm and confirm /auth/me reflects wh_b
    _logout(client, admin_csrf)
    wm_csrf = _login(client, "ops.mgr@northstar-test.com", "UserPassword123")
    me_wm = client.get("/api/v1/auth/me").json()["user"]
    assert me_wm["assigned_warehouse_ids"] == [str(wh_b.id)]
    _logout(client, wm_csrf)

    # Re-login wm to create an active session, then deactivate via separate TestClient
    _login(client, "ops.mgr@northstar-test.com", "UserPassword123")
    admin_client = TestClient(client.app)
    admin_csrf_2 = _login(admin_client)
    deact = admin_client.patch(
        f"/api/v1/users/{wm['id']}/status",
        json={"is_active": False},
        headers={"X-CSRF-Token": admin_csrf_2},
    )
    assert deact.status_code == 200
    assert deact.json()["is_active"] is False

    # Existing wm session is revoked
    assert client.get("/api/v1/auth/me").status_code == 401
    active_sessions = test_db_session.scalars(
        select(UserSession).where(
            UserSession.user_id == uuid.UUID(wm["id"]), UserSession.revoked_at.is_(None)
        )
    ).all()
    assert active_sessions == []


def test_legacy_user_preserved_and_search_filters_work(
    client: TestClient, test_db_session: Session
) -> None:
    primary_co, _, wh_a, _, _, _ = _seed_companies_and_warehouses(test_db_session)
    legacy = User(
        company_id=primary_co.id,
        email="legacy.alex@northstar-test.com",
        full_name="Alex Legacy",
        password_hash=hash_password("UserPassword123"),
        role="user",
        is_active=True,
    )
    test_db_session.add(legacy)
    test_db_session.commit()

    csrf = _login(client)
    client.post(
        "/api/v1/users",
        json={
            "full_name": "Dana Staff",
            "email": "dana.staff@northstar-test.com",
            "password": "UserPassword123",
            "role": "warehouse_staff",
            "company_id": str(primary_co.id),
            "warehouse_ids": [str(wh_a.id)],
        },
        headers={"X-CSRF-Token": csrf},
    )

    # Search by name
    search_resp = client.get("/api/v1/users?search=Dana")
    assert search_resp.status_code == 200
    assert len(search_resp.json()) == 1
    assert search_resp.json()[0]["email"] == "dana.staff@northstar-test.com"

    # Filter by role
    role_resp = client.get("/api/v1/users?role=warehouse_staff")
    assert role_resp.status_code == 200
    assert all(u["role"] == "warehouse_staff" for u in role_resp.json())

    # Legacy user still listed when unfiltered
    all_emails = {u["email"] for u in client.get("/api/v1/users").json()}
    assert "legacy.alex@northstar-test.com" in all_emails
