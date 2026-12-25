import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


@dataclass(frozen=True)
class Settings:
    database_path: str
    bot_token: str | None = field(default=None, repr=False)
    rates_api_key: str | None = field(default=None, repr=False)


def load_settings(env_file: Path = Path(".env")) -> Settings:
    values = {**dotenv_values(env_file, interpolate=False), **os.environ}
    path = (values.get("DATABASE_PATH", "travel.sqlite3") or "").strip()
    if not path:
        raise ValueError("DATABASE_PATH не может быть пустым")
    return Settings(
        database_path=path,
        bot_token=(values.get("BOT_TOKEN") or "").strip() or None,
        rates_api_key=(values.get("RATES_API_KEY") or "").strip() or None,
    )
