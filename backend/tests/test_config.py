from app.core.config import Settings


def test_development_defaults_remain_unchanged() -> None:
    settings = Settings(environment="development", _env_file=None)
    assert settings.session_cookie_name == "stockpilot_session"
    assert settings.cookie_secure is False
    assert settings.cookie_samesite == "lax"


def test_production_defaults_use_firebase_session_cookie_and_secure_flag() -> None:
    settings = Settings(environment="production", _env_file=None)
    assert settings.session_cookie_name == "__session"
    assert settings.cookie_secure is True
    assert settings.cookie_samesite == "lax"


def test_production_enforces_secure_cookie_and_allows_custom_session_cookie_name() -> None:
    settings = Settings(
        environment="production",
        session_cookie_name="custom_session",
        cookie_secure=False,
        _env_file=None,
    )
    assert settings.session_cookie_name == "custom_session"
    assert settings.cookie_secure is True
