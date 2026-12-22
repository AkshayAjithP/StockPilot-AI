import uuid
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    Product,
    ReportSchedule,
    User,
    UserRole,
)


def _login(client: TestClient, email: str, password: str = "Pass123!@#") -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def test_automatic_schedule_dispatcher_dedupe_and_deactivated_owner(
    client: TestClient, test_db_session: Session, monkeypatch
):
    monkeypatch.setenv("REPORT_SCHEDULER_TOKEN", "secret-cron-token-123")
    db = test_db_session
    pw = hash_password("Pass123!@#")
    c = Company(id=uuid.uuid4(), code="DISP-C", name="Disp Co", slug="disp-c", is_active=True)
    db.add(c)
    db.flush()
    active_owner = User(id=uuid.uuid4(), email="active.disp@example.com", full_name="Active", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c.id, is_active=True)
    inactive_owner = User(id=uuid.uuid4(), email="inactive.disp@example.com", full_name="Inactive", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c.id, is_active=False)
    cat = Category(id=uuid.uuid4(), company_id=c.id, code="DCAT", name="Cat", is_active=True)
    db.add_all([active_owner, inactive_owner, cat])
    db.flush()
    prod = Product(id=uuid.uuid4(), company_id=c.id, category_id=cat.id, sku="DSKU-1", name="Item", unit_of_measure="pcs", is_active=True)
    past = datetime.now(timezone.utc) - timedelta(hours=1)
    s_ok = ReportSchedule(company_id=c.id, owner_user_id=active_owner.id, name="Due OK", report_type="inventory-balances", frequency="DAILY", timezone="Asia/Kolkata", is_active=True, next_run_at=past)
    s_dead = ReportSchedule(company_id=c.id, owner_user_id=inactive_owner.id, name="Due Dead", report_type="inventory-balances", frequency="DAILY", timezone="UTC", is_active=True, next_run_at=past)
    db.add_all([prod, s_ok, s_dead])
    db.commit()

    # Wrong/missing scheduler token rejected
    assert client.post("/api/v1/reports/schedules/dispatch-due").status_code == 403
    assert client.post("/api/v1/reports/schedules/dispatch-due", headers={"X-Scheduler-Token": "wrong"}).status_code == 403

    # Valid trigger runs s_ok and pauses s_dead
    r1 = client.post("/api/v1/reports/schedules/dispatch-due", headers={"X-Scheduler-Token": "secret-cron-token-123"})
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["executed"] == 1 and d1["paused"] == 1

    # Re-forcing s_ok to due again on SAME local date must be skipped (deterministic occurrence_key!)
    db.refresh(s_ok)
    db.refresh(s_dead)
    assert s_dead.is_active is False
    s_ok.next_run_at = past
    db.add(s_ok)
    db.commit()

    r2 = client.post("/api/v1/reports/schedules/dispatch-due", headers={"X-Scheduler-Token": "secret-cron-token-123"})
    assert r2.status_code == 200
    assert r2.json()["skipped"] == 1 and r2.json()["executed"] == 0

    # ProductOut exposes has_image boolean and NEVER leaks image_storage_key
    csrf = _login(client, active_owner.email)
    prods = client.get("/api/v1/products").json()
    assert len(prods) == 1
    assert prods[0]["has_image"] is False
    assert "image_storage_key" not in prods[0]

    # Production image uploads fail closed with 503 until persistent storage is configured
    import app.api.routes.product_images as product_images_route
    from app.core.config import Settings

    monkeypatch.setattr(
        product_images_route,
        "get_settings",
        lambda: Settings(environment="production"),
    )
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    prod_resp = client.post(
        f"/api/v1/products/{prod.id}/image",
        content=png_bytes,
        headers={**csrf, "Content-Type": "image/png"},
    )
    assert prod_resp.status_code == 503, prod_resp.text
    assert "persistent object storage" in prod_resp.json()["detail"].lower()
