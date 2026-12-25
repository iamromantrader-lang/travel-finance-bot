"""Модели плана и итоговых показателей бюджета."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Mapping


class ExpenseCategory(StrEnum):
    TRANSPORT = "transport"
    ACCOMMODATION = "accommodation"
    FOOD = "food"
    ENTERTAINMENT = "entertainment"
    SHOPPING = "shopping"
    INSURANCE = "insurance"
    COMMUNICATION = "communication"
    OTHER = "other"


CATEGORY_LABELS = {
    ExpenseCategory.TRANSPORT: "Перелёт и транспорт",
    ExpenseCategory.ACCOMMODATION: "Проживание",
    ExpenseCategory.FOOD: "Питание",
    ExpenseCategory.ENTERTAINMENT: "Развлечения и экскурсии",
    ExpenseCategory.SHOPPING: "Покупки",
    ExpenseCategory.INSURANCE: "Страховка",
    ExpenseCategory.COMMUNICATION: "Связь и интернет",
    ExpenseCategory.OTHER: "Прочее",
}


@dataclass(frozen=True)
class BudgetPlan:
    name: str
    destination_country: str
    start_date: date
    end_date: date
    travelers: int
    total: Decimal
    currency: str
    destination_currency: str
    allocations: Mapping[ExpenseCategory, Decimal] = field(default_factory=dict)
    reserve: Decimal = Decimal(0)


@dataclass(frozen=True)
class BudgetSummary:
    duration_days: int
    daily_budget: Decimal
    per_person_budget: Decimal
    daily_per_person_budget: Decimal
    allocated: Decimal
    reserve: Decimal
    unallocated: Decimal
    destination_total: Decimal
    destination_currency: str
