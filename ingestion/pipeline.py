import logging
from collections.abc import Iterator
from datetime import date, timedelta

from sqlalchemy.engine import Engine

from .config import CURRENCIES, SYNTHETIC_SEED, DateRange
from .db import latest_rate_dates, store_batch
from .rates import EcbClient
from .synthetic import generate_sample

logger = logging.getLogger(__name__)


def rate_windows(dates: DateRange, latest: dict[str, date]) -> Iterator[tuple[str, date, date]]:
    for currency in CURRENCIES:
        last_date = latest.get(currency.code)
        if last_date is not None and last_date >= dates.end:
            continue
        start = dates.start if last_date is None else max(dates.start, last_date + timedelta(days=1))
        yield currency.code, start, dates.end


def run(engine: Engine, source: EcbClient, dates: DateRange, *, reference_date: date | None) -> None:
    # A backfill supplies no sample reference date and ignores the stored high-water marks.
    latest = latest_rate_dates(engine) if reference_date is not None else {}
    rates = []
    for currency, start, end in rate_windows(dates, latest):
        quotes = source.fetch_rates(currency, start, end)
        logger.info("ECB %s %s to %s: %d quotes", currency, start, end, len(quotes))
        rates.extend(quotes)

    supplier_rows, invoice_rows = [], []
    if reference_date is not None:
        supplier_rows, invoice_rows = generate_sample(SYNTHETIC_SEED, reference_date)
    store_batch(
        engine, currency_rows=CURRENCIES, rates=rates, supplier_rows=supplier_rows, invoice_rows=invoice_rows
    )
    logger.info("Processed %d quotes, %d suppliers and %d invoices", len(rates), len(supplier_rows), len(invoice_rows))
