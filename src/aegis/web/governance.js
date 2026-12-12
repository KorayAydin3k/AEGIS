"use strict";
async function showCard() {
  const status = document.querySelector("#card-status");
  try {
    const response = await fetch("/api/v1/governance/model-card");
    if (!response.ok) throw new Error();
    const rawCard = await response.text();
    const [title, ...paragraphs] = rawCard.trim().split(/\n\s*\n/);
    const sections = document.createDocumentFragment();
    let article;
    for (const paragraph of paragraphs) {
      const heading = paragraph.match(/^\*\*(.+?)\.\*\*\s*/);
      if (heading || !article) {
        article = document.createElement("article");
        sections.append(article);
      }
      if (heading) {
        const h = document.createElement("h3");
        h.textContent = heading[1];
        article.append(h);
      }
      const p = document.createElement("p");
      p.textContent = paragraph.slice(heading?.[0].length || 0)
        .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replaceAll("`", "");
      article.append(p);
    }
    document.querySelector("#model").textContent = title.replace(/^# /, "");
    document.querySelector("#sections").replaceChildren(sections);
    const cards = Array.from(document.querySelectorAll("#sections article"));
    const picker = document.querySelector("#card-section");
    cards.forEach((card, i) => {
      const label = card.querySelector("h3")?.textContent || "Section " + (i + 1);
      picker.add(new Option(label, String(i)));
    });
    picker.add(new Option("All sections", "all"));
    function showSection() {
      cards.forEach((card, i) => {
        card.hidden = picker.value !== "all" && i !== picker.selectedIndex;
      });
    }
    picker.addEventListener("change", showSection);
    showSection();
    picker.disabled = false;
    status.hidden = true;
    return rawCard;
  } catch {
    status.textContent = "Published model card unavailable.";
  }
}


async function showAudit() {
  const status = document.querySelector("#audit-status");
  const select = document.querySelector("#dimension");
  const measure = document.querySelector("#audit-measure");
  const definitions = {
    selection: ["Flagged / accounts", "Share of each group selected for review."],
    share_of_queue: ["Flagged / full queue", "Share of all flagged accounts belonging to each group."],
    false_positive: ["Flagged / non-events", "Among accounts without a recorded default, the share flagged for review."],
    false_negative: ["Missed / defaults", "Among accounts with a recorded default, the share outside the review queue."],
  };
  const percent = new Intl.NumberFormat("en", {style: "percent", maximumFractionDigits: 2});
  try {
    const response = await fetch("/api/v1/governance/demographics");
    if (!response.ok) throw new Error();
    const data = await response.json();
    for (const key of Object.keys(data.groups)) {
      select.add(new Option(key.replaceAll("_", " "), key));
    }
    function render() {
      renderCalibration(data.groups[select.value]);
      const [countLabel, explanation] = definitions[measure.value];
      document.querySelector("#audit-count").textContent = countLabel;
      document.querySelector("#audit-rate").textContent = measure.selectedOptions[0].textContent;
      document.querySelector("#audit-definition").textContent = explanation;
      const plot = document.querySelector("#audit-plot");
      plot.replaceChildren();
      const rows = Object.entries(data.groups[select.value]).map(([name, group]) => {
        const row = document.createElement("tr");
        const heading = document.createElement("th");
        heading.scope = "row";
        heading.textContent = name.replaceAll("_", " ");
        row.append(heading);
        const s = group[measure.value];
        const line = document.createElement("div");
        line.className = "audit-line";
        const track = document.createElement("div");
        track.className = "audit-track";
        const label = document.createElement("span");
        label.textContent = heading.textContent;
        const value = document.createElement("b");
        value.textContent = s.rate == null ? "Undefined" : percent.format(s.rate);
        if (s.rate != null) {
          if (s.wilson_95?.length === 2 && s.wilson_95.every(Number.isFinite)) {
            const [low, high] = s.wilson_95;
            const interval = document.createElement("i");
            interval.style.left = 100 * low + "%";
            interval.style.width = 100 * (high - low) + "%";
            track.append(interval);
          }
          const point = document.createElement("span");
          point.style.left = 100 * s.rate + "%";
          track.append(point);
        }
        line.append(label, track, value);
        plot.append(line);
        row.insertCell().textContent = s.count + " / " + s.denominator;
        row.insertCell().textContent = value.textContent;
        row.insertCell().textContent = s.wilson_95?.every(x => x != null)
          ? s.wilson_95.map(x => percent.format(x)).join(" – ") : "Undefined";
        return row;
      });
      document.querySelector("#audit-rows").replaceChildren(...rows);
      const axis = document.createElement("div");
      axis.className = "audit-axis";
      for (const tick of ["0%", "25%", "50%", "75%", "100%"]) {
        const label = document.createElement("span");
        label.textContent = tick;
        axis.append(label);
      }
      plot.append(axis);
    }
    measure.addEventListener("change", render);
    select.addEventListener("change", render);
    render();
    status.textContent = data.outcome_month + " · " + data.accounts.toLocaleString("en") +
      " validation accounts · " + data.flagged + " flagged · frozen threshold " + percent.format(data.threshold);
    document.querySelector("#audit-data").hidden = false;
    return data;
  } catch {
    status.textContent = "Published demographic audit unavailable.";
  }
}
// Compare published identifiers only. This does not hash the live serving model.
function compareEvidence(card, audit) {
  const status = document.querySelector("#identity-status");
  const fields = [
    ["Booster", /booster SHA-256 is `([a-f0-9]{64})`/i, audit?.booster_sha256],
    ["Policy", /policy file SHA-256 is `([a-f0-9]{64})`/i, audit?.policy_sha256],
  ];
  const rows = fields.map(([name, pattern, digest]) => {
    const expected = card?.match(pattern)?.[1];
    const state = !expected || !/^[a-f0-9]{64}$/i.test(digest || "") ? "Unavailable" :
      expected.toLowerCase() === digest.toLowerCase() ? "Match" : "Mismatch";
    const row = document.createElement("tr");
    const label = document.createElement("th");
    label.scope = "row";
    label.textContent = name;
    row.append(label);
    for (const value of [expected, digest, state]) row.insertCell().textContent = value || "Unavailable";
    document.querySelector("#identity-rows").append(row);
    return state;
  });
  const mismatch = rows.includes("Mismatch");
  status.dataset.warning = String(mismatch);
  status.textContent = mismatch ? "Fingerprint mismatch. Treat the model card and audit as separate evidence." :
    rows.includes("Unavailable") ? "Fingerprint comparison incomplete." :
    "Booster and policy fingerprints match across both documents.";
}

function renderCalibration(groups) {
  const format = (n, precision) => Number.isFinite(n) ? n.toFixed(precision) : "—";
  const rate = n => Number.isFinite(n) ? (100 * n).toFixed(2) + "%" : "—";
  const limit = Math.max(1, ...Object.values(groups).map(g =>
    Number.isFinite(g.mean_prediction_minus_observed) ? Math.ceil(Math.abs(g.mean_prediction_minus_observed) * 100) : 0));
  document.querySelector("#gap-scale").textContent =
    "Mean prediction minus observed rate · ±" + limit + " percentage points (pp). Left of zero indicates underprediction.";
  const rows = Object.entries(groups).map(([name, group]) => {
    const row = document.createElement("tr");
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = name.replaceAll("_", " ");
    row.append(heading);
    for (const value of [group.accounts, group.events, rate(group.mean_prediction), rate(group.observed_rate)]) {
      row.insertCell().textContent = value ?? "—";
    }
    const gap = group.mean_prediction_minus_observed;
    const cell = row.insertCell();
    cell.className = "group-gap";
    cell.textContent = "—";
    if (Number.isFinite(gap)) {
      cell.textContent = (gap > 0 ? "+" : "") + (100 * gap).toFixed(2) + " pp";
      const track = document.createElement("span");
      const bar = document.createElement("i");
      const width = 50 * Math.abs(gap * 100) / limit;
      bar.style.width = width + "%";
      bar.style.left = (gap < 0 ? 50 - width : 50) + "%";
      bar.style.background = gap < 0 ? "var(--cyan)" : "var(--gold)";
      track.append(bar);
      cell.prepend(track);
    }
    row.insertCell().textContent = rate(group.ece_10_fixed_bins);
    row.insertCell().textContent = format(group.brier_score, 4);
    row.insertCell().textContent = format(group.roc_auc, 4);
    return row;
  });
  document.querySelector("#group-metrics").replaceChildren(...rows);
}

Promise.all([showCard(), showAudit()]).then(([card, audit]) => compareEvidence(card, audit));
