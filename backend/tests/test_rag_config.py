import pytest

from app.main import create_app
from app.rag import answer_question
from app.rag.config import RetrievalConfig, load_config
from app.rag.database import build_rag_engine
from app.rag.errors import RagUnavailableError
from app.rag.service import reset_service

DB_URL = "postgresql://reader:db-secret@db.example/kb"
KEY = "sk-or-key-secret"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    """Ignore the developer's own `.env` and variables."""
    import os

    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.upper().startswith(("PY_RAG_", "RAG_", "OPENROUTER_", "PYTHON_OPENROUTER_")):
            monkeypatch.delenv(name)
    reset_service()
    yield
    reset_service()


@pytest.fixture()
def configured(monkeypatch):
    monkeypatch.setenv("PY_RAG_ENABLED", "true")
    monkeypatch.setenv("PY_RAG_DATABASE_URL", DB_URL)
    monkeypatch.setenv("PYTHON_OPENROUTER_API_KEY", KEY)


def test_disabled_by_default():
    with pytest.raises(RagUnavailableError) as caught:
        answer_question("What roles exist?")
    assert caught.value.reason == "disabled"


def test_valid_settings_use_the_rust_defaults(configured):
    config = load_config()
    assert config.database_url == "postgresql+psycopg://reader:db-secret@db.example/kb"
    assert config.embedding_model == "openai/text-embedding-3-small"
    assert config.embedding_dim == 1536
    assert config.chat_model == "openai/gpt-4o-mini"
    assert config.retrieval == RetrievalConfig()
    # Rust stores 0.35 as a 32-bit number.
    assert config.retrieval.dense_min_similarity == 0.3499999940395355


@pytest.mark.parametrize("name", ["PY_RAG_DATABASE_URL", "PYTHON_OPENROUTER_API_KEY"])
@pytest.mark.parametrize("value", [None, "", "   "])
def test_missing_secret_is_named_and_never_replaced(configured, monkeypatch, name, value):
    monkeypatch.setenv("DATABASE_URL", "postgresql://owner:owner-secret@db/main")
    monkeypatch.setenv("OPENROUTER_API_KEY", "rust-key")
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    with pytest.raises(RagUnavailableError) as caught:
        load_config()
    assert caught.value.reason == f"invalid_settings: {name}"


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("PY_RAG_ENABLED", "maybe-secret"),
        ("PY_RAG_DATABASE_URL", "sqlite:///secret.db"),
        ("PY_RAG_DATABASE_URL", "secret nonsense"),
        ("PYTHON_OPENROUTER_API_KEY", "secret\nkey"),
        ("OPENROUTER_BASE_URL", "http://secret.example/api"),
        ("OPENROUTER_BASE_URL", "https://host:secret/api"),
        ("RAG_TOP_K", "21"),
        ("RAG_TOP_K", "secret"),
        ("RAG_EMBEDDING_DIM", "2001"),
        ("RAG_CANDIDATE_K", "5"),
        ("RAG_MIN_SIMILARITY", "nan"),
        ("RAG_RRF_K", "0"),
        ("RAG_MAX_CONTEXT_CHARS", "999"),
    ],
)
def test_invalid_setting_is_named_without_its_value(configured, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(RagUnavailableError) as caught:
        load_config()
    error = caught.value
    assert error.reason == f"invalid_settings: {name}"
    assert "secret" not in repr(error)
    # The original pydantic error repeats values, so it must not be chained.
    assert error.__cause__ is None and error.__suppress_context__


def test_backend_starts_with_broken_python_rag_settings(monkeypatch):
    monkeypatch.setenv("PY_RAG_ENABLED", "maybe")
    monkeypatch.setenv("RAG_TOP_K", "lots")
    assert create_app().title == "StockPilot AI"


def test_fixing_the_settings_works_without_a_restart(monkeypatch, configured):
    from app.rag.service import get_service

    monkeypatch.setenv("PY_RAG_ENABLED", "false")
    with pytest.raises(RagUnavailableError):
        get_service()
    monkeypatch.setenv("PY_RAG_ENABLED", "true")
    assert get_service() is get_service()


def test_secrets_are_hidden_when_printed(configured):
    from app.rag.service import get_service

    config = load_config()
    printed = repr(config) + str(config) + repr(get_service()._engine.url)
    assert "db-secret" not in printed
    assert KEY not in printed


def test_local_http_is_allowed_for_tests(configured, monkeypatch):
    monkeypatch.setenv("OPENROUTER_BASE_URL", "http://127.0.0.1:9000/v1/")
    assert load_config().openrouter_base_url == "http://127.0.0.1:9000/v1"


def test_database_engine_is_small_and_hides_query_values(configured):
    engine = build_rag_engine(load_config().database_url)
    assert engine.pool.size() == 3
    assert engine.pool._max_overflow == 0
    assert engine.hide_parameters
