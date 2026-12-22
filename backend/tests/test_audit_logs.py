import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEvent, Company, CompanyDeletionAudit, User, UserWarehouseAssignment, Warehouse
from app.services.audit_service import record_audit_event, sanitize_value
from app.services.auth_service import hash_password


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _seed_rbac_world(db: Session):
    c1 = Company(code=f"AUD-C1-{uuid.uuid4().hex[:6]}", name="Audit Co One", slug=f"audit-c1-{uuid.uuid4().hex[:6]}", is_active=True)
    c2 = Company(code=f"AUD-C2-{uuid.uuid4().hex[:6]}", name="Audit Co Two", slug=f"audit-c2-{uuid.uuid4().hex[:6]}", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    w1 = Warehouse(company_id=c1.id, code="W1", name="Warehouse One", is_active=True)
    w2 = Warehouse(company_id=c1.id, code="W2", name="Warehouse Two", is_active=True)
    w3 = Warehouse(company_id=c2.id, code="W3", name="Warehouse Three", is_active=True)
    db.add_all([w1, w2, w3])
    db.flush()

    pw = hash_password("StrongPass!123")
    sa = User(email=f"sa-{uuid.uuid4().hex[:6]}@example.com", full_name="SA", password_hash=pw, role="superadmin", is_active=True, company_id=None)
    ca1 = User(email=f"ca1-{uuid.uuid4().hex[:6]}@example.com", full_name="CA1", password_hash=pw, role="company_admin", is_active=True, company_id=c1.id)
    wm1 = User(email=f"wm1-{uuid.uuid4().hex[:6]}@example.com", full_name="WM1", password_hash=pw, role="warehouse_manager", is_active=True, company_id=c1.id)
    ws1 = User(email=f"ws1-{uuid.uuid4().hex[:6]}@example.com", full_name="WS1", password_hash=pw, role="warehouse_staff", is_active=True, company_id=c1.id)
    db.add_all([sa, ca1, wm1, ws1])
    db.flush()

    db.add(UserWarehouseAssignment(user_id=wm1.id, warehouse_id=w1.id))
    db.add(UserWarehouseAssignment(user_id=ws1.id, warehouse_id=w1.id))
    db.commit()
    return c1, c2, w1, w2, w3, sa, ca1, wm1, ws1


def test_secret_sanitization():
    dirty = {
        "password": "my-secret-password",
        "csrf_token": "abc",
        "nested": {"Authorization": "Bearer xyz", "safe": "hello", "api_key": "123"},
        "raw_token": "tok",
    }
    clean = sanitize_value(dirty)
    assert clean["password"] == "[redacted]"
    assert clean["csrf_token"] == "[redacted]"
    assert clean["nested"]["Authorization"] == "[redacted]"
    assert clean["nested"]["api_key"] == "[redacted]"
    assert clean["nested"]["safe"] == "hello"
    assert clean["raw_token"] == "[redacted]"


def test_audit_log_rbac_and_scoping(client: TestClient, test_db_session: Session):
    c1, c2, w1, w2, w3, sa, ca1, wm1, ws1 = _seed_rbac_world(test_db_session)

    # Seed distinct events
    e_c1_w1 = record_audit_event(
        test_db_session, action="inventory.adjustment.created", entity_type="inventory",
        actor=ca1, company_id=c1.id, company_name=c1.name, warehouse_id=w1.id, entity_label="Item W1",
    )
    e_c1_w2 = record_audit_event(
        test_db_session, action="inventory.adjustment.created", entity_type="inventory",
        actor=ca1, company_id=c1.id, company_name=c1.name, warehouse_id=w2.id, entity_label="Item W2",
    )
    e_c1_null_wh = record_audit_event(
        test_db_session, action="settings.company.updated", entity_type="company_settings",
        actor=ca1, company_id=c1.id, company_name=c1.name, warehouse_id=None, entity_label="Settings",
    )
    e_c2_w3 = record_audit_event(
        test_db_session, action="warehouse.created", entity_type="warehouse",
        actor=sa, company_id=c2.id, company_name=c2.name, warehouse_id=w3.id, entity_label="W3",
    )

    # 1. Super Admin sees everything & can filter by company_id
    _login(client, sa.email, "StrongPass!123")
    r_sa = client.get("/api/v1/audit-logs?page_size=100")
    assert r_sa.status_code == 200
    sa_ids = {item["id"] for item in r_sa.json()["items"]}
    assert {str(e_c1_w1.id), str(e_c1_w2.id), str(e_c1_null_wh.id), str(e_c2_w3.id)}.issubset(sa_ids)

    r_sa_c2 = client.get(f"/api/v1/audit-logs?company_id={c2.id}")
    assert r_sa_c2.status_code == 200
    assert {item["id"] for item in r_sa_c2.json()["items"]} == {str(e_c2_w3.id)}

    # Check default pagination = 25 and max = 100
    assert r_sa_c2.json()["page_size"] == 25
    assert client.get("/api/v1/audit-logs?page_size=101").status_code == 422

    # 2. Company Admin sees own company only; cross-company returns 403
    _login(client, ca1.email, "StrongPass!123")
    r_ca = client.get("/api/v1/audit-logs?page_size=100")
    assert r_ca.status_code == 200
    ca_ids = {item["id"] for item in r_ca.json()["items"]}
    assert str(e_c1_w1.id) in ca_ids
    assert str(e_c1_w2.id) in ca_ids
    assert str(e_c1_null_wh.id) in ca_ids
    assert str(e_c2_w3.id) not in ca_ids
    assert client.get(f"/api/v1/audit-logs?company_id={c2.id}").status_code == 403
    assert client.get(f"/api/v1/audit-logs/{e_c2_w3.id}").status_code in (403, 404)

    # 3. Warehouse Manager sees only assigned warehouse (w1); excludes w2 and company-wide NULL warehouse_id
    _login(client, wm1.email, "StrongPass!123")
    r_wm = client.get("/api/v1/audit-logs?page_size=100")
    assert r_wm.status_code == 200
    wm_ids = {item["id"] for item in r_wm.json()["items"]}
    assert str(e_c1_w1.id) in wm_ids
    assert str(e_c1_w2.id) not in wm_ids
    assert str(e_c1_null_wh.id) not in wm_ids
    assert str(e_c2_w3.id) not in wm_ids
    assert client.get(f"/api/v1/audit-logs?warehouse_id={w2.id}").status_code == 403
    assert client.get(f"/api/v1/audit-logs/{e_c1_w2.id}").status_code in (403, 404)

    # 4. Warehouse Staff gets 403 unconditionally
    _login(client, ws1.email, "StrongPass!123")
    assert client.get("/api/v1/audit-logs").status_code == 403
    assert client.get(f"/api/v1/audit-logs/{e_c1_w1.id}").status_code == 403


def test_login_records_audit_events_and_request_id(client: TestClient, test_db_session: Session):
    _, _, _, _, _, sa, _, _, _ = _seed_rbac_world(test_db_session)

    bad = client.post("/api/v1/auth/login", json={"email": sa.email, "password": "wrong-password"})
    assert bad.status_code == 401
    assert "x-request-id" in bad.headers

    good = client.post("/api/v1/auth/login", json={"email": sa.email, "password": "StrongPass!123"})
    assert good.status_code == 200

    failed_evt = test_db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "auth.login.failed", AuditEvent.actor_email_snapshot == sa.email)
    ).first()
    assert failed_evt is not None
    assert failed_evt.outcome == "FAILURE"
    assert failed_evt.request_id == bad.headers["x-request-id"]

    ok_evt = test_db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "auth.login.succeeded", AuditEvent.actor_user_id == sa.id)
    ).first()
    assert ok_evt is not None
    assert ok_evt.outcome == "SUCCESS"
    assert "password" not in str(ok_evt.metadata_json).lower()


def test_company_deletion_preserves_audit_events_and_deletion_audit(client: TestClient, test_db_session: Session):
    c1, _, _, _, _, sa, _, _, _ = _seed_rbac_world(test_db_session)
    csrf = _login(client, sa.email, "StrongPass!123")

    del_resp = client.request(
        "DELETE",
        f"/api/v1/companies/{c1.id}",
        json={"confirmation_name": c1.name},
        headers={"X-CSRF-Token": csrf},
    )
    assert del_resp.status_code == 200, del_resp.text

    evt = test_db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "company.deleted", AuditEvent.company_id == c1.id)
    ).first()
    assert evt is not None
    assert evt.company_name_snapshot == c1.name

    del_audit = test_db_session.scalars(
        select(CompanyDeletionAudit).where(CompanyDeletionAudit.deleted_company_id == c1.id)
    ).first()
    assert del_audit is not None
