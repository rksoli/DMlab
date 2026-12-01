"""Compare HTTP results with PostgreSQL as api_user. The controlled check needs a fresh Compose database."""

import argparse
import json
import os
from datetime import date
from decimal import Decimal
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import psycopg
from psycopg.rows import dict_row

SAMPLE_DATE = date(2026, 12, 1)
EARLIER_DATE = date(2026, 11, 29)
MOVEMENTS_ONLY_DATE = date(2026, 12, 2)
ENDPOINTS = {
    "/exposure": "Exposure",
    "/fx-loss/by-supplier": "SupplierLosses",
    "/fx-loss/by-currency": "CurrencyLosses",
    "/currency-movements": "CurrencyMovements",
    "/payments/upcoming": "UpcomingPayments",
    "/payments/overdue": "Payments",
}
PAYMENT_FIELDS = ("invoice_id", "due_date", "supplier_id", "supplier_name", "currency_code", "current_value_huf")
DECIMAL_FIELDS = {"current_value_huf", "fx_loss_huf", "reference_rate", "current_rate", "change_pct"}


def get(path, *, status=200, **params):
    url = f"http://127.0.0.1:8000{path}"
    if params:
        url += f"?{urlencode(params)}"
    try:
        with urlopen(url, timeout=10) as response:
            assert response.status == status, (url, response.status, status)
            return response.read() if path == "/docs" else json.load(response)
    except HTTPError as error:
        with error:
            assert error.code == status, (url, error.code, error.read())
            return json.load(error)


def comparable(value):
    if isinstance(value, date):
        return value.isoformat()
    return value


def assert_result(actual, expected):
    # Compare decimal values exactly and require that the response encodes them as strings.
    assert actual.keys() == expected.keys(), (actual, expected)
    for key, value in expected.items():
        if key == "items":
            assert len(actual[key]) == len(value), (actual, expected)
            for item, expected_item in zip(actual[key], value, strict=True):
                assert_result(item, expected_item)
        elif key in DECIMAL_FIELDS:
            assert isinstance(actual[key], str) and Decimal(actual[key]) == value, (actual, expected)
        else:
            assert actual[key] == comparable(value), (actual, expected)


def verify_valuation(reader, valuation_date, *, use_default=False):
    params = {} if use_default else {"valuation_date": valuation_date}
    invoices = reader.execute(
        "SELECT * FROM analytics.invoice_valuations WHERE valuation_date = %s ORDER BY due_date, invoice_id",
        (valuation_date,),
    ).fetchall()
    totals_by_currency = reader.execute(
        """
        SELECT currency_code, SUM(current_value_huf) AS current_value_huf,
               SUM(fx_loss_huf) AS fx_loss_huf, COUNT(*) AS open_invoice_count
        FROM analytics.invoice_valuations WHERE valuation_date = %s
        GROUP BY GROUPING SETS ((currency_code), ())
        """,
        (valuation_date,),
    ).fetchall()
    for totals in totals_by_currency:
        code = totals["currency_code"]
        currency_filter = {"currency_code": code} if code is not None else {}
        for field in ("current_value_huf", "fx_loss_huf"):
            if totals[field] is None:
                totals[field] = Decimal(0)
        assert_result(get("/exposure", **params, **currency_filter), {"valuation_date": valuation_date, **totals})

    supplier_losses = reader.execute(
        """
        SELECT supplier_id, supplier_name, SUM(fx_loss_huf) AS fx_loss_huf
        FROM analytics.invoice_valuations WHERE valuation_date = %s
        GROUP BY supplier_id, supplier_name
        """,
        (valuation_date,),
    ).fetchall()
    supplier_losses.sort(key=lambda row: (-row["fx_loss_huf"], row["supplier_id"], row["supplier_name"]))
    assert_result(get("/fx-loss/by-supplier", **params), {"valuation_date": valuation_date, "items": supplier_losses})
    currency_losses = [
        {"currency_code": row["currency_code"], "fx_loss_huf": row["fx_loss_huf"]}
        for row in totals_by_currency if row["currency_code"] is not None
    ]
    currency_losses.sort(key=lambda row: (-row["fx_loss_huf"], row["currency_code"]))
    assert_result(get("/fx-loss/by-currency", **params), {"valuation_date": valuation_date, "items": currency_losses})

    movements = reader.execute(
        """
        SELECT currency_code, reference_date, reference_rate, current_rate, change_pct
        FROM analytics.currency_movements WHERE valuation_date = %s ORDER BY currency_code
        """,
        (valuation_date,),
    ).fetchall()
    assert_result(get("/currency-movements", **params), {"valuation_date": valuation_date, "items": movements})

    payments = [{field: row[field] for field in PAYMENT_FIELDS} for row in invoices]
    for days in (None, 7, 14, 30):
        window = {"window_days": days} if days is not None else {}
        expected = [row for row in payments if 0 <= (row["due_date"] - valuation_date).days < (days or 30)]
        assert_result(
            get("/payments/upcoming", **params, **window),
            {"valuation_date": valuation_date, "window_days": days or 30, "items": expected},
        )
    overdue = [row for row in payments if row["due_date"] < valuation_date]
    assert_result(get("/payments/overdue", **params), {"valuation_date": valuation_date, "items": overdue})
    print(f"HTTP and PostgreSQL agree for {valuation_date}: {len(invoices)} invoices, {len(movements)} movements.")


def seed(writer):
    with writer.transaction():
        writer.execute(
            """
            INSERT INTO analytics.invoice_valuations (
                invoice_id, valuation_date, supplier_id, supplier_name, currency_code, due_date,
                initial_rate_date, current_rate_date, initial_rate, current_rate,
                initial_value_huf, current_value_huf, fx_loss_huf
            )
            SELECT invoice_id, DATE '2026-12-01', supplier_id, supplier_name, currency_code,
                   DATE '2026-12-01' + due_offset,
                   DATE '2026-11-18', DATE '2026-11-30', 100, current_rate, 1000, 10 * current_rate,
                   10 * current_rate - 1000
            FROM (VALUES
                (1, 21, 'Alpha', 'EUR', -1, 120),
                (2, 22, 'Bravo', 'USD', 0, 91.234567890123456789),
                (3, 21, 'Alpha', 'USD', 6, 91.234567890123456789),
                (4, 22, 'Bravo', 'EUR', 7, 120),
                (5, 23, 'Bravo', 'EUR', 29, 120),
                (6, 21, 'Alpha', 'USD', 30, 91.234567890123456789)
            ) AS fixture(invoice_id, supplier_id, supplier_name, currency_code, due_offset, current_rate)
            """
        )
        writer.execute(
            """
            INSERT INTO analytics.invoice_valuations
            VALUES (1, '2026-11-29', 21, 'Alpha', 'EUR', '2026-11-28', '2026-11-18', '2026-11-27',
                    100, 110, 1000, 1100, 100)
            """
        )
        writer.execute(
            """
            INSERT INTO analytics.currency_movements
            VALUES ('EUR', '2026-12-01', '2026-11-23', 100, 120, 20),
                   ('USD', '2026-12-01', '2026-11-23', 100, 91.234567890123456789, -8.765432109876543211)
            """
        )


def verify_controlled(reader):
    for path in ENDPOINTS:
        assert get(path, status=404) == {"detail": "No published valuation is available."}
    with psycopg.connect(
        user="analytics_user", password=os.environ["ANALYTICS_DB_PASSWORD"], autocommit=True,
    ) as writer:
        seed(writer)
        verify_valuation(reader, SAMPLE_DATE, use_default=True)
        verify_valuation(reader, EARLIER_DATE)
        for path in ENDPOINTS:
            assert get(path, status=404, valuation_date="2026-11-30") == {
                "detail": "No published valuation for 2026-11-30."
            }
        assert_result(get("/exposure", currency_code="JPY"), {
            "valuation_date": SAMPLE_DATE, "currency_code": "JPY", "current_value_huf": Decimal(0),
            "fx_loss_huf": Decimal(0), "open_invoice_count": 0,
        })
        for path, params, ids in (
            ("/payments/upcoming", {}, [2, 3, 4, 5]),
            ("/payments/upcoming", {"window_days": 7}, [2, 3]),
            ("/payments/overdue", {}, [1]),
        ):
            assert [row["invoice_id"] for row in get(path, **params)["items"]] == ids

        writer.execute(
            "INSERT INTO analytics.currency_movements VALUES ('EUR', '2026-12-02', '2026-11-24', 100, 120, 20)"
        )
        verify_valuation(reader, MOVEMENTS_ONLY_DATE, use_default=True)
        verify_valuation(reader, SAMPLE_DATE)

    get("/payments/upcoming", status=422, window_days=0)
    get("/exposure", status=422, valuation_date="wrong-date")
    print("404, payment-window boundaries, overdue invoices, and published valuations with empty selections passed.")


def verify_openapi():
    assert b"SwaggerUIBundle" in get("/docs")
    spec = get("/openapi.json")
    for path, model in ENDPOINTS.items():
        operation = spec["paths"][path]["get"]
        assert operation["responses"]["200"]["content"]["application/json"]["schema"] == {
            "$ref": f"#/components/schemas/{model}"
        }
        assert "404" in operation["responses"]
        parameters = {param["name"]: param for param in operation["parameters"]}
        assert not parameters["valuation_date"]["required"]
        if path == "/payments/upcoming":
            assert parameters["window_days"]["schema"]["default"] == 30
    assert spec["components"]["schemas"]["Exposure"]["properties"]["fx_loss_huf"]["type"] == "string"
    print("Swagger UI and six OpenAPI operations with documented parameters and response models passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", action="store_true", help="compare HTTP responses to the published T003–T004 sample")
    args = parser.parse_args()
    with psycopg.connect(autocommit=True, row_factory=dict_row) as reader:
        login = reader.execute("SELECT current_user, session_user, inet_client_addr() IS NOT NULL AS tcp").fetchone()
        assert login == {"current_user": "api_user", "session_user": "api_user", "tcp": True}, login
        for table in ("analytics.invoice_valuations", "analytics.currency_movements"):
            grants = reader.execute(
                """
                SELECT has_table_privilege(%s, 'SELECT') AS read,
                       has_table_privilege(%s, 'INSERT, UPDATE, DELETE, TRUNCATE') AS write
                """,
                (table, table),
            ).fetchone()
            assert grants == {"read": True, "write": False}, (table, grants)
        print("Confirmed api_user TCP login and read-only grants on both analytics tables.")
        verify_openapi()
        if args.sample:
            count = reader.execute(
                "SELECT COUNT(*) AS count FROM analytics.invoice_valuations WHERE valuation_date = %s",
                (SAMPLE_DATE,),
            ).fetchone()
            assert count == {"count": 49}, count
            verify_valuation(reader, SAMPLE_DATE, use_default=True)
        else:
            verify_controlled(reader)
