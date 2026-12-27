"""Загрузка настроек приложения и проверка числовых ограничений."""

import math
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values


def number(values: dict, key: str, default: str, kind, minimum, allow_zero: bool = False):
    try:
        value = kind(values.get(key, default))
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Некорректное значение {key}") from exc
    if (isinstance(value, float) and not math.isfinite(value)) or not (value >= minimum if allow_zero else value > minimum):
        raise ValueError(f"Некорректное значение {key}")
    return value


@dataclass(frozen=True)
class Settings:
    database_path: str
    bot_token: str | None = field(default=None, repr=False)
    rates_api_key: str | None = field(default=None, repr=False)
    cache_ttl: float = 86400.0
    cache_max_stale: float = 172800.0
    cache_max_size: int = 32
    api_rate_limit: int | None = None
    api_rate_period: float | None = None
    http_timeout: float = 10.0
    api_retries: int = 0
    api_backoff: float = 0.5
    api_max_delay: float = 8.0
    user_rate_limit: int = 20
    user_rate_period: float = 60.0
    log_level: str = "INFO"


def load_settings(env_file: Path = Path(".env")) -> Settings:
    values = {**dotenv_values(env_file, interpolate=False), **os.environ}
    path = (values.get("DATABASE_PATH", "travel.sqlite3") or "").strip()
    if not path:
        raise ValueError("DATABASE_PATH не может быть пустым")
    api_limit = values.get("API_RATE_LIMIT")
    api_period = values.get("API_RATE_PERIOD")
    if bool(api_limit) != bool(api_period):
        raise ValueError("API_RATE_LIMIT и API_RATE_PERIOD задаются вместе")
    level = (values.get("LOG_LEVEL") or "INFO").upper()
    if level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        raise ValueError("Некорректный уровень логирования")
    return Settings(
        database_path=path,
        bot_token=(values.get("BOT_TOKEN") or "").strip() or None,
        rates_api_key=(values.get("RATES_API_KEY") or "").strip() or None,
        cache_ttl=number(values, "CACHE_TTL", "86400", float, 0),
        cache_max_stale=number(values, "CACHE_MAX_STALE", "172800", float, 0, True),
        cache_max_size=number(values, "CACHE_MAX_SIZE", "32", int, 0),
        api_rate_limit=number(values, "API_RATE_LIMIT", "1", int, 0) if api_limit else None,
        api_rate_period=number(values, "API_RATE_PERIOD", "1", float, 0) if api_period else None,
        http_timeout=number(values, "HTTP_TIMEOUT", "10", float, 0),
        api_retries=number(values, "API_RETRIES", "0", int, 0, True),
        api_backoff=number(values, "API_BACKOFF", "0.5", float, 0),
        api_max_delay=number(values, "API_MAX_DELAY", "8", float, 0),
        user_rate_limit=number(values, "USER_RATE_LIMIT", "20", int, 0),
        user_rate_period=number(values, "USER_RATE_PERIOD", "60", float, 0),
        log_level=level,
    )
