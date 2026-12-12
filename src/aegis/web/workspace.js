// Keep the server-provided links usable while the workspace loads.
const rail = document.querySelector(".rail");
const groups = [
  ["Research", ["Overview", "Benchmark Explorer", "SBA 2022"]],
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
