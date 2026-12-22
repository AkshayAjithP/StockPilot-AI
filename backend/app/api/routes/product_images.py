import uuid
from datetime import datetime, timezone

from email import policy
from email.parser import BytesParser

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    require_master_data_admin_with_csrf,
    require_master_data_reader,
    resolve_target_company_id,
)
from app.core.config import get_settings
from app.db.session import get_db
from app.models import Product
from app.services.auth_service import AuthenticatedSession
from app.services.image_storage_service import (
    ImageValidationError,
    delete_product_image,
    read_product_image,
    save_product_image,
)

router = APIRouter(prefix="/products", tags=["Product Images (G-24)"])


def _get_scoped_product(db: Session, product_id: uuid.UUID, actor) -> Product:
    stmt = select(Product).where(Product.id == product_id)
    cid = resolve_target_company_id(actor)
    if cid is not None:
        stmt = stmt.where(Product.company_id == cid)
    prod = db.execute(stmt).scalar_one_or_none()
    if prod is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    return prod


def _extract_upload_bytes(content_type: str, body: bytes) -> bytes:
    """Extract file bytes from either multipart/form-data (stdlib) or a raw image body."""
    if "multipart/form-data" in content_type.lower():
        raw_msg = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("latin-1") + body
        msg = BytesParser(policy=policy.default).parsebytes(raw_msg)
        for part in msg.iter_parts():
            if part.get_filename() or part.get_param("name", header="content-disposition") == "file":
                payload = part.get_payload(decode=True)
                if isinstance(payload, bytes):
                    return payload
        raise ImageValidationError("No file field found in multipart upload.")
    return body


@router.post("/{product_id}/image")
async def upload_product_image(
    product_id: uuid.UUID,
    request: Request,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    if get_settings().environment == "production":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Product image uploads are disabled in production until persistent object storage is configured.",
        )
    prod = _get_scoped_product(db, product_id, auth.user)
    body = await request.body()
    try:
        raw = _extract_upload_bytes(request.headers.get("content-type", ""), body)
        storage_key, content_type, size_bytes = save_product_image(prod.company_id, raw)
    except ImageValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    old_key = prod.image_storage_key
    prod.image_storage_key = storage_key
    prod.image_content_type = content_type
    prod.image_size_bytes = size_bytes
    prod.image_updated_at = datetime.now(timezone.utc)
    db.add(prod)
    db.commit()
    delete_product_image(old_key)

    return {
        "product_id": str(prod.id),
        "content_type": content_type,
        "size_bytes": size_bytes,
        "image_url": f"/api/v1/products/{prod.id}/image",
    }


@router.get("/{product_id}/image")
def get_product_image(
    product_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(require_master_data_reader),
    db: Session = Depends(get_db),
):
    prod = _get_scoped_product(db, product_id, auth.user)
    if not prod.image_storage_key:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product has no image.")
    data = read_product_image(prod.image_storage_key)
    if data is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product image file not found.")
    return Response(
        content=data,
        media_type=prod.image_content_type or "application/octet-stream",
        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{product_id}/image", status_code=status.HTTP_204_NO_CONTENT)
def remove_product_image(
    product_id: uuid.UUID,
    auth: AuthenticatedSession = Depends(require_master_data_admin_with_csrf),
    db: Session = Depends(get_db),
):
    prod = _get_scoped_product(db, product_id, auth.user)
    old_key = prod.image_storage_key
    prod.image_storage_key = None
    prod.image_content_type = None
    prod.image_size_bytes = None
    prod.image_updated_at = None
    db.add(prod)
    db.commit()
    delete_product_image(old_key)
