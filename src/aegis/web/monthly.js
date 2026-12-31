const byId = id => document.getElementById(id);
const fileInput = byId("monthly-file");
const selector = byId("monthly-month");
const result = byId("monthly-result");
const status = byId("monthly-status");
let report;
let revision = 0;

const month = value => typeof value === "string" && /^\d{4}-(0[1-9]|1[0-2])$/.test(value);
const count = value => Number.isSafeInteger(value) && value >= 0;
const rate = value => Number.isFinite(value) && value >= 0 && value <= 1;
const integer = new Intl.NumberFormat("en-US");
const percent = value => (100 * value).toFixed(2) + "%";

const ordinal = value => Number(value.slice(0, 4)) * 12 + Number(value.slice(5));

function timingRows(data) {
  const audit = data.timing_audit;
  if (audit === undefined) return [];
  const cohorts = data.cohorts;
  const months = audit?.outcome_months;
  const unique = audit?.unique_accounts;
  const repeated = audit?.accounts_in_multiple_score_months;
  const total = cohorts.reduce((sum, c) => sum + c.predictions, 0);
  const dates = cohorts.map(c => ordinal(c.score_month)).sort((a, b) => a - b);
  if (!months || !["synthetic", "unverified"].includes(audit.sample) ||
      !count(unique) || !count(repeated) || repeated > unique ||
      total < unique + repeated || total > unique + repeated * (cohorts.length - 1) ||
      !Number.isSafeInteger(total) || Object.keys(months).length !== cohorts.length ||
      audit.as_of !== new Date(Date.UTC(Number(data.closed_through.slice(0, 4)),
        Number(data.closed_through.slice(5)), 0)).toISOString().slice(0, 10) ||
      !cohorts.every(c => c.outcome_month > "2005-10" && c.predictions <= unique &&
        months[c.outcome_month]?.accounts === c.predictions &&
        months[c.outcome_month].final_labels === c.matched_final_outcomes))
    throw new Error("Inconsistent timing audit");
  const complete = cohorts.filter(c => c.status === "complete").length;
  return [
    ["Distinct accounts", integer.format(unique)],
    ["Accounts in multiple months", integer.format(repeated)],
    ["Complete cohorts", complete + " / " + cohorts.length],
    ["Missing score months within range", integer.format(dates.at(-1) - dates[0] + 1 - dates.length)],
  ];
}

function isNextMonth(score, outcome) {
  if (!month(score) || !month(outcome)) return false;
  return ordinal(outcome) === ordinal(score) + 1;
}

function validCohort(c, cutoff) {
  if (!c || !isNextMonth(c.score_month, c.outcome_month) || c.score_month > cutoff ||
      !count(c.predictions) || !c.predictions || !count(c.matched_final_outcomes) ||
      c.matched_final_outcomes > c.predictions) return false;
  if (c.outcome_month > cutoff)
    return c.status === "awaiting_horizon" && c.metrics === null && c.matched_final_outcomes === 0;
  if (c.matched_final_outcomes < c.predictions)
    return c.status === "incomplete" && c.metrics === null;
  const m = c.metrics;
  if (c.status !== "complete" || !m || !count(m.events) || m.events > c.predictions) return false;
  const singleClass = m.events === 0 || m.events === c.predictions;
  const rankMetric = value => singleClass ? value === null : rate(value);
  return rankMetric(m.roc_auc) && rankMetric(m.average_precision) && rate(m.brier_score) &&
    Number.isFinite(m.log_loss) && m.log_loss >= 0 && rate(m.mean_prediction) && rate(m.observed_fraction);
}

function rows(id, entries) {
  byId(id).replaceChildren(...entries.map(([label, value]) => {
    const row = document.createElement("div");
    row.className = "pair";
    const term = document.createElement("dt");
    const description = document.createElement("dd");
    term.textContent = label;
    description.textContent = value;
    row.append(term, description);
    return row;
  }));
}

const states = {
  complete: "Complete",
  awaiting_horizon: "Awaiting month close",
  incomplete: "Incomplete matching",
};

function render() {
  const c = report.cohorts[selector.selectedIndex];
  byId("monthly-scope").textContent = [report.model_id, "Closed through " + report.closed_through,
    report.source].filter(Boolean).join(" · ");
  [...strip.children].forEach((cell, i) => cell.setAttribute("aria-pressed", String(i === selector.selectedIndex)));
  const state = byId("monthly-state");
  state.textContent = states[c.status];
  state.dataset.state = c.status;
  const progress = byId("monthly-progress");
  progress.max = c.predictions;
  progress.value = c.matched_final_outcomes;
  byId("monthly-percent").textContent = percent(progress.value / progress.max);
  rows("monthly-coverage", [
    ["Outcome month", c.outcome_month],
    ["Final outcomes matched", integer.format(c.matched_final_outcomes) + " / " + integer.format(c.predictions)],
    ["Outcomes pending", integer.format(c.predictions - c.matched_final_outcomes)],
  ]);
  const notes = {
    awaiting_horizon: "The outcome month had not closed at the report cutoff.",
    incomplete: "Final outcomes are missing. Performance will be available when every prediction has a label.",
    complete: "All predictions have a final outcome.",
  };
  byId("monthly-note").textContent = notes[c.status];
  const metric = n => n === null ? "Unavailable · single outcome class" : n.toFixed(4);
  const m = c.metrics;
  const review = [];
  if (m && count(m.reviewed) && count(m.captured) && m.reviewed <= c.predictions &&
      m.captured <= Math.min(m.reviewed, m.events) && m.events - m.captured <= c.predictions - m.reviewed) {
    review.push(["Reviewed at " + percent(report.threshold) + " threshold", integer.format(m.reviewed)],
      ["Events captured / total", integer.format(m.captured) + " / " + integer.format(m.events)],
      ["Event capture", m.events ? percent(m.captured / m.events) : "Undefined · no events"]);
  }
  rows("monthly-metrics", m ? [
    ...review,
    ["Mean predicted risk", percent(m.mean_prediction)], ["Observed event rate", percent(m.observed_fraction)],
    ["ROC-AUC", metric(m.roc_auc)], ["Average precision", metric(m.average_precision)],
    ["Brier score", metric(m.brier_score)], ["Log loss", metric(m.log_loss)],
  ] : []);
}

// One cell for each score month in the imported report. Its fill is the share of final outcomes that were matched.
const strip = byId("monthly-strip");
function drawStrip() {
  strip.replaceChildren(...report.cohorts.map((cohort, i) => {
    const cell = document.createElement("button"), fill = document.createElement("i"), name = document.createElement("span");
    cell.type = "button";
    cell.dataset.state = cohort.status;
    cell.setAttribute("aria-label", cohort.score_month + ", " + states[cohort.status]);
    fill.style.height = 100 * cohort.matched_final_outcomes / cohort.predictions + "%";
    name.textContent = cohort.score_month;
    cell.append(fill, name);
    cell.addEventListener("click", () => { selector.selectedIndex = i; render(); });
    return cell;
  }));
}
selector.addEventListener("change", render);
fileInput.addEventListener("change", async () => {
  const file = fileInput.files[0];
  if (!file) return;
  const request = ++revision;
  fileInput.value = "";
  result.hidden = true;
  status.textContent = "Reading report…";
  try {
    const data = JSON.parse(await file.text());
    if (request !== revision) return;
    if (!data || !month(data.closed_through) || typeof data.model_id !== "string" || !data.model_id.trim() ||
        (data.source !== undefined && typeof data.source !== "string") ||
        !rate(data.threshold) || !Array.isArray(data.cohorts) || !data.cohorts.length ||
        !data.cohorts.every(c => validCohort(c, data.closed_through)) ||
        new Set(data.cohorts.map(c => c.score_month)).size !== data.cohorts.length)
      throw new Error("Invalid report");
    const timing = timingRows(data);
    rows("monthly-timing", timing);
    byId("monthly-audit").hidden = !timing.length;
    byId("monthly-origin").textContent = data.timing_audit?.sample === "synthetic"
      ? "Synthetic demonstration. These results cannot establish later-period performance."
      : "Unverified source. Confirm field definitions, posting times and label equivalence before interpreting performance.";
    report = data;
    selector.replaceChildren(...report.cohorts.map(c => new Option(c.score_month + " · " + states[c.status], c.score_month)));
    drawStrip();
    render();
    result.hidden = false;
    status.textContent = file.name;
  } catch {
    if (request === revision) status.textContent = "Could not read this outcome report. Select the JSON output from AEGIS monthly evaluation.";
  }
});
