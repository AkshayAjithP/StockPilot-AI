"""Centralized append-only audit logging service for G-05.

Guarantees:
- Recursive sanitization strips passwords, hashes, tokens, cookies, auth headers, and secrets.
- Captures actor snapshots and company name snapshots so history survives deletions.
- Automatically attaches request correlation ID from contextvar.
- Never silently drops critical business audit events when invoked with `commit=True`.
"""

from collections.abc import Mapping
from contextvars import ContextVar
from datetime import datetime, timezone
import logging
import re
from typing import Any
import uuid

from sqlalchemy.orm import Session

from app.models import AuditEvent, User

logger = logging.getLogger(__name__)

request_id_var: ContextVar[str | None] = ContextVar("stockpilot_request_id", default=None)

_SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|secret|token|cookie|authorization|csrf|api[_-]?key|session|hash|credential)",
    re.IGNORECASE,
)


def get_current_request_id() -> str | None:
    return request_id_var.get()


def sanitize_value(value: Any, *, depth: int = 0) -> Any:
    if depth > 4:
        return "[truncated]"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, (uuid.UUID, datetime)):
        return str(value)
    if isinstance(value, str):
        return value[:500]
    if isinstance(value, Mapping):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if _SENSITIVE_KEY_RE.search(key_str):
                cleaned[key_str] = "[redacted]"
            else:
                cleaned[key_str] = sanitize_value(v, depth=depth + 1)
        return cleaned
    if isinstance(value, (list, tuple, set)):
        return [sanitize_value(item, depth=depth + 1) for item in list(value)[:50]]
    return str(value)[:500]


def record_audit_event(
    db: Session,
    *,
    action: str,
    entity_type: str,
    outcome: str = "SUCCESS",
    actor: User | None = None,
    actor_user_id: uuid.UUID | None = None,
    actor_email: str | None = None,
    actor_role: str | None = None,
    company_id: uuid.UUID | None = None,
    company_name: str | None = None,
    warehouse_id: uuid.UUID | None = None,
    entity_id: str | uuid.UUID | None = None,
    entity_label: str | None = None,
    source: str = "API",
    metadata: Mapping[str, Any] | None = None,
    changes: Mapping[str, Any] | None = None,
    request_id: str | None = None,
    commit: bool = True,
) -> AuditEvent:
    """Create and persist an immutable AuditEvent row."""
    resolved_actor_id = actor.id if actor is not None else actor_user_id
    resolved_email = actor.email if actor is not None else actor_email
    resolved_role = actor.role if actor is not None else actor_role
    resolved_company_id = (
        company_id
        if company_id is not None
        else (actor.company_id if actor is not None else None)
    )
    resolved_company_name = (
        company_name
        if company_name is not None
        else (
            actor.company.name
            if (actor is not None and getattr(actor, "company", None) is not None)
            else None
        )
    )

    event = AuditEvent(
        event_id=f"evt_{uuid.uuid4().hex}",
        occurred_at=datetime.now(timezone.utc),
        actor_user_id=resolved_actor_id,
        actor_email_snapshot=resolved_email[:255] if resolved_email else None,
        actor_role_snapshot=resolved_role[:50] if resolved_role else None,
        company_id=resolved_company_id,
        company_name_snapshot=resolved_company_name[:200] if resolved_company_name else None,
        warehouse_id=warehouse_id,
        action=action[:100],
        entity_type=entity_type[:64],
        entity_id=str(entity_id)[:100] if entity_id is not None else None,
        entity_label=entity_label[:255] if entity_label else None,
        outcome="FAILURE" if str(outcome).upper() == "FAILURE" else "SUCCESS",
        request_id=(request_id or get_current_request_id() or "")[:64] or None,
        source=source if source in {"API", "SYSTEM", "WORKER"} else "API",
        metadata_json=sanitize_value(dict(metadata)) if metadata else {},
        changes_json=sanitize_value(dict(changes)) if changes else {},
    )
    db.add(event)
    if commit:
        db.commit()
    else:
        db.flush()
    return event


def record_audit_event_safe(
    db: Session,
    **kwargs: Any,
) -> None:
    """Best-effort audit wrapper for non-critical security failure events."""
    try:
        record_audit_event(db, commit=True, **kwargs)
    except Exception as exc:
        db.rollback()
        logger.warning("Non-critical audit event write failed: %s", exc.__class__.__name__)
