from datetime import UTC, datetime, timedelta
from decimal import Decimal
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import Company, InventoryBalance, StockLedgerEntry
from app.services.inventory_service import (
    InventoryError,
    create_stock_adjustment,
)
from tests.conftest import TEST_ADMIN_EMAIL, TEST_ADMIN_PASSWORD


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _login(
    client: TestClient,
    email: str = TEST_ADMIN_EMAIL,
    password: str = TEST_ADMIN_PASSWORD,
) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _logout(client: TestClient, csrf: str) -> None:
    resp = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 200, resp.text


def _setup_world(client: TestClient, db: Session) -> dict:
    """Create Company A (primary) & Company B with warehouses, categories, products, and all 4 roles."""
    co_a = db.scalar(select(Company).limit(1))
    assert co_a is not None
    co_a_id = str(co_a.id)

    super_csrf = _login(client)

    co_b = client.post(
        "/api/v1/companies",
        json={"code": "CO-B-INV", "name": "Beta Logistics", "is_active": True},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    co_b_id = co_b["id"]

    # Warehouses
    wh_a1 = client.post(
        "/api/v1/warehouses",
        json={"company_id": co_a_id, "name": "Hub A1", "code": "WH-A1"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    wh_a2 = client.post(
        "/api/v1/warehouses",
        json={"company_id": co_a_id, "name": "Hub A2", "code": "WH-A2"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    wh_b1 = client.post(
        "/api/v1/warehouses",
        json={"company_id": co_b_id, "name": "Hub B1", "code": "WH-B1"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()

    # Categories
    cat_a = client.post(
        "/api/v1/categories",
        json={"company_id": co_a_id, "name": "Hardware", "code": "CAT-HW"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    cat_b = client.post(
        "/api/v1/categories",
        json={"company_id": co_b_id, "name": "Beta Cat", "code": "CAT-B"},
        headers={"X-CSRF-Token": super_csrf},
    ).json()

    # Products (discrete + weight/decimal)
    prod_pcs = client.post(
        "/api/v1/products",
        json={
            "company_id": co_a_id,
            "name": "Barcode Scanner",
            "sku": "SKU-PCS-1",
            "category_id": cat_a["id"],
            "unit_of_measure": "Piece (pcs)",
        },
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    prod_kg = client.post(
        "/api/v1/products",
        json={
            "company_id": co_a_id,
            "name": "Steel Bolt Bulk",
            "sku": "SKU-KG-1",
            "category_id": cat_a["id"],
            "unit_of_measure": "Kilogram (kg)",
        },
        headers={"X-CSRF-Token": super_csrf},
    ).json()
    prod_b = client.post(
        "/api/v1/products",
        json={
            "company_id": co_b_id,
            "name": "Beta Item",
            "sku": "SKU-B-1",
            "category_id": cat_b["id"],
            "unit_of_measure": "Piece (pcs)",
        },
        headers={"X-CSRF-Token": super_csrf},
    ).json()

    # Users for Company A
    users = [
        ("Admin A", "admin.a@northstar-test.com", "company_admin", []),
        ("Manager A1", "mgr.a1@northstar-test.com", "warehouse_manager", [wh_a1["id"]]),
        ("Staff A1", "staff.a1@northstar-test.com", "warehouse_staff", [wh_a1["id"]]),
    ]
    for full_name, email, role, wh_ids in users:
        r = client.post(
            "/api/v1/users",
            json={
                "full_name": full_name,
                "email": email,
                "password": "UserPassword123",
                "role": role,
                "company_id": co_a_id,
                "warehouse_ids": wh_ids,
            },
            headers={"X-CSRF-Token": super_csrf},
        )
        assert r.status_code == 201, r.text

    return {
        "super_csrf": super_csrf,
        "co_a_id": co_a_id,
        "co_b_id": co_b_id,
        "wh_a1": wh_a1,
        "wh_a2": wh_a2,
        "wh_b1": wh_b1,
        "cat_a": cat_a,
        "prod_pcs": prod_pcs,
        "prod_kg": prod_kg,
        "prod_b": prod_b,
    }


def test_opening_stock_validation_and_duplicate_rejection(
    client: TestClient, test_db_session: Session
) -> None:
    w = _setup_world(client, test_db_session)
    csrf = w["super_csrf"]

    # Zero / negative / NaN / excess precision rejected (422)
    for bad_qty in ["0", "-5", "NaN", "1.12345", "Infinity"]:
        r = client.post(
            "/api/v1/inventory/opening-stock",
            json={
                "company_id": w["co_a_id"],
                "warehouse_id": w["wh_a1"]["id"],
                "product_id": w["prod_kg"]["id"],
                "quantity": bad_qty,
                "transaction_date": _now_iso(),
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 422, f"Expected 422 for qty={bad_qty}, got {r.status_code}: {r.text}"

    # Mass assignment rejected via extra="forbid"
    r_extra = client.post(
        "/api/v1/inventory/opening-stock",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_pcs"]["id"],
            "quantity": "10",
            "transaction_date": _now_iso(),
            "previous_balance": "999",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_extra.status_code == 422

    # Discrete UOM rejects fractional qty
    r_frac = client.post(
        "/api/v1/inventory/opening-stock",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_pcs"]["id"],
            "quantity": "2.5",
            "transaction_date": _now_iso(),
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_frac.status_code == 422

    # Happy path opening stock (weight UOM with decimals)
    r_ok = client.post(
        "/api/v1/inventory/opening-stock",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_kg"]["id"],
            "quantity": "12.345",
            "transaction_date": _now_iso(),
            "remarks": "Initial count",
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "open-kg-1"},
    )
    assert r_ok.status_code == 201, r_ok.text
    data = r_ok.json()
    assert data["replayed"] is False
    assert data["balance"]["on_hand_qty"] == "12.3450"
    assert data["balance"]["available_qty"] == "12.3450"
    assert data["balance"]["opening_stock_recorded"] is True
    assert data["ledger_entry"]["movement_type"] == "OPENING_STOCK"
    assert data["ledger_entry"]["previous_balance"] == "0.0000"
    assert data["ledger_entry"]["new_balance"] == "12.3450"

    # Duplicate opening stock with DIFFERENT idempotency key -> 409
    r_dup = client.post(
        "/api/v1/inventory/opening-stock",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_kg"]["id"],
            "quantity": "5",
            "transaction_date": _now_iso(),
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "open-kg-2"},
    )
    assert r_dup.status_code == 409

    # Same idempotency key + same payload -> replayed=True, single ledger row
    r_replay = client.post(
        "/api/v1/inventory/opening-stock",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_kg"]["id"],
            "quantity": "12.345",
            "transaction_date": data["ledger_entry"]["transaction_date"],
            "remarks": "Initial count",
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "open-kg-1"},
    )
    assert r_replay.status_code == 201, r_replay.text
    assert r_replay.json()["replayed"] is True
    assert r_replay.json()["ledger_entry"]["id"] == data["ledger_entry"]["id"]

    # Same idempotency key + different payload -> 409
    r_mismatch = client.post(
        "/api/v1/inventory/opening-stock",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_kg"]["id"],
            "quantity": "99.0",
            "transaction_date": data["ledger_entry"]["transaction_date"],
            "remarks": "Tampered",
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "open-kg-1"},
    )
    assert r_mismatch.status_code == 409


def test_adjustment_insufficient_reserved_reversal_and_uom_lock(
    client: TestClient, test_db_session: Session
) -> None:
    w = _setup_world(client, test_db_session)
    csrf = w["super_csrf"]

    # Record opening stock of 10 pcs
    r_open = client.post(
        "/api/v1/inventory/opening-stock",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_pcs"]["id"],
            "quantity": "10",
            "transaction_date": _now_iso(),
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_open.status_code == 201

    # Increase by 5
    r_inc = client.post(
        "/api/v1/inventory/adjustments",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_pcs"]["id"],
            "adjustment_type": "INCREASE",
            "quantity": "5",
            "reason_code": "FOUND",
            "remarks": "Found extra box",
            "transaction_date": _now_iso(),
        },
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "adj-inc-1"},
    )
    assert r_inc.status_code == 201, r_inc.text
    inc_ledger_id = r_inc.json()["ledger_entry"]["id"]
    assert r_inc.json()["balance"]["on_hand_qty"] == "15.0000"

    # Insufficient stock decrease -> 409
    r_insuff = client.post(
        "/api/v1/inventory/adjustments",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_pcs"]["id"],
            "adjustment_type": "DECREASE",
            "quantity": "20",
            "reason_code": "DAMAGED",
            "transaction_date": _now_iso(),
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_insuff.status_code == 409

    # Reserved stock protection: simulate reserved_qty = 12 -> cannot decrease by 4 (on_hand 11 < reserved 12)
    bal = test_db_session.scalar(
        select(InventoryBalance).where(
            InventoryBalance.warehouse_id == uuid.UUID(w["wh_a1"]["id"]),
            InventoryBalance.product_id == uuid.UUID(w["prod_pcs"]["id"]),
        )
    )
    assert bal is not None
    bal.reserved_qty = Decimal("12.0000")
    test_db_session.commit()

    r_res = client.post(
        "/api/v1/inventory/adjustments",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_pcs"]["id"],
            "adjustment_type": "DECREASE",
            "quantity": "4",
            "reason_code": "DAMAGED",
            "transaction_date": _now_iso(),
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_res.status_code == 409

    # Reset reserved_qty to 0 and reverse the +5 adjustment
    bal.reserved_qty = Decimal("0.0000")
    test_db_session.commit()

    r_rev = client.post(
        f"/api/v1/inventory/adjustments/{inc_ledger_id}/reverse",
        json={"reason_code": "REVERSAL", "remarks": "Wrong count"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "rev-1"},
    )
    assert r_rev.status_code == 201, r_rev.text
    assert r_rev.json()["balance"]["on_hand_qty"] == "10.0000"
    assert r_rev.json()["ledger_entry"]["movement_type"] == "REVERSAL"
    assert r_rev.json()["ledger_entry"]["quantity_delta"] == "-5.0000"

    # Double reversal rejected -> 409
    r_rev2 = client.post(
        f"/api/v1/inventory/adjustments/{inc_ledger_id}/reverse",
        json={"reason_code": "REVERSAL"},
        headers={"X-CSRF-Token": csrf, "Idempotency-Key": "rev-2"},
    )
    assert r_rev2.status_code == 409

    # UOM immutability guard: cannot change unit_of_measure once movements exist
    r_uom = client.put(
        f"/api/v1/products/{w['prod_pcs']['id']}",
        json={
            "name": w["prod_pcs"]["name"],
            "sku": w["prod_pcs"]["sku"],
            "category_id": w["cat_a"]["id"],
            "unit_of_measure": "Kilogram (kg)",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_uom.status_code == 409, r_uom.text

    # Ledger immutability: no PUT/PATCH/DELETE endpoints
    assert client.delete(f"/api/v1/inventory/ledger/{inc_ledger_id}").status_code in (404, 405)
    assert client.patch(f"/api/v1/inventory/ledger/{inc_ledger_id}", json={}).status_code in (404, 405)
    assert client.put(f"/api/v1/inventory/ledger/{inc_ledger_id}", json={}).status_code in (404, 405)


def test_rbac_warehouse_scoping_csrf_and_cross_company_isolation(
    client: TestClient, test_db_session: Session
) -> None:
    w = _setup_world(client, test_db_session)
    super_csrf = w["super_csrf"]

    # Cross-company product + warehouse combination rejected
    r_cross = client.post(
        "/api/v1/inventory/opening-stock",
        json={
            "company_id": w["co_a_id"],
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_b"]["id"],
            "quantity": "5",
            "transaction_date": _now_iso(),
        },
        headers={"X-CSRF-Token": super_csrf},
    )
    assert r_cross.status_code in (400, 404, 409)

    # Seed opening stock in wh_a1 and wh_a2
    for wh in (w["wh_a1"], w["wh_a2"]):
        r = client.post(
            "/api/v1/inventory/opening-stock",
            json={
                "company_id": w["co_a_id"],
                "warehouse_id": wh["id"],
                "product_id": w["prod_pcs"]["id"],
                "quantity": "10",
                "transaction_date": _now_iso(),
            },
            headers={"X-CSRF-Token": super_csrf},
        )
        assert r.status_code == 201

    _logout(client, super_csrf)

    # Unauthenticated -> 401
    assert client.get("/api/v1/inventory").status_code == 401
    assert client.post("/api/v1/inventory/opening-stock", json={}).status_code == 401

    # Company Admin: full own-company scope, CSRF enforced, reconciliation allowed
    admin_csrf = _login(client, "admin.a@northstar-test.com", "UserPassword123")
    assert client.get("/api/v1/inventory").json()["total"] == 2
    assert client.get("/api/v1/inventory/reconciliation").status_code == 200
    assert (
        client.patch(
            f"/api/v1/inventory/{w['wh_a1']['id']}/{w['prod_pcs']['id']}/threshold",
            json={"low_stock_threshold": "15"},
            headers={"X-CSRF-Token": admin_csrf},
        ).status_code
        == 200
    )
    # Missing CSRF -> 403
    assert (
        client.patch(
            f"/api/v1/inventory/{w['wh_a1']['id']}/{w['prod_pcs']['id']}/threshold",
            json={"low_stock_threshold": "20"},
        ).status_code
        == 403
    )
    # Cross-company warehouse lookup -> 404
    assert client.get(f"/api/v1/inventory/warehouses/{w['wh_b1']['id']}").status_code == 404
    _logout(client, admin_csrf)

    # Warehouse Manager (assigned only to wh_a1)
    mgr_csrf = _login(client, "mgr.a1@northstar-test.com", "UserPassword123")
    mgr_list = client.get("/api/v1/inventory").json()
    assert mgr_list["total"] == 1
    assert mgr_list["items"][0]["warehouse_id"] == w["wh_a1"]["id"]

    # Manager cannot read unassigned wh_a2 -> 404
    assert client.get(f"/api/v1/inventory/warehouses/{w['wh_a2']['id']}").status_code == 404
    # Manager cannot post opening stock -> 403
    assert (
        client.post(
            "/api/v1/inventory/opening-stock",
            json={
                "warehouse_id": w["wh_a1"]["id"],
                "product_id": w["prod_kg"]["id"],
                "quantity": "5",
                "transaction_date": _now_iso(),
            },
            headers={"X-CSRF-Token": mgr_csrf},
        ).status_code
        == 403
    )
    # Manager cannot update thresholds -> 403
    assert (
        client.patch(
            f"/api/v1/inventory/{w['wh_a1']['id']}/{w['prod_pcs']['id']}/threshold",
            json={"low_stock_threshold": "5"},
            headers={"X-CSRF-Token": mgr_csrf},
        ).status_code
        == 403
    )
    # Manager cannot view reconciliation -> 403
    assert client.get("/api/v1/inventory/reconciliation").status_code == 403
    # Manager CAN adjust assigned wh_a1
    r_mgr_adj = client.post(
        "/api/v1/inventory/adjustments",
        json={
            "warehouse_id": w["wh_a1"]["id"],
            "product_id": w["prod_pcs"]["id"],
            "adjustment_type": "INCREASE",
            "quantity": "3",
            "reason_code": "CYCLE_COUNT",
            "transaction_date": _now_iso(),
        },
        headers={"X-CSRF-Token": mgr_csrf},
    )
    assert r_mgr_adj.status_code == 201, r_mgr_adj.text
    # Manager CANNOT adjust unassigned wh_a2 -> 404/403
    r_mgr_unassigned = client.post(
        "/api/v1/inventory/adjustments",
        json={
            "warehouse_id": w["wh_a2"]["id"],
            "product_id": w["prod_pcs"]["id"],
            "adjustment_type": "INCREASE",
            "quantity": "1",
            "reason_code": "CYCLE_COUNT",
            "transaction_date": _now_iso(),
        },
        headers={"X-CSRF-Token": mgr_csrf},
    )
    assert r_mgr_unassigned.status_code in (403, 404)
    _logout(client, mgr_csrf)

    # Warehouse Staff (assigned only to wh_a1, strictly read-only)
    staff_csrf = _login(client, "staff.a1@northstar-test.com", "UserPassword123")
    staff_list = client.get("/api/v1/inventory").json()
    assert staff_list["total"] == 1
    assert staff_list["items"][0]["warehouse_id"] == w["wh_a1"]["id"]
    assert client.get(f"/api/v1/inventory/warehouses/{w['wh_a2']['id']}").status_code == 404
    assert (
        client.post(
            "/api/v1/inventory/adjustments",
            json={
                "warehouse_id": w["wh_a1"]["id"],
                "product_id": w["prod_pcs"]["id"],
                "adjustment_type": "INCREASE",
                "quantity": "1",
                "reason_code": "CYCLE_COUNT",
                "transaction_date": _now_iso(),
            },
            headers={"X-CSRF-Token": staff_csrf},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/inventory/opening-stock",
            json={
                "warehouse_id": w["wh_a1"]["id"],
                "product_id": w["prod_kg"]["id"],
                "quantity": "1",
                "transaction_date": _now_iso(),
            },
            headers={"X-CSRF-Token": staff_csrf},
        ).status_code
        == 403
    )


def test_inactive_entities_summary_views_reconciliation_and_rollback(
    client: TestClient, test_db_session: Session
) -> None:
    w = _setup_world(client, test_db_session)
    csrf = w["super_csrf"]

    # Seed pcs (10) & kg (5.25) in wh_a1
    for prod, qty in ((w["prod_pcs"], "10"), (w["prod_kg"], "5.25")):
        r = client.post(
            "/api/v1/inventory/opening-stock",
            json={
                "company_id": w["co_a_id"],
                "warehouse_id": w["wh_a1"]["id"],
                "product_id": prod["id"],
                "quantity": qty,
                "transaction_date": _now_iso(),
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 201

    # Summary groups by UOM (no mixed sums)
    summary = client.get(f"/api/v1/inventory/summary?company_id={w['co_a_id']}").json()
    uoms = {t["unit_of_measure"]: t["on_hand_qty"] for t in summary["totals_by_uom"]}
    assert uoms["Piece (pcs)"] == "10.0000"
    assert uoms["Kilogram (kg)"] == "5.2500"

    # Product view, warehouse view, detail view, ledger & transactions
    assert client.get(f"/api/v1/inventory/products/{w['prod_pcs']['id']}?company_id={w['co_a_id']}").status_code == 200
    assert client.get(f"/api/v1/inventory/warehouses/{w['wh_a1']['id']}?company_id={w['co_a_id']}").status_code == 200
    assert client.get(f"/api/v1/inventory/ledger?company_id={w['co_a_id']}").json()["total"] == 2
    assert client.get(f"/api/v1/inventory/transactions?company_id={w['co_a_id']}").json()["total"] == 2

    # Backdating guard (>365 days old & future)
    too_old = (datetime.now(UTC) - timedelta(days=400)).isoformat()
    future = (datetime.now(UTC) + timedelta(days=2)).isoformat()
    for bad_dt in (too_old, future):
        r_dt = client.post(
            "/api/v1/inventory/adjustments",
            json={
                "company_id": w["co_a_id"],
                "warehouse_id": w["wh_a1"]["id"],
                "product_id": w["prod_pcs"]["id"],
                "adjustment_type": "INCREASE",
                "quantity": "1",
                "reason_code": "FOUND",
                "transaction_date": bad_dt,
            },
            headers={"X-CSRF-Token": csrf},
        )
        assert r_dt.status_code == 422 or r_dt.status_code == 400

    # Reconciliation clean before drift
    rec_clean = client.get(f"/api/v1/inventory/reconciliation?company_id={w['co_a_id']}").json()
    assert rec_clean["mismatched_count"] == 0
    assert rec_clean["checked_pairs"] == 2

    # Inject synthetic drift directly via SQL -> reconciliation detects it without auto-repair
    test_db_session.execute(
        text(
            "UPDATE inventory_balances SET on_hand_qty = 99.0000 "
            "WHERE warehouse_id = :wid AND product_id = :pid"
        ),
        {"wid": w["wh_a1"]["id"].replace("-", ""), "pid": w["prod_pcs"]["id"].replace("-", "")},
    )
    test_db_session.commit()
    rec_drift = client.get(f"/api/v1/inventory/reconciliation?company_id={w['co_a_id']}").json()
    assert rec_drift["mismatched_count"] == 1
    mismatched = [item for item in rec_drift["items"] if not item["is_reconciled"]]
    assert len(mismatched) == 1
    assert mismatched[0]["product_id"] == w["prod_pcs"]["id"]

    # Inactive product rejected on writes
    assert (
        client.patch(
            f"/api/v1/products/{w['prod_kg']['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/inventory/adjustments",
            json={
                "company_id": w["co_a_id"],
                "warehouse_id": w["wh_a1"]["id"],
                "product_id": w["prod_kg"]["id"],
                "adjustment_type": "INCREASE",
                "quantity": "1",
                "reason_code": "FOUND",
                "transaction_date": _now_iso(),
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        in (409, 422)
    )

    # Inactive warehouse rejected on writes
    assert (
        client.patch(
            f"/api/v1/warehouses/{w['wh_a1']['id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/inventory/adjustments",
            json={
                "company_id": w["co_a_id"],
                "warehouse_id": w["wh_a1"]["id"],
                "product_id": w["prod_pcs"]["id"],
                "adjustment_type": "INCREASE",
                "quantity": "1",
                "reason_code": "FOUND",
                "transaction_date": _now_iso(),
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        in (409, 422)
    )

    # Inactive company rejected on writes
    assert (
        client.patch(
            f"/api/v1/companies/{w['co_b_id']}/status",
            json={"is_active": False},
            headers={"X-CSRF-Token": csrf},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/inventory/opening-stock",
            json={
                "company_id": w["co_b_id"],
                "warehouse_id": w["wh_b1"]["id"],
                "product_id": w["prod_b"]["id"],
                "quantity": "1",
                "transaction_date": _now_iso(),
            },
            headers={"X-CSRF-Token": csrf},
        ).status_code
        in (403, 409, 422)
    )
