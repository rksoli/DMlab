"""Verify the analytics entry point and stored results in a disposable Compose database."""

import argparse
import os
import subprocess
import sys
from datetime import date
from decimal import Decimal

import psycopg

WEEKEND = date(2026, 11, 29)


def snapshot(connection):
    return (
        connection.execute("SELECT * FROM analytics.invoice_valuations ORDER BY valuation_date, invoice_id").fetchall(),
        connection.execute("SELECT * FROM analytics.currency_movements ORDER BY valuation_date, currency_code").fetchall(),
    )


def run_analytics(valuation_date=WEEKEND, *, error=None):
    command = [sys.executable, "-m", "analytics"]
    if valuation_date is not None:
        command.extend(["--valuation-date", valuation_date.isoformat()])
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
    )
    if error is None:
        assert result.returncode == 0, result.stderr
    else:
        assert result.returncode == 1 and error in result.stderr, result.stderr


def seed(ingestion):
    ingestion.execute("INSERT INTO ingestion.currencies VALUES ('EUR', 'Euro'), ('USD', 'US dollar')")
    ingestion.execute("INSERT INTO ingestion.suppliers VALUES (1, 'Supplier', 'HU')")
    ingestion.execute(
        """
        INSERT INTO ingestion.exchange_rates
        SELECT 'EUR', day, rate, now()
        FROM (VALUES
            (DATE '2026-11-18', 380), (DATE '2026-11-19', 400),
            (DATE '2026-11-20', 390), (DATE '2026-11-23', 410),
            (DATE '2026-11-25', 440), (DATE '2026-11-26', 430),
            (DATE '2026-11-27', 420), (DATE '2026-11-30', 450)
        ) AS quote(day, rate)
        """
    )
    ingestion.execute(
        """
        INSERT INTO ingestion.exchange_rates
        SELECT 'USD', rate_date, rate_huf / 2, fetched_at
        FROM ingestion.exchange_rates WHERE currency_code = 'EUR'
        """
    )
    ingestion.execute(
        """
        INSERT INTO ingestion.invoices VALUES
            (1, 1, 'EUR', 100.25, '2026-11-21', '2026-11-24', 'open'),
            (2, 1, 'EUR', 50, '2026-11-25', '2026-12-01', 'open'),
            (3, 1, 'USD', 200, '2026-11-01', '2026-11-10', 'paid')
        """
    )


def verify_controlled(analytics, ingestion):
    for view in ("v_invoices", "v_exchange_rates"):
        assert analytics.execute(f"SELECT count(*) FROM ingestion.{view}").fetchone() == (0,), "Use a fresh database"
    assert snapshot(analytics) == ([], []), "Use a fresh database"
    seed(ingestion)

    run_analytics()
    published = snapshot(analytics)
    assert published == (
        [
            (1, WEEKEND, 1, "Supplier", "EUR", date(2026, 11, 24), date(2026, 11, 20), date(2026, 11, 27),
             Decimal("390"), Decimal("420"), Decimal("39097.50"), Decimal("42105"), Decimal("3007.50")),
            (2, WEEKEND, 1, "Supplier", "EUR", date(2026, 12, 1), date(2026, 11, 25), date(2026, 11, 27),
             Decimal("440"), Decimal("420"), Decimal("22000"), Decimal("21000"), Decimal("-1000")),
        ],
        [
            ("EUR", WEEKEND, date(2026, 11, 19), Decimal("400"), Decimal("420"), Decimal("5")),
            ("USD", WEEKEND, date(2026, 11, 19), Decimal("200"), Decimal("210"), Decimal("5")),
        ],
    ), published

    run_analytics()
    assert snapshot(analytics) == published

    # Give a valid row a different value so any partial update is detectable.
    ingestion.execute("UPDATE ingestion.invoices SET amount = 120 WHERE invoice_id = 1")
    ingestion.execute("UPDATE ingestion.invoices SET status = 'open' WHERE invoice_id = 3")
    run_analytics(error="Invoice 3: no USD quote on or before issue date 2026-11-01")
    assert snapshot(analytics) == published
    ingestion.execute("UPDATE ingestion.invoices SET status = 'paid' WHERE invoice_id = 3")

    run_analytics(date(2026, 11, 17), error="Invoice 1: no EUR quote on or before valuation date 2026-11-17")
    assert snapshot(analytics) == published

    ingestion.execute(
        "DELETE FROM ingestion.exchange_rates WHERE currency_code = 'USD' AND rate_date < '2026-11-20'"
    )
    run_analytics(error="USD has 5 observations on or before valuation date 2026-11-29")
    assert snapshot(analytics) == published

    ingestion.execute(
        "INSERT INTO ingestion.exchange_rates VALUES ('USD', '2026-11-19', 200, now())"
    )
    ingestion.execute("UPDATE ingestion.invoices SET status = 'paid' WHERE invoice_id = 2")
    run_analytics()
    valuations, movements = snapshot(analytics)
    assert [row[0] for row in valuations] == [1]
    assert valuations[0][-3:] == (Decimal("46800"), Decimal("50400"), Decimal("3600"))
    assert movements == published[1]
    print("Controlled revaluation, quote selection, atomic failure, and reruns passed as analytics_user.")


def verify_sample(analytics):
    valuation_date = date(2026, 12, 1)
    open_invoices = analytics.execute(
        "SELECT invoice_id, due_date FROM ingestion.v_invoices WHERE status = 'open' ORDER BY invoice_id"
    ).fetchall()
    assert 0 < len(open_invoices) < 64, open_invoices
    expected_movements = analytics.execute(
        """
        SELECT currency_code, max(rate_date), (array_agg(rate_date ORDER BY rate_date DESC))[6]
        FROM ingestion.v_exchange_rates
        WHERE rate_date <= %s
        GROUP BY currency_code
        ORDER BY currency_code
        """,
        (valuation_date,),
    ).fetchall()
    assert [row[0] for row in expected_movements] == ["CHF", "EUR", "GBP", "USD"]

    run_analytics(valuation_date=None)
    published = snapshot(analytics)
    valuations, movements = published
    assert [(row[0], row[5]) for row in valuations] == open_invoices
    assert all(row[1] == valuation_date for row in valuations + movements)
    assert [(row[0], row[2]) for row in movements] == [(code, ref) for code, _, ref in expected_movements]
    current_dates = {code: current for code, current, _ in expected_movements}
    assert all(row[7] == current_dates[row[4]] for row in valuations)
    overdue = sum(due < valuation_date for _, due in open_invoices)
    assert overdue > 0

    run_analytics(valuation_date=None)
    assert snapshot(analytics) == published
    print(
        f"Sample passed as analytics_user for {valuation_date}: "
        f"{len(valuations)} open invoices ({overdue} overdue), {len(movements)} movements. "
        f"Current quote dates: {', '.join(map(str, sorted(set(current_dates.values()))))}. "
        "Rerun preserved both result sets."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", action="store_true", help="verify the already-loaded T003 sample")
    args = parser.parse_args()
    with psycopg.connect(autocommit=True) as analytics:
        login = analytics.execute("SELECT current_user, session_user, inet_client_addr() IS NOT NULL").fetchone()
        assert login == ("analytics_user", "analytics_user", True), login
        if args.sample:
            verify_sample(analytics)
        else:
            with psycopg.connect(
                user="ingestion_user", password=os.environ["INGESTION_DB_PASSWORD"], autocommit=True,
            ) as ingestion:
                verify_controlled(analytics, ingestion)
