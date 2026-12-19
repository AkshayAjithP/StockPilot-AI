import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import require_superadmin, require_superadmin_with_csrf
from app.db.session import get_db
from app.schemas.users import CreateUserRequest, ManagedUserOut, UpdateUserStatusRequest
from app.services.auth_service import AuthenticatedSession, ConflictError
from app.services.user_service import (
    SelfActionForbiddenError,
    UserNotFoundError,
    create_company_user,
    list_company_users,
    set_user_active_status,
)

router = APIRouter(prefix="/users", tags=["User Management"])


@router.get("", response_model=list[ManagedUserOut])
def list_users(
    auth_session: AuthenticatedSession = Depends(require_superadmin),
    db: Session = Depends(get_db),
) -> list[ManagedUserOut]:
    users = list_company_users(db, auth_session.user.company_id)
    return [ManagedUserOut.model_validate(u) for u in users]


@router.post("", response_model=ManagedUserOut, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: CreateUserRequest,
    auth_session: AuthenticatedSession = Depends(require_superadmin_with_csrf),
    db: Session = Depends(get_db),
) -> ManagedUserOut:
    try:
        user = create_company_user(
            db,
            company_id=auth_session.user.company_id,
            full_name=payload.full_name,
            email=str(payload.email),
            password=payload.password,
            role=payload.role,
        )
    except ConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return ManagedUserOut.model_validate(user)


@router.patch("/{user_id}/status", response_model=ManagedUserOut)
def update_user_status(
    user_id: uuid.UUID,
    payload: UpdateUserStatusRequest,
    auth_session: AuthenticatedSession = Depends(require_superadmin_with_csrf),
    db: Session = Depends(get_db),
) -> ManagedUserOut:
    try:
        user = set_user_active_status(
            db,
            acting_user=auth_session.user,
            target_user_id=user_id,
            is_active=payload.is_active,
        )
    except SelfActionForbiddenError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except UserNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return ManagedUserOut.model_validate(user)
