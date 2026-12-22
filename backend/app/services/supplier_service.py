import uuid

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Supplier, User
from app.services.audit_service import record_audit_event
from app.services.auth_service import ConflictError


class SupplierNotFoundError(Exception):
    """Raised when a supplier does not exist within the acting user's company."""


def list_company_suppliers(
    db: Session,
    company_id: uuid.UUID | None = None,
    *,
    search: str | None = None,
    is_active: bool | None = None,
) -> list[Supplier]:
    stmt = select(Supplier)
    if company_id is not None:
        stmt = stmt.where(Supplier.company_id == company_id)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Supplier.name.ilike(pattern),
                Supplier.code.ilike(pattern),
                Supplier.email.ilike(pattern),
                Supplier.phone.ilike(pattern),
            )
        )

    if is_active is not None:
        stmt = stmt.where(Supplier.is_active == is_active)

    stmt = stmt.order_by(Supplier.created_at.desc(), Supplier.code.asc(), Supplier.id.asc())
    return list(db.execute(stmt).scalars().all())


def list_company_suppliers_paginated(
    db: Session,
    company_id: uuid.UUID | None = None,
    *,
    search: str | None = None,
    is_active: bool | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Supplier], int, int]:
    from app.schemas.pagination import paginate_scalars

    stmt = select(Supplier)
    if company_id is not None:
        stmt = stmt.where(Supplier.company_id == company_id)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Supplier.name.ilike(pattern),
                Supplier.code.ilike(pattern),
                Supplier.email.ilike(pattern),
                Supplier.phone.ilike(pattern),
            )
        )
    if is_active is not None:
        stmt = stmt.where(Supplier.is_active == is_active)

    col_map = {
        "name": Supplier.name,
        "code": Supplier.code,
        "created_at": Supplier.created_at,
    }
    col = col_map.get(sort_by, Supplier.created_at)
    primary = col.asc() if sort_dir == "asc" else col.desc()
    return paginate_scalars(
        db,
        stmt,
        page=page,
        page_size=page_size,
        order_by_clauses=(primary, Supplier.code.asc(), Supplier.id.asc()),
    )


def _get_company_supplier(
    db: Session, *, company_id: uuid.UUID | None, supplier_id: uuid.UUID
) -> Supplier:
    stmt = select(Supplier).where(Supplier.id == supplier_id)
    if company_id is not None:
        stmt = stmt.where(Supplier.company_id == company_id)
    supplier = db.execute(stmt).scalar_one_or_none()
    if supplier is None:
        raise SupplierNotFoundError("Supplier not found.")
    return supplier


def create_company_supplier(
    db: Session,
    *,
    company_id: uuid.UUID,
    code: str,
    name: str,
    contact_person: str | None,
    email: str | None,
    phone: str | None,
    alternate_phone: str | None,
    address: str | None,
    city: str | None,
    state: str | None,
    postal_code: str | None,
    country: str | None,
    tax_id: str | None,
    website: str | None,
    notes: str | None,
    is_active: bool,
    actor: User | None = None,
) -> Supplier:
    normalized_code = code.strip().upper()
    existing = db.execute(
        select(Supplier.id).where(
            Supplier.company_id == company_id,
            Supplier.code == normalized_code,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(f"Supplier code '{normalized_code}' is already in use.")

    supplier = Supplier(
        company_id=company_id,
        code=normalized_code,
        name=name.strip(),
        contact_person=contact_person,
        email=email,
        phone=phone,
        alternate_phone=alternate_phone,
        address=address,
        city=city,
        state=state,
        postal_code=postal_code,
        country=country,
        tax_id=tax_id,
        website=website,
        notes=notes,
        is_active=is_active,
    )
    db.add(supplier)
    try:
        db.flush()
        record_audit_event(
            db,
            action="supplier.created",
            entity_type="supplier",
            entity_id=supplier.id,
            entity_label=f"{supplier.code} - {supplier.name}",
            actor=actor,
            company_id=supplier.company_id,
            changes={
                "after": {
                    "code": supplier.code,
                    "name": supplier.name,
                    "contact_person": supplier.contact_person,
                    "email": supplier.email,
                    "phone": supplier.phone,
                    "is_active": supplier.is_active,
                }
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Supplier code '{normalized_code}' is already in use.") from exc

    db.refresh(supplier)
    return supplier


def update_company_supplier(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    supplier_id: uuid.UUID,
    code: str,
    name: str,
    contact_person: str | None,
    email: str | None,
    phone: str | None,
    alternate_phone: str | None,
    address: str | None,
    city: str | None,
    state: str | None,
    postal_code: str | None,
    country: str | None,
    tax_id: str | None,
    website: str | None,
    notes: str | None,
    is_active: bool,
    actor: User | None = None,
) -> Supplier:
    supplier = _get_company_supplier(
        db, company_id=company_id, supplier_id=supplier_id
    )
    normalized_code = code.strip().upper()

    if supplier.code != normalized_code:
        existing = db.execute(
            select(Supplier.id).where(
                Supplier.company_id == supplier.company_id,
                Supplier.code == normalized_code,
                Supplier.id != supplier.id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(f"Supplier code '{normalized_code}' is already in use.")

    before_state = {
        "code": supplier.code,
        "name": supplier.name,
        "contact_person": supplier.contact_person,
        "email": supplier.email,
        "phone": supplier.phone,
        "is_active": supplier.is_active,
    }
    supplier.code = normalized_code
    supplier.name = name.strip()
    supplier.contact_person = contact_person
    supplier.email = email
    supplier.phone = phone
    supplier.alternate_phone = alternate_phone
    supplier.address = address
    supplier.city = city
    supplier.state = state
    supplier.postal_code = postal_code
    supplier.country = country
    supplier.tax_id = tax_id
    supplier.website = website
    supplier.notes = notes
    supplier.is_active = is_active
    after_state = {
        "code": supplier.code,
        "name": supplier.name,
        "contact_person": supplier.contact_person,
        "email": supplier.email,
        "phone": supplier.phone,
        "is_active": supplier.is_active,
    }

    db.add(supplier)
    try:
        record_audit_event(
            db,
            action="supplier.updated",
            entity_type="supplier",
            entity_id=supplier.id,
            entity_label=f"{supplier.code} - {supplier.name}",
            actor=actor,
            company_id=supplier.company_id,
            changes={"before": before_state, "after": after_state},
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Supplier code '{normalized_code}' is already in use.") from exc

    db.refresh(supplier)
    return supplier


def set_supplier_active_status(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    supplier_id: uuid.UUID,
    is_active: bool,
    actor: User | None = None,
) -> Supplier:
    supplier = _get_company_supplier(
        db, company_id=company_id, supplier_id=supplier_id
    )
    previous_status = supplier.is_active
    supplier.is_active = is_active
    db.add(supplier)
    record_audit_event(
        db,
        action="supplier.status_changed",
        entity_type="supplier",
        entity_id=supplier.id,
        entity_label=f"{supplier.code} - {supplier.name}",
        actor=actor,
        company_id=supplier.company_id,
        changes={
            "before": {"is_active": previous_status},
            "after": {"is_active": supplier.is_active},
        },
        commit=False,
    )
    db.commit()
    db.refresh(supplier)
    return supplier
