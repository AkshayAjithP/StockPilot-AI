"""Automated tests for Task G-01: Login Rate Limiting & Temporary Account Lockout."""

from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from starlette.requests import Request

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.models import LoginThrottleBucket, User
from app.services.auth_service import seed_initial_company_and_admin
from app.services.login_throttle_service import (
    THROTTLE_ERROR_MESSAGE,
    check_login_throttle,
    cleanup_expired_login_throttle_buckets,
    clear_account_throttle,
    record_failed_login,
    resolve_client_ip,
)
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _make_request(
    client_host: str,
    xff: str | None = None,
    x_real_ip: str | None = None,
) -> Request:
    headers = []
    if xff is not None:
        headers.append((b"x-forwarded-for", xff.encode("latin-1")))
    if x_real_ip is not None:
        headers.append((b"x-real-ip", x_real_ip.encode("latin-1")))
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/v1/auth/login",
        "headers": headers,
        "client": (client_host, 12345),
    }
    return Request(scope)


def _create_app_for_session_factory(
    session_factory: sessionmaker[Session],
    settings: Settings,
) -> TestClient:
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    def override_get_settings() -> Settings:
        return settings

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings
    return TestClient(app)


def test_five_failed_attempts_trigger_429_and_retry_after(
    client: TestClient, test_db_session: Session
) -> None:
    for i in range(5):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": TEST_ADMIN_EMAIL, "password": "wrong-password"},
        )
        assert resp.status_code == 401, f"Expected 401 on attempt {i + 1}, got {resp.status_code}"

    # 6th attempt must return 429 with valid Retry-After and generic message
    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_ADMIN_EMAIL, "password": "wrong-password"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == THROTTLE_ERROR_MESSAGE
    retry_after = blocked.headers.get("Retry-After")
    assert retry_after is not None and retry_after.isdigit()
    assert 1 <= int(retry_after) <= 15 * 60

    # Even valid password is blocked while account is temporarily locked
    valid_while_locked = client.post(
        "/api/v1/auth/login",
        json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
    )
    assert valid_while_locked.status_code == 429

    # User record itself must NOT be modified or deactivated
    user = test_db_session.execute(select(User).where(User.email == TEST_ADMIN_EMAIL)).scalar_one()
    assert user.is_active is True


def test_unknown_account_receives_equivalent_protection_without_enumeration(
    client: TestClient, test_db_session: Session
) -> None:
    unknown_email = "does-not-exist@example.com"
    for _ in range(5):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": unknown_email, "password": "wrong-password"},
        )
        assert resp.status_code == 401
        assert resp.json()["detail"] == "Invalid email or password."

    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": unknown_email, "password": "wrong-password"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == THROTTLE_ERROR_MESSAGE
    assert blocked.headers.get("Retry-After") is not None

    # No plaintext email, IP, or password stored in login_throttle_buckets
    rows = test_db_session.execute(select(LoginThrottleBucket)).scalars().all()
    assert len(rows) >= 2
    for row in rows:
        assert unknown_email not in row.key_hash
        assert "wrong-password" not in row.key_hash
        assert len(row.key_hash) == 64


def test_lockout_expires_automatically_and_cleanup_deletes_expired_rows(
    test_db_session: Session, test_settings: Settings
) -> None:
    t0 = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
    email = "expiry-user@northstar-test.com"
    ip = "198.51.100.10"

    for _ in range(4):
        st = record_failed_login(test_db_session, email=email, client_ip=ip, settings=test_settings, now=t0)
        assert st.allowed is True

    # 5th failure locks account
    record_failed_login(test_db_session, email=email, client_ip=ip, settings=test_settings, now=t0)

    mid = t0 + timedelta(minutes=5)
    check_mid = check_login_throttle(test_db_session, email=email, client_ip=ip, now=mid)
    assert check_mid.allowed is False
    assert check_mid.retry_after_seconds == 600

    # After 15 minutes lockout expires automatically
    after = t0 + timedelta(minutes=15, seconds=1)
    check_after = check_login_throttle(test_db_session, email=email, client_ip=ip, now=after)
    assert check_after.allowed is True

    deleted = cleanup_expired_login_throttle_buckets(test_db_session, now=after)
    test_db_session.commit()
    assert deleted >= 2


def test_successful_login_clears_account_bucket_but_preserves_ip_bucket(
    test_db_session: Session, test_settings: Settings
) -> None:
    t0 = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
    ip = "203.0.113.5"

    for _ in range(3):
        record_failed_login(
            test_db_session,
            email=TEST_ADMIN_EMAIL,
            client_ip=ip,
            settings=test_settings,
            now=t0,
        )

    clear_account_throttle(test_db_session, email=TEST_ADMIN_EMAIL, now=t0)

    acct_rows = (
        test_db_session.execute(
            select(LoginThrottleBucket).where(LoginThrottleBucket.scope == "account")
        )
        .scalars()
        .all()
    )
    ip_rows = (
        test_db_session.execute(
            select(LoginThrottleBucket).where(LoginThrottleBucket.scope == "ip")
        )
        .scalars()
        .all()
    )
    assert len(acct_rows) == 0
    assert len(ip_rows) == 1
    assert ip_rows[0].failed_attempts == 3


def test_ip_throttling_and_isolation_across_accounts_and_ips(
    test_db_session: Session, test_settings: Settings
) -> None:
    t0 = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)
    noisy_ip = "203.0.113.20"
    clean_ip = "203.0.113.21"

    # Trigger 20 failures from noisy_ip across 20 distinct accounts
    for i in range(20):
        record_failed_login(
            test_db_session,
            email=f"user-{i}@example.com",
            client_ip=noisy_ip,
            settings=test_settings,
            now=t0,
        )

    # noisy_ip is now throttled even for a brand-new account
    assert check_login_throttle(test_db_session, email="fresh@example.com", client_ip=noisy_ip, now=t0).allowed is False
    # clean_ip is completely unaffected
    assert check_login_throttle(test_db_session, email="fresh@example.com", client_ip=clean_ip, now=t0).allowed is True
    # Different account from clean_ip is also unaffected by another locked account
    assert check_login_throttle(test_db_session, email="user-0@example.com", client_ip=clean_ip, now=t0).allowed is True


def test_trusted_proxy_ip_resolution_prevents_xff_spoofing() -> None:
    req = _make_request(
        "10.0.0.1",
        xff="1.2.3.4, 5.6.7.8, 198.51.100.99",
        x_real_ip="9.9.9.9",
    )

    # Default: trust 0 proxy hops -> ignores X-Forwarded-For and X-Real-IP completely
    s0 = Settings(environment="test", login_trusted_proxy_hops=0, _env_file=None)
    assert resolve_client_ip(req, s0) == "10.0.0.1"

    # Trust 1 hop -> picks rightmost entry (added by proxy), ignoring spoofed left entries & X-Real-IP
    s1 = Settings(environment="test", login_trusted_proxy_hops=1, _env_file=None)
    assert resolve_client_ip(req, s1) == "198.51.100.99"

    # Trust 2 hops -> picks 2nd from right
    s2 = Settings(environment="test", login_trusted_proxy_hops=2, _env_file=None)
    assert resolve_client_ip(req, s2) == "5.6.7.8"

    # Malformed IP in trusted suffix -> reject forwarded chain, fall back safely to peer host
    bad_req = _make_request("10.0.0.1", xff="1.2.3.4, not-an-ip")
    assert resolve_client_ip(bad_req, s1) == "10.0.0.1"
    assert resolve_client_ip(bad_req, s2) == "10.0.0.1"

    # Empty or short forwarded header -> fall back safely to peer host
    empty_req = _make_request("10.0.0.1", xff="   ")
    assert resolve_client_ip(empty_req, s1) == "10.0.0.1"
    short_req = _make_request("10.0.0.1", xff="198.51.100.99")
    assert resolve_client_ip(short_req, s2) == "10.0.0.1"

    # Malformed peer host -> returns "unknown" (never stores arbitrary header text)
    malformed_peer = _make_request("garbage-host")
    assert resolve_client_ip(malformed_peer, s0) == "unknown"


def test_http_spoofed_headers_cannot_bypass_ip_throttling(
    client: TestClient,
) -> None:
    # Default config has login_trusted_proxy_hops=0 and no wildcard ProxyHeadersMiddleware.
    # Send 20 failed logins with different forged X-Forwarded-For and X-Real-IP values.
    for i in range(20):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": f"spray-{i}@example.com", "password": "wrong-password"},
            headers={
                "X-Forwarded-For": f"192.0.2.{i + 1}, 198.51.100.{i + 1}",
                "X-Real-IP": f"203.0.113.{i + 1}",
            },
        )
        assert resp.status_code == 401

    # 21st attempt from a brand-new account AND brand-new forged headers MUST still be 429
    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "fresh-target@example.com", "password": "wrong-password"},
        headers={
            "X-Forwarded-For": "192.0.2.250",
            "X-Real-IP": "203.0.113.250",
        },
    )
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After") is not None


def test_dockerfile_disables_wildcard_proxy_headers() -> None:
    dockerfile = (Path(__file__).resolve().parents[1] / "Dockerfile").read_text(encoding="utf-8")
    assert "--forwarded-allow-ips" not in dockerfile
    assert "--proxy-headers" not in dockerfile
    assert "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}" in dockerfile


def test_multi_instance_consistency_sharing_database(tmp_path: Path) -> None:
    db_file = tmp_path / "shared_instances.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    with session_factory() as db:
        seed_initial_company_and_admin(
            db,
            company_name="Multi Instance Co",
            company_slug="multi-instance-co",
            admin_email=TEST_ADMIN_EMAIL,
            admin_full_name="Admin",
            admin_password=TEST_ADMIN_PASSWORD,
        )

    settings = Settings(environment="test", cookie_secure=False, _env_file=None)
    instance_a = _create_app_for_session_factory(session_factory, settings)
    instance_b = _create_app_for_session_factory(session_factory, settings)

    try:
        # 3 failures on instance A, 2 failures on instance B
        for _ in range(3):
            assert instance_a.post(
                "/api/v1/auth/login",
                json={"email": TEST_ADMIN_EMAIL, "password": "wrong"},
            ).status_code == 401
        for _ in range(2):
            assert instance_b.post(
                "/api/v1/auth/login",
                json={"email": TEST_ADMIN_EMAIL, "password": "wrong"},
            ).status_code == 401

        # 6th attempt on either instance must return 429
        assert instance_a.post(
            "/api/v1/auth/login",
            json={"email": TEST_ADMIN_EMAIL, "password": "wrong"},
        ).status_code == 429
        assert instance_b.post(
            "/api/v1/auth/login",
            json={"email": TEST_ADMIN_EMAIL, "password": "wrong"},
        ).status_code == 429
    finally:
        instance_a.close()
        instance_b.close()
        engine.dispose()


def test_concurrent_failed_attempts_cannot_bypass_threshold(tmp_path: Path) -> None:
    db_file = tmp_path / "concurrent.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 30},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_wal(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    settings = Settings(environment="test", login_max_failed_attempts=5, _env_file=None)
    t0 = datetime(2026, 12, 22, 10, 0, 0, tzinfo=timezone.utc)

    def _record_one(_: int) -> bool:
        with session_factory() as db:
            st = record_failed_login(
                db,
                email="burst@example.com",
                client_ip="198.51.100.77",
                settings=settings,
                now=t0,
            )
            return st.allowed

    try:
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(_record_one, range(10)))

        # Exactly 5 allowed (401) and at least 5 throttled (429)
        assert results.count(True) == 5
        assert results.count(False) == 5
    finally:
        engine.dispose()


def test_fail_closed_returns_503_when_throttle_store_unavailable(client: TestClient) -> None:
    with patch(
        "app.api.routes.auth.check_login_throttle",
        side_effect=OperationalError("stmt", {}, Exception("db down")),
    ):
        # OperationalError handled by app handler -> 503
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": TEST_ADMIN_EMAIL, "password": TEST_ADMIN_PASSWORD},
        )
        assert resp.status_code == 503
