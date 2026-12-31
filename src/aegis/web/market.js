"use strict";
import("/dashboard/assets/controls.js").then(({gauge}) =>
  gauge(document.querySelector("#month"), document.querySelector("#month-gauge"), {label: "Move through the observation months", reversed: true}));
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

// A stable number for each institution, so its row keeps its identity from month to month.
const known = new Map();
function bankKey(item) {
  const text = item.institution_type + "|" + item.institution;
  if (!known.has(text)) known.set(text, known.size + 1);
  return known.get(text);
}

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
    button.dataset.link = "bank:" + bankKey(item);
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

// A new order moves the same rows to their new places.
const drawings = import("/dashboard/assets/figures.js");
const identity = node => (node.matches("tr") ? "row-" : "lead-") + node.dataset.link.slice(5);
const rowsShown = () => document.querySelectorAll("#leader-rows button, #institutions tr");
const arrange = () => drawings.then(({morph}) => morph(renderRows, () => [...rowsShown()], identity));
order.addEventListener("change", arrange);

function institutionRow(item) {
  const row = document.createElement("tr");
  row.dataset.link = "bank:" + bankKey(item);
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
  clearPeer();
  // The last month stays on the page, marked as busy, until the next one has arrived.
  panel.setAttribute("aria-busy", "true");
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
    if (panel.hidden) renderRows(); else await arrange();
    if (current !== request) return;
    panel.removeAttribute("aria-busy");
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
    panel.hidden = true;
    stopPlay();
    statusText.textContent = "Market observations could not be loaded.";
    retry.hidden = false;
  }
}
let loading = Promise.resolve();
month.addEventListener("change", () => { loading = load(); });
// Play steps through the published months, oldest to newest, and waits for each one.
const play = document.createElement("button");
let playing = false;
play.type = "button";
play.id = "play-months";
function stopPlay() { playing = false; play.textContent = "Play months"; play.setAttribute("aria-pressed", "false"); }
stopPlay();
document.querySelector("#month-gauge").after(play);
play.addEventListener("click", async () => {
  if (playing) return stopPlay();
  playing = true;
  play.textContent = "Pause";
  play.setAttribute("aria-pressed", "true");
  if (month.selectedIndex === 0) month.selectedIndex = Math.min(24, month.options.length - 1);
  while (playing && month.selectedIndex > 0) {
    month.selectedIndex--;
    month.dispatchEvent(new Event("change"));
    await loading;
    await new Promise(done => setTimeout(done, 900));
  }
  stopPlay();
});
retry.addEventListener("click", load);
const historyPanel = document.querySelector("#history");
const historyName = document.querySelector("#history-name");
const historyTable = document.querySelector("#history-table");
const historyStatus = document.querySelector("#history-status");
let historyRequest;

const trend = document.querySelector("#trend");
const canvas = document.querySelector("#trend-chart");
const metric = document.querySelector("#trend-key");
const cursor = document.querySelector("#trend-month");
let timeline = [];
const peer = document.querySelector("#peer");
const peerStatus = document.querySelector("#peer-status");
const comparison = document.querySelector("#comparison");
let peerRequest;
let second;

function clearPeer() {
  peerRequest?.abort();
  second = null;
  peerStatus.textContent = "";
  comparison.hidden = true;
}

function resetChoices() {
  clearPeer();
  peer.replaceChildren(new Option("Single institution", ""));
  records.forEach((item, index) => {
    if (index !== historyName.selectedIndex) peer.add(new Option(item.institution, index));
  });
  peer.disabled = peer.options.length < 2;
}

peer.addEventListener("change", async () => {
  clearPeer();
  drawTrend();
  if (!peer.value) return;
  const item = records[Number(peer.value)];
  const current = new AbortController();
  peerRequest = current;
  peerStatus.textContent = "Loading comparison…";
  try {
    const params = new URLSearchParams({kind: item.institution_type, institution: item.institution});
    const response = await fetch("/api/v1/market/taiwan-cards/history?" + params, {signal: current.signal});
    if (!response.ok) throw Error();
    const data = await response.json();
    if (current.signal.aborted) return;
    if (!data.csv_sha256 || data.csv_sha256 !== document.querySelector("#fingerprint").textContent) {
      peerStatus.textContent = "Comparison withheld because the source snapshots differ.";
      return;
    }
    second = new Map(data.observations.map(row => [row.month, row]));
    drawTrend();
  } catch {
    if (!current.signal.aborted) peerStatus.textContent = "Comparison unavailable. Select a different institution or retry.";
  }
});

function showTrend(observations) {
  const byDate = new Map(observations.map(row => [row.month, row]));
  const months = Array.from(month.options, option => option.value).reverse();
  timeline = months.map(date => ({date, row: byDate.get(date)}));
  cursor.max = months.length - 1;
  cursor.value = months.indexOf(month.value);
  const labels = document.querySelector("#trend-dates");
  labels.replaceChildren(...[months[0], months.at(-1)].map(date => {
    const label = document.createElement("span");
    label.textContent = date;
    return label;
  }));
  trend.hidden = false;
  drawTrend();
}

function drawTrend() {
  if (trend.hidden || !canvas.clientWidth) return;
  const key = metric.value;
  const selected = timeline[cursor.valueAsNumber];
  const unit = key === "revolving_balance" ? " TWD million" : " cards";
  const readout = selected.row ? numbers.format(selected.row[key]) + unit : "No accepted observation";
  cursor.setAttribute("aria-valuetext", monthLabel(selected.date) + " · " + readout);
  document.querySelector("#trend-value").textContent = cursor.getAttribute("aria-valuetext");
  const width = canvas.clientWidth, height = canvas.clientHeight;
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ctx = canvas.getContext("2d");
  ctx.scale(ratio, ratio);
  const styles = getComputedStyle(canvas);
  const color = name => styles.getPropertyValue("--" + name).trim();
  const series = timeline.map(item => item.row?.[key]);
  const other = timeline.map(item => second?.get(item.date)?.[key]);
  const maximum = Math.max(1, ...series.filter(Number.isFinite), ...other.filter(Number.isFinite));
  comparison.hidden = !second;
  if (second) {
    const a = selected.row?.[key], b = second.get(selected.date)?.[key];
    const matched = series.filter((v,i) => Number.isFinite(v) && Number.isFinite(other[i])).length;
    peerStatus.textContent = matched + " shared months out of " + timeline.length + " · Gaps represent missing observations.";
    const format = v => Number.isFinite(v) ? numbers.format(v) + unit : "Unavailable";
    document.querySelector("#primary-label").textContent = historyName.selectedOptions[0].text;
    document.querySelector("#peer-label").textContent = peer.selectedOptions[0].text;
    document.querySelector("#primary-reading").textContent = format(a);
    document.querySelector("#peer-reading").textContent = format(b);
    const diff = Number.isFinite(a) && Number.isFinite(b) ? (a > b ? "+" : "") + format(a-b) : "Unavailable";
    document.querySelector("#spread").textContent = diff;
    cursor.setAttribute("aria-valuetext", monthLabel(selected.date) + " · First " + format(a) + " · Second " + format(b) + " · Difference " + diff);
    document.querySelector("#trend-value").textContent = monthLabel(selected.date);
  }
  const x = index => 8 + index * (width - 16) / Math.max(1, timeline.length - 1);
  const y = value => 22 + (1 - value / maximum) * (height - 36);
  ctx.font = "12px system-ui";
  ctx.fillStyle = color("muted");
  for (const level of [0, Math.round(maximum / 2), maximum]) {
    ctx.fillText(numbers.format(level), 8, y(level) - 5);
    ctx.strokeStyle = color("chart-grid");
    ctx.beginPath();
    ctx.moveTo(8, y(level));
    ctx.lineTo(width - 8, y(level));
    ctx.stroke();
  }
  ctx.lineWidth = 2;
  const pos = x(cursor.valueAsNumber);
  ctx.fillStyle = color("muted");
  ctx.fillRect(pos, 10, 1, height - 18);
  function line(values, ink, dashed) {
    ctx.strokeStyle = ctx.fillStyle = color(ink);
    ctx.setLineDash(dashed ? [7, 4] : []);
    ctx.beginPath();
    values.forEach((value, i) => {
      if (!Number.isFinite(value)) return;
      if (Number.isFinite(values[i-1])) ctx.lineTo(x(i), y(value));
      else ctx.moveTo(x(i), y(value));
      if (!Number.isFinite(values[i-1]) && !Number.isFinite(values[i+1]))
        ctx.fillRect(x(i)-2, y(value)-2, 4, 4);
    });
    ctx.stroke();
    const value = values[cursor.valueAsNumber];
    if (!Number.isFinite(value)) return;
    ctx.beginPath();
    ctx.arc(pos, y(value), 4, 0, 2 * Math.PI);
    ctx.fill();
  }
  line(series, "cyan", false);
  if (second) line(other, "gold", true);
}

metric.addEventListener("change", drawTrend);
cursor.addEventListener("input", drawTrend);
// Press and move along the chart to read any month.
for (const kind of ["pointerdown", "pointermove"]) canvas.addEventListener(kind, event => {
  if (!event.buttons) return;
  cursor.value = Math.round((event.offsetX - 8) / (canvas.clientWidth - 16) * Number(cursor.max));
  drawTrend();
});
new ResizeObserver(drawTrend).observe(canvas);

async function loadHistory() {
  resetChoices();
  historyRequest?.abort();
  const current = new AbortController();
  historyRequest = current;
  trend.hidden = true;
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
    const {observations, csv_sha256} = await response.json();
    if (current.signal.aborted) return;
    if (!csv_sha256 || csv_sha256 !== document.querySelector("#fingerprint").textContent) {
      historyStatus.textContent = "History withheld because the source snapshot differs. Reload the page.";
      return;
    }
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
    historyStatus.textContent = observations.length + " accepted months in the full snapshot. Gaps indicate missing observations. The table lists accepted months only.";
    if (observations.length) showTrend(observations);
    historyTable.hidden = !observations.length;
  } catch {
    if (!current.signal.aborted) historyStatus.textContent = "History unavailable. Reopen this section to retry.";
  }
}
historyPanel.addEventListener("toggle", () => { if (historyPanel.open) loadHistory(); });
historyName.addEventListener("change", loadHistory);
load();
