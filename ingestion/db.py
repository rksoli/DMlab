from datetime import date
from typing import Sequence

from pydantic import BaseModel
from sqlalchemy import (
    BigInteger,
    Column,
    Date,
    DateTime,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    create_engine,
    func,
    or_,
    select,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine

from .models import Currency, ExchangeRate, Invoice, Supplier

metadata = MetaData(schema="ingestion")
currencies = Table(
    "currencies", metadata,
    Column("code", String(3), primary_key=True),
    Column("name", Text),
)
exchange_rates = Table(
    "exchange_rates", metadata,
    Column("currency_code", String(3), primary_key=True),
    Column("rate_date", Date, primary_key=True),
    Column("rate_huf", Numeric),
    Column("fetched_at", DateTime(timezone=True)),
)
suppliers = Table(
    "suppliers", metadata,
    Column("supplier_id", BigInteger, primary_key=True),
    Column("name", Text),
    Column("country_code", String(2)),
)
invoices = Table(
    "invoices", metadata,
    Column("invoice_id", BigInteger, primary_key=True),
    Column("supplier_id", BigInteger),
    Column("currency_code", String(3)),
    Column("amount", Numeric),
    Column("issue_date", Date),
    Column("due_date", Date),
    Column("status", String),
)


def connect() -> Engine:
    # An empty connection URL lets psycopg use the libpq PG* environment variables.
    return create_engine("postgresql+psycopg://")


def latest_rate_dates(engine: Engine) -> dict[str, date]:
    statement = select(exchange_rates.c.currency_code, func.max(exchange_rates.c.rate_date))
    with engine.connect() as connection:
        return dict(connection.execute(statement.group_by(exchange_rates.c.currency_code)).tuples().all())


def store_batch(
    engine: Engine,
    *,
    currency_rows: Sequence[Currency],
    rates: Sequence[ExchangeRate],
    supplier_rows: Sequence[Supplier] = (),
    invoice_rows: Sequence[Invoice] = (),
) -> None:
    with engine.begin() as connection:
        _upsert(connection, currencies, currency_rows)
        _upsert(connection, exchange_rates, rates)
        _upsert(connection, suppliers, supplier_rows)
        _upsert(connection, invoices, invoice_rows)


def _upsert(connection: Connection, table: Table, records: Sequence[BaseModel]) -> None:
    if not records:
        return
    statement = insert(table)
    values = {column.name: statement.excluded[column.name] for column in table.c if not column.primary_key}
    changes = [table.c[name] != value for name, value in values.items() if name != "fetched_at"]
    statement = statement.on_conflict_do_update(
        index_elements=list(table.primary_key.columns),
        set_=values,
        where=or_(*changes),
    )
    connection.execute(statement, [record.model_dump() for record in records])
