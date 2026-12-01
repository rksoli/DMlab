import argparse
import logging
from datetime import date

import psycopg

from .db import revalue
from .revaluation import MissingQuoteError

DEFAULT_VALUATION_DATE = date(2026, 12, 1)


def main() -> int:
    parser = argparse.ArgumentParser(description="Revalue open invoices and calculate currency movements.")
    parser.add_argument(
        "--valuation-date",
        type=date.fromisoformat,
        default=DEFAULT_VALUATION_DATE,
        metavar="YYYY-MM-DD",
        help=f"valuation date (default: {DEFAULT_VALUATION_DATE})",
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    try:
        invoice_count, currency_count = revalue(args.valuation_date)
    except (MissingQuoteError, psycopg.Error) as exc:
        logging.error("Analytics failed for %s: %s", args.valuation_date, exc)
        return 1

    logging.info(
        "Stored %d invoice valuations and %d currency movements for %s",
        invoice_count,
        currency_count,
        args.valuation_date,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
