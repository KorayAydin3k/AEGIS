// A tile for every state and a drill core for ranked shares. Groups the report does not list carry no figure.
import {element, morph} from "./figures.js";

export const stateNames = {AL: "Alabama", AK: "Alaska", AZ: "Arizona", AR: "Arkansas", CA: "California", CO: "Colorado", CT: "Connecticut",
  DE: "Delaware", DC: "District of Columbia", FL: "Florida", GA: "Georgia", HI: "Hawaii", ID: "Idaho", IL: "Illinois", IN: "Indiana",
  IA: "Iowa", KS: "Kansas", KY: "Kentucky", LA: "Louisiana", ME: "Maine", MD: "Maryland", MA: "Massachusetts", MI: "Michigan",
  MN: "Minnesota", MS: "Mississippi", MO: "Missouri", MT: "Montana", NE: "Nebraska", NV: "Nevada", NH: "New Hampshire",
  NJ: "New Jersey", NM: "New Mexico", NY: "New York", NC: "North Carolina", ND: "North Dakota", OH: "Ohio", OK: "Oklahoma",
  OR: "Oregon", PA: "Pennsylvania", RI: "Rhode Island", SC: "South Carolina", SD: "South Dakota", TN: "Tennessee", TX: "Texas",
  UT: "Utah", VT: "Vermont", VA: "Virginia", WA: "Washington", WV: "West Virginia", WI: "Wisconsin", WY: "Wyoming"};
export const stateName = code => stateNames[code] ? `${stateNames[code]} (${code})` : code;

const cells = {AK: [0, 0], ME: [0, 10], WI: [1, 5], VT: [1, 9], NH: [1, 10]};
["WA ID MT ND MN IL MI - NY RI MA", "OR NV WY SD IA IN OH PA NJ CT", "CA UT CO NE MO KY WV VA MD DE",
  "- AZ NM KS AR TN NC SC DC", "- - - OK LA MS AL GA", "HI - - TX - - - - FL"].forEach((line, row) =>
  line.split(" ").forEach((code, column) => { if (code !== "-") cells[code] = [row + 2, column]; }));

const tint = (node, share, largest) => {
  const part = share / largest;
  node.style.setProperty("--part", Math.round(8 + 92 * part) + "%");
  node.classList.toggle("deep", part > .385);
};

// The same tiles can stand on the map or in the order of the table, each with its bar.
export function tileMap(host, {groups, other, describe, onChoose}) {
  const listed = new Map(groups.map(row => [row.group, row])), largest = Math.max(...groups.map(row => row.share_percent));
  const map = element("div", undefined, "tiles"), tiles = new Map(), order = groups.map(row => row.group);
  map.setAttribute("role", "group");
  map.setAttribute("aria-label", "States by share of the active balance");
  for (const [code, [row, column]] of Object.entries(cells).sort((a, b) => a[1][0] - b[1][0] || a[1][1] - b[1][1])) {
    const item = listed.get(code), tile = element(item ? "button" : "span", undefined, item ? "tile" : "tile unlisted");
    tile.style.gridArea = `${row + 1} / ${column + 1}`;
    tile.append(element("b", code));
    if (item) {
      tile.type = "button";
      tile.tabIndex = -1;
      tile.dataset.link = "state:" + code;
      tile.style.order = order.indexOf(code);
      tile.style.setProperty("--share", item.share_percent / largest * 100 + "%");
      tile.append(element("small", describe(item).share), element("em"));
      tile.setAttribute("aria-label", describe(item).name + ", " + describe(item).share);
      tint(tile, item.share_percent, largest);
      tile.addEventListener("click", () => onChoose(code));
      tiles.set(code, tile);
    } else {
      tile.title = stateNames[code] + " · Not listed separately";
      tile.setAttribute("aria-hidden", "true");
    }
    map.append(tile);
  }
  // Arrow keys move to the nearest listed state in that direction.
  map.addEventListener("keydown", event => {
    if (map.classList.contains("as-list")) {
      const at = order.indexOf([...tiles].find(([, tile]) => tile === event.target)?.[0]);
      const next = order[{ArrowDown: at + 1, ArrowRight: at + 1, ArrowUp: at - 1, ArrowLeft: at - 1, Home: 0, End: order.length - 1}[event.key]];
      if (at < 0 || !next) return;
      event.preventDefault();
      onChoose(next);
      return tiles.get(next).focus();
    }
    const way = {ArrowLeft: [0, -1], ArrowRight: [0, 1], ArrowUp: [-1, 0], ArrowDown: [1, 0]}[event.key];
    const from = [...tiles].find(([, tile]) => tile === event.target)?.[0];
    if (!way || !from) return;
    event.preventDefault();
    const [row, column] = cells[from];
    const near = [...tiles.keys()].map(code => {
      const down = cells[code][0] - row, across = cells[code][1] - column;
      const ahead = down * way[0] + across * way[1], aside = Math.abs(down * way[1]) + Math.abs(across * way[0]);
      return [ahead > 0 ? ahead + aside * 2.5 : Infinity, code];
    }).sort((a, b) => a[0] - b[0])[0];
    if (near[0] < Infinity) { onChoose(near[1]); tiles.get(near[1]).focus(); }
  });
  if (other) {
    const rest = element("span", undefined, "tile rest");
    rest.setAttribute("aria-hidden", "true");
    rest.style.order = order.length;
    rest.style.setProperty("--share", other.share_percent / largest * 100 + "%");
    rest.append(element("b", "Other"), element("small", describe(other).share), element("em"));
    map.append(rest);
  }
  const tools = element("div", undefined, "stage-tools");
  tools.setAttribute("role", "group");
  tools.setAttribute("aria-label", "Arrangement of the states");
  for (const name of ["Map", "List"]) {
    const button = element("button", name);
    button.type = "button";
    button.setAttribute("aria-pressed", String(name === "Map"));
    button.addEventListener("click", () => {
      if (button.getAttribute("aria-pressed") === "true") return;
      [...tools.children].forEach(item => item.setAttribute("aria-pressed", String(item === button)));
      morph(() => map.classList.toggle("as-list", name === "List"), () => [...tiles.values()], tile => "state-" + tile.dataset.link.slice(6));
    });
    tools.append(button);
  }
  host.replaceChildren(tools, map);
  return function choose(code) {
    const stop = tiles.has(code) ? code : tiles.keys().next().value;
    for (const [key, tile] of tiles) {
      tile.setAttribute("aria-pressed", String(key === code));
      tile.tabIndex = key === stop ? 0 : -1;
    }
  };
}

// The groups side by side, each as wide as its share. The arrow keys step through them.
export function core(host, {groups, label, describe, onChoose}) {
  const largest = Math.max(...groups.map(row => row.share_percent));
  host.className = "core";
  host.tabIndex = 0;
  host.setAttribute("role", "slider");
  host.setAttribute("aria-label", label);
  host.setAttribute("aria-valuemin", "1");
  host.setAttribute("aria-valuemax", String(groups.length));
  let chosen = 0;
  const parts = groups.map((row, i) => {
    const part = element("span", undefined, row.group === "Other" ? "core-part other" : "core-part");
    part.style.flexGrow = row.share_percent;
    if (row.group !== "Other") tint(part, row.share_percent, largest);
    part.dataset.link = host.id.replace("-core", "") + ":" + row.group;
    part.title = describe(row).name + " · " + describe(row).share;
    if (row.share_percent >= 7) part.append(element("b", describe(row).name));
    part.addEventListener("click", () => onChoose(i));
    return part;
  });
  host.replaceChildren(...parts);
  host.addEventListener("keydown", event => {
    const next = {ArrowRight: chosen + 1, ArrowDown: chosen + 1, ArrowLeft: chosen - 1, ArrowUp: chosen - 1, Home: 0, End: groups.length - 1}[event.key];
    if (next === undefined) return;
    event.preventDefault();
    onChoose(Math.min(groups.length - 1, Math.max(0, next)));
  });
  return function choose(i) {
    chosen = i;
    parts.forEach((part, k) => part.classList.toggle("chosen", k === i));
    const {name, share, loans} = describe(groups[i]);
    host.setAttribute("aria-valuenow", String(i + 1));
    host.setAttribute("aria-valuetext", `${name}, ${share}, ${loans}`);
  };
}
