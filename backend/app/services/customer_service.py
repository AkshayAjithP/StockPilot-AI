import uuid
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Customer, User
from app.schemas.customers import CustomerCreateIn, CustomerUpdateIn
from app.services.audit_service import record_audit_event


class CustomerError(Exception):
    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class CustomerNotFoundError(CustomerError):
    def __init__(self, message: str = "Customer not found.") -> None:
        super().__init__(message, status_code=404)


class CustomerConflictError(CustomerError):
    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=409)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def list_customers(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    search: str | None = None,
    is_active: bool | None = None,
) -> list[Customer]:
    stmt = select(Customer)
    if company_id is not None:
        stmt = stmt.where(Customer.company_id == company_id)
    if is_active is not None:
        stmt = stmt.where(Customer.is_active == is_active)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.name.ilike(pat),
                Customer.code.ilike(pat),
                Customer.email.ilike(pat),
                Customer.phone.ilike(pat),
            )
        )
    return list(db.scalars(stmt.order_by(Customer.name.asc(), Customer.code.asc(), Customer.id.asc())).all())


def list_customers_paginated(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    search: str | None = None,
    is_active: bool | None = None,
    sort_by: str = "name",
    sort_dir: str = "asc",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Customer], int, int]:
    from app.schemas.pagination import paginate_scalars

    stmt = select(Customer)
    if company_id is not None:
        stmt = stmt.where(Customer.company_id == company_id)
    if is_active is not None:
        stmt = stmt.where(Customer.is_active == is_active)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Customer.name.ilike(pat),
                Customer.code.ilike(pat),
                Customer.email.ilike(pat),
                Customer.phone.ilike(pat),
            )
        )

    col_map = {
        "name": Customer.name,
        "code": Customer.code,
        "created_at": Customer.created_at,
    }
    col = col_map.get(sort_by, Customer.name)
    primary = col.asc() if sort_dir == "asc" else col.desc()
    return paginate_scalars(
        db,
        stmt,
        page=page,
        page_size=page_size,
        order_by_clauses=(primary, Customer.code.asc(), Customer.id.asc()),
    )


def get_customer_for_actor(
    db: Session,
    *,
    customer_id: uuid.UUID,
    company_id: uuid.UUID | None,
) -> Customer:
    stmt = select(Customer).where(Customer.id == customer_id)
    if company_id is not None:
        stmt = stmt.where(Customer.company_id == company_id)
    customer = db.scalar(stmt)
    if customer is None:
        raise CustomerNotFoundError("Customer not found.")
    return customer


def create_customer(
    db: Session,
    *,
    company_id: uuid.UUID,
    payload: CustomerCreateIn,
    actor: User | None = None,
) -> Customer:
    existing = db.scalar(
        select(Customer).where(Customer.company_id == company_id, Customer.code == payload.code)
    )
    if existing is not None:
        raise CustomerConflictError(f"Customer code '{payload.code}' already exists in this company.")

    now = _utc_now()
    customer = Customer(
        company_id=company_id,
        code=payload.code,
        name=payload.name,
        contact_person=payload.contact_person,
        email=payload.email,
        phone=payload.phone,
        billing_address=payload.billing_address,
        shipping_address=payload.shipping_address,
        tax_id=payload.tax_id,
        notes=payload.notes,
        is_active=payload.is_active,
        created_at=now,
        updated_at=now,
    )
    try:
        db.add(customer)
        db.flush()
        record_audit_event(
            db,
            action="customer.created",
            entity_type="customer",
            entity_id=customer.id,
            entity_label=f"{customer.code} - {customer.name}",
            actor=actor,
            company_id=customer.company_id,
            changes={
                "after": {
                    "code": customer.code,
                    "name": customer.name,
                    "contact_person": customer.contact_person,
                    "email": customer.email,
                    "phone": customer.phone,
                    "is_active": customer.is_active,
                }
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise CustomerConflictError(f"Customer code '{payload.code}' already exists in this company.") from exc
    db.refresh(customer)
    return customer


def update_customer(
    db: Session,
    *,
    customer_id: uuid.UUID,
    company_id: uuid.UUID | None,
    payload: CustomerUpdateIn,
    actor: User | None = None,
) -> Customer:
    customer = get_customer_for_actor(db, customer_id=customer_id, company_id=company_id)
    before_state = {
        "code": customer.code,
        "name": customer.name,
        "contact_person": customer.contact_person,
        "email": customer.email,
        "phone": customer.phone,
    }

    if payload.code is not None and payload.code != customer.code:
        dup = db.scalar(
            select(Customer).where(
                Customer.company_id == customer.company_id,
                Customer.code == payload.code,
                Customer.id != customer.id,
            )
        )
        if dup is not None:
            raise CustomerConflictError(f"Customer code '{payload.code}' already exists in this company.")
        customer.code = payload.code

    if payload.name is not None:
        customer.name = payload.name
    for field in ("contact_person", "email", "phone", "billing_address", "shipping_address", "tax_id", "notes"):
        if field in payload.model_fields_set:
            val = getattr(payload, field)
            setattr(customer, field, val.strip() if isinstance(val, str) and val.strip() else None)

    customer.updated_at = _utc_now()
    after_state = {
        "code": customer.code,
        "name": customer.name,
        "contact_person": customer.contact_person,
        "email": customer.email,
        "phone": customer.phone,
    }
    try:
        record_audit_event(
            db,
            action="customer.updated",
            entity_type="customer",
            entity_id=customer.id,
            entity_label=f"{customer.code} - {customer.name}",
            actor=actor,
            company_id=customer.company_id,
            changes={"before": before_state, "after": after_state},
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise CustomerConflictError("Customer code conflict.") from exc
    db.refresh(customer)
    return customer


def update_customer_status(
    db: Session,
    *,
    customer_id: uuid.UUID,
    company_id: uuid.UUID | None,
    is_active: bool,
    actor: User | None = None,
) -> Customer:
    customer = get_customer_for_actor(db, customer_id=customer_id, company_id=company_id)
    previous_status = customer.is_active
    customer.is_active = is_active
    customer.updated_at = _utc_now()
    record_audit_event(
        db,
        action="customer.status_changed",
        entity_type="customer",
        entity_id=customer.id,
        entity_label=f"{customer.code} - {customer.name}",
        actor=actor,
        company_id=customer.company_id,
        changes={
            "before": {"is_active": previous_status},
            "after": {"is_active": customer.is_active},
        },
        commit=False,
    )
    db.commit()
    db.refresh(customer)
    return customer
