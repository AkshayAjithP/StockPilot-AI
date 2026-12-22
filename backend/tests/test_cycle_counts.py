from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AuditEvent,
    Category,
    Company,
    InventoryBalance,
    Product,
    StockAdjustmentRequest,
    StockLedgerEntry,
    User,
    UserWarehouseAssignment,
    Warehouse,
)
from app.services.auth_service import hash_password


def _login(client: TestClient, email: str, password: str = "StrongPass!123") -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _seed_world(db: Session):
    sfx = uuid.uuid4().hex[:6]
    c1 = Company(code=f"G14A-{sfx}".upper(), name=f"G14 Alpha {sfx}", slug=f"g14a-{sfx}", is_active=True)
    c2 = Company(code=f"G14B-{sfx}".upper(), name=f"G14 Beta {sfx}", slug=f"g14b-{sfx}", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    w1 = Warehouse(company_id=c1.id, code="W1", name="WH One", is_active=True)
    db.add(w1)
    db.flush()

    cat = Category(company_id=c1.id, code="C1", name="Cat1", is_active=True)
    db.add(cat)
    db.flush()

    p1 = Product(company_id=c1.id, category_id=cat.id, sku=f"P1-{sfx}".upper(), name="Prod One", unit_of_measure="Piece (pcs)", is_active=True)
    p2 = Product(company_id=c1.id, category_id=cat.id, sku=f"P2-{sfx}".upper(), name="Prod Two", unit_of_measure="Piece (pcs)", is_active=True)
    db.add_all([p1, p2])
    db.flush()

    b1 = InventoryBalance(company_id=c1.id, warehouse_id=w1.id, product_id=p1.id, on_hand_qty=Decimal("20.0000"))
    b2 = InventoryBalance(company_id=c1.id, warehouse_id=w1.id, product_id=p2.id, on_hand_qty=Decimal("10.0000"))
    db.add_all([b1, b2])
    db.flush()

    pw = hash_password("StrongPass!123")
    ca1 = User(email=f"ca1-{sfx}@example.com", full_name="CA1", password_hash=pw, role="company_admin", is_active=True, company_id=c1.id)
    ca2 = User(email=f"ca2-{sfx}@example.com", full_name="CA2", password_hash=pw, role="company_admin", is_active=True, company_id=c2.id)
    wm1 = User(email=f"wm1-{sfx}@example.com", full_name="WM1", password_hash=pw, role="warehouse_manager", is_active=True, company_id=c1.id)
    ws1 = User(email=f"ws1-{sfx}@example.com", full_name="WS1", password_hash=pw, role="warehouse_staff", is_active=True, company_id=c1.id)
    db.add_all([ca1, ca2, wm1, ws1])
    db.flush()
    db.add_all([
        UserWarehouseAssignment(user_id=wm1.id, warehouse_id=w1.id),
        UserWarehouseAssignment(user_id=ws1.id, warehouse_id=w1.id),
    ])
    db.commit()
    return c1, c2, w1, p1, p2, b1, b2, ca1, ca2, wm1, ws1


def test_full_cycle_count_with_blind_mode_and_g07_reconciliation(client: TestClient, test_db_session: Session):
    c1, _, w1, p1, p2, b1, b2, ca1, ca2, wm1, ws1 = _seed_world(test_db_session)

    # Manager creates blind-count full warehouse session
    wm_csrf = _login(client, wm1.email)
    r_create = client.post(
        "/api/v1/inventory/cycle-counts",
        json={
            "warehouse_id": str(w1.id),
            "name": "Q4 Blind Count",
            "scope_type": "FULL_WAREHOUSE",
            "blind_count": True,
            "assigned_counter_id": str(ws1.id),
        },
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert r_create.status_code == 201, r_create.text
    sess_id = r_create.json()["id"]
    assert r_create.json()["status"] == "DRAFT"
    assert len(r_create.json()["lines"]) == 2

    # Start counting -> captures authoritative snapshots without changing balances
    r_start = client.post(f"/api/v1/inventory/cycle-counts/{sess_id}/start", headers={"X-CSRF-Token": wm_csrf})
    assert r_start.status_code == 200, r_start.text
    assert r_start.json()["status"] == "IN_PROGRESS"
    lines_by_pid = {ln["product"]["id"]: ln for ln in r_start.json()["lines"]}
    l1_id = lines_by_pid[str(p1.id)]["id"]
    l2_id = lines_by_pid[str(p2.id)]["id"]

    # Staff sees BLIND view (snapshot and variance hidden!)
    ws_csrf = _login(client, ws1.email)
    r_blind = client.get(f"/api/v1/inventory/cycle-counts/{sess_id}")
    assert r_blind.status_code == 200
    assert r_blind.json()["lines"][0]["system_on_hand_snapshot"] is None
    assert r_blind.json()["lines"][0]["variance_qty"] is None

    # Staff records counts: p1=17 (-3 variance), p2=10 (0 variance)
    assert client.put(
        f"/api/v1/inventory/cycle-counts/{sess_id}/lines/{l1_id}",
        json={"counted_qty": "17", "notes": "3 missing"},
        headers={"X-CSRF-Token": ws_csrf},
    ).status_code == 200
    assert client.put(
        f"/api/v1/inventory/cycle-counts/{sess_id}/lines/{l2_id}",
        json={"counted_qty": "10"},
        headers={"X-CSRF-Token": ws_csrf},
    ).status_code == 200

    # Inventory balances & ledger remain UNCHANGED after physical counts
    test_db_session.refresh(b1)
    test_db_session.refresh(b2)
    assert Decimal(b1.on_hand_qty) == Decimal("20.0000")
    assert Decimal(b2.on_hand_qty) == Decimal("10.0000")
    assert test_db_session.scalar(select(func.count(StockLedgerEntry.id)).where(StockLedgerEntry.company_id == c1.id)) == 0

    # Submit for review
    r_sub = client.post(f"/api/v1/inventory/cycle-counts/{sess_id}/submit", headers={"X-CSRF-Token": ws_csrf})
    assert r_sub.status_code == 200
    assert r_sub.json()["status"] == "PENDING_REVIEW"

    # Cross-company admin cannot see session
    _login(client, ca2.email)
    assert client.get(f"/api/v1/inventory/cycle-counts/{sess_id}").status_code == 404

    # Manager reconciles via G-07 -> creates 1 adjustment request (for p1 only), skips zero-variance p2
    wm_csrf = _login(client, wm1.email)
    r_rec = client.post(f"/api/v1/inventory/cycle-counts/{sess_id}/reconcile", headers={"X-CSRF-Token": wm_csrf})
    assert r_rec.status_code == 200, r_rec.text
    assert r_rec.json()["created_requests_count"] == 1
    assert r_rec.json()["skipped_zero_variance_count"] == 1

    # Idempotent reconcile retry creates ZERO duplicate requests
    r_rec2 = client.post(f"/api/v1/inventory/cycle-counts/{sess_id}/reconcile", headers={"X-CSRF-Token": wm_csrf})
    assert r_rec2.status_code == 200
    assert r_rec2.json()["created_requests_count"] == 0
    assert r_rec2.json()["already_linked_count"] == 1

    # Completing session BEFORE G-07 approval is BLOCKED (409)
    assert client.post(f"/api/v1/inventory/cycle-counts/{sess_id}/complete", headers={"X-CSRF-Token": wm_csrf}).status_code == 409

    # Company Admin approves the linked G-07 request
    adj_req_id = next(ln["adjustment_request_id"] for ln in r_rec.json()["session"]["lines"] if ln["product"]["id"] == str(p1.id))
    ca1_csrf = _login(client, ca1.email)
    assert client.post(f"/api/v1/inventory/adjustment-requests/{adj_req_id}/approve", headers={"X-CSRF-Token": ca1_csrf}).status_code == 200

    # Now balance is 17 and session can be COMPLETED!
    test_db_session.refresh(b1)
    assert Decimal(b1.on_hand_qty) == Decimal("17.0000")
    r_comp = client.post(f"/api/v1/inventory/cycle-counts/{sess_id}/complete", headers={"X-CSRF-Token": ca1_csrf})
    assert r_comp.status_code == 200
    assert r_comp.json()["status"] == "COMPLETED"

    # Verify G-05 audit trail
    actions = {e.action for e in test_db_session.scalars(select(AuditEvent).where(AuditEvent.company_id == c1.id)).all()}
    assert {
        "cycle_count.created",
        "cycle_count.started",
        "cycle_count.entry_recorded",
        "cycle_count.submitted",
        "cycle_count.adjustment_linked",
        "cycle_count.completed",
    }.issubset(actions)


def test_cancel_cycle_count_creates_no_ledger_entry(client: TestClient, test_db_session: Session):
    c1, _, w1, p1, _, _, _, _, _, wm1, ws1 = _seed_world(test_db_session)
    wm_csrf = _login(client, wm1.email)
    r_create = client.post(
        "/api/v1/inventory/cycle-counts",
        json={
            "warehouse_id": str(w1.id),
            "name": "Temp Count",
            "scope_type": "SELECTED_PRODUCTS",
            "product_ids": [str(p1.id)],
        },
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert r_create.status_code == 201
    sess_id = r_create.json()["id"]

    # Staff cannot cancel
    ws_csrf = _login(client, ws1.email)
    assert client.post(
        f"/api/v1/inventory/cycle-counts/{sess_id}/cancel",
        json={"reason": "Nope"},
        headers={"X-CSRF-Token": ws_csrf},
    ).status_code == 403

    wm_csrf = _login(client, wm1.email)
    r_can = client.post(
        f"/api/v1/inventory/cycle-counts/{sess_id}/cancel",
        json={"reason": "Scheduled wrong day"},
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert r_can.status_code == 200
    assert r_can.json()["status"] == "CANCELLED"
    assert test_db_session.scalar(select(func.count(StockLedgerEntry.id)).where(StockLedgerEntry.company_id == c1.id)) == 0
