"""G-13 — CSV Bulk Import service for categories, products, suppliers, and customers.

Reuses existing service-layer create functions inside per-row savepoints so:
- All business rules, SKU/code uniqueness, and audit logging remain enforced.
- Invalid or duplicate rows are isolated and reported cleanly (partial success).
"""

import csv
import io
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category, Customer, Product, Supplier, User
from app.schemas.customers import CustomerCreateIn
from app.services.auth_service import ConflictError
from app.services.category_service import create_company_category
from app.services.customer_service import CustomerError, create_customer
from app.services.product_service import InvalidCategoryError, create_company_product
from app.services.supplier_service import create_company_supplier

SUPPORTED_ENTITIES = frozenset({"categories", "products", "suppliers", "customers"})

TEMPLATES: dict[str, tuple[list[str], list[str]]] = {
    "categories": (
        ["code", "name", "description"],
        ["CAT-ELEC", "Electronics", "Electronic devices and accessories"],
    ),
    "products": (
        ["sku", "name", "category_code", "unit_of_measure", "description", "barcode"],
        ["SKU-1001", "Wireless Mouse", "CAT-ELEC", "Piece (pcs)", "Ergonomic mouse", "8901234567890"],
    ),
    "suppliers": (
        ["code", "name", "contact_person", "email", "phone", "city", "country"],
        ["SUP-1001", "Acme Supplies", "Jane Doe", "sales@acme.example", "+1-555-0100", "Austin", "USA"],
    ),
    "customers": (
        ["code", "name", "contact_person", "email", "phone", "billing_address", "notes"],
        ["CUS-1001", "Global Retail", "John Smith", "orders@retail.example", "+1-555-0200", "123 Market St", "Net 30"],
    ),
}

REQUIRED_FIELDS: dict[str, list[str]] = {
    "categories": ["code", "name"],
    "products": ["sku", "name", "category_code", "unit_of_measure"],
    "suppliers": ["code", "name"],
    "customers": ["code", "name"],
}

MAX_IMPORT_ROWS = 1000


def get_csv_template(entity: str) -> tuple[str, str]:
    if entity not in TEMPLATES:
        raise ValueError(f"Unsupported import entity: {entity}")
    headers, sample = TEMPLATES[entity]
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerow(sample)
    return f"{entity}_import_template.csv", buf.getvalue()


def _parse_rows(csv_text: str) -> list[dict[str, str]]:
    cleaned = csv_text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(cleaned))
    if not reader.fieldnames:
        raise ValueError("CSV file is empty or missing a header row.")
    rows: list[dict[str, str]] = []
    for raw in reader:
        normalized = {
            (k.strip().lower() if k else ""): (v.strip() if isinstance(v, str) else "")
            for k, v in raw.items()
        }
        if any(normalized.values()):
            rows.append(normalized)
        if len(rows) > MAX_IMPORT_ROWS:
            raise ValueError(f"CSV exceeds maximum of {MAX_IMPORT_ROWS} rows per import.")
    return rows


def _existing_keys(db: Session, entity: str, company_id: uuid.UUID) -> set[str]:
    if entity == "categories":
        return {c.upper() for c in db.scalars(select(Category.code).where(Category.company_id == company_id)).all()}
    if entity == "products":
        return {s.upper() for s in db.scalars(select(Product.sku).where(Product.company_id == company_id)).all()}
    if entity == "suppliers":
        return {c.upper() for c in db.scalars(select(Supplier.code).where(Supplier.company_id == company_id)).all()}
    if entity == "customers":
        return {c.upper() for c in db.scalars(select(Customer.code).where(Customer.company_id == company_id)).all()}
    return set()


def _category_map(db: Session, company_id: uuid.UUID) -> dict[str, Category]:
    cats = db.scalars(select(Category).where(Category.company_id == company_id)).all()
    return {c.code.upper(): c for c in cats}


def preview_csv_import(
    db: Session,
    *,
    entity: str,
    company_id: uuid.UUID,
    csv_text: str,
) -> dict[str, Any]:
    if entity not in SUPPORTED_ENTITIES:
        raise ValueError(f"Unsupported import entity: {entity}")
    rows = _parse_rows(csv_text)
    required = REQUIRED_FIELDS[entity]
    key_field = "sku" if entity == "products" else "code"
    existing = _existing_keys(db, entity, company_id)
    cat_by_code = _category_map(db, company_id) if entity == "products" else {}
    seen_in_file: set[str] = set()

    preview_rows: list[dict[str, Any]] = []
    valid_count = 0
    invalid_count = 0

    for idx, row in enumerate(rows, start=1):
        errors: list[str] = []
        for field in required:
            if not row.get(field):
                errors.append(f"Missing required field '{field}'.")

        raw_key = row.get(key_field, "").upper()
        if raw_key:
            if raw_key in seen_in_file:
                errors.append(f"Duplicate {key_field} '{raw_key}' inside CSV file.")
            elif raw_key in existing:
                errors.append(f"{key_field.upper()} '{raw_key}' already exists in this company.")
            else:
                seen_in_file.add(raw_key)

        if entity == "products":
            cat_code = row.get("category_code", "").upper()
            if cat_code:
                cat = cat_by_code.get(cat_code)
                if cat is None:
                    errors.append(f"Category code '{cat_code}' not found in this company.")
                elif not cat.is_active:
                    errors.append(f"Category '{cat_code}' is inactive.")

        if entity in {"suppliers", "customers"}:
            email = row.get("email", "")
            if email and ("@" not in email or "." not in email.split("@")[-1]):
                errors.append(f"Invalid email format: '{email}'.")

        is_valid = len(errors) == 0
        if is_valid:
            valid_count += 1
        else:
            invalid_count += 1

        preview_rows.append(
            {
                "row_number": idx,
                "valid": is_valid,
                "errors": errors,
                "data": row,
            }
        )

    return {
        "entity": entity,
        "total_rows": len(rows),
        "valid_count": valid_count,
        "invalid_count": invalid_count,
        "rows": preview_rows,
    }


def commit_csv_import(
    db: Session,
    *,
    entity: str,
    company_id: uuid.UUID,
    csv_text: str,
    actor: User,
) -> dict[str, Any]:
    preview = preview_csv_import(db, entity=entity, company_id=company_id, csv_text=csv_text)
    cat_by_code = _category_map(db, company_id) if entity == "products" else {}

    created_count = 0
    failed_count = 0
    results: list[dict[str, Any]] = []

    for p_row in preview["rows"]:
        row_num = p_row["row_number"]
        row = p_row["data"]
        if not p_row["valid"]:
            failed_count += 1
            results.append({"row_number": row_num, "status": "failed", "errors": p_row["errors"]})
            continue

        try:
            if entity == "categories":
                create_company_category(
                    db,
                    company_id=company_id,
                    code=row["code"],
                    name=row["name"],
                    description=row.get("description") or None,
                    actor=actor,
                )
            elif entity == "products":
                cat = cat_by_code[row["category_code"].upper()]
                create_company_product(
                    db,
                    company_id=company_id,
                    name=row["name"],
                    sku=row["sku"],
                    category_id=cat.id,
                    description=row.get("description") or None,
                    unit_of_measure=row["unit_of_measure"],
                    barcode=row.get("barcode") or None,
                    actor=actor,
                )
            elif entity == "suppliers":
                create_company_supplier(
                    db,
                    company_id=company_id,
                    code=row["code"],
                    name=row["name"],
                    contact_person=row.get("contact_person") or None,
                    email=row.get("email") or None,
                    phone=row.get("phone") or None,
                    alternate_phone=row.get("alternate_phone") or None,
                    address=row.get("address") or None,
                    city=row.get("city") or None,
                    state=row.get("state") or None,
                    postal_code=row.get("postal_code") or None,
                    country=row.get("country") or None,
                    tax_id=row.get("tax_id") or None,
                    website=row.get("website") or None,
                    notes=row.get("notes") or None,
                    is_active=True,
                    actor=actor,
                )
            elif entity == "customers":
                payload = CustomerCreateIn(
                    company_id=company_id,
                    code=row["code"],
                    name=row["name"],
                    contact_person=row.get("contact_person") or None,
                    email=row.get("email") or None,
                    phone=row.get("phone") or None,
                    billing_address=row.get("billing_address") or None,
                    shipping_address=row.get("shipping_address") or None,
                    tax_id=row.get("tax_id") or None,
                    notes=row.get("notes") or None,
                    is_active=True,
                )
                create_customer(db, company_id=company_id, payload=payload, actor=actor)
            created_count += 1
            results.append({"row_number": row_num, "status": "created", "errors": []})
        except (ConflictError, InvalidCategoryError, CustomerError, ValueError) as exc:
            db.rollback()
            failed_count += 1
            results.append({"row_number": row_num, "status": "failed", "errors": [str(exc)]})

    return {
        "entity": entity,
        "total_rows": preview["total_rows"],
        "created_count": created_count,
        "failed_count": failed_count,
        "results": results,
    }
