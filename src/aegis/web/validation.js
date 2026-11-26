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
async function loadStudy() {
  try {
    const response = await fetch("/api/v1/dashboard/validation");
    if (!response.ok) throw new Error("Validation evidence unavailable");
    const study = await response.json();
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
  } catch {
    byId("scope").textContent = "Validation evidence could not be loaded. Refresh to retry.";
  }
}
loadStudy();
