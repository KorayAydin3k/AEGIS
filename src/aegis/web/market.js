"use strict";
const month = document.querySelector("#month");
const panel = document.querySelector("#observations");
const statusText = document.querySelector("#status");
const retry = document.querySelector("#retry");
const numbers = new Intl.NumberFormat("en-US");
const dates = new Intl.DateTimeFormat("en-US", {month: "long", year: "numeric", timeZone: "UTC"});
const monthLabel = value => dates.format(new Date(value + "-01T00:00:00Z"));
let request;
let records = [];
const order = document.querySelector("#order");

function renderRows() {
  const key = order.value;
  const sorted = [...records].sort((a, b) =>
    (key === "institution" ? 0 : b[key] - a[key]) || a.institution.localeCompare(b.institution, "zh-Hant"));
  document.querySelector("#institutions").replaceChildren(...sorted.map(institutionRow));
}

order.addEventListener("change", renderRows);

function institutionRow(item) {
  const row = document.createElement("tr");
  const name = document.createElement("th");
  name.scope = "row";
  name.lang = "zh-Hant";
  name.textContent = item.institution;
  row.append(name);
  for (const value of [item.cards_in_circulation, item.active_cards, item.revolving_balance]) {
    row.insertCell().textContent = numbers.format(value);
  }
  return row;
}

async function load() {
  request?.abort();
  const current = new AbortController();
  request = current;
  panel.hidden = true;
  retry.hidden = true;
  statusText.textContent = "Loading market observations…";
  try {
    const query = month.value ? "?" + new URLSearchParams({month: month.value}) : "";
    const response = await fetch("/api/v1/market/taiwan-cards" + query, {signal: current.signal});
    if (!response.ok) throw new Error("Market request failed");
    const data = await response.json();
    if (current !== request) return;
    if (!month.options.length) {
      month.replaceChildren(...data.months.map(value => new Option(monthLabel(value), value)));
    }
    month.value = data.month;
    month.disabled = false;
    document.querySelector("#caption").textContent = "Institutions · " + monthLabel(data.month);
    records = data.institutions;
    renderRows();
    statusText.textContent = data.institutions.length
      ? data.institutions.length + " institution records shown · " + data.excluded_this_month + " rows excluded for this month"
      : "No institution records passed validation for this month.";
    document.querySelector("#quality").textContent = data.excluded_this_month +
      " rows excluded for the selected month. Across the full source file, " +
      data.unassigned_across_snapshot + " excluded rows could not be assigned to a month. Coverage may be incomplete.";
    document.querySelector("#fingerprint").textContent = data.csv_sha256;
    panel.hidden = false;
  } catch (error) {
    if (current !== request || error.name === "AbortError") return;
    statusText.textContent = "Market observations could not be loaded.";
    retry.hidden = false;
  }
}
month.addEventListener("change", load);
retry.addEventListener("click", load);
load();
