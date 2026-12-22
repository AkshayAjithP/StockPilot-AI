import io
import uuid
import zipfile
from datetime import date, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models import (
    Category,
    Company,
    Product,
    User,
    UserRole,
)

# Minimal valid 1x1 PNG bytes
VALID_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00"
    b"\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _login(client: TestClient, email: str, password: str = "Pass123!@#") -> dict[str, str]:
    r = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def _seed(db: Session):
    pw = hash_password("Pass123!@#")
    c1 = Company(id=uuid.uuid4(), code="P3C-C1", name="P3C Co1", slug="p3c-c1", is_active=True)
    c2 = Company(id=uuid.uuid4(), code="P3C-C2", name="P3C Co2", slug="p3c-c2", is_active=True)
    db.add_all([c1, c2])
    db.flush()
    ca1 = User(id=uuid.uuid4(), email="ca1.p3c@example.com", full_name="CA1", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c1.id, is_active=True)
    ca2 = User(id=uuid.uuid4(), email="ca2.p3c@example.com", full_name="CA2", password_hash=pw, role=UserRole.COMPANY_ADMIN.value, company_id=c2.id, is_active=True)
    st1 = User(id=uuid.uuid4(), email="st1.p3c@example.com", full_name="ST1", password_hash=pw, role=UserRole.WAREHOUSE_STAFF.value, company_id=c1.id, is_active=True)
    cat = Category(id=uuid.uuid4(), company_id=c1.id, code="P3C-CAT", name="Cat", is_active=True)
    db.add_all([ca1, ca2, st1, cat])
    db.flush()
    prod = Product(id=uuid.uuid4(), company_id=c1.id, category_id=cat.id, sku="P3C-SKU1", name="Image Item", unit_of_measure="pcs", is_active=True)
    db.add(prod)
    db.commit()
    return c1, c2, ca1, ca2, st1, prod


def test_g23_xlsx_export_schedules_and_fx_conversion(client: TestClient, test_db_session: Session):
    _, _, ca1, ca2, st1, _ = _seed(test_db_session)
    h1 = _login(client, ca1.email)

    # 1. Valid XLSX export (verify OOXML zip structure & sheet XML)
    xlsx_resp = client.get("/api/v1/reports/export/inventory-balances.xlsx")
    assert xlsx_resp.status_code == 200
    assert "spreadsheetml.sheet" in xlsx_resp.headers["content-type"]
    with zipfile.ZipFile(io.BytesIO(xlsx_resp.content)) as zf:
        names = zf.namelist()
        assert "[Content_Types].xml" in names
        assert "xl/workbook.xml" in names
        assert "xl/worksheets/sheet1.xml" in names

    # Staff blocked from PO & supplier XLSX exports
    _login(client, st1.email)
    assert client.get("/api/v1/reports/export/purchase-orders.xlsx").status_code == 403
    assert client.get("/api/v1/reports/export/suppliers.xlsx").status_code == 403

    # 2. Scheduled report creation, execution, and duplicate-occurrence guard
    h1 = _login(client, ca1.email)
    sched = client.post(
        "/api/v1/reports/schedules",
        json={"name": "Daily Balances", "report_type": "inventory-balances", "frequency": "DAILY", "timezone": "UTC"},
        headers=h1,
    )
    assert sched.status_code == 201, sched.text
    sid = sched.json()["id"]

    run1 = client.post(f"/api/v1/reports/schedules/{sid}/run?occurrence_key=2026-12-22", headers=h1)
    assert run1.status_code == 200 and run1.json()["status"] == "COMPLETED"
    # Duplicate occurrence blocked
    run_dup = client.post(f"/api/v1/reports/schedules/{sid}/run?occurrence_key=2026-12-22", headers=h1)
    assert run_dup.status_code == 409

    # Cross-company admin cannot see or run schedule
    h2 = _login(client, ca2.email)
    assert client.get("/api/v1/reports/schedules").json() == []
    assert client.post(f"/api/v1/reports/schedules/{sid}/run", headers=h2).status_code == 404

    # 3. Historical FX conversion (explicit missing-rate 404, no silent today fallback)
    h1 = _login(client, ca1.email)
    d1 = date.today() - timedelta(days=10)
    r_fx = client.post(
        "/api/v1/reports/fx-rates",
        json={"base_currency": "USD", "quote_currency": "INR", "rate": "83.500000", "effective_date": str(d1), "source": "MANUAL"},
        headers=h1,
    )
    assert r_fx.status_code == 201, r_fx.text

    # Before effective date -> explicit 404
    assert client.get(f"/api/v1/reports/fx-convert?amount=100&from_currency=USD&to_currency=INR&as_of_date={d1 - timedelta(days=1)}").status_code == 404

    # On/after effective date -> exact Decimal conversion
    conv = client.get(f"/api/v1/reports/fx-convert?amount=100&from_currency=USD&to_currency=INR&as_of_date={d1}").json()
    assert conv["converted_amount"] == "8350.00"
    assert conv["rate"] == "83.500000"
    assert conv["source"] == "MANUAL"


def test_g24_product_images_validation_isolation_and_lifecycle(client: TestClient, test_db_session: Session, tmp_path, monkeypatch):
    from app.services import image_storage_service
    monkeypatch.setattr(image_storage_service, "_STORAGE_ROOT", tmp_path.resolve())

    _, _, ca1, ca2, st1, prod = _seed(test_db_session)
    h1 = _login(client, ca1.email)

    # Reject spoofed SVG / fake PNG
    bad = client.post(
        f"/api/v1/products/{prod.id}/image",
        files={"file": ("evil.png", b"<svg><script>alert(1)</script></svg>", "image/png")},
        headers=h1,
    )
    assert bad.status_code == 400

    # Valid PNG upload
    up = client.post(
        f"/api/v1/products/{prod.id}/image",
        files={"file": ("item.png", VALID_PNG, "image/png")},
        headers=h1,
    )
    assert up.status_code == 200, up.text
    assert up.json()["content_type"] == "image/png"

    # Authorized retrieval (with nosniff)
    got = client.get(f"/api/v1/products/{prod.id}/image")
    assert got.status_code == 200
    assert got.content == VALID_PNG
    assert got.headers["x-content-type-options"] == "nosniff"

    # Cross-company admin blocked (404)
    h2 = _login(client, ca2.email)
    assert client.get(f"/api/v1/products/{prod.id}/image").status_code == 404
    assert client.delete(f"/api/v1/products/{prod.id}/image", headers=h2).status_code == 404

    # Staff can read, cannot upload/delete
    h_st = _login(client, st1.email)
    assert client.get(f"/api/v1/products/{prod.id}/image").status_code == 200
    assert client.delete(f"/api/v1/products/{prod.id}/image", headers=h_st).status_code == 403

    # Admin removes image
    h1 = _login(client, ca1.email)
    assert client.delete(f"/api/v1/products/{prod.id}/image", headers=h1).status_code == 204
    assert client.get(f"/api/v1/products/{prod.id}/image").status_code == 404
