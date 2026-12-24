"""Configurable storage abstraction for StockPilot AI knowledge base PDFs.

Supports:
- `local`: reads strictly allowlisted PDFs from `docs/knowledge-base/` in development.
- `gcs`: retrieves strictly allowlisted PDFs from a private Google Cloud Storage
  bucket using Cloud Run's runtime service identity (GCE metadata server token).

Security guarantees:
- Only documents present in `KNOWLEDGE_DOCUMENT_REGISTRY` can be retrieved.
- Prevents path traversal and arbitrary object access in both backends.
- Never exposes filesystem paths, bucket names, or OAuth tokens in exceptions/responses.
"""

from __future__ import annotations

import json
import pathlib
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from app.core.config import Settings

_KB_DIR = (pathlib.Path(__file__).resolve().parents[3] / "docs" / "knowledge-base").resolve()
_METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/"
    "instance/service-accounts/default/token"
)
_GCS_API_BASE = "https://storage.googleapis.com/storage/v1"


@dataclass(frozen=True)
class KnowledgeDocumentSpec:
    document_code: str
    filename: str
    title: str
    version: str
    scope: str
    page_count: int


# Explicit allowlist registry for GLOBAL knowledge PDFs.
KNOWLEDGE_DOCUMENT_REGISTRY: dict[str, KnowledgeDocumentSpec] = {
    "SP-KB-01": KnowledgeDocumentSpec(
        document_code="SP-KB-01",
        filename="01-stockpilot-system-overview.pdf",
        title="StockPilot System Overview",
        version="1.0",
        scope="GLOBAL",
        page_count=30,
    ),
    "SP-KB-02": KnowledgeDocumentSpec(
        document_code="SP-KB-02",
        filename="02-stockpilot-inventory-operations.pdf",
        title="StockPilot Inventory Operations & Business Rules",
        version="1.0",
        scope="GLOBAL",
        page_count=13,
    ),
    "SP-KB-03": KnowledgeDocumentSpec(
        document_code="SP-KB-03",
        filename="03-stockpilot-administration-master-data-access-control.pdf",
        title="StockPilot Administration, Master Data & Access Control",
        version="1.0",
        scope="GLOBAL",
        page_count=11,
    ),
    "SP-KB-04": KnowledgeDocumentSpec(
        document_code="SP-KB-04",
        filename="04-stockpilot-procurement-sales-order-management.pdf",
        title="StockPilot Procurement, Sales & Order Management",
        version="1.0",
        scope="GLOBAL",
        page_count=8,
    ),
}


class DocumentStorageError(Exception):
    """Base error for knowledge document storage operations (safe to surface)."""


class DocumentNotFoundError(DocumentStorageError):
    """Raised when an allowlisted document is not present in storage."""


class DocumentStorageConfigError(DocumentStorageError):
    """Raised when storage configuration is incomplete or invalid."""


class DocumentStorageBackend(Protocol):
    def read_pdf(self, spec: KnowledgeDocumentSpec) -> bytes: ...


def resolve_registered_document(document_code: str) -> KnowledgeDocumentSpec | None:
    """Validate document_code strictly against the allowlist registry."""
    raw = (document_code or "").strip().upper()
    if not raw or "/" in raw or "\\" in raw or ".." in raw:
        return None
    return KNOWLEDGE_DOCUMENT_REGISTRY.get(raw)


def _validate_safe_filename(filename: str) -> str:
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        raise DocumentNotFoundError("Knowledge document is not available.")
    if not filename.lower().endswith(".pdf"):
        raise DocumentNotFoundError("Knowledge document is not available.")
    return filename


class LocalDocumentStorageBackend:
    """Reads allowlisted knowledge PDFs from the local project directory."""

    def __init__(self, base_dir: pathlib.Path = _KB_DIR) -> None:
        self._base_dir = base_dir.resolve()

    def read_pdf(self, spec: KnowledgeDocumentSpec) -> bytes:
        filename = _validate_safe_filename(spec.filename)
        target = (self._base_dir / filename).resolve()
        if self._base_dir not in target.parents or not target.is_file():
            raise DocumentNotFoundError("Knowledge document file is not available.")
        data = target.read_bytes()
        if not data.startswith(b"%PDF-"):
            raise DocumentStorageError("Stored knowledge document is invalid.")
        return data


class GcsDocumentStorageBackend:
    """Reads allowlisted knowledge PDFs from a private GCS bucket.

    Authenticates using Cloud Run's runtime service identity via the GCE
    metadata server (zero hardcoded credentials or service-account JSON keys).
    """

    def __init__(
        self,
        *,
        bucket: str,
        prefix: str = "knowledge-base",
        timeout_seconds: int = 30,
    ) -> None:
        self._bucket = bucket.strip()
        if not self._bucket:
            raise DocumentStorageConfigError(
                "Document storage bucket is not configured."
            )
        clean_prefix = prefix.strip().strip("/")
        if ".." in clean_prefix or "\\" in clean_prefix:
            raise DocumentStorageConfigError(
                "Document storage prefix configuration is invalid."
            )
        self._prefix = clean_prefix
        self._timeout = timeout_seconds
        self._cached_token: str | None = None
        self._token_expires_at: float = 0.0

    def _fetch_access_token(self) -> str:
        now = time.monotonic()
        if self._cached_token and now < self._token_expires_at:
            return self._cached_token

        req = urllib.request.Request(
            _METADATA_TOKEN_URL,
            headers={"Metadata-Flavor": "Google"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=min(self._timeout, 5)) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise DocumentStorageError(
                "Unable to authenticate with private document storage."
            ) from exc

        token = str(payload.get("access_token") or "").strip()
        expires_in = int(payload.get("expires_in") or 300)
        if not token:
            raise DocumentStorageError(
                "Unable to authenticate with private document storage."
            )
        self._cached_token = token
        self._token_expires_at = now + max(expires_in - 60, 30)
        return token

    def _object_name(self, spec: KnowledgeDocumentSpec) -> str:
        filename = _validate_safe_filename(spec.filename)
        return f"{self._prefix}/{filename}" if self._prefix else filename

    def read_pdf(self, spec: KnowledgeDocumentSpec) -> bytes:
        object_name = self._object_name(spec)
        encoded_bucket = urllib.parse.quote(self._bucket, safe="")
        encoded_object = urllib.parse.quote(object_name, safe="")
        url = f"{_GCS_API_BASE}/b/{encoded_bucket}/o/{encoded_object}?alt=media"
        token = self._fetch_access_token()

        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                data = resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise DocumentNotFoundError(
                    "Knowledge document file is not available."
                ) from exc
            raise DocumentStorageError(
                "Unable to retrieve knowledge document from storage."
            ) from exc
        except (TimeoutError, urllib.error.URLError) as exc:
            raise DocumentStorageError(
                "Private document storage is temporarily unavailable."
            ) from exc

        if not data.startswith(b"%PDF-"):
            raise DocumentStorageError("Stored knowledge document is invalid.")
        return data


def get_document_storage(settings: Settings) -> DocumentStorageBackend:
    if settings.document_storage_backend == "gcs":
        return GcsDocumentStorageBackend(
            bucket=settings.document_storage_gcs_bucket,
            prefix=settings.document_storage_gcs_prefix,
            timeout_seconds=settings.ai_request_timeout_seconds,
        )
    return LocalDocumentStorageBackend()
