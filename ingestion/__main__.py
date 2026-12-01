import argparse
import logging
from datetime import date

from pydantic import ValidationError

from .config import DEFAULT_END, DEFAULT_REFERENCE_DATE, DEFAULT_START, DateRange
from .db import connect
from .pipeline import run
from .rates import EcbClient


def main() -> None:
    parser = argparse.ArgumentParser(description="Load ECB exchange rates and the synthetic invoice sample.")
    commands = parser.add_subparsers(dest="command")
    load = commands.add_parser("load", help="Load new quotes and generate the invoice sample (default)")
    load.add_argument("--start-date", type=date.fromisoformat, default=DEFAULT_START, metavar="YYYY-MM-DD")
    load.add_argument("--end-date", type=date.fromisoformat, default=DEFAULT_END, metavar="YYYY-MM-DD")
    load.add_argument(
        "--reference-date",
        type=date.fromisoformat,
        default=DEFAULT_REFERENCE_DATE,
        metavar="YYYY-MM-DD",
        help="as-of date for invoice generation",
    )
    backfill = commands.add_parser("backfill", help="Reload rates for the supplied inclusive dates")
    backfill.add_argument("--start-date", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    backfill.add_argument("--end-date", type=date.fromisoformat, required=True, metavar="YYYY-MM-DD")
    parser.set_defaults(start_date=DEFAULT_START, end_date=DEFAULT_END, reference_date=DEFAULT_REFERENCE_DATE)
    backfill.set_defaults(reference_date=None)
    args = parser.parse_args()
    try:
        dates = DateRange(start=args.start_date, end=args.end_date)
    except ValidationError as exc:
        parser.error(str(exc))

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    engine = connect()
    try:
        run(engine, EcbClient(), dates, reference_date=args.reference_date)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
