import pytest

from travel_finance_bot.config import Settings, load_settings


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    for name in ("BOT_TOKEN", "RATES_API_KEY", "DATABASE_PATH"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path / ".env"


def test_no_credentials_required(env_file):
    assert load_settings(env_file) == Settings(database_path="travel.sqlite3")


def test_file_and_environment_priority(env_file, monkeypatch):
    env_file.write_text("DATABASE_PATH=file.db\nBOT_TOKEN=\nRATES_API_KEY=test-key\n")
    monkeypatch.setenv("DATABASE_PATH", ":memory:")
    assert load_settings(env_file) == Settings(":memory:", rates_api_key="test-key")


def test_secrets_hidden(env_file, monkeypatch):
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    monkeypatch.setenv("RATES_API_KEY", "test-key")
    settings = load_settings(env_file)
    assert settings.bot_token == "test-token"
    assert "test-token" not in repr(settings)
    assert "test-key" not in repr(settings)


def test_blank_database_path(env_file, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", "  ")
    with pytest.raises(ValueError, match="DATABASE_PATH"):
        load_settings(env_file)


@pytest.mark.parametrize("line", [
    "CACHE_TTL=nan", "CACHE_TTL=inf", "CACHE_MAX_STALE=-1",
    "CACHE_MAX_SIZE=0", "HTTP_TIMEOUT=0", "API_RETRIES=-1",
    "USER_RATE_LIMIT=0", "LOG_LEVEL=TRACE",
])
def test_invalid_resilience_config(env_file, line):
    env_file.write_text(line + "\n")
    with pytest.raises(ValueError):
        load_settings(env_file)


def test_configured_api_limit(env_file):
    env_file.write_text("API_RATE_LIMIT=7\nAPI_RATE_PERIOD=30\n")
    settings = load_settings(env_file)
    assert settings.api_rate_limit == 7
    assert settings.api_rate_period == 30
