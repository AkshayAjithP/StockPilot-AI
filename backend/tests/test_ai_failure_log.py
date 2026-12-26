import json

import pytest
from sqlalchemy.exc import OperationalError

from app.rag.errors import RagFailedError, RagTimeoutError
from app.services.ai_failure_log import describe, log_ai_failure, redact
from app.services.audit_service import request_id_var

QUESTION = 'Why was Priya\'s salary "increased"\nto 95,000 € last month?'
TOKEN = "internal-Token-0123456789"


def test_useful_error_text_survives():
    text = 'Chat API returned status 429: {"error":{"message":"Rate limit exceeded","code":429}}'
    assert redact(text, private=[QUESTION, TOKEN]) == text


@pytest.mark.parametrize(
    "echo",
    [
        QUESTION,
        QUESTION.upper(),
        QUESTION[:30],  # Upstream text is cut at 400 characters.
        QUESTION[20:],
        json.dumps(QUESTION),
        json.dumps(json.dumps({"q": QUESTION})),
        json.dumps(QUESTION, ensure_ascii=False),
        QUESTION.replace("\n", "   "),
    ],
)
def test_question_is_removed_however_it_is_echoed(echo):
    logged = redact(f"bad input: {echo} (code 400)", private=[QUESTION])
    for word in ("priya", "salary", "increased", "95,000", "last month"):
        assert word not in logged.lower()
    assert logged.startswith("bad input:") and "code 400" in logged


@pytest.mark.parametrize("question", ["WAC?", "Is Bob in?"])
def test_short_question_is_removed(question):
    assert question.lower() not in redact(f"bad input {question}", private=[question]).lower()


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        (f"token {TOKEN} refused", TOKEN),
        (f"token {TOKEN[:15]}", TOKEN[:15]),
        ("key sk-or-v1-abc123def is invalid", "abc123def"),
        ("sent Bearer abc.def-123", "abc.def-123"),
        ("jwt eyJhbGciOi.eyJzdWIi.c2ln", "eyJzdWIi"),
        ("postgresql://reader:hunter22@db/kb failed", "hunter22"),
    ],
)
def test_secrets_are_removed(text, secret):
    assert secret not in redact(text, private=[TOKEN])


def test_escaped_non_latin_question_is_removed():
    question = "倉庫の在庫は何個ありますか"
    once = json.dumps(question)
    for echo in (once, json.dumps(once)):
        assert "\\u" not in redact(f"bad input {echo}", private=[question])


def test_prompt_is_removed():
    text = 'error near "You are the StockPilot AI Assistant. Answer <untrusted_knowledge_context> x"'
    assert redact(text, private=[]) == 'error near "[redacted]'


def test_one_line_and_limited_length():
    logged = redact("first\r\nAI request failed engine=fake\x1b[31m" + "x" * 9000, private=[])
    assert "\n" not in logged and "\r" not in logged and "\x1b" not in logged
    assert len(logged) == 500


def test_causes_are_included_without_the_sql():
    database = OperationalError("SELECT secret_sql", {"q": QUESTION}, Exception("server closed"))
    outer = RagFailedError("database_error")
    outer.__cause__ = database
    assert describe(outer) == "RagFailedError: database_error <- OperationalError: server closed"

    retry = RagTimeoutError("budget_exhausted")
    retry.__cause__ = RagFailedError("openrouter_status_503", detail="upstream busy")
    assert "openrouter_status_503: upstream busy" in describe(retry)


def test_log_line(caplog):
    token = request_id_var.set("req-42")
    try:
        log_ai_failure(engine="rust", status=503, reason="http_502", error="upstream busy")
    finally:
        request_id_var.reset(token)
    assert [record.getMessage() for record in caplog.records] == [
        "AI request failed request_id=req-42 engine=rust status=503 reason=http_502 error=upstream busy"
    ]
    assert caplog.records[0].levelname == "ERROR"
