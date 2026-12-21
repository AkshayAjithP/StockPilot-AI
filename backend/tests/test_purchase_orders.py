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
    Supplier,
    User,
    UserRole,
    UserWarehouseAssignment,
    Warehouse,
)


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _logout(client: TestClient, csrf: str) -> None:
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})


def _seed_po_world(db: Session) -> dict:
    c1 = Company(code="PO-C1", name="PO Company One", slug="po-c1", is_active=True)
    c2 = Company(code="PO-C2", name="PO Company Two", slug="po-c2", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    wh1 = Warehouse(company_id=c1.id, code="WH1", name="Main WH", is_active=True)
    wh2 = Warehouse(company_id=c1.id, code="WH2", name="West WH", is_active=True)
    wh_c2 = Warehouse(company_id=c2.id, code="WHC2", name="Other Co WH", is_active=True)
    db.add_all([wh1, wh2, wh_c2])
    db.flush()

    cat1 = Category(company_id=c1.id, code="RAW", name="Raw Materials", is_active=True)
    cat2 = Category(company_id=c2.id, code="OTH", name="Other", is_active=True)
    db.add_all([cat1, cat2])
    db.flush()

    p1 = Product(
        company_id=c1.id,
        category_id=cat1.id,
        sku="PO-SKU-1",
        name="Steel Rod",
        unit_of_measure="Kilogram (kg)",
        is_active=True,
    )
    p2 = Product(
        company_id=c1.id,
        category_id=cat1.id,
        sku="PO-SKU-2",
        name="Bolt Box",
        unit_of_measure="Piece (pcs)",
        is_active=True,
    )
    p_inactive = Product(
        company_id=c1.id,
        category_id=cat1.id,
        sku="PO-SKU-OLD",
        name="Old Item",
        unit_of_measure="Piece (pcs)",
        is_active=False,
    )
    p_c2 = Product(
        company_id=c2.id,
        category_id=cat2.id,
        sku="C2-SKU",
        name="Foreign Item",
        unit_of_measure="Piece (pcs)",
        is_active=True,
    )
    db.add_all([p1, p2, p_inactive, p_c2])

    s1 = Supplier(company_id=c1.id, code="SUP1", name="Apex Metals", is_active=True)
    s_inactive = Supplier(company_id=c1.id, code="SUPOLD", name="Inactive Supplier", is_active=False)
    s_c2 = Supplier(company_id=c2.id, code="SUPC2", name="Foreign Supplier", is_active=True)
    db.add_all([s1, s_inactive, s_c2])
    db.flush()

    pw = "StrongPass#123!"
    hashed = hash_password(pw)

    sa = User(company_id=None, full_name="SA", email="po.sa@test.com", password_hash=hashed, role=UserRole.SUPERADMIN.value, is_active=True)
    ca = User(company_id=c1.id, full_name="CA", email="po.ca@test.com", password_hash=hashed, role=UserRole.COMPANY_ADMIN.value, is_active=True)
    mgr1 = User(company_id=c1.id, full_name="Mgr1", email="po.mgr1@test.com", password_hash=hashed, role=UserRole.WAREHOUSE_MANAGER.value, is_active=True)
    mgr2 = User(company_id=c1.id, full_name="Mgr2", email="po.mgr2@test.com", password_hash=hashed, role=UserRole.WAREHOUSE_MANAGER.value, is_active=True)
    staff1 = User(company_id=c1.id, full_name="Staff1", email="po.staff1@test.com", password_hash=hashed, role=UserRole.WAREHOUSE_STAFF.value, is_active=True)
    db.add_all([sa, ca, mgr1, mgr2, staff1])
    db.flush()

    db.add_all([
        UserWarehouseAssignment(user_id=mgr1.id, warehouse_id=wh1.id),
        UserWarehouseAssignment(user_id=mgr2.id, warehouse_id=wh1.id),
        UserWarehouseAssignment(user_id=staff1.id, warehouse_id=wh1.id),
    ])
    db.commit()

    return {
        "pw": pw,
        "c1": c1, "c2": c2,
        "wh1": wh1, "wh2": wh2, "wh_c2": wh_c2,
        "p1": p1, "p2": p2, "p_inactive": p_inactive, "p_c2": p_c2,
        "s1": s1, "s_inactive": s_inactive, "s_c2": s_c2,
        "sa": sa, "ca": ca, "mgr1": mgr1, "mgr2": mgr2, "staff1": staff1,
    }


def _create_draft_po(client: TestClient, csrf: str, w: dict, *, lines=None, company_id=None, wh_id=None, sup_id=None):
    payload = {
        "supplier_id": str(sup_id or w["s1"].id),
        "warehouse_id": str(wh_id or w["wh1"].id),
        "po_date": str(date.today()),
        "expected_delivery_date": str(date.today() + timedelta(days=7)),
        "currency_code": "INR",
        "lines": lines or [
            {
                "product_id": str(w["p1"].id),
                "ordered_qty": "10.5000",
                "unit_price": "100.000000",
                "discount_type": "PERCENT",
                "discount_value": "10",
                "tax_percent": "18",
            },
            {
                "product_id": str(w["p2"].id),
                "ordered_qty": "20",
                "unit_price": "50.000000",
                "discount_type": "AMOUNT",
                "discount_value": "50",
                "tax_percent": "5",
            },
        ],
    }
    if company_id is not None:
        payload["company_id"] = str(company_id)
    return client.post("/api/v1/purchase-orders", json=payload, headers={"X-CSRF-Token": csrf})


def test_po_lifecycle_decimal_totals_incoming_and_partial_receipts(client: TestClient, test_db_session: Session):
    w = _seed_po_world(test_db_session)
    csrf_ca = _login(client, w["ca"].email, w["pw"])

    # Create draft PO with mixed percent & amount discounts + tax
    resp = _create_draft_po(client, csrf_ca, w)
    assert resp.status_code == 201, resp.text
    po = resp.json()
    assert po["po_number"] == "PO-000001"
    assert po["status"] == "DRAFT"
    # Line 1: 10.5 * 100 = 1050.00; 10% disc = 105.00; sub = 945.00; 18% tax = 170.10; total = 1115.10
    # Line 2: 20 * 50 = 1000.00; amt disc = 50.00; sub = 950.00; 5% tax = 47.50; total = 997.50
    assert po["subtotal_amount"] == "1895.00"
    assert po["discount_amount"] == "155.00"
    assert po["tax_amount"] == "217.60"
    assert po["grand_total"] == "2112.60"

    po_id = po["id"]
    l1_id = po["lines"][0]["id"]
    l2_id = po["lines"][1]["id"]

    # Draft cannot be approved directly or received
    assert client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers={"X-CSRF-Token": csrf_ca}).status_code == 409
    assert client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={"lines": [{"purchase_order_line_id": l1_id, "accepted_qty": "1", "rejected_qty": "0"}]},
        headers={"X-CSRF-Token": csrf_ca},
    ).status_code == 409

    # Submit PO — must NOT change incoming or on-hand
    sub = client.post(f"/api/v1/purchase-orders/{po_id}/submit", headers={"X-CSRF-Token": csrf_ca})
    assert sub.status_code == 200
    assert sub.json()["status"] == "SUBMITTED"
    assert test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.product_id == w["p1"].id)) is None

    # Submitted PO cannot be edited
    assert client.put(
        f"/api/v1/purchase-orders/{po_id}",
        json={"notes": "nope"},
        headers={"X-CSRF-Token": csrf_ca},
    ).status_code == 409

    # Approve PO — increases incoming_qty ONLY (on_hand stays 0, NO ledger row)
    app_resp = client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers={"X-CSRF-Token": csrf_ca})
    assert app_resp.status_code == 200
    assert app_resp.json()["status"] == "APPROVED"

    bal1 = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.product_id == w["p1"].id))
    assert bal1 is not None
    assert Decimal(bal1.on_hand_qty) == Decimal("0.0000")
    assert Decimal(bal1.incoming_qty) == Decimal("10.5000")
    assert test_db_session.scalar(select(StockLedgerEntry).where(StockLedgerEntry.product_id == w["p1"].id)) is None

    # Partial receipt with rejected qty requires rejection_reason
    bad_rej = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={"lines": [{"purchase_order_line_id": l1_id, "accepted_qty": "4.0000", "rejected_qty": "1.5000"}]},
        headers={"X-CSRF-Token": csrf_ca},
    )
    assert bad_rej.status_code == 422

    # Post partial receipt (with Idempotency-Key)
    idem = str(uuid.uuid4())
    gr1_payload = {
        "lines": [
            {
                "purchase_order_line_id": l1_id,
                "accepted_qty": "4.0000",
                "rejected_qty": "1.5000",
                "rejection_reason": "Bent rods",
            }
        ]
    }
    gr1 = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json=gr1_payload,
        headers={"X-CSRF-Token": csrf_ca, "Idempotency-Key": idem},
    )
    assert gr1.status_code == 201, gr1.text
    assert gr1.json()["receipt_number"] == "GRN-000001"

    # Duplicate idempotent request replays cleanly
    gr1_replay = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json=gr1_payload,
        headers={"X-CSRF-Token": csrf_ca, "Idempotency-Key": idem},
    )
    assert gr1_replay.status_code == 201
    assert gr1_replay.json()["replayed"] is True
    assert gr1_replay.json()["id"] == gr1.json()["id"]

    # Same key with different payload -> 409
    mismatch = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={"lines": [{"purchase_order_line_id": l1_id, "accepted_qty": "1.0000", "rejected_qty": "0"}]},
        headers={"X-CSRF-Token": csrf_ca, "Idempotency-Key": idem},
    )
    assert mismatch.status_code == 409

    # Check balance & ledger: on_hand = 4.0000 (rejected 1.5 NOT added!), incoming = 5.0000 (10.5 - 5.5)
    test_db_session.expire_all()
    bal1 = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.product_id == w["p1"].id))
    assert Decimal(bal1.on_hand_qty) == Decimal("4.0000")
    assert Decimal(bal1.incoming_qty) == Decimal("5.0000")
    ledger_rows = list(test_db_session.scalars(select(StockLedgerEntry).where(StockLedgerEntry.product_id == w["p1"].id)).all())
    assert len(ledger_rows) == 1
    assert ledger_rows[0].movement_type == "PURCHASE_RECEIPT"
    assert Decimal(ledger_rows[0].quantity_delta) == Decimal("4.0000")

    # PO is now PARTIALLY_RECEIVED
    po_mid = client.get(f"/api/v1/purchase-orders/{po_id}").json()
    assert po_mid["status"] == "PARTIALLY_RECEIVED"

    # Second receipt completes PO -> FULLY_RECEIVED
    gr2 = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={
            "lines": [
                {"purchase_order_line_id": l1_id, "accepted_qty": "5.0000", "rejected_qty": "0"},
                {"purchase_order_line_id": l2_id, "accepted_qty": "20", "rejected_qty": "0"},
            ]
        },
        headers={"X-CSRF-Token": csrf_ca},
    )
    assert gr2.status_code == 201, gr2.text
    po_done = client.get(f"/api/v1/purchase-orders/{po_id}").json()
    assert po_done["status"] == "FULLY_RECEIVED"

    # Fully received PO cannot be cancelled
    assert client.post(
        f"/api/v1/purchase-orders/{po_id}/cancel",
        json={"reason": "Too late"},
        headers={"X-CSRF-Token": csrf_ca},
    ).status_code == 409

    # Incoming reconciliation passes with 0 mismatches
    recon = client.get("/api/v1/purchase-orders/reconciliation")
    assert recon.status_code == 200
    assert recon.json()["mismatched_count"] == 0

    # Stock Ledger MUST return GOODS_RECEIPT entries cleanly with GRN reference label and filter support
    ledger_resp = client.get("/api/v1/inventory/ledger", params={"movement_type": "GOODS_RECEIPT", "search": "GRN-000001"})
    assert ledger_resp.status_code == 200, ledger_resp.text
    ledger_items = ledger_resp.json()["items"]
    assert len(ledger_items) == 1
    assert ledger_items[0]["movement_type"] == "GOODS_RECEIPT"
    assert ledger_items[0]["reference_label"] == "GRN-000001"
    assert ledger_items[0]["quantity_delta"] == "4.0000"
    assert ledger_items[0]["new_balance"] == "4.0000"

    # Inventory detail recent_movements MUST also serialize GOODS_RECEIPT cleanly
    detail_resp = client.get(f"/api/v1/inventory/{w['wh1'].id}/{w['p1'].id}")
    assert detail_resp.status_code == 200, detail_resp.text
    assert any(m["movement_type"] == "GOODS_RECEIPT" and m["reference_label"] == "GRN-000001" for m in detail_resp.json()["recent_movements"])

    # History & product unit price history
    hist = client.get("/api/v1/purchase-orders/history")
    assert hist.status_code == 200
    assert hist.json()["po_count"] == 1
    assert hist.json()["total_amount"] == "2112.60"

    price_hist = client.get(f"/api/v1/purchase-orders/products/{w['p1'].id}/history")
    assert price_hist.status_code == 200
    assert price_hist.json()["items"][0]["unit_price"] == "100.000000"


def test_po_rbac_warehouse_scope_and_cancel_incoming_release(client: TestClient, test_db_session: Session):
    w = _seed_po_world(test_db_session)

    # Manager 1 can create draft in assigned wh1, NOT in unassigned wh2
    csrf_m1 = _login(client, w["mgr1"].email, w["pw"])
    assert _create_draft_po(client, csrf_m1, w, wh_id=w["wh2"].id).status_code == 404
    po_resp = _create_draft_po(
        client,
        csrf_m1,
        w,
        lines=[{"product_id": str(w["p2"].id), "ordered_qty": "10", "unit_price": "25", "discount_type": "NONE", "discount_value": "0", "tax_percent": "0"}],
    )
    assert po_resp.status_code == 201
    po_id = po_resp.json()["id"]
    l1_id = po_resp.json()["lines"][0]["id"]

    # Manager 1 can edit own draft & submit
    assert client.put(f"/api/v1/purchase-orders/{po_id}", json={"notes": "Updated by mgr1"}, headers={"X-CSRF-Token": csrf_m1}).status_code == 200
    _logout(client, csrf_m1)

    # Manager 2 (same wh1) CANNOT edit Manager 1's draft
    csrf_m2 = _login(client, w["mgr2"].email, w["pw"])
    assert client.put(f"/api/v1/purchase-orders/{po_id}", json={"notes": "Hijack"}, headers={"X-CSRF-Token": csrf_m2}).status_code == 403
    _logout(client, csrf_m2)

    # Manager 1 submits, CANNOT approve or cancel
    csrf_m1 = _login(client, w["mgr1"].email, w["pw"])
    assert client.post(f"/api/v1/purchase-orders/{po_id}/submit", headers={"X-CSRF-Token": csrf_m1}).status_code == 200
    assert client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers={"X-CSRF-Token": csrf_m1}).status_code == 403
    assert client.post(f"/api/v1/purchase-orders/{po_id}/cancel", json={"reason": "no"}, headers={"X-CSRF-Token": csrf_m1}).status_code == 403
    _logout(client, csrf_m1)

    # Staff CANNOT create/edit/submit/approve/cancel
    csrf_st = _login(client, w["staff1"].email, w["pw"])
    assert _create_draft_po(client, csrf_st, w).status_code == 403
    assert client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers={"X-CSRF-Token": csrf_st}).status_code == 403
    assert client.get(f"/api/v1/purchase-orders/{po_id}").status_code == 200  # can view assigned WH
    _logout(client, csrf_st)

    # Company Admin approves
    csrf_ca = _login(client, w["ca"].email, w["pw"])
    assert client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers={"X-CSRF-Token": csrf_ca}).status_code == 200
    _logout(client, csrf_ca)

    # Staff CAN receive goods for approved PO in assigned WH, but CANNOT over-receive
    csrf_st = _login(client, w["staff1"].email, w["pw"])
    over_st = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={
            "lines": [{"purchase_order_line_id": l1_id, "accepted_qty": "12", "rejected_qty": "0"}],
            "over_receive_override": True,
            "over_receive_reason": "trying",
        },
        headers={"X-CSRF-Token": csrf_st},
    )
    assert over_st.status_code == 403
    ok_st = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={"lines": [{"purchase_order_line_id": l1_id, "accepted_qty": "4", "rejected_qty": "0"}]},
        headers={"X-CSRF-Token": csrf_st},
    )
    assert ok_st.status_code == 201
    _logout(client, csrf_st)

    # Manager cannot over-receive either
    csrf_m1 = _login(client, w["mgr1"].email, w["pw"])
    assert client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={
            "lines": [{"purchase_order_line_id": l1_id, "accepted_qty": "10", "rejected_qty": "0"}],
            "over_receive_override": True,
            "over_receive_reason": "mgr override",
        },
        headers={"X-CSRF-Token": csrf_m1},
    ).status_code == 403
    _logout(client, csrf_m1)

    # Company Admin cancels partially received PO -> releases remaining 6 incoming, keeps 4 on_hand
    csrf_ca = _login(client, w["ca"].email, w["pw"])
    canc = client.post(
        f"/api/v1/purchase-orders/{po_id}/cancel",
        json={"reason": "Supplier discontinued remaining stock"},
        headers={"X-CSRF-Token": csrf_ca},
    )
    assert canc.status_code == 200
    assert canc.json()["status"] == "CANCELLED"
    assert len(canc.json()["goods_receipts"]) == 1  # receipt history preserved!

    test_db_session.expire_all()
    bal = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.product_id == w["p2"].id))
    assert Decimal(bal.on_hand_qty) == Decimal("4.0000")
    assert Decimal(bal.incoming_qty) == Decimal("0.0000")


def test_po_admin_over_receive_cross_company_and_csrf(client: TestClient, test_db_session: Session):
    w = _seed_po_world(test_db_session)
    csrf_sa = _login(client, w["sa"].email, w["pw"])

    # Cross-company supplier/product/warehouse rejected
    assert _create_draft_po(client, csrf_sa, w, company_id=w["c1"].id, sup_id=w["s_c2"].id).status_code == 404
    assert _create_draft_po(client, csrf_sa, w, company_id=w["c1"].id, wh_id=w["wh_c2"].id).status_code == 404
    assert _create_draft_po(
        client,
        csrf_sa,
        w,
        company_id=w["c1"].id,
        lines=[{"product_id": str(w["p_c2"].id), "ordered_qty": "1", "unit_price": "10", "discount_type": "NONE", "discount_value": "0", "tax_percent": "0"}],
    ).status_code == 404

    # Inactive supplier & product rejected
    assert _create_draft_po(client, csrf_sa, w, company_id=w["c1"].id, sup_id=w["s_inactive"].id).status_code == 422
    assert _create_draft_po(
        client,
        csrf_sa,
        w,
        company_id=w["c1"].id,
        lines=[{"product_id": str(w["p_inactive"].id), "ordered_qty": "1", "unit_price": "10", "discount_type": "NONE", "discount_value": "0", "tax_percent": "0"}],
    ).status_code == 422

    # Missing CSRF -> 403
    assert client.post("/api/v1/purchase-orders", json={}).status_code == 403

    # Create, submit, approve, and over-receive as Super Admin with mandatory reason
    po = _create_draft_po(
        client,
        csrf_sa,
        w,
        company_id=w["c1"].id,
        lines=[{"product_id": str(w["p2"].id), "ordered_qty": "5", "unit_price": "10", "discount_type": "NONE", "discount_value": "0", "tax_percent": "0"}],
    ).json()
    po_id = po["id"]
    l_id = po["lines"][0]["id"]
    client.post(f"/api/v1/purchase-orders/{po_id}/submit", headers={"X-CSRF-Token": csrf_sa})
    client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers={"X-CSRF-Token": csrf_sa})

    # Override without reason -> 422
    no_reason = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={
            "lines": [{"purchase_order_line_id": l_id, "accepted_qty": "7", "rejected_qty": "0"}],
            "over_receive_override": True,
            "over_receive_reason": "",
        },
        headers={"X-CSRF-Token": csrf_sa},
    )
    assert no_reason.status_code == 422

    # Override with reason -> 201, incoming clamped to 0 (never negative)
    ok_ov = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={
            "lines": [{"purchase_order_line_id": l_id, "accepted_qty": "7", "rejected_qty": "0"}],
            "over_receive_override": True,
            "over_receive_reason": "Accepted bonus units per agreement",
        },
        headers={"X-CSRF-Token": csrf_sa},
    )
    assert ok_ov.status_code == 201, ok_ov.text
    assert ok_ov.json()["over_receive_override"] is True

    test_db_session.expire_all()
    bal = test_db_session.scalar(select(InventoryBalance).where(InventoryBalance.product_id == w["p2"].id))
    assert Decimal(bal.on_hand_qty) == Decimal("7.0000")
    assert Decimal(bal.incoming_qty) == Decimal("0.0000")
