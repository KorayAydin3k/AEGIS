// Linked marks. Pointing at or focusing one thing marks every place on the page that shows the same month, group or state.
let shown = "";
export function point(tokens) {
  const text = tokens.join(" ");
  if (text === shown) return;
  shown = text;
  document.querySelectorAll(".linked").forEach(node => node.classList.remove("linked"));
  for (const token of tokens) document.querySelectorAll(`[data-link~="${CSS.escape(token)}"]`).forEach(node => node.classList.add("linked"));
  document.dispatchEvent(new CustomEvent("aegis:link", {detail: tokens}));
}
export const linked = (tokens, kind) => tokens.find(token => token.startsWith(kind + ":"))?.slice(kind.length + 1);
export function onLink(read) { document.addEventListener("aegis:link", event => read(event.detail)); }

function collect(node) {
  const tokens = [];
  for (let at = node?.closest?.("[data-link]"); at; at = at.parentElement.closest("[data-link]")) tokens.push(...at.dataset.link.split(" "));
  return tokens;
}
// A drawing with its own reading reports its tokens itself.
const own = event => event.target.closest?.("[data-reads]");
document.addEventListener("pointerover", event => { if (!own(event)) point(collect(event.target)); });
document.addEventListener("focusin", event => { if (!own(event)) point(collect(event.target)); });
document.addEventListener("focusout", event => { if (!event.relatedTarget) point([]); });
document.documentElement.addEventListener("pointerleave", () => point([]));
