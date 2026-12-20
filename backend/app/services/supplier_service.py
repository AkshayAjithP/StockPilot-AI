import uuid

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Supplier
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

    stmt = stmt.order_by(Supplier.created_at.desc(), Supplier.code.asc())
    return list(db.execute(stmt).scalars().all())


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

    db.add(supplier)
    try:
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
) -> Supplier:
    supplier = _get_company_supplier(
        db, company_id=company_id, supplier_id=supplier_id
    )
    supplier.is_active = is_active
    db.add(supplier)
    db.commit()
    db.refresh(supplier)
    return supplier
