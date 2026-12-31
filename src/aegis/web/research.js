import { interventionPanel } from "./intervention.js";
// Study descriptors identify the experimental design. All numerical results come from reports.
const fmt = (v, digits = 0) => v == null ? "Unavailable" : v.toLocaleString("en-US", {
  minimumFractionDigits: digits, maximumFractionDigits: digits
});
const pct = v => v == null ? "Unavailable" : fmt(100 * v, 2) + "%";
function element(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}
function link(label, href) {
  const node = element("a", label);
  node.href = href;
  return node;
}
function fields(items) {
  const dl = element("dl");
  for (const [label, value] of items) dl.append(element("dt", label), element("dd", value));
  return dl;
}
function table(caption, columns, rows) {
  const wrap = element("div");
  wrap.className = "table-wrap";
  const t = element("table");
  t.createCaption().textContent = caption;
  const head = t.createTHead().insertRow();
  for (const title of columns) {
    const th = element("th", title); th.scope = "col"; head.append(th);
  }
  const body = t.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    const th = element("th", values[0]); th.scope = "row"; row.append(th);
    for (const value of values.slice(1)) row.insertCell().textContent = value;
  }
  wrap.append(t);
  return wrap;
}
const rawURL = id => id === "sba-holdout-2022" ? "/api/v1/benchmarks/sba-2022" : "/api/v1/research/reports/" + id;
const study = {
  taiwan: ["Taiwan credit card default","UCI Default of Credit Card Clients","Existing card accounts · April–September 2005 statements","Recorded payment default in the following month","Stratified customer holdout within October 2005. Later-cohort performance remains untested.","https://doi.org/10.24432/C55S3H"],
  sba: ["SBA 7(a) small-business loans","U.S. Small Business Administration","Funded U.S. small-business loans","Recorded charge-off within 36 months of first disbursement","Year-separated evaluations. Only mature training outcomes enter each fit. The retrospective snapshot cannot establish historical field revisions or reporting delays.","https://data.sba.gov/dataset/7a-504-foia"],
  german: ["South German Credit","UCI South German Credit","Historical, stratified sample of German loans","Bad credit (kredit = 0). A fixed calendar horizon is unspecified.","Five stratified folds with pooled out-of-fold scores. Bad credits were oversampled. Probabilities and review yield describe this sample.","https://doi.org/10.24432/C5X89F"]
};
function pairTable(rows, first = "Logistic regression", second = "Histogram boosting", total = true) {
  if (total) {
    const sum = i => rows.reduce((a,r) => ({reviewed:a.reviewed+r[i].reviewed,caught:a.caught+r[i].caught}), {reviewed:0,caught:0});
    rows = [...rows, ["All periods", sum(1), sum(2)]];
  }
  return table("Charge-offs captured at equal review capacity",["Period","Reviewed per model",first,second,"Difference"], rows.map(([p,a,b])=>[p,fmt(a.reviewed),fmt(a.caught),fmt(b.caught),(b.caught>a.caught?"+":"")+fmt(b.caught-a.caught)]));
}
function comparison(d, direction) {
  const scores = table("Development validation", ["Model", "ROC-AUC", "AP", "Log loss"],
    Object.entries(d.metrics).map(([model, v]) => [model, fmt(v.roc_auc, 4), fmt(v.average_precision, 4), fmt(v.log_loss, 5)]));
  const loss = d.paired_log_loss ?? d.paired_log_loss_xgb_minus_logistic;
  const rows = [["Log loss (lower is better)", ...[loss.mean_delta, loss.lower_95, loss.upper_95].map(v => fmt(v, 5))]];
  if (d.paired_capture) {
    const capture = d.paired_capture;
    rows.push(["Event capture (percentage points, higher is better)",
      ...[capture.delta, capture.lower_95, capture.upper_95].map(v => v == null ? "Unavailable" : fmt(100 * v, 2))]);
  }
  return [scores, table("Paired differences · " + direction,
    ["Validation measure", "Difference", "Lower 95% bound", "Upper 95% bound"], rows)];
}
function monitoringPanel(report) {
  const label = element("label", "Distribution ");
  const select = element("select");
  select.add(new Option("Model score", "score"));
  for (const [key, feature] of Object.entries(report.features)) {
    select.add(new Option(key + " · PSI " + fmt(feature.psi, 5), key));
  }
  label.append(select);
  const controls = element("div");
  controls.className = "psi-controls";
  const display = element("label", "Display ");
  const mode = element("select");
  mode.id = "psi-mode";
  mode.add(new Option("Test minus validation", "gap"));
  mode.add(new Option("Absolute shares", "share"));
  display.append(mode);
  controls.append(label, display);
  const content = element("div");
  content.className = "psi-panel";
  const number = value => value.toLocaleString("en-US", {maximumSignificantDigits: 6});
  function draw() {
    const score = select.value === "score";
    const series = score ? report.score : report.features[select.value];
    const edges = series.cutoffs;
    const rows = series.reference_counts.map((ref, i) => {
      const current = series.current_counts[i];
      const interval = !edges.length ? "All values" : i === 0 ? "< " + number(edges[0])
        : i === edges.length ? "≥ " + number(edges[i - 1])
        : "[" + number(edges[i - 1]) + ", " + number(edges[i]) + ")";
      return [interval, fmt(ref), fmt(current), pct(ref / report.reference_customers),
        pct(current / report.current_customers), ""];
    });
    const differences = series.reference_counts.map((ref, i) =>
      100 * (series.current_counts[i] / report.current_customers - ref / report.reference_customers));
    const limit = Math.max(1, Math.ceil(Math.max(...differences.map(Math.abs))));
    const gap = mode.value === "gap";
    const grid = table("Validation and test distributions · raw counts and shares",
      ["Range", "Validation", "Test", "Validation %", "Test %", gap ? "Change · ±" + limit + " pp" : "Share · 0–100%"], rows);
    grid.tabIndex = 0;
    grid.setAttribute("role", "region");
    grid.setAttribute("aria-label", "Distribution comparison");
    grid.querySelectorAll("tbody tr").forEach((row, i) => {
      if (gap) {
        const delta = differences[i];
        const mark = element("div");
        mark.className = "psi-change";
        const track = element("span");
        track.setAttribute("aria-hidden", "true");
        const bar = element("i");
        const width = Math.abs(delta) * 50 / limit;
        bar.style.width = width + "%";
        bar.style.left = (delta < 0 ? 50 - width : 50) + "%";
        bar.classList.toggle("negative", delta < 0);
        track.append(bar);
        const signed = new Intl.NumberFormat("en-US", {signDisplay: "exceptZero",
          minimumFractionDigits: 2, maximumFractionDigits: 2});
        mark.append(track, element("b", signed.format(delta) + " pp"));
        row.lastElementChild.append(mark);
        return;
      }
      const bars = element("div");
      bars.className = "psi-bars";
      bars.setAttribute("aria-hidden", "true");
      for (const fraction of [series.reference_counts[i] / report.reference_customers,
                              series.current_counts[i] / report.current_customers]) {
        const bar = element("i");
        bar.style.width = 100 * fraction + "%";
        bars.append(bar);
      }
      row.lastElementChild.append(bars);
    });
    const summary = element("p", "Population stability index (PSI) · " + fmt(series.psi, 6) +
      (score ? "" : " · Test values outside validation range · " + fmt(series.current_outside_reference_range)));
    summary.setAttribute("role", "status");
    content.replaceChildren(summary, grid);
    if (gap) content.append(element("small", "Percentage points (pp) · Left means a smaller test share. The scale adjusts to the selected distribution."));
  }
  mode.addEventListener("change", draw);
  select.addEventListener("change", draw);
  draw();
  return [fields([["Reference", report.reference], ["Comparison", report.comparison],
    ["Flagged · validation / test", fmt(report.reference_reviewed) + " / " + fmt(report.current_reviewed)]]),
    element("p", "Both partitions share the October 2005 outcome month. PSI measures distribution differences within that cohort. Temporal drift remains untested."),
    controls, content, element("p", "PSI uses a pseudocount of " + fmt(report.pseudocount_per_bin, 1) +
      " per bin. Ranges include the lower bound and exclude the upper bound. Displayed cutoffs are rounded.")];
}

const stages = {
  "uci350-holdout": "Locked customer test",
  "uci350-comparison": "Development validation",
  "uci350-catboost-study": "Development validation",
  "uci350-forest-study": "Development validation",
  "uci350-capacity": "Development validation",
  "uci350-monitoring": "Within-cohort distribution comparison",
  "sba7a-36m": "Year-separated evaluation",
  "sba-challengers": "Exploratory year-separated evaluation",
  "sba-holdout-2022": "Separately selected cohort",
  "sba-calibration-2023": "Later-cohort calibration check",
  "south-german-credit": "Stratified cross-validation"
};
const registry = {
  taiwan: [
    ["uci350-holdout","Frozen test · raw XGBoost","make holdout", d => [
      fields([["Cohort",d.cohort],["Customers",fmt(d.customers)],["Input fields",d.feature_order.join(", ")],["Threshold",pct(d.review.threshold)],["Queue",fmt(d.review.true_positive)+" events in "+fmt(d.review.reviewed)+" reviewed accounts"],["Capture",pct(d.review.recall)]]),
      table("Locked customer holdout",["ROC-AUC","AP","Brier","Log loss","ECE"],[[d.metrics.roc_auc,d.metrics.average_precision,d.metrics.brier_score,d.metrics.log_loss,d.calibration.ece_10_fixed_bins].map(x=>fmt(x,5))]),
      table("Holdout bootstrap intervals (" + fmt(d.bootstrap.coverage * 100) + "%)",
        ["Measure", "Estimate", "Lower bound", "Upper bound"],
        [["ROC-AUC", "roc_auc", d.metrics.roc_auc], ["Brier score", "brier_score", d.metrics.brier_score],
         ["Event capture", "recall", d.review.recall]].map(([label, key, estimate]) => {
          const interval = d.bootstrap.intervals[key];
          const format = key === "recall" ? pct : value => fmt(value, 4);
          return [label, format(estimate), format(interval?.lower), format(interval?.upper)];
        })),
      element("p", fmt(d.bootstrap.draws) + " bootstrap draws · " + d.bootstrap.method + "."),
      table("Frozen review policy · observed outcomes", ["Queue", "Recorded event", "No recorded event"],
        [["Flagged for review", fmt(d.review.true_positive), fmt(d.review.false_positive)],
         ["Below review threshold", fmt(d.review.false_negative), fmt(d.review.true_negative)]]),
      link("Inspect risk bands and account explanations","/dashboard#risk-bands")
    ]],
    ["uci350-comparison","Logistic regression and XGBoost","make compare",d=>comparison(d, "XGBoost minus logistic regression")],
    ["uci350-catboost-study","CatBoost challenger","python -m aegis.catboost_study",d=>comparison(d, "CatBoost minus XGBoost")],
    ["uci350-forest-study","Random forest challenger","python -m aegis.forest_study",d=>comparison(d, "Random forest minus XGBoost")],
    ["uci350-capacity","Review capacity sensitivity","make capacity",d=>[table("Validation queues",["Capacity","Slots","XGBoost capture","Status-only capture"],d.scenarios.map(x=>[x.capacity_percent+"%",fmt(x.slots),pct(x.xgboost.event_capture),pct(x.status_only.event_capture)]))]],
    ["uci350-monitoring","Batch distribution monitoring","make monitor",monitoringPanel]
  ],
  sba: [
    ["sba7a-36m","Origination fields · 2017–2018","python benchmarks/aegis_sba_batch.py",d=>[
      element("p","Two logistic regressions: amount alone and five origination fields including snapshot term."),
      pairTable(d.annual.map(x=>[x.year,x.amount_only,x.origination]), "Amount only", "Five fields"),
      table("Five-field risk estimates",["Year","Mean predicted","Observed"],d.annual.map(x=>[x.year,pct(x.origination.mean_prediction),pct(x.observed_rate)]))
    ]],
    ["sba-challengers","Four-input challengers · 2017–September 2019","python benchmarks/sba_challengers.py",d=>[
      element("p","Logistic regression and histogram boosting use loan amount, sector, processing method and state. Loan term was removed after inspecting results. This comparison is exploratory."),
      pairTable(d.periods.map(x=>[x.start+" to "+x.stop_exclusive+" (exclusive)",x.models.logistic_without_term,x.models.hist_boost_without_term])),
      table("36-month charge-off risk by disbursement cohort",
        ["Disbursement dates (end exclusive)", "Loans", "Charge-offs", "Observed rate",
         "Logistic mean risk", "Boosting mean risk"],
        d.periods.map(p => [p.start + " to " + p.stop_exclusive, fmt(p.tested), fmt(p.events),
          pct(p.observed_rate), pct(p.models.logistic_without_term.mean_prediction),
          pct(p.models.hist_boost_without_term.mean_prediction)]))
    ]],
    ["sba-holdout-2022","Separate cohort · 2022","python benchmarks/sba_holdout_2022.py",d=>{
      const year = d.periods.year;
      const logistic = year.models.logistic_without_term;
      const boosting = year.models.hist_boost_without_term;
      if (![logistic.reviewed, boosting.reviewed, logistic.caught, boosting.caught].every(Number.isSafeInteger)
          || logistic.reviewed !== boosting.reviewed) {
        throw new Error("Inconsistent annual review counts");
      }
      const signed = value => value > 0 ? "+" + fmt(value) : fmt(value);
      const summary = fields([
        ["Reviewed per model", fmt(logistic.reviewed)],
        ["Logistic captures", fmt(logistic.caught)],
        ["Boosting captures", fmt(boosting.caught)],
        ["Difference", signed(boosting.caught - logistic.caught)]
      ]);
      summary.className = "annual-result";
      const interval = d.annual_extra_caught_paired_loan_bootstrap_95;
      const bounds = Array.isArray(interval) && interval.length === 2 && interval.every(Number.isFinite)
        ? interval.map(signed).join(" to ") : "Unavailable";
      return [element("p", "Recorded charge-offs within 36 months · annual review queue"),
        summary, element("p", "Paired loan-bootstrap 95% interval for the difference in captures · " + bounds),
        link("Open source report", rawURL("sba-holdout-2022")),
        fields([["Training loans", fmt(d.train)], ["Test loans / events", fmt(year.loans) + " / " + fmt(year.events)],
          ["Boosting predicted / observed", pct(boosting.mean_prediction) + " / " + pct(year.events / year.loans)]]),
        element("p", "Both models use amount, sector, processing method and state. Training outcome windows closed before January 2022. Each quarterly queue is ranked independently."),
        pairTable(Object.entries(d.periods).map(([k,x])=>[k,x.models.logistic_without_term,x.models.hist_boost_without_term]), "Logistic regression", "Histogram boosting", false)];
    }],
    ["sba-calibration-2023","Probability calibration · January–September 2023","python benchmarks/sba_calibration_2023.py",d=>[
      element("p",`The four-input boosting model used training windows closed before January 2022. An intercept-only adjustment fitted on ${fmt(d.calibration_loans)} mature ${d.calibration_year} loans lowered absolute risk estimates. Underprediction persisted and log loss increased.`),
      table("Evaluation cohort · "+fmt(d.periods.all.loans)+" loans",["Score","Mean predicted","Observed","Log loss","Captured"],["raw","calibrated"].map(k=>{
        const p=d.periods.all,v=p[k];return [k,pct(v.mean_prediction),pct(p.observed_rate),fmt(v.log_loss,5),fmt(v.caught)];
      })),
      table("Quarterly calibration by first disbursement", ["Quarter", "Loans", "Observed risk",
        "Base risk", "Adjusted risk", "Base log loss", "Adjusted log loss"],
        Object.entries(d.periods).filter(([period]) => /^Q[1-4]$/.test(period)).map(([period, p]) =>
          [period, fmt(p.loans), pct(p.observed_rate), pct(p.raw.mean_prediction),
            pct(p.calibrated.mean_prediction), fmt(p.raw.log_loss, 5), fmt(p.calibrated.log_loss, 5)]))
    ]]
  ],
  german: [["south-german-credit","Out-of-fold credit classification","python benchmarks/south_german.py",d=>[
    fields([["Model","Logistic regression"],["Loans / bad credits",fmt(d.loans)+" / "+fmt(d.bad)+" ("+pct(d.bad/d.loans)+")"],["Review budget",fmt(d.reviewed)],["Captured / random expectation",fmt(d.bad_in_review)+" / "+fmt(d.random_expected)],["ROC-AUC",fmt(d.roc_auc,4)],["Log loss / training-fold prior",fmt(d.log_loss,4)+" / "+fmt(d.prior_log_loss,4)],["Inputs ("+d.inputs.length+")",d.inputs.join(", ")],["Protocol",d.validation]]),
    table("Out-of-fold review outcomes", ["Queue", "Loans", "Bad credits", "Bad-credit rate"],
      [["Selected for review", d.reviewed, d.bad_in_review],
       ["Outside review queue", d.loans - d.reviewed, d.bad - d.bad_in_review]].map(([label, loans, bad]) =>
        [label, fmt(loans), fmt(bad), pct(loans > 0 ? bad / loans : null)])),
    element("p", "Rates describe the historical sample, which oversampled bad credits.")
  ]]]
};
async function reportDigest(reportBytes) {
  const bytes = new Uint8Array(await crypto.subtle.digest("SHA-256", reportBytes));
  return Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
}

function featureContract(id, report) {
  if (id === "uci350-capacity") return ["LIMIT_BAL", "PAY_0", "PAY_2", "PAY_3", "PAY_4", "PAY_5", "PAY_6",
    ...["BILL_AMT", "PAY_AMT"].flatMap(prefix => Array.from({length: 6}, (_, i) => prefix + (i + 1)))];
  if (id === "sba-challengers") return report.features;
  if (id.startsWith("sba-")) return ["log_approval", "sector", "ProcessingMethod", "ProjectState"];
  return report.feature_order || report.inputs ||
    (Array.isArray(report.features) ? report.features : Object.keys(report.features || {}));
}

function lineageConflicts(id, report, record) {
  const checks = [
    ["report path", record.report_path, "reports/" + id + ".json"],
    ["feature order", record.feature_contract, featureContract(id, report)]
  ];
  if (id.startsWith("uci350-")) {
    for (const field of ["source_archive_sha256", "manifest_sha256", "booster_sha256", "policy_sha256"]) {
      if (id === "uci350-holdout" || Object.hasOwn(report, field)) checks.push([field, record[field], report[field]]);
    }
  } else if (id.startsWith("sba-") && id !== "sba-challengers") {
    checks.push(["source order", record.dataset_sha256_in_generator_order, report.source_hashes]);
  } else {
    checks.push(["dataset", record.dataset_sha256, report.sha256]);
  }
  return checks.filter(([, actual, expected]) => expected == null ||
    JSON.stringify(actual) !== JSON.stringify(expected)).map(([name]) => name);
}

const rebuildModes = {
  "uci350-comparison": "bytes", "uci350-capacity": "bytes", "uci350-monitoring": "bytes",
  "uci350-forest-study": "numeric", "uci350-catboost-study": "bytes",
  "sba7a-36m": "bytes", "sba-challengers": "json"
};
const modeLabel = {bytes: "Byte-identical", json: "JSON equal", numeric: "Within tolerance"};

function validRebuild(id, record) {
  if (!Object.hasOwn(rebuildModes, id)) return true;
  const mode = rebuildModes[id];
  if (record.comparison !== mode || !/^[a-f0-9]{64}$/.test(record.rebuilt_sha256) ||
      !Array.isArray(record.differences)) return false;
  if ((mode === "bytes") !== (record.rebuilt_sha256 === record.report_sha256)) return false;
  if (mode !== "numeric") return record.differences.length === 0 && record.absolute_tolerance === 0;
  return record.absolute_tolerance === 1e-12 && record.differences.length > 0 &&
    record.differences.every(({path, published, rebuilt}) =>
      /^\/(metrics|paired_capture|paired_log_loss)\//.test(path) &&
      Number.isFinite(published) && Number.isFinite(rebuilt) && published !== rebuilt &&
      Math.abs(published - rebuilt) <= record.absolute_tolerance);
}

const replayIds = new Set([...Object.keys(rebuildModes), "sba-calibration-2023", "uci350-holdout", "sba-holdout-2022", "south-german-credit"]);

async function inspectReplay(id, reportBytes, report) {
  try {
    const response = await fetch(rawURL(id + ".lineage"), {cache: "no-store", signal: AbortSignal.timeout(15000)});
    if (!response.ok) return {state: "Record unavailable"};
    const record = await response.json();
    if (record.schema_version !== 1 || record.research_id !== id ||
        record.evidence_type !== "verified replay of published JSON" ||
        !/^[a-f0-9]{64}$/.test(record.report_sha256)) return {state: "Invalid record"};
    const digest = await reportDigest(reportBytes);
    if (digest !== record.report_sha256) return {state: "Digest mismatch", record};
    if (!validRebuild(id, record)) return {state: "Invalid rebuild evidence"};
    const conflicts = lineageConflicts(id, report, record);
    if (conflicts.length) return {state: "Metadata conflict", conflicts, record};
    const sources = id === "uci350-holdout" ? {"src/aegis/holdout.py": record.evaluator_sha256}
      : record.replay_source_sha256;
    const hashes = Object.entries(sources || {});
    if (!hashes.length || !hashes.every(([, hash]) => /^[a-f0-9]{64}$/.test(hash)) ||
        !record.runtime || !record.reproduction_command || !record.replay_checkout_head)
      return {state: "Invalid record"};
    return {state: "Replay match", record, digest, hashes};
  } catch {
    dispatchEvent(new Event("aegis:load-failed"));
    return {state: "Check unavailable"};
  }
}

async function autoInventory() {
  try {
    const response = await fetch(rawURL("recorded-auto-replays"), {cache:"no-store", signal:AbortSignal.timeout(15000)});
    if (!response.ok) return null;
    return await response.json();
  } catch { return null; }
}

function autoReplayState(book, slug, data, digest) {
  if (!book) return "Record unavailable";
  const {report,runner} = autoRecord(slug);
  const record = book.records?.[report];
  const valid = value => typeof value === "string" && /^[0-9a-f]{64}$/.test(value);
  if (book.schema_version !== 1 || !record || data.research_id !== report ||
      record.report_path !== "reports/" + report + ".json" || record.runner !== runner + ".py" ||
      record.comparison !== "bytes" || !valid(record.report_sha256) ||
      !valid(book.source_sha256?.[record.runner]) ||
      !["python","numpy","scipy","sklearn"].every(k => typeof book.runtime?.[k] === "string" && book.runtime[k]))
    return "Invalid record";
  if (record.report_sha256 !== digest || record.rebuilt_sha256 !== digest) return "Digest mismatch";
  for (const [key,suffix] of [["manifest_sha256","sources"],["source_manifest_sha256","sources"],["plan_sha256","plan"]]) {
    if (Object.hasOwn(data,key) && (!valid(data[key]) || book.source_sha256[runner + "_" + suffix + ".json"] !== data[key]))
      return "Source mismatch";
  }
  return "Replay match";
}

async function checkReport(id, slug, inventory) {
  try {
    const response = await fetch(rawURL(id), {cache: "no-store", signal: AbortSignal.timeout(15000)});
    if (!response.ok) return {state: "Report unavailable"};
    const bytes = await response.arrayBuffer();
    const data = JSON.parse(new TextDecoder().decode(bytes));
    if (!data || typeof data !== "object" || Array.isArray(data) || !Object.keys(data).length)
      return {state: "Invalid report"};
    if (slug) return {readable:true, state:autoReplayState(await inventory, slug, data, await reportDigest(bytes))};
    const check = replayIds.has(id) ? await inspectReplay(id, bytes, data) : {state: "Report only"};
    return {...check, readable: true};
  } catch (error) {
    return {state: error instanceof SyntaxError ? "Invalid report" : "Report unavailable"};
  }
}

function supportingEvidence(intro, search) {
  const capacity = "?study=taiwan&experiment=uci350-capacity#";
  const studies = [
    ["uci350-group-ablation", "Feature family ablation", capacity + "group-ablation",
      "Taiwan · October 2005 development validation · 19 inputs, four refits. Paired bootstrap intervals are pointwise."],
    ["uci350-refit-stability", "Training sample stability", capacity + "refit-stability",
      "Taiwan · October 2005 development validation · Training bootstrap with a fixed review budget. Percentiles describe refits."],
    ["uci350-subgroup-stability", "Subgroup queue turnover", "/dashboard/governance#subgroup-stability",
      "Taiwan · October 2005 development validation · Reuses the training refits for age, recorded sex, education and repayment groups."],
    ["sba-intervention-2022", "Intervention break-even", "?study=sba&experiment=sba-holdout-2022#intervention",
      "SBA 7(a) · 2022 loans · 36-month charge-offs. Only the published default scenario is recorded. Savings are hypothetical."]
  ];
  const block = element("section");
  block.id = "supporting-evidence";
  block.append(element("h3", "Supporting analyses"),
    element("p", "These analyses reuse published cohorts. They are counted separately from primary experiments."));
  const message = element("p", "Checking recorded replays…");
  message.setAttribute("role", "status");
  block.append(message);
  const rows = studies.map(([id, title, url, note]) => {
    const row = element("div"), badge = element("span", "Checking…");
    row.className = "support-row";
    const info = element("div");
    info.append(link(title, url), element("code", id), element("small", note));
    const proof = element("details");
    proof.append(element("summary", "Lineage"));
    row.append(info, badge, proof);
    block.append(row);
    return {row, id, badge, proof, searchText: (id + " " + title + " " + note).toLowerCase()};
  });
  const button = element("button", "Recheck supporting reports");
  block.append(button, link("Replay inventory (JSON)", rawURL("supporting-replays")));
  intro.append(block);
  function filter() {
    const terms = search.value.toLowerCase().trim().split(/\s+/);
    for (const item of rows) item.row.hidden = !terms.every(t => item.searchText.includes(t));
    block.hidden = rows.every(item => item.row.hidden);
    return rows.filter(item => !item.row.hidden).length;
  }
  async function check() {
    button.disabled = true;
    message.textContent = "Checking recorded replays…";
    for (const {badge, proof} of rows) {
      badge.textContent = "Checking…";
      proof.replaceChildren(element("summary", "Lineage"));
    }
    const read = async url => {
      const r = await fetch(url, {cache:"no-store"});
      if (!r.ok) throw Error();
      return r;
    };
    try {
      const [book, states] = await Promise.all([rawURL("supporting-replays"),
        "/api/v1/research/supporting-status"].map(async url => (await read(url)).json()));
      const results = await Promise.all(rows.map(async ({id, badge, proof}) => {
        try {
          const record = book.records[id];
          const digest = await reportDigest(await (await read(rawURL(id))).arrayBuffer());
          if (states[id] !== true || record.research_id !== id || record.comparison !== "bytes" ||
              digest !== record.report_sha256 || digest !== record.rebuilt_sha256) throw Error();
          proof.append(element("p", "The published bytes match a recorded replay. The server checks parent and source hashes without retraining."),
            link("Report JSON", rawURL(id)), fields([["Report SHA-256", digest],
              ...Object.entries(record.parents), ["Replay environment", JSON.stringify(book.environment)],
              ["Tracked source files", Object.keys(record.source_sha256).length]]),
            element("code", record.command));
          badge.textContent = "Replay match";
          return true;
        } catch {
          badge.textContent = "Needs attention";
          proof.append(element("p", "Report, lineage or source files are missing or inconsistent."));
          return false;
        }
      }));
      message.textContent = results.filter(Boolean).length + " of " + rows.length + " supporting replays matched";
    } catch {
      message.textContent = "Verification unavailable. Recheck supporting reports.";
      for (const {badge, proof} of rows) {
        badge.textContent = "Unverified";
        proof.append(element("p", "Inventory or verification service unavailable."));
      }
    } finally { button.disabled = false; }
  }
  button.addEventListener("click", check);
  check();
  return filter;
}

function evidenceCoverage() {
  const panel = element("details");
  panel.id = "evidence-coverage";
  const entries = Object.entries(registry).flatMap(([key, experiments]) =>
    experiments.map(([id, label]) => ({key, id, label})));
  for (const [,group] of autoStudies) {
    for (const [slug,label] of group) {
      const {id,report} = autoRecord(slug);
      entries.push({key:"auto", id:report, route:id, label, slug});
    }
  }
  const summary = element("summary", "Recorded replay coverage · " + entries.length + " experiments");
  const status = element("p");
  status.setAttribute("role", "status");
  const tools = element("div");
  const label = element("label", "Show evidence ");
  const filter = element("select");
  for (const [name, key] of [["All experiments", "all"], ["Replay match", "match"],
    ["Report only", "only"], ["Needs attention", "issue"]]) filter.add(new Option(name, key));
  label.append(filter);
  const refresh = element("button", "Recheck reports");
  refresh.type = "button";
  tools.append(label, refresh);
  const wrap = table("Published reports and recorded replays", ["Research ID", "Study", "Report", "Replay status"], []);
  wrap.tabIndex = 0;
  wrap.setAttribute("aria-label", "Research evidence coverage");
  const body = wrap.querySelector("tbody");
  const empty = element("p", "No experiments in this category.");
  empty.hidden = true;
  panel.append(summary, status, tools, wrap, empty,
    element("p", "Replay match checks report bytes and metadata against a recorded replay. Report only means readable JSON with no replay configured. This check does not run training or verify the current source checkout."));
  function applyFilter() {
    for (const row of body.rows) row.hidden = filter.value !== "all" && row.dataset.kind !== filter.value;
    empty.hidden = !body.rows.length || Boolean(body.querySelector("tr:not([hidden])"));
  }
  async function run() {
    if (refresh.disabled) return;
    refresh.disabled = filter.disabled = true;
    body.replaceChildren();
    empty.hidden = true;
    let done = 0;
    status.textContent = "Checking published reports…";
    const inventory = autoInventory();
    const results = await Promise.all(entries.map(async ({id,slug}) => {
      const result = await checkReport(id, slug, inventory);
      status.textContent = "Checked " + (++done) + " of " + entries.length + " reports…";
      return result;
    }));
    const counts = {match: 0, only: 0, issue: 0};
    results.forEach(({state, readable, conflicts}, i) => {
      const {key, id, label, route, slug} = entries[i];
      const row = body.insertRow();
      const kind = state === "Replay match" ? "match" : state === "Report only" ? "only" : "issue";
      row.dataset.kind = kind;
      counts[kind]++;
      const heading = element("th");
      heading.scope = "row";
      const jump = link(id, "?study=" + key + "&experiment=" + (route || id));
      jump.title = label;
      heading.append(jump);
      row.append(heading);
      row.insertCell().textContent = slug ? "Auto Credit Research" : study[key][0];
      const source = row.insertCell();
      if (readable) source.append(link("JSON", rawURL(id)));
      else source.textContent = "—";
      const mode = slug ? modeLabel.bytes : modeLabel[rebuildModes[id]];
      row.insertCell().textContent = conflicts ? state + " · " + conflicts.join(", ") :
        kind === "match" && mode ? state + " · " + mode : state;
    });
    status.textContent = results.filter(r => r.readable).length + "/" + entries.length +
      " readable reports · Replay matches " + counts.match + " · Report only " + counts.only + " · Needs attention " + counts.issue;
    refresh.disabled = filter.disabled = false;
    applyFilter();
  }
  filter.onchange = applyFilter;
  refresh.onclick = run;
  panel.ontoggle = () => { if (panel.open && !body.rows.length) run(); };
  return panel;
}

async function showReplay(pane, reportBytes, id, report) {
  const details = element("details");
  const status = element("p", "Checking the published replay record…");
  status.setAttribute("role", "status");
  details.append(element("summary", "Replay verification"), status);
  pane.append(details);
  const url = rawURL(id + ".lineage");
  try {
    const {state, record, digest, hashes, conflicts} = await inspectReplay(id, reportBytes, report);
    if (record) details.append(link("Open replay record", url));
    if (state === "Digest mismatch") {
      status.textContent = "The displayed report differs from the recorded replay.";
      return;
    }
    if (conflicts) {
      status.textContent = "Report bytes match, but replay metadata conflicts with the study: " + conflicts.join(", ");
      return;
    }
    if (state !== "Replay match") throw Error();
    details.append(fields([
      ...(record.comparison ? [["Rebuild comparison", modeLabel[record.comparison]],
        ["Rebuilt SHA-256", record.rebuilt_sha256],
        ...(record.comparison === "numeric" ? [["Absolute tolerance", record.absolute_tolerance],
          ["Floating-point differences", record.differences.length]] : [])] : []),
      ["Replay checkout", record.replay_checkout_head],
      ["Report SHA-256", digest],
      ...Object.entries(record.runtime),
      ["Reproduce", record.reproduction_command],
      ["Limitation", record.limitation]
    ]), element("h4", "Recorded source files · SHA-256"),
    fields(hashes), element("p", "Source fingerprints identify the files used in the recorded run. The browser checks the report and its metadata. It does not run the training code."));
    status.textContent = "The displayed report matches the recorded replay.";
  } catch {
    dispatchEvent(new Event("aegis:load-failed"));
    status.textContent = "Replay verification unavailable.";
  }
}

function marginalCapture(rows) {
  const zero = {capacity_percent: 0, reviewed_per_model: 0, logistic_caught: 0, boosting_caught: 0};
  const bands = rows.map((row, index) => {
    const previous = rows[index - 1] ?? zero;
    const reviewed = row.reviewed_per_model - previous.reviewed_per_model;
    const logistic = row.logistic_caught - previous.logistic_caught;
    const boosting = row.boosting_caught - previous.boosting_caught;
    return {label: previous.capacity_percent + "–" + row.capacity_percent + "%", reviewed, logistic, boosting};
  });
  const panel = element("div");
  panel.append(table("Additional reviews and captured charge-offs by rank band",
    ["Rank band", "Additional reviews per model", "Logistic cases", "Reviews per logistic case",
      "Boosting cases", "Reviews per boosting case"], bands.map(b => [b.label, fmt(b.reviewed),
        fmt(b.logistic), b.logistic ? fmt(b.reviewed / b.logistic, 1) : "—",
        fmt(b.boosting), b.boosting ? fmt(b.reviewed / b.boosting, 1) : "—"])));
  const scenario = element("details");
  const costLabel = element("label", "Cost per additional review (USD) ");
  const cost = element("input");
  cost.type = "number";
  cost.min = "0";
  cost.step = "0.01";
  costLabel.append(cost);
  const bandLabel = element("label", "Review band ");
  const select = element("select");
  for (const b of bands) select.add(new Option(b.label));
  bandLabel.append(select);
  const output = element("p");
  output.setAttribute("role", "status");
  const money = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
  function update() {
    const b = bands[select.selectedIndex];
    const total = cost.valueAsNumber * b.reviewed;
    if (!cost.validity.valid || !Number.isFinite(total)) {
      output.textContent = "Enter a nonnegative cost in USD, to the nearest cent.";
      return;
    }
    const threshold = cases => cases ? money.format(total / cases) : "Unavailable (zero cases)";
    output.textContent = "Additional review cost: " + money.format(total) +
      ". Required average benefit per captured case: logistic regression " + threshold(b.logistic) +
      ", histogram boosting " + threshold(b.boosting) + ".";
  }
  cost.addEventListener("input", update);
  select.addEventListener("change", update);
  update();
  scenario.append(element("summary", "Break-even review cost scenario"),
    element("p", "Divide the additional review cost by historical charge-offs captured in the selected band. Actual intervention benefits are unknown."),
    bandLabel, costLabel, output);
  panel.append(scenario);
  return panel;
}

function captureIntervals(rows) {
  const figure = element("figure");
  figure.className = "capture-intervals";
  figure.append(element("figcaption", "Additional charge-offs captured by boosting · pointwise 95% intervals"));
  if (!rows.length || rows.some(r => !Array.isArray(r.paired_95_interval) ||
      r.paired_95_interval.length !== 2 || ![r.difference, ...r.paired_95_interval].every(Number.isFinite))) {
    figure.append(element("p", "Interval data unavailable."));
    return figure;
  }
  const values = rows.flatMap(r => [r.difference, ...r.paired_95_interval]);
  const low = Math.floor(Math.min(0, ...values) / 10) * 10;
  const high = Math.max(low + 10, Math.ceil(Math.max(0, ...values) / 10) * 10);
  const position = v => ((v - low) / (high - low) * 100) + "%";
  for (const r of rows) {
    const [lower, upper] = r.paired_95_interval;
    const row = element("div");
    row.className = "interval-row";
    const track = element("span");
    track.className = "interval-track";
    track.setAttribute("aria-hidden", "true");
    const line = element("i");
    const point = element("b");
    line.style.left = position(lower);
    line.style.right = (100 - parseFloat(position(upper))) + "%";
    point.style.left = position(r.difference);
    track.style.setProperty("--zero", position(0));
    track.append(line, point);
    row.append(element("span", r.capacity_percent + "% budget"), track,
      element("span", (r.difference > 0 ? "+" : "") + fmt(r.difference)));
    figure.append(row);
  }
  figure.append(element("p", "The vertical mark indicates zero extra cases. Each dot shows the observed difference. Lines show uncertainty on the same scale across budgets. Exact limits appear in the table."));
  return figure;
}

function reviewEconomics(digest) {
  const panel = element("details");
  panel.id = "review-economics";
  const form = element("form");
  const output = element("div");
  const status = element("p");
  status.setAttribute("role", "status");
  const money = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
  const usd = cents => money.format(cents / 100);
  function amount(title) {
    const label = element("label", title);
    const input = element("input");
    input.type = "text";
    input.inputMode = "decimal";
    input.placeholder = "0.00";
    input.required = true;
    input.maxLength = 12;
    label.append(input);
    form.append(label);
    return input;
  }
  const cost = amount("Review cost per loan (USD)");
  const benefit = amount("Assumed benefit per captured case (USD)");
  const button = element("button", "Compare budgets");
  button.type = "submit";
  form.append(button);
  const cents = input => {
    const value = input.value.trim();
    if (!/^\d+(?:\.\d{1,2})?$/.test(value)) return null;
    const [whole, fraction = ""] = value.split(".");
    const result = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
    return result <= 1e10 ? result : null;
  };
  let revision = 0;
  function clear() {
    revision++;
    output.replaceChildren();
    status.textContent = "";
  }
  form.addEventListener("input", clear);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    clear();
    const current = revision;
    const payload = {capacity_sha256: digest, cost_cents: cents(cost), benefit_cents: cents(benefit)};
    if (payload.cost_cents === null || payload.benefit_cents === null) {
      status.textContent = "Use amounts from $0 to $100,000,000 with up to two decimal places.";
      return;
    }
    status.textContent = "Checking capacity evidence…";
    try {
      const response = await fetch("/api/v1/scenarios/sba-2022-review", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
      });
      if (!response.ok) throw Error();
      const result = await response.json();
      if (revision !== current) return;
      if (result.capacity_sha256 !== digest) throw Error();
      const grid = table("Hypothetical annual net value · USD",
        ["Budget", "Reviews", "Review spend", "Logistic net", "Boosting net", "Boosting − logistic"],
        result.rows.map(r => [r.budget + "%", fmt(r.reviews), usd(r.cost_cents), usd(r.logistic.net_cents),
          usd(r.boosting.net_cents), usd(r.gap_cents)]));
      const steps = table("Change in net value from expanding each queue · USD",
        ["Budget change", "Logistic regression", "Histogram boosting"],
        result.rows.map((r, i, rows) => [(rows[i - 1]?.budget ?? 0) + " → " + r.budget + "%",
          usd(r.logistic.increment_cents), usd(r.boosting.increment_cents)]));
      for (const wrap of [grid, steps]) {
        wrap.tabIndex = 0;
        wrap.setAttribute("role", "region");
        wrap.setAttribute("aria-label", wrap.querySelector("caption").textContent);
      }
      output.append(grid, steps);
      status.textContent = "Scenario calculated against a $0 no-review baseline. Negative values indicate a shortfall.";
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      if (revision === current) status.textContent = "Could not verify the scenario against this report. Refresh and retry.";
    }
  });
  panel.append(element("summary", "Review economics · SBA 2022"),
    element("p", "Net value = captured cases × assumed average benefit − reviews × unit cost. Include the chance of successful intervention in your benefit assumption."),
    element("p", "Both models use the same assumptions. Historical charge-offs do not establish preventable losses or realized savings. Fixed costs are excluded."),
    form, status, output);
  return panel;
}

async function showCapacity(pane, reportBytes) {
  const detail = element("details");
  const status = element("p", "Loading annual review budgets…");
  detail.append(element("summary", "Annual review capacity sensitivity"), status);
  pane.append(detail);
  const url = rawURL("sba-capacity-2022");
  try {
    const response = await fetch(url);
    if (!response.ok) throw Error();
    const capacityBytes = await response.arrayBuffer();
    const data = JSON.parse(new TextDecoder().decode(capacityBytes));
    const digest = await reportDigest(reportBytes);
    if (digest !== data.parent_report_sha256) throw Error();
    detail.append(table("Recorded charge-offs in each annual queue",
      ["Budget", "Reviewed per model", "Logistic regression", "Histogram boosting", "Difference", "Pointwise 95% interval"],
      data.capacities.map(r => [r.capacity_percent + "%", fmt(r.reviewed_per_model),
        fmt(r.logistic_caught), fmt(r.boosting_caught), (r.difference > 0 ? "+" : "") + fmt(r.difference),
        r.paired_95_interval?.map(v => new Intl.NumberFormat("en-US", {signDisplay:"exceptZero", maximumFractionDigits:3}).format(v)).join(" to ") ?? "Unavailable"])),
      captureIntervals(data.capacities),
      marginalCapture(data.capacities),
      interventionPanel(await reportDigest(capacityBytes), element, table),
      reviewEconomics(await reportDigest(capacityBytes)),
      element("p", "Each band uses the additional loans in each model’s own ranked queue. Reviews per case equals additional reviews divided by charge-offs captured in that band."),
      link("Open capacity study report", url), element("p", "Reproduce with python benchmarks/sba_capacity_2022.py"));
    status.textContent = data.scope;
    function openScenario() {
      if (!["#review-economics", "#intervention"].includes(location.hash)) return;
      const scenario = detail.querySelector(location.hash);
      detail.open = scenario.open = true;
      scenario.querySelector("summary").focus();
      scenario.scrollIntoView({block: "center"});
    }
    openScenario();
    window.addEventListener("hashchange", openScenario);
  } catch {
    dispatchEvent(new Event("aegis:load-failed"));
    if (["#review-economics", "#intervention"].includes(location.hash)) detail.open = true;
    status.textContent = "Matching capacity study unavailable.";
  }
}

function evaluationFields(id, d) {
  if (id === "south-german-credit") {
    return [["Evaluation cohort", fmt(d.loans) + " historical loans with pooled out-of-fold predictions"],
      ["Training design", d.validation]];
  }
  if (id === "uci350-monitoring") {
    return [["Reference partition", d.reference], ["Comparison partition", d.comparison]];
  }
  if (id.startsWith("uci350-")) {
    const cohort = id === "uci350-holdout"
      ? fmt(d.customers) + " customers · locked test · " + d.cohort
      : fmt(d.validation_customers ?? d.validation_accounts ?? d.customers) + " customers · development validation · October 2005";
    return [["Evaluation cohort", cohort], ["Split design", "Stratified customer partitions within one outcome month"]];
  }
  if (id === "sba7a-36m" || id === "sba-challengers") {
    const cohorts = id === "sba7a-36m" ? d.annual.map(p => String(p.year))
      : d.periods.map(p => p.start + " to " + p.stop_exclusive + " (exclusive)");
    return [["First-disbursement cohorts", cohorts.join(" / ")],
      ["Training cutoff", "Outcome windows closed before the start of each evaluation year"]];
  }
  const base = [["Base model training cutoff", "36-month outcome windows closed before January 1, 2022"]];
  if (id === "sba-calibration-2023") {
    return [...base, ["Calibration cohort", fmt(d.calibration_loans) + " loans first disbursed in " +
      d.calibration_year + " with outcome windows closed before January 1, 2023"],
      ["First-disbursement cohort", d.test_start + " to " + d.test_stop_exclusive + " (exclusive)"]];
  }
  if (id === "sba-holdout-2022") {
    return [...base, ["First-disbursement cohort", fmt(d.periods.year.loans) + " loans in calendar 2022"]];
  }
  return [];
}

async function showSensitivity(pane, bytes, parent) {
  const url = rawURL("sba-temporal-sensitivity");
  const panel = element("details");
  panel.id = "temporal-sensitivity";
  const status = element("p", "Checking source report…");
  status.setAttribute("role", "status");
  panel.append(element("summary", "Temporal robustness and loan-term sensitivity"), status);
  pane.append(panel);
  try {
    const response = await fetch(url);
    if (!response.ok) throw Error();
    const d = await response.json();
    if (d.parent_sha256 !== await reportDigest(bytes) || d.source_sha256 !== parent.sha256 ||
        d.parent !== "reports/sba-challengers.json" || d.research_id !== "sba-temporal-sensitivity") {
      status.textContent = "Sensitivity results withheld. Source fingerprints do not match.";
      return;
    }
    const signed = (v, digits = 0) => (v > 0 ? "+" : "") + fmt(v, digits);
    const windowLabel = p => p.start.slice(0, 4) + (p.stop_exclusive.endsWith("-10-01") ? " Jan–Sep" : "");
    const gaps = d.omissions.map(r => r.gap);
    if (gaps.length !== 3 || !gaps.every(Number.isInteger)) throw Error();
    const omissionTable = table("Four inputs · boosting minus logistic regression in the two retained windows",
      ["Omitted", "Reviews per model", "Charge-offs", "Extra cases", "Capture gap (pp)"],
      d.omissions.map(r => [windowLabel(d.periods.find(p => p.start === r.omitted)), fmt(r.reviewed),
        fmt(r.events), signed(r.gap), signed(r.capture_gap_pp, 2)]));
    const termTable = table("Cases captured with snapshot term minus cases captured without it",
      ["Window", "Reviews per model", "Logistic change", "Boosting change"],
      d.periods.map(p => [windowLabel(p), fmt(p.reviewed), signed(p.logistic_term_gain), signed(p.hist_boost_term_gain)]));
    status.textContent = "Across the three omissions, the difference ranges from " +
      signed(Math.min(...gaps)) + " to " + signed(Math.max(...gaps)) + " captured charge-offs.";
    panel.append(element("p", d.design), omissionTable,
      element("p", "The gap in percentage points uses all recorded events in the retained windows. These overlapping comparisons do not provide a confidence interval."),
      element("h4", "Sensitivity to loan term"), termTable,
      element("p", d.limitation + " A large change warrants a field-history audit. It cannot establish leakage or prospective performance."),
      link("Open sensitivity report", url), element("code", "python benchmarks/sba_temporal_sensitivity.py"));
  } catch {
    dispatchEvent(new Event("aegis:load-failed"));
    status.textContent = "Sensitivity report unavailable. The original cohort results remain available.";
  }
}

function showGroupAblation(pane, capacity) {
  const panel = element("details");
  panel.id = "group-ablation";
  const status = element("p", "Checking validation evidence…");
  status.setAttribute("role", "status");
  panel.append(element("summary", "Feature sensitivity · Which accounts enter review?"), status);
  pane.append(panel);
  const id = "uci350-group-ablation";
  panel.addEventListener("toggle", async () => {
    if (!panel.open || panel.dataset.loaded) return;
    panel.dataset.loaded = "pending";
    try {
      const [report, comparison] = await Promise.all([id, "uci350-comparison"].map(async name => {
        const response = await fetch(rawURL(name));
        if (!response.ok) throw Error();
        return response.arrayBuffer();
      }));
      const d = JSON.parse(new TextDecoder().decode(report));
      const budget = capacity.scenarios.find(s => s.capacity_percent === 10);
      if (await reportDigest(report) !== "b3f4f320d62d3677b8d2b744501b1a1a0dddf64cca0369160467189e3012362a" ||
          d.comparison_sha256 !== await reportDigest(comparison) ||
          d.research_id !== id || d.partition !== "validation" || capacity.partition !== d.partition ||
          d.manifest_sha256 !== capacity.manifest_sha256 || d.outcome_month !== capacity.outcome_month ||
          d.customers !== capacity.customers || d.events !== capacity.events ||
          d.slots !== budget?.slots || d.expected_captured !== budget.xgboost.expected_events_reviewed) {
        status.textContent = "Results withheld. The published report or validation evidence does not match.";
        return;
      }
      const label = element("label", "Measure ");
      const select = element("select");
      select.add(new Option("Event capture", "capture"));
      select.add(new Option("Log loss", "loss"));
      label.append(select);
      const output = element("div");
      const families = {repayment_status: "Repayment status", statements: "Statement balances",
                        payments: "Payment amounts", credit_limit: "Credit limit"};
      function render() {
        const capture = select.value === "capture";
        const delta = n => (n > 0 ? "+" : "") + fmt(n * (capture ? 100 : 1), capture ? 2 : 6);
        const rows = Object.entries(families).map(([key, name]) => {
          const v = d.experiments[key];
          const change = capture ? v.capture_change : v.log_loss_change;
          return [name, fmt(v.expected_captured), fmt(v.displaced_slot_mass),
            capture ? pct(v.expected_captured / d.events) : fmt(v.metrics.log_loss, 6),
            delta(capture ? change.delta : change.mean_delta),
            delta(change.lower_95) + " to " + delta(change.upper_95)];
        });
        output.replaceChildren(table("Refit minus full XGBoost · " +
          (capture ? "capture changes in percentage points" : "lower log loss is better"),
          ["Removed inputs", "Events caught", "Slots replaced", capture ? "Capture" : "Log loss",
           "Change", "95% interval"], [["None (reference)", fmt(d.expected_captured), "—",
           capture ? pct(d.expected_captured / d.events) : fmt(d.reference.log_loss, 6), "—", "—"], ...rows]));
        const wrap = output.firstElementChild;
        wrap.tabIndex = 0;
        wrap.setAttribute("role", "region");
        wrap.setAttribute("aria-label", "Feature sensitivity results");
      }
      render();
      select.addEventListener("change", render);
      status.textContent = "October 2005 · " + fmt(d.customers) + " validation customers · " +
        fmt(d.events) + " events · " + fmt(d.slots) + " review slots per model";
      panel.append(label, output,
        element("p", "Each refit drops one input family and keeps the original hyperparameters. Slots replaced measure changes in queue membership. Boundary ties receive fractional weight."),
        element("p", fmt(d.draws) + " paired bootstrap draws per comparison. Intervals are pointwise and conditional on fitted models. This exploratory study uses development validation only. The serving policy is unchanged."),
        link("Open feature sensitivity report", rawURL(id)), element("p", "Reproduce with python -m aegis.group_ablation"));
      panel.dataset.loaded = "yes";
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      status.textContent = "Feature sensitivity unavailable. Close and reopen to retry.";
      delete panel.dataset.loaded;
    }
  });
}

function showRefitStability(pane, capacity) {
  const panel = element("details");
  panel.id = "refit-stability";
  const status = element("p", "Checking validation evidence…");
  status.setAttribute("role", "status");
  panel.append(element("summary", "Model stability · How much does the review queue change?"), status);
  pane.append(panel);
  const id = "uci350-refit-stability";
  panel.addEventListener("toggle", async () => {
    if (!panel.open || panel.dataset.loaded) return;
    panel.dataset.loaded = "pending";
    try {
      const [report, comparison] = await Promise.all([id, "uci350-comparison"].map(async name => {
        const response = await fetch(rawURL(name));
        if (!response.ok) throw Error();
        return response.arrayBuffer();
      }));
      const d = JSON.parse(new TextDecoder().decode(report));
      const budget = capacity.scenarios.find(s => s.capacity_percent === 10);
      if (await reportDigest(report) !== "d2d74be120f5e5344267ce8ce7567862b5ac602dd6ba36b976771089b237c551" ||
          d.comparison_sha256 !== await reportDigest(comparison) ||
          d.research_id !== id || d.partition !== "validation" || capacity.partition !== d.partition ||
          d.manifest_sha256 !== capacity.manifest_sha256 || d.outcome_month !== capacity.outcome_month ||
          d.customers !== capacity.customers || d.events !== capacity.events ||
          d.slots !== budget?.slots || d.reference.captured !== budget.xgboost.expected_events_reviewed) {
        status.textContent = "Results withheld. The published report or validation evidence does not match.";
        return;
      }
      const names = {displaced: "Slots replaced", captured: "Events captured", log_loss: "Log loss",
        roc_auc: "ROC-AUC", average_precision: "Average precision", brier: "Brier score"};
      const label = element("label", "Refit distribution ");
      const select = element("select");
      for (const [key, name] of Object.entries(names)) select.add(new Option(name, key));
      label.append(select);
      const output = element("div");
      const matches = d.runs.filter(r => r.captured === d.reference.captured);
      const changes = matches.map(r => r.displaced);
      const insight = element("p", fmt(matches.length) + " refits matched the original " +
        fmt(d.reference.captured) + " events captured. They replaced " + fmt(Math.min(...changes)) +
        "–" + fmt(Math.max(...changes)) + " of " + fmt(d.slots) + " review slots.");
      function render() {
        const key = select.value;
        const counts = key === "displaced" || key === "captured";
        const scale = counts ? 1 : 1e8;
        const values = d.runs.map(r => Math.round(r[key] * scale));
        const lo = Math.min(...values), hi = Math.max(...values);
        const step = counts ? Math.ceil((hi - lo + 1) / 8) : Math.ceil((hi - lo + 1) / 800) * 100;
        const digits = counts ? 0 : 8;
        const bins = [];
        for (let i = 0; i < 8; i++) {
          const lower = lo + i * step, upper = lo + (i + 1) * step;
          if (lower > hi) break;
          const n = values.filter(x => x >= lower && (i === 7 || x < upper)).length;
          const range = fmt(lower / scale, digits) + (counts ? "–" : " to < ") +
            fmt(counts ? upper - 1 : upper / scale, digits);
          bins.push([range, n, ""]);
        }
        const peak = Math.max(...bins.map(row => row[1]));
        const histogram = table(names[key] + " · frequency across refits",
          ["Range", "Refits", "0–" + fmt(peak) + " refits"], bins);
        histogram.querySelectorAll("tbody tr").forEach((row, i) => {
          const bar = element("span");
          bar.setAttribute("aria-hidden", "true");
          bar.style.cssText = "display:block;height:.65rem;background:var(--cyan);width:" +
            (100 * bins[i][1] / peak) + "%";
          row.lastElementChild.style.width = "45%";
          row.lastElementChild.append(bar);
        });
        histogram.tabIndex = 0;
        const summary = table("Published model and empirical refit percentiles",
          ["Measure", "Original", "P05", "Median", "P95"],
          Object.keys(names).map(k => [names[k], ...[d.reference[k], ...d.summary[k]]
            .map(x => fmt(x, ["displaced", "captured"].includes(k) ? 2 : 6))]));
        summary.tabIndex = 0;
        output.replaceChildren(histogram, summary);
      }
      render();
      select.addEventListener("change", render);
      status.textContent = fmt(d.refits) + " training refits · " + fmt(d.customers) +
        " fixed validation customers · October 2005";
      panel.append(insight, label, output,
        element("p", "Each refit resamples training customers within outcome classes and keeps the model settings fixed. Replaced slots measure changes from the original queue with fractional weights for ties."),
        element("p", "Interpolated percentiles describe variation across refits on this cohort. They are not confidence intervals or estimates of later performance. The serving policy is unchanged."),
        link("Open refit stability report", rawURL(id)), element("p", "Reproduce with python -m aegis.refit_stability"));
      panel.dataset.loaded = "yes";
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      status.textContent = "Model stability unavailable. Close and reopen to retry.";
      delete panel.dataset.loaded;
    }
  });
}

async function showThresholdStability(pane, bytes, capacity) {
  const panel = element("details");
  panel.id = "threshold-stability";
  const status = element("p", "Checking validation evidence…");
  status.setAttribute("role", "status");
  panel.append(element("summary", "Threshold stability and subgroup sensitivity"), status);
  pane.append(panel);
  const url = rawURL("uci350-threshold-stability");
  try {
    const response = await fetch(url);
    if (!response.ok) throw Error();
    const d = await response.json();
    if (d.capacity_sha256 !== await reportDigest(bytes) || d.partition !== "validation" ||
        d.research_id !== "uci350-threshold-stability" || d.outcome_month !== capacity.outcome_month ||
        d.manifest_sha256 !== capacity.manifest_sha256 || d.booster_sha256 !== capacity.booster_sha256 ||
        d.groups.all.customers !== capacity.customers || d.groups.all.events !== capacity.events) {
      status.textContent = "Stability results withheld. Validation evidence does not match.";
      return;
    }
    const label = element("label", "September repayment code ");
    const select = element("select");
    select.add(new Option("All customers", "all"));
    select.add(new Option("PAY_0 below 2", "below_2"));
    select.add(new Option("PAY_0 at least 2", "at_least_2"));
    label.append(select);
    const results = element("div");
    function render() {
      const g = d.groups[select.value];
      status.textContent = fmt(g.customers) + " validation customers · " + fmt(g.events) +
        " recorded events · October 2005. All groups use the same overall cutoff.";
      const [low, middle, high] = d.percentiles;
      results.replaceChildren(
        table("Customer bootstrap · " + fmt(d.draws) + " draws",
          ["Measure", low + "th percentile", "Median", high + "th percentile"],
          [["Overall cutoff", ...d.cutoff_percentiles.map(pct)],
           ["Customers reviewed in selection", ...g.reviewed_percentiles.map(n => fmt(n))]]),
        table("Cutoff sensitivity · percentage points from the frozen threshold",
          ["Shift", "Cutoff", "Reviewed", "Flags changed", "Events captured", "Capture"],
          g.shifts.map(r => [r.shift_pp === 0 ? "Frozen" : (r.shift_pp > 0 ? "+" : "") + r.shift_pp + " pp",
            pct(r.cutoff), fmt(r.reviewed), fmt(r.changed), fmt(r.captured), pct(r.capture)])));
    }
    select.addEventListener("change", render);
    render();
    panel.append(label, results, element("p", d.design),
      element("p", "Percentiles describe sampling variability within this cohort. They do not forecast later workloads. Lower codes include undocumented values. The serving threshold is unchanged."),
      link("Open threshold stability report", url), element("p", "Reproduce with python -m aegis.threshold_stability"));
  } catch {
    dispatchEvent(new Event("aegis:load-failed"));
    status.textContent = "Threshold stability report unavailable. The capacity study remains available.";
  }
}

async function renderExperiment([id,title,command,render]) {
  const pane=element("article"); pane.id=id;
  document.querySelector("#experiments").append(pane);
  const status=element("p","Loading report…");status.setAttribute("role","status");
  pane.append(element("h3",title),status);
  const url=rawURL(id);
  try {
    const response=await fetch(url); if(!response.ok) throw Error();
    const replay = replayIds.has(id);
    const reportBytes = replay || id === "sba-challengers" || id === "uci350-capacity" ? await response.arrayBuffer() : null;
    const d = reportBytes ? JSON.parse(new TextDecoder().decode(reportBytes)) : await response.json();
    pane.append(...render(d));
    const detail=element("details");
    detail.append(element("summary","Research evidence and reproduction"),fields([
      ["Research ID",id],["Source SHA-256",d.source_archive_sha256 || d.sha256 || d.source_hashes?.join(" / ") || "See dataset audit"],
      ["Evaluation", title], ["Evaluation design", stages[id]],
      ["Population", study[key][2]], ["Target and horizon", study[key][3]],
      ["Study scope", study[key][4]],
      ["Dataset", study[key][1]],
      ...evaluationFields(id, d),
      ["Feature contract", featureContract(id, d).join(", ") || "See linked source report and generator"],
      ...Object.entries({ "Model configuration": d.chosen_parameters || d.parameters, "Split manifest SHA-256": d.manifest_sha256, "Booster SHA-256": d.booster_sha256, "Policy SHA-256": d.policy_sha256 }).filter(([,v])=>v!=null).map(([k,v])=>[k,typeof v==="string"?v:JSON.stringify(v)]),
      ["Report path","reports/"+id+".json"]
    ]),element("code",command));
    pane.append(detail);
    if (id !== "sba-holdout-2022") pane.append(link("Open source report", url));
    status.remove();
    if (id === "sba-challengers") showSensitivity(pane, reportBytes, d);
    if (id === "uci350-capacity") showGroupAblation(pane, d);
    if (id === "uci350-capacity") showRefitStability(pane, d);
    if (id === "uci350-capacity") showThresholdStability(pane, reportBytes, d);
    if (id === "uci350-capacity" && ["#refit-stability", "#group-ablation"].includes(location.hash)) {
      const target = pane.querySelector(location.hash);
      target.open = true;
      target.querySelector("summary").focus();
    }
    if (replay) showReplay(pane, reportBytes, id, d);
    if (id === "sba-holdout-2022") showCapacity(pane, reportBytes);
  } catch {status.textContent="Report unavailable. Refresh to retry."; }
}
function santanderConfirmation() {
  const fold = element("details"), status = element("p","Checking the separate trust…");
  fold.id = "auto-confirmation";
  status.setAttribute("role","status");
  fold.append(element("summary","Separate trust · Santander Drive 2024-3"),status);
  fold.addEventListener("toggle", async () => {
    if (!fold.open || fold.dataset.loaded) return;
    fold.dataset.loaded = "pending";
    try {
      const [d, prior] = await Promise.all([fold.id,"auto-sponsor"].map(async id => {
        const response = await fetch(rawURL(id));
        if (!response.ok) throw Error();
        return response.json();
      }));
      const fit = prior.calibration.Santander, rows = d.evaluations;
      if (d.research_id !== fold.id || d.trust !== "Santander Drive 2024-3" ||
          prior.research_id !== "auto-sponsor" || d.trust in prior.pools ||
          fit.donor !== "Santander Drive 2024-1" || !(fit.slope > 0) ||
          !["donor","labels_by","intercept","slope"].every(k => d.calibration[k] === fit[k]) ||
          d.draws !== 1000 || rows.length !== 3 || !rows.every((r,i) =>
            r.outcome === ["2026-08","2026-09","2026-10"][i] && r.queue_verified === true &&
            fit.labels_by < r.scored_after && r.scored_after < r.outcome + "-01" &&
            [r.events,r.unknown,r.labeled,r.raw.review_slots].every(n => Number.isInteger(n) && n >= 0) &&
            r.labeled > 0 && r.events <= r.labeled && r.labeled + r.unknown === r.positive_balance &&
            r.raw.review_slots === Math.ceil(r.labeled / 10) &&
            ["review_slots","expected_caught","cutoff_ties","roc_auc","average_precision"].every(k =>
              Number.isFinite(r.raw[k]) && r.raw[k] === r.adjusted[k]) &&
            [r.raw,r.adjusted].every(m => Number.isFinite(m.log_loss) && m.log_loss >= 0 &&
              [m.brier,m.mean_prediction].every(x => Number.isFinite(x) && x >= 0 && x <= 1)) &&
            Number.isFinite(r.delta) && Math.abs(r.delta - r.adjusted.log_loss + r.raw.log_loss) < 2e-8 &&
            r.interval.length === 2 && r.interval.every(Number.isFinite) && r.interval[0] <= r.interval[1]
          )) throw Error();
      const count = key => rows.filter(r => r.adjusted[key] < r.raw[key]).length;
      const signed = x => (x > 0 ? "+" : "") + fmt(x,6);
      const scores = table("Sponsor minus raw · Negative values favor calibration",
        ["Outcome","Raw log loss","Sponsor log loss","Change","95% paired interval","Brier change"],
        rows.map(r => [r.outcome,fmt(r.raw.log_loss,6),fmt(r.adjusted.log_loss,6),signed(r.delta),
          r.interval.map(signed).join(" to "),signed(r.adjusted.brier-r.raw.brier)]));
      const coverage = table("Coverage and review capacity · Unknown outcomes excluded",
        ["Outcome","Labeled","Unknown","Raw risk","Sponsor risk","Observed","Slots","Caught¹"],
        rows.map(r => [r.outcome,fmt(r.labeled),fmt(r.unknown),pct(r.raw.mean_prediction),
          pct(r.adjusted.mean_prediction),pct(r.events/r.labeled),fmt(r.raw.review_slots),fmt(r.raw.expected_caught,2)]));
      for (const grid of [scores,coverage]) {
        grid.tabIndex = 0;
        const headers = grid.querySelectorAll("thead th");
        for (const cell of grid.querySelectorAll("td")) cell.dataset.label = headers[cell.cellIndex].textContent;
      }
      status.textContent = "Lower log loss in " + count("log_loss") + "/3 months · Lower Brier score in " +
        count("brier") + "/3 · Review ranking unchanged";
      fold.append(element("p","The fixed adjustment from " + fit.donor +
        " was tested without refitting. The primary criterion required lower log loss in all three months."),
        scores,coverage,element("p","¹ Expected events captured with fractional ties at 10% capacity. Both methods selected the same queue."),
        element("p",fmt(d.draws) + " paired asset resamples per month for log loss only. Loans can recur across months. Borrower overlap across trusts is unknown."),
        link("Open separate trust report",rawURL(fold.id)));
      fold.dataset.loaded = "yes";
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      delete fold.dataset.loaded;
      status.textContent = "Separate trust evidence unavailable or inconsistent. Close and reopen to retry.";
    }
  });
  return fold;
}

function sponsorCalibration() {
  const panel = element("article"), fold = element("details");
  panel.id = "auto-sponsor";
  const status = element("p", "Checking calibration and queue evidence…");
  status.setAttribute("role", "status");
  fold.append(element("summary", "Compare raw, Exeter and sponsor-specific probabilities"), status);
  panel.append(element("h2", "Auto loans · Sponsor-specific calibration"),
    element("p", "One adjustment per sponsor, fitted on April–May 2026 outcomes. Each comparison uses the same loans and 10% queue. These five trusts were previously inspected."), fold);
  fold.addEventListener("toggle", async () => {
    if (!fold.open || fold.dataset.loaded) return;
    fold.dataset.loaded = "pending";
    try {
      const [d, published] = await Promise.all([panel.id, "auto-transport"].map(async id => {
        const response = await fetch(rawURL(id));
        if (!response.ok) throw Error();
        return response.json();
      }));
      const names = Object.keys(d.pools);
      if (d.research_id !== panel.id || names.length !== 5 || published.research_id !== "auto-transport") throw Error();
      const trust = element("select"), measure = element("select"), view = element("div");
      for (const name of names) {
        const pool = d.pools[name], c = d.calibration[pool.sponsor];
        const refs = published.pools[name].evaluations;
        if (name.split(" ")[0] !== pool.sponsor || c.donor !==
            (pool.sponsor === "Bridgecrest" ? "Bridgecrest 2024-3" : "Santander Drive 2024-1") ||
            !Number.isFinite(c.intercept) || !Number.isFinite(c.slope) || c.slope <= 0 ||
            pool.evaluations.length !== 3 || !pool.evaluations.every((r,i) => {
              const ref = refs[i];
              return r.outcome === ref.outcome && r.scored_after === ref.scored_after &&
                c.labels_by < r.scored_after && r.labeled === ref.labeled && r.events === ref.events &&
                r.queue_verified === true && (name === c.donor ?
                  Number.isInteger(r.shared_assets) && r.shared_assets >= 0 && r.shared_assets <= r.labeled :
                  r.shared_assets === null) &&
                [r.local.mean_prediction,r.local.log_loss,r.local.brier].every(v => Number.isFinite(v) && v >= 0) &&
                ["review_slots","expected_caught","roc_auc","average_precision","cutoff_ties"].every(k =>
                  r.local[k] === ref.raw[k]) && ["raw","exeter"].every(k => {
                    const orig = k === "raw" ? ref.raw : ref.adjusted;
                    const comparison = r["vs_" + k];
                    return Object.keys(orig).every(key => orig[key] === r[k][key]) &&
                      Math.abs(comparison.delta - r.local.log_loss + orig.log_loss) < 2e-8 &&
                      comparison.interval.length === 2 && comparison.interval.every(Number.isFinite) &&
                      comparison.interval[0] <= comparison.interval[1];
                  });
            })) throw Error();
        trust.add(new Option(name,name));
      }
      trust.value = "Santander Drive 2024-2";
      measure.add(new Option("Log loss","log_loss"));
      measure.add(new Option("Brier score","brier"));
      const selection = element("label","Evaluation trust "), metric = element("label","Measure ");
      selection.append(trust);
      metric.append(measure);
      const signed = x => (x > 0 ? "+" : "") + fmt(x,6);
      function render() {
        const name = trust.value, pool = d.pools[name], rows = pool.evaluations;
        const c = d.calibration[pool.sponsor], key = measure.value, loss = key === "log_loss";
        const role = n => n === "Bridgecrest 2024-1" ? "Base model fit" :
          n === d.calibration[d.pools[n].sponsor].donor ? "Calibration fit" : "Separate trust";
        const difference = (r,k) => signed(loss ? r["vs_"+k].delta : r.local[key]-r[k][key]);
        const matrix = table("Sponsor minus raw · Negative values favor sponsor calibration",
          ["Trust","Earlier use","August","September","October"],names.map(n =>
            [n,role(n),...d.pools[n].evaluations.map(r => difference(r,"raw"))]));
        const scores = table(measure.selectedOptions[0].text + " · Lower is better",
          ["Month","Raw","Exeter","Sponsor","Change vs raw","Change vs Exeter"],
          rows.map(r => [r.outcome,fmt(r.raw[key],6),fmt(r.exeter[key],6),fmt(r.local[key],6),
            difference(r,"raw"),difference(r,"exeter")]));
        const review = table("Mean risk and unchanged review queues",
          ["Month","Labeled","Events","Raw","Exeter","Sponsor","Observed","Slots","Caught"],
          rows.map(r => [r.outcome,fmt(r.labeled),fmt(r.events),pct(r.raw.mean_prediction),pct(r.exeter.mean_prediction),
            pct(r.local.mean_prediction),pct(r.events/r.labeled),fmt(r.local.review_slots),fmt(r.local.expected_caught,2)]));
        const details = element("details");
        details.append(element("summary","Fit and uncertainty"),
          element("p", c.donor + " · " + fmt(c.rows) + " asset-months · " + fmt(c.assets) +
            " loans · " + fmt(c.events) + " events · Labels filed by " + c.labels_by +
            " · Intercept " + fmt(c.intercept,5) + " · Slope " + fmt(c.slope,5)));
        if (name === c.donor) details.append(element("p","Loans also used for calibration by month · " +
          rows.map(r => r.outcome + " (" + fmt(r.shared_assets) + ")").join(", ")));
        if (loss) {
          const ci = table("Marginal 95% intervals · " + fmt(d.draws) + " paired asset resamples per month",
            ["Month","Sponsor minus raw","Sponsor minus Exeter"],rows.map(r =>
              [r.outcome,...[r.vs_raw,r.vs_exeter].map(v => v.interval.map(signed).join(" to "))]));
          ci.tabIndex = 0;
          details.append(ci);
        } else details.append(element("p","No Brier intervals were estimated."));
        for (const grid of [matrix,scores,review]) grid.tabIndex = 0;
        view.replaceChildren(matrix,element("h3",name + " · " + role(name)),scores,review,details);
      }
      trust.onchange = measure.onchange = render;
      render();
      fold.append(selection,metric,view,element("p","Loans may repeat across months. Borrower overlap across trusts is unknown. Interpret results within each trust."),
        link("Open sponsor report",rawURL(panel.id)));
      status.remove();
      fold.dataset.loaded = "yes";
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      delete fold.dataset.loaded;
      status.textContent = "Sponsor evidence unavailable or inconsistent. Close and reopen to retry.";
    }
  });
  return panel;
}

function autoRecalibration(id = "auto-recalibration") {
  const transport = id === "auto-transport";
  const frozen = id !== "auto-recalibration";
  const panel = element("article"), fold = element("details");
  panel.id = id;
  const status = element("p", "Checking calibration evidence…");
  status.setAttribute("role", "status");
  fold.append(element("summary", "Inspect probabilities and verify the review queues"), status);
  panel.append(element("h2", transport ? "Exeter calibration · Transfer across sponsors" : frozen ? "Exeter 2024-2 · Frozen calibration" : "Exeter 2024-1 · Logistic recalibration"),
    element("p", transport ?
      "The Exeter 2024-1 adjustment is fixed. Compare raw and adjusted forecasts within each previously inspected trust. Reporting conventions and populations differ." : frozen ?
      "The Exeter 2024-1 adjustment is applied unchanged to another trust from the same sponsor. The evaluation months are unchanged. Borrower overlap is unknown." :
      "Can earlier Exeter outcomes improve probability estimates while preserving the Bridgecrest model’s ranking? Exploratory analysis of previously inspected months."), fold);
  fold.addEventListener("toggle", async () => {
    if (!fold.open || fold.dataset.loaded) return;
    fold.dataset.loaded = "pending";
    try {
      const [d, source] = await Promise.all([panel.id, frozen ? "auto-recalibration" : "auto-exeter"].map(async id => {
        const response = await fetch(rawURL(id));
        if (!response.ok) throw Error();
        return response.json();
      }));
      const c = d.calibration;
      const pools = transport ? Object.keys(d.pools) : [d.pool];
      const getRows = pool => transport ? d.pools[pool].evaluations : d.evaluations;
      const trust = element("select"), selector = element("label", "Evaluation trust ");
      for (const name of pools) trust.add(new Option(name, name));
      selector.append(trust);
      const valid = r => {
        if (frozen) {
          if (!(r.labels_filed > r.outcome + "-31" && r.scored_after < r.outcome + "-01" &&
              r.labeled + r.unknown === r.positive_balance && r.unknown >= 0 && r.events > 0 &&
              r.events <= r.labeled && r.raw.review_slots === Math.ceil(r.labeled / 10) &&
              r.raw.expected_caught >= 0 && r.raw.expected_caught <= Math.min(r.raw.review_slots,r.events))) return false;
        } else {
          const prev = source.evaluations.find(a => a.outcome === r.outcome && a.group === "strict");
          if (!prev || prev.scored_after !== r.scored_after || r.labeled !== prev.labeled ||
              r.events !== prev.events || !Number.isInteger(r.shared_assets) || r.shared_assets < 0 ||
              r.shared_assets > r.labeled || !Object.keys(prev.logistic).every(k => prev.logistic[k] === r.raw[k])) return false;
        }
        return c.labels_by < r.scored_after && c.training_by < r.scored_after && r.queue_verified === true &&
          r.interval.length === 2 && r.interval.every(Number.isFinite) &&
          r.interval[0] <= r.interval[1] && Math.abs(r.delta - r.adjusted.log_loss + r.raw.log_loss) < 2e-8 &&
          ["review_slots","expected_caught","roc_auc","average_precision","cutoff_ties"].every(k =>
            r.raw[k] === r.adjusted[k]) && [r.raw,r.adjusted].every(m =>
            [m.log_loss,m.brier,m.mean_prediction].every(v => Number.isFinite(v) && v >= 0) && m.mean_prediction <= 1);
      };
      const scope = transport ? pools.length === 5 &&
        ["Santander Drive 2024-1","Santander Drive 2024-2","Bridgecrest 2024-1","Bridgecrest 2024-3","Bridgecrest 2025-1"]
          .every(name => pools.includes(name)) : d.pool === "Exeter Automobile Receivables Trust 2024-2";
      const matches = frozen ? scope &&
        source.research_id === "auto-recalibration" && source.pool === "Exeter Automobile Receivables Trust 2024-1" &&
        ["intercept","slope","training_by","labels_by","rows","assets"].every(k => c[k] === source.calibration[k]) :
        d.pool === source.pool && c.training_by === source.training.labels_filed_by;
      if (d.research_id !== panel.id || !matches || !Number.isFinite(c.intercept) ||
          !Number.isFinite(c.slope) || c.slope <= 0 ||
          c.labels_by !== "2026-06-30" || !pools.every(pool =>
            getRows(pool).map(r => r.outcome).join() === "2026-08,2026-09,2026-10" && getRows(pool).every(valid))) throw Error();
      const choice = element("select"), label = element("label", "Measure "), view = element("div");
      choice.add(new Option("Log loss", "log_loss"));
      choice.add(new Option("Brier score", "brier"));
      label.append(choice);
      const signed = x => (x > 0 ? "+" : "") + fmt(x,6);
      function render() {
        const rows = getRows(trust.value);
        const key = choice.value, loss = key === "log_loss";
        const wins = rows.filter(r => r.adjusted[key] < r.raw[key]).length;
        const scores = table("Adjusted minus raw · Lower is better",
          ["Outcome","Raw","Adjusted","Change",...(loss ? ["Paired 95% interval"] : [])],
          rows.map(r => [r.outcome,fmt(r.raw[key],6),fmt(r.adjusted[key],6),
            signed(loss ? r.delta : r.adjusted[key]-r.raw[key]),...(loss ? [r.interval.map(signed).join(" to ")] : [])]));
        scores.tabIndex = 0;
        view.replaceChildren(element("h3", choice.selectedOptions[0].text + " improved in " + wins + " of 3 months"),
          scores, element("p", loss ? fmt(d.draws) + " paired asset resamples per month with fixed predictions. Intervals are marginal." :
            "Mean squared probability error across labeled loans. No Brier intervals were estimated."));
        if (transport) {
          const matrix = table(choice.selectedOptions[0].text + " change by trust · Negative values favor calibration",
            ["Trust","August","September","October"], pools.map(pool => [pool,
              ...getRows(pool).map(r => signed(loss ? r.delta : r.adjusted.brier - r.raw.brier))]));
          matrix.tabIndex = 0;
          const samples = pools.flatMap(getRows);
          const worse = samples.filter(r => r.adjusted[key] > r.raw[key]).length;
          const summary = choice.selectedOptions[0].text + " increased in " + worse + " of " + samples.length + " trust-months";
          view.prepend(element("h3", summary), matrix,element("p",trust.value === "Bridgecrest 2024-1" ?
            "Bridgecrest 2024-1 supplied training data. These later observations may repeat training loans." :
            trust.value + " was excluded from model fitting and calibration. Borrower overlap is unknown."));
        }
        const queues = table("Verified ranking and 10% queues · Both models selected the same loans with identical tie weights",
          ["Month","Labeled",frozen ? "Unknown" : "Seen in calibration","Slots","Cases","ROC-AUC","Raw risk","Adjusted risk","Observed"],
          rows.map(r => [r.outcome,fmt(r.labeled),fmt(frozen ? r.unknown : r.shared_assets),fmt(r.raw.review_slots),fmt(r.raw.expected_caught,2),
            fmt(r.raw.roc_auc,4),pct(r.raw.mean_prediction),pct(r.adjusted.mean_prediction),pct(r.events/r.labeled)]));
        queues.tabIndex = 0;
        view.append(queues, element("p", "First evaluation filing · " + rows[0].scored_after));
      }
      trust.onchange = render;
      choice.onchange = render;
      render();
      fold.append(...(transport ? [selector] : []),label,view,element("p", "Fit once on April–May 2026 outcomes · " + fmt(c.rows) +
        " labeled asset-months · " + fmt(c.assets) + " distinct loans · Labels filed by " + c.labels_by + "."),
        element("p", "Adjusted log odds = " + fmt(c.intercept,5) + " + " + fmt(c.slope,5) +
          " × original log odds. The target is a positive reported principal charge. " +
          (transport ? "Unknown outcomes are excluded. No transfer cohort was used to adjust the coefficients." : frozen ? "Unknown outcomes are excluded. No Exeter 2024-2 outcomes were used for fitting." :
            "Nearly all evaluated loans appeared in calibration. Performance on new borrowers remains untested.")),
        link(transport ? "Open transfer evidence" : frozen ? "Open frozen calibration report" : "Open recalibration report", rawURL(panel.id)));
      status.remove();
      fold.dataset.loaded = "yes";
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      delete fold.dataset.loaded;
      status.textContent = "Calibration evidence unavailable or inconsistent. Close and reopen to retry.";
    }
  });
  return panel;
}

function autoMonotone(id = "auto-monotone") {
  const exeter = id === "auto-exeter";
  const holdout = id !== "auto-monotone";
  const pool = exeter ? "Exeter Automobile Receivables Trust 2024-1" : "Santander Drive 2024-2";
  const panel = element("article");
  panel.id = id;
  const fold = element("details"), status = element("p", "Loading challenger results…");
  status.setAttribute("role", "status");
  fold.append(element("summary", "Compare three models at 10% review capacity"), status);
  panel.append(element("h2", exeter ? "Auto loans · Exeter 2024-1" : holdout ? "Auto loans · Santander Drive 2024-2 holdout" : "Auto loans · Monotonicity stress test"),
    element("p", exeter ?
      "New sponsor · Trained on Bridgecrest. Exeter reports partial charges and small write-downs. Compare all positive charges with the subset ending at zero balance." : holdout ?
      "New trust, same sponsor and months as Santander Drive 2024-1. All three models were fit on Bridgecrest. Borrower overlap is unknown. This test does not measure performance in later months." :
      "Exploratory reuse of previously inspected cohorts. The challenger prevents predicted risk from falling as reported days past due rise, holding other inputs fixed."), fold);
  fold.addEventListener("toggle", async () => {
    if (!fold.open || fold.dataset.loaded) return;
    fold.dataset.loaded = "pending";
    try {
      const response = await fetch(rawURL(panel.id));
      if (!response.ok) throw Error();
      const d = await response.json();
      const groups = {strict:"Santander · Explicit amounts", sensitivity:"Santander · Include omissions",
        reference:"Bridgecrest · Training trust, later months"};
      if (holdout) delete groups.reference;
      if (exeter) {
        groups.strict = "All positive principal charges";
        groups.sensitivity = "Positive charges ending at zero balance";
      }
      const names = {logistic:"Logistic", boosting:"Boosting", monotone:"Monotone boosting"};
      const rows = d.evaluations;
      const valid = r => Number.isInteger(r.labeled) && r.labeled >= r.events && r.events > 0 &&
        r.band_events >= 0 && r.band_events <= r.events && Object.keys(names).every(k => {
          const m = r[k], b = r.band_caught[k];
          if (m.review_slots !== Math.ceil(r.labeled/10) || !Number.isFinite(m.expected_caught) ||
              m.expected_caught > Math.min(m.review_slots,r.events) || !Number.isFinite(b) ||
              b < 0 || b > Math.min(r.band_events,m.expected_caught) ||
              ![m.mean_prediction,m.log_loss,m.roc_auc].every(Number.isFinite)) return false;
          if (k === "monotone") return true;
          const c = r["vs_" + k];
          return c.interval.length === 2 && c.interval.every(Number.isFinite) && c.interval[0] <= c.interval[1] &&
            Math.abs(r.monotone.expected_caught - m.expected_caught - c.delta) < .00001;
        });
      if (d.research_id !== panel.id || JSON.stringify(d.config.monotonic_cst) !== "[1,0,0]" ||
          (holdout && (d.pool !== pool || !rows.every(r =>
            r.scored_after > d.training.labels_filed_by && r.scored_after < r.outcome + "-01" &&
            r.labels_filed > r.outcome + "-31" && r.labeled + r.unknown === r.positive_balance))) ||
          rows.length !== 3 * Object.keys(groups).length || !rows.every(valid) || !Object.keys(groups).every(g =>
            ["2026-08","2026-09","2026-10"].every(m => rows.some(r => r.group === g && r.outcome === m)))) throw Error();
      const sample = element("select"), base = element("select"), view = element("div");
      for (const [k,v] of Object.entries(groups)) sample.add(new Option(v,k));
      for (const k of ["boosting","logistic"]) base.add(new Option(names[k], k));
      const population = element("label", "Evaluation sample "), comparator = element("label", " Compare against ");
      population.append(sample);
      comparator.append(base);
      const signed = x => (x > 0 ? "+" : "") + fmt(x,2);
      const limit = Math.ceil(Math.max(1,...rows.flatMap(r => [r.vs_logistic,r.vs_boosting]
        .flatMap(c => [...c.interval,c.delta].map(Math.abs)))));
      const pos = x => 50 + 50*x/limit;
      function render() {
        const subset = rows.filter(r => r.group === sample.value);
        const gap = r => r["vs_" + base.value];
        const chart = element("figure");
        chart.className = "audit-figure";
        chart.append(element("figcaption", "Expected cases · Monotone boosting minus " + names[base.value] +
          " · 95% paired intervals · ±" + limit));
        const direction = element("p", "Positive differences favor monotone boosting. Negative differences favor " +
          names[base.value] + ". Zero means equal expected capture.");
        direction.className = "pair-direction";
        chart.append(direction);
        for (const r of subset) {
          const {delta,interval:[lo,hi]} = gap(r);
          const line = element("div"), track = element("div"), bar = element("i"), dot = element("b");
          line.className = "interval-row";
          track.className = "interval-track";
          track.style.setProperty("--zero","50%");
          bar.style.left = pos(lo) + "%";
          bar.style.width = (pos(hi)-pos(lo)) + "%";
          dot.style.left = pos(delta) + "%";
          track.append(bar,dot);
          line.append(element("span",r.outcome),track,element("b",signed(delta)));
          chart.append(line);
          if (r === subset[subset.length - 1]) {
            const axis = element("div");
            axis.className = "pair-axis";
            axis.setAttribute("aria-hidden", "true");
            for (const tick of ["−" + limit, "0", "+" + limit]) axis.append(element("small", tick));
            track.append(axis);
            chart.classList.add("paired-capture");
          }
        }
        const queues = table("Expected cases with fractional allocation at tied scores",
          ["Month","Slots","Events","Logistic","Boosting","Monotone","Difference","95% interval"],
          subset.map(r => [r.outcome,fmt(r.monotone.review_slots),fmt(r.events),
            ...Object.keys(names).map(k => fmt(r[k].expected_caught,2)),signed(gap(r).delta),gap(r).interval.map(signed).join(" to ")]));
        const metrics = table("Cases captured in the 60–89 day band and whole-sample performance",
          ["Month","Model","Band cases / events","ROC-AUC","Mean risk","Observed","Log loss"],
          subset.flatMap(r => Object.entries(names).map(([k,v]) => [r.outcome,v,
            fmt(r.band_caught[k],2) + " / " + fmt(r.band_events),fmt(r[k].roc_auc,4),
            pct(r[k].mean_prediction),pct(r.events/r.labeled),fmt(r[k].log_loss,5)])));
        queues.tabIndex = metrics.tabIndex = 0;
        view.replaceChildren(chart,queues,metrics);
        if (exeter) {
          const leader = (key, sign) => {
            const wins = Object.keys(names).find(k => subset.every(r => Object.keys(names).every(other =>
              other === k || sign * (r[k][key] - r[other][key]) > 0)));
            return wins ? names[wins] : "No single leader";
          };
          view.prepend(element("h3", "Most cases captured · " + leader("expected_caught", 1)),
            element("p", "Lowest portfolio log loss · " + leader("log_loss", -1) +
              ". Each result covers all three months under the selected rule."));
        }
        if (holdout) {
          const coverage = table("Outcome coverage · absent rows stay unknown",
            ["Anchor", "Filing date", "Outcome", "Labels filed", "Positive balances", "Labeled", "Unknown"],
            subset.map(r => [r.anchor,r.scored_after,r.outcome,r.labels_filed,fmt(r.positive_balance),fmt(r.labeled),fmt(r.unknown)]));
          coverage.tabIndex = 0;
          view.append(coverage);
        }
      }
      sample.onchange = base.onchange = render;
      render();
      fold.append(population,comparator,view,element("p", "Fit once on " + fmt(d.training.rows) +
        " Bridgecrest asset-months. " + fmt(d.draws) + " paired resamples per queue. Intervals are marginal. Assets can repeat across months. " +
        (exeter ? "Both rules exclude absent rows, omitted charges and reversals. Zero ending balance does not establish a full charge-off." :
          "Omission sensitivity counts a present row with an omitted amount as no positive disclosure.")),
        link(holdout ? "Open holdout report" : "Open challenger report",rawURL(panel.id)));
      status.remove();
      fold.dataset.loaded = "yes";
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      delete fold.dataset.loaded;
      status.textContent = "Challenger data unavailable or inconsistent. Close and reopen to retry.";
    }
  });
  return panel;
}

function autoShift() {
  const panel = element("article");
  panel.id = "auto-shift";
  const fold = element("details");
  const status = element("p", "Loading queue diagnostics…");
  status.setAttribute("role", "status");
  fold.append(element("summary", "Inspect delinquency bands and review allocation"), status);
  panel.append(element("h2", "Auto loans · Where the queues diverge"),
    element("p", "Bridgecrest and Santander Drive 2024-1 · Monthly 10% queues · Exploratory analysis"), fold);
  fold.addEventListener("toggle", async () => {
    if (!fold.open || fold.dataset.loaded) return;
    fold.dataset.loaded = "pending";
    try {
      const [d, source] = await Promise.all(["auto-shift", "auto-external"].map(async id => {
        const response = await fetch(rawURL(id));
        if (!response.ok) throw Error();
        return response.json();
      }));
      const fit = d.training;
      const sum = (p, fn) => p.bands.reduce((s, b) => s + fn(b), 0);
      const models = ["logistic", "boosting"];
      const valid = p => p.n > 0 && Number.isFinite(p.median_balance) && p.bands.length === 7 &&
        sum(p, b => b.n) === p.n && p.bands.every((b,i) => b.band === fit.bands[i].band &&
          Number.isInteger(b.n) && Number.isInteger(b.events) && b.events >= 0 && b.events <= b.n &&
          (p === fit || models.every(k => b[k].caught >= 0 && b[k].caught <= b.events &&
            b[k].caught <= b[k].slots && b[k].slots <= b.n))) &&
        (p === fit || models.every(k => Math.abs(sum(p,b => b[k].slots) - Math.ceil(p.n/10)) < .00001));
      if (d.research_id !== panel.id || !valid(fit) || source.evaluations.length !== 3) throw Error();
      const month = element("select"), rule = element("select");
      for (const r of source.evaluations) {
        const m = d.months[r.outcome];
        if (!valid(m.reference)) throw Error();
        for (const mode of ["strict","sensitivity"]) {
          const p = m[mode], a = mode === "strict" ? r : r.sensitivity;
          if (!valid(p) || p.n !== a.labeled || sum(p,b => b.events) !== a.events ||
              models.some(k => Math.abs(sum(p,b => b[k].caught) - a[k].expected_caught) > .00006)) throw Error();
        }
        month.add(new Option(r.outcome, r.outcome));
      }
      rule.add(new Option("Explicit amounts only", "strict"));
      rule.add(new Option("Include omitted amounts", "sensitivity"));
      const period = element("label", "Outcome month "), mode = element("label", " Santander rule ");
      period.append(month);
      mode.append(rule);
      const view = element("div");
      const delta = b => b.boosting.caught - b.logistic.caught;
      const signed = n => (n > 0 ? "+" : "") + fmt(n, 2);
      function render() {
        const m = d.months[month.value], p = m[rule.value], ref = m.reference;
        const driver = p.bands.reduce((a,b) => Math.abs(delta(b)) > Math.abs(delta(a)) ? b : a);
        const mix = table("Share of labeled observations by reported days past due",
          ["Days", "Training", "Bridgecrest", "Santander", "Bridgecrest event rate", "Santander event rate"],
          p.bands.map((b,i) => {
            const a = ref.bands[i];
            return [b.band, pct(fit.bands[i].n/fit.n), pct(a.n/ref.n), pct(b.n/p.n),
              a.n ? pct(a.events/a.n) : "—", b.n ? pct(b.events/b.n) : "—"];
          }));
        const allocation = table("Santander · Expected reviews and captured cases · Boosting minus logistic",
          ["Days","Loans","Events","LR reviews","GB reviews","LR cases","GB cases","Case gap"],
          p.bands.map(b => [b.band,fmt(b.n),fmt(b.events),fmt(b.logistic.slots,1),fmt(b.boosting.slots,1),
            fmt(b.logistic.caught,2),fmt(b.boosting.caught,2),signed(delta(b))]));
        allocation.tabIndex = mix.tabIndex = 0;
        view.replaceChildren(element("h3", "Case gap " + signed(sum(p,delta)) + " · Largest contribution " +
          driver.band + " days (" + signed(delta(driver)) + ")"),
          element("p", "LR = logistic regression · GB = histogram gradient boosting. Tied scores split remaining slots proportionally."),
          allocation, mix, element("p", "Median balance (USD) · Training " + fmt(fit.median_balance,2) +
            " · Bridgecrest " + fmt(ref.median_balance,2) + " · Santander " + fmt(p.median_balance,2)));
      }
      month.onchange = rule.onchange = render;
      render();
      fold.append(period, mode, view, element("p", "Bridgecrest uses explicit amounts throughout. Reporting conventions and pool composition can differ. These contributions describe the gap without identifying its cause."),
        link("Open diagnostic report", rawURL(panel.id)));
      status.remove();
      fold.dataset.loaded = "yes";
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      delete fold.dataset.loaded;
      status.textContent = "Queue diagnostics unavailable or inconsistent. Close and reopen to retry.";
    }
  });
  return panel;
}

function autoTransfer(external = false) {
  const panel = element("article");
  panel.id = external ? "auto-external" : "auto-transfer";
  const fold = element("details");
  const status = element("p", "Loading evaluation cohorts…");
  status.setAttribute("role", "status");
  fold.append(element("summary", "Compare logistic regression and histogram gradient boosting"), status);
  panel.append(element("h2", external ? "Auto loans · External evaluation" : "Auto loans · Later months and held-out trusts"),
    element("p", external ?
      "Bridgecrest 2024-1 → Santander Drive 2024-1 · Exploratory test with a separate 10% queue each month." :
      "Bridgecrest · Exploratory extension. Each trust and month has its own 10% review queue."), fold);
  const id = panel.id;
  fold.addEventListener("toggle", async () => {
    if (!fold.open) return;
    try {
      const response = await fetch(rawURL(id));
      if (!response.ok) throw Error();
      const d = await response.json();
      const training = d.training;
      const pools = Object.keys(d.rows_by_trust);
      const rows = d.evaluations;
      if (external && (training.pool !== "2024-1" || pools[0] !== "Santander Drive 2024-1" ||
          !rows.every(r => Number.isInteger(r.omitted) && r.omitted >= 0 && r.omitted <= r.unknown &&
            r.sensitivity.labeled === r.labeled + r.omitted && r.sensitivity.events === r.events &&
            r.sensitivity.unknown === r.unknown - r.omitted))) throw Error();
      const samples = external ? rows.flatMap(r => [r, r.sensitivity]) : rows;
      if (d.research_id !== id || pools.length !== (external ? 1 : 3) || rows.length !== pools.length * 3 ||
          (!external && !pools.includes(training.pool)) ||
          !pools.every(pool => ["2026-08","2026-09","2026-10"].every(month =>
            rows.some(r => r.pool === pool && r.outcome === month))) ||
          !rows.every(r => r.scored_after > training.labels_filed_by && r.scored_after < r.outcome + "-01" &&
            r.labels_filed > r.outcome + "-31") ||
          !samples.every(r => r.labeled > 0 && r.labeled + r.unknown === r.positive_balance &&
            r.interval.length === 2 && r.interval.every(Number.isFinite) && r.interval[0] <= r.interval[1] &&
            [r.logistic,r.boosting].every(m => m.review_slots === Math.ceil(r.labeled / 10) &&
              Number.isFinite(m.expected_caught) && m.expected_caught <= r.events) &&
            Math.abs(r.boosting.expected_caught - r.logistic.expected_caught - r.expected_caught_delta) < .00001)) throw Error();
      const control = element("label", external ? "Outcome rule " : "Evaluation trust ");
      const select = element("select");
      if (external) {
        select.add(new Option("Explicit amounts only", "strict"));
        select.add(new Option("Include omitted amounts", "sensitivity"));
      } else for (const pool of pools) select.add(new Option(pool + (pool === training.pool ? " · Training trust" : " · Held out"), pool));
      control.append(select);
      const view = element("div");
      const bound = Math.max(1, Math.ceil(Math.max(...samples.flatMap(r => [...r.interval, r.expected_caught_delta].map(Math.abs)))));
      const pos = value => (50 + 50 * value / bound) + "%";
      const signed = value => (value > 0 ? "+" : "") + fmt(value, 2);
      function render() {
        const group = external ? rows.map(r => select.value === "strict" ? r : {...r, ...r.sensitivity}) : rows.filter(r => r.pool === select.value);
        const chart = element("figure");
        chart.className = "audit-figure";
        chart.append(element("figcaption", "Expected cases · Boosting minus logistic · 95% paired intervals · ±" + bound));
        for (const r of group) {
          const line = element("div");
          line.className = "interval-row";
          const track = element("div");
          track.className = "interval-track";
          track.style.setProperty("--zero", "50%");
          const bar = element("i");
          bar.style.left = pos(r.interval[0]);
          bar.style.width = 50 * (r.interval[1] - r.interval[0]) / bound + "%";
          const marker = element("b");
          marker.style.left = pos(r.expected_caught_delta);
          track.append(bar, marker);
          line.append(element("span", r.outcome), track, element("b", signed(r.expected_caught_delta)));
          chart.append(line);
        }
        const queues = table("Expected cases in each queue · fractional allocation at tied scores",
          ["Outcome", "Labeled", "Unknown", "Events", "Slots", "Logistic", "Boosting", "Difference", "95% interval"],
          group.map(r => [r.outcome,fmt(r.labeled),fmt(r.unknown),fmt(r.events),fmt(r.logistic.review_slots),
            fmt(r.logistic.expected_caught,2),fmt(r.boosting.expected_caught,2),signed(r.expected_caught_delta),
            r.interval.map(signed).join(" to ")]));
        const scores = table("Ranking and calibration · " + (external ? pools[0] : select.value),
          ["Outcome","Model","ROC-AUC","AP","Capture","Predicted","Observed","Log loss","Brier"],
          group.flatMap(r => [r.logistic, r.boosting].map((m,i) => [r.outcome,i ? "Boosting" : "Logistic",
            fmt(m.roc_auc,4),fmt(m.average_precision,4),pct(m.capture),pct(m.mean_prediction),
            pct(r.events/r.labeled),fmt(m.log_loss,6),fmt(m.brier,6)])));
        for (const grid of [queues, scores]) grid.tabIndex = 0;
        const lead = group.filter(r => r.expected_caught_delta < 0).length;
        view.replaceChildren(...(external ? [element("h3", "Logistic regression captured more expected cases in " +
          lead + " of " + group.length + " monthly queues")] : []), element("p", external ?
          (select.value === "strict" ? "Only explicit nonnegative amounts qualify." :
            "Sensitivity only. An omitted amount on a present row counts as no positive disclosure.") +
          " Absent rows stay unknown. Omitted by month: " + rows.map(r => r.outcome + " (" + fmt(r.omitted) + ")").join(", ") +
          ". Reporting rules can differ across sponsors. Borrower overlap is unknown." :
          select.value === training.pool ?
          "Later observations from the training trust. Assets can repeat." :
          "This trust was excluded from fitting. Borrower overlap across trusts is unknown."), chart, queues, scores);
      }
      select.onchange = render;
      render();
      fold.append(element("p", "Fit on Bridgecrest " + training.pool + " · " + fmt(training.rows) + " labeled asset-months · Labels filed by " +
        training.labels_filed_by + ". Both models use reported delinquency, its missing indicator and log balance."),
        element("p", "Target: positive principal charge-off in the first full calendar month after the anchor filing."),
        control, view, element("p", fmt(d.draws) + " paired resamples per queue with fixed models. Intervals are marginal. Months share assets and cannot be treated as independent trials."),
        link(external ? "Open external report" : "Open transfer report", rawURL(id)),
        element("p", "Replay: python benchmarks/" + id.replace("-", "_") + ".py --check"));
      status.remove();
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      status.textContent = "Transfer evidence unavailable or inconsistent. Reload to retry.";
    }
  }, {once: true});
  return panel;
}

function autoPilot() {
  const panel = element("article");
  panel.id = "auto-pilot";
  const fold = element("details");
  const status = element("p", "Loading filed evidence…");
  status.setAttribute("role", "status");
  fold.append(element("summary", "Inspect the later cohort and monthly coverage"), status);
  panel.append(element("h2", "Auto loan performance · Research pilot"),
    element("p", "Bridgecrest 2024-1 · One securitized pool followed over time. See Recorded replay coverage for the pilot report."), fold);
  const id = "bridgecrest-2024-1-pilot";
  fold.addEventListener("toggle", async () => {
    if (!fold.open) return;
    try {
      const response = await fetch(rawURL(id));
      if (!response.ok) throw Error();
      const d = await response.json();
      const t = d.test;
      const models = [d.models.status, d.models.status_balance];
      if (d.research_id !== id || !t.labeled || t.labeled + t.unknown !== t.positive_balance ||
          !models.every(m => m.review_slots === Math.ceil(t.labeled / 10)) ||
          !d.monthly.some(m => m.month === t.outcome)) throw Error();
      const summary = fields([["Labeled assets", fmt(t.labeled)], ["Positive charge-offs", fmt(t.events)],
        ["Review slots", fmt(models[0].review_slots)], ["Observed rate", pct(t.events / t.labeled)]]);
      summary.className = "annual-result";
      const metrics = table("Logistic regression · " + t.outcome + " outcomes · top 10% of labeled assets",
        ["Inputs", "Expected caught", "Capture", "ROC-AUC", "AP", "Mean risk", "Log loss", "Brier"],
        models.map((m,i) => [i ? "Status + log balance" : "Delinquency status", fmt(m.expected_caught,2),
          pct(m.capture), fmt(m.roc_auc,4), fmt(m.average_precision,4), pct(m.mean_prediction),
          fmt(m.log_loss,6), fmt(m.brier,6)]));
      const history = table("SEC EX-102 · All disclosed assets", ["Month", "Filed", "Rows", "Missing balance",
        "Positive balance", "Positive charge-offs"], d.monthly.map(m => [m.month,m.filed,fmt(m.rows),
          fmt(m.missing_balance),fmt(m.positive_balance),fmt(m.positive_chargeoffs)]));
      for (const grid of [metrics,history]) grid.tabIndex = 0;
      const filing = d.monthly.find(m => m.month === t.anchor);
      const content = document.createDocumentFragment();
      content.append(element("p", "Training " + d.train.anchor + " → " + d.train.outcome +
        " · Evaluation " + t.anchor + " (filed " + filing.filed + ") → " + t.outcome +
        ". Target: positive principal charged off during the first full calendar month after filing."),
        summary, metrics, element("p", "Fractional counts reflect random allocation at tied scores. " +
        fmt(t.unknown) + " unknown outcomes excluded. " + fmt(d.repeated_assets) + " evaluated assets also appeared in training. " +
        "This single later month cannot establish generalization to new loans or other trusts."),
        history, element("p", "An intervening charge-off is not a target-month event. Assets remain eligible based on the anchor balance."),
        link("Open pilot report", rawURL(id)), document.createTextNode(" · "),
        link("SEC filings", "https://www.sec.gov/edgar/browse/?CIK=2006743"),
        element("p", "Replay from cached filings: python benchmarks/auto_panel.py --check"));
      fold.append(content);
      status.remove();
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      status.textContent = "Pilot evidence unavailable or inconsistent. Reload to retry.";
    }
  }, {once: true});
  return panel;
}

// The workspace and replay registry share these study routes.
const autoStudies = [
  ["Calibration", [
    ["confirmation", "Santander 2024-3", santanderConfirmation],
    ["sponsor", "Sponsor-specific fits", sponsorCalibration],
    ["transport", "Cross-sponsor transfer", () => autoRecalibration("auto-transport")],
    ["frozen", "Exeter 2024-2 holdout", () => autoRecalibration("auto-frozen")],
    ["recalibration", "Exeter 2024-1 fit", autoRecalibration]
  ]],
  ["Ranking & review", [
    ["exeter", "Exeter charge definitions", () => autoMonotone("auto-exeter")],
    ["holdout", "Santander 2024-2 holdout", () => autoMonotone("auto-holdout")],
    ["monotone", "Monotonicity stress test", autoMonotone],
    ["shift", "Queue divergence", autoShift]
  ]],
  ["Cohorts & coverage", [
    ["external", "Santander 2024-1", () => autoTransfer(true)],
    ["transfer", "Bridgecrest trust transfer", () => autoTransfer()],
    ["pilot", "Bridgecrest pilot", autoPilot]
  ]]
];

const autoMethod = {
  pilot: "Bridgecrest · Later monthly cohort",
  transfer: "Bridgecrest · Later months and separate trusts",
  external: "Bridgecrest to Santander · External ranking",
  shift: "Bridgecrest and Santander · Delinquency bands",
  monotone: "Bridgecrest and Santander · Constrained boosting",
  holdout: "Santander Drive · Fixed model comparison",
  exeter: "Exeter · Alternative charge definitions",
  recalibration: "Exeter · Logistic intercept and slope",
  frozen: "Exeter · Fixed adjustment on another trust",
  transport: "Exeter to Bridgecrest and Santander · Fixed adjustment",
  sponsor: "Santander and Bridgecrest · Separate logistic adjustments",
  confirmation: "Santander Drive · Fixed adjustment on another trust"
};
const autoParents = {
  external: {reference_sha256:"transfer"},
  shift: {external_sha256:"external",reference_sha256:"transfer"},
  monotone: {external_sha256:"external",reference_sha256:"transfer"},
  recalibration: {baseline_sha256:"exeter"},
  frozen: {calibration_sha256:"recalibration"},
  transport: {calibration_sha256:"recalibration"},
  sponsor: {baseline_sha256:"transport"}
};

function autoRecord(slug) {
  const id = "auto-" + slug;
  const report = slug === "pilot" ? "bridgecrest-2024-1-pilot" : id;
  const runner = "benchmarks/auto_" + (slug === "pilot" ? "panel" : slug);
  const command = ".venv/bin/python " + runner + ".py --download --check";
  return {id,report,runner,command};
}

function autoEvidence(slug) {
  const {report,runner,command} = autoRecord(slug);
  const evidence = element("details"), status = element("p");
  evidence.className = "auto-evidence";
  status.setAttribute("role","status");
  evidence.append(element("summary","Research evidence and reproduction"),status);
  evidence.addEventListener("toggle", async () => {
    if (!evidence.open || evidence.dataset.loaded) return;
    evidence.dataset.loaded = "pending";
    status.textContent = "Reading report fingerprints…";
    async function read(name) {
      const response = await fetch(rawURL(name), {cache:"no-cache"});
      if (!response.ok) throw Error();
      const bytes = await response.arrayBuffer();
      const data = JSON.parse(new TextDecoder().decode(bytes));
      if (data.research_id !== name) throw Error();
      return [data,await reportDigest(bytes)];
    }
    try {
      const [[data,hash],book] = await Promise.all([read(report),autoInventory()]);
      const state = autoReplayState(book,slug,data,hash);
      const rows = [["Research ID",report],["Method",autoMethod[slug]],
        ["Report","reports/" + report + ".json"],["Report SHA-256",hash]];
      const inputs = autoParents[slug] || {};
      for (const [key,parent] of Object.entries(inputs)) {
        const name = autoRecord(parent).report;
        const [,digest] = await read(name);
        if (data[key] !== digest) throw Error();
        rows.push(["Parent report",name + " · " + digest]);
      }
      const manifest = data.manifest_sha256 ?? data.source_manifest_sha256;
      if (manifest || !Object.keys(inputs).length) {
        if (!/^[a-f0-9]{64}$/.test(manifest)) throw Error();
        rows.push(["Source manifest",runner + "_sources.json"],["Declared SHA-256",manifest]);
      }
      if (data.plan_sha256) {
        if (!/^[a-f0-9]{64}$/.test(data.plan_sha256)) throw Error();
        rows.push(["Evaluation plan",runner + "_plan.json"],["Declared SHA-256",data.plan_sha256]);
      }
      if (state === "Replay match") {
        rows.push(["Rebuilt SHA-256",book.records[report].rebuilt_sha256],
          ["Runner SHA-256",book.source_sha256[runner + ".py"]],
          ["Recorded runtime",["python","numpy","scipy","sklearn"].map(k => k + " " + book.runtime[k]).join(" · ")]);
      }
      const body = element("div");
      body.append(fields(rows),link("Open published JSON",rawURL(report)));
      if (book) body.append(document.createTextNode(" · "),link("Replay inventory",rawURL("recorded-auto-replays")));
      for (const parent of Object.values(inputs)) {
        body.append(document.createTextNode(" · "),link("Inspect auto-" + parent,"?study=auto&experiment=auto-" + parent));
      }
      if (slug === "confirmation") body.append(document.createTextNode(" · "),
        link("Inspect the original sponsor fit","?study=auto&experiment=auto-sponsor"));
      body.append(element("h3","Reproduce from SEC filings"),
        element("p","Set SEC_USER_AGENT to your organization and contact email. Omit --download with a complete cache. Run from the repository root."),
        element("code",command),element("p","The browser computes the report digest. Plan and source hashes come from the report. This view does not fetch raw loans or rerun the experiment."));
      status.textContent = (state === "Replay match" ? "Replay match · Byte-identical" : state) +
        (Object.keys(inputs).length ? " · Direct parent hashes match" : "");
      evidence.append(body);
      evidence.dataset.loaded = "yes";
    } catch {
      dispatchEvent(new Event("aegis:load-failed"));
      delete evidence.dataset.loaded;
      status.textContent = "Evidence unavailable or inconsistent. Close and reopen to retry.";
    }
  });
  return evidence;
}

function autoWorkspace(intro, overview) {
  const root = element("section"), menu = element("nav"), view = element("div");
  root.className = overview ? "auto-index" : "auto-workspace";
  menu.setAttribute("aria-label","Auto loan experiments");
  const picker = element("select");
  picker.setAttribute("aria-label","Select auto experiment");
  picker.addEventListener("change", () => location.assign(picker.value));
  const choice = new URLSearchParams(location.search).get("experiment") ?? "auto-confirmation";
  const heading = element("h2","Auto Credit Research");
  const description = element("p","U.S. securitized auto loans · SEC ABS-EE filings. Compare principal charge-offs within each trust and month. Reporting practices differ across sponsors.");
  if (overview) {
    root.append(heading,description,link("Open Auto Credit Research →","?study=auto"));
    intro.after(root);
  } else {
    document.querySelector('.study-switch a[href="?study=auto"]').setAttribute("aria-current","page");
    intro.append(heading,description);
    document.querySelector("#experiments").append(root);
    root.append(menu,picker,view);
  }
  for (const [category, items] of autoStudies) {
    const group = element("div");
    const options = element("optgroup");
    options.label = category;
    picker.append(options);
    group.append(element("h3", category));
    (overview ? root : menu).append(group);
    for (const [slug, label, create] of items) {
      const id = "auto-" + slug, url = "?study=auto&experiment=" + id;
      const jump = link(label,url);
      if (!overview) {
        group.append(jump);
        options.append(new Option(label,url,false,id === choice));
        if (id !== choice) continue;
        jump.setAttribute("aria-current","page");
        document.title = label + " · Auto Credit Research · AEGIS";
      }
      const panel = create();
      const fold = panel.matches("details") ? panel : panel.querySelector("details");
      if (overview) {
        const summary = fold.querySelector("summary");
        summary.textContent = label;
        const description = panel.querySelector(":scope > p:not([role])");
        if (description) summary.after(description);
        if (panel !== fold) panel.querySelector("h2").remove();
        fold.append(link("Open dedicated view →",url));
        group.append(panel);
      } else {
        const article = panel === fold ? element("article") : panel;
        if (panel === fold) article.append(element("h2",label),fold);
        article.append(autoEvidence(slug));
        view.append(article);
        fold.open = true;
      }
    }
  }
  if (!overview && !view.childElementCount) {
    picker.selectedIndex = -1;
    view.append(element("p","Unknown auto loan experiment. Choose a study from the list."));
  }
}

const key=new URLSearchParams(location.search).get("study");
if (key === null) {
  document.querySelector(".study-switch a").setAttribute("aria-current", "page");
  const intro = document.querySelector("#study-intro");
  intro.append(element("h2", "Research Evidence Registry"));
  const controls = element("div");
  controls.className = "registry-search";
  const search = element("input");
  search.type = "search";
  search.id = "experiment-search";
  search.placeholder = "Search by ID, dataset, target or method";
  const label = element("label", "Find experiments");
  label.htmlFor = search.id;
  const matches = element("span");
  matches.setAttribute("role", "status");
  controls.append(label, search, matches);
  intro.append(controls);
  const grid = element("div");
  grid.className = "methodology-grid";
  const auto = ["Auto Credit Research","SEC ABS-EE filings","Securitized U.S. auto loans",
    "Positive principal charge-off in the first full month after filing",
    "Monthly queues, separate trusts and sponsor transfers. Loans can recur across months.",
    "https://www.sec.gov/edgar/search/"];
  for (const [id, [title, source, population, target, design, url]] of Object.entries({...study,auto})) {
    const card = element("article");
    const heading = element("h3");
    heading.append(link(title, "?study=" + id));
    card.append(heading, fields([["Population", population], ["Target and horizon", target],
      ["Evaluation design", design]]), link(source, url));
    const experiments = element("details");
    experiments.append(element("summary", "Browse experiments"));
    const list = element("ul");
    if (id === "auto") {
      for (const [category, group] of autoStudies) {
        for (const [slug,label] of group) {
          const {id:route,report,command} = autoRecord(slug);
          const item = element("li");
          item.append(link(label,"?study=auto&experiment=" + route),
            element("small",category + " · " + autoMethod[slug]),element("code",report));
          item.dataset.search = [route,report,command,label,category,autoMethod[slug],...auto.slice(0,5)].join(" ").toLowerCase();
          list.append(item);
        }
      }
    }
    for (const [experiment, label, command] of registry[id] || []) {
      const item = element("li");
      item.append(link(label, "?study=" + id + "&experiment=" + experiment));
      item.append(element("small", stages[experiment]), element("code", experiment));
      item.dataset.search = [experiment, label, command, stages[experiment], title, source, population,
        target, design].join(" ").toLowerCase();
      list.append(item);
    }
    experiments.append(list);
    card.append(experiments);
    grid.append(card);
  }
  intro.append(grid, element("p","Check published reports against recorded replays across all four studies. Open an experiment for its method and reproduction command."), evidenceCoverage());
  const filterSupporting = supportingEvidence(intro, search);
  const items = Array.from(grid.querySelectorAll("li"));
  // One mark per experiment, one line per study. A kind of evaluation or a search leaves only the matching marks.
  const map = element("figure"), lines = element("div"), kinds = element("div"), reading = element("output");
  map.className = "study-map";
  kinds.className = "study-kinds";
  kinds.setAttribute("role", "group");
  kinds.setAttribute("aria-label", "Kind of evaluation");
  reading.setAttribute("aria-live", "polite");
  let kind = null;
  const drawings = import("/dashboard/assets/figures.js");
  const kindOf = item => item.querySelector("small").textContent.split(" · ")[0];
  const marks = new Map();
  for (const card of grid.children) {
    const line = element("div");
    line.append(element("span", card.querySelector("h3").textContent));
    for (const item of card.querySelectorAll("li")) {
      const mark = element("button");
      mark.type = "button";
      mark.dataset.link = item.dataset.link = "study:" + marks.size;
      mark.setAttribute("aria-label", "Show " + item.querySelector("code").textContent.replace(/^reports\/|\.json$/g, ""));
      mark.addEventListener("click", () => {
        marks.forEach(other => other.setAttribute("aria-pressed", String(other === mark)));
        const source = item.querySelector("a"), open = link("Open experiment", source.getAttribute("href"));
        reading.replaceChildren(element("b", source.textContent), element("span", item.querySelector("small").textContent), open);
      });
      marks.set(item, mark);
      line.append(mark);
    }
    lines.append(line);
  }
  for (const name of [null, ...new Set(items.map(kindOf))]) {
    const button = element("button", name ?? "All kinds");
    button.type = "button";
    button.setAttribute("aria-pressed", String(name === null));
    button.addEventListener("click", () => {
      drawings.then(({morph}) => morph(() => {
        kind = name;
        [...kinds.children].forEach(other => other.setAttribute("aria-pressed", String(other === button)));
        filterExperiments();
      }, () => [...marks.values()], mark => mark.dataset.link.replace(":", "-")));
    });
    kinds.append(button);
  }
  map.append(element("figcaption", "Experiments by study"), kinds, lines, reading);
  grid.before(map);
  function filterExperiments() {
    const query = search.value.trim().toLowerCase();
    const terms = query.split(/\s+/);
    let visible = 0;
    for (const item of items) {
      item.hidden = !terms.every(term => item.dataset.search.includes(term)) || (kind !== null && kindOf(item) !== kind);
      marks.get(item).disabled = item.hidden;
      marks.get(item).style.order = item.hidden ? 1 : 0;
      if (!item.hidden) visible++;
    }
    for (const card of grid.children) {
      card.hidden = !card.querySelector("li:not([hidden])");
      card.querySelector("details").open = Boolean(query) || kind !== null;
    }
    const extra = filterSupporting();
    matches.textContent = visible || extra ? visible + " of " + items.length + " experiments · " +
      extra + " supporting analyses" : "No matches. Try a different search.";
  }
  search.addEventListener("input", filterExperiments);
  filterExperiments();
  marks.values().next().value.click();
  const market = element("aside");
  market.append(element("h2", "Market intelligence"),
    element("p", "Monthly institution disclosures on card circulation, active cards and revolving balances."),
    link("Explore Taiwan card market", "/dashboard/taiwan-cards"));
  intro.after(market);
  autoWorkspace(intro, true);
} else if (key === "auto") {
  autoWorkspace(document.querySelector("#study-intro"), false);
} else if (Object.hasOwn(study,key)) {
  const [title,source,population,target,design,url]=study[key];
  document.querySelector(`.study-switch a[href="?study=${key}"]`).setAttribute("aria-current","page");
  const intro=document.querySelector("#study-intro");
  intro.append(element("h2",title),fields([["Population",population],["Target and horizon",target],["Evaluation design",design]]),link(source,url));
  if(key==="taiwan") intro.append(document.createTextNode(" · "),link("Data source audit",rawURL("uci350-audit")),document.createTextNode(" · "),link("Governance and demographic audit","/dashboard/governance"));
  const requested = new URLSearchParams(location.search).get("experiment");
  const selected = registry[key].find(([id]) => id === requested);
  if (requested !== null) {
    const back = element("p");
    back.append(link("View all experiments in this study", "?study=" + key));
    intro.append(back);
    if (!selected) intro.append(element("p", "Unknown experiment for this study."));
  }
  if (key === "sba" && requested === null) {
    const audit = element("details");
    const note = element("p", "Loading snapshot comparison…");
    const url = rawURL("sba-snapshot-revisions");
    audit.append(element("summary", "June to September 2026 snapshot audit"), note);
    intro.append(audit);
    fetch(url).then(response => {
      if (!response.ok) throw Error();
      return response.arrayBuffer();
    }).then(async auditBytes => {
      const d = JSON.parse(new TextDecoder().decode(auditBytes));
      note.textContent = d.limitation;
      audit.append(fields([["Eligible in June / September", fmt(d.june.eligible) + " / " + fmt(d.september.eligible)],
        ["Unique exact matches", fmt(d.matched)], ["Any model input changed", fmt(d.any_model_input_changed)],
        ["Recorded charge-off date changed", fmt(d.changed.ChargeOffDate)],
        ["36-month event changed", fmt(d.changed.target)]]), link("Open snapshot audit", url));
      const queueUrl = rawURL("sba-snapshot-queues");
      try {
        const response = await fetch(queueUrl);
        if (!response.ok) throw Error();
        const q = await response.json();
        if (q.matched !== d.matched || q.parent_audit_sha256 !== await reportDigest(auditBytes)) {
          audit.append(element("p", "Queue results withheld: the comparison references a different snapshot audit."));
          return;
        }
        const models = [["Logistic regression", q.models.logistic_without_term],
          ["Histogram boosting", q.models.hist_boost_without_term]];
        audit.append(table("Fixed models · " + fmt(q.reviewed_per_model) + " reviews per queue",
          ["Model", "Slots replaced", "June cases", "Queue effect", "Label effect", "September cases"],
          models.map(([label, m]) => [label, m.replaced_slots, m.june_caught, m.queue_effect, m.label_effect, m.september_caught])),
          element("p", q.design), link("Open matched queue report", queueUrl));
      } catch { audit.append(element("p", "Matched queue comparison unavailable.")); }
    }).catch(() => { note.textContent = "Snapshot audit unavailable."; });
  }
  if (requested === null) registry[key].forEach(renderExperiment);
  else if (selected) renderExperiment(selected);
} else document.querySelector("#study-intro").textContent="Unknown study. Choose a dataset above.";
