// Show the published portfolio report. The page adds no estimate and reads no loan data.
import {count, element, keepAddress, monthName, readAddress, strip, timeline, writeAddress} from "./figures.js";
import {stage} from "./stage.js";
import {flow} from "./flow.js";

const REPORT_URL = "/api/v1/research/reports/portfolio-auto";
const REPORT_ID = "portfolio-auto";
// A report with any other content is withheld. Update this value together with the report.
const REPORT_SHA256 = "a996d0e62051ef2e114f3f6a36502d23c71a241924cca9877db2e4222416cd8d";

const groups = [["0", "0 days"], ["1-30", "1–30 days"], ["31-60", "31–60 days"], ["61-90", "61–90 days"], ["91+", "91+ days"]];
const moves = [["improved", "Improved"], ["same", "Same group"], ["one_bucket_worse", "One group worse"],
  ["two_or_more_worse", "Two or more groups worse"], ["charged_off", "Charged off"], ["closed", "Closed"], ["not_given", "Not reported"]];
// The report stores 0.0 for these moves, although no loan could make them.
const impossible = {"0": ["improved"], "61-90": ["two_or_more_worse"], "91+": ["one_bucket_worse", "two_or_more_worse"]};
const measures = [
  ["Charge-off rate", row => row.charge_off_rate_percent, 2],
  ["Net loss rate", row => row.net_loss_rate_percent, 2],
  ...groups.map(([key, label]) => [label, row => row.delinquency.percent[key], 1]),
  ["Status not reported", row => row.status_not_given, 1]
];

const find = selector => document.querySelector(selector);
const million = value => "$" + (value / 1e6).toFixed(1) + " million";

// A withheld share arrives as text such as "below 50 loans" and stays text.
function percent(value, digits) {
  if (Number.isFinite(value)) return value.toFixed(digits) + "%";
  return typeof value === "string" ? value[0].toUpperCase() + value.slice(1) : "Not available";
}

function points(from, to, digits) {
  if (!Number.isFinite(from) || !Number.isFinite(to)) return "Not available";
  const scale = 10 ** digits;
  const change = Math.round(to * scale) - Math.round(from * scale);
  return (change > 0 ? "+" : change < 0 ? "−" : "") + (Math.abs(change) / scale).toFixed(digits) + " pp";
}

// link(row, column) names what a row or cell shows, so the page can mark it together with the drawings.
function fillTable(id, rows, link = () => "") {
  find(id).tBodies[0].replaceChildren(...rows.map((cells, r) => {
    const row = element("tr");
    if (link(r)) row.dataset.link = link(r);
    cells.forEach((text, i) => {
      const cell = element(i ? "td" : "th", text);
      if (!i) cell.scope = "row";
      if (link(r, i)) cell.dataset.link = link(r, i);
      if (/^(Not a|Combined$|Below|None)/.test(text)) cell.className = "no-value";
      row.append(cell);
    });
    return row;
  }));
}

function definitions(target, entries) {
  target.replaceChildren(...entries.map(([term, value]) => {
    const line = element("div");
    line.append(element("dt", term), element("dd", value));
    return line;
  }));
}

function selectRow(table, index) {
  Array.from(find(table).tBodies[0].rows, (row, i) => row.classList.toggle("selected", i === index));
}

function showOverview(report, months) {
  const rows = report.monthly;
  find("#scope").textContent = `${report.pool} · ${monthName(months[0])} to ${monthName(months.at(-1))} · Amounts in ${report.currency}`;
  fillTable("#overview-table", rows.map(row => [row.month, row.filed, count(row.active_balance), count(row.active_loans),
    count(row.loans_in_file), count(row.charged_off), count(row.charged_off_loans), count(row.recovered), count(row.recovered_loans),
    percent(row.charge_off_rate_percent, 2), percent(row.net_loss_rate_percent, 2),
    Number.isFinite(row.balance_not_given_rounded) ? count(row.balance_not_given_rounded) : percent(row.balance_not_given_rounded)]), (r, i) => i === undefined ? "month:" + months[r] : "");
  return {choose(index) {
    const row = rows[index];
    find("#kpis").replaceChildren(...[
      ["Active balance", million(row.active_balance), count(row.active_loans) + " active loans"],
      ["Charge-off rate", percent(row.charge_off_rate_percent, 2), million(row.charged_off) + " charged off"],
      ["Recovered", million(row.recovered), count(row.recovered_loans) + " loans with a recovery"],
      ["Net loss rate", percent(row.net_loss_rate_percent, 2), "Charge-offs minus recoveries"]
    ].map(([label, value, detail]) => {
      const card = element("div", undefined, "kpi");
      card.append(element("small", label), element("b", value), element("span", detail));
      return card;
    }));
    selectRow("#overview-table", index);
  }};
}

function showSource(report, digest) {
  const rows = report.monthly;
  definitions(find("#source-fields"), [["Pool", report.pool],
    ["Reporting period", monthName(rows[0].month) + " to " + monthName(rows.at(-1).month)],
    ["Filed", rows[0].filed + " to " + rows.at(-1).filed],
    ["Smallest group shown", report.minimum_loans + " loans"],
    ["Report", "reports/portfolio-auto.json"], ["Report SHA-256", digest],
    ["Source manifest SHA-256", report.source_manifest_sha256]]);
  find("#source-notes").replaceChildren(...report.notes.map(note => element("li", note)));
}

function showDelinquency(report, months, onMonth) {
  const rows = report.monthly, readout = find("#delinquency-readout");
  fillTable("#delinquency-table", rows.map(row => [row.month, ...groups.map(([key]) => percent(row.delinquency.percent[key], 1)),
    percent(row.status_not_given, 1)]), (r, i) => i === undefined ? "month:" + months[r] : groups[i - 1] ? "group:" + groups[i - 1][0] : "");
  [...find("#delinquency-table").tHead.rows[0].cells].forEach((cell, i) => { if (groups[i - 1]) cell.dataset.link = "group:" + groups[i - 1][0]; });
  let alone = null;
  const chart = stage(find("#delinquency-chart"), {months, bands: groups.map(([key, label]) => ({key, label})),
    rows: rows.map(row => row.delinquency.percent), format: value => percent(value, 1), table: "delinquency-table",
    label: "Balance shares of five delinquency groups by month", onMonth, onBand: isolate});
  const values = [];
  readout.replaceChildren(...groups.map(([key, label], k) => {
    const line = element("div"), term = element("dt"), button = element("button", label), value = element("dd");
    line.dataset.link = "group:" + key;
    button.type = "button";
    button.style.setProperty("--swatch", `var(--late-${k})`);
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => isolate(alone === k ? null : k));
    term.append(button);
    line.append(term, value);
    values.push(value);
    return line;
  }));
  const unknown = element("div", undefined, "unknown");
  values.push(element("dd"));
  unknown.append(element("dt", "Status not reported"), values.at(-1));
  readout.append(unknown);
  function isolate(k, save = true) {
    alone = k;
    if (save) keepAddress("group", k === null ? null : groups[k][0]);
    readout.querySelectorAll("button").forEach((button, i) => button.setAttribute("aria-pressed", String(i === k)));
    chart.isolate(k);
  }
  return {pair: chart.pair, view: chart.show, group: isolate, choose(index) {
    const row = rows[index];
    groups.forEach(([key], k) => { values[k].textContent = percent(row.delinquency.percent[key], 1); });
    values.at(-1).textContent = percent(row.status_not_given, 1);
    selectRow("#delinquency-table", index);
    chart.choose(index);
  }};
}

function showMigration(report) {
  const names = Object.fromEntries(moves);
  fillTable("#migration-table", groups.map(([key, label]) => {
    const {loan_months_rounded: loans, shares: {percent: shares, combined}} = report.transitions[key];
    return [label, count(loans), ...moves.map(([move]) => impossible[key]?.includes(move) ? "Not applicable" :
      shares[move] === null ? "Combined" : percent(shares[move], 1)),
      combined ? combined.members.map(move => names[move]).join(" + ") + ": " + percent(combined.percent, 1) : "None"];
  }), (r, i) => i === undefined ? "group:" + groups[r][0] : "");
  const tones = {improved: "move-better", same: "move-same", one_bucket_worse: "move-worse", two_or_more_worse: "move-worst",
    charged_off: "move-loss", closed: "move-quiet", not_given: "move-quiet"};
  const outcomes = groups.map(([key]) => {
    const {percent: shares, combined} = report.transitions[key].shares, list = [];
    for (const [move, name] of moves) {
      if (impossible[key]?.includes(move)) list.push({key: move, name, text: "Not applicable", value: null});
      else if (Number.isFinite(shares[move])) list.push({key: move, name, text: percent(shares[move], 1), value: shares[move], tone: tones[move]});
      else if (combined?.members[0] === move) list.push({key: combined.members.join("+"), joint: true, value: combined.percent,
        text: percent(combined.percent, 1) + " combined", name: combined.members.map(member => names[member]).join(" + ")});
    }
    return list;
  });
  const draw = flow(find("#migration-flow"), {outcomes, label: "Status one month later for the selected starting group", table: "migration-table"});
  const buttons = groups.map(([key, label], k) => {
    const button = element("button", label);
    button.type = "button";
    button.style.setProperty("--swatch", `var(--late-${k})`);
    button.dataset.link = "group:" + key;
    button.append(element("small", count(report.transitions[key].loan_months_rounded) + " loan-months, rounded to 100"));
    button.addEventListener("click", () => choose(k));
    return button;
  });
  find("#migration-groups").replaceChildren(...buttons);
  function choose(k) {
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(i === k)));
    find("#migration-caption").textContent = "Status one month later · starting group " + groups[k][1];
    selectRow("#migration-table", k);
    draw(k);
  }
  choose(1);
}

function showHistory(report, months, onMonth, onPair) {
  const rows = report.monthly;
  const baseline = find("#baseline"), comparison = find("#comparison"), measure = find("#measure");
  const balance = strip(find("#balance-chart"), {months, table: "overview-table", label: "Active balance by month", onMonth});
  balance.draw({maximum: 350, step: 100, series: [{values: rows.map(row => row.active_balance / 1e6), format: value => million(value * 1e6), bars: true}]});
  const rate = value => percent(value, 2);
  const rates = strip(find("#rate-chart"), {months, table: "overview-table", label: "Charge-off rate and net loss rate by month", onMonth});
  rates.draw({maximum: 3, step: 1, series: [{values: rows.map(row => row.charge_off_rate_percent), format: rate, name: "Charge-off rate"},
    {values: rows.map(row => row.net_loss_rate_percent), format: rate, name: "Net loss rate", className: "second"}]});
  const history = strip(find("#history-chart"), {months, table: "history-table", label: "", onMonth});
  const charts = [balance, rates, history];
  for (const select of [baseline, comparison]) select.replaceChildren(...months.map(month => new Option(monthName(month), month)));
  // The first month has no rate, so the second is the first complete one.
  baseline.selectedIndex = 1;
  comparison.selectedIndex = months.length - 1;
  measure.replaceChildren(...measures.map(([label], i) => new Option(label, i)));
  let chosen = 0;
  function inspect() {
    const [, read, digits] = measures[measure.value], row = rows[chosen];
    find("#history-reading").textContent = monthName(row.month) + " · " + percent(read(row), digits);
    selectRow("#history-table", chosen);
  }
  function update() {
    const from = rows[baseline.selectedIndex], to = rows[comparison.selectedIndex];
    find("#baseline-head").textContent = monthName(from.month);
    find("#comparison-head").textContent = monthName(to.month);
    fillTable("#difference-table", measures.map(([label, read, digits]) =>
      [label, percent(read(from), digits), percent(read(to), digits), points(read(from), read(to), digits)]),
      (r, i) => i === undefined && groups[r - 2] ? "group:" + groups[r - 2][0] : "");
    const [label, read, digits] = measures[measure.value], values = rows.map(read);
    fillTable("#history-table", rows.map(row => [row.month, percent(read(row), digits), points(read(from), read(row), digits)]), (r, i) => i === undefined ? "month:" + months[r] : "");
    find("#history-caption").textContent = label + ", %";
    find("#history-table-caption").textContent = label + " by month. Baseline: " + monthName(from.month);
    const highest = Math.max(...values.filter(Number.isFinite));
    const step = [1, 2, 5, 10, 20].find(size => size * 5 >= highest);
    history.draw({label: label + " by month", maximum: step * Math.ceil(highest / step), step, series: [{values, format: value => percent(value, digits)}]});
    inspect();
  }
  measure.addEventListener("change", update);
  for (const select of [baseline, comparison]) select.addEventListener("change", () => {
    update();
    onPair([baseline.selectedIndex, comparison.selectedIndex]);
  });
  update();
  return {
    choose(index) { chosen = index; charts.forEach(chart => chart.choose(index)); inspect(); },
    pair(pair) {
      charts.forEach(chart => chart.pair(pair));
      if (!pair) return;
      [baseline.selectedIndex, comparison.selectedIndex] = pair;
      update();
    }
  };
}

// One month moves every figure, chart and table row on the page.
function connect(report, months) {
  const address = readAddress(months);
  let month = address.month < 0 ? months.length - 1 : address.month, pair = address.pair, ruler;
  const choose = value => ruler.choose(value);
  const comparePair = next => { ruler.compare(next); showPair(next); };
  const views = [showOverview(report, months), showDelinquency(report, months, choose), showHistory(report, months, choose, comparePair)];
  function showMonth(value, save = true) {
    month = value;
    views.forEach(view => view.choose(value));
    if (save) writeAddress(months, month, pair);
  }
  function showPair(next, save = true) {
    pair = next;
    views.forEach(view => view.pair?.(next));
    if (save) writeAddress(months, month, pair);
  }
  ruler = timeline(find("#timeline"), {months, label: "Inspect month", month, pair, comparable: true, onMonth: showMonth, onPair: showPair});
  showMonth(month, false);
  if (pair) showPair(pair, false);
  window.onhashchange = () => {
    const next = readAddress(months);
    if (next.month >= 0) choose(next.month);
    if (next.pair) comparePair(next.pair);
    extras();
  };
  // The command bar can ask for a group, a view or playback.
  function extras() {
    const asked = new URLSearchParams(location.hash.slice(1)), group = groups.findIndex(([key]) => key === asked.get("group"));
    if (group >= 0) views[1].group(group, false);
    if (asked.get("view")) views[1].view(asked.get("view"), false);
    if (asked.get("play")) { keepAddress("play", null); find(".timeline-play").click(); }
    if (group >= 0 || asked.get("view")) find("#delinquency-title").scrollIntoView({block: "center"});
  }
  extras();
}

async function load() {
  const status = find("#status"), retry = find("#retry");
  retry.hidden = true;
  status.hidden = false;
  status.textContent = "Loading the published report…";
  try {
    const response = await fetch(REPORT_URL, {cache: "no-cache", signal: AbortSignal.timeout(15000)});
    if (!response.ok) throw Error("The published report is unavailable.");
    const bytes = await response.arrayBuffer();
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes));
    const digest = Array.from(hash, byte => byte.toString(16).padStart(2, "0")).join("");
    const report = JSON.parse(new TextDecoder().decode(bytes));
    if (report?.report_id !== REPORT_ID) throw Error("The response is not the auto portfolio report.");
    if (digest !== REPORT_SHA256) throw Error("The report differs from the verified version.");
    const months = report.monthly.map(row => row.month);
    find("#report").hidden = false;
    showSource(report, digest);
    connect(report, months);
    showMigration(report);
    status.hidden = true;
    if (location.hash.length > 1 && !location.hash.includes("=")) document.getElementById(location.hash.slice(1))?.scrollIntoView();
  } catch (error) {
    find("#report").hidden = true;
    status.textContent = (error.name === "Error" ? error.message : "The published report could not be read.") + " No figures are shown.";
    retry.hidden = false;
  }
}
find("#retry").addEventListener("click", load);
load();
