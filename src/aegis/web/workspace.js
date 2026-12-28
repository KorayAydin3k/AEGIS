// Keep the server-provided links usable while the workspace loads.
const rail = document.querySelector(".rail");
const groups = [
  ["Research", ["Overview", "Benchmark Explorer", "SBA 2022"]],
  ["Portfolio monitoring", ["Auto Portfolio Risk", "Auto Concentration"]],
  ["Taiwan model", ["Portfolio analytics", "Model evidence", "Model validation"]],
  ["Oversight", ["Monthly outcomes", "Governance"]],
  ["Scenario analysis", ["Expected loss"]],
  ["Market intelligence", ["Taiwan card market"]]
];
const links = new Map(Array.from(rail.querySelectorAll("a"), a => [a.textContent.trim(), a]));
if (!links.has("SBA 2022")) {
  const shortcut = document.createElement("a");
  shortcut.href = "/dashboard#sba-2022";
  shortcut.textContent = "SBA 2022";
  links.set(shortcut.textContent, shortcut);
}
if (!links.has("Expected loss")) {
  const scenario = document.createElement("a");
  scenario.href = "/dashboard/scenarios";
  scenario.textContent = "Expected loss";
  links.set(scenario.textContent, scenario);
}
if (!links.has("Auto Portfolio Risk")) {
  const portfolio = document.createElement("a");
  portfolio.href = "/dashboard/portfolio";
  portfolio.textContent = "Auto Portfolio Risk";
  links.set(portfolio.textContent, portfolio);
}
if (!links.has("Auto Concentration")) {
  const concentration = document.createElement("a");
  concentration.href = "/dashboard/concentration";
  concentration.textContent = "Auto Concentration";
  links.set(concentration.textContent, concentration);
}
const menu = document.createElement("div");
menu.className = "workspace-menu";
for (const [label, items] of groups) {
  const heading = document.createElement("span");
  heading.textContent = label;
  menu.append(heading, ...items.map(item => links.get(item)));
}
rail.append(menu);

const currentPage = menu.querySelector("[aria-current]");
function updateLocation() {
  const active = Array.from(links.values()).find(a =>
    a.pathname === location.pathname && a.hash && a.hash === location.hash) || currentPage;
  menu.querySelector("[aria-current]")?.removeAttribute("aria-current");
  active.setAttribute("aria-current", active.hash ? "location" : "page");
  if (rail.scrollWidth > rail.clientWidth) {
    rail.scrollLeft = active.offsetLeft - rail.offsetLeft - 12;
  }
}
window.addEventListener("hashchange", updateLocation);
updateLocation();

// Keep the sidebar as the source of page routes. These deep links open published studies.
const destinations = [
  ...groups.flatMap(([section, names]) => names.map(name => [section, name, links.get(name).href])),
  ["Validation", "Probability calibration", "/dashboard/validation#calibrationPanel"],
  ["Taiwan", "Frozen XGBoost holdout", "/dashboard/benchmarks?study=taiwan&experiment=uci350-holdout"],
  ["Taiwan", "Threshold stability and capacity", "/dashboard/benchmarks?study=taiwan&experiment=uci350-capacity"],
  ["Taiwan", "Score and input distributions · PSI", "/dashboard/benchmarks?study=taiwan&experiment=uci350-monitoring"],
  ["SBA 7(a)", "Review economics · 2022", "/dashboard/benchmarks?study=sba&experiment=sba-holdout-2022#review-economics"],
  ["SBA 7(a)", "Intervention simulator · 2022", "/dashboard/benchmarks?study=sba&experiment=sba-holdout-2022#intervention"],
  ["SBA 7(a)", "Calibration · 2023", "/dashboard/benchmarks?study=sba&experiment=sba-calibration-2023"],
  ["Credit research", "Auto Credit Research", "/dashboard/benchmarks?study=auto"],
  ["Credit research", "South German Credit", "/dashboard/benchmarks?study=german"]
];
const launcher = document.createElement("button");
launcher.className = "find-view";
launcher.type = "button";
launcher.setAttribute("aria-haspopup", "dialog");
launcher.setAttribute("aria-keyshortcuts", "Control+k Meta+k");
launcher.textContent = "Find a view";
const keyHint = document.createElement("kbd");
keyHint.textContent = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ K" : "Ctrl K";
launcher.append(keyHint);
document.querySelector(".mast .docs").before(launcher);
// Persist only the display preference. Storage may be unavailable in private contexts.
const densityKey = "aegis.tableDensity.v1";
const density = document.createElement("button");
density.type = "button";
density.className = "table-density";
density.setAttribute("aria-label", "Compact tables");
density.innerHTML = '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2 3h14M2 7h14M2 11h14M2 15h14"/></svg><span>Compact tables</span>';
function setDensity(compact) {
  document.documentElement.dataset.tableDensity = compact ? "compact" : "standard";
  density.setAttribute("aria-pressed", String(compact));
  density.title = compact ? "Restore standard table spacing" : "Reduce table row spacing";
}
let initialDensity;
try { initialDensity = localStorage.getItem(densityKey); } catch { /* Page-local fallback. */ }
setDensity(initialDensity === "compact");
density.addEventListener("click", () => {
  setDensity(density.getAttribute("aria-pressed") !== "true");
  try { localStorage.setItem(densityKey, document.documentElement.dataset.tableDensity); }
  catch { /* Keep the current page usable without storage. */ }
});
launcher.after(density);

const finder = document.createElement("dialog");
finder.id = "view-finder";
finder.setAttribute("aria-label", "Workspace navigation");
finder.innerHTML = '<form method="dialog"><input type="search" aria-label="Find a view" placeholder="Search pages and studies" autofocus><button>Close</button></form><div role="status"></div><nav aria-label="Matching views"></nav>';
document.body.append(finder);
const input = finder.querySelector("input");
const list = finder.querySelector("nav");
function filterViews() {
  const words = input.value.toLowerCase().trim().split(/\s+/);
  list.replaceChildren();
  for (const [section, title, href] of destinations) {
    if (!words.every(w => (section + " " + title).toLowerCase().includes(w))) continue;
    const a = document.createElement("a");
    const context = document.createElement("small");
    context.textContent = section;
    a.href = href;
    a.append(title, context);
    a.addEventListener("click", () => finder.close());
    list.append(a);
  }
  list.scrollTop = 0;
  finder.querySelector('[role="status"]').textContent = list.childElementCount ?
    list.childElementCount + " results · Enter opens the first match" : "No matches. Try another study or page.";
}
function openFinder() {
  input.value = "";
  filterViews();
  finder.showModal();
  input.focus();
}
launcher.addEventListener("click", openFinder);
input.addEventListener("input", filterViews);
finder.addEventListener("keydown", event => {
  if (event.isComposing) return;
  if (event.key === "Escape") {
    event.preventDefault();
    finder.close();
  } else if (event.key === "Enter" && event.target === input) {
    event.preventDefault();
    list.firstElementChild?.click();
  } else if (["ArrowDown", "ArrowUp"].includes(event.key) && list.childElementCount) {
    event.preventDefault();
    const next = event.target === input ? null :
      event.key === "ArrowDown" ? event.target.nextElementSibling : event.target.previousElementSibling;
    (next || (event.key === "ArrowDown" ? list.firstElementChild : list.lastElementChild)).focus();
  }
});
document.addEventListener("keydown", event => {
  if ((event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k") {
    event.preventDefault();
    if (!finder.open) openFinder();
  }
});

// Horizontal table cues follow the rendered table, including late API responses.
;(() => {
  const main = document.querySelector("main");
  if (!main || !window.ResizeObserver) return;
  const selector = ".scroll, .table-wrap";
  const tracked = new Map();
  const addedTabStop = new WeakSet();
  function update(box) {
    const wide = box.clientWidth > 0 && box.scrollWidth > box.clientWidth + 1 &&
      ["auto", "scroll"].includes(getComputedStyle(box).overflowX);
    box.toggleAttribute("data-more-columns", wide);
    if (wide && !box.hasAttribute("tabindex")) {
      box.tabIndex = 0;
      addedTabStop.add(box);
    } else if (!wide && addedTabStop.has(box)) {
      if (box.tabIndex === 0) box.removeAttribute("tabindex");
      addedTabStop.delete(box);
    }
  }
  const observer = new ResizeObserver(entries => {
    const changed = new Set(entries.map(e => e.target.closest(selector)));
    for (const box of changed) if (tracked.has(box)) update(box);
  });
  function scan() {
    for (const [box, table] of tracked) {
      if (main.contains(box) && box.contains(table)) continue;
      observer.unobserve(box);
      observer.unobserve(table);
      tracked.delete(box);
      box.removeAttribute("data-more-columns");
      if (addedTabStop.has(box) && box.tabIndex === 0) box.removeAttribute("tabindex");
      addedTabStop.delete(box);
    }
    for (const box of main.querySelectorAll(selector)) {
      if (tracked.has(box)) continue;
      const table = box.querySelector("table");
      if (!table) continue;
      tracked.set(box, table);
      observer.observe(box);
      observer.observe(table);
    }
  }
  scan();
  new MutationObserver(records => {
    if (records.some(r => [...r.addedNodes, ...r.removedNodes].some(
      n => n.nodeType === 1 && (n.matches("table") || n.querySelector("table"))
    ))) scan();
  }).observe(main, {childList:true, subtree:true});
})();
