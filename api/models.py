from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field

FxLossHuf = Annotated[
    Decimal, Field(description="FX loss in HUF. A positive value means the HUF cost increased.")
]


class ValuationResult(BaseModel):
    valuation_date: date = Field(description="Published valuation date used for this response.")


class Exposure(ValuationResult):
    currency_code: str | None = Field(description="Selected currency code, or null for all currencies.")
    current_value_huf: Decimal = Field(description="Total current HUF value of the selected open invoices.")
    fx_loss_huf: FxLossHuf
    open_invoice_count: int = Field(description="Number of selected open invoices, including overdue invoices.")


class SupplierLoss(BaseModel):
    supplier_id: int
    supplier_name: str
    fx_loss_huf: FxLossHuf


class SupplierLosses(ValuationResult):
    items: list[SupplierLoss]


class CurrencyLoss(BaseModel):
    currency_code: str
    fx_loss_huf: FxLossHuf


class CurrencyLosses(ValuationResult):
    items: list[CurrencyLoss]


class CurrencyMovement(BaseModel):
    currency_code: str
    reference_date: date = Field(description="Date of the quote five trading observations before the current quote.")
    reference_rate: Decimal = Field(description="Reference quote in HUF per unit of foreign currency.")
    current_rate: Decimal = Field(description="Quote used for valuation, in HUF per unit of foreign currency.")
    change_pct: Decimal = Field(description="Percentage change over five trading days. A value of 5 means 5%.")


class CurrencyMovements(ValuationResult):
    items: list[CurrencyMovement]


class Payment(BaseModel):
    invoice_id: int
    due_date: date
    supplier_id: int
    supplier_name: str
    currency_code: str
    current_value_huf: Decimal = Field(description="Invoice value in HUF at the published valuation.")


class Payments(ValuationResult):
    items: list[Payment]


class UpcomingPayments(Payments):
    window_days: int = Field(description="Number of calendar dates in the window, starting on the valuation date.")


class ValuationNotFound(BaseModel):
    detail: str
