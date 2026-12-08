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
    status.hidden = true;
  } catch {
    status.textContent = "Published model card unavailable.";
  }
}
showCard();
