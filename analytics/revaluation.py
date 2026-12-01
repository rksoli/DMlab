from bisect import bisect_right
from datetime import date
from decimal import Decimal, localcontext
from typing import NamedTuple


class Invoice(NamedTuple):
    invoice_id: int
    supplier_id: int
    supplier_name: str
    currency_code: str
    amount: Decimal
    issue_date: date
    due_date: date


class Quote(NamedTuple):
    rate_date: date
    rate: Decimal


class InvoiceValuation(NamedTuple):
    invoice_id: int
    valuation_date: date
    supplier_id: int
    supplier_name: str
    currency_code: str
    due_date: date
    initial_rate_date: date
    current_rate_date: date
    initial_rate: Decimal
    current_rate: Decimal
    initial_value_huf: Decimal
    current_value_huf: Decimal
    fx_loss_huf: Decimal


class CurrencyMovement(NamedTuple):
    currency_code: str
    valuation_date: date
    reference_date: date
    reference_rate: Decimal
    current_rate: Decimal
    change_pct: Decimal


class MissingQuoteError(ValueError):
    """A valuation needs quote history that ingestion has not published."""


def observation_count(quotes: list[Quote], cutoff: date) -> int:
    return bisect_right(quotes, cutoff, key=lambda quote: quote.rate_date)


def value_invoice(
    invoice: Invoice, quotes: list[Quote], valuation_date: date,
) -> InvoiceValuation:
    initial_count = observation_count(quotes, invoice.issue_date)
    current_count = observation_count(quotes, valuation_date)
    if not initial_count:
        raise MissingQuoteError(
            f"Invoice {invoice.invoice_id}: no {invoice.currency_code} quote on or before "
            f"issue date {invoice.issue_date}"
        )
    if not current_count:
        raise MissingQuoteError(
            f"Invoice {invoice.invoice_id}: no {invoice.currency_code} quote on or before "
            f"valuation date {valuation_date}"
        )

    initial = quotes[initial_count - 1]
    current = quotes[current_count - 1]
    with localcontext() as context:
        # Preserve the precision of PostgreSQL's unconstrained NUMERIC values.
        context.prec = len(invoice.amount.as_tuple().digits) + max(
            len(initial.rate.as_tuple().digits), len(current.rate.as_tuple().digits)
        )
        initial_value = invoice.amount * initial.rate
        current_value = invoice.amount * current.rate
        context.prec = max(initial_value.adjusted(), current_value.adjusted()) - min(
            initial_value.as_tuple().exponent, current_value.as_tuple().exponent,
        ) + 1
        loss = current_value - initial_value

    return InvoiceValuation(
        invoice.invoice_id, valuation_date, invoice.supplier_id, invoice.supplier_name,
        invoice.currency_code, invoice.due_date, initial.rate_date, current.rate_date,
        initial.rate, current.rate, initial_value, current_value, loss,
    )


def currency_movement(
    currency_code: str, quotes: list[Quote], valuation_date: date,
) -> CurrencyMovement:
    count = observation_count(quotes, valuation_date)
    if not count:
        raise MissingQuoteError(f"No {currency_code} quote on or before valuation date {valuation_date}")
    if count < 6:
        raise MissingQuoteError(
            f"{currency_code} has {count} observations on or before valuation date {valuation_date}. "
            "The five-day comparison requires at least 6."
        )

    reference, current = quotes[count - 6], quotes[count - 1]
    with localcontext(prec=28):
        change = (current.rate / reference.rate - 1) * 100
    return CurrencyMovement(currency_code, valuation_date, reference.rate_date, reference.rate, current.rate, change)
