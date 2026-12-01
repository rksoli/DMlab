from datetime import date
from typing import Self

from pydantic import BaseModel, model_validator

from .models import Currency

CURRENCIES = (
    Currency(code="CHF", name="Swiss franc"),
    Currency(code="EUR", name="Euro"),
    Currency(code="GBP", name="Pound sterling"),
    Currency(code="USD", name="US dollar"),
)
DEFAULT_START = date(2025, 1, 1)
DEFAULT_END = date(2026, 12, 1)
DEFAULT_REFERENCE_DATE = date(2026, 12, 1)
SYNTHETIC_SEED = 42


class DateRange(BaseModel):
    start: date
    end: date

    @model_validator(mode="after")
    def check_order(self) -> Self:
        if self.start > self.end:
            raise ValueError("start date must be on or before the end date")
        return self
