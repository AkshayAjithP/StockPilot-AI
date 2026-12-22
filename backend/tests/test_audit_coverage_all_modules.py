from datetime import date
from decimal import Decimal
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    AuditEvent,
    Category,
    Company,
    Customer,
    InventoryBalance,
    Product,
    Supplier,
    User,
    Warehouse,
)
from app.services.audit_service import record_audit_event
from app.services.auth_service import hash_password


def _login(client: TestClient, email: str, password: str) -> str:
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200, resp.text
    return resp.json()["csrf_token"]


def _seed_company_and_admin(db: Session, prefix: str):
    suffix = uuid.uuid4().hex[:6]
    company = Company(
        code=f"{prefix}-{suffix}".upper(),
        name=f"{prefix} Corp {suffix}",
        slug=f"{prefix.lower()}-{suffix}",
        is_active=True,
    )
    db.add(company)
    db.flush()

    wh1 = Warehouse(company_id=company.id, code="WH1", name="Main Warehouse", is_active=True)
    wh2 = Warehouse(company_id=company.id, code="WH2", name="Backup Warehouse", is_active=True)
    db.add_all([wh1, wh2])
    db.flush()

    admin = User(
        email=f"ca-{suffix}@example.com",
        full_name=f"Admin {suffix}",
        password_hash=hash_password("StrongPass!123"),
        role="company_admin",
        is_active=True,
        company_id=company.id,
    )
    db.add(admin)
    db.commit()
    return company, wh1, wh2, admin


def _actions_for_company(db: Session, company_id: uuid.UUID) -> list[AuditEvent]:
    return list(
        db.scalars(
            select(AuditEvent)
            .where(AuditEvent.company_id == company_id)
            .order_by(AuditEvent.occurred_at.asc())
        ).all()
    )


def test_master_data_audit_events_and_before_after_diffs(client: TestClient, test_db_session: Session):
    c1, _, _, ca1 = _seed_company_and_admin(test_db_session, "MD1")
    csrf = _login(client, ca1.email, "StrongPass!123")
    headers = {"X-CSRF-Token": csrf}

    # Category: create -> update -> status change
    r_cat = client.post("/api/v1/categories", json={"name": "Widgets", "code": "WID", "description": "Old"}, headers=headers)
    assert r_cat.status_code == 201, r_cat.text
    cat_id = r_cat.json()["id"]
    assert client.put(f"/api/v1/categories/{cat_id}", json={"name": "Widgets Pro", "code": "WID", "description": "New"}, headers=headers).status_code == 200
    assert client.patch(f"/api/v1/categories/{cat_id}/status", json={"is_active": False}, headers=headers).status_code == 200
    assert client.patch(f"/api/v1/categories/{cat_id}/status", json={"is_active": True}, headers=headers).status_code == 200

    # Product: create -> update -> status change
    r_prod = client.post(
        "/api/v1/products",
        json={"name": "Bolt M6", "sku": "BLT-M6", "category_id": cat_id, "unit_of_measure": "PCS", "barcode": "123456"},
        headers=headers,
    )
    assert r_prod.status_code == 201, r_prod.text
    prod_id = r_prod.json()["id"]
    assert client.put(
        f"/api/v1/products/{prod_id}",
        json={"name": "Bolt M6 Stainless", "sku": "BLT-M6", "category_id": cat_id, "unit_of_measure": "PCS", "barcode": "123456"},
        headers=headers,
    ).status_code == 200
    assert client.patch(f"/api/v1/products/{prod_id}/status", json={"is_active": False}, headers=headers).status_code == 200

    # Supplier: create -> update -> status change
    r_sup = client.post(
        "/api/v1/suppliers",
        json={"code": "SUP-1", "name": "Acme Supply", "email": "sup@example.com", "is_active": True},
        headers=headers,
    )
    assert r_sup.status_code == 201, r_sup.text
    sup_id = r_sup.json()["id"]
    assert client.put(
        f"/api/v1/suppliers/{sup_id}",
        json={"code": "SUP-1", "name": "Acme Supply Ltd", "email": "sup@example.com", "is_active": True},
        headers=headers,
    ).status_code == 200
    assert client.patch(f"/api/v1/suppliers/{sup_id}/status", json={"is_active": False}, headers=headers).status_code == 200

    # Customer: create -> update -> status change
    r_cus = client.post(
        "/api/v1/customers",
        json={"code": "CUS-1", "name": "Beta Retail", "email": "cus@example.com", "is_active": True},
        headers=headers,
    )
    assert r_cus.status_code == 201, r_cus.text
    cus_id = r_cus.json()["id"]
    assert client.put(f"/api/v1/customers/{cus_id}", json={"name": "Beta Retail Group"}, headers=headers).status_code == 200
    assert client.patch(f"/api/v1/customers/{cus_id}/status", json={"is_active": False}, headers=headers).status_code == 200

    events = _actions_for_company(test_db_session, c1.id)
    actions = {e.action for e in events}
    expected = {
        "category.created",
        "category.updated",
        "category.status_changed",
        "product.created",
        "product.updated",
        "product.status_changed",
        "supplier.created",
        "supplier.updated",
        "supplier.status_changed",
        "customer.created",
        "customer.updated",
        "customer.status_changed",
    }
    assert expected.issubset(actions)

    prod_upd = next(e for e in events if e.action == "product.updated")
    assert prod_upd.actor_user_id == ca1.id
    assert prod_upd.actor_email_snapshot == ca1.email
    assert prod_upd.changes_json["before"]["name"] == "Bolt M6"
    assert prod_upd.changes_json["after"]["name"] == "Bolt M6 Stainless"
    assert prod_upd.outcome == "SUCCESS"
    assert prod_upd.request_id is not None


def test_po_so_and_transfer_audit_events_with_warehouse_scope(client: TestClient, test_db_session: Session):
    c1, wh1, wh2, ca1 = _seed_company_and_admin(test_db_session, "OPS")
    cat = Category(company_id=c1.id, code="C1", name="Cat1", is_active=True)
    sup = Supplier(company_id=c1.id, code="S1", name="Sup1", is_active=True)
    cus = Customer(company_id=c1.id, code="CU1", name="Cus1", is_active=True)
    test_db_session.add_all([cat, sup, cus])
    test_db_session.flush()
    prod = Product(company_id=c1.id, category_id=cat.id, sku="P-1", name="Prod1", unit_of_measure="PCS", is_active=True)
    test_db_session.add(prod)
    test_db_session.flush()
    test_db_session.add(InventoryBalance(company_id=c1.id, warehouse_id=wh1.id, product_id=prod.id, on_hand_qty=Decimal("100")))
    test_db_session.commit()

    csrf = _login(client, ca1.email, "StrongPass!123")
    headers = {"X-CSRF-Token": csrf}
    today = date.today().isoformat()

    # Purchase Order: create -> update -> submit -> approve -> goods receipt
    po_r = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": str(sup.id),
            "warehouse_id": str(wh1.id),
            "po_date": today,
            "lines": [{"product_id": str(prod.id), "ordered_qty": "10", "unit_price": "5.00"}],
        },
        headers=headers,
    )
    assert po_r.status_code == 201, po_r.text
    po_id = po_r.json()["id"]
    po_line_id = po_r.json()["lines"][0]["id"]
    assert client.put(f"/api/v1/purchase-orders/{po_id}", json={"notes": "Updated note"}, headers=headers).status_code == 200
    assert client.post(f"/api/v1/purchase-orders/{po_id}/submit", headers=headers).status_code == 200
    assert client.post(f"/api/v1/purchase-orders/{po_id}/approve", headers=headers).status_code == 200
    gr_r = client.post(
        f"/api/v1/purchase-orders/{po_id}/receipts",
        json={
            "receipt_date": today,
            "lines": [{"purchase_order_line_id": po_line_id, "accepted_qty": "10", "rejected_qty": "0"}],
        },
        headers=headers,
    )
    assert gr_r.status_code == 201, gr_r.text

    # Purchase Order cancel flow
    po_cancel_r = client.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": str(sup.id),
            "warehouse_id": str(wh1.id),
            "po_date": today,
            "lines": [{"product_id": str(prod.id), "ordered_qty": "2", "unit_price": "5.00"}],
        },
        headers=headers,
    )
    assert po_cancel_r.status_code == 201, po_cancel_r.text
    assert client.post(
        f"/api/v1/purchase-orders/{po_cancel_r.json()['id']}/cancel",
        json={"reason": "No longer needed"},
        headers=headers,
    ).status_code == 200

    # Sales Order: create -> update -> submit -> approve -> goods issue
    so_r = client.post(
        "/api/v1/sales-orders",
        json={
            "customer_id": str(cus.id),
            "warehouse_id": str(wh1.id),
            "order_date": today,
            "lines": [{"product_id": str(prod.id), "ordered_qty": "5", "unit_price": "12.00"}],
        },
        headers=headers,
    )
    assert so_r.status_code == 201, so_r.text
    so_id = so_r.json()["id"]
    so_line_id = so_r.json()["lines"][0]["id"]
    assert client.put(f"/api/v1/sales-orders/{so_id}", json={"notes": "SO updated"}, headers=headers).status_code == 200
    assert client.post(f"/api/v1/sales-orders/{so_id}/submit", headers=headers).status_code == 200
    assert client.post(f"/api/v1/sales-orders/{so_id}/approve", headers=headers).status_code == 200
    gi_r = client.post(
        f"/api/v1/sales-orders/{so_id}/goods-issues",
        json={
            "issue_date": today,
            "lines": [{"sales_order_line_id": so_line_id, "issued_qty": "5"}],
        },
        headers=headers,
    )
    assert gi_r.status_code == 201, gi_r.text

    # Sales Order cancel flow
    so_cancel_r = client.post(
        "/api/v1/sales-orders",
        json={
            "customer_id": str(cus.id),
            "warehouse_id": str(wh1.id),
            "order_date": today,
            "lines": [{"product_id": str(prod.id), "ordered_qty": "1", "unit_price": "12.00"}],
        },
        headers=headers,
    )
    assert so_cancel_r.status_code == 201, so_cancel_r.text
    assert client.post(
        f"/api/v1/sales-orders/{so_cancel_r.json()['id']}/cancel",
        json={"reason": "Customer cancelled"},
        headers=headers,
    ).status_code == 200

    # Stock Transfer: create -> update -> submit -> approve -> dispatch -> receive
    tr_r = client.post(
        "/api/v1/stock-transfers",
        json={
            "source_warehouse_id": str(wh1.id),
            "destination_warehouse_id": str(wh2.id),
            "transfer_date": today,
            "lines": [{"product_id": str(prod.id), "requested_qty": "4"}],
        },
        headers=headers,
    )
    assert tr_r.status_code == 201, tr_r.text
    tr_id = tr_r.json()["id"]
    tr_line_id = tr_r.json()["lines"][0]["id"]
    assert client.put(f"/api/v1/stock-transfers/{tr_id}", json={"notes": "TR updated"}, headers=headers).status_code == 200
    assert client.post(f"/api/v1/stock-transfers/{tr_id}/submit", headers=headers).status_code == 200
    assert client.post(f"/api/v1/stock-transfers/{tr_id}/approve", headers=headers).status_code == 200
    disp_r = client.post(
        f"/api/v1/stock-transfers/{tr_id}/dispatch",
        json={"dispatch_date": today, "lines": [{"transfer_line_id": tr_line_id, "dispatched_qty": "4"}]},
        headers=headers,
    )
    assert disp_r.status_code == 201, disp_r.text
    rec_r = client.post(
        f"/api/v1/stock-transfers/{tr_id}/receipts",
        json={"receipt_date": today, "lines": [{"transfer_line_id": tr_line_id, "accepted_qty": "4", "rejected_qty": "0"}]},
        headers=headers,
    )
    assert rec_r.status_code == 201, rec_r.text

    # Stock Transfer cancel flow
    tr_cancel_r = client.post(
        "/api/v1/stock-transfers",
        json={
            "source_warehouse_id": str(wh1.id),
            "destination_warehouse_id": str(wh2.id),
            "transfer_date": today,
            "lines": [{"product_id": str(prod.id), "requested_qty": "2"}],
        },
        headers=headers,
    )
    assert tr_cancel_r.status_code == 201, tr_cancel_r.text
    assert client.post(
        f"/api/v1/stock-transfers/{tr_cancel_r.json()['id']}/cancel",
        json={"reason": "Not needed"},
        headers=headers,
    ).status_code == 200

    events = _actions_for_company(test_db_session, c1.id)
    actions = {e.action for e in events}
    expected = {
        "purchase_order.created",
        "purchase_order.updated",
        "purchase_order.submitted",
        "purchase_order.approved",
        "purchase_order.cancelled",
        "goods_receipt.posted",
        "sales_order.created",
        "sales_order.updated",
        "sales_order.submitted",
        "sales_order.approved",
        "sales_order.cancelled",
        "goods_issue.posted",
        "stock_transfer.created",
        "stock_transfer.updated",
        "stock_transfer.submitted",
        "stock_transfer.approved",
        "stock_transfer.cancelled",
        "stock_transfer.dispatched",
        "stock_transfer.received",
    }
    assert expected.issubset(actions)

    # Verify warehouse attribution on dispatch vs receipt
    disp_evt = next(e for e in events if e.action == "stock_transfer.dispatched")
    rec_evt = next(e for e in events if e.action == "stock_transfer.received")
    assert disp_evt.warehouse_id == wh1.id
    assert rec_evt.warehouse_id == wh2.id


def test_rollback_leaves_no_success_audit_event(test_db_session: Session):
    c1, _, _, ca1 = _seed_company_and_admin(test_db_session, "RBK")
    marker = f"rollback-{uuid.uuid4().hex[:8]}"

    record_audit_event(
        test_db_session,
        action="product.created",
        entity_type="product",
        entity_label=marker,
        actor=ca1,
        company_id=c1.id,
        commit=False,
    )
    test_db_session.rollback()

    persisted = test_db_session.scalars(
        select(AuditEvent).where(AuditEvent.entity_label == marker)
    ).first()
    assert persisted is None
