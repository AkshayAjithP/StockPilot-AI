import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_superadmin, require_superadmin_with_csrf
from app.db.session import get_db
from app.schemas.companies import (
    CompanyDeletionAuditOut,
    CompanyDeletionResultOut,
    CreateCompanyRequest,
    DeleteCompanyRequest,
    ManagedCompanyOut,
    UpdateCompanyRequest,
    UpdateCompanyStatusRequest,
)
from app.services.audit_service import record_audit_event_safe
from app.services.auth_service import AuthenticatedSession, ConflictError
from app.services.company_service import (
    CompanyDeletionError,
    CompanyDeletionValidationError,
    CompanyNotFoundError,
    SelfCompanyDeactivationError,
    create_company,
    delete_company_with_cascade,
    get_company_by_id,
    list_companies,
    list_company_deletion_audits,
    set_company_active_status,
    update_company,
)

router = APIRouter(prefix="/companies", tags=["Company Management"])


@router.get("", response_model=list[ManagedCompanyOut])
def list_all_companies(
    search: str | None = Query(default=None, max_length=200),
    is_active: bool | None = Query(default=None),
    _auth_session: AuthenticatedSession = Depends(require_superadmin),
    db: Session = Depends(get_db),
) -> list[ManagedCompanyOut]:
    companies = list_companies(db, search=search, is_active=is_active)
    return [ManagedCompanyOut.model_validate(c) for c in companies]


@router.get("/paginated")
def list_all_companies_paginated(
    search: str | None = Query(default=None, max_length=200),
    is_active: bool | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    _auth_session: AuthenticatedSession = Depends(require_superadmin),
    db: Session = Depends(get_db),
):
    from app.schemas.pagination import PaginatedResult
    from app.services.company_service import list_companies_paginated

    rows, total, total_pages = list_companies_paginated(
        db,
        search=search,
        is_active=is_active,
        sort_by=sort_by,
        sort_dir=sort_dir,
        page=page,
        page_size=page_size,
    )
    return PaginatedResult[ManagedCompanyOut](
        items=[ManagedCompanyOut.model_validate(c) for c in rows],
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/deletion-audits", response_model=list[CompanyDeletionAuditOut])
def list_deletion_audits(
    limit: int = Query(default=100, ge=1, le=500),
    _auth_session: AuthenticatedSession = Depends(require_superadmin),
    db: Session = Depends(get_db),
) -> list[CompanyDeletionAuditOut]:
    audits = list_company_deletion_audits(db, limit=limit)
    return [CompanyDeletionAuditOut.model_validate(a) for a in audits]


@router.get("/{company_id}", response_model=ManagedCompanyOut)
def get_company_details(
    company_id: uuid.UUID,
    _auth_session: AuthenticatedSession = Depends(require_superadmin),
    db: Session = Depends(get_db),
) -> ManagedCompanyOut:
    try:
        company = get_company_by_id(db, company_id)
    except CompanyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return ManagedCompanyOut.model_validate(company)


@router.post("", response_model=ManagedCompanyOut, status_code=status.HTTP_201_CREATED)
def create_new_company(
    payload: CreateCompanyRequest,
    auth_session: AuthenticatedSession = Depends(require_superadmin_with_csrf),
    db: Session = Depends(get_db),
) -> ManagedCompanyOut:
    try:
        company = create_company(
            db,
            code=payload.code,
            name=payload.name,
            is_active=payload.is_active,
            email=str(payload.email) if payload.email else None,
            phone=payload.phone,
            website=payload.website,
            tax_id=payload.tax_id,
            address=payload.address,
            city=payload.city,
            state=payload.state,
            postal_code=payload.postal_code,
            country=payload.country,
            description=payload.description,
        )
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    record_audit_event_safe(
        db,
        action="company.created",
        entity_type="company",
        entity_id=company.id,
        entity_label=company.name,
        actor=auth_session.user,
        company_id=company.id,
        company_name=company.name,
        changes={"code": company.code, "name": company.name, "is_active": company.is_active},
    )
    return ManagedCompanyOut.model_validate(company)


@router.put("/{company_id}", response_model=ManagedCompanyOut)
def update_existing_company(
    company_id: uuid.UUID,
    payload: UpdateCompanyRequest,
    auth_session: AuthenticatedSession = Depends(require_superadmin_with_csrf),
    db: Session = Depends(get_db),
) -> ManagedCompanyOut:
    try:
        company = update_company(
            db,
            acting_company_id=auth_session.user.company_id,
            company_id=company_id,
            code=payload.code,
            name=payload.name,
            is_active=payload.is_active,
            email=str(payload.email) if payload.email else None,
            phone=payload.phone,
            website=payload.website,
            tax_id=payload.tax_id,
            address=payload.address,
            city=payload.city,
            state=payload.state,
            postal_code=payload.postal_code,
            country=payload.country,
            description=payload.description,
        )
    except SelfCompanyDeactivationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except CompanyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    record_audit_event_safe(
        db,
        action="company.updated",
        entity_type="company",
        entity_id=company.id,
        entity_label=company.name,
        actor=auth_session.user,
        company_id=company.id,
        company_name=company.name,
        changes={"code": company.code, "name": company.name, "is_active": company.is_active},
    )
    return ManagedCompanyOut.model_validate(company)


@router.patch("/{company_id}/status", response_model=ManagedCompanyOut)
def update_company_status(
    company_id: uuid.UUID,
    payload: UpdateCompanyStatusRequest,
    auth_session: AuthenticatedSession = Depends(require_superadmin_with_csrf),
    db: Session = Depends(get_db),
) -> ManagedCompanyOut:
    try:
        company = set_company_active_status(
            db,
            acting_company_id=auth_session.user.company_id,
            company_id=company_id,
            is_active=payload.is_active,
        )
    except SelfCompanyDeactivationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except CompanyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    record_audit_event_safe(
        db,
        action="company.status_changed",
        entity_type="company",
        entity_id=company.id,
        entity_label=company.name,
        actor=auth_session.user,
        company_id=company.id,
        company_name=company.name,
        changes={"is_active": company.is_active},
    )
    return ManagedCompanyOut.model_validate(company)


@router.delete("/{company_id}", response_model=CompanyDeletionResultOut)
def delete_company(
    company_id: uuid.UUID,
    payload: DeleteCompanyRequest,
    auth_session: AuthenticatedSession = Depends(require_superadmin_with_csrf),
    db: Session = Depends(get_db),
) -> CompanyDeletionResultOut:
    try:
        audit = delete_company_with_cascade(
            db,
            acting_user=auth_session.user,
            company_id=company_id,
            confirmation_name=payload.confirmation_name,
        )
    except CompanyNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except CompanyDeletionValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except CompanyDeletionError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    record_audit_event_safe(
        db,
        action="company.deleted",
        entity_type="company",
        entity_id=audit.deleted_company_id,
        entity_label=audit.deleted_company_name,
        actor=auth_session.user,
        company_id=audit.deleted_company_id,
        company_name=audit.deleted_company_name,
        metadata={
            "deletion_audit_id": str(audit.id),
            "deleted_company_code": audit.deleted_company_code,
            "result": audit.result,
            "deleted_counts": audit.deleted_counts,
        },
    )
    return CompanyDeletionResultOut(
        deleted_company_id=audit.deleted_company_id,
        deleted_company_code=audit.deleted_company_code,
        deleted_company_name=audit.deleted_company_name,
        audit_id=audit.id,
        result=audit.result,
        deleted_counts=audit.deleted_counts,
        created_at=audit.created_at,
    )
