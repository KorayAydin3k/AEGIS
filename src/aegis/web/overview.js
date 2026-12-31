// The Overview draws two published auto reports. A report with any other content is withheld.
import {count, element, monthName, readAddress, timeline, writeAddress} from "./figures.js";
import {stage} from "./stage.js";
import "./link.js";
import {stateName, tileMap} from "./places.js";

const reports = "/api/v1/research/reports/";
const pinned = {
  "portfolio-auto": "a996d0e62051ef2e114f3f6a36502d23c71a241924cca9877db2e4222416cd8d",
  "portfolio-concentration": "ce49bcf25ecc30e0ab4dc5fbcb1130460fed16eac198786cae23c288d8d7b527"
};
const groups = [["0", "0 days"], ["1-30", "1–30 days"], ["31-60", "31–60 days"], ["61-90", "61–90 days"], ["91+", "91+ days"]];
const find = selector => document.querySelector(selector);
const percent = value => Number.isFinite(value) ? value.toFixed(1) + "%" :
  typeof value === "string" ? value[0].toUpperCase() + value.slice(1) : "Not available";

async function published(id) {
  const response = await fetch(reports + id, {cache: "no-cache", signal: AbortSignal.timeout(15000)});
  if (!response.ok) throw Error("The published report is unavailable.");
  const bytes = await response.arrayBuffer();
  const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), byte => byte.toString(16).padStart(2, "0")).join("");
  const report = JSON.parse(new TextDecoder().decode(bytes));
  if (report?.report_id !== id || digest !== pinned[id]) throw Error("The report differs from the verified version.");
  return report;
}

function showRiver(report) {
  const rows = report.monthly, months = rows.map(row => row.month), readout = find("#home-readout");
  find("#home-scope").textContent = `${report.pool} · ${monthName(months[0])} to ${monthName(months.at(-1))}`;
  let alone = null, ruler;
  const chart = stage(find("#home-river"), {months, bands: groups.map(([key, label]) => ({key, label})), rows: rows.map(row => row.delinquency.percent),
    format: percent, table: "home-readout", label: "Balance shares of five delinquency groups by month", onMonth: value => ruler.choose(value), onBand: isolate});
  const values = groups.map(([key, label], k) => {
    const line = element("div"), term = element("dt"), button = element("button", label), value = element("dd");
    line.dataset.link = "group:" + key;
    button.type = "button";
    button.style.setProperty("--swatch", `var(--late-${k})`);
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => isolate(alone === k ? null : k));
    term.append(button);
    line.append(term, value);
    readout.append(line);
    return value;
  });
  const unknown = element("div", undefined, "unknown");
  values.push(element("dd"));
  unknown.append(element("dt", "Status not reported"), values.at(-1));
  readout.append(unknown);
  function isolate(k) {
    alone = k;
    readout.querySelectorAll("button").forEach((button, i) => button.setAttribute("aria-pressed", String(i === k)));
    chart.isolate(k);
  }
  function showMonth(index, save = true) {
    groups.forEach(([key], k) => { values[k].textContent = percent(rows[index].delinquency.percent[key]); });
    values.at(-1).textContent = percent(rows[index].status_not_given);
    chart.choose(index);
    find("#open-portfolio").href = "/dashboard/portfolio#month=" + months[index];
    if (save) writeAddress(months, index);
  }
  const start = readAddress(months).month;
  ruler = timeline(find("#home-timeline"), {months, label: "Inspect month", month: start < 0 ? months.length - 1 : start, onMonth: showMonth});
  showMonth(start < 0 ? months.length - 1 : start, false);
}

function showPlaces(report) {
  const states = report.dimensions.state, other = states.find(row => row.group === "Other"), listed = states.filter(row => row.group !== "Other");
  const describe = row => ({name: stateName(row.group), share: percent(row.share_percent)});
  const draw = tileMap(find("#home-map"), {groups: listed, other, describe, onChoose: choose});
  find("#home-places-scope").textContent = `${report.pool} · ${monthName(report.detail_month)}`;
  if (other) find("#home-other").textContent = "Other · " + percent(other.share_percent);
  function choose(code) {
    const row = listed.find(item => item.group === code);
    find("#home-place").replaceChildren(element("span", stateName(code)), element("b", percent(row.share_percent)),
      element("small", "Loans, rounded to the nearest 50 · " + count(row.loans_rounded)));
    find("#open-concentration").href = "/dashboard/concentration#state=" + code;
    draw(code);
  }
  choose(listed[0].group);
}

for (const [id, body, note, show] of [["portfolio-auto", "#home-auto-body", "#home-auto-status", showRiver],
  ["portfolio-concentration", "#home-places-body", "#home-places-status", showPlaces]]) {
  const retry = find(note + " + button");
  async function load() {
    retry.hidden = true;
    find(note).hidden = false;
    find(note).textContent = "Loading the published report…";
    try {
      const report = await published(id);
      find(body).hidden = false;
      show(report);
      find(note).hidden = true;
    } catch (error) {
      find(body).hidden = true;
      find(note).textContent = (error.name === "Error" ? error.message : "The published report could not be read.") + " No figures are shown.";
      retry.hidden = false;
    }
  }
  retry.addEventListener("click", load);
  load();
}
