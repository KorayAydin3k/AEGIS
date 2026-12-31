"use strict";
const controls = import("/dashboard/assets/controls.js");
const byId = (id) => document.getElementById(id);
const count = (n) => n.toLocaleString("en-US");
const percent = (n) => n == null ? "—" : (100 * n).toFixed(2) + "%";
function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}
function row(target, values) {
  const tr = element("tr");
  tr.append(...values.map((v, i) => element(i === 0 ? "th" : "td", v)));
  tr.firstChild.scope = "row";
  byId(target).append(tr);
}
function segment(label, s) {
  const section = element("section", undefined, "segment-line");
  const heading = element("div");
  heading.append(element("h3", label), element("b", percent(s.capture)));
  const track = element("div", undefined, "track");
  track.setAttribute("aria-hidden", "true");
  const fill = element("div");
  fill.style.width = percent(s.capture ?? 0);
  track.append(fill);
  const interval = s.capture_interval_95?.map(percent).join(" to ") ?? "unavailable";
  section.append(heading, track, element("small",
    count(s.captured) + " of " + count(s.events) + " captured · " + count(s.missed) + " missed · 95% interval " + interval));
  byId("segments").append(section);
  section.dataset.link = "segment:" + label;
  row("segmentRows", [label, count(s.accounts), count(s.flagged), percent(s.mean_prediction), percent(s.observed_rate)]);
  byId("segmentRows").lastElementChild.dataset.link = "segment:" + label;
}
// Plot only populated report bins. Table buttons provide the keyboard equivalent.
function drawReliability(bands) {
  const figure = byId("reliability");
  const rows = Array.from(byId("calibrationRows").rows);
  const svg = (name, attrs) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    return node;
  };
  const plot = svg("svg", {viewBox: "0 0 350 333", "aria-hidden": true});
  const readout = element("output");
  readout.setAttribute("aria-live", "polite");
  const x = v => 46 + 280 * v;
  const y = v => 296 - 280 * v;
  function note(a, b, label, anchor) {
    const text = svg("text", {x: a, y: b, "text-anchor": anchor});
    text.textContent = label;
    plot.append(text);
  }
  for (const v of [0, .25, .5, .75, 1]) {
    plot.append(svg("path", {d: `M46 ${y(v)}H326 M${x(v)} 16V296`, stroke: "var(--chart-grid)"}));
    note(38, y(v) + 4, v * 100 + "%", "end");
    note(x(v), 315, v * 100 + "%", "middle");
  }
  plot.append(svg("path", {d: "M46 296L326 16", stroke: "var(--muted)", "stroke-dasharray": "5 5"}));
  const marks = new Map();
  function inspect(i) {
    for (const [index, mark] of marks) {
      mark.classList.toggle("active", index === i);
      rows[index].querySelector("button").setAttribute("aria-pressed", String(index === i));
      rows[index].classList.toggle("selected-bin", index === i);
    }
    const b = bands[i];
    const gap = (b.observed_fraction - b.mean_prediction) * 100;
    const signed = (gap > 0 ? "+" : "") + gap.toFixed(2) + " pp";
    readout.replaceChildren(element("strong", rows[i].cells[0].textContent + " · " + count(b.customers) +
      (b.customers === 1 ? " account" : " accounts")),
      element("span", percent(b.observed_fraction) + " observed − " + percent(b.mean_prediction) + " predicted"),
      element("b", "Gap " + signed));
    if (b.customers === 1) {
      const warning = element("span", "One account only. Its outcome sets the entire observed rate for this bin.");
      warning.className = "single-bin-note";
      readout.append(warning);
    }
  }
  bands.forEach((b, i) => {
    if (!b.customers) return;
    const button = element("button", rows[i].cells[0].textContent);
    button.type = "button";
    if (b.customers === 1) {
      button.title = "One account only";
      button.append(element("small", " · n=1"));
    }
    rows[i].cells[0].replaceChildren(button);
    const dot = svg("circle", {cx: x(b.mean_prediction), cy: y(b.observed_fraction), r: 5});
    const title = svg("title", {});
    title.textContent = button.textContent + " · " + count(b.customers) + " accounts";
    dot.append(title);
    plot.append(dot);
    marks.set(i, dot);
    dot.dataset.link = rows[i].dataset.link = "bin:" + i;
    for (const target of [button, dot]) target.addEventListener("click", () => inspect(i));
  });
  figure.replaceChildren(element("figcaption", "Observed rate vs. mean prediction"), plot,
    element("small", "X · Mean prediction    Y · Observed rate"), readout);
  const largest = bands.reduce((best, b, i) => b.customers > bands[best].customers ? i : best, 0);
  inspect(largest);
}

async function loadCalibration(study) {
  const status = byId("calibrationStatus");
  const select = byId("calibrationModel");
  try {
    const response = await fetch("/api/v1/research/reports/uci350-comparison");
    if (!response.ok) throw Error();
    const report = await response.json();
    if (!study.manifest_sha256 || report.manifest_sha256 !== study.manifest_sha256 ||
        report.validation_customers !== study.customers ||
        report.training_customers !== study.training_customers) throw Error();
    for (const key of ["xgboost", "logistic"]) {
      const bins = report.metrics[key].bands;
      if (bins.some(b => !Number.isInteger(b.customers) || b.customers < 0 ||
          !Number.isInteger(b.events) || b.events < 0 || b.events > b.customers ||
          (b.customers > 0 && (![b.mean_prediction, b.observed_fraction].every(
            v => Number.isFinite(v) && v >= 0 && v <= 1) ||
            Math.abs(b.events / b.customers - b.observed_fraction) > 1e-6)))) throw Error();
      if (bins.length !== 10 || bins.reduce((sum, b) => sum + b.customers, 0) !== study.customers) throw Error();
    }
    function render() {
      const model = report.metrics[select.value];
      status.textContent = count(study.customers) + " accounts · expected calibration error " +
        percent(model.ece_10_fixed_bins) + " · 10 fixed probability bins";
      const body = byId("calibrationRows");
      body.replaceChildren();
      for (const bin of model.bands) {
        const label = Math.round(bin.lower * 100) + "–" + Math.round(bin.upper * 100) + "%";
        const values = bin.customers ? [bin.mean_prediction, bin.observed_fraction] : [null, null];
        row("calibrationRows", [label, count(bin.customers), count(bin.events), "", ...values.map(percent)]);
        const tracks = element("div", undefined, "calibration-bars");
        tracks.setAttribute("aria-hidden", "true");
        for (const value of values) {
          const bar = element("i");
          if (value == null) bar.hidden = true;
          else bar.style.width = percent(value);
          tracks.append(bar);
        }
        body.lastElementChild.cells[3].append(tracks);
      }
      drawReliability(model.bands);
    }
    render();
    select.addEventListener("change", render);
    select.disabled = false;
    byId("calibrationBody").hidden = false;
    if (location.hash === "#calibrationPanel") byId("calibrationPanel").scrollIntoView();
  } catch {
    dispatchEvent(new Event("aegis:load-failed"));
    status.textContent = "Matching validation calibration report unavailable.";
  }
}

async function loadStudy() {
  try {
    const response = await fetch("/api/v1/dashboard/validation");
    if (!response.ok) throw new Error("Validation evidence unavailable");
    const study = await response.json();
    loadCalibration(study);
    byId("scope").textContent = study.outcome_month + " · " + count(study.customers) +
      " validation accounts · " + count(study.training_customers) + " training accounts";
    byId("rule").textContent = "Share of recorded defaults captured at the frozen " +
      percent(study.threshold) + " review threshold, by September repayment status.";
    segment("PAY_0 below 2", study.segments.code_below_2);
    segment("PAY_0 of 2 or above", study.segments.code_2_or_above);
    const delta = study.paired_log_loss;
    byId("delta").textContent = delta.mean_delta.toFixed(4);
    controls.then(({interval}) => interval(byId("deltaAxis"), {low: delta.lower_95, value: delta.mean_delta, high: delta.upper_95, format: v => v.toFixed(4)}));
    byId("interval").textContent = "95% interval " + delta.lower_95.toFixed(4) + " to " + delta.upper_95.toFixed(4);
    for (const [key, label] of [["roc_auc", "ROC-AUC"], ["average_precision", "Average precision"],
      ["log_loss", "Log loss"], ["brier_score", "Brier score"], ["capture_at_10pct_capacity", "Capture at 10% capacity"]]) {
      const values = [study.models.status_only[key], study.models.xgboost[key]];
      row("models", [label, ...values.map((v) => key === "capture_at_10pct_capacity" ? percent(v) : v.toFixed(4))]);
    }
    const gap = study.paired_capacity_capture;
    const points = (v) => (v >= 0 ? "+" : "−") + (100 * Math.abs(v)).toFixed(2);
    byId("captureDifference").textContent = "XGBoost capture difference: " + points(gap.delta) +
      " percentage points (95% paired interval " + points(gap.lower_95) + " to " + points(gap.upper_95) + ").";
    byId("study").hidden = false;
    loadCapacity(study);
  } catch {
    dispatchEvent(new Event("aegis:load-failed"));
    byId("scope").textContent = "Validation evidence could not be loaded. Refresh to retry.";
  }
}
loadStudy();

async function loadCapacity(study) {
  const select = byId("capacityBudget");
  const status = byId("capacityStatus");
  try {
    const response = await fetch("/api/v1/research/reports/uci350-capacity");
    if (!response.ok) throw Error();
    const report = await response.json();
    const keys = ["partition", "manifest_sha256", "booster_sha256", "customers", "outcome_month"];
    if (keys.some(key => !study[key] || report[key] !== study[key])) throw Error();
    const scenarios = report.scenarios;
    if (!scenarios.length || !scenarios.every(s => s.status_only && s.xgboost && s.capture_difference)) throw Error();
    for (const s of scenarios) {
      select.add(new Option(s.capacity_percent + "%", s.capacity_percent, false, s.capacity_percent === 10));
    }
    const points = v => v == null ? "—" : (v > 0 ? "+" : "") + (100 * v).toFixed(2);
    function render() {
      const s = scenarios[select.selectedIndex];
      status.textContent = count(s.slots) + " reviews per model · share of " + count(report.events) +
        " defaults captured. Tied scores receive proportional credit.";
      const bars = byId("capacityBars");
      bars.replaceChildren();
      for (const [label, model] of [["Repayment code only", s.status_only], ["XGBoost", s.xgboost]]) {
        const line = element("div", undefined, "queue-line");
        const track = element("span");
        track.setAttribute("aria-hidden", "true");
        if (model.event_capture != null) {
          const fill = element("i");
          fill.style.width = percent(model.event_capture);
          track.append(fill);
        }
        line.append(element("span", label), track, element("b", percent(model.event_capture)));
        bars.append(line);
      }
      const gap = s.capture_difference;
      controls.then(({interval}) => gap.lower_95 == null ? byId("capacityAxis").replaceChildren() :
        interval(byId("capacityAxis"), {low: gap.lower_95, value: gap.delta, high: gap.upper_95, format: points}));
      byId("capacityGap").textContent = "XGBoost minus repayment code · " + points(gap.delta) +
        " percentage points · paired 95% interval " + points(gap.lower_95) + " to " + points(gap.upper_95);
    }
    render();
    select.addEventListener("change", render);
    select.disabled = false;
    controls.then(({gauge}) => gauge(select, byId("capacityGauge"), {label: "Published review budgets", ticks: true}));
  } catch {
    dispatchEvent(new Event("aegis:load-failed"));
    status.textContent = "Matching validation capacity report unavailable.";
  }
}
