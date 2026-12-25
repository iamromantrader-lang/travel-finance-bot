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
