import uuid

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.security import hash_password
from app.models import Company, User, UserRole, UserWarehouseAssignment, Warehouse
from app.schemas.users import (
    CompanySummaryOut,
    CreateUserRequest,
    ManagedUserOut,
    UpdateUserRequest,
    UserManagementMetadataOut,
    WarehouseSummaryOut,
)
from app.services.auth_service import ConflictError, revoke_all_user_sessions


class UserNotFoundError(Exception):
    pass


class SelfActionForbiddenError(Exception):
    pass


class ForbiddenActionError(Exception):
    pass


class ValidationError(Exception):
    pass


def _user_query_options():
    return (
        selectinload(User.company),
        selectinload(User.warehouse_assignments).selectinload(
            UserWarehouseAssignment.warehouse
        ),
    )


def _to_managed_user_out(user: User) -> ManagedUserOut:
    warehouses = [
        WarehouseSummaryOut.model_validate(assignment.warehouse)
        for assignment in user.warehouse_assignments
        if assignment.warehouse is not None
    ]
    warehouses.sort(key=lambda w: w.name.lower())
    return ManagedUserOut(
        id=user.id,
        company_id=user.company_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        company=CompanySummaryOut.model_validate(user.company) if user.company else None,
        assigned_warehouse_ids=[w.id for w in warehouses],
        assigned_warehouses=warehouses,
    )


def _get_user_with_relations(db: Session, user_id: uuid.UUID) -> User | None:
    return db.scalar(
        select(User).options(*_user_query_options()).where(User.id == user_id)
    )


def _assert_actor_can_manage_target(actor: User, target: User) -> None:
    if actor.role == UserRole.SUPERADMIN.value:
        return

    if target.company_id != actor.company_id:
        raise UserNotFoundError("User not found.")

    if actor.role == UserRole.COMPANY_ADMIN.value:
        if target.role in {UserRole.SUPERADMIN.value, UserRole.COMPANY_ADMIN.value}:
            raise ForbiddenActionError(
                "Company Admins cannot modify Super Admin or Company Admin accounts."
            )
        return

    if actor.role == UserRole.WAREHOUSE_MANAGER.value:
        if target.role != UserRole.WAREHOUSE_STAFF.value:
            raise ForbiddenActionError(
                "Warehouse Managers can only manage Warehouse Staff accounts."
            )
        actor_wh_ids = set(actor.assigned_warehouse_ids)
        target_wh_ids = set(target.assigned_warehouse_ids)
        if not actor_wh_ids or not (target_wh_ids & actor_wh_ids):
            raise ForbiddenActionError(
                "You can only manage Warehouse Staff assigned to your warehouses."
            )
        return

    raise ForbiddenActionError("You do not have permission to manage users.")


def _assert_actor_can_assign_role(actor: User, role: UserRole) -> None:
    if actor.role == UserRole.SUPERADMIN.value:
        return

    if actor.role == UserRole.COMPANY_ADMIN.value:
        if role not in {UserRole.WAREHOUSE_MANAGER, UserRole.WAREHOUSE_STAFF}:
            raise ForbiddenActionError(
                "Company Admins can only assign Warehouse Manager or Warehouse Staff roles."
            )
        return

    if actor.role == UserRole.WAREHOUSE_MANAGER.value:
        if role != UserRole.WAREHOUSE_STAFF:
            raise ForbiddenActionError(
                "Warehouse Managers can only create or manage Warehouse Staff."
            )
        return

    raise ForbiddenActionError("You do not have permission to manage users.")


def _validate_and_load_warehouses(
    db: Session,
    *,
    actor: User,
    role: UserRole,
    company_id: uuid.UUID | None,
    warehouse_ids: list[uuid.UUID],
    existing_warehouse_ids: set[uuid.UUID] | None = None,
) -> list[Warehouse]:
    if role in {UserRole.SUPERADMIN, UserRole.COMPANY_ADMIN}:
        if warehouse_ids:
            raise ValidationError(
                "Super Admins and Company Admins do not use individual warehouse assignments."
            )
        return []

    if role == UserRole.WAREHOUSE_MANAGER and len(warehouse_ids) < 1:
        raise ValidationError(
            "Warehouse Managers must be assigned to at least one warehouse."
        )

    if role == UserRole.WAREHOUSE_STAFF and len(warehouse_ids) != 1:
        raise ValidationError(
            "Warehouse Staff must be assigned to exactly one warehouse."
        )

    warehouses = list(
        db.scalars(select(Warehouse).where(Warehouse.id.in_(warehouse_ids))).all()
    )
    wh_by_id = {w.id: w for w in warehouses}
    if len(wh_by_id) != len(warehouse_ids):
        raise ValidationError("One or more selected warehouses were not found.")

    preserved_ids = existing_warehouse_ids or set()
    actor_wh_ids = set(actor.assigned_warehouse_ids)

    for wid in warehouse_ids:
        wh = wh_by_id[wid]
        if wh.company_id != company_id:
            raise ValidationError(
                "Cannot assign warehouses belonging to another company."
            )
        if not wh.is_active and wid not in preserved_ids:
            raise ValidationError(
                f"Warehouse '{wh.name}' is deactivated and cannot receive new assignments."
            )
        if actor.role == UserRole.WAREHOUSE_MANAGER.value and wid not in actor_wh_ids:
            raise ForbiddenActionError(
                "Warehouse Managers can only assign staff to their own assigned warehouses."
            )

    return [wh_by_id[wid] for wid in warehouse_ids]


def get_user_management_metadata(
    db: Session, *, actor: User
) -> UserManagementMetadataOut:
    if actor.role == UserRole.SUPERADMIN.value:
        creatable_roles = [
            UserRole.SUPERADMIN,
            UserRole.COMPANY_ADMIN,
            UserRole.WAREHOUSE_MANAGER,
            UserRole.WAREHOUSE_STAFF,
        ]
        companies = list(db.scalars(select(Company).order_by(Company.name.asc())).all())
        warehouses = list(
            db.scalars(select(Warehouse).order_by(Warehouse.name.asc())).all()
        )
    elif actor.role == UserRole.COMPANY_ADMIN.value:
        creatable_roles = [UserRole.WAREHOUSE_MANAGER, UserRole.WAREHOUSE_STAFF]
        companies = list(
            db.scalars(select(Company).where(Company.id == actor.company_id)).all()
        )
        warehouses = list(
            db.scalars(
                select(Warehouse)
                .where(Warehouse.company_id == actor.company_id)
                .order_by(Warehouse.name.asc())
            ).all()
        )
    elif actor.role == UserRole.WAREHOUSE_MANAGER.value:
        creatable_roles = [UserRole.WAREHOUSE_STAFF]
        companies = list(
            db.scalars(select(Company).where(Company.id == actor.company_id)).all()
        )
        actor_wh_ids = actor.assigned_warehouse_ids
        if actor_wh_ids:
            warehouses = list(
                db.scalars(
                    select(Warehouse)
                    .where(
                        Warehouse.company_id == actor.company_id,
                        Warehouse.id.in_(actor_wh_ids),
                    )
                    .order_by(Warehouse.name.asc())
                ).all()
            )
        else:
            warehouses = []
    else:
        raise ForbiddenActionError("You do not have permission to manage users.")

    return UserManagementMetadataOut(
        creatable_roles=creatable_roles,
        companies=[CompanySummaryOut.model_validate(c) for c in companies],
        warehouses=[WarehouseSummaryOut.model_validate(w) for w in warehouses],
    )


def list_manageable_users(
    db: Session,
    *,
    actor: User,
    search: str | None = None,
    role: str | None = None,
    company_id: uuid.UUID | None = None,
    is_active: bool | None = None,
) -> list[ManagedUserOut]:
    stmt = select(User).options(*_user_query_options())

    if actor.role == UserRole.SUPERADMIN.value:
        if company_id is not None:
            stmt = stmt.where(User.company_id == company_id)
    elif actor.role == UserRole.COMPANY_ADMIN.value:
        if company_id is not None and company_id != actor.company_id:
            return []
        stmt = stmt.where(User.company_id == actor.company_id)
    elif actor.role == UserRole.WAREHOUSE_MANAGER.value:
        if company_id is not None and company_id != actor.company_id:
            return []
        actor_wh_ids = actor.assigned_warehouse_ids
        if not actor_wh_ids:
            return []
        stmt = stmt.where(
            User.company_id == actor.company_id,
            User.role == UserRole.WAREHOUSE_STAFF.value,
            User.warehouse_assignments.any(
                UserWarehouseAssignment.warehouse_id.in_(actor_wh_ids)
            ),
        )
    else:
        raise ForbiddenActionError("You do not have permission to manage users.")

    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(term), User.email.ilike(term)))

    if role and role.strip():
        stmt = stmt.where(User.role == role.strip())

    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))

    users = list(db.scalars(stmt.order_by(User.created_at.desc(), User.id.asc())).all())
    return [_to_managed_user_out(u) for u in users]


def list_manageable_users_paginated(
    db: Session,
    *,
    actor: User,
    search: str | None = None,
    role: str | None = None,
    company_id: uuid.UUID | None = None,
    is_active: bool | None = None,
    sort_by: str = "created_at",
    sort_dir: str = "desc",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[ManagedUserOut], int, int]:
    from app.schemas.pagination import paginate_scalars

    stmt = select(User).options(*_user_query_options())

    if actor.role == UserRole.SUPERADMIN.value:
        if company_id is not None:
            stmt = stmt.where(User.company_id == company_id)
    elif actor.role == UserRole.COMPANY_ADMIN.value:
        if company_id is not None and company_id != actor.company_id:
            return [], 0, 0
        stmt = stmt.where(User.company_id == actor.company_id)
    elif actor.role == UserRole.WAREHOUSE_MANAGER.value:
        if company_id is not None and company_id != actor.company_id:
            return [], 0, 0
        actor_wh_ids = actor.assigned_warehouse_ids
        if not actor_wh_ids:
            return [], 0, 0
        stmt = stmt.where(
            User.company_id == actor.company_id,
            User.role == UserRole.WAREHOUSE_STAFF.value,
            User.warehouse_assignments.any(
                UserWarehouseAssignment.warehouse_id.in_(actor_wh_ids)
            ),
        )
    else:
        raise ForbiddenActionError("You do not have permission to manage users.")

    if search and search.strip():
        term = f"%{search.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(term), User.email.ilike(term)))

    if role and role.strip():
        stmt = stmt.where(User.role == role.strip())

    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))

    col_map = {
        "full_name": User.full_name,
        "email": User.email,
        "role": User.role,
        "created_at": User.created_at,
    }
    col = col_map.get(sort_by, User.created_at)
    primary = col.asc() if sort_dir == "asc" else col.desc()
    rows, total, total_pages = paginate_scalars(
        db,
        stmt,
        page=page,
        page_size=page_size,
        order_by_clauses=(primary, User.id.asc()),
    )
    return [_to_managed_user_out(u) for u in rows], total, total_pages


def get_manageable_user(
    db: Session, *, actor: User, user_id: uuid.UUID
) -> ManagedUserOut:
    target = _get_user_with_relations(db, user_id)
    if target is None:
        raise UserNotFoundError("User not found.")
    _assert_actor_can_manage_target(actor, target)
    return _to_managed_user_out(target)


def create_managed_user(
    db: Session, *, actor: User, payload: CreateUserRequest
) -> ManagedUserOut:
    _assert_actor_can_assign_role(actor, payload.role)

    if payload.role == UserRole.SUPERADMIN:
        if payload.company_id is not None:
            raise ValidationError("Super Admin accounts do not belong to any company.")
        target_company_id: uuid.UUID | None = None
    elif actor.role == UserRole.SUPERADMIN.value:
        if payload.company_id is None:
            raise ValidationError("Company is required for this role.")
        target_company_id = payload.company_id
    else:
        assert actor.company_id is not None
        if payload.company_id is not None and payload.company_id != actor.company_id:
            raise ForbiddenActionError("Cannot create users for another company.")
        target_company_id = actor.company_id

    if target_company_id is not None:
        company = db.scalar(select(Company).where(Company.id == target_company_id))
        if company is None:
            raise ValidationError("Selected company was not found.")
        if not company.is_active:
            raise ValidationError(
                "Cannot create users for a deactivated company."
            )

    _validate_and_load_warehouses(
        db,
        actor=actor,
        role=payload.role,
        company_id=target_company_id,
        warehouse_ids=payload.warehouse_ids,
    )

    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise ConflictError("A user with this email already exists.")

    user = User(
        company_id=target_company_id,
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role.value,
        is_active=payload.is_active,
    )
    db.add(user)
    try:
        db.flush()
        for wid in payload.warehouse_ids:
            db.add(UserWarehouseAssignment(user_id=user.id, warehouse_id=wid))
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("A user with this email already exists.")

    created = _get_user_with_relations(db, user.id)
    assert created is not None
    return _to_managed_user_out(created)


def update_managed_user(
    db: Session,
    *,
    actor: User,
    user_id: uuid.UUID,
    payload: UpdateUserRequest,
) -> ManagedUserOut:
    target = _get_user_with_relations(db, user_id)
    if target is None:
        raise UserNotFoundError("User not found.")

    _assert_actor_can_manage_target(actor, target)
    _assert_actor_can_assign_role(actor, payload.role)

    if target.id == actor.id:
        if not payload.is_active:
            raise SelfActionForbiddenError("You cannot deactivate your own account.")
        if payload.role.value != target.role:
            raise SelfActionForbiddenError("You cannot change your own role.")

    if payload.role == UserRole.SUPERADMIN:
        if payload.company_id is not None:
            raise ValidationError("Super Admin accounts do not belong to any company.")
        target_company_id: uuid.UUID | None = None
    elif actor.role == UserRole.SUPERADMIN.value:
        target_company_id = payload.company_id or target.company_id
        if target_company_id is None:
            raise ValidationError("Company is required for this role.")
    else:
        assert actor.company_id is not None
        if payload.company_id is not None and payload.company_id != actor.company_id:
            raise ForbiddenActionError("Cannot move users to another company.")
        target_company_id = actor.company_id

    if target_company_id is not None:
        company = db.scalar(select(Company).where(Company.id == target_company_id))
        if company is None:
            raise ValidationError("Selected company was not found.")
        if not company.is_active and target_company_id != target.company_id:
            raise ValidationError("Cannot assign users to a deactivated company.")

    company_changed = target_company_id != target.company_id
    preserved_wh_ids = (
        set() if company_changed else set(target.assigned_warehouse_ids)
    )
    _validate_and_load_warehouses(
        db,
        actor=actor,
        role=payload.role,
        company_id=target_company_id,
        warehouse_ids=payload.warehouse_ids,
        existing_warehouse_ids=preserved_wh_ids,
    )

    if payload.email != target.email:
        duplicate = db.scalar(
            select(User).where(User.email == payload.email, User.id != target.id)
        )
        if duplicate is not None:
            raise ConflictError("A user with this email already exists.")

    target.full_name = payload.full_name
    target.email = payload.email
    target.role = payload.role.value
    target.company_id = target_company_id
    target.is_active = payload.is_active

    # Replace warehouse assignments cleanly
    db.query(UserWarehouseAssignment).filter(
        UserWarehouseAssignment.user_id == target.id
    ).delete(synchronize_session=False)
    for wid in payload.warehouse_ids:
        db.add(UserWarehouseAssignment(user_id=target.id, warehouse_id=wid))

    if not payload.is_active:
        revoke_all_user_sessions(db, target.id, commit=False)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("A user with this email already exists.")

    db.expire(target)
    updated = _get_user_with_relations(db, target.id)
    assert updated is not None
    return _to_managed_user_out(updated)


def set_user_active_status(
    db: Session,
    *,
    actor: User,
    user_id: uuid.UUID,
    is_active: bool,
) -> ManagedUserOut:
    target = _get_user_with_relations(db, user_id)
    if target is None:
        raise UserNotFoundError("User not found.")

    if target.id == actor.id and not is_active:
        raise SelfActionForbiddenError("You cannot deactivate your own account.")

    _assert_actor_can_manage_target(actor, target)

    target.is_active = is_active
    if not is_active:
        revoke_all_user_sessions(db, target.id, commit=False)

    db.commit()
    updated = _get_user_with_relations(db, target.id)
    assert updated is not None
    return _to_managed_user_out(updated)
