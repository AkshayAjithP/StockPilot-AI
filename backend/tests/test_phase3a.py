import uuid
from datetime import date
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    Supplier,
    User,
    UserRole,
    Warehouse,
)
from app.services.pdf_service import render_document_pdf


def _login(client: TestClient, email: str, password: str = "Pass123!@#") -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def _seed(db: Session):
    pw = hash_password("Pass123!@#")
    c1 = Company(id=uuid.uuid4(), code="P3A-C1", name="Phase3 Co1", slug="p3a-c1", is_active=True)
    c2 = Company(id=uuid.uuid4(), code="P3A-C2", name="Phase3 Co2", slug="p3a-c2", is_active=True)
    db.add_all([c1, c2])
    db.flush()
    ca1 = User(id=uuid.uuid4(), email="ca1.p3a@example.com", full_name="CA1 Alpha", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c1.id, is_active=True)
    ca2 = User(id=uuid.uuid4(), email="ca2.p3a@example.com", full_name="CA2 Beta", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c2.id, is_active=True)
    st1 = User(id=uuid.uuid4(), email="st1.p3a@example.com", full_name="Staff One", password_hash=pw, role=UserRole.WAREHOUSE_STAFF.value, company_id=c1.id, is_active=True)
    w1 = Warehouse(id=uuid.uuid4(), company_id=c1.id, code="P3-W1", name="Alpha Hub", is_active=True)
    cat1 = Category(id=uuid.uuid4(), company_id=c1.id, code="P3-CAT", name="Alpha Cat", is_active=True)
    sup1 = Supplier(id=uuid.uuid4(), company_id=c1.id, code="P3-SUP", name="Alpha Supply", is_active=True)
    db.add_all([ca1, ca2, st1, w1, cat1, sup1])
    db.flush()
    prod1 = Product(id=uuid.uuid4(), company_id=c1.id, category_id=cat1.id, sku="P3-SKU1", name="Alpha Bolt", unit_of_measure="pcs", is_active=True)
    db.add(prod1)
    db.flush()
    po1 = PurchaseOrder(
        id=uuid.uuid4(),
        company_id=c1.id,
        supplier_id=sup1.id,
        warehouse_id=w1.id,
        po_number="PO-P3A-001",
        po_date=date.today(),
        currency_code="INR",
        status="APPROVED",
        subtotal_amount=Decimal("100.00"),
        tax_amount=Decimal("0.00"),
        grand_total=Decimal("100.00"),
        created_by_id=ca1.id,
    )
    db.add(po1)
    db.flush()
    db.add(
        PurchaseOrderLine(
            company_id=c1.id,
            purchase_order_id=po1.id,
            line_number=1,
            product_id=prod1.id,
            uom="pcs",
            ordered_qty=Decimal("2.0000"),
            unit_price=Decimal("50.00"),
            line_total=Decimal("100.00"),
        )
    )
    db.commit()
    return c1, c2, ca1, ca2, st1, w1, cat1, sup1, prod1, po1


def test_g13_csv_bulk_import_preview_commit_partial_and_rbac(client: TestClient, test_db_session: Session):
    c1, _, ca1, _, st1, *_ = _seed(test_db_session)

    # Staff blocked
    _login(client, st1.email)
    assert client.get("/api/v1/imports/products/template").status_code == 403

    # Company Admin downloads template
    headers = _login(client, ca1.email)
    tmpl = client.get("/api/v1/imports/categories/template")
    assert tmpl.status_code == 200 and "code,name,description" in tmpl.text

    # Partial success: 1 valid, 1 duplicate in file, 1 missing required field
    csv_body = "\n".join([
        "code,name,description",
        "IMP-NEW,Imported Cat,From CSV",
        "IMP-NEW,Dup Cat,Should fail",
        "IMP-BAD,,Missing name",
    ])
    prev = client.post("/api/v1/imports/categories/preview", json={"csv_content": csv_body}, headers=headers)
    assert prev.status_code == 200
    pd = prev.json()
    assert pd["valid_count"] == 1 and pd["invalid_count"] == 2

    commit = client.post("/api/v1/imports/categories/commit", json={"csv_content": csv_body}, headers=headers)
    assert commit.status_code == 200
    cd = commit.json()
    assert cd["created_count"] == 1 and cd["failed_count"] == 2


def test_g15_pdf_generation_multipage_and_rbac(client: TestClient, test_db_session: Session):
    _, _, ca1, ca2, st1, _, _, _, _, po1 = _seed(test_db_session)

    # Unit check multi-page PDF (>60 rows produces >= 2 pages)
    many_rows = [[f"SKU-{i}", f"Product {i}", "10", "5.00", "50.00"] for i in range(65)]
    mp_pdf = render_document_pdf(
        doc_title="Purchase Order",
        doc_number="PO-MULTI",
        status="APPROVED",
        company_name="Phase3 Co1",
        metadata=[("Supplier", "Alpha Supply"), ("Warehouse", "Alpha Hub")],
        columns=[("SKU", 0, 12), ("Product", 70, 24), ("Qty", 240, 10), ("Price", 310, 12), ("Total", 415, 14)],
        rows=many_rows,
    )
    assert mp_pdf.startswith(b"%PDF-1.4")
    assert b"/Count 2" in mp_pdf

    # Authorized PO PDF download
    _login(client, ca1.email)
    r = client.get(f"/api/v1/documents/pdf/purchase-orders/{po1.id}")
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-1.4")

    # Missing PO returns 404
    assert client.get(f"/api/v1/documents/pdf/purchase-orders/{uuid.uuid4()}").status_code == 404

    # Cross-company admin gets 404 (anti-enumeration)
    _login(client, ca2.email)
    assert client.get(f"/api/v1/documents/pdf/purchase-orders/{po1.id}").status_code == 404

    # Staff blocked from PO PDF
    _login(client, st1.email)
    assert client.get(f"/api/v1/documents/pdf/purchase-orders/{po1.id}").status_code == 403


def test_g18_global_search_coverage_and_rbac_isolation(client: TestClient, test_db_session: Session):
    _, _, ca1, ca2, st1, *_ = _seed(test_db_session)

    # Company Admin 1 finds Alpha product, category, supplier, warehouse, user, and PO
    _login(client, ca1.email)
    res = client.get("/api/v1/search?q=Alpha")
    assert res.status_code == 200
    groups = res.json()["groups"]
    assert "Products" in groups and "Categories" in groups and "Suppliers" in groups and "Warehouses" in groups and "Users" in groups

    # Company Admin 2 sees NOTHING from Company 1
    _login(client, ca2.email)
    assert client.get("/api/v1/search?q=Alpha").json()["total"] == 0

    # Staff cannot see Suppliers or Users in global search
    _login(client, st1.email)
    sg = client.get("/api/v1/search?q=Alpha").json()["groups"]
    assert "Suppliers" not in sg
    assert "Users" not in sg
