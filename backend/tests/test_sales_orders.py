import uuid
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    InventoryBalance,
    Product,
    StockLedgerEntry,
    User,
    UserRole,
    UserWarehouseAssignment,
    Warehouse,
)


def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def _logout(client: TestClient, csrf: str) -> None:
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})


def _seed_so_world(db: Session) -> dict:
    c1 = Company(code="SO-C1", name="SO Company One", slug="so-c1", is_active=True)
    c2 = Company(code="SO-C2", name="SO Company Two", slug="so-c2", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    wh1 = Warehouse(company_id=c1.id, code="WH1", name="Main WH", is_active=True)
    wh2 = Warehouse(company_id=c1.id, code="WH2", name="West WH", is_active=True)
    wh_c2 = Warehouse(company_id=c2.id, code="WHC2", name="Other WH", is_active=True)
    db.add_all([wh1, wh2, wh_c2])
    db.flush()

    cat1 = Category(company_id=c1.id, code="FG", name="Finished Goods", is_active=True)
    cat2 = Category(company_id=c2.id, code="FG2", name="Other FG", is_active=True)
    db.add_all([cat1, cat2])
    db.flush()

    p1 = Product(company_id=c1.id, category_id=cat1.id, sku="SO-SKU-1", name="Widget A", unit_of_measure="Piece (pcs)", is_active=True)
    p2 = Product(company_id=c1.id, category_id=cat1.id, sku="SO-SKU-2", name="Wire", unit_of_measure="Kilogram (kg)", is_active=True)
    p_c2 = Product(company_id=c2.id, category_id=cat2.id, sku="C2-SO-SKU", name="Foreign Widget", unit_of_measure="Piece (pcs)", is_active=True)
    db.add_all([p1, p2, p_c2])
    db.flush()

    pw = "StrongPass#123!"
    hashed = hash_password(pw)
    sa = User(company_id=None, full_name="SA", email="so.sa@test.com", password_hash=hashed, role=UserRole.SUPERADMIN.value, is_active=True)
    ca = User(company_id=c1.id, full_name="CA", email="so.ca@test.com", password_hash=hashed, role=UserRole.COMPANY_ADMIN.value, is_active=True)
    mgr1 = User(company_id=c1.id, full_name="Mgr1", email="so.mgr1@test.com", password_hash=hashed, role=UserRole.WAREHOUSE_MANAGER.value, is_active=True)
    mgr2 = User(company_id=c1.id, full_name="Mgr2", email="so.mgr2@test.com", password_hash=hashed, role=UserRole.WAREHOUSE_MANAGER.value, is_active=True)
    staff1 = User(company_id=c1.id, full_name="Staff1", email="so.staff1@test.com", password_hash=hashed, role=UserRole.WAREHOUSE_STAFF.value, is_active=True)
    db.add_all([sa, ca, mgr1, mgr2, staff1])
    db.flush()

    db.add_all([
        UserWarehouseAssignment(user_id=mgr1.id, warehouse_id=wh1.id),
        UserWarehouseAssignment(user_id=mgr2.id, warehouse_id=wh1.id),
        UserWarehouseAssignment(user_id=staff1.id, warehouse_id=wh1.id),
    ])

    # Seed initial inventory: p1=10 on_hand (incoming=50 MUST NOT count as available!), p2=20.0000 on_hand
    db.add_all([
        InventoryBalance(company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id, on_hand_qty=Decimal("10.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("50.0000")),
        InventoryBalance(company_id=c1.id, warehouse_id=wh1.id, product_id=p2.id, on_hand_qty=Decimal("20.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000")),
    ])
    db.commit()

    return {
        "pw": pw, "c1": c1, "c2": c2, "wh1": wh1, "wh2": wh2, "wh_c2": wh_c2,
        "p1": p1, "p2": p2, "p_c2": p_c2,
        "sa": sa, "ca": ca, "mgr1": mgr1, "mgr2": mgr2, "staff1": staff1,
    }


def test_customer_crud_and_isolation(client: TestClient, test_db_session: Session):
    w = _seed_so_world(test_db_session)
    csrf_ca = _login(client, w["ca"].email, w["pw"])

    c = client.post(
        "/api/v1/customers",
        json={"code": "cust-01", "name": "Acme Retail", "email": "buyer@acme.test", "phone": "9998887776"},
        headers={"X-CSRF-Token": csrf_ca},
    )
    assert c.status_code == 201, c.text
    cust = c.json()
    assert cust["code"] == "CUST-01"

    # Invalid email rejected with 422
    assert client.post(
        "/api/v1/customers",
        json={"code": "BADEMAIL", "name": "Bad Email Co", "email": "not-an-email"},
        headers={"X-CSRF-Token": csrf_ca},
    ).status_code == 422

    # Duplicate code -> 409
    assert client.post(
        "/api/v1/customers",
        json={"code": "CUST-01", "name": "Dup"},
        headers={"X-CSRF-Token": csrf_ca},
    ).status_code == 409

    # Update & status toggle
    assert client.put(f"/api/v1/customers/{cust['id']}", json={"name": "Acme Retail Ltd"}, headers={"X-CSRF-Token": csrf_ca}).status_code == 200
    assert client.patch(f"/api/v1/customers/{cust['id']}/status", json={"is_active": False}, headers={"X-CSRF-Token": csrf_ca}).status_code == 200
    assert client.patch(f"/api/v1/customers/{cust['id']}/status", json={"is_active": True}, headers={"X-CSRF-Token": csrf_ca}).status_code == 200
    _logout(client, csrf_ca)

    # Manager/Staff can read but NOT write customers
    csrf_m = _login(client, w["mgr1"].email, w["pw"])
    assert len(client.get("/api/v1/customers").json()) == 1
    assert client.post("/api/v1/customers", json={"code": "X", "name": "X"}, headers={"X-CSRF-Token": csrf_m}).status_code == 403


def test_so_lifecycle_reservation_incoming_excluded_and_goods_issue(client: TestClient, test_db_session: Session):
    w = _seed_so_world(test_db_session)
    csrf_ca = _login(client, w["ca"].email, w["pw"])

    cust = client.post("/api/v1/customers", json={"code": "C1", "name": "Buyer One"}, headers={"X-CSRF-Token": csrf_ca}).json()

    # Create SO ordering 12 of p1 (on_hand=10, incoming=50 -> MUST fail approval without override!)
    so = client.post(
        "/api/v1/sales-orders",
        json={
            "customer_id": cust["id"],
            "warehouse_id": str(w["wh1"].id),
            "order_date": str(date.today()),
            "requested_delivery_date": str(date.today() + timedelta(days=5)),
            "currency_code": "INR",
            "lines": [
                {"product_id": str(w["p1"].id), "ordered_qty": "6", "unit_price": "100", "discount_type": "PERCENT", "discount_value": "10", "tax_percent": "18"},
                {"product_id": str(w["p2"].id), "ordered_qty": "5.5", "unit_price": "200", "discount_type": "NONE", "discount_value": "0", "tax_percent": "5"},
            ],
        },
        headers={"X-CSRF-Token": csrf_ca},
    )
    assert so.status_code == 201, so.text
    so_data = so.json()
    assert so_data["so_number"] == "SO-000001"
    # L1: 600 - 60 = 540 + 97.20 = 637.20; L2: 1100 + 55 = 1155.00; grand = 1792.20
    assert so_data["grand_total"] == "1792.20"

    so_id = so_data["id"]
    l1_id = so_data["lines"][0]["id"]
    l2_id = so_data["lines"][1]["id"]

    # Submit -> reserved still 0!
    assert client.post(f"/api/v1/sales-orders/{so_id}/submit", headers={"X-CSRF-Token": csrf_ca}).status_code == 200
    bal1 = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.product_id == w["p1"].id))
    assert Decimal(bal1.reserved_qty) == Decimal("0.0000")

    # Approve with Idempotency-Key -> reserves stock WITHOUT decreasing on_hand
    app_idem = str(uuid.uuid4())
    app_r = client.post(
        f"/api/v1/sales-orders/{so_id}/approve",
        json={},
        headers={"X-CSRF-Token": csrf_ca, "Idempotency-Key": app_idem},
    )
    assert app_r.status_code == 200, app_r.text
    assert app_r.json()["status"] == "APPROVED"

    # Replay approval -> clean idempotent replay (no duplicate reservation)
    app_replay = client.post(
        f"/api/v1/sales-orders/{so_id}/approve",
        json={},
        headers={"X-CSRF-Token": csrf_ca, "Idempotency-Key": app_idem},
    )
    assert app_replay.status_code == 200
    assert app_replay.json()["replayed"] is True

    test_db_session.expire_all()
    bal1 = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.product_id == w["p1"].id))
    assert Decimal(bal1.on_hand_qty) == Decimal("10.0000")
    assert Decimal(bal1.reserved_qty) == Decimal("6.0000")

    # Partial Goods Issue via /goods-issues endpoint with Idempotency-Key
    gi_idem = str(uuid.uuid4())
    gi_payload = {"sales_order_id": so_id, "lines": [{"sales_order_line_id": l1_id, "issued_qty": "2"}]}
    gi1 = client.post("/api/v1/goods-issues", json=gi_payload, headers={"X-CSRF-Token": csrf_ca, "Idempotency-Key": gi_idem})
    assert gi1.status_code == 201, gi1.text
    assert gi1.json()["issue_number"] == "GI-000001"

    # Duplicate idempotent GI replays cleanly
    gi1_rep = client.post("/api/v1/goods-issues", json=gi_payload, headers={"X-CSRF-Token": csrf_ca, "Idempotency-Key": gi_idem})
    assert gi1_rep.status_code == 201
    assert gi1_rep.json()["replayed"] is True

    test_db_session.expire_all()
    bal1 = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.product_id == w["p1"].id))
    assert Decimal(bal1.on_hand_qty) == Decimal("8.0000")
    assert Decimal(bal1.reserved_qty) == Decimal("4.0000")

    # Complete fulfilment -> FULLY_FULFILLED, reserved == 0
    gi2 = client.post(
        f"/api/v1/sales-orders/{so_id}/goods-issues",
        json={"lines": [{"sales_order_line_id": l1_id, "issued_qty": "4"}, {"sales_order_line_id": l2_id, "issued_qty": "5.5"}]},
        headers={"X-CSRF-Token": csrf_ca},
    )
    assert gi2.status_code == 201, gi2.text
    assert client.get(f"/api/v1/sales-orders/{so_id}").json()["status"] == "FULLY_FULFILLED"
    assert client.post(f"/api/v1/sales-orders/{so_id}/cancel", json={"reason": "late"}, headers={"X-CSRF-Token": csrf_ca}).status_code == 409

    # Ledger has SALES_ISSUE rows and API serializes GI reference label & filters cleanly
    entries = list(test_db_session.scalars(select(StockLedgerEntry).where(StockLedgerEntry.movement_type == "SALES_ISSUE")).all())
    assert len(entries) == 3

    gi_ledger = client.get("/api/v1/inventory/ledger", params={"movement_type": "SALES_ISSUE", "search": "GI-000001"})
    assert gi_ledger.status_code == 200, gi_ledger.text
    gi_items = gi_ledger.json()["items"]
    assert len(gi_items) == 1
    assert gi_items[0]["movement_type"] == "SALES_ISSUE"
    assert gi_items[0]["reference_label"] == "GI-000001"
    assert gi_items[0]["quantity_delta"] == "-2.0000"
    assert gi_items[0]["new_balance"] == "8.0000"

    # Reservation reconciliation passes with 0 mismatches
    recon = client.get("/api/v1/sales-orders/reconciliation")
    assert recon.status_code == 200
    assert recon.json()["mismatched_count"] == 0

    # Sales history & product price history
    assert client.get("/api/v1/sales-orders/history").json()["so_count"] == 1
    assert client.get(f"/api/v1/sales-orders/products/{w['p1'].id}/history").json()["items"][0]["unit_price"] == "100.000000"


def test_so_insufficient_stock_incoming_excluded_override_and_cancel_release(client: TestClient, test_db_session: Session):
    w = _seed_so_world(test_db_session)
    csrf_ca = _login(client, w["ca"].email, w["pw"])
    cust = client.post("/api/v1/customers", json={"code": "C2", "name": "Buyer Two"}, headers={"X-CSRF-Token": csrf_ca}).json()

    # Order 12 of p1 (on_hand=10, incoming=50 MUST NOT count as available!)
    so = client.post(
        "/api/v1/sales-orders",
        json={
            "customer_id": cust["id"],
            "warehouse_id": str(w["wh1"].id),
            "order_date": str(date.today()),
            "lines": [{"product_id": str(w["p1"].id), "ordered_qty": "12", "unit_price": "50", "discount_type": "NONE", "discount_value": "0", "tax_percent": "0"}],
        },
        headers={"X-CSRF-Token": csrf_ca},
    ).json()
    so_id = so["id"]
    client.post(f"/api/v1/sales-orders/{so_id}/submit", headers={"X-CSRF-Token": csrf_ca})

    # Normal approval rejected (409)
    assert client.post(f"/api/v1/sales-orders/{so_id}/approve", json={}, headers={"X-CSRF-Token": csrf_ca}).status_code == 409
    # Override without reason -> 422
    assert client.post(f"/api/v1/sales-orders/{so_id}/approve", json={"insufficient_stock_override": True, "override_reason": ""}, headers={"X-CSRF-Token": csrf_ca}).status_code == 422
    # Override with reason -> 200, reservation capped at available (10) so reserved <= on_hand!
    ok = client.post(
        f"/api/v1/sales-orders/{so_id}/approve",
        json={"insufficient_stock_override": True, "override_reason": "Partial stock reserved; rest backordered"},
        headers={"X-CSRF-Token": csrf_ca},
    )
    assert ok.status_code == 200
    assert ok.json()["lines"][0]["reserved_qty"] == "10.0000"

    # Cancel -> releases all 10 reserved stock
    canc = client.post(f"/api/v1/sales-orders/{so_id}/cancel", json={"reason": "Customer cancelled"}, headers={"X-CSRF-Token": csrf_ca})
    assert canc.status_code == 200
    test_db_session.expire_all()
    bal = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.product_id == w["p1"].id))
    assert Decimal(bal.reserved_qty) == Decimal("0.0000")
    assert Decimal(bal.on_hand_qty) == Decimal("10.0000")


def test_so_rbac_matrix_and_warehouse_isolation(client: TestClient, test_db_session: Session):
    w = _seed_so_world(test_db_session)
    csrf_ca = _login(client, w["ca"].email, w["pw"])
    cust = client.post("/api/v1/customers", json={"code": "C3", "name": "Buyer Three"}, headers={"X-CSRF-Token": csrf_ca}).json()
    _logout(client, csrf_ca)

    # Manager 1 creates draft in WH1, blocked in WH2
    csrf_m1 = _login(client, w["mgr1"].email, w["pw"])
    assert client.post(
        "/api/v1/sales-orders",
        json={"customer_id": cust["id"], "warehouse_id": str(w["wh2"].id), "order_date": str(date.today()), "lines": [{"product_id": str(w["p1"].id), "ordered_qty": "1", "unit_price": "10", "discount_type": "NONE", "discount_value": "0", "tax_percent": "0"}]},
        headers={"X-CSRF-Token": csrf_m1},
    ).status_code == 404
    so = client.post(
        "/api/v1/sales-orders",
        json={"customer_id": cust["id"], "warehouse_id": str(w["wh1"].id), "order_date": str(date.today()), "lines": [{"product_id": str(w["p1"].id), "ordered_qty": "3", "unit_price": "10", "discount_type": "NONE", "discount_value": "0", "tax_percent": "0"}]},
        headers={"X-CSRF-Token": csrf_m1},
    ).json()
    so_id = so["id"]
    l1_id = so["lines"][0]["id"]
    _logout(client, csrf_m1)

    # Manager 2 cannot edit Manager 1's draft
    csrf_m2 = _login(client, w["mgr2"].email, w["pw"])
    assert client.put(f"/api/v1/sales-orders/{so_id}", json={"notes": "hijack"}, headers={"X-CSRF-Token": csrf_m2}).status_code == 403
    _logout(client, csrf_m2)

    # Manager 1 submits, cannot approve or cancel
    csrf_m1 = _login(client, w["mgr1"].email, w["pw"])
    assert client.post(f"/api/v1/sales-orders/{so_id}/submit", headers={"X-CSRF-Token": csrf_m1}).status_code == 200
    assert client.post(f"/api/v1/sales-orders/{so_id}/approve", json={}, headers={"X-CSRF-Token": csrf_m1}).status_code == 403
    assert client.post(f"/api/v1/sales-orders/{so_id}/cancel", json={"reason": "no"}, headers={"X-CSRF-Token": csrf_m1}).status_code == 403
    _logout(client, csrf_m1)

    # Staff cannot create/approve/cancel
    csrf_st = _login(client, w["staff1"].email, w["pw"])
    assert client.post("/api/v1/sales-orders", json={}, headers={"X-CSRF-Token": csrf_st}).status_code in (403, 422)
    assert client.post(f"/api/v1/sales-orders/{so_id}/approve", json={}, headers={"X-CSRF-Token": csrf_st}).status_code == 403
    _logout(client, csrf_st)

    # Admin approves -> Staff CAN fulfil in assigned WH1
    csrf_ca = _login(client, w["ca"].email, w["pw"])
    assert client.post(f"/api/v1/sales-orders/{so_id}/approve", json={}, headers={"X-CSRF-Token": csrf_ca}).status_code == 200
    _logout(client, csrf_ca)

    csrf_st = _login(client, w["staff1"].email, w["pw"])
    assert client.post(f"/api/v1/sales-orders/{so_id}/goods-issues", json={"lines": [{"sales_order_line_id": l1_id, "issued_qty": "3"}]}, headers={"X-CSRF-Token": csrf_st}).status_code == 201
