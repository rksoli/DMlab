BEGIN;

CREATE SCHEMA ingestion;
CREATE SCHEMA analytics;

CREATE TABLE ingestion.currencies (
    code VARCHAR(3) PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE ingestion.exchange_rates (
    currency_code VARCHAR(3) NOT NULL REFERENCES ingestion.currencies (code),
    rate_date DATE NOT NULL,
    rate_huf NUMERIC NOT NULL CHECK (rate_huf > 0 AND rate_huf < 'Infinity'::NUMERIC),
    fetched_at TIMESTAMPTZ NOT NULL,
    PRIMARY KEY (currency_code, rate_date)
);

CREATE TABLE ingestion.suppliers (
    supplier_id BIGINT PRIMARY KEY,
    name TEXT NOT NULL,
    country_code VARCHAR(2) NOT NULL
);

CREATE TABLE ingestion.invoices (
    invoice_id BIGINT PRIMARY KEY,
    supplier_id BIGINT NOT NULL REFERENCES ingestion.suppliers (supplier_id),
    currency_code VARCHAR(3) NOT NULL REFERENCES ingestion.currencies (code),
    amount NUMERIC NOT NULL CHECK (amount > 0 AND amount < 'Infinity'::NUMERIC),
    issue_date DATE NOT NULL,
    due_date DATE NOT NULL CHECK (due_date >= issue_date),
    status VARCHAR NOT NULL
);

CREATE INDEX invoices_supplier_id_idx ON ingestion.invoices (supplier_id);
CREATE INDEX invoices_currency_code_idx ON ingestion.invoices (currency_code);
CREATE INDEX invoices_due_date_idx ON ingestion.invoices (due_date);

CREATE TABLE analytics.invoice_valuations (
    invoice_id BIGINT NOT NULL,
    valuation_date DATE NOT NULL,
    supplier_id BIGINT NOT NULL,
    supplier_name TEXT NOT NULL,
    currency_code VARCHAR(3) NOT NULL,
    due_date DATE NOT NULL,
    initial_rate_date DATE NOT NULL,
    current_rate_date DATE NOT NULL,
    initial_rate NUMERIC NOT NULL,
    current_rate NUMERIC NOT NULL,
    initial_value_huf NUMERIC NOT NULL,
    current_value_huf NUMERIC NOT NULL,
    fx_loss_huf NUMERIC NOT NULL,
    PRIMARY KEY (invoice_id, valuation_date)
);

CREATE TABLE analytics.currency_movements (
    currency_code VARCHAR(3) NOT NULL,
    valuation_date DATE NOT NULL,
    reference_date DATE NOT NULL,
    reference_rate NUMERIC NOT NULL,
    current_rate NUMERIC NOT NULL,
    change_pct NUMERIC NOT NULL,
    PRIMARY KEY (currency_code, valuation_date)
);

-- These admin-owned views use the owner's privileges on the source tables.
CREATE VIEW ingestion.v_invoices AS
SELECT
    invoice.invoice_id,
    invoice.supplier_id,
    supplier.name AS supplier_name,
    invoice.currency_code,
    invoice.amount,
    invoice.issue_date,
    invoice.due_date,
    invoice.status
FROM ingestion.invoices AS invoice
JOIN ingestion.suppliers AS supplier ON supplier.supplier_id = invoice.supplier_id;

CREATE VIEW ingestion.v_exchange_rates AS
SELECT currency_code, rate_date, rate_huf
FROM ingestion.exchange_rates;

GRANT USAGE ON SCHEMA ingestion TO ingestion_user, analytics_user;
GRANT USAGE ON SCHEMA analytics TO analytics_user, api_user;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    ingestion.currencies, ingestion.exchange_rates, ingestion.suppliers, ingestion.invoices
TO ingestion_user;

GRANT SELECT ON ingestion.v_invoices, ingestion.v_exchange_rates TO analytics_user;

GRANT SELECT, INSERT, UPDATE, DELETE ON
    analytics.invoice_valuations, analytics.currency_movements
TO analytics_user;

GRANT SELECT ON analytics.invoice_valuations, analytics.currency_movements TO api_user;

COMMIT;
