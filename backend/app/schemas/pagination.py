import math
from typing import Generic, TypeVar

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

T = TypeVar("T")

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100


class PaginatedResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int


def compute_total_pages(total: int, page_size: int) -> int:
    if total <= 0 or page_size <= 0:
        return 0
    return math.ceil(total / page_size)


def paginate_scalars(
    db: Session,
    stmt: Select,
    *,
    page: int,
    page_size: int,
    order_by_clauses: tuple,
) -> tuple[list, int, int]:
    """Execute SQL COUNT(*) and LIMIT/OFFSET on a filtered SELECT with deterministic ordering.

    Returns (rows, total, total_pages). Caller must apply all RBAC and filter predicates
    to ``stmt`` before calling this helper.
    """
    count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
    total = int(db.execute(count_stmt).scalar_one())
    total_pages = compute_total_pages(total, page_size)
    offset = (page - 1) * page_size
    page_stmt = stmt.order_by(*order_by_clauses).offset(offset).limit(page_size)
    rows = list(db.execute(page_stmt).scalars().all())
    return rows, total, total_pages
