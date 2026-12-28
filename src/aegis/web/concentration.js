// Show the published concentration report. The page adds no estimate and reads no loan data.
const REPORT_URL = "/api/v1/research/reports/portfolio-concentration";
const REPORT_ID = "portfolio-concentration";
// A report with any other content is withheld. Update this value together with the report.
const REPORT_SHA256 = "ce49bcf25ecc30e0ab4dc5fbcb1130460fed16eac198786cae23c288d8d7b527";

const stateNames = {AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California", CO: "Colorado", CT: "Connecticut",
  DE: "Delaware", DC: "District of Columbia", FL: "Florida", GA: "Georgia", HI: "Hawaii", ID: "Idaho", IL: "Illinois", IN: "Indiana",
  IA: "Iowa", KS: "Kansas", KY: "Kentucky", LA: "Louisiana", ME: "Maine", MD: "Maryland", MA: "Massachusetts", MI: "Michigan",
  MN: "Minnesota", MS: "Mississippi", MO: "Missouri", MT: "Montana", NE: "Nebraska", NV: "Nevada", NH: "New Hampshire",
  NJ: "New Jersey", NM: "New Mexico", NY: "New York", NC: "North Carolina", ND: "North Dakota", OH: "Ohio", OK: "Oklahoma",
  OR: "Oregon", PA: "Pennsylvania", RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas",
  UT: "Utah", VT: "Vermont", VA: "Virginia", WA: "Washington", WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming"};

const find = selector => document.querySelector(selector);
const count = value => new Intl.NumberFormat("en-US").format(value);
// The report holds null for a withheld top 5, top 10 or largest-loans figure.
const available = (value, format) => value === null ? "Not available" : format(value);
const percent = value => available(value, number => number.toFixed(1) + "%");
const million = value => "$" + (value / 1e6).toFixed(1) + " million";
const monthName = value => new Intl.DateTimeFormat("en-US", {month: "long", year: "numeric", timeZone: "UTC"}).format(new Date(value + "-01T00:00:00Z"));
const stateName = code => stateNames[code] ? `${stateNames[code]} (${code})` : code;

function element(name, text, className) {
  const node = document.createElement(name);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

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

function showDimension(name, groups) {
  const largest = Math.max(...groups.map(row => row.share_percent));
  const rows = fillTable(`#${name}-table`, groups.map(row => [name === "state" ? stateName(row.group) : row.group,
    shareBar(row.share_percent, largest), count(row.loans_rounded)]));
  rows.forEach((row, i) => row.classList.toggle("other", groups[i].group === "Other"));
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
  fillTable("#series-table", state.map((row, i) => [row.month, ...figures(row), ...figures(make[i])]));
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
    const {model_year: years, ...others} = report.dimensions;
    for (const [name, groups] of Object.entries(others)) showDimension(name, groups);
    // The runner withholds the model years as a whole when no safe grouping exists.
    if (years) showDimension("model_year", years);
    find(".withheld").hidden = Boolean(years);
    find("#model_year-table").parentElement.hidden = !years;
    fillTable("#largest-table", report.largest_loans.map(row =>
      [`Largest ${row.percent_of_loans}%`, available(row.loans_rounded, count), percent(row.share_percent)]));
    showSeries(report.series);
    find("#report").hidden = false;
    status.hidden = true;
  } catch (error) {
    find("#report").hidden = true;
    status.textContent = (error.name === "Error" ? error.message : "The published report could not be read.") + " No figures are shown.";
    retry.hidden = false;
  }
}
find("#retry").addEventListener("click", load);
load();
