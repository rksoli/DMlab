import csv
from datetime import UTC, date, datetime
from decimal import Context, Decimal
from io import StringIO
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

from .models import ExchangeRate

ECB_EXR = "https://data-api.ecb.europa.eu/service/data/EXR"


class EcbClient:
    def __init__(self) -> None:
        self._huf_by_period: dict[tuple[date, date], dict[date, Decimal]] = {}

    def fetch_rates(self, currency: str, start: date, end: date) -> list[ExchangeRate]:
        foreign_per_eur = self._fetch_series(currency, start, end) if currency != "EUR" else {}
        if currency != "EUR" and not foreign_per_eur:
            return []

        period = (start, end)
        if period not in self._huf_by_period:
            self._huf_by_period[period] = self._fetch_series("HUF", start, end)
        huf_per_eur = self._huf_by_period[period]
        if currency == "EUR":
            rates = huf_per_eur
        else:
            missing = foreign_per_eur.keys() - huf_per_eur.keys()
            if missing:
                raise ValueError(f"No ECB HUF/EUR observation for {currency} on {min(missing)}")
            context = Context(prec=28)
            rates = {
                day: context.divide(huf_per_eur[day], quote)
                for day, quote in foreign_per_eur.items()
            }

        fetched_at = datetime.now(UTC)
        return [
            ExchangeRate(currency_code=currency, rate_date=day, rate_huf=quote, fetched_at=fetched_at)
            for day, quote in sorted(rates.items())
        ]

    @staticmethod
    def _fetch_series(currency: str, start: date, end: date) -> dict[date, Decimal]:
        query = urlencode({
            "startPeriod": start.isoformat(),
            "endPeriod": end.isoformat(),
            "format": "csvdata",
            "detail": "dataonly",
        })
        url = f"{ECB_EXR}/D.{currency}.EUR.SP00.A?{query}"
        try:
            with urlopen(url, timeout=30) as response:
                rows = csv.DictReader(StringIO(response.read().decode("utf-8-sig"), newline=""))
        except HTTPError as exc:
            with exc:
                if exc.code == 404:
                    return {}  # ECB returns 404 for a valid range with no observations.
            raise

        if not {"TIME_PERIOD", "OBS_VALUE"}.issubset(rows.fieldnames or ()):
            raise ValueError(f"Unexpected ECB CSV columns for {currency}/EUR")
        series = {}
        for row in rows:
            if row["OBS_VALUE"] == "":
                continue
            day = date.fromisoformat(row["TIME_PERIOD"])
            quote = Decimal(row["OBS_VALUE"])
            if not start <= day <= end or day in series or not quote.is_finite() or quote <= 0:
                raise ValueError(f"Invalid ECB {currency}/EUR observation on {day}: {quote}")
            series[day] = quote
        return series
