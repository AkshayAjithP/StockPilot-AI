import re
import secrets
import uuid

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models import Category, InventoryBalance, Product, StockLedgerEntry, User
from app.services.audit_service import record_audit_event
from app.services.auth_service import ConflictError

_SKU_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_NON_ALNUM_PATTERN = re.compile(r"[^A-Z0-9]+")


class ProductNotFoundError(Exception):
    """Raised when a product does not exist within the acting user's company."""


class InvalidCategoryError(Exception):
    """Raised when a category reference is missing, cross-company, or inactive."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _validate_category_for_company(
    db: Session,
    *,
    company_id: uuid.UUID,
    category_id: uuid.UUID,
    require_active: bool,
) -> Category:
    category = db.execute(
        select(Category).where(
            Category.id == category_id,
            Category.company_id == company_id,
        )
    ).scalar_one_or_none()
    if category is None:
        raise InvalidCategoryError("Selected category was not found.", status_code=404)
    if require_active and not category.is_active:
        raise InvalidCategoryError(
            "Inactive categories cannot be assigned to products.", status_code=400
        )
    return category


def _check_uniqueness(
    db: Session,
    *,
    company_id: uuid.UUID,
    sku: str,
    barcode: str | None,
    exclude_product_id: uuid.UUID | None = None,
) -> None:
    sku_stmt = select(Product.id).where(
        Product.company_id == company_id,
        Product.sku == sku,
    )
    if exclude_product_id is not None:
        sku_stmt = sku_stmt.where(Product.id != exclude_product_id)
    if db.execute(sku_stmt).scalar_one_or_none() is not None:
        raise ConflictError(f"SKU '{sku}' is already in use.")

    if barcode is not None:
        barcode_stmt = select(Product.id).where(
            Product.company_id == company_id,
            Product.barcode == barcode,
        )
        if exclude_product_id is not None:
            barcode_stmt = barcode_stmt.where(Product.id != exclude_product_id)
        if db.execute(barcode_stmt).scalar_one_or_none() is not None:
            raise ConflictError(f"Barcode '{barcode}' is already in use.")


def _get_company_product(
    db: Session, *, company_id: uuid.UUID | None, product_id: uuid.UUID
) -> Product:
    stmt = (
        select(Product)
        .options(joinedload(Product.category))
        .execution_options(populate_existing=True)
        .where(Product.id == product_id)
    )
    if company_id is not None:
        stmt = stmt.where(Product.company_id == company_id)
    product = db.execute(stmt).scalar_one_or_none()
    if product is None:
        raise ProductNotFoundError("Product not found.")
    return product


def list_company_products(
    db: Session,
    company_id: uuid.UUID | None = None,
    *,
    search: str | None = None,
    category_id: uuid.UUID | None = None,
    is_active: bool | None = None,
) -> list[Product]:
    stmt = select(Product).options(joinedload(Product.category))
    if company_id is not None:
        stmt = stmt.where(Product.company_id == company_id)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern),
                Product.sku.ilike(pattern),
                Product.barcode.ilike(pattern),
            )
        )

    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)

    if is_active is not None:
        stmt = stmt.where(Product.is_active == is_active)

    stmt = stmt.order_by(Product.created_at.desc(), Product.sku.asc(), Product.id.asc())
    return list(db.execute(stmt).scalars().all())


def list_company_products_paginated(
    db: Session,
    company_id: uuid.UUID | None = None,
    *,
    search: str | None = None,
    category_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Product], int, int]:
    from app.schemas.pagination import paginate_scalars

    stmt = select(Product).options(joinedload(Product.category))
    if company_id is not None:
        stmt = stmt.where(Product.company_id == company_id)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(pattern),
                Product.sku.ilike(pattern),
                Product.barcode.ilike(pattern),
            )
        )
    if category_id is not None:
        stmt = stmt.where(Product.category_id == category_id)
    if is_active is not None:
        stmt = stmt.where(Product.is_active == is_active)

    col_map = {
        "name": Product.name,
        "sku": Product.sku,
        "created_at": Product.created_at,
        "updated_at": Product.updated_at,
    }
    col = col_map.get(sort_by, Product.created_at)
    primary = col.asc() if sort_dir == "asc" else col.desc()
    return paginate_scalars(
        db,
        stmt,
        page=page,
        page_size=page_size,
        order_by_clauses=(primary, Product.sku.asc(), Product.id.asc()),
    )


def create_company_product(
    db: Session,
    *,
    company_id: uuid.UUID,
    name: str,
    sku: str,
    category_id: uuid.UUID,
    description: str | None,
    unit_of_measure: str,
    barcode: str | None,
    actor: User | None = None,
) -> Product:
    normalized_sku = sku.strip().upper()
    _validate_category_for_company(
        db,
        company_id=company_id,
        category_id=category_id,
        require_active=True,
    )
    _check_uniqueness(
        db,
        company_id=company_id,
        sku=normalized_sku,
        barcode=barcode,
    )

    product = Product(
        company_id=company_id,
        category_id=category_id,
        name=name.strip(),
        sku=normalized_sku,
        description=description,
        unit_of_measure=unit_of_measure.strip(),
        barcode=barcode,
        is_active=True,
    )
    db.add(product)
    try:
        db.flush()
        record_audit_event(
            db,
            action="product.created",
            entity_type="product",
            entity_id=product.id,
            entity_label=f"{product.sku} - {product.name}",
            actor=actor,
            company_id=product.company_id,
            changes={
                "after": {
                    "name": product.name,
                    "sku": product.sku,
                    "category_id": str(product.category_id),
                    "unit_of_measure": product.unit_of_measure,
                    "barcode": product.barcode,
                    "is_active": product.is_active,
                }
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("A product with that SKU or barcode already exists.") from exc

    return _get_company_product(db, company_id=company_id, product_id=product.id)


def update_company_product(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    product_id: uuid.UUID,
    name: str,
    sku: str,
    category_id: uuid.UUID,
    description: str | None,
    unit_of_measure: str,
    barcode: str | None,
    actor: User | None = None,
) -> Product:
    product = _get_company_product(db, company_id=company_id, product_id=product_id)
    normalized_sku = sku.strip().upper()

    # Preserve existing product-category relationship even if that category is now inactive;
    # require active status only when reassigning to a different category.
    category_changed = category_id != product.category_id
    _validate_category_for_company(
        db,
        company_id=product.company_id,
        category_id=category_id,
        require_active=category_changed,
    )
    _check_uniqueness(
        db,
        company_id=product.company_id,
        sku=normalized_sku,
        barcode=barcode,
        exclude_product_id=product.id,
    )

    new_uom = unit_of_measure.strip()
    if new_uom != product.unit_of_measure:
        has_balance = (
            db.execute(
                select(InventoryBalance.id)
                .where(
                    InventoryBalance.company_id == product.company_id,
                    InventoryBalance.product_id == product.id,
                )
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )
        has_ledger = (
            db.execute(
                select(StockLedgerEntry.id)
                .where(
                    StockLedgerEntry.company_id == product.company_id,
                    StockLedgerEntry.product_id == product.id,
                )
                .limit(1)
            ).scalar_one_or_none()
            is not None
        )
        if has_balance or has_ledger:
            raise ConflictError(
                "Unit of measure cannot be changed after inventory records or stock movements exist for this product."
            )

    before_state = {
        "name": product.name,
        "sku": product.sku,
        "category_id": str(product.category_id),
        "description": product.description,
        "unit_of_measure": product.unit_of_measure,
        "barcode": product.barcode,
    }
    product.name = name.strip()
    product.sku = normalized_sku
    product.category_id = category_id
    product.description = description
    product.unit_of_measure = new_uom
    product.barcode = barcode
    after_state = {
        "name": product.name,
        "sku": product.sku,
        "category_id": str(product.category_id),
        "description": product.description,
        "unit_of_measure": product.unit_of_measure,
        "barcode": product.barcode,
    }
    db.add(product)
    try:
        record_audit_event(
            db,
            action="product.updated",
            entity_type="product",
            entity_id=product.id,
            entity_label=f"{product.sku} - {product.name}",
            actor=actor,
            company_id=product.company_id,
            changes={"before": before_state, "after": after_state},
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError("A product with that SKU or barcode already exists.") from exc

    return _get_company_product(db, company_id=company_id, product_id=product.id)


def set_product_active_status(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    product_id: uuid.UUID,
    is_active: bool,
    actor: User | None = None,
) -> Product:
    product = _get_company_product(db, company_id=company_id, product_id=product_id)
    previous_status = product.is_active
    product.is_active = is_active
    db.add(product)
    record_audit_event(
        db,
        action="product.status_changed",
        entity_type="product",
        entity_id=product.id,
        entity_label=f"{product.sku} - {product.name}",
        actor=actor,
        company_id=product.company_id,
        changes={
            "before": {"is_active": previous_status},
            "after": {"is_active": product.is_active},
        },
        commit=False,
    )
    db.commit()
    return _get_company_product(db, company_id=company_id, product_id=product.id)


def _sanitize_sku_segment(raw_code: str) -> str:
    cleaned = _NON_ALNUM_PATTERN.sub("", raw_code.strip().upper())
    return (cleaned or "GEN")[:24]


def generate_unique_sku(
    db: Session,
    *,
    company_id: uuid.UUID,
    category_id: uuid.UUID | None = None,
    max_attempts: int = 20,
) -> str:
    """Generate a readable company-unique SKU (SP-CATEGORYCODE-XXXXXX) without creating a product."""
    segment = "GEN"
    if category_id is not None:
        category = _validate_category_for_company(
            db,
            company_id=company_id,
            category_id=category_id,
            require_active=False,
        )
        segment = _sanitize_sku_segment(category.code)

    for _ in range(max_attempts):
        suffix = "".join(secrets.choice(_SKU_ALPHABET) for _ in range(6))
        candidate = f"SP-{segment}-{suffix}"
        exists = db.execute(
            select(Product.id).where(
                Product.company_id == company_id,
                Product.sku == candidate,
            )
        ).scalar_one_or_none()
        if exists is None:
            return candidate

    raise ConflictError("Unable to generate a unique SKU right now. Please try again.")
