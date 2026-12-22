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
    c1 = Company(code=f"G7A-{sfx}".upper(), name=f"G7 Alpha {sfx}", slug=f"g7a-{sfx}", is_active=True)
    c2 = Company(code=f"G7B-{sfx}".upper(), name=f"G7 Beta {sfx}", slug=f"g7b-{sfx}", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    w1 = Warehouse(company_id=c1.id, code="W1", name="WH One", is_active=True)
    w2 = Warehouse(company_id=c1.id, code="W2", name="WH Two", is_active=True)
    db.add_all([w1, w2])
    db.flush()

    cat = Category(company_id=c1.id, code="CAT1", name="Category 1", is_active=True)
    db.add(cat)
    db.flush()

    prod = Product(
        company_id=c1.id,
        category_id=cat.id,
        sku=f"SKU-{sfx}".upper(),
        name="Steel Bolt",
        unit_of_measure="Piece (pcs)",
        is_active=True,
    )
    db.add(prod)
    db.flush()

    bal = InventoryBalance(
        company_id=c1.id,
        warehouse_id=w1.id,
        product_id=prod.id,
        on_hand_qty=Decimal("50.0000"),
        reserved_qty=Decimal("10.0000"),
    )
    db.add(bal)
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
    return c1, c2, w1, w2, prod, bal, ca1, ca2, wm1, ws1


def test_full_approval_workflow_and_no_stock_change_until_approved(client: TestClient, test_db_session: Session):
    c1, _, w1, _, prod, bal, ca1, _, wm1, ws1 = _seed_world(test_db_session)

    # 1. Staff submits decrease request for assigned warehouse
    ws_csrf = _login(client, ws1.email)
    r_create = client.post(
        "/api/v1/inventory/adjustment-requests",
        json={
            "warehouse_id": str(w1.id),
            "product_id": str(prod.id),
            "adjustment_type": "DECREASE",
            "quantity": "5",
            "reason_code": "DAMAGED",
            "notes": "5 bolts bent",
        },
        headers={"X-CSRF-Token": ws_csrf},
    )
    assert r_create.status_code == 201, r_create.text
    req_data = r_create.json()
    req_id = req_data["id"]
    assert req_data["status"] == "PENDING_APPROVAL"
    assert req_data["system_on_hand_at_request"] == "50.0000"
    assert req_data["expected_on_hand_after"] == "45.0000"
    assert req_data["quantity_delta"] == "-5.0000"

    # Verify stock balance & ledger are UNCHANGED while pending
    test_db_session.refresh(bal)
    assert Decimal(bal.on_hand_qty) == Decimal("50.0000")
    assert test_db_session.scalar(select(func.count(StockLedgerEntry.id)).where(StockLedgerEntry.company_id == c1.id)) == 0

    # Staff cannot approve or reject
    assert client.post(f"/api/v1/inventory/adjustment-requests/{req_id}/approve", headers={"X-CSRF-Token": ws_csrf}).status_code == 403
    assert client.post(f"/api/v1/inventory/adjustment-requests/{req_id}/reject", json={"reason": "Nope"}, headers={"X-CSRF-Token": ws_csrf}).status_code == 403

    # Missing CSRF rejected
    assert client.post(f"/api/v1/inventory/adjustment-requests/{req_id}/approve").status_code == 403

    # 2. Warehouse Manager approves -> creates EXACTLY ONE ledger entry & updates balance
    wm_csrf = _login(client, wm1.email)
    r_app = client.post(
        f"/api/v1/inventory/adjustment-requests/{req_id}/approve",
        json={"decision_notes": "Verified damaged"},
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert r_app.status_code == 200, r_app.text
    assert r_app.json()["status"] == "APPROVED"
    assert r_app.json()["ledger_entry_id"] is not None

    test_db_session.refresh(bal)
    assert Decimal(bal.on_hand_qty) == Decimal("45.0000")
    assert Decimal(bal.reserved_qty) == Decimal("10.0000")
    assert test_db_session.scalar(select(func.count(StockLedgerEntry.id)).where(StockLedgerEntry.company_id == c1.id)) == 1

    # 3. Duplicate approval retry is idempotent — STILL only 1 ledger entry
    r_retry = client.post(
        f"/api/v1/inventory/adjustment-requests/{req_id}/approve",
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert r_retry.status_code == 200
    assert r_retry.json()["replayed"] is True
    assert test_db_session.scalar(select(func.count(StockLedgerEntry.id)).where(StockLedgerEntry.company_id == c1.id)) == 1

    # Audit events present
    actions = {
        e.action for e in test_db_session.scalars(
            select(AuditEvent).where(AuditEvent.company_id == c1.id)
        ).all()
    }
    assert "adjustment_request.submitted" in actions
    assert "adjustment_request.approved" in actions


def test_self_approval_blocked_and_cross_scope_isolation(client: TestClient, test_db_session: Session):
    _, _, w1, w2, prod, _, ca1, ca2, wm1, ws1 = _seed_world(test_db_session)

    # Manager submits request in W1
    wm_csrf = _login(client, wm1.email)
    r = client.post(
        "/api/v1/inventory/adjustment-requests",
        json={
            "warehouse_id": str(w1.id),
            "product_id": str(prod.id),
            "adjustment_type": "INCREASE",
            "quantity": "3",
            "reason_code": "FOUND",
        },
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert r.status_code == 201
    req_id = r.json()["id"]

    # Self-approval BLOCKED (403)
    assert client.post(
        f"/api/v1/inventory/adjustment-requests/{req_id}/approve",
        headers={"X-CSRF-Token": wm_csrf},
    ).status_code == 403

    # Unassigned warehouse request BLOCKED for staff/manager
    assert client.post(
        "/api/v1/inventory/adjustment-requests",
        json={
            "warehouse_id": str(w2.id),
            "product_id": str(prod.id),
            "adjustment_type": "INCREASE",
            "quantity": "2",
            "reason_code": "FOUND",
        },
        headers={"X-CSRF-Token": wm_csrf},
    ).status_code in (403, 404)

    # Cross-company admin cannot see or approve
    ca2_csrf = _login(client, ca2.email)
    assert client.get(f"/api/v1/inventory/adjustment-requests/{req_id}").status_code == 404
    assert client.post(
        f"/api/v1/inventory/adjustment-requests/{req_id}/approve",
        headers={"X-CSRF-Token": ca2_csrf},
    ).status_code == 404

    # Company Admin 1 (different user) CAN approve
    ca1_csrf = _login(client, ca1.email)
    ok = client.post(
        f"/api/v1/inventory/adjustment-requests/{req_id}/approve",
        headers={"X-CSRF-Token": ca1_csrf},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "APPROVED"


def test_stale_request_rejected_and_reject_cancel_create_no_ledger_entry(client: TestClient, test_db_session: Session):
    c1, _, w1, _, prod, bal, ca1, _, wm1, ws1 = _seed_world(test_db_session)

    # Submit request at on_hand = 50
    ws_csrf = _login(client, ws1.email)
    r_stale = client.post(
        "/api/v1/inventory/adjustment-requests",
        json={
            "warehouse_id": str(w1.id),
            "product_id": str(prod.id),
            "adjustment_type": "DECREASE",
            "quantity": "5",
            "reason_code": "CYCLE_COUNT",
        },
        headers={"X-CSRF-Token": ws_csrf},
    )
    assert r_stale.status_code == 201
    stale_id = r_stale.json()["id"]

    # Mutate stock behind the scenes to simulate concurrent movement
    bal.on_hand_qty = Decimal("42.0000")
    test_db_session.commit()

    # Approving stale request fails with 409 and creates NO ledger entry
    wm_csrf = _login(client, wm1.email)
    r_stale_app = client.post(
        f"/api/v1/inventory/adjustment-requests/{stale_id}/approve",
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert r_stale_app.status_code == 409
    assert "stale" in r_stale_app.json()["detail"].lower()
    assert test_db_session.scalar(select(func.count(StockLedgerEntry.id)).where(StockLedgerEntry.company_id == c1.id)) == 0

    # Reject requires reason and creates no ledger entry
    r_rej = client.post(
        f"/api/v1/inventory/adjustment-requests/{stale_id}/reject",
        json={"reason": "Outdated count after shipment"},
        headers={"X-CSRF-Token": wm_csrf},
    )
    assert r_rej.status_code == 200
    assert r_rej.json()["status"] == "REJECTED"
    assert test_db_session.scalar(select(func.count(StockLedgerEntry.id)).where(StockLedgerEntry.company_id == c1.id)) == 0

    # Cancel flow creates no ledger entry
    ws_csrf = _login(client, ws1.email)
    r_can_req = client.post(
        "/api/v1/inventory/adjustment-requests",
        json={
            "warehouse_id": str(w1.id),
            "product_id": str(prod.id),
            "adjustment_type": "INCREASE",
            "quantity": "2",
            "reason_code": "FOUND",
        },
        headers={"X-CSRF-Token": ws_csrf},
    )
    assert r_can_req.status_code == 201
    can_id = r_can_req.json()["id"]
    r_can = client.post(
        f"/api/v1/inventory/adjustment-requests/{can_id}/cancel",
        json={"reason": "Miscounted"},
        headers={"X-CSRF-Token": ws_csrf},
    )
    assert r_can.status_code == 200
    assert r_can.json()["status"] == "CANCELLED"
    assert test_db_session.scalar(select(func.count(StockLedgerEntry.id)).where(StockLedgerEntry.company_id == c1.id)) == 0

    # Reserved-stock protection: on_hand=42, reserved=10 -> decrease by 35 must fail
    r_over = client.post(
        "/api/v1/inventory/adjustment-requests",
        json={
            "warehouse_id": str(w1.id),
            "product_id": str(prod.id),
            "adjustment_type": "DECREASE",
            "quantity": "35",
            "reason_code": "THEFT_LOSS",
        },
        headers={"X-CSRF-Token": ws_csrf},
    )
    assert r_over.status_code == 409
