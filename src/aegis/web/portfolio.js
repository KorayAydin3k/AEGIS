// Show the published portfolio report. The page adds no estimate and reads no loan data.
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
const count = value => new Intl.NumberFormat("en-US").format(value);
const million = value => "$" + (value / 1e6).toFixed(1) + " million";
const monthDate = value => new Date(value + "-01T00:00:00Z");
const monthName = value => new Intl.DateTimeFormat("en-US", {month: "long", year: "numeric", timeZone: "UTC"}).format(monthDate(value));
const shortMonth = value => new Intl.DateTimeFormat("en-US", {month: "short", timeZone: "UTC"}).format(monthDate(value));

function element(name, text, className) {
  const node = document.createElement(name);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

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

function fillTable(id, rows) {
  find(id).tBodies[0].replaceChildren(...rows.map(cells => {
    const row = element("tr");
    cells.forEach((text, i) => {
      const cell = element(i ? "td" : "th", text);
      if (!i) cell.scope = "row";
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

function mark(name, attributes, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

// Shared frame of the four charts. Every chart names the table that holds the same values.
function plot(host, {table, label, months, slider, maximum, step, draw}) {
  const svg = mark("svg", {class: "chart-plot", role: "img", "aria-label": label, "aria-describedby": table});
  host.replaceChildren(svg);
  let place = () => 0;
  function render() {
    const width = svg.clientWidth, height = svg.clientHeight;
    if (!width) return;
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    const slot = (width - 40) / months.length;
    const x = i => 34 + slot * (i + .5);
    const y = value => 10 + (1 - value / maximum) * (height - 36);
    place = offset => Math.min(months.length - 1, Math.max(0, Math.floor((offset - 34) / slot)));
    const nodes = [];
    for (let level = 0; level <= maximum; level += step) {
      nodes.push(mark("line", {class: "grid", x1: 34, x2: width - 6, y1: y(level), y2: y(level)}),
        mark("text", {x: 28, y: y(level) + 4, "text-anchor": "end"}, count(level)));
    }
    const selected = slider.valueAsNumber;
    months.forEach((month, i) => nodes.push(mark("text", {class: i === selected ? "current" : "",
      x: x(i), y: height - 6, "text-anchor": "middle"}, slot < 26 ? shortMonth(month)[0] : shortMonth(month))));
    svg.replaceChildren(...nodes, ...draw({x, y, slot, selected, height}));
  }
  svg.addEventListener("click", event => {
    const next = place(event.offsetX);
    if (slider.valueAsNumber === next) return;
    slider.value = next;
    slider.dispatchEvent(new Event("input"));
  });
  new ResizeObserver(render).observe(svg);
  return render;
}

// Missing and withheld values leave a gap.
function line(values, {x, y, selected}, extra = "") {
  const nodes = [];
  let path = "";
  values.forEach((value, i) => {
    if (!Number.isFinite(value)) return;
    path += (Number.isFinite(values[i - 1]) ? "L" : "M") + x(i) + " " + y(value);
    nodes.push(mark("circle", {class: "point" + extra, cx: x(i), cy: y(value), r: i === selected ? 5 : 2.5}));
  });
  return [mark("path", {class: "line" + extra, d: path}), ...nodes];
}

const cursorLine = ({x, y, selected}, maximum) =>
  mark("line", {class: "cursor", x1: x(selected), x2: x(selected), y1: y(maximum), y2: y(0)});

function selectRow(table, index) {
  Array.from(find(table).tBodies[0].rows, (row, i) => row.classList.toggle("selected", i === index));
}

function follow(slider, months, update) {
  slider.max = months.length - 1;
  slider.value = months.length - 1;
  slider.addEventListener("input", update);
}

function showOverview(report, months) {
  const rows = report.monthly, slider = find("#overview-month");
  find("#scope").textContent = `${report.pool} · ${monthName(months[0])} to ${monthName(months.at(-1))} · Amounts in ${report.currency}`;
  fillTable("#overview-table", rows.map(row => [row.month, row.filed, count(row.active_balance), count(row.active_loans),
    count(row.loans_in_file), count(row.charged_off), count(row.charged_off_loans), count(row.recovered), count(row.recovered_loans),
    percent(row.charge_off_rate_percent, 2), percent(row.net_loss_rate_percent, 2),
    Number.isFinite(row.balance_not_given_rounded) ? count(row.balance_not_given_rounded) : percent(row.balance_not_given_rounded)]));
  const charts = [
    plot(find("#balance-chart"), {table: "overview-table", label: "Active balance by month", months, slider, maximum: 350, step: 50,
      draw: frame => rows.map((row, i) => {
        const top = frame.y(row.active_balance / 1e6), wide = Math.min(24, frame.slot * .6);
        return mark("rect", {class: "bar-mark" + (i === frame.selected ? " current" : ""), x: frame.x(i) - wide / 2, y: top,
          width: wide, height: frame.y(0) - top});
      })}),
    plot(find("#rate-chart"), {table: "overview-table", label: "Charge-off rate and net loss rate by month", months, slider, maximum: 3, step: 1,
      draw: frame => [cursorLine(frame, 3), ...line(rows.map(row => row.charge_off_rate_percent), frame),
        ...line(rows.map(row => row.net_loss_rate_percent), frame, " second")]})
  ];
  function update() {
    const row = rows[slider.valueAsNumber];
    find("#kpi-month").textContent = monthName(row.month);
    slider.setAttribute("aria-valuetext", monthName(row.month));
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
    selectRow("#overview-table", slider.valueAsNumber);
    charts.forEach(render => render());
  }
  follow(slider, months, update);
  update();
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

function showDelinquency(report, months) {
  const rows = report.monthly, slider = find("#delinquency-month");
  fillTable("#delinquency-table", rows.map(row => [row.month, ...groups.map(([key]) => percent(row.delinquency.percent[key], 1)),
    percent(row.status_not_given, 1)]));
  const render = plot(find("#delinquency-chart"), {table: "delinquency-table", label: "Balance shares of five delinquency groups by month",
    months, slider, maximum: 100, step: 25, draw: frame => rows.flatMap((row, i) => {
      const wide = Math.min(44, frame.slot * .72);
      const outline = i === frame.selected ? [mark("rect", {class: "selection", x: frame.x(i) - wide / 2 - 3, y: frame.y(100) - 3,
        width: wide + 6, height: frame.y(0) - frame.y(100) + 4})] : [];
      let base = 0;
      return outline.concat(groups.map(([key], group) => {
        const value = row.delinquency.percent[key];
        const bottom = frame.y(base), top = frame.y(Math.min(100, base += value));
        return mark("rect", {class: "segment", x: frame.x(i) - wide / 2, y: top, width: wide, height: Math.max(0, bottom - top - 2),
          fill: `var(--late-${group})`});
      }));
    })});
  function update() {
    const row = rows[slider.valueAsNumber];
    find("#delinquency-date").textContent = monthName(row.month);
    slider.setAttribute("aria-valuetext", monthName(row.month));
    definitions(find("#delinquency-readout"), [...groups.map(([key, label]) => [label, percent(row.delinquency.percent[key], 1)]),
      ["Status not reported", percent(row.status_not_given, 1)]]);
    const lines = [...find("#delinquency-readout").children];
    lines.pop().className = "unknown";
    lines.forEach((item, group) => {
      const swatch = element("i");
      swatch.style.background = `var(--late-${group})`;
      item.firstChild.prepend(swatch);
    });
    selectRow("#delinquency-table", slider.valueAsNumber);
    render();
  }
  follow(slider, months, update);
  update();
}

function showMigration(report) {
  const names = Object.fromEntries(moves);
  fillTable("#migration-table", groups.map(([key, label]) => {
    const {loan_months_rounded: loans, shares: {percent: shares, combined}} = report.transitions[key];
    return [label, count(loans), ...moves.map(([move]) => impossible[key]?.includes(move) ? "Not applicable" :
      shares[move] === null ? "Combined" : percent(shares[move], 1)),
      combined ? combined.members.map(move => names[move]).join(" + ") + ": " + percent(combined.percent, 1) : "None"];
  }));
}

function showHistory(report, months) {
  const rows = report.monthly, slider = find("#history-month");
  const baseline = find("#baseline"), comparison = find("#comparison"), measure = find("#measure");
  for (const select of [baseline, comparison]) select.replaceChildren(...months.map(month => new Option(monthName(month), month)));
  // The first month has no rate, so the second is the first complete one.
  baseline.selectedIndex = 1;
  comparison.selectedIndex = months.length - 1;
  measure.replaceChildren(...measures.map(([label], i) => new Option(label, i)));
  let render = () => {};
  function inspect() {
    const [label, read, digits] = measures[measure.value], row = rows[slider.valueAsNumber];
    find("#history-reading").textContent = monthName(row.month) + " · " + percent(read(row), digits);
    slider.setAttribute("aria-valuetext", find("#history-reading").textContent);
    selectRow("#history-table", slider.valueAsNumber);
    render();
  }
  function update() {
    const from = rows[baseline.selectedIndex], to = rows[comparison.selectedIndex];
    find("#baseline-head").textContent = monthName(from.month);
    find("#comparison-head").textContent = monthName(to.month);
    fillTable("#difference-table", measures.map(([label, read, digits]) =>
      [label, percent(read(from), digits), percent(read(to), digits), points(read(from), read(to), digits)]));
    const [label, read, digits] = measures[measure.value], values = rows.map(read);
    fillTable("#history-table", rows.map(row => [row.month, percent(read(row), digits), points(read(from), read(row), digits)]));
    find("#history-caption").textContent = label + ", %";
    find("#history-table-caption").textContent = label + " by month. Baseline: " + monthName(from.month);
    const highest = Math.max(...values.filter(Number.isFinite));
    const step = [1, 2, 5, 10, 20].find(size => size * 5 >= highest);
    const maximum = step * Math.ceil(highest / step);
    render = plot(find("#history-chart"), {table: "history-table", label: label + " by month", months, slider, maximum, step,
      draw: frame => [cursorLine(frame, maximum), ...line(values, frame)]});
    inspect();
  }
  follow(slider, months, inspect);
  for (const select of [baseline, comparison, measure]) select.addEventListener("change", update);
  update();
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
    showOverview(report, months);
    showSource(report, digest);
    showDelinquency(report, months);
    showMigration(report);
    showHistory(report, months);
    status.hidden = true;
  } catch (error) {
    find("#report").hidden = true;
    status.textContent = (error.name === "Error" ? error.message : "The published report could not be read.") + " No figures are shown.";
    retry.hidden = false;
  }
}
find("#retry").addEventListener("click", load);
load();
