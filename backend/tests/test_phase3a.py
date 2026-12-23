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


def test_g13_csv_bulk_import_suppliers_valid_duplicates_and_invalid(client: TestClient, test_db_session: Session):
    _, _, ca1, _, st1, *_ = _seed(test_db_session)

    # Staff blocked from supplier import template
    _login(client, st1.email)
    assert client.get("/api/v1/imports/suppliers/template").status_code == 403

    headers = _login(client, ca1.email)
    tmpl = client.get("/api/v1/imports/suppliers/template")
    assert tmpl.status_code == 200
    assert "code,name,contact_person,email,phone,city,country" in tmpl.text

    # 5 valid realistic suppliers
    valid_csv = "\n".join([
        "code,name,contact_person,email,phone,city,country",
        "SUP-IMP-001,Meridian Industrial Supply,Priya Nair,orders@meridian-supply.example,+91-80-4012-3301,Bengaluru,India",
        "SUP-IMP-002,Harborline Packaging Co.,David Chen,sales@harborline-pkg.example,+1-415-555-0142,San Francisco,USA",
        "SUP-IMP-003,Nordic Fasteners GmbH,Lena Weber,export@nordic-fasteners.example,+49-40-5550192,Hamburg,Germany",
        "SUP-IMP-004,Apex Precision Metals,Rohan Mehta,info@apexmetals.example,+91-22-6612-8800,Mumbai,India",
        "SUP-IMP-005,Pacific Electronics Ltd.,Hannah Sato,quotes@pacificelec.example,+81-3-5550-0198,Tokyo,Japan",
    ])
    prev = client.post("/api/v1/imports/suppliers/preview", json={"csv_content": valid_csv}, headers=headers)
    assert prev.status_code == 200, prev.text
    assert prev.json()["valid_count"] == 5 and prev.json()["invalid_count"] == 0

    commit = client.post("/api/v1/imports/suppliers/commit", json={"csv_content": valid_csv}, headers=headers)
    assert commit.status_code == 200, commit.text
    cd = commit.json()
    assert cd["created_count"] == 5 and cd["failed_count"] == 0

    # Verify created suppliers are active and persisted
    sup_list = client.get("/api/v1/suppliers", headers=headers)
    assert sup_list.status_code == 200
    codes = {s["code"]: s for s in sup_list.json()}
    for i in range(1, 6):
        code = f"SUP-IMP-00{i}"
        assert code in codes
        assert codes[code]["is_active"] is True

    # Mixed invalid / duplicate batch:
    # - Row 1: duplicate of existing DB supplier SUP-IMP-001
    # - Row 2: valid new supplier SUP-IMP-006
    # - Row 3: duplicate inside CSV SUP-IMP-006
    # - Row 4: missing required name
    # - Row 5: invalid email format
    mixed_csv = "\n".join([
        "code,name,contact_person,email,phone,city,country",
        "SUP-IMP-001,Dup Existing,Someone,dup@example.com,123,Delhi,India",
        "SUP-IMP-006,Valid Six,Alex,six@example.com,456,Pune,India",
        "SUP-IMP-006,Dup In File,Alex,six2@example.com,789,Pune,India",
        "SUP-IMP-007,,No Name,noname@example.com,000,Kochi,India",
        "SUP-IMP-008,Bad Email,Test,not-an-email,111,Chennai,India",
    ])
    prev2 = client.post("/api/v1/imports/suppliers/preview", json={"csv_content": mixed_csv}, headers=headers)
    assert prev2.status_code == 200, prev2.text
    p2 = prev2.json()
    assert p2["valid_count"] == 1 and p2["invalid_count"] == 4

    commit2 = client.post("/api/v1/imports/suppliers/commit", json={"csv_content": mixed_csv}, headers=headers)
    assert commit2.status_code == 200, commit2.text
    c2 = commit2.json()
    assert c2["created_count"] == 1 and c2["failed_count"] == 4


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
