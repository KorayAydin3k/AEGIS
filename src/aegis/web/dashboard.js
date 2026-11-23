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
function historical(report) {
  const bands = report.review.bands.map((b) => ({
    band_low_to_high: b.band_low_to_high,
    accounts: b.customers,
    share: b.customers / report.customers,
    mean_default_probability: b.mean_prediction,
  }));
  return {
    accounts: report.customers,
    mean_default_probability: report.metrics.mean_prediction,
    expected_default_count: bands.reduce(
      (total, b) => total + b.accounts * (b.mean_default_probability ?? 0),
      0,
    ),
    flagged_accounts: report.review.reviewed,
    flagged_share: report.review.review_fraction,
    review_threshold: report.review.threshold,
    bands,
  };
}
function showPortfolio(p) {
  const labels = [
    ["Accounts", integer(p.accounts)],
    ["Mean one-month risk", pct(p.mean_default_probability)],
    ["Expected defaults", decimal(p.expected_default_count)],
    ["Flagged for review", integer(p.flagged_accounts)],
  ];
  el("kpis").replaceChildren(
    ...labels.map(([name, value]) => {
      const box = node("div", undefined, "kpi");
      box.append(node("small", name), node("b", value));
      return box;
    }),
  );
  const max = Math.max(1, ...p.bands.map((b) => b.accounts));
  el("chart").replaceChildren(
    ...p.bands.map((b) => {
      const col = node("div", undefined, "col");
      const bar = node(
        "div",
        undefined,
        b.band_low_to_high === 10 ? "bar review" : "bar",
      );
      bar.style.height = (108 * b.accounts) / max + "px";
      col.title =
        "Band " +
        b.band_low_to_high +
        " · " +
        integer(b.accounts) +
        " accounts";
      col.append(
        node("small", integer(b.accounts)),
        bar,
        node("small", b.band_low_to_high),
      );
      return col;
    }),
  );
  rows(
    "bands",
    p.bands.map((b) => [
      b.band_low_to_high,
      integer(b.accounts),
      pct(b.share),
      pct(b.mean_default_probability),
    ]),
  );
  el("review").textContent = pct(p.flagged_share);
  el("reviewNote").textContent = "of accounts meet or exceed the threshold";
  el("fill").style.width = 100 * p.flagged_share + "%";
  pairs("queue", [
    ["Threshold", pct(p.review_threshold)],
    ["Flagged", integer(p.flagged_accounts)],
    ["Below threshold", integer(p.accounts - p.flagged_accounts)],
  ]);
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
async function showAccount() {
  const request = ++explanationRevision,
    index = Number(el("accountIndex").value) - 1;
  el("reasons").replaceChildren();
  if (!Number.isInteger(index) || !activeAccounts[index]) {
    el("localScore").textContent = "Select an account in this portfolio.";
    return;
  }
  el("localScore").textContent = "Scoring account…";
  try {
    const result = await api("risk/explain", activeAccounts[index]);
    if (request !== explanationRevision) return;
    el("localScore").textContent =
      pct(result.default_probability) +
      " one-month risk · " +
      (result.flagged_for_review
        ? "Flagged for review"
        : "Below review threshold");
    el("reasons").replaceChildren(
      ...result.contributions
        .slice(0, 5)
        .map((c) =>
          node(
            "li",
            c.feature +
              "   " +
              (c.log_odds >= 0 ? "+" : "") +
              c.log_odds.toFixed(4),
          ),
        ),
    );
  } catch (e) {
    if (request === explanationRevision)
      el("localScore").textContent = e.message;
  }
}
async function refresh() {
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
        ? historical(evidence.holdout)
        : await api("portfolio/summary", { accounts });
    if (request !== revision) return;
    activeAccounts = selected === "held" ? [] : accounts;
    showPortfolio(summary);
    el("source").textContent =
      selected === "held"
        ? "Held-out accounts · " + evidence.holdout.cohort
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
el("portfolio").addEventListener("change", refresh);
el("accountIndex").addEventListener("input", showAccount);
el("file").addEventListener("change", async (event) => {
  const file = event.target.files[0];
  if (!file) return;
  try {
    const parsed = JSON.parse(await file.text());
    if (
      !Array.isArray(parsed.accounts) ||
      !parsed.accounts.length ||
      parsed.accounts.length > 6000
    )
      throw new Error(
        "Use a JSON object with an accounts array containing 1 to 6,000 accounts.",
      );
    imported = parsed.accounts;
    importedName = file.name;
    if (!el("portfolio").querySelector('[value="imported"]'))
      el("portfolio").add(new Option("Imported accounts", "imported"));
    el("portfolio").value = "imported";
    await refresh();
  } catch (e) {
    notice("Import failed. " + e.message);
  } finally {
    event.target.value = "";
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
    el("source").textContent = "Dashboard unavailable";
    notice(e.message);
  }
})();
