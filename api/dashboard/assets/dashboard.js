"use strict";

const moneyOptions = {
    style: "currency", currency: "HUF", currencyDisplay: "code",
    minimumFractionDigits: 2, maximumFractionDigits: 2,
};
const money = new Intl.NumberFormat("en-GB", moneyOptions);
const loss = new Intl.NumberFormat("en-GB", { ...moneyOptions, signDisplay: "exceptZero" });
const count = new Intl.NumberFormat("en-GB");
const rate = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 6 });
const change = new Intl.NumberFormat("en-GB", {
    minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero",
});

const valuation = document.querySelector("#valuation-date");
const currency = document.querySelector("#currency");
const grouping = document.querySelector("#grouping");
const paymentViews = document.querySelector("#payment-views");
const paymentPeriod = document.querySelector("#payment-period");
const currencyCodes = new Set();
let valuationDate;

function resultRegion(id, name) {
    const section = document.getElementById(id);
    return {
        name,
        status: section.querySelector(".result-status"),
        content: section.querySelector("[data-result]"),
        rows: section.querySelector("tbody"),
    };
}

const exposure = resultRegion("exposure", "exposure");
const ranking = resultRegion("ranking", "FX loss ranking");
const movements = resultRegion("movements", "currency movements");
const payments = resultRegion("payments", "payments");

function showStatus(region, state, message) {
    region.status.dataset.state = state;
    region.status.textContent = message;
    region.status.hidden = !message;
}

async function loadResult(region, path, parameters, render) {
    region.request?.abort();
    const request = new AbortController();
    region.request = request;
    region.content.hidden = true;
    showStatus(region, "loading", `Loading ${region.name}…`);

    const url = new URL(path, window.location.origin);
    if (valuationDate) url.searchParams.set("valuation_date", valuationDate);
    for (const [name, value] of Object.entries(parameters)) url.searchParams.set(name, value);

    try {
        const response = await fetch(url, { signal: request.signal, cache: "no-store" });
        if (!response.ok) {
            const body = await response.json().catch(() => null);
            const detail = typeof body?.detail === "string" ? body.detail : `HTTP ${response.status}`;
            throw new Error(detail);
        }
        const result = await response.json();
        if (request.signal.aborted) return null;

        const emptyMessage = render(result);
        showStatus(region, emptyMessage ? "empty" : "ready", emptyMessage);
        region.content.hidden = Boolean(emptyMessage) && region !== exposure;
        return result;
    } catch (error) {
        if (!request.signal.aborted) {
            showStatus(region, "error", `Could not load ${region.name}. ${error.message}`);
        }
        return null;
    }
}

function lossClass(value) {
    const amount = Number(value);
    if (amount > 0) return "loss";
    if (amount < 0) return "saving";
    return "";
}

function setRows(region, items, cells) {
    const fragment = document.createDocumentFragment();
    for (const item of items) {
        const row = fragment.appendChild(document.createElement("tr"));
        for (const [value, className = ""] of cells(item)) {
            const cell = row.insertCell();
            cell.textContent = value;
            cell.className = className;
        }
    }
    region.rows.replaceChildren(fragment);
}

function addCurrencies(items) {
    const previousSize = currencyCodes.size;
    for (const item of items) currencyCodes.add(item.currency_code);
    if (currencyCodes.size === previousSize) return;

    const selected = currency.value;
    const options = [...currencyCodes].sort().map(code => new Option(code, code));
    currency.replaceChildren(new Option("All currencies", ""), ...options);
    currency.value = selected;
    currency.disabled = false;
}

function loadExposure() {
    const selected = currency.value;
    return loadResult(exposure, "/exposure", selected ? { currency_code: selected } : {}, result => {
        document.querySelector("#current-value").textContent = money.format(result.current_value_huf);
        const totalLoss = document.querySelector("#total-loss");
        totalLoss.textContent = loss.format(result.fx_loss_huf);
        totalLoss.className = lossClass(result.fx_loss_huf);
        document.querySelector("#invoice-count").textContent = count.format(result.open_invoice_count);
        return result.open_invoice_count === 0 ? "No open invoices for this selection." : "";
    });
}

function loadRanking() {
    const group = grouping.value;
    const byCurrency = group === "currency";
    return loadResult(ranking, `/fx-loss/by-${group}`, {}, ({ items }) => {
        if (byCurrency) addCurrencies(items);
        document.querySelector("#rank-group").textContent = byCurrency ? "Currency" : "Supplier";
        setRows(ranking, items, item => [
            [byCurrency ? item.currency_code : item.supplier_name],
            [loss.format(item.fx_loss_huf), `numeric ${lossClass(item.fx_loss_huf)}`],
        ]);
        return items.length ? "" : "No FX loss results for this valuation.";
    });
}

function loadMovements() {
    return loadResult(movements, "/currency-movements", {}, ({ items }) => {
        addCurrencies(items);
        setRows(movements, items, item => [
            [item.currency_code],
            [item.reference_date, "date"],
            [rate.format(item.reference_rate), "numeric"],
            [rate.format(item.current_rate), "numeric"],
            [`${change.format(item.change_pct)}%`, "numeric"],
        ]);
        return items.length ? "" : "No five-day FX movements for this valuation.";
    });
}

function loadPayments(view) {
    const overdue = view === "overdue";
    const path = overdue ? "/payments/overdue" : "/payments/upcoming";
    const parameters = overdue ? {} : { window_days: view };
    paymentPeriod.textContent = overdue
        ? "Open invoices due before the valuation date."
        : `Next ${view} days, including the valuation date.`;
    return loadResult(payments, path, parameters, ({ items }) => {
        setRows(payments, items, item => [
            [item.due_date, "date"],
            [item.supplier_name],
            [item.currency_code],
            [money.format(item.current_value_huf), "numeric"],
        ]);
        if (items.length) return "";
        return overdue ? "No overdue payments for this valuation." : "No payments due in this window.";
    });
}

async function initialize() {
    const initialExposure = await loadExposure();
    if (!initialExposure) {
        for (const region of [ranking, movements, payments]) {
            showStatus(region, "error", "Valuation unavailable. Reload the page to try again.");
        }
        return;
    }

    valuationDate = initialExposure.valuation_date;
    valuation.dateTime = valuationDate;
    valuation.textContent = valuationDate;
    grouping.disabled = false;
    paymentViews.disabled = false;

    currency.addEventListener("change", loadExposure);
    grouping.addEventListener("change", loadRanking);
    paymentViews.addEventListener("click", event => {
        const selected = event.target.closest("button");
        if (!selected) return;
        for (const button of paymentViews.querySelectorAll("button")) {
            button.setAttribute("aria-pressed", button === selected);
        }
        loadPayments(selected.value);
    });

    loadRanking();
    loadMovements();
    loadPayments(paymentViews.querySelector('[aria-pressed="true"]').value);
}

initialize();
