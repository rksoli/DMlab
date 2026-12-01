from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from psycopg.rows import DictRow, dict_row

from . import models, queries

app = FastAPI(
    title="FX Risk API",
    description=(
        "Read published FX risk results and open invoice obligations. "
        "Monetary values, exchange rates and percentage changes are exact decimal strings."
    ),
    responses={
        404: {"model": models.ValuationNotFound, "description": "No published snapshot for the valuation date."},
    },
)

dashboard_dir = Path(__file__).with_name("dashboard")
app.mount("/dashboard/assets", StaticFiles(directory=dashboard_dir / "assets"), name="dashboard-assets")


@app.get("/dashboard", include_in_schema=False)
def get_dashboard() -> FileResponse:
    return FileResponse(dashboard_dir / "index.html", media_type="text/html")


@dataclass(frozen=True)
class Snapshot:
    connection: psycopg.Connection[DictRow]
    valuation_date: date


def get_snapshot(
    valuation_date: Annotated[
        date | None, Query(description="Published valuation date. Defaults to the latest published date.")
    ] = None,
) -> Iterator[Snapshot]:
    # libpq uses the PG* settings provided by the API service.
    with psycopg.connect(row_factory=dict_row) as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        resolved = queries.resolve_valuation(connection, valuation_date)
        if resolved is None:
            if valuation_date is None:
                raise HTTPException(status_code=404, detail="No published valuation is available.")
            raise HTTPException(status_code=404, detail=f"No published valuation for {valuation_date}.")
        yield Snapshot(connection, resolved)


PublishedSnapshot = Annotated[Snapshot, Depends(get_snapshot)]


@app.get("/exposure", response_model=models.Exposure, tags=["Exposure"], summary="Get total HUF exposure")
def get_exposure(
    snapshot: PublishedSnapshot,
    currency_code: Annotated[
        str | None, Query(pattern=r"^[A-Z]{3}$", description="Filter by a three-letter currency code, such as EUR.")
    ] = None,
):
    """Sum current HUF values and FX losses for open invoices, including overdue invoices."""
    totals, = snapshot.connection.execute(
        queries.EXPOSURE, {"valuation_date": snapshot.valuation_date, "currency_code": currency_code}
    )
    return {"valuation_date": snapshot.valuation_date, "currency_code": currency_code, **totals}


@app.get("/fx-loss/by-supplier", response_model=models.SupplierLosses, tags=["FX loss"])
def get_supplier_losses(snapshot: PublishedSnapshot):
    """Rank suppliers by total FX loss in HUF, with the largest loss first."""
    rows = snapshot.connection.execute(queries.SUPPLIER_LOSSES, {"valuation_date": snapshot.valuation_date})
    return {"valuation_date": snapshot.valuation_date, "items": rows.fetchall()}


@app.get("/fx-loss/by-currency", response_model=models.CurrencyLosses, tags=["FX loss"])
def get_currency_losses(snapshot: PublishedSnapshot):
    """Rank currencies by total FX loss in HUF, with the largest loss first."""
    rows = snapshot.connection.execute(queries.CURRENCY_LOSSES, {"valuation_date": snapshot.valuation_date})
    return {"valuation_date": snapshot.valuation_date, "items": rows.fetchall()}


@app.get("/currency-movements", response_model=models.CurrencyMovements, tags=["FX movements"])
def get_currency_movements(snapshot: PublishedSnapshot):
    """List the published five-trading-day exchange rate movements by currency code."""
    rows = snapshot.connection.execute(queries.CURRENCY_MOVEMENTS, {"valuation_date": snapshot.valuation_date})
    return {"valuation_date": snapshot.valuation_date, "items": rows.fetchall()}


@app.get("/payments/upcoming", response_model=models.UpcomingPayments, tags=["Payments"])
def get_upcoming_payments(
    snapshot: PublishedSnapshot,
    window_days: Annotated[
        int, Query(ge=1, description="Calendar days from the valuation date, inclusive. For example, 7, 14 or 30.")
    ] = 30,
):
    """List open payments due from the valuation date through window_days − 1 days later, ordered by due date."""
    rows = snapshot.connection.execute(
        queries.UPCOMING_PAYMENTS, {"valuation_date": snapshot.valuation_date, "window_days": window_days}
    )
    return {"valuation_date": snapshot.valuation_date, "window_days": window_days, "items": rows.fetchall()}


@app.get("/payments/overdue", response_model=models.Payments, tags=["Payments"])
def get_overdue_payments(snapshot: PublishedSnapshot):
    """List open payments due before the valuation date, ordered by due date."""
    rows = snapshot.connection.execute(queries.OVERDUE_PAYMENTS, {"valuation_date": snapshot.valuation_date})
    return {"valuation_date": snapshot.valuation_date, "items": rows.fetchall()}
