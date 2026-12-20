import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Warehouse
from app.services.auth_service import ConflictError


class WarehouseNotFoundError(Exception):
    """Raised when a warehouse does not exist within the acting user's company."""


def list_company_warehouses(
    db: Session,
    company_id: uuid.UUID | None = None,
    *,
    warehouse_ids: list[uuid.UUID] | None = None,
) -> list[Warehouse]:
    if warehouse_ids is not None and len(warehouse_ids) == 0:
        return []
    stmt = select(Warehouse)
    if company_id is not None:
        stmt = stmt.where(Warehouse.company_id == company_id)
    if warehouse_ids is not None:
        stmt = stmt.where(Warehouse.id.in_(warehouse_ids))
    stmt = stmt.order_by(Warehouse.created_at.desc(), Warehouse.code.asc())
    return list(db.execute(stmt).scalars().all())


def get_warehouse_for_actor(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID,
    warehouse_ids: list[uuid.UUID] | None = None,
) -> Warehouse:
    if warehouse_ids is not None and warehouse_id not in set(warehouse_ids):
        raise WarehouseNotFoundError("Warehouse not found.")
    return _get_company_warehouse(
        db, company_id=company_id, warehouse_id=warehouse_id
    )


def _get_company_warehouse(
    db: Session, *, company_id: uuid.UUID | None, warehouse_id: uuid.UUID
) -> Warehouse:
    stmt = select(Warehouse).where(Warehouse.id == warehouse_id)
    if company_id is not None:
        stmt = stmt.where(Warehouse.company_id == company_id)
    warehouse = db.execute(stmt).scalar_one_or_none()
    if warehouse is None:
        raise WarehouseNotFoundError("Warehouse not found.")
    return warehouse


def create_company_warehouse(
    db: Session,
    *,
    company_id: uuid.UUID,
    name: str,
    code: str,
    address: str | None,
    description: str | None,
) -> Warehouse:
    normalized_code = code.strip().upper()
    existing = db.execute(
        select(Warehouse.id).where(
            Warehouse.company_id == company_id,
            Warehouse.code == normalized_code,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(f"Warehouse code '{normalized_code}' is already in use.")

    warehouse = Warehouse(
        company_id=company_id,
        name=name.strip(),
        code=normalized_code,
        address=address,
        description=description,
        is_active=True,
    )
    db.add(warehouse)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Warehouse code '{normalized_code}' is already in use.") from exc

    db.refresh(warehouse)
    return warehouse


def update_company_warehouse(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID,
    name: str,
    code: str,
    address: str | None,
    description: str | None,
) -> Warehouse:
    warehouse = _get_company_warehouse(
        db, company_id=company_id, warehouse_id=warehouse_id
    )
    normalized_code = code.strip().upper()

    if warehouse.code != normalized_code:
        existing = db.execute(
            select(Warehouse.id).where(
                Warehouse.company_id == warehouse.company_id,
                Warehouse.code == normalized_code,
                Warehouse.id != warehouse.id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(f"Warehouse code '{normalized_code}' is already in use.")

    warehouse.name = name.strip()
    warehouse.code = normalized_code
    warehouse.address = address
    warehouse.description = description
    db.add(warehouse)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Warehouse code '{normalized_code}' is already in use.") from exc

    db.refresh(warehouse)
    return warehouse


def set_warehouse_active_status(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    warehouse_id: uuid.UUID,
    is_active: bool,
) -> Warehouse:
    warehouse = _get_company_warehouse(
        db, company_id=company_id, warehouse_id=warehouse_id
    )
    warehouse.is_active = is_active
    db.add(warehouse)
    db.commit()
    db.refresh(warehouse)
    return warehouse
