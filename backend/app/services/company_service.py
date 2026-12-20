import secrets
import uuid
from datetime import datetime, timezone

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Company, User, UserSession
from app.services.auth_service import ConflictError


class CompanyNotFoundError(Exception):
    """Raised when a company record does not exist."""


class SelfCompanyDeactivationError(Exception):
    """Raised when a Super Admin attempts to deactivate their own signed-in company."""


def list_companies(
    db: Session,
    *,
    search: str | None = None,
    is_active: bool | None = None,
) -> list[Company]:
    stmt = select(Company)

    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Company.name.ilike(pattern),
                Company.code.ilike(pattern),
                Company.email.ilike(pattern),
                Company.city.ilike(pattern),
            )
        )

    if is_active is not None:
        stmt = stmt.where(Company.is_active == is_active)

    stmt = stmt.order_by(Company.created_at.desc(), Company.code.asc())
    return list(db.execute(stmt).scalars().all())


def get_company_by_id(db: Session, company_id: uuid.UUID) -> Company:
    company = db.execute(select(Company).where(Company.id == company_id)).scalar_one_or_none()
    if company is None:
        raise CompanyNotFoundError("Company not found.")
    return company


def _derive_unique_slug(db: Session, code: str) -> str:
    base_slug = code.strip().lower()[:90]
    existing = db.execute(select(Company.id).where(Company.slug == base_slug)).scalar_one_or_none()
    if existing is None:
        return base_slug
    suffix = secrets.token_hex(3)
    return f"{base_slug}-{suffix}"


def _revoke_company_sessions(db: Session, company_id: uuid.UUID) -> None:
    user_ids = select(User.id).where(User.company_id == company_id)
    db.execute(
        update(UserSession)
        .where(UserSession.user_id.in_(user_ids), UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(timezone.utc))
    )


def create_company(
    db: Session,
    *,
    code: str,
    name: str,
    is_active: bool,
    email: str | None,
    phone: str | None,
    website: str | None,
    tax_id: str | None,
    address: str | None,
    city: str | None,
    state: str | None,
    postal_code: str | None,
    country: str | None,
    description: str | None,
) -> Company:
    normalized_code = code.strip().upper()
    existing = db.execute(
        select(Company.id).where(Company.code == normalized_code)
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(f"Company code '{normalized_code}' is already in use.")

    company = Company(
        code=normalized_code,
        name=name.strip(),
        slug=_derive_unique_slug(db, normalized_code),
        email=email,
        phone=phone,
        website=website,
        tax_id=tax_id,
        address=address,
        city=city,
        state=state,
        postal_code=postal_code,
        country=country,
        description=description,
        is_active=is_active,
    )
    db.add(company)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Company code '{normalized_code}' is already in use.") from exc

    db.refresh(company)
    return company


def update_company(
    db: Session,
    *,
    acting_company_id: uuid.UUID | None,
    company_id: uuid.UUID,
    code: str,
    name: str,
    is_active: bool,
    email: str | None,
    phone: str | None,
    website: str | None,
    tax_id: str | None,
    address: str | None,
    city: str | None,
    state: str | None,
    postal_code: str | None,
    country: str | None,
    description: str | None,
) -> Company:
    if company_id == acting_company_id and not is_active:
        raise SelfCompanyDeactivationError(
            "You cannot deactivate the company you are currently signed in to."
        )

    company = get_company_by_id(db, company_id)
    normalized_code = code.strip().upper()

    if company.code != normalized_code:
        existing = db.execute(
            select(Company.id).where(
                Company.code == normalized_code,
                Company.id != company.id,
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(f"Company code '{normalized_code}' is already in use.")

    company.code = normalized_code
    company.name = name.strip()
    company.email = email
    company.phone = phone
    company.website = website
    company.tax_id = tax_id
    company.address = address
    company.city = city
    company.state = state
    company.postal_code = postal_code
    company.country = country
    company.description = description
    company.is_active = is_active
    db.add(company)

    if not is_active:
        _revoke_company_sessions(db, company.id)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"Company code '{normalized_code}' is already in use.") from exc

    db.refresh(company)
    return company


def set_company_active_status(
    db: Session,
    *,
    acting_company_id: uuid.UUID | None,
    company_id: uuid.UUID,
    is_active: bool,
) -> Company:
    if company_id == acting_company_id and not is_active:
        raise SelfCompanyDeactivationError(
            "You cannot deactivate the company you are currently signed in to."
        )

    company = get_company_by_id(db, company_id)
    company.is_active = is_active
    db.add(company)

    if not is_active:
        _revoke_company_sessions(db, company.id)

    db.commit()
    db.refresh(company)
    return company
