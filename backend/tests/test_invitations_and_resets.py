"""Comprehensive tests for G-04: User Invitations & Password Reset."""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models import (
    Company,
    PasswordResetToken,
    User,
    UserInvitation,
    UserRole,
    UserSession,
    UserWarehouseAssignment,
    Warehouse,
)
from app.services.email_service import EmailResult
from app.services.password_reset_service import GENERIC_RESET_MESSAGE
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _seed_org(db: Session) -> dict[str, uuid.UUID]:
    co_a = Company(code="INVA", name="Invite Alpha", slug="invite-alpha", is_active=True)
    co_b = Company(code="INVB", name="Invite Beta", slug="invite-beta", is_active=True)
    db.add_all([co_a, co_b])
    db.flush()

    wh_a1 = Warehouse(company_id=co_a.id, code="WH-A1", name="Alpha 1", is_active=True)
    wh_a2 = Warehouse(company_id=co_a.id, code="WH-A2", name="Alpha 2", is_active=True)
    wh_b1 = Warehouse(company_id=co_b.id, code="WH-B1", name="Beta 1", is_active=True)
    db.add_all([wh_a1, wh_a2, wh_b1])
    db.flush()

    pw = hash_password("StrongPass!123")
    ca_a = User(company_id=co_a.id, email="ca-inv@example.com", full_name="CA Alpha", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, is_active=True)
    wm_a = User(company_id=co_a.id, email="wm-inv@example.com", full_name="WM Alpha", password_hash=pw, role=UserRole.WAREHOUSE_MANAGER.value, is_active=True)
    ws_a = User(company_id=co_a.id, email="ws-inv@example.com", full_name="WS Alpha", password_hash=pw, role=UserRole.WAREHOUSE_STAFF.value, is_active=True)
    db.add_all([ca_a, wm_a, ws_a])
    db.flush()

    db.add(UserWarehouseAssignment(user_id=wm_a.id, warehouse_id=wh_a1.id))
    db.add(UserWarehouseAssignment(user_id=ws_a.id, warehouse_id=wh_a1.id))
    db.commit()
    return {
        "co_a": co_a.id,
        "co_b": co_b.id,
        "wh_a1": wh_a1.id,
        "wh_a2": wh_a2.id,
        "wh_b1": wh_b1.id,
    }


def test_invitation_role_matrix_and_isolation(
    client: TestClient, test_db_session: Session
) -> None:
    ids = _seed_org(test_db_session)
    captured_tokens: list[str] = []

    def _fake_send(*_args, **kwargs):
        captured_tokens.append(kwargs["raw_token"])
        return EmailResult(sent=True)

    with patch("app.services.invitation_service.send_invitation_email", side_effect=_fake_send):
        # Super Admin can invite Company Admin ONLY
        sa_csrf = _login(client, TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD)
        assert (
            client.post(
                "/api/v1/invitations",
                json={"email": "bad-role@example.com", "role": "superadmin", "company_id": str(ids["co_a"])},
                headers={"X-CSRF-Token": sa_csrf},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/invitations",
                json={"email": "bad-role2@example.com", "role": "warehouse_staff", "company_id": str(ids["co_a"])},
                headers={"X-CSRF-Token": sa_csrf},
            ).status_code
            == 403
        )
        sa_ok = client.post(
            "/api/v1/invitations",
            json={"email": "new-ca@example.com", "role": "company_admin", "company_id": str(ids["co_a"])},
            headers={"X-CSRF-Token": sa_csrf},
        )
        assert sa_ok.status_code == 201, sa_ok.text
        # Token must NEVER be leaked in API response
        assert captured_tokens[-1] not in sa_ok.text

        # Company Admin can invite Manager/Staff in OWN company only
        ca_csrf = _login(client, "ca-inv@example.com", "StrongPass!123")
        assert (
            client.post(
                "/api/v1/invitations",
                json={"email": "bad-ca@example.com", "role": "company_admin"},
                headers={"X-CSRF-Token": ca_csrf},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/invitations",
                json={
                    "email": "cross-co@example.com",
                    "role": "warehouse_staff",
                    "company_id": str(ids["co_b"]),
                    "assigned_warehouse_ids": [str(ids["wh_b1"])],
                },
                headers={"X-CSRF-Token": ca_csrf},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/invitations",
                json={
                    "email": "cross-wh@example.com",
                    "role": "warehouse_staff",
                    "assigned_warehouse_ids": [str(ids["wh_b1"])],
                },
                headers={"X-CSRF-Token": ca_csrf},
            ).status_code
            == 422
        )
        ca_mgr = client.post(
            "/api/v1/invitations",
            json={
                "email": "new-wm@example.com",
                "role": "warehouse_manager",
                "assigned_warehouse_ids": [str(ids["wh_a1"]), str(ids["wh_a2"])],
            },
            headers={"X-CSRF-Token": ca_csrf},
        )
        assert ca_mgr.status_code == 201, ca_mgr.text

        # Warehouse Manager can invite Staff in ASSIGNED warehouse only (wh_a1), NOT wh_a2
        wm_csrf = _login(client, "wm-inv@example.com", "StrongPass!123")
        assert (
            client.post(
                "/api/v1/invitations",
                json={"email": "wm-bad-role@example.com", "role": "warehouse_manager", "assigned_warehouse_ids": [str(ids["wh_a1"])]},
                headers={"X-CSRF-Token": wm_csrf},
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/v1/invitations",
                json={"email": "wm-bad-wh@example.com", "role": "warehouse_staff", "assigned_warehouse_ids": [str(ids["wh_a2"])]},
                headers={"X-CSRF-Token": wm_csrf},
            ).status_code
            == 403
        )
        wm_ok = client.post(
            "/api/v1/invitations",
            json={"email": "new-ws@example.com", "role": "warehouse_staff", "assigned_warehouse_ids": [str(ids["wh_a1"])]},
            headers={"X-CSRF-Token": wm_csrf},
        )
        assert wm_ok.status_code == 201, wm_ok.text

        # Warehouse Staff cannot list or create invitations
        ws_csrf = _login(client, "ws-inv@example.com", "StrongPass!123")
        assert client.get("/api/v1/invitations").status_code == 403
        assert (
            client.post(
                "/api/v1/invitations",
                json={"email": "nope@example.com", "role": "warehouse_staff", "assigned_warehouse_ids": [str(ids["wh_a1"])]},
                headers={"X-CSRF-Token": ws_csrf},
            ).status_code
            == 403
        )


def test_invitation_accept_resend_revoke_and_expiry(
    client: TestClient, test_db_session: Session
) -> None:
    ids = _seed_org(test_db_session)
    tokens: list[str] = []

    def _capture(*_args, **kwargs):
        tokens.append(kwargs["raw_token"])
        return EmailResult(sent=True)

    with patch("app.services.invitation_service.send_invitation_email", side_effect=_capture):
        sa_csrf = _login(client, TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD)
        r = client.post(
            "/api/v1/invitations",
            json={"email": "lifecycle@example.com", "role": "company_admin", "company_id": str(ids["co_a"])},
            headers={"X-CSRF-Token": sa_csrf},
        )
        assert r.status_code == 201
        inv_id = r.json()["id"]
        first_token = tokens[-1]

        # Duplicate pending invite rejected
        dup = client.post(
            "/api/v1/invitations",
            json={"email": "lifecycle@example.com", "role": "company_admin", "company_id": str(ids["co_a"])},
            headers={"X-CSRF-Token": sa_csrf},
        )
        assert dup.status_code == 409

        # Resend invalidates previous token
        rs = client.post(f"/api/v1/invitations/{inv_id}/resend", headers={"X-CSRF-Token": sa_csrf})
        assert rs.status_code == 200
        second_token = tokens[-1]
        assert second_token != first_token
        assert client.get(f"/api/v1/invitations/validate?token={first_token}").status_code == 400
        assert client.get(f"/api/v1/invitations/validate?token={second_token}").status_code == 200

        # Accept succeeds, creates active user with Argon2id hash, marks ACCEPTED
        acc = client.post(
            "/api/v1/invitations/accept",
            json={
                "token": second_token,
                "full_name": "Activated User",
                "new_password": "StrongNewPassword!1",
                "confirm_password": "StrongNewPassword!1",
            },
        )
        assert acc.status_code == 200, acc.text

        # Reused token rejected
        reused = client.post(
            "/api/v1/invitations/accept",
            json={
                "token": second_token,
                "full_name": "Again",
                "new_password": "StrongNewPassword!1",
                "confirm_password": "StrongNewPassword!1",
            },
        )
        assert reused.status_code == 400

        # Newly activated user can sign in
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "lifecycle@example.com", "password": "StrongNewPassword!1"},
            ).status_code
            == 200
        )

        # Revoked & expired invitations rejected (log back in as Super Admin first)
        sa_csrf = _login(client, TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD)
        r2 = client.post(
            "/api/v1/invitations",
            json={"email": "revoke-me@example.com", "role": "company_admin", "company_id": str(ids["co_a"])},
            headers={"X-CSRF-Token": sa_csrf},
        )
        rev_token = tokens[-1]
        assert (
            client.post(f"/api/v1/invitations/{r2.json()['id']}/revoke", headers={"X-CSRF-Token": sa_csrf}).status_code
            == 200
        )
        assert client.get(f"/api/v1/invitations/validate?token={rev_token}").status_code == 400

        r3 = client.post(
            "/api/v1/invitations",
            json={"email": "expire-me@example.com", "role": "company_admin", "company_id": str(ids["co_a"])},
            headers={"X-CSRF-Token": sa_csrf},
        )
        exp_token = tokens[-1]
        inv_row = test_db_session.get(UserInvitation, uuid.UUID(r3.json()["id"]))
        inv_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        test_db_session.commit()
        assert client.get(f"/api/v1/invitations/validate?token={exp_token}").status_code == 400


def test_password_reset_enumeration_safe_revokes_sessions_and_throttles(
    client: TestClient, test_db_session: Session
) -> None:
    tokens: list[str] = []

    def _capture(*_args, **kwargs):
        tokens.append(kwargs["raw_token"])
        return EmailResult(sent=True)

    # Create active session for existing user
    _login(client, TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD)
    assert client.get("/api/v1/auth/me").status_code == 200

    with patch("app.services.password_reset_service.send_password_reset_email", side_effect=_capture):
        # Unknown vs known email return IDENTICAL generic message
        unknown = client.post("/api/v1/auth/forgot-password", json={"email": "no-such@example.com"})
        known = client.post("/api/v1/auth/forgot-password", json={"email": TEST_ADMIN_EMAIL})
        assert unknown.status_code == 200 and known.status_code == 200
        assert unknown.json()["message"] == GENERIC_RESET_MESSAGE
        assert known.json()["message"] == GENERIC_RESET_MESSAGE
        assert len(tokens) == 1
        first_reset = tokens[-1]

        # Second request invalidates first token
        client.post("/api/v1/auth/forgot-password", json={"email": TEST_ADMIN_EMAIL})
        assert len(tokens) == 2
        second_reset = tokens[-1]

        # First token is revoked
        assert (
            client.post(
                "/api/v1/auth/reset-password",
                json={"token": first_reset, "new_password": "ResetPassword!99", "confirm_password": "ResetPassword!99"},
            ).status_code
            == 400
        )

        # Weak password rejected
        assert (
            client.post(
                "/api/v1/auth/reset-password",
                json={"token": second_reset, "new_password": "weak", "confirm_password": "weak"},
            ).status_code
            == 422
        )

        # Valid reset updates password & revokes ALL existing sessions
        ok = client.post(
            "/api/v1/auth/reset-password",
            json={"token": second_reset, "new_password": "ResetPassword!99", "confirm_password": "ResetPassword!99"},
        )
        assert ok.status_code == 200, ok.text
        assert client.get("/api/v1/auth/me").status_code == 401

        # Token reuse rejected
        assert (
            client.post(
                "/api/v1/auth/reset-password",
                json={"token": second_reset, "new_password": "AnotherPassword!1", "confirm_password": "AnotherPassword!1"},
            ).status_code
            == 400
        )

        # Old password fails, new password works
        assert client.post("/api/v1/auth/login", json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD}).status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": TEST_ADMIN_EMAIL, "password": "ResetPassword!99"}).status_code == 200

        # Rate limit triggers 429 on repeated forgot-password calls (default 5 per 15 min)
        for _ in range(3):
            client.post("/api/v1/auth/forgot-password", json={"email": TEST_ADMIN_EMAIL})
        throttled = client.post("/api/v1/auth/forgot-password", json={"email": TEST_ADMIN_EMAIL})
        assert throttled.status_code == 429
        assert throttled.headers.get("Retry-After") is not None


def test_smtp_failure_records_failed_delivery_status(
    client: TestClient, test_db_session: Session
) -> None:
    ids = _seed_org(test_db_session)
    with patch(
        "app.services.invitation_service.send_invitation_email",
        return_value=EmailResult(sent=False, error="SMTP connection refused"),
    ):
        sa_csrf = _login(client, TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD)
        r = client.post(
            "/api/v1/invitations",
            json={"email": "smtp-fail@example.com", "role": "company_admin", "company_id": str(ids["co_a"])},
            headers={"X-CSRF-Token": sa_csrf},
        )
        assert r.status_code == 201
        assert r.json()["delivery_status"] == "FAILED"
        assert "SMTP" in (r.json()["delivery_error"] or "")
