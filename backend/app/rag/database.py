"""Read-only access to the knowledge tables, on a pool separate from the main one."""

from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import Engine, Row, TextClause, create_engine, text
from sqlalchemy.exc import DBAPIError, SQLAlchemyError

from app.rag.deadline import Deadline
from app.rag.errors import RagFailedError, RagTimeoutError

POOL_SIZE = 3
_MAX_STATEMENT_SECONDS = 10.0
_QUERY_CANCELED = "57014"


def build_rag_engine(database_url: str) -> Engine:
    """Create the engine. No connection is opened until the first query."""
    return create_engine(
        database_url,
        pool_size=POOL_SIZE,
        max_overflow=0,
        pool_timeout=2,
        pool_pre_ping=True,
        pool_recycle=300,
        # Query parameters include the user's question; keep them out of errors.
        hide_parameters=True,
        connect_args={
            "connect_timeout": 5,
            "prepare_threshold": None,
            "application_name": "stockpilot-python-rag",
        },
    )


def fetch_all(
    engine: Engine, statement: TextClause, params: Mapping[str, Any], deadline: Deadline
) -> Sequence[Row[Any]]:
    """Run one query in its own read-only transaction, then return the connection."""
    deadline.remaining()
    try:
        with engine.connect() as connection, connection.begin():
            connection.execute(text("SET TRANSACTION READ ONLY"))
            seconds = min(deadline.remaining(), _MAX_STATEMENT_SECONDS)
            # Limited to this transaction, so it is safe with a connection pooler.
            connection.execute(
                text("SELECT set_config('statement_timeout', :value, true)"),
                {"value": f"{max(1, int(seconds * 1000))}ms"},
            )
            return connection.execute(statement, params).all()
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == _QUERY_CANCELED:
            raise RagTimeoutError("database_timeout") from exc
        raise RagFailedError("database_error") from exc
    except SQLAlchemyError as exc:
        raise RagFailedError("database_error") from exc
