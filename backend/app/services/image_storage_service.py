"""G-24 — Pluggable product image storage with strict magic-byte validation.

Security guarantees:
- Validates actual binary image signatures (PNG, JPEG, WebP); never trusts client MIME alone.
- Rejects SVGs, HTML, executables, and oversized files (> 5 MB).
- Uses UUID-based filenames scoped by company_id with resolved-path containment check
  to prevent path traversal.
- Stores binaries outside PostgreSQL on the configurable storage directory.
"""

import os
import uuid
from pathlib import Path

MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB

_STORAGE_ROOT = Path(os.environ.get("PRODUCT_IMAGE_STORAGE_DIR", "storage/product_images")).resolve()


class ImageValidationError(ValueError):
    """Raised when an uploaded file fails format, signature, or size validation."""


def detect_safe_image_type(data: bytes) -> tuple[str, str]:
    """Inspect magic bytes and return (content_type, extension) for PNG/JPEG/WebP only."""
    if not data:
        raise ImageValidationError("Uploaded file is empty.")
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageValidationError("Image exceeds maximum allowed size of 5 MB.")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    raise ImageValidationError("Unsupported or invalid image file. Only PNG, JPEG, and WebP images are allowed.")


def _safe_path(storage_key: str) -> Path:
    target = (_STORAGE_ROOT / storage_key).resolve()
    if _STORAGE_ROOT not in target.parents:
        raise ImageValidationError("Invalid storage key.")
    return target


def save_product_image(company_id: uuid.UUID, data: bytes) -> tuple[str, str, int]:
    """Validate and persist an image, returning (storage_key, content_type, size_bytes)."""
    content_type, ext = detect_safe_image_type(data)
    rel_dir = Path(str(company_id))
    storage_key = f"{rel_dir}/{uuid.uuid4().hex}{ext}"
    full_path = _safe_path(storage_key)
    full_path.parent.mkdir(parents=True, exist_ok=True)
    full_path.write_bytes(data)
    return storage_key, content_type, len(data)


def read_product_image(storage_key: str) -> bytes | None:
    try:
        full_path = _safe_path(storage_key)
    except ImageValidationError:
        return None
    if not full_path.is_file():
        return None
    return full_path.read_bytes()


def delete_product_image(storage_key: str | None) -> None:
    if not storage_key:
        return
    try:
        full_path = _safe_path(storage_key)
    except ImageValidationError:
        return
    if full_path.is_file():
        full_path.unlink()
