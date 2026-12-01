from datetime import date

from psycopg import Connection
from psycopg.rows import DictRow

LATEST_VALUATION = """
    SELECT GREATEST(
        (SELECT MAX(valuation_date) FROM analytics.invoice_valuations),
        (SELECT MAX(valuation_date) FROM analytics.currency_movements)
    ) AS valuation_date
"""

HAS_VALUATION = """
    SELECT EXISTS (
        SELECT 1 FROM analytics.invoice_valuations WHERE valuation_date = %(valuation_date)s
    ) OR EXISTS (
        SELECT 1 FROM analytics.currency_movements WHERE valuation_date = %(valuation_date)s
    ) AS published
"""

EXPOSURE = """
    SELECT COALESCE(SUM(current_value_huf), 0) AS current_value_huf,
           COALESCE(SUM(fx_loss_huf), 0) AS fx_loss_huf,
           COUNT(*) AS open_invoice_count
    FROM analytics.invoice_valuations
    WHERE valuation_date = %(valuation_date)s
      AND (%(currency_code)s::varchar IS NULL OR currency_code = %(currency_code)s)
"""

SUPPLIER_LOSSES = """
    SELECT supplier_id, supplier_name, SUM(fx_loss_huf) AS fx_loss_huf
    FROM analytics.invoice_valuations
    WHERE valuation_date = %(valuation_date)s
    GROUP BY supplier_id, supplier_name
    ORDER BY fx_loss_huf DESC, supplier_id, supplier_name
"""

CURRENCY_LOSSES = """
    SELECT currency_code, SUM(fx_loss_huf) AS fx_loss_huf
    FROM analytics.invoice_valuations
    WHERE valuation_date = %(valuation_date)s
    GROUP BY currency_code
    ORDER BY fx_loss_huf DESC, currency_code
"""

CURRENCY_MOVEMENTS = """
    SELECT currency_code, reference_date, reference_rate, current_rate, change_pct
    FROM analytics.currency_movements
    WHERE valuation_date = %(valuation_date)s
    ORDER BY currency_code
"""

UPCOMING_PAYMENTS = """
    SELECT invoice_id, due_date, supplier_id, supplier_name, currency_code, current_value_huf
    FROM analytics.invoice_valuations
    WHERE valuation_date = %(valuation_date)s
      AND due_date >= valuation_date
      AND due_date - valuation_date < %(window_days)s
    ORDER BY due_date, invoice_id
"""

OVERDUE_PAYMENTS = """
    SELECT invoice_id, due_date, supplier_id, supplier_name, currency_code, current_value_huf
    FROM analytics.invoice_valuations
    WHERE valuation_date = %(valuation_date)s
      AND due_date < valuation_date
    ORDER BY due_date, invoice_id
"""


def resolve_valuation(connection: Connection[DictRow], requested: date | None) -> date | None:
    if requested is None:
        latest, = connection.execute(LATEST_VALUATION)
        return latest["valuation_date"]

    result, = connection.execute(HAS_VALUATION, {"valuation_date": requested})
    return requested if result["published"] else None
