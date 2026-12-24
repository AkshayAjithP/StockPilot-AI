import uuid

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from app.api.routes import (
    advanced_reports,
    ai,
    audit_logs,
    auth,
    categories,
    category_tree,
    companies,
    customers,
    cycle_counts,
    document_reversals,
    documents_pdf,
    goods_issues,
    health,
    imports,
    inventory,
    invitations,
    locations,
    notifications,
    password_reset,
    product_images,
    products,
    purchase_orders,
    reports,
    returns,
    sales_orders,
    search,
    settings as settings_routes,
    stock_adjustment_requests,
    stock_transfers,
    supplier_products,
    suppliers,
    tracking,
    users,
    valuation,
    warehouses,
)
from app.core.config import get_settings
from app.services.audit_service import request_id_var


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        docs_url="/docs" if settings.environment != "production" else None,
        redoc_url="/redoc" if settings.environment != "production" else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "Idempotency-Key", "X-Request-ID"],
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        incoming = (request.headers.get("X-Request-ID") or "").strip()[:64]
        req_id = incoming or uuid.uuid4().hex
        token = request_id_var.set(req_id)
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = req_id
        return response

    @app.exception_handler(OperationalError)
    async def handle_db_operational_error(_request: Request, _exc: OperationalError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "Database service is temporarily unavailable."},
        )

    @app.exception_handler(RuntimeError)
    async def handle_runtime_error(_request: Request, exc: RuntimeError) -> JSONResponse:
        if "DATABASE_URL" in str(exc):
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"detail": "Database is not configured."},
            )
        raise exc

    app.include_router(health.router, prefix=settings.api_v1_prefix)
    app.include_router(auth.router, prefix=settings.api_v1_prefix)
    app.include_router(password_reset.router, prefix=settings.api_v1_prefix)
    app.include_router(invitations.router, prefix=settings.api_v1_prefix)
    app.include_router(users.router, prefix=settings.api_v1_prefix)
    app.include_router(warehouses.router, prefix=settings.api_v1_prefix)
    app.include_router(category_tree.router, prefix=settings.api_v1_prefix)
    app.include_router(categories.router, prefix=settings.api_v1_prefix)
    app.include_router(product_images.router, prefix=settings.api_v1_prefix)
    app.include_router(products.router, prefix=settings.api_v1_prefix)
    app.include_router(stock_adjustment_requests.router, prefix=settings.api_v1_prefix)
    app.include_router(cycle_counts.router, prefix=settings.api_v1_prefix)
    app.include_router(inventory.router, prefix=settings.api_v1_prefix)
    app.include_router(purchase_orders.router, prefix=settings.api_v1_prefix)
    app.include_router(customers.router, prefix=settings.api_v1_prefix)
    app.include_router(sales_orders.router, prefix=settings.api_v1_prefix)
    app.include_router(goods_issues.router, prefix=settings.api_v1_prefix)
    app.include_router(document_reversals.router, prefix=settings.api_v1_prefix)
    app.include_router(stock_transfers.router, prefix=settings.api_v1_prefix)
    app.include_router(advanced_reports.router, prefix=settings.api_v1_prefix)
    app.include_router(reports.router, prefix=settings.api_v1_prefix)
    app.include_router(returns.router, prefix=settings.api_v1_prefix)
    app.include_router(suppliers.router, prefix=settings.api_v1_prefix)
    app.include_router(supplier_products.router, prefix=settings.api_v1_prefix)
    app.include_router(valuation.router, prefix=settings.api_v1_prefix)
    app.include_router(notifications.router, prefix=settings.api_v1_prefix)
    app.include_router(imports.router, prefix=settings.api_v1_prefix)
    app.include_router(documents_pdf.router, prefix=settings.api_v1_prefix)
    app.include_router(search.router, prefix=settings.api_v1_prefix)
    app.include_router(tracking.router, prefix=settings.api_v1_prefix)
    app.include_router(locations.router, prefix=settings.api_v1_prefix)
    app.include_router(companies.router, prefix=settings.api_v1_prefix)
    app.include_router(audit_logs.router, prefix=settings.api_v1_prefix)
    app.include_router(settings_routes.router, prefix=settings.api_v1_prefix)
    app.include_router(ai.router, prefix=settings.api_v1_prefix)

    return app


app = create_app()
