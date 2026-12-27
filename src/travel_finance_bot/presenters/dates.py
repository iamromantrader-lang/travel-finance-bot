"""Единый ввод и отображение календарных дат."""

from datetime import date, datetime, timezone


DATE_HINT = "ДД.ММ.ГГГГ, например 25.02.2027"


def parse_date(value: str) -> date:
    value = value.strip()
    if len(value) == 10 and value[2] == "." and value[5] == ".":
        return datetime.strptime(value, "%d.%m.%Y").date()
    if len(value) == 10 and value[4] == "-" and value[7] == "-":
        return date.fromisoformat(value)
    raise ValueError("Введите дату в формате ДД.ММ.ГГГГ")


def format_date(value: date) -> str:
    return value.strftime("%d.%m.%Y")


def format_timestamp(value: datetime | None) -> str:
    if value is None:
        return "не указано"
    if value.tzinfo is None:
        return f"{format_date(value.date())}, {value:%H:%M} (пояс не указан)"
    utc = value.astimezone(timezone.utc)
    return f"{format_date(utc.date())}, {utc:%H:%M} UTC"
