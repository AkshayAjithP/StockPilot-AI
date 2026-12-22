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
    stmt = stmt.order_by(Warehouse.created_at.desc(), Warehouse.code.asc(), Warehouse.id.asc())
    return list(db.execute(stmt).scalars().all())


def list_company_warehouses_paginated(
    db: Session,
    company_id: uuid.UUID | None = None,
    *,
    warehouse_ids: list[uuid.UUID] | None = None,
    search: str | None = None,
    is_active: bool | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Warehouse], int, int]:
    from sqlalchemy import or_
    from app.schemas.pagination import paginate_scalars

    if warehouse_ids is not None and len(warehouse_ids) == 0:
        return [], 0, 0
    stmt = select(Warehouse)
    if company_id is not None:
        stmt = stmt.where(Warehouse.company_id == company_id)
    if warehouse_ids is not None:
        stmt = stmt.where(Warehouse.id.in_(warehouse_ids))
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Warehouse.name.ilike(pattern),
                Warehouse.code.ilike(pattern),
                Warehouse.city.ilike(pattern),
            )
        )
    if is_active is not None:
        stmt = stmt.where(Warehouse.is_active == is_active)

    col_map = {
        "name": Warehouse.name,
        "code": Warehouse.code,
        "created_at": Warehouse.created_at,
    }
    col = col_map.get(sort_by, Warehouse.created_at)
    primary = col.asc() if sort_dir == "asc" else col.desc()
    return paginate_scalars(
        db,
        stmt,
        page=page,
        page_size=page_size,
        order_by_clauses=(primary, Warehouse.code.asc(), Warehouse.id.asc()),
    )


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
