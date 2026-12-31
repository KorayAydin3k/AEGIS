// Show the published concentration report. The page adds no estimate and reads no loan data.
import {count, element, keepAddress, monthName, readAddress, strip, timeline, writeAddress} from "./figures.js";
import "./link.js";
import {core, stateName, stateNames, tileMap} from "./places.js";

const REPORT_URL = "/api/v1/research/reports/portfolio-concentration";
const REPORT_ID = "portfolio-concentration";
// A report with any other content is withheld. Update this value together with the report.
const REPORT_SHA256 = "ce49bcf25ecc30e0ab4dc5fbcb1130460fed16eac198786cae23c288d8d7b527";

const find = selector => document.querySelector(selector);
// The report holds null for a withheld top 5, top 10 or largest-loans figure.
const available = (value, format) => value === null ? "Not available" : format(value);
const percent = value => available(value, number => number.toFixed(1) + "%");
const million = value => "$" + (value / 1e6).toFixed(1) + " million";

function fillTable(id, rows) {
  const body = find(id).tBodies[0];
  body.replaceChildren(...rows.map(([name, ...values]) => {
    const row = element("tr"), head = element("th", name);
    head.scope = "row";
    row.append(head, ...values.map(value => {
      const cell = element("td");
      cell.append(value);
      return cell;
    }));
    return row;
  }));
  return [...body.rows];
}

// The text beside each bar holds the same value, so the bar is hidden from screen readers.
function shareBar(value, largest) {
  const box = element("div", undefined, "share"), track = element("div"), bar = element("div", undefined, "share-bar");
  track.setAttribute("aria-hidden", "true");
  bar.style.width = value / largest * 100 + "%";
  track.append(bar);
  box.append(element("span", percent(value)), track);
  return box;
}

// The drawing and the table hold the same groups. A choice in one marks the other.
function showDimension(name, groups) {
  const largest = Math.max(...groups.map(row => row.share_percent)), isState = name === "state";
  const title = row => isState ? stateName(row.group) : row.group;
  const describe = row => ({name: title(row), share: percent(row.share_percent), loans: count(row.loans_rounded) + " loans, rounded to the nearest 50"});
  const rows = fillTable(`#${name}-table`, groups.map(row => [title(row), shareBar(row.share_percent, largest), count(row.loans_rounded)]));
  const listed = groups.filter(row => row.group !== "Other");
  const draw = isState ? tileMap(find("#state-map"), {groups: listed, other: groups.find(row => row.group === "Other"), describe, onChoose: code => choose(groups.findIndex(row => row.group === code))})
    : core(find(`#${name}-core`), {groups, describe, label: find(`#${name}-title`).textContent + ", share of the active balance", onChoose: choose});
  function choose(i, save = true) {
    const {name: text, share, loans} = describe(groups[i]);
    find(`#${name}-choice`).replaceChildren(element("span", text), element("b", share), element("small", loans));
    rows.forEach((row, k) => row.classList.toggle("selected", k === i));
    draw(isState ? groups[i].group : i);
    if (!isState || !save) return;
    const box = rows[i].closest(".scroll");
    box.scrollTop = rows[i].offsetTop - box.clientHeight / 2;
    keepAddress("state", groups[i].group);
  }
  rows.forEach((row, i) => {
    row.dataset.link = name + ":" + groups[i].group;
    row.classList.toggle("other", groups[i].group === "Other");
    row.addEventListener("click", () => choose(i));
  });
  if (isState) {
    const other = groups.find(row => row.group === "Other");
    if (other) find("#state-other").textContent = "Other · " + percent(other.share_percent);
  }
  const asked = isState ? groups.findIndex(row => location.hash === "#state=" + row.group) : -1;
  choose(asked < 0 ? 0 : asked, false);
  if (!isState) return;
  // A link can ask for a state that the report joins into Other. The page says so and gives no figure.
  function follow() {
    const code = new URLSearchParams(location.hash.slice(1)).get("state"), at = groups.findIndex(row => row.group === code);
    if (at >= 0) return choose(at, false);
    if (code && stateNames[code]) find("#state-choice").replaceChildren(element("span", stateName(code)), element("b", "Not listed separately"));
  }
  addEventListener("hashchange", () => { follow(); if (location.hash.includes("state=")) find("#state-title").scrollIntoView(); });
  follow();
}

function showOverview(report) {
  const {state, make} = report.series, largest = report.largest_loans[0];
  find("#scope").textContent = `${report.pool} · ${monthName(report.detail_month)} · Amounts in ${report.currency}`;
  find("#kpis").replaceChildren(...[
    ["Active balance", million(report.active_balance), count(report.active_loans) + " active loans"],
    ["Top 5 states", percent(state.at(-1).top5_percent), "Share of the active balance"],
    ["Top 5 makes", percent(make.at(-1).top5_percent), "Share of the active balance"],
    [`Largest ${largest.percent_of_loans}% of loans`, percent(largest.share_percent), "Share of the active balance"]
  ].map(([label, value, detail]) => {
    const card = element("div", undefined, "kpi");
    card.append(element("small", label), element("b", value), element("span", detail));
    return card;
  }));
}

function showSource(report, digest) {
  const months = report.series.state.map(row => row.month);
  find("#source-fields").replaceChildren(...[["Pool", report.pool],
    ["Reporting period", monthName(months[0]) + " to " + monthName(months.at(-1))],
    ["Smallest group shown", report.minimum_loans + " loans"],
    ["Report", "reports/portfolio-concentration.json"], ["Report SHA-256", digest],
    ["Portfolio report SHA-256", report.portfolio_report_sha256],
    ["Source manifest SHA-256", report.source_manifest_sha256]].map(([term, value]) => {
    const line = element("div");
    line.append(element("dt", term), element("dd", value));
    return line;
  }));
  find("#source-notes").replaceChildren(...report.notes.map(note => element("li", note)));
}

function showSeries({state, make}) {
  const figures = row => [percent(row.top5_percent), percent(row.top10_percent), count(row.hhi)];
  const rows = fillTable("#series-table", state.map((row, i) => [row.month, ...figures(row), ...figures(make[i])]));
  rows.forEach((row, i) => { row.dataset.link = "month:" + state[i].month; });
  const months = state.map(row => row.month), asked = readAddress(months).month, month = asked < 0 ? months.length - 1 : asked;
  const percentOr = value => percent(value ?? null);
  const read = (list, key) => list.map(row => row[key]);
  const onMonth = value => ruler.choose(value);
  const shares = strip(find("#share-chart"), {months, table: "series-table", label: "Top 5 and top 10 shares by month", onMonth});
  shares.draw({maximum: 100, step: 25, series: [{values: read(state, "top5_percent"), format: percentOr, name: "Top 5 states"}, {values: read(state, "top10_percent"), format: percentOr, name: "Top 10 states"},
    {values: read(make, "top5_percent"), format: percentOr, name: "Top 5 makes", className: "second"}, {values: read(make, "top10_percent"), format: percentOr, name: "Top 10 makes", className: "second"}]});
  const index = strip(find("#hhi-chart"), {months, table: "series-table", label: "HHI by month", onMonth});
  const highest = Math.max(...read(state, "hhi"), ...read(make, "hhi"));
  index.draw({maximum: Math.ceil(highest / 500) * 500, step: 500, series: [{values: read(state, "hhi"), name: "State"}, {values: read(make, "hhi"), name: "Vehicle make", className: "second"}]});
  function show(value, save = true) {
    shares.choose(value);
    index.choose(value);
    rows.forEach((row, i) => row.classList.toggle("selected", i === value));
    if (save) writeAddress(months, value);
  }
  const ruler = timeline(find("#timeline"), {months, label: "Inspect month", month, onMonth: show});
  show(month, false);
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
    if (report?.report_id !== REPORT_ID) throw Error("The response is not the auto concentration report.");
    if (digest !== REPORT_SHA256) throw Error("The report differs from the verified version.");
    showOverview(report);
    showSource(report, digest);
    find("#report").hidden = false;
    const {model_year: years, ...others} = report.dimensions;
    for (const [name, groups] of Object.entries(others)) showDimension(name, groups);
    // The runner withholds the model years as a whole when no safe grouping exists.
    if (years) showDimension("model_year", years);
    find(".withheld").hidden = Boolean(years);
    find("#model_year-table").parentElement.hidden = find("#model_year-core").hidden = find("#model_year-choice").hidden = !years;
    fillTable("#largest-table", report.largest_loans.map(row =>
      [`Largest ${row.percent_of_loans}%`, available(row.loans_rounded, count), percent(row.share_percent)]));
    showSeries(report.series);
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
