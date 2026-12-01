from datetime import date

import psycopg

from .revaluation import Invoice, Quote, currency_movement, value_invoice

OPEN_INVOICES = """
    SELECT invoice_id, supplier_id, supplier_name, currency_code, amount, issue_date, due_date
    FROM ingestion.v_invoices
    WHERE status = 'open'
    ORDER BY invoice_id
"""

EXCHANGE_RATES = """
    SELECT currency_code, rate_date, rate_huf
    FROM ingestion.v_exchange_rates
    ORDER BY currency_code, rate_date
"""

UPSERT_VALUATIONS = """
    INSERT INTO analytics.invoice_valuations (
        invoice_id, valuation_date, supplier_id, supplier_name, currency_code, due_date,
        initial_rate_date, current_rate_date, initial_rate, current_rate,
        initial_value_huf, current_value_huf, fx_loss_huf
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    ON CONFLICT (invoice_id, valuation_date) DO UPDATE SET
        supplier_id = EXCLUDED.supplier_id,
        supplier_name = EXCLUDED.supplier_name,
        currency_code = EXCLUDED.currency_code,
        due_date = EXCLUDED.due_date,
        initial_rate_date = EXCLUDED.initial_rate_date,
        current_rate_date = EXCLUDED.current_rate_date,
        initial_rate = EXCLUDED.initial_rate,
        current_rate = EXCLUDED.current_rate,
        initial_value_huf = EXCLUDED.initial_value_huf,
        current_value_huf = EXCLUDED.current_value_huf,
        fx_loss_huf = EXCLUDED.fx_loss_huf
"""

UPSERT_MOVEMENTS = """
    INSERT INTO analytics.currency_movements (
        currency_code, valuation_date, reference_date, reference_rate, current_rate, change_pct
    )
    VALUES (%s, %s, %s, %s, %s, %s)
    ON CONFLICT (currency_code, valuation_date) DO UPDATE SET
        reference_date = EXCLUDED.reference_date,
        reference_rate = EXCLUDED.reference_rate,
        current_rate = EXCLUDED.current_rate,
        change_pct = EXCLUDED.change_pct
"""


def revalue(valuation_date: date) -> tuple[int, int]:
    # libpq uses the PG* settings provided by the analytics service.
    with psycopg.connect() as connection, connection.cursor() as cursor:
        cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        # Serialize analytics writers before reading the source snapshot. Readers can continue.
        cursor.execute(
            "LOCK TABLE analytics.invoice_valuations, analytics.currency_movements IN SHARE ROW EXCLUSIVE MODE"
        )
        quotes_by_currency: dict[str, list[Quote]] = {}
        for currency, rate_date, rate in cursor.execute(EXCHANGE_RATES):
            quotes_by_currency.setdefault(currency, []).append(Quote(rate_date, rate))

        valuations = [
            value_invoice(invoice, quotes_by_currency.get(invoice.currency_code, []), valuation_date)
            for invoice in map(Invoice._make, cursor.execute(OPEN_INVOICES))
        ]
        movements = [
            currency_movement(currency, quotes, valuation_date)
            for currency, quotes in quotes_by_currency.items()
        ]

        cursor.executemany(UPSERT_VALUATIONS, valuations)
        cursor.executemany(UPSERT_MOVEMENTS, movements)
        # Refresh the snapshot if a previously published invoice or currency has disappeared.
        cursor.execute(
            """
            DELETE FROM analytics.invoice_valuations
            WHERE valuation_date = %s AND NOT (invoice_id = ANY(%s::bigint[]))
            """,
            (valuation_date, [row.invoice_id for row in valuations]),
        )
        cursor.execute(
            """
            DELETE FROM analytics.currency_movements
            WHERE valuation_date = %s AND NOT (currency_code = ANY(%s::varchar[]))
            """,
            (valuation_date, [row.currency_code for row in movements]),
        )

    return len(valuations), len(movements)
