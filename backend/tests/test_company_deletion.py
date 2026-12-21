"""Unit tests for Super Admin permanent company deletion (SQLite)."""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    CompanyDeletionAudit,
    Customer,
    InventoryBalance,
    Product,
    StockLedgerEntry,
    Supplier,
    User,
    UserRole,
    UserSession,
    UserWarehouseAssignment,
    Warehouse,
)


def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["csrf_token"]


def _logout(client: TestClient, csrf: str) -> None:
    client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf})


def _seed(db: Session) -> dict:
    pw = "StrongPass#123!"
    h = hash_password(pw)
    c1 = Company(code="DEL-C1", name="Delete Me Corp", slug="del-c1", is_active=True)
    c2 = Company(code="KEEP-C2", name="Keep Me Corp", slug="keep-c2", is_active=True)
    db.add_all([c1, c2])
    db.flush()

    wh1 = Warehouse(company_id=c1.id, code="DW1", name="Del WH1", is_active=True)
    wh2 = Warehouse(company_id=c2.id, code="KW1", name="Keep WH1", is_active=True)
    cat1 = Category(company_id=c1.id, code="DC", name="Del Cat", is_active=True)
    cat2 = Category(company_id=c2.id, code="KC", name="Keep Cat", is_active=True)
    db.add_all([wh1, wh2, cat1, cat2])
    db.flush()

    p1 = Product(company_id=c1.id, category_id=cat1.id, sku="DEL-SKU", name="Del Item", unit_of_measure="Piece (pcs)", is_active=True)
    p2 = Product(company_id=c2.id, category_id=cat2.id, sku="KEEP-SKU", name="Keep Item", unit_of_measure="Piece (pcs)", is_active=True)
    sup1 = Supplier(company_id=c1.id, code="DS1", name="Del Sup", is_active=True)
    cust1 = Customer(company_id=c1.id, code="DC1", name="Del Cust", is_active=True)
    db.add_all([p1, p2, sup1, cust1])
    db.flush()

    sa = User(company_id=None, full_name="Platform SA", email="del.sa@test.com", password_hash=h, role=UserRole.SUPERADMIN.value, is_active=True)
    ca1 = User(company_id=c1.id, full_name="Del Admin", email="del.ca1@test.com", password_hash=h, role=UserRole.COMPANY_ADMIN.value, is_active=True)
    mgr1 = User(company_id=c1.id, full_name="Del Mgr", email="del.mgr1@test.com", password_hash=h, role=UserRole.WAREHOUSE_MANAGER.value, is_active=True)
    st1 = User(company_id=c1.id, full_name="Del Staff", email="del.st1@test.com", password_hash=h, role=UserRole.WAREHOUSE_STAFF.value, is_active=True)
    ca2 = User(company_id=c2.id, full_name="Keep Admin", email="keep.ca2@test.com", password_hash=h, role=UserRole.COMPANY_ADMIN.value, is_active=True)
    db.add_all([sa, ca1, mgr1, st1, ca2])
    db.flush()

    db.add_all([
        UserWarehouseAssignment(user_id=mgr1.id, warehouse_id=wh1.id),
        UserWarehouseAssignment(user_id=st1.id, warehouse_id=wh1.id),
        InventoryBalance(company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id, on_hand_qty=Decimal("10.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000")),
        InventoryBalance(company_id=c2.id, warehouse_id=wh2.id, product_id=p2.id, on_hand_qty=Decimal("25.0000"), reserved_qty=Decimal("0.0000"), incoming_qty=Decimal("0.0000")),
        StockLedgerEntry(company_id=c1.id, warehouse_id=wh1.id, product_id=p1.id, movement_type="OPENING_STOCK", quantity_delta=Decimal("10.0000"), previous_on_hand=Decimal("0.0000"), new_on_hand=Decimal("10.0000"), previous_reserved=Decimal("0.0000"), new_reserved=Decimal("0.0000"), reference_type="opening_stock", created_by_id=ca1.id, transaction_date=datetime.now(timezone.utc)),
    ])
    db.commit()
    return {"pw": pw, "c1": c1, "c2": c2, "sa": sa, "ca1": ca1, "mgr1": mgr1, "st1": st1, "ca2": ca2}


def test_company_deletion_rbac_confirmation_cascade_and_audit(client: TestClient, test_db_session: Session):
    w = _seed(test_db_session)

    # Non-superadmin roles rejected with 403
    for email in [w["ca1"].email, w["mgr1"].email, w["st1"].email]:
        csrf = _login(client, email, w["pw"])
        r = client.request(
            "DELETE",
            f"/api/v1/companies/{w['c1'].id}",
            json={"confirmation_name": w["c1"].name},
            headers={"X-CSRF-Token": csrf},
        )
        assert r.status_code == 403, f"Expected 403 for {email}, got {r.status_code}"
        _logout(client, csrf)

    # Login as Super Admin
    csrf_sa = _login(client, w["sa"].email, w["pw"])

    # Missing CSRF rejected with 403
    assert client.request(
        "DELETE",
        f"/api/v1/companies/{w['c1'].id}",
        json={"confirmation_name": w["c1"].name},
    ).status_code == 403

    # Wrong confirmation name rejected with 422
    assert client.request(
        "DELETE",
        f"/api/v1/companies/{w['c1'].id}",
        json={"confirmation_name": "Wrong Name"},
        headers={"X-CSRF-Token": csrf_sa},
    ).status_code == 422
    assert test_db_session.get(Company, w["c1"].id) is not None

    # Create an active session for ca1 so we verify it gets deleted and cannot authenticate
    ca1_client_csrf = _login(client, w["ca1"].email, w["pw"])
    # Switch back to SA
    csrf_sa = _login(client, w["sa"].email, w["pw"])

    # Successful deletion
    del_r = client.request(
        "DELETE",
        f"/api/v1/companies/{w['c1'].id}",
        json={"confirmation_name": w["c1"].name},
        headers={"X-CSRF-Token": csrf_sa},
    )
    assert del_r.status_code == 200, del_r.text
    body = del_r.json()
    assert body["result"] == "SUCCESS"
    assert body["deleted_company_id"] == str(w["c1"].id)
    assert body["deleted_counts"]["companies"] == 1
    assert body["deleted_counts"]["users"] == 3
    assert body["deleted_counts"]["warehouses"] == 1
    assert body["deleted_counts"]["products"] == 1
    assert body["deleted_counts"]["stock_ledger"] == 1

    # Repeated deletion returns 404 safely
    assert client.request(
        "DELETE",
        f"/api/v1/companies/{w['c1'].id}",
        json={"confirmation_name": w["c1"].name},
        headers={"X-CSRF-Token": csrf_sa},
    ).status_code == 404

    # Verify C1 gone, C2 intact, SA intact, audit intact
    test_db_session.expire_all()
    assert test_db_session.get(Company, w["c1"].id) is None
    assert test_db_session.get(Company, w["c2"].id) is not None
    assert test_db_session.get(User, w["sa"].id) is not None
    assert test_db_session.get(User, w["ca2"].id) is not None
    assert test_db_session.get(User, w["ca1"].id) is None
    assert test_db_session.scalars(select(UserSession).where(UserSession.user_id == w["ca1"].id)).all() == []

    # Audit survives deletion and is readable via API
    audits_r = client.get("/api/v1/companies/deletion-audits")
    assert audits_r.status_code == 200
    assert any(a["deleted_company_id"] == str(w["c1"].id) and a["result"] == "SUCCESS" for a in audits_r.json())
    assert ca1_client_csrf


def test_company_deletion_rolls_back_on_midpoint_failure(client: TestClient, test_db_session: Session):
    w = _seed(test_db_session)
    csrf_sa = _login(client, w["sa"].email, w["pw"])

    with patch(
        "app.services.company_service._delete_self_referential_by_company",
        side_effect=RuntimeError("Simulated midpoint failure"),
    ):
        r = client.request(
            "DELETE",
            f"/api/v1/companies/{w['c1'].id}",
            json={"confirmation_name": w["c1"].name},
            headers={"X-CSRF-Token": csrf_sa},
        )
    assert r.status_code == 409

    # Entire transaction must have rolled back: C1, users, warehouses, and products remain intact!
    test_db_session.expire_all()
    assert test_db_session.get(Company, w["c1"].id) is not None
    assert test_db_session.get(User, w["ca1"].id) is not None
    assert test_db_session.scalars(select(Warehouse).where(Warehouse.company_id == w["c1"].id)).all() != []
    assert test_db_session.scalars(select(CompanyDeletionAudit).where(CompanyDeletionAudit.deleted_company_id == w["c1"].id, CompanyDeletionAudit.result == "FAILED")).all() != []
