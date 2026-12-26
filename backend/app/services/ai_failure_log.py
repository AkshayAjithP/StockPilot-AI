"""Server-side log line for a failed AI request.

The browser gets a fixed message; the original error goes here. Upstream errors can
repeat the question, the prompt or a key, sometimes cut short, so any part they share
with the question or a known secret is removed first.
"""

import json
import logging
import re
from collections.abc import Iterable

from sqlalchemy.exc import DBAPIError

from app.rag.errors import RagError
from app.services.audit_service import get_current_request_id

logger = logging.getLogger(__name__)

REDACTED = "[redacted]"
_MAX_INPUT_CHARS = 4000
_MAX_LOGGED_CHARS = 500
# Shared text of this length or more is removed, so partial copies are caught too.
_MATCH_LENGTH = 8

_SPACES = re.compile(r"[\s\x00-\x1f\x7f-\x9f]+")
_SECRET_SHAPES = re.compile(
    r"\bsk-[\w-]+"  # API keys
    r"|\bBearer\s+[^\s\"']+"
    r"|\beyJ[\w-]+(?:\.[\w-]+)*"  # JWTs
    r"|(?<=://)[^\s/@]+@",  # user:password in URLs
    re.IGNORECASE,
)
_PROMPT_START = re.compile(
    r"(?:You are the StockPilot AI Assistant|<untrusted_knowledge_context>).*", re.IGNORECASE
)


def _fold(value: str) -> str:
    """Lowercase without changing the length, so positions still line up."""
    return "".join(low if len(low := char.lower()) == 1 else char for char in value)


def _pieces(value: str) -> set[str]:
    """Every overlapping piece of the value, as typed and as JSON would escape it."""
    forms = {value}
    for _ in range(2):  # An error body can hold JSON inside JSON.
        forms |= {json.dumps(form, ensure_ascii=ascii)[1:-1] for form in forms for ascii in (True, False)}
    pieces: set[str] = set()
    for form in forms:
        folded = _fold(_SPACES.sub(" ", form).strip())
        size = min(_MATCH_LENGTH, len(folded))
        if size >= 3:
            pieces.update(folded[i : i + size] for i in range(len(folded) - size + 1))
    return pieces


def redact(value: str, *, private: Iterable[str | None]) -> str:
    cleaned = _SPACES.sub(" ", value[:_MAX_INPUT_CHARS]).strip()
    cleaned = _PROMPT_START.sub(REDACTED, _SECRET_SHAPES.sub(REDACTED, cleaned))

    folded = _fold(cleaned)
    hidden = bytearray(len(cleaned))
    for item in private:
        pieces = _pieces(item) if item else set()
        for size in {len(piece) for piece in pieces}:
            for start in range(len(folded) - size + 1):
                if folded[start : start + size] in pieces:
                    hidden[start : start + size] = b"\x01" * size

    parts: list[str] = []
    for index, char in enumerate(cleaned):
        if not hidden[index]:
            parts.append(char)
        elif index == 0 or not hidden[index - 1]:
            parts.append(REDACTED)
    return "".join(parts)[:_MAX_LOGGED_CHARS]


def describe(error: BaseException | None) -> str:
    """The error and its causes, oldest last. The result still needs redacting."""
    parts: list[str] = []
    while error is not None and len(parts) < 5:
        if isinstance(error, RagError):
            text = f"{error.reason}: {error.detail}" if error.detail else error.reason
        elif isinstance(error, DBAPIError):
            text = str(error.orig)  # Its own text would repeat the whole query.
        else:
            text = str(error)
        parts.append(f"{type(error).__name__}: {text}" if text else type(error).__name__)
        error = error.__cause__
    return " <- ".join(parts)


def log_ai_failure(
    *,
    engine: str,
    status: int,
    reason: str,
    error: BaseException | str | None = None,
    question: str | None = None,
    secrets: Iterable[str | None] = (),
) -> None:
    text = error if isinstance(error, str) else describe(error)
    logger.error(
        "AI request failed request_id=%s engine=%s status=%d reason=%s error=%s",
        _SPACES.sub(" ", get_current_request_id() or "-"),
        engine,
        status,
        reason,
        redact(text, private=[question, *secrets]) or "-",
    )
