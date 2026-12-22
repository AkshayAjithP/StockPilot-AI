import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import (
    require_master_data_admin_with_csrf,
    require_master_data_reader,
    resolve_list_company_id,
    resolve_target_company_id,
)
from app.db.session import get_db
from app.models import Category, Product
from app.services.auth_service import AuthenticatedSession

router = APIRouter(prefix="/categories", tags=["Category Hierarchy (G-19)"])

MAX_CATEGORY_DEPTH = 16


class CategoryTreeNode(BaseModel):
    id: uuid.UUID
    company_id: uuid.UUID
    parent_id: uuid.UUID | None
    code: str
    name: str
    description: str | None
    is_active: bool
    product_count: int
    children: list["CategoryTreeNode"] = []


class MoveCategoryParentRequest(BaseModel):
    parent_id: uuid.UUID | None = None


@router.get("/tree", response_model=list[CategoryTreeNode])
def get_category_tree(
    company_id: uuid.UUID | None = Query(default=None),
    include_inactive: bool = Query(default=True),
    search: str | None = Query(default=None, max_length=200),
    auth: AuthenticatedSession = Depends(require_master_data_reader),
    db: Session = Depends(get_db),
):
    scoped_company = resolve_list_company_id(auth.user, company_id)
    stmt = select(Category)
    if scoped_company is not None:
        stmt = stmt.where(Category.company_id == scoped_company)
    if not include_inactive:
        stmt = stmt.where(Category.is_active.is_(True))
    cats = list(db.scalars(stmt.order_by(Category.name.asc(), Category.code.asc(), Category.id.asc())).all())

    counts_stmt = select(Product.category_id, func.count(Product.id)).group_by(Product.category_id)
    if scoped_company is not None:
        counts_stmt = counts_stmt.where(Product.company_id == scoped_company)
    prod_counts = {row[0]: int(row[1]) for row in db.execute(counts_stmt).all()}

    nodes: dict[uuid.UUID, CategoryTreeNode] = {
        c.id: CategoryTreeNode(
            id=c.id,
            company_id=c.company_id,
            parent_id=c.parent_id,
            code=c.code,
            name=c.name,
            description=c.description,
            is_active=c.is_active,
            product_count=prod_counts.get(c.id, 0),
            children=[],
        )
        for c in cats
    }

    term = search.strip().lower() if search and search.strip() else None
    roots: list[CategoryTreeNode] = []
    for c in cats:
        node = nodes[c.id]
        if c.parent_id and c.parent_id in nodes:
            nodes[c.parent_id].children.append(node)
        else:
            roots.append(node)

    if term:
        def filter_node(n: CategoryTreeNode) -> CategoryTreeNode | None:
            matched_children = [fc for ch in n.children if (fc := filter_node(ch)) is not None]
            if term in n.name.lower() or term in n.code.lower() or matched_children:
                n.children = matched_children
                return n
            return None

        roots = [fr for r in roots if (fr := filter_node(r)) is not None]

    return roots


@router.patch("/{category_id}/parent", response_model=CategoryTreeNode)
def move_category_parent(
    category_id: uuid.UUID,
    payload: MoveCategoryParentRequest,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    scoped_company = resolve_target_company_id(auth.user)
    cat_stmt = select(Category).where(Category.id == category_id)
    if scoped_company is not None:
        cat_stmt = cat_stmt.where(Category.company_id == scoped_company)
    cat = db.execute(cat_stmt).scalar_one_or_none()
    if cat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")

    if payload.parent_id is not None:
        if payload.parent_id == cat.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Category cannot be its own parent.")

        parent = db.execute(
            select(Category).where(Category.id == payload.parent_id, Category.company_id == cat.company_id)
        ).scalar_one_or_none()
        if parent is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parent category not found in this company.")

        # Walk ancestors to detect cycles and enforce max nesting depth
        depth = 1
        cursor = parent
        while cursor.parent_id is not None:
            if cursor.parent_id == cat.id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Circular category hierarchy is not allowed.",
                )
            depth += 1
            if depth >= MAX_CATEGORY_DEPTH:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Category nesting cannot exceed {MAX_CATEGORY_DEPTH} levels.",
                )
            next_cursor = db.get(Category, cursor.parent_id)
            if next_cursor is None:
                break
            cursor = next_cursor

    cat.parent_id = payload.parent_id
    db.add(cat)
    db.commit()
    db.refresh(cat)

    p_count = int(
        db.execute(select(func.count(Product.id)).where(Product.category_id == cat.id)).scalar_one()
    )
    return CategoryTreeNode(
        id=cat.id,
        company_id=cat.company_id,
        parent_id=cat.parent_id,
        code=cat.code,
        name=cat.name,
        description=cat.description,
        is_active=cat.is_active,
        product_count=p_count,
        children=[],
    )


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_category(
    category_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    scoped_company = resolve_target_company_id(auth.user)
    cat_stmt = select(Category).where(Category.id == category_id)
    if scoped_company is not None:
        cat_stmt = cat_stmt.where(Category.company_id == scoped_company)
    cat = db.execute(cat_stmt).scalar_one_or_none()
    if cat is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found.")

    child_count = int(
        db.execute(select(func.count(Category.id)).where(Category.parent_id == cat.id)).scalar_one()
    )
    if child_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete category that still has child categories. Reassign or remove them first.",
        )

    product_count = int(
        db.execute(select(func.count(Product.id)).where(Product.category_id == cat.id)).scalar_one()
    )
    if product_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete category that still has products assigned. Reassign products first.",
        )

    db.delete(cat)
    db.commit()
