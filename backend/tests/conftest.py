from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import create_app
from app.services.auth_service import seed_initial_company_and_admin

TEST_ADMIN_EMAIL = "admin@northstar-test.com"
TEST_ADMIN_PASSWORD = "StrongTestPassword!123"


@pytest.fixture()
def test_db_session(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_stockpilot.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    session = TestingSessionLocal()
    seed_initial_company_and_admin(
        session,
        company_name="Northstar Test Logistics",
        company_slug="northstar-test",
        admin_email=TEST_ADMIN_EMAIL,
        admin_full_name="Test Administrator",
        admin_password=TEST_ADMIN_PASSWORD,
    )
    try:
        yield session
    finally:
        session.close()
        with engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            Base.metadata.drop_all(bind=conn)
            conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        engine.dispose()


@pytest.fixture()
def test_settings() -> Settings:
    return Settings(
        environment="test",
        database_url="sqlite:///:memory:",
        cookie_secure=False,
        cookie_samesite="lax",
        _env_file=None,
    )


@pytest.fixture()
def client(test_db_session: Session, test_settings: Settings) -> Generator[TestClient, None, None]:
    app = create_app()

    def override_get_db() -> Generator[Session, None, None]:
        yield test_db_session

    def override_get_settings() -> Settings:
        return test_settings

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings

    with TestClient(app) as test_client:
        yield test_client
