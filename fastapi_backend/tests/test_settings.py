import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.main import create_app

def test_env_vars_override_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "Folio Test")
    monkeypatch.setenv("CORS_ORIGINS", '["https://app.example.com"]')

    settings = Settings(_env_file=None)

    assert settings.app_name == "Folio Test"
    assert settings.cors_origins == ["https://app.example.com"]
    

def test_invalid_environment_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "staging")

    with pytest.raises(ValueError, match="environment"):
        Settings(_env_file=None)
        
def test_get_settings_is_cached() -> None:
    assert get_settings() is get_settings()
    
@pytest.mark.anyio
async def test_dependency_override_replaces_settings() -> None:
    app = create_app(Settings(_env_file=None, environment="test"))
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, app_name="Overridden"
    )
    
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://t") as client:
        response = await client.get("/healthz")

    assert response.json()["service"] == "Overridden"