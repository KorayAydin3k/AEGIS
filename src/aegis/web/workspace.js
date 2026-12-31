// Navigation, views on one address, search and display settings. The links in the page work without this script.
const rail = document.querySelector(".rail"), mast = document.querySelector(".mast"), main = document.querySelector("main");
const links = Array.from(rail.querySelectorAll("a"));
const store = {
  read(key) { try { return localStorage.getItem(key); } catch { return null; } },
  write(key, value) { try { localStorage.setItem(key, value); } catch { /* The setting then lasts for this page only. */ } }
};
const control = (className, text, label) => {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  if (text) button.textContent = text;
  if (label) button.setAttribute("aria-label", label);
  return button;
};

// Phones open the list over the whole screen.
rail.id = "workspace-navigation";
const menu = control("menu-button", "Menu");
menu.setAttribute("aria-controls", rail.id);
mast.prepend(menu);
const behind = [main, document.querySelector("footer")].filter(Boolean);
function openMenu(open) {
  document.documentElement.classList.toggle("menu-open", open);
  menu.setAttribute("aria-expanded", String(open));
  menu.textContent = open ? "Close" : "Menu";
  behind.forEach(node => { node.inert = open; });
}
openMenu(false);
menu.addEventListener("click", () => {
  const open = menu.getAttribute("aria-expanded") !== "true";
  openMenu(open);
  if (open) (rail.querySelector("[aria-current]") || links[0]).focus();
});
rail.addEventListener("click", event => { if (event.target.closest("a")) openMenu(false); });
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && menu.getAttribute("aria-expanded") === "true") { openMenu(false); menu.focus(); }
});
matchMedia("(min-width: 901px)").addEventListener("change", () => openMenu(false));

// Desktop can fold the list to its short codes.
const fold = control("rail-fold");
function setFold(folded) {
  document.documentElement.classList.toggle("rail-folded", folded);
  fold.setAttribute("aria-expanded", String(!folded));
  fold.setAttribute("aria-label", folded ? "Expand navigation" : "Collapse navigation");
  fold.textContent = folded ? "»" : "« Collapse";
  links.forEach(link => { link.title = folded ? link.textContent : ""; });
}
setFold(store.read("aegis.railFolded.v1") === "yes");
fold.addEventListener("click", () => {
  const folded = fold.getAttribute("aria-expanded") === "true";
  setFold(folded);
  store.write("aegis.railFolded.v1", folded ? "yes" : "no");
});
rail.append(fold);

// The dashboard address holds four views. The part after # selects one.
const views = Array.from(document.querySelectorAll("[data-view]"));
const pageLink = rail.querySelector("[aria-current]");
function showView(moved) {
  if (location.hash === "#workspace") return;
  const name = location.hash.includes("=") ? "" : decodeURIComponent(location.hash.slice(1));
  const target = name ? document.getElementById(name) : null;
  if (views.length) {
    const active = target?.closest("[data-view]") || views[0];
    views.forEach(view => { view.hidden = view !== active; });
    links.forEach(link => link.removeAttribute("aria-current"));
    (links.find(link => link.pathname === location.pathname && link.hash === "#" + active.id) || pageLink).setAttribute("aria-current", "page");
    if (moved && (!target || target === active)) scrollTo(0, 0);
    else if (target && target !== active) target.scrollIntoView();
    if (moved) main.focus({preventScroll: true});
  }
}
addEventListener("hashchange", () => showView(true));
showView(false);

// Every published view, section and month can be reached from the search.
const months = Array.from({length: 10}, (_, i) => "2026-" + String(i + 1).padStart(2, "0"));
const monthTitle = value => new Intl.DateTimeFormat("en-US", {month: "long", year: "numeric", timeZone: "UTC"}).format(new Date(value + "-01T00:00:00Z"));
let section = "Start";
const destinations = [
  ...Array.from(rail.children).flatMap(node => {
    if (node.matches("span")) section = node.textContent;
    return node.matches("a") ? [[section, node.textContent, node.href]] : [];
  }),
  ["Auto Portfolio Risk", "Delinquency Intelligence", "/dashboard/portfolio#delinquency-title"],
  ["Auto Portfolio Risk", "Observed Migration", "/dashboard/portfolio#migration-title"],
  ["Auto Portfolio Risk", "Historical Performance", "/dashboard/portfolio#history-title"],
  ["Auto Concentration", "State map", "/dashboard/concentration#state-title"],
  ["Auto Concentration", "Vehicle Make", "/dashboard/concentration#make-title"],
  ["Auto Concentration", "Ten-Month Concentration", "/dashboard/concentration#series-title"],
  ["Taiwan card model", "Risk bands", "/dashboard#risk-bands"],
  ["Taiwan card model", "Model evidence", "/dashboard#model-evidence"],
  ["Validation", "Probability calibration", "/dashboard/validation#calibrationPanel"],
  ["Taiwan", "Frozen XGBoost holdout", "/dashboard/benchmarks?study=taiwan&experiment=uci350-holdout"],
  ["Taiwan", "Threshold stability and capacity", "/dashboard/benchmarks?study=taiwan&experiment=uci350-capacity"],
  ["Taiwan", "Score and input distributions · PSI", "/dashboard/benchmarks?study=taiwan&experiment=uci350-monitoring"],
  ["SBA 7(a)", "Review economics · 2022", "/dashboard/benchmarks?study=sba&experiment=sba-holdout-2022#review-economics"],
  ["SBA 7(a)", "Intervention simulator · 2022", "/dashboard/benchmarks?study=sba&experiment=sba-holdout-2022#intervention"],
  ["SBA 7(a)", "Calibration · 2023", "/dashboard/benchmarks?study=sba&experiment=sba-calibration-2023"],
  ["Credit research", "Auto Credit Research", "/dashboard/benchmarks?study=auto"],
  ["Credit research", "South German Credit", "/dashboard/benchmarks?study=german"],
  ...months.map(month => ["Auto Portfolio Risk", monthTitle(month), "/dashboard/portfolio#month=" + month])
];
const launcher = control("find-view", "Find a view");
launcher.setAttribute("aria-haspopup", "dialog");
launcher.setAttribute("aria-keyshortcuts", "Control+k Meta+k");
const keyHint = document.createElement("kbd");
keyHint.textContent = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ K" : "Ctrl K";
launcher.append(keyHint);
mast.querySelector(".docs").before(launcher);

const densityKey = "aegis.tableDensity.v1";
const density = control("table-density", "", "Compact tables");
density.innerHTML = '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M2 3h14M2 7h14M2 11h14M2 15h14"/></svg><span>Compact tables</span>';
function setDensity(compact) {
  document.documentElement.dataset.tableDensity = compact ? "compact" : "standard";
  density.setAttribute("aria-pressed", String(compact));
  density.title = compact ? "Restore standard table spacing" : "Reduce table row spacing";
}
setDensity(store.read(densityKey) === "compact");
density.addEventListener("click", () => {
  setDensity(density.getAttribute("aria-pressed") !== "true");
  store.write(densityKey, document.documentElement.dataset.tableDensity);
});
launcher.after(density);

const finder = document.createElement("dialog");
finder.id = "view-finder";
finder.setAttribute("aria-label", "Workspace navigation");
finder.innerHTML = '<form method="dialog"><input type="search" aria-label="Find a view" placeholder="Page, study, month, state or command" autofocus><button>Close</button></form><div role="status"></div><nav aria-label="Matching views"></nav>';
document.body.append(finder);
const input = finder.querySelector("input");
const list = finder.querySelector("nav");
// The command rules load with the page. Until then, and without them, the list works as a plain search.
let rules = null;
import("/dashboard/assets/commands.js").then(loaded => { rules = loaded; if (finder.open) filterViews(); }).catch(() => {});
const actions = {
  table() {
    const closed = [...main.querySelectorAll("details:not([open])")].find(item => item.querySelector("table") && item.checkVisibility());
    if (closed) closed.open = true;
    const box = closed || [...main.querySelectorAll("table")].find(item => item.checkVisibility());
    box?.scrollIntoView({block: "center"});
    closed?.querySelector("summary").focus({preventScroll: true});
  },
  compact() { if (density.getAttribute("aria-pressed") !== "true") density.click(); },
  standard() { if (density.getAttribute("aria-pressed") === "true") density.click(); }
};
function commandLine(command) {
  const line = document.createElement(command.act ? "button" : "a"), context = document.createElement("small");
  line.className = "command-line";
  context.textContent = command.context ?? "This page";
  line.append(command.title, context);
  if (command.act) {
    line.type = "button";
    line.addEventListener("click", () => { finder.close(); actions[command.act](); });
    return line;
  }
  const values = new URLSearchParams(location.pathname === command.path && location.hash.includes("=") ? location.hash.slice(1) : "");
  if (command.values.month && !command.values.from) for (const name of ["from", "to"]) values.delete(name);
  for (const [name, value] of Object.entries(command.values)) values.set(name, value);
  line.href = command.path + "#" + values;
  line.addEventListener("click", () => {
    finder.close();
    // The same address again still has to act, for example after a manual change.
    if (line.href === location.href) dispatchEvent(new HashChangeEvent("hashchange"));
  });
  return line;
}
function filterViews() {
  const words = input.value.toLowerCase().trim().split(/\s+/);
  list.replaceChildren();
  const command = rules?.read(input.value);
  if (command?.title) list.append(commandLine(command));
  for (const [group, title, href] of destinations) {
    if (!words.every(word => (group + " " + title).toLowerCase().includes(word))) continue;
    const a = document.createElement("a");
    const context = document.createElement("small");
    context.textContent = group;
    a.href = href;
    a.append(title, context);
    a.addEventListener("click", () => finder.close());
    list.append(a);
  }
  list.scrollTop = 0;
  finder.querySelector('[role="status"]').textContent = command?.problem ? command.problem :
    command ? "Enter: " + command.title : list.childElementCount ?
    list.childElementCount + " results · Enter opens the first match" : "No matches. " + (rules?.help ?? "Try another study or page.");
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

// The browser may skip the move between two pages, for example in a hidden tab. The page then simply changes.
for (const name of ["pageswap", "pagereveal"]) addEventListener(name, ({viewTransition}) => {
  if (viewTransition) for (const step of ["ready", "finished", "updateCallbackDone"]) viewTransition[step]?.catch(() => {});
});

// A page script reports a failed report here. Retry loads the whole page again.
addEventListener("aegis:load-failed", () => {
  if (document.querySelector(".load-failed")) return;
  const bar = document.createElement("p"), again = control("", "Retry");
  bar.className = "load-failed";
  bar.textContent = "A published report could not be shown. ";
  again.addEventListener("click", () => location.reload());
  bar.append(again);
  main.prepend(bar);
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
    // The cue changes the height of its box, so it waits for the next frame.
    requestAnimationFrame(() => { for (const box of changed) if (tracked.has(box)) update(box); });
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
