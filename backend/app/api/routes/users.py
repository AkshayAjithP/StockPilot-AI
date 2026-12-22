import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_user_manager, require_user_manager_with_csrf
from app.db.session import get_db
from app.schemas.users import (
    CreateUserRequest,
    ManagedUserOut,
    UpdateUserRequest,
    UpdateUserStatusRequest,
    UserManagementMetadataOut,
)
from app.services.audit_service import record_audit_event_safe
from app.services.auth_service import AuthenticatedSession, ConflictError
from app.services.user_service import (
    ForbiddenActionError,
    SelfActionForbiddenError,
    UserNotFoundError,
    ValidationError,
    create_managed_user,
    get_manageable_user,
    get_user_management_metadata,
    list_manageable_users,
    set_user_active_status,
    update_managed_user,
)

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/metadata", response_model=UserManagementMetadataOut)
def get_metadata_endpoint(
    auth_session: AuthenticatedSession = Depends(require_user_manager),
    db: Session = Depends(get_db),
):
    try:
        return get_user_management_metadata(db, actor=auth_session.user)
    except ForbiddenActionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))


@router.get("", response_model=list[ManagedUserOut])
def list_users_endpoint(
    search: str | None = Query(default=None),
    role: str | None = Query(default=None),
    company_id: uuid.UUID | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    auth_session: AuthenticatedSession = Depends(require_user_manager),
    db: Session = Depends(get_db),
):
    try:
        return list_manageable_users(
            db,
            actor=auth_session.user,
            search=search,
            role=role,
            company_id=company_id,
            is_active=is_active,
        )
    except ForbiddenActionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))


@router.get("/paginated")
def list_users_paginated_endpoint(
    search: str | None = Query(default=None, max_length=200),
    role: str | None = Query(default=None),
    company_id: uuid.UUID | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    sort_by: str = Query(default="created_at"),
    sort_dir: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    auth_session: AuthenticatedSession = Depends(require_user_manager),
    db: Session = Depends(get_db),
):
    from app.schemas.pagination import PaginatedResult
    from app.services.user_service import list_manageable_users_paginated

    try:
        rows, total, total_pages = list_manageable_users_paginated(
            db,
            actor=auth_session.user,
            search=search,
            role=role,
            company_id=company_id,
            is_active=is_active,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            page_size=page_size,
        )
    except ForbiddenActionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    return PaginatedResult[ManagedUserOut](
        items=rows,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get("/{user_id}", response_model=ManagedUserOut)
def get_user_endpoint(
    user_id: uuid.UUID,
    auth_session: AuthenticatedSession = Depends(require_user_manager),
    db: Session = Depends(get_db),
):
    try:
        return get_manageable_user(db, actor=auth_session.user, user_id=user_id)
    except UserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ForbiddenActionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))


@router.post("", response_model=ManagedUserOut, status_code=status.HTTP_201_CREATED)
def create_user_endpoint(
    payload: CreateUserRequest,
    auth_session: AuthenticatedSession = Depends(require_user_manager_with_csrf),
    db: Session = Depends(get_db),
):
    try:
        created = create_managed_user(db, actor=auth_session.user, payload=payload)
        record_audit_event_safe(
            db,
            action="user.created",
            entity_type="user",
            entity_id=created.id,
            entity_label=created.email,
            actor=auth_session.user,
            company_id=created.company_id,
            company_name=created.company.name if created.company else None,
            metadata={"role": created.role},
        )
        return created
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except ForbiddenActionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        )


@router.put("/{user_id}", response_model=ManagedUserOut)
def update_user_endpoint(
    user_id: uuid.UUID,
    payload: UpdateUserRequest,
    auth_session: AuthenticatedSession = Depends(require_user_manager_with_csrf),
    db: Session = Depends(get_db),
):
    try:
        updated = update_managed_user(
            db, actor=auth_session.user, user_id=user_id, payload=payload
        )
        record_audit_event_safe(
            db,
            action="user.updated",
            entity_type="user",
            entity_id=updated.id,
            entity_label=updated.email,
            actor=auth_session.user,
            company_id=updated.company_id,
            company_name=updated.company.name if updated.company else None,
            metadata={"role": updated.role, "is_active": updated.is_active},
        )
        return updated
    except UserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except ConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except (SelfActionForbiddenError, ForbiddenActionError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
        )


@router.patch("/{user_id}/status", response_model=ManagedUserOut)
def update_user_status_endpoint(
    user_id: uuid.UUID,
    payload: UpdateUserStatusRequest,
    auth_session: AuthenticatedSession = Depends(require_user_manager_with_csrf),
    db: Session = Depends(get_db),
):
    try:
        updated = set_user_active_status(
            db,
            actor=auth_session.user,
            user_id=user_id,
            is_active=payload.is_active,
        )
        record_audit_event_safe(
            db,
            action="user.status_changed",
            entity_type="user",
            entity_id=updated.id,
            entity_label=updated.email,
            actor=auth_session.user,
            company_id=updated.company_id,
            company_name=updated.company.name if updated.company else None,
            changes={"is_active": updated.is_active},
        )
        return updated
    except UserNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except (SelfActionForbiddenError, ForbiddenActionError) as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
