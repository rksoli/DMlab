from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, model_validator

CurrencyCode = Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
RecordId = Annotated[int, Field(gt=0, le=2**63 - 1)]
PositiveDecimal = Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]


class Currency(BaseModel):
    code: CurrencyCode
    name: str = Field(min_length=1)


class ExchangeRate(BaseModel):
    currency_code: CurrencyCode
    rate_date: date
    rate_huf: PositiveDecimal
    fetched_at: AwareDatetime


class Supplier(BaseModel):
    supplier_id: RecordId
    name: str = Field(min_length=1)
    country_code: str = Field(pattern=r"^[A-Z]{2}$")


class Invoice(BaseModel):
    invoice_id: RecordId
    supplier_id: RecordId
    currency_code: CurrencyCode
    amount: PositiveDecimal
    issue_date: date
    due_date: date
    status: Literal["open", "paid"]

    @model_validator(mode="after")
    def check_due_date(self) -> Self:
        if self.due_date < self.issue_date:
            raise ValueError("due date must be on or after the issue date")
        return self
