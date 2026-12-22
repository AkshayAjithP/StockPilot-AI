import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Category, User
from app.services.audit_service import record_audit_event
from app.services.auth_service import ConflictError


class CategoryNotFoundError(Exception):
    """Raised when a category does not exist within the acting user's company."""


def list_company_categories(
    db: Session, company_id: uuid.UUID | None = None
) -> list[Category]:
    stmt = select(Category)
    if company_id is not None:
        stmt = stmt.where(Category.company_id == company_id)
    stmt = stmt.order_by(Category.created_at.desc(), Category.code.asc(), Category.id.asc())
    return list(db.execute(stmt).scalars().all())


def list_company_categories_paginated(
    db: Session,
    company_id: uuid.UUID | None = None,
    *,
    search: str | None = None,
    is_active: bool | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Category], int, int]:
    from sqlalchemy import or_
    from app.schemas.pagination import paginate_scalars

    stmt = select(Category)
    if company_id is not None:
        stmt = stmt.where(Category.company_id == company_id)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Category.name.ilike(pattern),
                Category.code.ilike(pattern),
            )
        )
    if is_active is not None:
        stmt = stmt.where(Category.is_active == is_active)

    col_map = {
        "name": Category.name,
        "code": Category.code,
        "created_at": Category.created_at,
    }
    col = col_map.get(sort_by, Category.created_at)
    primary = col.asc() if sort_dir == "asc" else col.desc()
    return paginate_scalars(
        db,
        stmt,
        page=page,
        page_size=page_size,
        order_by_clauses=(primary, Category.code.asc(), Category.id.asc()),
    )


def _get_company_category(
    db: Session, *, company_id: uuid.UUID | None, category_id: uuid.UUID
) -> Category:
    stmt = select(Category).where(Category.id == category_id)
    if company_id is not None:
        stmt = stmt.where(Category.company_id == company_id)
    category = db.execute(stmt).scalar_one_or_none()
    if category is None:
        raise CategoryNotFoundError("Category not found.")
    return category


def create_company_category(
    db: Session,
    *,
    company_id: uuid.UUID,
    name: str,
    code: str,
    description: str | None,
    actor: User | None = None,
) -> Category:
    normalized_code = code.strip().upper()
    existing = db.execute(
        select(Category.id).where(
            Category.company_id == company_id,
            Category.code == normalized_code,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(f"Category code '{normalized_code}' is already in use.")

    category = Category(
        company_id=company_id,
        name=name.strip(),
        code=normalized_code,
        description=description,
        is_active=True,
    )
    db.add(category)
    try:
        db.flush()
        record_audit_event(
            db,
            action="category.created",
            entity_type="category",
            entity_id=category.id,
            entity_label=f"{category.code} - {category.name}",
            actor=actor,
            company_id=category.company_id,
            changes={
                "after": {
                    "code": category.code,
                    "name": category.name,
                    "description": category.description,
                    "is_active": category.is_active,
                }
            },
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Category code '{normalized_code}' is already in use.") from exc

    db.refresh(category)
    return category


def update_company_category(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    category_id: uuid.UUID,
    name: str,
    code: str,
    description: str | None,
    actor: User | None = None,
) -> Category:
    category = _get_company_category(
        db, company_id=company_id, category_id=category_id
    )
    normalized_code = code.strip().upper()

    if category.code != normalized_code:
        existing = db.execute(
            select(Category.id).where(
                Category.company_id == category.company_id,
                Category.code == normalized_code,
                Category.id != category.id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(f"Category code '{normalized_code}' is already in use.")

    before_state = {
        "code": category.code,
        "name": category.name,
        "description": category.description,
    }
    category.name = name.strip()
    category.code = normalized_code
    category.description = description
    after_state = {
        "code": category.code,
        "name": category.name,
        "description": category.description,
    }
    db.add(category)
    try:
        record_audit_event(
            db,
            action="category.updated",
            entity_type="category",
            entity_id=category.id,
            entity_label=f"{category.code} - {category.name}",
            actor=actor,
            company_id=category.company_id,
            changes={"before": before_state, "after": after_state},
            commit=False,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Category code '{normalized_code}' is already in use.") from exc

    db.refresh(category)
    return category


def set_category_active_status(
    db: Session,
    *,
    company_id: uuid.UUID | None,
    category_id: uuid.UUID,
    is_active: bool,
    actor: User | None = None,
) -> Category:
    category = _get_company_category(
        db, company_id=company_id, category_id=category_id
    )
    previous_status = category.is_active
    category.is_active = is_active
    db.add(category)
    record_audit_event(
        db,
        action="category.status_changed",
        entity_type="category",
        entity_id=category.id,
        entity_label=f"{category.code} - {category.name}",
        actor=actor,
        company_id=category.company_id,
        changes={
            "before": {"is_active": previous_status},
            "after": {"is_active": category.is_active},
        },
        commit=False,
    )
    db.commit()
    db.refresh(category)
    return category
