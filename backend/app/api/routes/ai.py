"""Phase E — Public FastAPI gateway for the internal Rust RAG service.

Security guarantees:
- FastAPI remains the sole authority for session cookies, CSRF, RBAC, and tenant scope.
- Never accepts or trusts frontend-supplied user_id, role, or company_id.
- Calls the private Rust `ai-service` using `X-Internal-Service-Token` (never exposed to browser).
- Serves only explicitly allowlisted GLOBAL PDFs inline without exposing filesystem paths.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from app.api.deps import get_current_session, verify_csrf_for_session
from app.core.config import Settings, get_settings
from app.services.auth_service import AuthenticatedSession
from app.services.document_storage_service import (
    DocumentNotFoundError,
    DocumentStorageError,
    get_document_storage,
    resolve_registered_document,
)

router = APIRouter(prefix="/ai", tags=["AI Assistant (RAG)"])


class AiAskIn(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    top_k: int | None = Field(default=None, ge=1, le=20)


class AiCitationOut(BaseModel):
    document_title: str
    document_code: str
    version: str
    page_start: int
    page_end: int
    section_heading: str | None = None
    similarity: float | None = None


class AiAskOut(BaseModel):
    answer: str
    grounded: bool
    insufficient_evidence: bool
    citations: list[AiCitationOut] = Field(default_factory=list)
    embedding_model: str
    chat_model: str


class AiDocumentOut(BaseModel):
    document_code: str
    title: str
    version: str
    scope: str
    page_count: int
    chunk_count: int
    embedding_model: str
    embedding_dim: int


class AiDocumentsListOut(BaseModel):
    documents: list[AiDocumentOut] = Field(default_factory=list)


def _call_ai_service(
    settings: Settings,
    *,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    token = settings.ai_internal_token.strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Assistant service is not configured.",
        )

    url = f"{settings.ai_service_url.rstrip('/')}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {
        "X-Internal-Service-Token": token,
        "Accept": "application/json",
    }
    if data is not None:
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=settings.ai_request_timeout_seconds) as resp:
            raw = resp.read().decode("utf-8")
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        detail = "AI Assistant service returned an error."
        try:
            err_body = json.loads(exc.read().decode("utf-8"))
            if isinstance(err_body, dict) and isinstance(err_body.get("detail"), str):
                detail = err_body["detail"]
        except Exception:
            pass
        mapped = (
            status.HTTP_503_SERVICE_UNAVAILABLE
            if exc.code in (502, 503)
            else status.HTTP_504_GATEWAY_TIMEOUT
            if exc.code == 504
            else status.HTTP_400_BAD_REQUEST
            if exc.code == 400
            else status.HTTP_502_BAD_GATEWAY
        )
        raise HTTPException(status_code=mapped, detail=detail) from exc
    except (TimeoutError, urllib.error.URLError) as exc:
        reason = getattr(exc, "reason", exc)
        if isinstance(reason, TimeoutError) or "timed out" in str(reason).lower():
            raise HTTPException(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                detail="AI Assistant request timed out. Please try again.",
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI Assistant service is temporarily unavailable.",
        ) from exc


@router.post("/ask", response_model=AiAskOut)
def ask_ai_assistant(
    payload: AiAskIn,
    auth: AuthenticatedSession = Depends(verify_csrf_for_session),
    settings: Settings = Depends(get_settings),
) -> AiAskOut:
    question = payload.question.strip()
    if not question:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Question cannot be empty.",
        )

    # Derive user identity & company scope strictly from the validated session (never client input).
    _trusted_user = auth.user
    forward_body: dict[str, Any] = {"question": question}
    if payload.top_k is not None:
        forward_body["top_k"] = payload.top_k

    # Keep request metadata ready for future TENANT/USER scopes while Phase 1 serves GLOBAL only.
    result = _call_ai_service(
        settings,
        method="POST",
        path="/internal/v1/ask",
        body=forward_body,
    )
    return AiAskOut.model_validate(result)


@router.get("/documents", response_model=AiDocumentsListOut)
def list_ai_documents(
    _auth: AuthenticatedSession = Depends(get_current_session),
    settings: Settings = Depends(get_settings),
) -> AiDocumentsListOut:
    result = _call_ai_service(
        settings,
        method="GET",
        path="/internal/v1/documents",
    )
    return AiDocumentsListOut.model_validate(result)


@router.get("/documents/{document_code}")
def view_ai_document_pdf(
    document_code: str,
    download: bool = Query(default=False),
    _auth: AuthenticatedSession = Depends(get_current_session),
    settings: Settings = Depends(get_settings),
) -> Response:
    spec = resolve_registered_document(document_code)
    if spec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Knowledge document not found.",
        )

    try:
        storage = get_document_storage(settings)
        pdf_bytes = storage.read_pdf(spec)
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except DocumentStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    disposition = "attachment" if download else "inline"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'{disposition}; filename="{spec.filename}"',
            "Cache-Control": "private, max-age=3600",
            "X-Content-Type-Options": "nosniff",
        },
    )
