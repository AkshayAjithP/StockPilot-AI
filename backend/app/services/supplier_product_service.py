"""Supplier-Product Catalogue service (G-16).

Guarantees:
- Company-scoped supplier-product associations with database-enforced composite FKs.
- At most one preferred active supplier per product per company (partial unique index + atomic switch).
- Deactivating a preferred supplier automatically clears `is_preferred=False`.
- Defaults currency to `CompanySettings.base_currency` without FX conversion.
- Never overwrites historical Purchase Order or Goods Receipt prices.
- G-05 audit events are written inside the exact same transaction (`commit=False`).
"""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import math
import uuid

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models import Product, Supplier, SupplierProduct, User
from app.schemas.supplier_products import (
    PaginatedSupplierProductsOut,
    SupplierProductCreateIn,
    SupplierProductOut,
    SupplierProductRefProduct,
    SupplierProductRefSupplier,
    SupplierProductUpdateIn,
)
from app.services.audit_service import record_audit_event
from app.services.company_settings_service import get_effective_company_defaults

Q6 = Decimal("0.000001")
Q4 = Decimal("0.0001")


class SupplierProductError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt6(val: Decimal) -> str:
    return f"{Decimal(val).quantize(Q6, rounding=ROUND_HALF_UP):.6f}"


def _fmt4_opt(val: Decimal | None) -> str | None:
    if val is None:
        return None
    return f"{Decimal(val).quantize(Q4, rounding=ROUND_HALF_UP):.4f}"


def _to_out(sp: SupplierProduct) -> SupplierProductOut:
    return SupplierProductOut(
        id=sp.id,
        company_id=sp.company_id,
        supplier=SupplierProductRefSupplier(
            id=sp.supplier.id,
            code=sp.supplier.code,
            name=sp.supplier.name,
            is_active=sp.supplier.is_active,
        ),
        product=SupplierProductRefProduct(
            id=sp.product.id,
            sku=sp.product.sku,
            name=sp.product.name,
            unit_of_measure=sp.product.unit_of_measure,
            is_active=sp.product.is_active,
        ),
        supplier_sku=sp.supplier_sku,
        supplier_description=sp.supplier_description,
        unit_price=_fmt6(sp.unit_price),
        currency=sp.currency,
        min_order_qty=_fmt4_opt(sp.min_order_qty),
        lead_time_days=sp.lead_time_days,
        is_preferred=sp.is_preferred,
        is_active=sp.is_active,
        notes=sp.notes,
        created_at=sp.created_at,
        updated_at=sp.updated_at,
    )


def _detail_stmt(item_id: uuid.UUID):
    return (
        select(SupplierProduct)
        .options(
            joinedload(SupplierProduct.supplier),
            joinedload(SupplierProduct.product),
        )
        .where(SupplierProduct.id == item_id)
    )


def _clear_existing_preferred(
    db: Session,
    *,
    company_id: uuid.UUID,
    product_id: uuid.UUID,
    exclude_id: uuid.UUID | None = None,
) -> None:
    stmt = (
        update(SupplierProduct)
        .where(
            SupplierProduct.company_id == company_id,
            SupplierProduct.product_id == product_id,
            SupplierProduct.is_preferred.is_(True),
        )
        .values(is_preferred=False, updated_at=_utc_now())
    )
    if exclude_id is not None:
        stmt = stmt.where(SupplierProduct.id != exclude_id)
    db.execute(stmt)


def list_supplier_products(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    supplier_id: uuid.UUID | None = None,
    product_id: uuid.UUID | None = None,
    is_preferred: bool | None = None,
    is_active: bool | None = None,
    search: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> PaginatedSupplierProductsOut:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    base = (
        select(SupplierProduct)
        .join(Supplier, Supplier.id == SupplierProduct.supplier_id)
        .join(Product, Product.id == SupplierProduct.product_id)
    )
    if company_id is not None:
        base = base.where(SupplierProduct.company_id == company_id)
    if supplier_id is not None:
        base = base.where(SupplierProduct.supplier_id == supplier_id)
    if product_id is not None:
        base = base.where(SupplierProduct.product_id == product_id)
    if is_preferred is not None:
        base = base.where(SupplierProduct.is_preferred.is_(is_preferred))
    if is_active is not None:
        base = base.where(SupplierProduct.is_active.is_(is_active))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        base = base.where(
            or_(
                Product.name.ilike(pat),
                Product.sku.ilike(pat),
                Supplier.name.ilike(pat),
                Supplier.code.ilike(pat),
                SupplierProduct.supplier_sku.ilike(pat),
            )
        )

    total = int(db.scalar(select(func.count()).select_from(base.subquery())) or 0)
    total_pages = math.ceil(total / page_size) if total > 0 else 0

    rows = list(
        db.scalars(
            base.options(
                joinedload(SupplierProduct.supplier),
                joinedload(SupplierProduct.product),
            )
            .order_by(
                SupplierProduct.is_preferred.desc(),
                Supplier.name.asc(),
                Product.name.asc(),
            )
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .unique()
        .all()
    )
    return PaginatedSupplierProductsOut(
        items=[_to_out(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_supplier_product_by_id(
    db: Session,
    *,
    item_id: uuid.UUID,
    company_id: uuid.UUID | None,
) -> SupplierProductOut:
    stmt = _detail_stmt(item_id)
    if company_id is not None:
        stmt = stmt.where(SupplierProduct.company_id == company_id)
    sp = db.execute(stmt).unique().scalar_one_or_none()
    if sp is None:
        raise SupplierProductError("Supplier-product association not found.", status_code=404)
    return _to_out(sp)


def lookup_supplier_product(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    supplier_id: uuid.UUID,
    product_id: uuid.UUID,
) -> SupplierProductOut | None:
    stmt = (
        select(SupplierProduct)
        .options(joinedload(SupplierProduct.supplier), joinedload(SupplierProduct.product))
        .where(
            SupplierProduct.supplier_id == supplier_id,
            SupplierProduct.product_id == product_id,
            SupplierProduct.is_active.is_(True),
        )
    )
    if company_id is not None:
        stmt = stmt.where(SupplierProduct.company_id == company_id)
    sp = db.execute(stmt).unique().scalar_one_or_none()
    return _to_out(sp) if sp is not None else None


def create_supplier_product(
    db: Session,
    *,
    company_id: uuid.UUID,
    payload: SupplierProductCreateIn,
    actor: User,
) -> SupplierProductOut:
    supplier = db.execute(
        select(Supplier).where(Supplier.id == payload.supplier_id, Supplier.company_id == company_id)
    ).scalar_one_or_none()
    if supplier is None:
        raise SupplierProductError("Supplier not found in this company.", status_code=404)

    product = db.execute(
        select(Product).where(Product.id == payload.product_id, Product.company_id == company_id)
    ).scalar_one_or_none()
    if product is None:
        raise SupplierProductError("Product not found in this company.", status_code=404)

    if payload.is_preferred and not payload.is_active:
        raise SupplierProductError("An inactive supplier-product relationship cannot be marked preferred.", status_code=422)

    existing = db.execute(
        select(SupplierProduct.id).where(
            SupplierProduct.company_id == company_id,
            SupplierProduct.supplier_id == supplier.id,
            SupplierProduct.product_id == product.id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise SupplierProductError("This supplier is already linked to the selected product.", status_code=409)

    currency = payload.currency or get_effective_company_defaults(db, company_id).base_currency
    now = _utc_now()
    try:
        if payload.is_preferred:
            _clear_existing_preferred(db, company_id=company_id, product_id=product.id)

        sp = SupplierProduct(
            company_id=company_id,
            supplier_id=supplier.id,
            product_id=product.id,
            supplier_sku=payload.supplier_sku,
            supplier_description=payload.supplier_description.strip() if payload.supplier_description else None,
            unit_price=Decimal(payload.unit_price).quantize(Q6, rounding=ROUND_HALF_UP),
            currency=currency,
            min_order_qty=Decimal(payload.min_order_qty).quantize(Q4, rounding=ROUND_HALF_UP) if payload.min_order_qty is not None else None,
            lead_time_days=payload.lead_time_days,
            is_preferred=payload.is_preferred,
            is_active=payload.is_active,
            notes=payload.notes.strip() if payload.notes else None,
            created_by_id=actor.id,
            updated_by_id=actor.id,
            created_at=now,
            updated_at=now,
        )
        db.add(sp)
        db.flush()

        record_audit_event(
            db,
            action="supplier_product.created",
            entity_type="supplier_product",
            entity_id=sp.id,
            entity_label=f"{supplier.code} / {product.sku}",
            actor=actor,
            company_id=company_id,
            changes={
                "after": {
                    "supplier_sku": sp.supplier_sku,
                    "unit_price": _fmt6(sp.unit_price),
                    "currency": sp.currency,
                    "min_order_qty": _fmt4_opt(sp.min_order_qty),
                    "lead_time_days": sp.lead_time_days,
                    "is_preferred": sp.is_preferred,
                    "is_active": sp.is_active,
                }
            },
            metadata={"supplier_id": str(supplier.id), "product_id": str(product.id)},
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise SupplierProductError(
            "Duplicate supplier-product association or supplier SKU conflict.", status_code=409
        ) from exc

    loaded = db.execute(_detail_stmt(sp.id)).unique().scalar_one()
    return _to_out(loaded)


def update_supplier_product(
    db: Session,
    *,
    item_id: uuid.UUID,
    company_id: uuid.UUID | None,
    payload: SupplierProductUpdateIn,
    actor: User,
) -> SupplierProductOut:
    stmt = select(SupplierProduct).where(SupplierProduct.id == item_id)
    if company_id is not None:
        stmt = stmt.where(SupplierProduct.company_id == company_id)
    sp = db.execute(stmt).scalar_one_or_none()
    if sp is None:
        raise SupplierProductError("Supplier-product association not found.", status_code=404)

    before_state = {
        "supplier_sku": sp.supplier_sku,
        "unit_price": _fmt6(sp.unit_price),
        "currency": sp.currency,
        "min_order_qty": _fmt4_opt(sp.min_order_qty),
        "lead_time_days": sp.lead_time_days,
    }
    if "supplier_sku" in payload.model_fields_set:
        sp.supplier_sku = payload.supplier_sku
    if "supplier_description" in payload.model_fields_set:
        sp.supplier_description = payload.supplier_description.strip() if payload.supplier_description else None
    if payload.unit_price is not None:
        sp.unit_price = Decimal(payload.unit_price).quantize(Q6, rounding=ROUND_HALF_UP)
    if payload.currency is not None:
        sp.currency = payload.currency
    if "min_order_qty" in payload.model_fields_set:
        sp.min_order_qty = (
            Decimal(payload.min_order_qty).quantize(Q4, rounding=ROUND_HALF_UP)
            if payload.min_order_qty is not None
            else None
        )
    if "lead_time_days" in payload.model_fields_set:
        sp.lead_time_days = payload.lead_time_days
    if "notes" in payload.model_fields_set:
        sp.notes = payload.notes.strip() if payload.notes else None

    sp.updated_by_id = actor.id
    sp.updated_at = _utc_now()
    after_state = {
        "supplier_sku": sp.supplier_sku,
        "unit_price": _fmt6(sp.unit_price),
        "currency": sp.currency,
        "min_order_qty": _fmt4_opt(sp.min_order_qty),
        "lead_time_days": sp.lead_time_days,
    }

    try:
        db.add(sp)
        record_audit_event(
            db,
            action="supplier_product.updated",
            entity_type="supplier_product",
            entity_id=sp.id,
            actor=actor,
            company_id=sp.company_id,
            changes={"before": before_state, "after": after_state},
            metadata={"supplier_id": str(sp.supplier_id), "product_id": str(sp.product_id)},
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise SupplierProductError("Supplier SKU already exists for this supplier.", status_code=409) from exc

    loaded = db.execute(_detail_stmt(sp.id)).unique().scalar_one()
    return _to_out(loaded)


def set_preferred_supplier_product(
    db: Session,
    *,
    item_id: uuid.UUID,
    company_id: uuid.UUID | None,
    actor: User,
) -> SupplierProductOut:
    stmt = select(SupplierProduct).where(SupplierProduct.id == item_id)
    if company_id is not None:
        stmt = stmt.where(SupplierProduct.company_id == company_id)
    sp = db.execute(stmt).scalar_one_or_none()
    if sp is None:
        raise SupplierProductError("Supplier-product association not found.", status_code=404)
    if not sp.is_active:
        raise SupplierProductError("Cannot mark an inactive supplier-product relationship as preferred.", status_code=409)

    try:
        _clear_existing_preferred(db, company_id=sp.company_id, product_id=sp.product_id, exclude_id=sp.id)
        sp.is_preferred = True
        sp.updated_by_id = actor.id
        sp.updated_at = _utc_now()
        db.add(sp)
        record_audit_event(
            db,
            action="supplier_product.preferred_changed",
            entity_type="supplier_product",
            entity_id=sp.id,
            actor=actor,
            company_id=sp.company_id,
            changes={"after": {"is_preferred": True}},
            metadata={"supplier_id": str(sp.supplier_id), "product_id": str(sp.product_id)},
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise SupplierProductError("Concurrent preferred supplier update conflict. Please retry.", status_code=409) from exc

    loaded = db.execute(_detail_stmt(sp.id)).unique().scalar_one()
    return _to_out(loaded)


def set_supplier_product_status(
    db: Session,
    *,
    item_id: uuid.UUID,
    company_id: uuid.UUID | None,
    is_active: bool,
    actor: User,
) -> SupplierProductOut:
    stmt = select(SupplierProduct).where(SupplierProduct.id == item_id)
    if company_id is not None:
        stmt = stmt.where(SupplierProduct.company_id == company_id)
    sp = db.execute(stmt).scalar_one_or_none()
    if sp is None:
        raise SupplierProductError("Supplier-product association not found.", status_code=404)

    prev_active = sp.is_active
    prev_preferred = sp.is_preferred
    sp.is_active = is_active
    if not is_active:
        sp.is_preferred = False
    sp.updated_by_id = actor.id
    sp.updated_at = _utc_now()
    db.add(sp)

    record_audit_event(
        db,
        action="supplier_product.activated" if is_active else "supplier_product.deactivated",
        entity_type="supplier_product",
        entity_id=sp.id,
        actor=actor,
        company_id=sp.company_id,
        changes={
            "before": {"is_active": prev_active, "is_preferred": prev_preferred},
            "after": {"is_active": sp.is_active, "is_preferred": sp.is_preferred},
        },
        metadata={"supplier_id": str(sp.supplier_id), "product_id": str(sp.product_id)},
        commit=False,
    )
    db.commit()

    loaded = db.execute(_detail_stmt(sp.id)).unique().scalar_one()
    return _to_out(loaded)
