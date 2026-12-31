// Shared drawing parts. They draw published values only and never print an interpolated number.
import {linked, onLink, point} from "./link.js";
const SVG = "http://www.w3.org/2000/svg";
export function element(name, text, className) {
  const node = document.createElement(name);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}
export function mark(name, attributes = {}, text) {
  const node = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}
export const count = value => new Intl.NumberFormat("en-US").format(value);
const date = value => new Date(value + "-01T00:00:00Z");
export const monthName = value => new Intl.DateTimeFormat("en-US", {month: "long", year: "numeric", timeZone: "UTC"}).format(date(value));
export const shortMonth = value => new Intl.DateTimeFormat("en-US", {month: "short", timeZone: "UTC"}).format(date(value));

// Move shapes between two published states. Readers who ask for less motion get the end state at once.
export function tween(step, duration = 420) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden) { step(1); return () => {}; }
  const start = performance.now();
  let frame = requestAnimationFrame(function run(now) {
    const part = Math.min(1, Math.max(0, (now - start) / duration));
    step(1 - (1 - part) ** 3);
    if (part < 1) frame = requestAnimationFrame(run);
  });
  return () => cancelAnimationFrame(frame);
}

// Move the same things to new places with a view transition. name(node) gives the identity that is kept.
let current = null;
export function morph(update, list, name) {
  if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches || document.hidden) return update();
  const root = document.documentElement, tag = () => list().forEach(node => { node.style.viewTransitionName = name(node); });
  root.classList.add("morphing");
  tag();
  const change = document.startViewTransition(() => { update(); tag(); });
  current = change;
  change.ready.catch(() => {});
  change.finished.catch(() => {}).finally(() => {
    // A newer move keeps its own names.
    if (current !== change) return;
    list().forEach(node => { node.style.viewTransitionName = ""; });
    root.classList.remove("morphing");
  });
}

// Every time chart and the timeline share these margins, so one month sits on one vertical line.
export const inset = width => width < 640 ? [30, 14] : [40, 112];
export function monthScale(width, months) {
  const [left, right] = inset(width), gap = (width - left - right) / Math.max(1, months.length - 1);
  return {left, right, gap, x: i => left + gap * i,
    place: offset => Math.min(months.length - 1, Math.max(0, Math.round((offset - left) / gap)))};
}

// Press or drag selects a month. Hovering never does.
export function pressMonths(svg, place, choose) {
  let held = false;
  svg.addEventListener("pointerdown", event => {
    if (event.button) return;
    held = true;
    svg.setPointerCapture(event.pointerId);
    choose(place(event.clientX - svg.getBoundingClientRect().left));
  });
  svg.addEventListener("pointermove", event => { if (held) choose(place(event.clientX - svg.getBoundingClientRect().left)); });
  for (const end of ["pointerup", "pointercancel"]) svg.addEventListener(end, () => { held = false; });
}

export function pairMarks({x}, pair, top, bottom) {
  return (pair || []).flatMap((i, n) => [
    mark("line", {class: "pair-line", x1: x(i), x2: x(i), y1: top, y2: bottom}),
    mark("text", {class: "pair-name", x: x(i) + 5, y: top + 11}, n ? "B" : "A")]);
}

// The month, and the two compared months, live in the address so a view can be shared.
export function readAddress(months) {
  const values = new URLSearchParams(location.hash.slice(1)), index = name => months.indexOf(values.get(name));
  const from = index("from"), to = index("to");
  return {month: index("month"), pair: from < 0 || to < 0 ? null : [from, to]};
}
export function writeAddress(months, month, pair) {
  const values = new URLSearchParams(location.hash.includes("=") ? location.hash.slice(1) : "");
  values.set("month", months[month]);
  for (const name of ["from", "to", "play"]) values.delete(name);
  if (pair) { values.set("from", months[pair[0]]); values.set("to", months[pair[1]]); }
  history.replaceState(history.state, "", "#" + values);
}
export function keepAddress(name, value) {
  const values = new URLSearchParams(location.hash.includes("=") ? location.hash.slice(1) : "");
  if (value === null) values.delete(name); else values.set(name, value);
  history.replaceState(history.state, "", "#" + values);
}

export function timeline(host, {months, label, month, pair = null, comparable = false, onMonth, onPair}) {
  host.classList.add("timeline");
  const name = element("output", "", "timeline-month"), play = element("button", "Play", "timeline-play"), tools = element("div", undefined, "timeline-tools");
  name.id = "kpi-month";
  play.type = "button";
  play.setAttribute("aria-pressed", "false");
  tools.append(name, play);
  const ruler = element("div", undefined, "timeline-ruler"), ticks = mark("svg", {"aria-hidden": "true"});
  const range = (text, className, value) => {
    const input = element("input", undefined, className);
    Object.assign(input, {type: "range", min: 0, max: months.length - 1, step: 1, value});
    input.setAttribute("aria-label", text);
    input.setAttribute("aria-valuetext", monthName(months[value]));
    return input;
  };
  const cursor = range(label, "timeline-cursor", month);
  cursor.id = "month";
  name.htmlFor = "month";
  ruler.append(ticks, cursor);
  let handles = [], timer = 0;
  if (comparable) {
    const compare = element("button", "Compare two months", "timeline-compare");
    compare.type = "button";
    tools.append(compare);
    const start = pair || [Math.min(1, months.length - 1), months.length - 1];
    handles = [range("Baseline month on the timeline", "timeline-pair a", start[0]), range("Comparison month on the timeline", "timeline-pair b", start[1])];
    ruler.append(...handles);
    const report = on => {
      compare.setAttribute("aria-pressed", String(on));
      host.classList.toggle("comparing", on);
      handles.forEach(handle => { handle.hidden = !on; });
      pair = on ? handles.map(handle => handle.valueAsNumber) : null;
      draw();
      onPair(pair);
    };
    compare.addEventListener("click", () => report(compare.getAttribute("aria-pressed") !== "true"));
    handles.forEach(handle => handle.addEventListener("input", () => {
      handle.setAttribute("aria-valuetext", monthName(months[handle.valueAsNumber]));
      report(true);
    }));
    compare.setAttribute("aria-pressed", String(Boolean(pair)));
    host.classList.toggle("comparing", Boolean(pair));
    handles.forEach(handle => { handle.hidden = !pair; });
  }
  host.replaceChildren(tools, ruler);
  function draw() {
    const width = ruler.clientWidth;
    if (!width) return;
    const scale = monthScale(width, months), chosen = cursor.valueAsNumber, nodes = [];
    ruler.style.setProperty("--left", scale.left + "px");
    ruler.style.setProperty("--right", scale.right + "px");
    const height = pair ? 78 : 52;
    ticks.setAttribute("viewBox", `0 0 ${width} ${height}`);
    ticks.style.height = ruler.style.height = height + "px";
    nodes.push(mark("line", {class: "tick-base", x1: scale.left, x2: scale.x(months.length - 1), y1: 26, y2: 26}));
    months.forEach((value, i) => {
      nodes.push(mark("line", {class: i === chosen ? "tick current" : "tick", x1: scale.x(i), x2: scale.x(i), y1: 26, y2: i === chosen ? 4 : 16}),
        mark("text", {class: i === chosen ? "current" : "", x: scale.x(i), y: 44, "text-anchor": "middle"},
          scale.gap < 27 ? shortMonth(value)[0] : shortMonth(value)));
      if (i < months.length - 1) for (let part = 1; part < 4; part++) {
        const x = scale.x(i) + scale.gap * part / 4;
        nodes.push(mark("line", {class: "tick minor", x1: x, x2: x, y1: 26, y2: 22}));
      }
    });
    if (pair) {
      const [a, b] = pair.map(scale.x);
      nodes.push(mark("line", {class: "pair-span", x1: a, x2: b, y1: 63, y2: 63}));
    }
    if (near >= 0 && near !== chosen) nodes.push(mark("circle", {class: "tick-near", cx: scale.x(near), cy: 9, r: 5}));
    ticks.replaceChildren(...nodes);
  }
  let near = -1;
  onLink(tokens => {
    const next = months.indexOf(linked(tokens, "month"));
    if (next !== near) { near = next; draw(); }
  });
  ruler.dataset.reads = "";
  ruler.addEventListener("pointermove", event => {
    if (event.pointerType !== "touch") point(["month:" + months[monthScale(ruler.clientWidth, months).place(event.clientX - ruler.getBoundingClientRect().left)]]);
  });
  ruler.addEventListener("pointerleave", () => point([]));
  function show(value, tell = true) {
    cursor.value = value;
    cursor.setAttribute("aria-valuetext", monthName(months[value]));
    name.textContent = monthName(months[value]);
    draw();
    if (tell) onMonth(value);
  }
  function stop() {
    clearInterval(timer);
    timer = 0;
    play.textContent = "Play";
    play.setAttribute("aria-pressed", "false");
  }
  play.addEventListener("click", () => {
    if (timer) return stop();
    play.textContent = "Pause";
    play.setAttribute("aria-pressed", "true");
    show(cursor.valueAsNumber === months.length - 1 ? 0 : cursor.valueAsNumber + 1);
    timer = setInterval(() => {
      show(cursor.valueAsNumber + 1);
      if (cursor.valueAsNumber === months.length - 1) stop();
    }, 1100);
  });
  cursor.addEventListener("input", () => { stop(); show(cursor.valueAsNumber); });
  new ResizeObserver(draw).observe(ruler);
  show(month, false);
  return {
    choose(value) { if (value !== cursor.valueAsNumber) { stop(); show(value); } },
    compare(next) {
      handles.forEach((handle, i) => { handle.value = next[i]; handle.setAttribute("aria-valuetext", monthName(months[next[i]])); handle.hidden = false; });
      host.querySelector(".timeline-compare").setAttribute("aria-pressed", "true");
      host.classList.add("comparing");
      pair = next;
      draw();
    }
  };
}

// One time chart. Missing and withheld values leave a gap.
export function strip(host, {months, table, label, onMonth}) {
  const svg = mark("svg", {class: "chart-plot", role: "img", "aria-label": label, "aria-describedby": table});
  host.replaceChildren(svg);
  let view = {series: [], maximum: 1, step: 1}, chosen = 0, pair = null, scale;
  pressMonths(svg, offset => scale.place(offset), onMonth);
  function render() {
    const width = svg.clientWidth, height = svg.clientHeight;
    if (!width) return;
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    scale = monthScale(width, months);
    const {x, left, right, gap} = scale, y = value => 12 + (1 - value / view.maximum) * (height - 40), nodes = [];
    for (let level = 0; level <= view.maximum; level += view.step) {
      nodes.push(mark("line", {class: "grid", x1: left, x2: width - right, y1: y(level), y2: y(level)}),
        mark("text", {x: left - 10, y: y(level) + 4, "text-anchor": "end"}, count(level)));
    }
    nodes.push(...pairMarks(scale, pair, 2, height - 26), mark("line", {class: "index", x1: x(chosen), x2: x(chosen), y1: 0, y2: height - 26}));
    months.forEach((month, i) => nodes.push(mark("text", {class: i === chosen ? "current" : "", x: x(i), y: height - 8, "text-anchor": "middle"},
      gap < 27 ? shortMonth(month)[0] : shortMonth(month))));
    const ends = [];
    for (const {values, name, className = "", bars} of view.series) {
      if (bars) {
        const wide = Math.min(12, gap * .5);
        values.forEach((value, i) => { if (Number.isFinite(value)) nodes.push(mark("rect", {class: "bar-mark" + (i === chosen ? " current" : ""),
          x: x(i) - wide / 2, y: y(value), width: wide, height: y(0) - y(value)})); });
        continue;
      }
      let path = "";
      const points = [];
      values.forEach((value, i) => {
        if (!Number.isFinite(value)) return;
        path += (Number.isFinite(values[i - 1]) ? "L" : "M") + x(i) + " " + y(value);
        points.push(mark("circle", {class: "point " + className, cx: x(i), cy: y(value), r: i === chosen ? 5.5 : 3}));
      });
      nodes.push(mark("path", {class: "line " + className, d: path}), ...points);
      if (name && right > 60 && Number.isFinite(values.at(-1))) ends.push([y(values.at(-1)), name, className]);
    }
    ends.sort((a, b) => a[0] - b[0]).forEach((end, i) => {
      if (i) end[0] = Math.max(end[0], ends[i - 1][0] + 15);
      nodes.push(mark("text", {class: "end " + end[2], x: width - right + 12, y: end[0] + 4}, end[1]));
    });
    svg.replaceChildren(...nodes, over);
    peek();
  }
  // The reading follows the pointer and stops at published months only.
  const over = mark("g", {class: "peek"});
  let near = -1;
  function peek() {
    over.replaceChildren();
    if (near < 0 || !scale) return;
    const height = svg.clientHeight, x = scale.x(near), y = value => 12 + (1 - value / view.maximum) * (height - 40), flip = near > months.length / 2, tags = [];
    over.append(mark("line", {class: "near", x1: x, x2: x, y1: 0, y2: height - 26}));
    for (const {values, format = count, className = ""} of view.series) {
      const value = values[near], known = Number.isFinite(value);
      if (known) over.append(mark("circle", {class: "near-point " + className, cx: x, cy: y(value), r: 6}));
      tags.push([known ? y(value) + 5 : height - 34, format(value), className]);
    }
    tags.sort((a, b) => a[0] - b[0]).forEach((tag, i) => {
      if (i) tag[0] = Math.max(tag[0], tags[i - 1][0] + 17);
      over.append(mark("text", {class: "near-value " + tag[2], x: x + (flip ? -12 : 12), y: Math.max(14, tag[0]), "text-anchor": flip ? "end" : "start"}, tag[1]));
    });
  }
  onLink(tokens => {
    const next = months.indexOf(linked(tokens, "month"));
    if (next !== near) { near = next; peek(); }
  });
  svg.dataset.reads = "";
  svg.addEventListener("pointermove", event => {
    if (scale && event.pointerType !== "touch") point(["month:" + months[scale.place(event.clientX - svg.getBoundingClientRect().left)]]);
  });
  svg.addEventListener("pointerleave", () => point([]));
  new ResizeObserver(render).observe(svg);
  return {
    draw(next) { view = next; if (next.label) svg.setAttribute("aria-label", next.label); render(); },
    choose(value) { chosen = value; render(); },
    pair(value) { pair = value; render(); }
  };
}
