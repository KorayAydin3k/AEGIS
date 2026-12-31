// One set of published shares in three views: dots for one month, bands for all months, and columns in depth.
import {element, keepAddress, monthName, monthScale, shortMonth} from "./figures.js";
import {linked, onLink, point} from "./link.js";
import {cloud} from "./cloud.js";
import {river} from "./river.js";

const lens = 1 / 1700, home = [-.62, .5];
export function stage(host, options) {
  const {months, bands, rows, format, onMonth, onBand} = options;
  const tools = element("div", undefined, "stage-tools"), box = element("div", undefined, "stage-view"), under = element("div", undefined, "stage-river");
  const canvas = element("canvas"), labels = element("div", undefined, "stage-labels"), note = element("p", undefined, "stage-note"), reading = element("output", undefined, "stage-reading");
  host.classList.add("stage");
  host.replaceChildren(tools, box, reading, note);
  box.append(under);
  const bandsView = river(under, options);
  canvas.setAttribute("aria-hidden", "true");
  labels.setAttribute("aria-hidden", "true");
  // One dot is one tenth of a percent, the precision of the published shares.
  const amount = (m, g) => Number.isFinite(rows[m][bands[g].key]) ? Math.round(rows[m][bands[g].key] * 10) : 0;
  const dots = [];
  months.forEach((month, m) => {
    let below = 0;
    bands.forEach((band, g) => { for (let k = 0; k < amount(m, g); k++) dots.push([m, g, k, below++]); });
  });
  const most = Math.max(...months.flatMap((month, m) => bands.map((band, g) => amount(m, g))));
  let month = months.length - 1, alone = null, view = "bands", width = 0, height = 0, hover = null, places = null, waiting = 0;
  let angle = [...home, lens];
  const notes = {
    dots: "One dot is 0.1% of the balance with a reported status. A new month adds or removes dots inside a group. Dots are not loans and do not show where a loan went.",
    bands: "Press or drag to choose a month. Select a group to read it on its own scale.",
    depth: "One column for each month and group, built from dots of 0.1%. Drag or use the arrow keys to turn it. Select a column to read it. Compare exact heights in Bands or in the table."
  };
  box.append(canvas, labels);
  const field = cloud(canvas, dots.length, {tones: ["--late-0", "--late-1", "--late-2", "--late-3", "--late-4", "--rule", "--rule", "--rule"],
    onFrame: () => { if (view === "depth") write(); }, onLost: () => { flat(); }});
  function flat() { view = "bands"; tools.hidden = true; canvas.hidden = labels.hidden = true; host.dataset.view = "bands"; host.classList.add("river-on"); bandsView.isolate(alone); reading.hidden = true; note.textContent = notes.bands; }
  if (!field) { canvas.remove(); labels.remove(); }

  const noise = i => Math.abs(Math.sin(i * 12.9898) * 43758.5453) % 1;
  function plan() {
    const wide = width / bands.length, room = height - 84;
    let step = 14;
    while (step > 2 && Math.ceil(most / Math.floor(wide * .84 / step)) * step > room) step -= .25;
    const across = Math.floor(wide * .84 / step), scale = monthScale(width, months), tall = height - 38;
    const slice = Math.max(8, scale.gap * .86), count = Math.max(1, Math.round(slice / Math.sqrt(slice * tall / 1000)));
    const zoom = Math.min(width / (width < 640 ? 740 : 900), height / 400, 1.25);
    places = {wide, step, across, floor: height - 34, scale, tall, slice, count, zoom};
  }
  const column = (m, g) => [width / 2 + (m - (months.length - 1) / 2) * 66 * places.zoom, (g - (bands.length - 1) / 2) * 62 * places.zoom];
  const ground = () => height / 2 + 62 * places.zoom, layer = () => 9.5 * places.zoom;
  function where(m, g, k, order) {
    const {wide, step, across, floor, scale, tall, slice, count, zoom} = places;
    if (view === "dots") return [wide * (g + .5) + (k % across - (across - 1) / 2) * step, floor - (Math.floor(k / across) + .5) * step, 0, m === month ? step * .76 : 0];
    if (view === "bands") return [scale.x(m) + (order % count - (count - 1) / 2) * slice / count, 10 + tall - (Math.floor(order / count) + .5) * tall * count / 1000, 0,
      Math.min(slice / count, tall * count / 1000) * .9];
    const [x, z] = column(m, g), foot = 7 * zoom;
    return [x + (k % 5 - 2) * foot, ground() - (Math.floor(k / 25) + .5) * layer(), z + (Math.floor(k / 5) % 5 - 2) * foot, foot * 1.35];
  }
  function fill(goal, about) {
    dots.forEach(([m, g, k, order], i) => {
      goal.set(where(m, g, k, order), i * 4);
      about.set([g, g, m, noise(i + 1)], i * 4);
    });
  }
  function marks() {
    const group = hover?.group ?? alone ?? -1, near = hover?.month ?? -1;
    if (view === "depth") field.mark([hover?.group ?? -1, hover?.group === undefined ? near : -1, alone ?? 0, month]);
    else field.mark([group, -1, -1, -1]);
  }
  function say() {
    reading.hidden = view !== "depth";
    if (view === "depth") reading.textContent = `${monthName(months[month])} · ${bands[alone ?? 0].label} · ${format(rows[month][bands[alone ?? 0].key])}`;
  }
  function write() {
    if (view === "bands") return labels.replaceChildren();
    if (view === "dots") {
      const {wide, step, across, floor} = places;
      return labels.replaceChildren(...bands.map(({key, label}, g) => {
        const line = element("div", undefined, "stack" + (alone === g ? " chosen" : alone !== null ? " aside" : "")), value = element("b", format(rows[month][key])), name = element("span", label);
        line.style.cssText = `left:${wide * g}px;width:${wide}px`;
        value.style.top = floor - Math.ceil(amount(month, g) / across) * step - 30 + "px";
        name.style.top = floor + 6 + "px";
        line.append(value, name);
        return line;
      }));
    }
    const {zoom} = places, turned = field.camera[0], front = Math.cos(turned) >= 0 ? 1 : -1, side = Math.sin(turned) <= 0 ? 1 : -1;
    const tag = (text, x, z, className) => {
      const [left, top] = field.project(x, ground() + 6, z), node = element("span", text, className);
      node.style.transform = `translate(-50%, -50%) translate(${left}px, ${top}px)`;
      return node;
    };
    labels.replaceChildren(
      ...months.map((value, m) => tag(width < 640 ? shortMonth(value)[0] : shortMonth(value), column(m, 0)[0], front * 172 * zoom, m === month ? "current" : "")),
      // A phone has room for the chosen group only. The list beside the drawing names them all.
      ...bands.map(({label}, g) => width < 640 && (alone ?? 0) !== g ? "" : tag(width < 640 ? label.replace(" days", "") : label, width / 2 + side * (width < 640 ? 366 : 372) * zoom, column(0, g)[1], (alone ?? 0) === g ? "current" : "")));
  }
  function settle(time, extra = {}) {
    if (!field || !width) return;
    clearTimeout(waiting);
    host.dataset.view = view;
    host.classList.toggle("river-on", view === "bands" && !time);
    field.move(fill, {time, view: view === "depth" ? angle : [0, 0, 0], solid: view === "depth", ...extra});
    marks(); write(); say();
    if (view === "bands" && time) waiting = setTimeout(() => { if (view === "bands") host.classList.add("river-on"); }, field.busy ? time : 0);
  }
  function layout() {
    if (!box.clientWidth || !field) return;
    if (box.clientWidth === width && box.clientHeight === height) return;
    width = box.clientWidth; height = box.clientHeight;
    field.size(width, height);
    plan();
    settle(0);
  }
  const buttons = Object.keys(notes).map(name => {
    const button = element("button", name[0].toUpperCase() + name.slice(1));
    button.type = "button";
    button.addEventListener("click", () => show(name));
    return button;
  });
  tools.setAttribute("role", "group");
  tools.setAttribute("aria-label", "View of the shares");
  tools.append(...buttons);
  function show(name, save = true) {
    if (!field || tools.hidden) return;
    const before = view;
    view = name;
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", String(Object.keys(notes)[i] === name)));
    note.textContent = notes[name];
    if (name === "depth") { box.tabIndex = 0; box.setAttribute("role", "group"); box.setAttribute("aria-label", "Columns in depth. Arrow keys turn the view."); }
    else for (const key of ["tabindex", "role", "aria-label"]) box.removeAttribute(key);
    bandsView.isolate(name === "bands" ? alone : null);
    settle(before === name ? 0 : 1100);
    if (save) keepAddress("view", name);
  }
  // The nearest column or stack under the pointer.
  function find(event) {
    const area = box.getBoundingClientRect(), x = event.clientX - area.left, y = event.clientY - area.top;
    if (view === "dots") return {group: Math.min(bands.length - 1, Math.max(0, Math.floor(x / places.wide)))};
    let best = null;
    months.forEach((value, m) => bands.forEach((band, g) => {
      const [cx, z] = column(m, g), low = field.project(cx, ground(), z), top = field.project(cx, ground() - Math.ceil(amount(m, g) / 25) * layer(), z), reach = 21 * places.zoom;
      if (Math.abs(x - low[0]) > reach || y > low[1] + reach * .6 || y < top[1] - reach * .6) return;
      if (!best || low[2] > best.near) best = {near: low[2], month: m, group: g};
    }));
    return best;
  }
  const tokens = target => target ? [...(target.month === undefined ? [] : ["month:" + months[target.month]]), "group:" + bands[target.group].key] : [];
  let held = null;
  canvas.dataset.reads = "";
  canvas.addEventListener("pointerdown", event => {
    if (event.button) return;
    held = {x: event.clientX, y: event.clientY, angle: [...angle], moved: false};
    if (view === "depth") canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", event => {
    if (view === "depth" && held) {
      const dx = event.clientX - held.x, dy = event.clientY - held.y;
      if (Math.abs(dx) + Math.abs(dy) > 5) held.moved = true;
      if (held.moved) turn(held.angle[0] + dx * .007, held.angle[1] + dy * .005);
      return;
    }
    if (event.pointerType !== "touch") point(tokens(find(event)));
  });
  canvas.addEventListener("pointerleave", () => point([]));
  canvas.addEventListener("pointercancel", () => { held = null; });
  canvas.addEventListener("pointerup", event => {
    const drag = held?.moved, started = held;
    held = null;
    if (drag || !started) return;
    const target = find(event);
    if (!target) return;
    if (view === "depth") { onBand(target.group); onMonth(target.month); }
    else onBand(alone === target.group ? null : target.group);
  });
  function turn(yaw, pitch) {
    angle = [Math.min(1.35, Math.max(-1.35, yaw)), Math.min(1.25, Math.max(.12, pitch)), lens];
    field.turn(angle);
  }
  box.addEventListener("keydown", event => {
    const way = {ArrowLeft: [-.12, 0], ArrowRight: [.12, 0], ArrowUp: [0, .1], ArrowDown: [0, -.1]}[event.key];
    if (view !== "depth" || !way || event.target !== box) return;
    event.preventDefault();
    turn(angle[0] + way[0], angle[1] + way[1]);
  });
  onLink(list => {
    const group = bands.findIndex(band => band.key === linked(list, "group")), at = months.indexOf(linked(list, "month"));
    hover = {group: group < 0 ? undefined : group, month: at < 0 ? undefined : at};
    if (field && width) marks();
  });
  if (field) {
    new ResizeObserver(() => requestAnimationFrame(layout)).observe(box);
    const asked = new URLSearchParams(location.hash.slice(1)).get("view");
    view = notes[asked] ? asked : "dots";
    show(view, false);
  } else flat();
  return {
    pair: bandsView.pair,
    show,
    choose(value) {
      const before = month;
      month = value;
      bandsView.choose(value);
      if (!field || !width) return;
      if (view !== "dots") { marks(); write(); say(); if (view === "depth") field.turn(angle); return; }
      // Dots present in both months stay where they are. Only the difference inside each group appears or leaves.
      settle(before === value ? 0 : 650, {keep: i => { const [m, g, k] = dots[i]; return (m !== before && m !== value) || k < Math.min(amount(before, g), amount(value, g)); }});
    },
    isolate(value) {
      alone = value;
      if (view === "bands") bandsView.isolate(value);
      if (field && width) { marks(); write(); say(); }
    }
  };
}
