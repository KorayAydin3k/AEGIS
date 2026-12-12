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

function showLeaders(sorted, key) {
  const panel = document.querySelector("#leaders");
  panel.hidden = !sorted.length || key === "institution";
  if (panel.hidden) return;
  const label = key === "revolving_balance" ? "Revolving balance · TWD million" :
    key === "active_cards" ? "Active cards" : "Cards in circulation";
  document.querySelector("#leaders-title").textContent = label + " · " + monthLabel(month.value);
  const maximum = sorted[0][key];
  const buttons = sorted.slice(0, 5).map(item => {
    const button = document.createElement("button");
    button.type = "button";
    const name = document.createElement("span");
    name.lang = "zh-Hant";
    name.textContent = item.institution;
    const track = document.createElement("span");
    const bar = document.createElement("i");
    bar.style.width = (maximum ? 100 * item[key] / maximum : 0) + "%";
    track.append(bar);
    const value = document.createElement("b");
    value.textContent = numbers.format(item[key]);
    button.append(name, track, value);
    button.addEventListener("click", () => {
      historyName.selectedIndex = records.indexOf(item);
      if (historyPanel.open) loadHistory();
      else historyPanel.open = true;
      historyName.focus({preventScroll: true});
      historyPanel.scrollIntoView({block: "start"});
    });
    return button;
  });
  document.querySelector("#leader-rows").replaceChildren(...buttons);
}

function renderRows() {
  const key = order.value;
  const sorted = [...records].sort((a, b) =>
    (key === "institution" ? 0 : b[key] - a[key]) || a.institution.localeCompare(b.institution, "zh-Hant"));
  showLeaders(sorted, key);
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
  historyRequest?.abort();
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
    historyName.replaceChildren(...records.map((r,i) => new Option(r.institution, i)));
    if (historyPanel.open) loadHistory();
    renderRows();
    statusText.textContent = data.institutions.length
      ? data.institutions.length + " institution records shown · " + data.excluded_this_month + " rows excluded for this month"
      : "No institution records passed validation for this month.";
    document.querySelector("#quality").textContent =
      numbers.format(data.accepted_rows) + " of " + numbers.format(data.source_rows) +
      " source rows accepted across " + numbers.format(data.months.length) + " observation months. " +
      data.excluded_this_month +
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
const historyPanel = document.querySelector("#history");
const historyName = document.querySelector("#history-name");
const historyTable = document.querySelector("#history-table");
const historyStatus = document.querySelector("#history-status");
let historyRequest;

async function loadHistory() {
  historyRequest?.abort();
  const current = new AbortController();
  historyRequest = current;
  historyTable.hidden = true;
  const institution = records[historyName.selectedIndex];
  if (!institution) {
    historyStatus.textContent = "No institution available for this month.";
    return;
  }
  historyStatus.textContent = "Loading institution history…";
  try {
    const query = new URLSearchParams({kind: institution.institution_type, institution: institution.institution});
    const response = await fetch("/api/v1/market/taiwan-cards/history?" + query, {signal: current.signal});
    if (!response.ok) throw Error();
    const {observations} = await response.json();
    if (current.signal.aborted) return;
    historyTable.tBodies[0].replaceChildren(...observations.slice().reverse().map(item => {
      const row = document.createElement("tr");
      const date = document.createElement("th");
      date.scope = "row";
      date.textContent = item.month;
      row.append(date);
      for (const key of ["cards_in_circulation", "active_cards", "revolving_balance"]) {
        row.insertCell().textContent = numbers.format(item[key]);
      }
      return row;
    }));
    historyStatus.textContent = observations.length + " accepted months in the full snapshot. Months without accepted observations are omitted.";
    historyTable.hidden = !observations.length;
  } catch {
    if (!current.signal.aborted) historyStatus.textContent = "History unavailable. Reopen this section to retry.";
  }
}
historyPanel.addEventListener("toggle", () => { if (historyPanel.open) loadHistory(); });
historyName.addEventListener("change", loadHistory);
load();
