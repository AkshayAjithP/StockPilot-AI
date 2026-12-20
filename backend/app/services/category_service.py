import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Category
from app.services.auth_service import ConflictError


class CategoryNotFoundError(Exception):
    """Raised when a category does not exist within the acting user's company."""


def list_company_categories(
    db: Session, company_id: uuid.UUID | None = None
) -> list[Category]:
    stmt = select(Category)
    if company_id is not None:
        stmt = stmt.where(Category.company_id == company_id)
    stmt = stmt.order_by(Category.created_at.desc(), Category.code.asc())
    return list(db.execute(stmt).scalars().all())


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

    category.name = name.strip()
    category.code = normalized_code
    category.description = description
    db.add(category)
    try:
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
) -> Category:
    category = _get_company_category(
        db, company_id=company_id, category_id=category_id
    )
    category.is_active = is_active
    db.add(category)
    db.commit()
    db.refresh(category)
    return category
