"""Verify ingestion against a fresh, disposable Compose database."""

import argparse
import csv
import sys
from contextlib import nullcontext
from datetime import date, timedelta
from io import BytesIO, TextIOWrapper
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from zipfile import ZipFile

from sqlalchemy import select, text

from ingestion.__main__ import main as ingest
from ingestion.config import DEFAULT_END, DEFAULT_REFERENCE_DATE
from ingestion.db import connect, currencies, exchange_rates, invoices, suppliers


def archive_transport(path):
    with ZipFile(path) as archive, archive.open("eurofxref-hist.csv") as data:
        rows = list(csv.DictReader(TextIOWrapper(data, encoding="utf-8-sig", newline="")))

    def respond(url, *, timeout):
        request = urlsplit(url)
        assert request.netloc == "data-api.ecb.europa.eu"
        currency = request.path.split(".")[1]
        params = parse_qs(request.query)
        start, end = params["startPeriod"][0], params["endPeriod"][0]
        observations = [
            f"{row['Date']},{row[currency]}"
            for row in rows
            if start <= row["Date"] <= end and row[currency] not in ("", "N/A")
        ]
        return BytesIO("\n".join(["TIME_PERIOD,OBS_VALUE", *observations]).encode())

    return patch("ingestion.rates.urlopen", side_effect=respond)


def load(*args):
    with patch.object(sys, "argv", ["python -m ingestion", *args]):
        ingest()


def snapshot(engine):
    with engine.connect() as connection:
        return {
            table.name: connection.execute(select(table).order_by(*table.primary_key.columns)).all()
            for table in (currencies, exchange_rates, suppliers, invoices)
        }


def verify(engine):
    with engine.connect() as connection:
        login = connection.execute(text("SELECT current_user, session_user, inet_client_addr() IS NOT NULL")).one()
    assert tuple(login) == ("ingestion_user", "ingestion_user", True), login
    assert not any(snapshot(engine).values()), "This check needs an empty, disposable database"

    previous_reference = date(2025, 3, 31)
    previous_date = previous_reference.isoformat()
    load("load", "--end-date", previous_date, "--reference-date", previous_date)
    initial = snapshot(engine)
    assert len(initial["suppliers"]) == 8
    assert len(initial["invoices"]) == 64

    load()
    extended = snapshot(engine)
    added = set(extended["exchange_rates"]) - set(initial["exchange_rates"])
    assert set(initial["exchange_rates"]).issubset(extended["exchange_rates"])
    assert {row.currency_code for row in added} == {"CHF", "EUR", "GBP", "USD"}
    assert all(previous_reference < row.rate_date <= DEFAULT_END for row in added)
    assert all(extended[table] == initial[table] for table in ("currencies", "suppliers"))

    reference_shift = DEFAULT_REFERENCE_DATE - previous_reference
    for before, after in zip(initial["invoices"], extended["invoices"], strict=True):
        assert after.invoice_id == before.invoice_id
        assert after.issue_date == before.issue_date + reference_shift
        assert after.due_date == before.due_date + reference_shift

    # Check that the quote coverage includes the current sample period.
    earliest_issue = min(row.issue_date for row in extended["invoices"])
    recent_start = DEFAULT_REFERENCE_DATE - timedelta(days=14)
    quote_dates = {
        currency.code: {
            rate.rate_date for rate in extended["exchange_rates"] if rate.currency_code == currency.code
        }
        for currency in extended["currencies"]
    }
    assert all(sum(recent_start <= day <= DEFAULT_REFERENCE_DATE for day in dates) >= 6 for dates in quote_dates.values())
    assert all(
        any(earliest_issue - timedelta(days=7) <= day <= row.issue_date for day in quote_dates[row.currency_code])
        for row in extended["invoices"]
    )
    assert any(row.status == "open" and row.due_date < DEFAULT_REFERENCE_DATE for row in extended["invoices"])
    load()
    assert snapshot(engine) == extended

    gap_date = date(2025, 2, 11)
    with engine.begin() as connection:
        removed = connection.execute(
            exchange_rates.delete()
            .where(exchange_rates.c.currency_code == "USD", exchange_rates.c.rate_date == gap_date)
            .returning(exchange_rates.c.rate_huf)
        ).scalar_one()
    load()
    gapped = snapshot(engine)
    assert len(gapped["exchange_rates"]) == len(extended["exchange_rates"]) - 1

    backfill = ("backfill", "--start-date", "2025-02-10", "--end-date", "2025-02-12")
    load(*backfill)
    restored = snapshot(engine)
    repaired, = set(restored["exchange_rates"]) - set(gapped["exchange_rates"])
    assert (repaired.currency_code, repaired.rate_date, repaired.rate_huf) == ("USD", gap_date, removed)
    assert set(gapped["exchange_rates"]).issubset(restored["exchange_rates"])
    assert all(restored[table] == extended[table] for table in ("currencies", "suppliers", "invoices"))
    load(*backfill)
    assert snapshot(engine) == restored
    print(
        "PostgreSQL check passed as ingestion_user. "
        f"Quotes by currency after extension: { {code: len(dates) for code, dates in quote_dates.items()} }. "
        f"Extended load added {len(added)} quotes and updated 64 invoices for {DEFAULT_REFERENCE_DATE}. "
        "Backfill restored one USD quote."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ecb-archive", help="replay an official ECB historical CSV ZIP if the daily API is unavailable")
    args = parser.parse_args()
    engine = connect()
    try:
        with archive_transport(args.ecb_archive) if args.ecb_archive else nullcontext():
            verify(engine)
    finally:
        engine.dispose()
