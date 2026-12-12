"use strict";
async function showCard() {
  const status = document.querySelector("#card-status");
  try {
    const response = await fetch("/api/v1/governance/model-card");
    if (!response.ok) throw new Error();
    const [title, ...paragraphs] = (await response.text()).trim().split(/\n\s*\n/);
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
  } catch {
    status.textContent = "Published model card unavailable.";
  }
}
showCard();

async function showAudit() {
  const status = document.querySelector("#audit-status");
  const select = document.querySelector("#dimension");
  const percent = new Intl.NumberFormat("en", {style: "percent", maximumFractionDigits: 2});
  try {
    const response = await fetch("/api/v1/governance/demographics");
    if (!response.ok) throw new Error();
    const data = await response.json();
    for (const key of Object.keys(data.groups)) {
      select.add(new Option(key.replaceAll("_", " "), key));
    }
    function render() {
      const rows = Object.entries(data.groups[select.value]).map(([name, group]) => {
        const row = document.createElement("tr");
        const heading = document.createElement("th");
        heading.scope = "row";
        heading.textContent = name.replaceAll("_", " ");
        row.append(heading);
        const s = group.selection;
        row.insertCell().textContent = s.count + " / " + s.denominator;
        row.insertCell().textContent = s.rate == null ? "Undefined" : percent.format(s.rate);
        row.insertCell().textContent = s.wilson_95?.every(x => x != null)
          ? s.wilson_95.map(x => percent.format(x)).join(" – ") : "Undefined";
        return row;
      });
      document.querySelector("#audit-rows").replaceChildren(...rows);
    }
    select.addEventListener("change", render);
    render();
    status.textContent = data.outcome_month + " · " + data.accounts.toLocaleString("en") +
      " validation accounts · " + data.flagged + " flagged";
    document.querySelector("#audit-data").hidden = false;
  } catch {
    status.textContent = "Published demographic audit unavailable.";
  }
}
showAudit();
