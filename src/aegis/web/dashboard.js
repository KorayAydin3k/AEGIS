"use strict";
const el = (id) => document.getElementById(id);
const integer = (n) => n.toLocaleString("en-US");
const pct = (n) => (n == null ? "—" : (100 * n).toFixed(2) + "%");
const decimal = (n) =>
  n.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
let evidence,
  activeAccounts = [],
  imported = null,
  importedName = "",
  importRevision = 0,
  revision = 0,
  explanationRevision = 0;

function node(tag, value, className) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  if (className) element.className = className;
  return element;
}
function rows(id, data) {
  el(id).replaceChildren(
    ...data.map((values) => {
      const tr = node("tr");
      tr.append(...values.map((value) => node("td", value)));
      return tr;
    }),
  );
}
function pairs(id, items) {
  el(id).replaceChildren(
    ...items.map(([key, value]) => {
      const pair = node("div", undefined, "pair");
      pair.append(node("dt", key), node("dd", value));
      return pair;
    }),
  );
}
async function api(path, payload) {
  const options = payload
    ? {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      }
    : {};
  const response = await fetch("/api/v1/" + path, options);
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail;
    const message = Array.isArray(detail)
      ? detail[0]?.loc?.join(".") + " — " + detail[0]?.msg
      : detail;
    throw new Error(message || "Request failed (" + response.status + ")");
  }
  return response.json();
}
function notice(message) {
  el("error").textContent = message;
  el("error").hidden = !message;
}
function showPortfolio(p) {
  const labels = [
    ["Accounts", integer(p.accounts), "Selected portfolio"],
    ["Mean one-month risk", pct(p.mean_default_probability), "Per account"],
    ["Expected defaults", decimal(p.expected_default_count), "One-month estimate"],
    ["Flagged for review", pct(p.flagged_share), integer(p.flagged_accounts) + " of " + integer(p.accounts) + " accounts"],
  ];
  el("kpis").replaceChildren(
    ...labels.map(([name, value, detail]) => {
      const box = node("div", undefined, "kpi");
      box.append(node("small", name), node("b", value), node("span", detail));
      return box;
    }),
  );
  const held = p.partition === "test" ? p : null;
  showRiskBands(p.bands, Boolean(held));
  showReview(p, held);
}

function showRiskBands(bands, hasOutcomes) {
  el("chartNote").textContent = hasOutcomes
    ? "One-month predictions and outcomes across the ten frozen bands."
    : "Mean one-month prediction across occupied bands. Outcomes are unavailable.";
  el("observedLegend").hidden = el("observedHeader").hidden = !hasOutcomes;
  const chart = el("chart");
  let selected = [...bands].reverse().find((b) => b.accounts > 0);
  function select(b) {
    selected = b;
    for (const button of chart.children) {
      button.setAttribute(
        "aria-pressed",
        String(Number(button.value) === b.band_low_to_high),
      );
    }
    const values = [
      ["Band", b.band_low_to_high],
      ["Accounts", integer(b.accounts)],
      ["Share", pct(b.share)],
      ["Predicted", pct(b.mean_default_probability)],
    ];
    if (hasOutcomes) values.push(["Observed", pct(b.observed_rate)]);
    el("bandReadout").replaceChildren(
      ...values.map(([name, value]) => {
        const item = node("span");
        item.append(node("small", name), node("b", value));
        return item;
      }),
    );
  }
  const riskNote = el("chartNote").textContent;
  function draw(share) {
    el("bandRisk").setAttribute("aria-pressed", String(!share));
    el("bandShare").setAttribute("aria-pressed", String(share));
    el("bandMeasure").textContent = share ? "Share of accounts" : "Mean prediction";
    el("observedLegend").hidden = share || !hasOutcomes;
    el("chartNote").textContent = share
      ? "Fraction of the selected portfolio in each frozen risk band." : riskNote;
    const ceiling = share ? Math.max(...bands.map(b => b.share)) : 1;
    const scale = Math.min(1, Math.max(0.2, Math.ceil(ceiling * 5) / 5));
    document.querySelectorAll("#risk-bands .axis span").forEach((tick, index) => {
      tick.textContent = Math.round(scale * (4 - index) * 25) + "%";
    });
    chart.replaceChildren(
      ...bands.map((b) => {
        const button = node("button", undefined, "band");
        button.type = "button";
        button.value = b.band_low_to_high;
        button.setAttribute(
          "aria-label",
          "Band " + b.band_low_to_high + ", " + integer(b.accounts) + " accounts",
        );
        const marks = node("span", undefined, "marks");
        const rates = share ? [b.share] : hasOutcomes
          ? [b.mean_default_probability, b.observed_rate]
          : [b.mean_default_probability];
        for (const rate of rates) {
          if (rate == null) continue;
          const bar = node("span", undefined, "bar");
          bar.style.height = 100 * rate / scale + "%";
          marks.append(bar);
        }
        button.title = button.getAttribute("aria-label") + " · " +
          (share ? "Account share " + pct(b.share) : "Mean risk " + pct(b.mean_default_probability) +
            (hasOutcomes ? " · Observed " + pct(b.observed_rate) : ""));
        button.setAttribute("aria-label", button.title);
        button.append(marks, node("span", b.band_low_to_high, "band-label"));
        button.addEventListener("click", () => select(b));
        button.addEventListener("focus", () => select(b));
        return button;
      }),
    );
    select(selected);
  }
  el("bandRisk").onclick = () => draw(false);
  el("bandShare").onclick = () => draw(true);
  draw(el("bandShare").getAttribute("aria-pressed") === "true");
  rows(
    "bands",
    bands.map((b) => {
      const cells = [
        b.band_low_to_high,
        integer(b.accounts),
        pct(b.share),
        pct(b.mean_default_probability),
      ];
      if (hasOutcomes) cells.push(pct(b.observed_rate));
      return cells;
    }),
  );
}

function showReview(p, held) {
  el("queueTitle").textContent = held ? "Review outcomes" : "Review queue";
  el("queueScope").textContent = held
    ? "Held-out accounts · " + held.cohort
    : "Selected portfolio";
  const rate = held ? held.review.recall : p.flagged_share;
  el("review").textContent = pct(rate);
  el("reviewNote").textContent = held
    ? integer(held.review.true_positive) +
      " of " +
      integer(held.events) +
      " defaults captured"
    : "of submitted accounts flagged for review";
  el("fill").style.width = 100 * rate + "%";
  const items = [
    ["Review threshold", pct(p.review_threshold)],
    [
      "Accounts flagged",
      integer(p.flagged_accounts) + " / " + integer(p.accounts),
    ],
  ];
  if (held) {
    items.push(
      [
        "Defaults among flagged",
        integer(held.review.true_positive) +
          " / " +
          integer(p.flagged_accounts) +
          " · " +
          pct(held.review.precision),
      ],
      ["Defaults outside queue", integer(held.review.false_negative)],
    );
  } else {
    items.push(["Below threshold", integer(p.accounts - p.flagged_accounts)]);
  }
  pairs("queue", items);
  el("review-field").hidden = !held;
  if (held) import("/dashboard/assets/controls.js").then(({field}) =>
    field(document.querySelector("#review-field > div"), held.review.true_positive, held.review.false_negative));
}
function showEvidence(data) {
  const h = data.holdout;
  el("evidenceSource").textContent =
    h.cohort +
    " · " +
    integer(h.customers) +
    " held-out accounts · " +
    data.model_id;
  pairs("quality", [
    ["ROC-AUC", h.metrics.roc_auc.toFixed(4)],
    ["Brier score", h.metrics.brier_score.toFixed(4)],
    ["Fixed-bin ECE", h.calibration.ece_10_fixed_bins.toFixed(4)],
    ["Score PSI · validation vs test", data.score_psi.toFixed(6)],
  ]);
  rows(
    "comparison",
    Object.entries(data.validation_comparison).map(([key, m]) => [
      key === "logistic" ? "Logistic regression" : "XGBoost",
      m.roc_auc.toFixed(4),
      m.log_loss.toFixed(4),
    ]),
  );
  rows(
    "calibration",
    h.calibration.bands.map((b) => [
      Math.round(b.lower * 100) + "–" + Math.round(b.upper * 100) + "%",
      integer(b.customers),
      pct(b.mean_prediction),
      pct(b.observed_fraction),
    ]),
  );
}
function featureName(key) {
  if (key === "LIMIT_BAL") return "Credit limit";
  const months = ["September", "August", "July", "June", "May", "April"];
  const match = /^(PAY_|BILL_AMT|PAY_AMT)([0-6])$/.exec(key);
  if (!match) return key;
  const kind = {PAY_: "repayment status", BILL_AMT: "statement", PAY_AMT: "payment"};
  return months[(Number(match[2]) || 1) - 1] + " " + kind[match[1]];
}

function inspectStep(step, account, rank, count) {
  const {label, value, start, end} = step;
  const raw = account[label];
  const input = raw == null ? "Unavailable" : /^PAY_\d$/.test(label)
    ? "Status code " + raw : integer(raw) + " TWD";
  const signed = (value > 0 ? "+" : "") + value.toFixed(6);
  const detail = el("featureDetail");
  detail.replaceChildren(
    node("small", (el("portfolio").value === "example" ? "Synthetic" : "Imported") +
      " · Account " + el("accountIndex").value + " · Field " + rank + " of " + count),
    node("strong", featureName(label)),
    node("span", label + " · " + input),
    node("b", signed + " log-odds", value < 0 ? "decrease" : value > 0 ? "increase" : ""),
    node("small", "Running log-odds in chart order"),
    node("span", start.toFixed(6) + " → " + end.toFixed(6)),
    node("p", "The running total depends on display order. Only the final score uses all inputs.")
  );
}

function showWaterfall(result, account) {
  // The API supplies the grouped, ranked TreeSHAP values. Accumulate only for plotting.
  let running = result.base_log_odds;
  const steps = result.contributions.map(({feature, log_odds}) => {
    const start = running;
    running += log_odds;
    return {label: feature, start, end: running, value: log_odds};
  });
  const points = [0, result.base_log_odds, result.model_log_odds, ...steps.map(step => step.end)];
  const min = Math.min(...points);
  const range = Math.max(...points) - min || 1;
  const position = x => 100 * (x - min) / range + "%";
  const rows = [
    {label: "Base", start: 0, end: result.base_log_odds, value: result.base_log_odds, total: true},
    ...steps,
    {label: "Final", start: 0, end: result.model_log_odds, value: result.model_log_odds, total: true},
  ];
  const list = el("reasons");
  const controls = [];
  list.style.setProperty("--zero", position(0));
  for (const {label, start, end, value, total} of rows) {
    const row = node("li", undefined, total ? "total" : value < 0 ? "decrease" : "increase");
    const track = node("span", undefined, "step-track");
    track.setAttribute("aria-hidden", "true");
    const bar = node("span");
    bar.style.left = position(Math.min(start, end));
    bar.style.width = 100 * Math.abs(end - start) / range + "%";
    track.append(bar);
    row.title = label + " · " + start.toFixed(4) + " → " + end.toFixed(4) + " log-odds";
    const name = node("span", label);
    if (!total) {
      const index = controls.length;
      const control = node("button");
      control.type = "button";
      control.setAttribute("aria-label", "Inspect " + label + " · " + featureName(label));
      control.setAttribute("aria-controls", "featureDetail");
      control.setAttribute("aria-pressed", "false");
      control.onclick = () => {
        for (const button of controls) {
          button.setAttribute("aria-pressed", String(button === control));
          button.tabIndex = button === control ? 0 : -1;
        }
        inspectStep(steps[index], account, index + 1, steps.length);
      };
      control.onkeydown = event => {
        const target = {ArrowDown: index + 1, ArrowUp: index - 1, Home: 0, End: controls.length - 1}[event.key];
        if (!Number.isInteger(target)) return;
        event.preventDefault();
        const next = controls[Math.min(controls.length - 1, Math.max(0, target))];
        next.focus();
        next.click();
      };
      controls.push(control);
      name.append(control);
    }
    row.append(name, track, node("b", (value > 0 ? "+" : "") + value.toFixed(4)));
    list.append(row);
  }
  controls[0]?.click();
  el("reconstructed").textContent = "Reconstructed one-month risk · " + pct(1 / (1 + Math.exp(-running)));
  el("waterfall").hidden = false;
}

async function showAccount() {
  const request = ++explanationRevision,
    index = Number(el("accountIndex").value) - 1;
  const reportButton = el("downloadReport");
  if (reportButton) {
    reportButton.disabled = true;
    el("reportStatus").textContent = "";
  }
  el("marginSummary").textContent = "";
  el("waterfall").hidden = true;
  el("reasons").replaceChildren();
  el("featureDetail").replaceChildren();
  if (!Number.isInteger(index) || !activeAccounts[index]) {
    el("localScore").textContent = "Select an account in this portfolio.";
    return;
  }
  el("localScore").textContent = "Scoring account…";
  try {
    const result = await api("risk/explain", activeAccounts[index]);
    if (request !== explanationRevision) return;
    if (reportButton) reportButton.disabled = false;
    el("localScore").textContent =
      pct(result.default_probability) +
      " one-month risk · " +
      (result.flagged_for_review
        ? "Flagged for review"
        : "Below review threshold");
    el("marginSummary").textContent =
      result.model_id + " · Frozen threshold " + pct(result.review_threshold) +
      " · Base log-odds " + result.base_log_odds.toFixed(4) +
      " · Final log-odds " + result.model_log_odds.toFixed(4);
    showWaterfall(result, activeAccounts[index]);
  } catch (e) {
    if (request === explanationRevision)
      el("localScore").textContent = e.message;
  }
}
async function downloadReport() {
  const button = el("downloadReport");
  const current = explanationRevision;
  const index = Number(el("accountIndex").value) - 1;
  const account = activeAccounts[index];
  if (button.disabled || !account) return;
  button.disabled = true;
  el("reportStatus").textContent = "Preparing report…";
  try {
    const response = await fetch("/api/v1/risk/report", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(account),
    });
    if (!response.ok || !response.headers.get("Content-Type")?.startsWith("text/html"))
      throw new Error("Report unavailable. Please retry.");
    const file = await response.blob();
    if (current !== explanationRevision) return;
    const url = URL.createObjectURL(file);
    const link = node("a");
    link.href = url;
    link.download = "AEGIS-account-" + (index + 1) + "-report.html";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    el("reportStatus").textContent = "Download started.";
  } catch (error) {
    if (current === explanationRevision)
      el("reportStatus").textContent = error.message;
  } finally {
    if (current === explanationRevision) button.disabled = false;
  }
}

async function refresh(prepared = null) {
  const request = ++revision,
    selected = el("portfolio").value;
  ++explanationRevision;
  notice("");
  el("content").hidden = true;
  el("source").textContent = "Loading portfolio…";
  try {
    const accounts =
      selected === "example" ? evidence.example_accounts : imported;
    const summary =
      selected === "held"
        ? evidence.historical_portfolio
        : prepared ?? await api("portfolio/summary", { accounts });
    if (request !== revision) return;
    activeAccounts = selected === "held" ? [] : accounts;
    showPortfolio(summary);
    el("source").textContent =
      selected === "held"
        ? "Held-out accounts · " + summary.cohort
        : selected === "example"
          ? "Synthetic example · two submitted accounts"
          : "Imported portfolio · " + importedName;
    el("account").hidden = !activeAccounts.length;
    el("content").hidden = false;
    if (activeAccounts.length) {
      el("accountIndex").max = activeAccounts.length;
      el("accountIndex").value = 1;
      await showAccount();
    }
  } catch (e) {
    if (request === revision) {
      el("source").textContent = "Portfolio unavailable";
      notice(e.message);
    }
  }
}
el("downloadReport")?.addEventListener("click", downloadReport);
el("portfolio").addEventListener("change", () => {
  ++importRevision;
  refresh();
});
el("accountIndex").addEventListener("input", showAccount);
el("file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = "";
  const current = ++importRevision;
  notice("");
  try {
    const parsed = JSON.parse(await file.text());
    if (current !== importRevision) return;
    if (!Array.isArray(parsed?.accounts) || !parsed.accounts.length || parsed.accounts.length > 6000)
      throw new Error("Use a JSON object with an accounts array containing 1 to 6,000 accounts.");
    // Commit a new selection only after the API has accepted the entire portfolio.
    const summary = await api("portfolio/summary", { accounts: parsed.accounts });
    if (current !== importRevision) return;
    imported = parsed.accounts;
    importedName = file.name;
    if (!el("portfolio").querySelector('[value="imported"]'))
      el("portfolio").add(new Option("Imported accounts", "imported"));
    el("portfolio").value = "imported";
    await refresh(summary);
  } catch (e) {
    if (current !== importRevision) return;
    const reason = e instanceof SyntaxError ? "Check the JSON syntax." : e.message;
    notice("Import failed. " + reason);
  }
});
(async function init() {
  try {
    evidence = await api("dashboard/evidence");
    showEvidence(evidence);
    el("portfolio").disabled = false;
    el("file").disabled = false;
    await refresh();
  } catch (e) {
    dispatchEvent(new Event("aegis:load-failed"));
    el("source").textContent = "Dashboard unavailable";
    notice(e.message);
  }
})();

// Published study findings stay independent of the selected portfolio.
;(() => {
  const nav = document.querySelector(".command .domains");
  if (!nav) return;
  const n = value => value.toLocaleString("en-US");
  const signed = value => (value > 0 ? "+" : "") + n(value);
  const valid = condition => { if (!condition) throw Error("Unexpected study report"); };
  const counts = (...values) => valid(values.every(x => Number.isSafeInteger(x) && x >= 0));
  const reports = "/api/v1/research/reports/";
  const studies = {
    taiwan: [reports + "uci350-holdout", d => {
      const {reviewed, true_positive: hits} = d.review;
      counts(hits, reviewed, d.customers);
      valid(hits <= reviewed && reviewed > 0 && reviewed <= d.customers && d.cohort === "October 2005");
      return [n(hits) + " defaults captured", n(reviewed) + " accounts reviewed · Oct 2005"];
    }],
    sba: ["/api/v1/benchmarks/sba-2022", d => {
      const {logistic_without_term: a, hist_boost_without_term: b} = d.periods.year.models;
      const [lo, hi] = d.annual_extra_caught_paired_loan_bootstrap_95;
      counts(a.reviewed, a.caught, b.caught);
      valid(a.reviewed > 0 && a.reviewed === b.reviewed && Math.max(a.caught,b.caught) <= a.reviewed &&
        Number.isFinite(lo) && Number.isFinite(hi) && lo <= hi);
      return [signed(b.caught - a.caught) + " cases vs logistic",
        "2022 · Boosting · 95% CI " + signed(lo) + " to " + signed(hi)];
    }],
    german: [reports + "south-german-credit", d => {
      counts(d.bad_in_review, d.reviewed, d.loans, d.bad);
      valid(d.reviewed > 0 && d.reviewed <= d.loans && d.bad <= d.loans &&
        d.bad_in_review <= Math.min(d.reviewed,d.bad) && Number.isFinite(d.random_expected) &&
        Math.abs(d.random_expected - d.reviewed * d.bad / d.loans) < 1e-6);
      return [n(d.bad_in_review) + " bad credits in top " + n(d.reviewed),
        n(d.random_expected) + " expected at random · Oversampled"];
    }],
    auto: [reports + "auto-confirmation", d => {
      const rows = d.evaluations;
      valid(d.research_id === "auto-confirmation" && d.trust === "Santander Drive 2024-3" &&
        Array.isArray(rows) && rows.length === 3 && rows.every((r,i) =>
          r.outcome === ["2026-08","2026-09","2026-10"][i] && r.queue_verified === true &&
          [r.raw,r.adjusted].every(m => Number.isFinite(m.log_loss) && m.log_loss >= 0) &&
          Number.isFinite(r.delta) && Math.abs(r.adjusted.log_loss - r.raw.log_loss - r.delta) < 2e-8));
      const wins = rows.filter(r => r.adjusted.log_loss < r.raw.log_loss).length;
      return ["Lower log loss in " + wins + "/" + rows.length + " months",
        "Santander 2024-3 · Same review queue"];
    }]
  };
  for (const [key,[url,read]] of Object.entries(studies)) {
    const link = nav.querySelector('a[href$="?study=' + key + '"]');
    if (!link || link.querySelector(".study-finding")) continue;
    const output = document.createElement("div");
    output.className = "study-finding";
    output.textContent = "Loading report…";
    link.append(output);
    (async () => {
      try {
        const response = await fetch(url, {signal: AbortSignal.timeout(10000)});
        valid(response.ok);
        const [finding, context] = read(await response.json());
        const label = document.createElement("b");
        label.textContent = finding;
        output.replaceChildren(label, document.createTextNode(context));
      } catch {
        output.textContent = "Summary unavailable · Open study";
      }
    })();
  }
})();
