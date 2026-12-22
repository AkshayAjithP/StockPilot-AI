from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import Company, User, UserSession
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _login(client: TestClient, email: str = TEST_ADMIN_EMAIL, password: str = TEST_ADMIN_PASSWORD) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return resp.json()["csrf_token"]


def test_update_username_success_and_reflected_in_profile(client: TestClient) -> None:
    csrf = _login(client)
    new_email = "superadmin@northstar-test.com"

    resp = client.patch(
        "/api/v1/auth/me/username",
        json={"email": f"  {new_email.upper()}  "},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200
    assert resp.json()["user"]["email"] == new_email

    # Subsequent profile response reflects the updated username
    me_resp = client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    assert me_resp.json()["user"]["email"] == new_email


def test_update_username_blank_or_invalid_returns_422(client: TestClient) -> None:
    csrf = _login(client)

    blank = client.patch(
        "/api/v1/auth/me/username",
        json={"email": "   "},
        headers={"X-CSRF-Token": csrf},
    )
    assert blank.status_code == 422

    invalid = client.patch(
        "/api/v1/auth/me/username",
        json={"email": "not-an-email"},
        headers={"X-CSRF-Token": csrf},
    )
    assert invalid.status_code == 422


def test_update_username_duplicate_returns_409(client: TestClient, test_db_session: Session) -> None:
    company = test_db_session.execute(select(Company)).scalar_one()
    other_email = "existing@northstar-test.com"
    test_db_session.add(
        User(
            company_id=company.id,
            email=other_email,
            full_name="Other User",
            password_hash=hash_password("OtherPass!123"),
            role="employee",
            is_active=True,
        )
    )
    test_db_session.commit()

    csrf = _login(client)
    resp = client.patch(
        "/api/v1/auth/me/username",
        json={"email": other_email},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 409
    assert "already in use" in resp.json()["detail"].lower()


def test_update_username_unauthenticated_returns_401(client: TestClient) -> None:
    resp = client.patch("/api/v1/auth/me/username", json={"email": "new@northstar-test.com"})
    assert resp.status_code == 401


def test_change_password_success_revokes_all_sessions(
    client: TestClient, test_db_session: Session
) -> None:
    # Create a first session token
    csrf_1 = _login(client)
    token_1 = client.cookies.get("stockpilot_session")
    assert token_1 is not None

    # Create a second active session for the same user (simulating another device)
    second_resp = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    assert second_resp.status_code == 200
    csrf_2 = second_resp.json()["csrf_token"]
    token_2 = client.cookies.get("stockpilot_session")
    assert token_2 is not None and token_2 != token_1

    new_password = "NewStrongPassword!456"
    resp = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": TEST_ADMIN_PASSWORD,
            "new_password": new_password,
            "confirm_password": new_password,
        },
        headers={"X-CSRF-Token": csrf_2},
    )
    assert resp.status_code == 200
    assert "sign in again" in resp.json()["message"].lower()

    # All sessions for the user must be revoked in the database
    sessions = test_db_session.execute(select(UserSession)).scalars().all()
    assert len(sessions) == 2
    assert all(s.revoked_at is not None for s in sessions)

    # Current and previous session tokens must be rejected by protected endpoints
    assert client.get("/api/v1/auth/me", cookies={"stockpilot_session": token_1}).status_code == 401
    assert client.get("/api/v1/auth/me", cookies={"stockpilot_session": token_2}).status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401

    # Password hash updated and old password no longer works
    user = test_db_session.execute(select(User).where(User.email == TEST_ADMIN_EMAIL)).scalar_one()
    assert verify_password(new_password, user.password_hash) is True
    assert verify_password(TEST_ADMIN_PASSWORD, user.password_hash) is False

    # Can log in with new password
    assert client.post("/api/v1/auth/login", json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": TEST_ADMIN_EMAIL, "password": new_password}).status_code == 200


def test_change_password_incorrect_current_returns_400(client: TestClient) -> None:
    csrf = _login(client)
    resp = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": "WrongCurrentPassword1",
            "new_password": "ValidNewPassword!456",
            "confirm_password": "ValidNewPassword!456",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 400
    assert "incorrect" in resp.json()["detail"].lower()


def test_change_password_mismatched_and_invalid_new_returns_422(client: TestClient) -> None:
    csrf = _login(client)

    mismatch = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": TEST_ADMIN_PASSWORD,
            "new_password": "ValidNewPassword!456",
            "confirm_password": "DifferentPassword!789",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert mismatch.status_code == 422

    too_short = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": TEST_ADMIN_PASSWORD,
            "new_password": "abc1",
            "confirm_password": "abc1",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert too_short.status_code == 422

    no_digit = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": TEST_ADMIN_PASSWORD,
            "new_password": "OnlyLettersPassword",
            "confirm_password": "OnlyLettersPassword",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert no_digit.status_code == 422

    same_as_current = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": TEST_ADMIN_PASSWORD,
            "new_password": TEST_ADMIN_PASSWORD,
            "confirm_password": TEST_ADMIN_PASSWORD,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert same_as_current.status_code == 422


def test_change_password_unauthenticated_returns_401(client: TestClient) -> None:
    resp = client.post(
        "/api/v1/auth/change-password",
        json={
            "current_password": TEST_ADMIN_PASSWORD,
            "new_password": "ValidNewPassword!456",
            "confirm_password": "ValidNewPassword!456",
        },
    )
    assert resp.status_code == 401


def test_seed_does_not_create_duplicate_admin_after_username_change(
    client: TestClient, test_db_session: Session
) -> None:
    from app.services.auth_service import seed_initial_company_and_admin

    csrf = _login(client)
    renamed_email = "renamed-admin@northstar-test.com"
    resp = client.patch(
        "/api/v1/auth/me/username",
        json={"email": renamed_email},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200

    # Re-running seed with the original email must NOT create a duplicate admin account
    company_created, user_created = seed_initial_company_and_admin(
        test_db_session,
        company_name="Northstar Test Logistics",
        company_slug="northstar-test",
        admin_email=TEST_ADMIN_EMAIL,
        admin_full_name="Test Administrator",
        admin_password=TEST_ADMIN_PASSWORD,
    )
    assert company_created is False
    assert user_created is False

    users = test_db_session.execute(select(User)).scalars().all()
    assert len(users) == 1
    assert users[0].email == renamed_email


def test_all_four_roles_can_change_own_password_and_cannot_target_other_users(
    client: TestClient, test_db_session: Session
) -> None:
    from app.models import UserRole

    company = test_db_session.execute(select(Company)).scalar_one()
    role_accounts = [
        (UserRole.COMPANY_ADMIN.value, "ca-pw@northstar-test.com", "OldPass!123"),
        (UserRole.WAREHOUSE_MANAGER.value, "wm-pw@northstar-test.com", "OldPass!123"),
        (UserRole.WAREHOUSE_STAFF.value, "ws-pw@northstar-test.com", "OldPass!123"),
    ]
    for role, email, pw in role_accounts:
        test_db_session.add(
            User(
                company_id=company.id,
                email=email,
                full_name=f"Test {role}",
                password_hash=hash_password(pw),
                role=role,
                is_active=True,
            )
        )
    test_db_session.commit()

    all_accounts = [
        (UserRole.SUPERADMIN.value, TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD),
        *role_accounts,
    ]
    superadmin = test_db_session.execute(
        select(User).where(User.email == TEST_ADMIN_EMAIL)
    ).scalar_one()
    superadmin_hash_after_own_change: str | None = None

    for role, email, old_pw in all_accounts:
        new_pw = f"NewPass!{role[:3].upper()}99"
        csrf = _login(client, email, old_pw)

        # Missing CSRF rejected
        no_csrf = client.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": old_pw,
                "new_password": new_pw,
                "confirm_password": new_pw,
            },
        )
        assert no_csrf.status_code == 403

        # Attempting to supply another user's id/email in payload only changes the actor's own account
        resp = client.post(
            "/api/v1/auth/change-password",
            json={
                "current_password": old_pw,
                "new_password": new_pw,
                "confirm_password": new_pw,
                "user_id": str(superadmin.id),
                "email": TEST_ADMIN_EMAIL,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert resp.status_code == 200, f"{role} failed: {resp.text}"

        # Old password rejected, new password succeeds
        assert (
            client.post("/api/v1/auth/login", json={"email": email, "password": old_pw}).status_code
            == 401
        )
        assert (
            client.post("/api/v1/auth/login", json={"email": email, "password": new_pw}).status_code
            == 200
        )

        # Sign out cleanly
        logout_csrf = client.get("/api/v1/auth/me").json()["csrf_token"]
        client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": logout_csrf})

        # Ensure superadmin password hash was NOT altered by non-superadmin calls
        test_db_session.refresh(superadmin)
        if email == TEST_ADMIN_EMAIL:
            superadmin_hash_after_own_change = superadmin.password_hash
        else:
            assert superadmin.password_hash == superadmin_hash_after_own_change

