import sys
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from unittest import TestCase
from unittest.mock import Mock, call, patch, sentinel
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from ingestion.__main__ import main
from ingestion.config import DEFAULT_END, DEFAULT_REFERENCE_DATE, DEFAULT_START, SYNTHETIC_SEED, DateRange
from ingestion.pipeline import run
from ingestion.rates import EcbClient
from ingestion.synthetic import generate_sample


class CliTests(TestCase):
    @patch("ingestion.__main__.run")
    @patch("ingestion.__main__.connect")
    def test_default_invocation_uses_the_submission_sample_dates(self, connect, run_pipeline):
        sample_date = date(2026, 12, 1)
        for args in ([], ["load"]):
            with self.subTest(args=args), patch.object(sys, "argv", ["python -m ingestion", *args]):
                main()
                self.assertEqual(run_pipeline.call_args.args[2].end, sample_date)
                self.assertEqual(run_pipeline.call_args.kwargs["reference_date"], sample_date)


class EcbClientTests(TestCase):
    def test_derives_huf_per_foreign_unit_from_quotes_on_the_same_day(self):
        requests = []
        quotes = {
            "HUF": "2025-03-27,400.10\n2025-03-28,401.50\n",
            "USD": "2025-03-28,1.10\n2025-03-27,1.25\n",
        }

        def respond(url, *, timeout):
            request = urlsplit(url)
            code = request.path.split(".")[1]
            requests.append((code, parse_qs(request.query)))
            return BytesIO(f"TIME_PERIOD,OBS_VALUE\n{quotes[code]}".encode())

        start, end = date(2025, 3, 27), date(2025, 3, 28)
        client = EcbClient()
        with patch("ingestion.rates.urlopen", side_effect=respond):
            usd = client.fetch_rates("USD", start, end)
            eur = client.fetch_rates("EUR", start, end)

        self.assertEqual([(row.rate_date, row.rate_huf) for row in usd], [
            (start, Decimal("320.08")),
            (end, Decimal("365.00")),
        ])
        self.assertEqual([(row.rate_date, row.rate_huf) for row in eur], [
            (start, Decimal("400.10")),
            (end, Decimal("401.50")),
        ])
        params = {
            "startPeriod": ["2025-03-27"],
            "endPeriod": ["2025-03-28"],
            "format": ["csvdata"],
            "detail": ["dataonly"],
        }
        self.assertEqual(requests, [("USD", params), ("HUF", params)])

    def test_empty_ecb_period_returns_no_rates(self):
        weekend = date(2025, 3, 29)
        error = HTTPError("https://data-api.ecb.europa.eu", 404, "No results found", {}, None)
        with patch("ingestion.rates.urlopen", side_effect=error):
            self.assertEqual(EcbClient().fetch_rates("EUR", weekend, weekend), [])


class SyntheticTests(TestCase):
    def test_sample_is_reproducible_with_stable_keys_and_explicit_dates(self):
        sample = generate_sample(SYNTHETIC_SEED, DEFAULT_REFERENCE_DATE)
        self.assertEqual(sample, generate_sample(SYNTHETIC_SEED, DEFAULT_REFERENCE_DATE))
        self.assertNotEqual(sample, generate_sample(SYNTHETIC_SEED + 1, DEFAULT_REFERENCE_DATE))

        suppliers, invoices = sample
        self.assertEqual(len({row.supplier_id for row in suppliers}), len(suppliers))
        self.assertEqual(len({row.invoice_id for row in invoices}), len(invoices))
        self.assertEqual({row.status for row in invoices}, {"open", "paid"})
        self.assertTrue(any(row.status == "open" and row.due_date < DEFAULT_REFERENCE_DATE for row in invoices))
        self.assertTrue(any(row.status == "open" and row.due_date > DEFAULT_REFERENCE_DATE for row in invoices))

        delta = timedelta(days=7)
        later_suppliers, later_invoices = generate_sample(SYNTHETIC_SEED, DEFAULT_REFERENCE_DATE + delta)
        self.assertEqual(suppliers, later_suppliers)
        for before, after in zip(invoices, later_invoices, strict=True):
            self.assertEqual(after.invoice_id, before.invoice_id)
            self.assertEqual(after.issue_date, before.issue_date + delta)
            self.assertEqual(after.due_date, before.due_date + delta)


class PipelineTests(TestCase):
    @patch("ingestion.pipeline.store_batch")
    @patch("ingestion.pipeline.latest_rate_dates")
    def test_incremental_load_uses_individual_currency_windows(self, latest, store):
        source = Mock(spec=EcbClient)
        source.fetch_rates.return_value = []
        latest.return_value = {}
        run(
            sentinel.engine, source, DateRange(start=DEFAULT_START, end=DEFAULT_END),
            reference_date=DEFAULT_REFERENCE_DATE,
        )
        self.assertEqual(source.fetch_rates.call_args_list, [
            call(code, DEFAULT_START, DEFAULT_END) for code in ("CHF", "EUR", "GBP", "USD")
        ])

        source.reset_mock()
        next_day = DEFAULT_END + timedelta(days=1)
        extended_end = DEFAULT_END + timedelta(days=7)
        latest.return_value = {"CHF": DEFAULT_END, "EUR": extended_end, "GBP": date(2024, 12, 27)}
        run(
            sentinel.engine, source, DateRange(start=DEFAULT_START, end=extended_end),
            reference_date=DEFAULT_REFERENCE_DATE,
        )
        self.assertEqual(source.fetch_rates.call_args_list, [
            call("CHF", next_day, extended_end),
            call("GBP", DEFAULT_START, extended_end),
            call("USD", DEFAULT_START, extended_end),
        ])
        self.assertEqual(store.call_count, 2)

    @patch("ingestion.pipeline.store_batch")
    @patch("ingestion.pipeline.latest_rate_dates")
    def test_backfill_requests_exact_dates_and_leaves_the_sample_alone(self, latest, store):
        source = Mock(spec=EcbClient)
        source.fetch_rates.return_value = []
        start, end = date(2025, 2, 10), date(2025, 2, 12)
        run(sentinel.engine, source, DateRange(start=start, end=end), reference_date=None)
        latest.assert_not_called()
        self.assertEqual(source.fetch_rates.call_args_list, [
            call(code, start, end) for code in ("CHF", "EUR", "GBP", "USD")
        ])
        self.assertEqual(store.call_args.kwargs["supplier_rows"], [])
        self.assertEqual(store.call_args.kwargs["invoice_rows"], [])
