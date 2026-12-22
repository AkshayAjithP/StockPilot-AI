import uuid

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Company,
    User,
    UserRole,
    UserWarehouseAssignment,
    Warehouse,
)
from app.services.notification_service import create_notification


def _login(client: TestClient, email: str, password: str = "Pass123!@#") -> dict[str, str]:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return {"X-CSRF-Token": resp.json()["csrf_token"]}


def test_notifications_rbac_warehouse_scope_dedupe_and_read(
    client: TestClient, test_db_session: Session
):
    db = test_db_session
    pw = hash_password("Pass123!@#")
    c1 = Company(id=uuid.uuid4(), code="NT-C1", name="Notif Co1", slug="nt-c1", is_active=True)
    c2 = Company(id=uuid.uuid4(), code="NT-C2", name="Notif Co2", slug="nt-c2", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    w1 = Warehouse(id=uuid.uuid4(), company_id=c1.id, code="NW1", name="North WH", is_active=True)
    w2 = Warehouse(id=uuid.uuid4(), company_id=c1.id, code="NW2", name="South WH", is_active=True)
    ca1 = User(id=uuid.uuid4(), email="ca1.notif@example.com", full_name="CA1", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c1.id, is_active=True)
    wm1 = User(id=uuid.uuid4(), email="wm1.notif@example.com", full_name="WM1", password_hash=pw, role=UserRole.WAREHOUSE_MANAGER.value, company_id=c1.id, is_active=True)
    ca2 = User(id=uuid.uuid4(), email="ca2.notif@example.com", full_name="CA2", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c2.id, is_active=True)
    db.add_all([w1, w2, ca1, wm1, ca2])
    db.flush()
    db.add(UserWarehouseAssignment(user_id=wm1.id, warehouse_id=w1.id))

    # Create notifications with dedupe check
    n1 = create_notification(
        db,
        company_id=c1.id,
        warehouse_id=w1.id,
        event_type="LOW_STOCK",
        severity="WARNING",
        title="Low Stock NW1",
        message="Widget is below threshold",
        dedupe_key="low_stock:w1:p1",
    )
    n1_dup = create_notification(
        db,
        company_id=c1.id,
        warehouse_id=w1.id,
        event_type="LOW_STOCK",
        severity="WARNING",
        title="Low Stock NW1",
        message="Duplicate attempt",
        dedupe_key="low_stock:w1:p1",
    )
    assert n1_dup.id == n1.id

    n2 = create_notification(
        db,
        company_id=c1.id,
        warehouse_id=w2.id,
        event_type="OUT_OF_STOCK",
        severity="CRITICAL",
        title="Out of Stock NW2",
        message="Bolt out of stock",
        dedupe_key="oos:w2:p2",
    )
    create_notification(
        db,
        company_id=c2.id,
        event_type="PO_STATUS",
        severity="INFO",
        title="C2 PO Approved",
        message="Other company event",
        dedupe_key="po:c2:1",
    )
    db.commit()

    # Company Admin 1 sees BOTH W1 & W2 (2 unread), NOT C2
    headers_ca1 = _login(client, ca1.email)
    assert client.get("/api/v1/notifications/unread-count").json()["unread_count"] == 2
    list_ca1 = client.get("/api/v1/notifications").json()
    assert list_ca1["total"] == 2

    # Warehouse Manager 1 assigned ONLY to W1 sees ONLY n1 (1 unread)
    headers_wm1 = _login(client, wm1.email)
    assert client.get("/api/v1/notifications/unread-count").json()["unread_count"] == 1
    list_wm1 = client.get("/api/v1/notifications").json()
    assert [x["id"] for x in list_wm1["items"]] == [str(n1.id)]

    # WM1 cannot mark W2's notification read (404 anti-enumeration)
    assert client.patch(f"/api/v1/notifications/{n2.id}/read", headers=headers_wm1).status_code == 404

    # WM1 marks n1 read -> unread count drops to 0
    r_read = client.patch(f"/api/v1/notifications/{n1.id}/read", headers=headers_wm1)
    assert r_read.status_code == 200 and r_read.json()["is_read"] is True
    assert client.get("/api/v1/notifications/unread-count").json()["unread_count"] == 0

    # CA1 marks all remaining read
    headers_ca1 = _login(client, ca1.email)
    assert client.post("/api/v1/notifications/mark-all-read", headers=headers_ca1).json()["updated_count"] == 1
    assert client.get("/api/v1/notifications/unread-count").json()["unread_count"] == 0

    # CA2 still has 1 unread notification (isolated)
    _login(client, ca2.email)
    assert client.get("/api/v1/notifications/unread-count").json()["unread_count"] == 1
