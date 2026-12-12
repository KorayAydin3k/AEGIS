"use strict";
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
  row("segmentRows", [label, count(s.accounts), count(s.flagged), percent(s.mean_prediction), percent(s.observed_rate)]);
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
    }
    render();
    select.addEventListener("change", render);
    select.disabled = false;
    byId("calibrationBody").hidden = false;
  } catch {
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
      byId("capacityGap").textContent = "XGBoost minus repayment code · " + points(gap.delta) +
        " percentage points · paired 95% interval " + points(gap.lower_95) + " to " + points(gap.upper_95);
    }
    render();
    select.addEventListener("change", render);
    select.disabled = false;
  } catch {
    status.textContent = "Matching validation capacity report unavailable.";
  }
}
