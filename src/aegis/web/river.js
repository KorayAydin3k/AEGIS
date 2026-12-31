// The five delinquency shares as bands over the published months. One band can be taken out and read on its own scale.
import {linked, onLink, point} from "./link.js";
import {count, element, mark, monthName, monthScale, pairMarks, pressMonths, shortMonth, tween} from "./figures.js";

// A curve that passes through every published point and never overshoots between two of them.
function curve(points) {
  const n = points.length, slope = [], tangent = [];
  if (n < 2) return "";
  for (let i = 0; i < n - 1; i++) slope.push((points[i + 1][1] - points[i][1]) / (points[i + 1][0] - points[i][0]));
  for (let i = 0; i < n; i++) {
    const before = slope[i - 1] ?? slope[i], after = slope[i] ?? slope[i - 1];
    tangent.push(before * after <= 0 ? 0 : 2 * before * after / (before + after));
  }
  let path = "";
  for (let i = 0; i < n - 1; i++) {
    const [x0, y0] = points[i], [x1, y1] = points[i + 1], third = (x1 - x0) / 3;
    path += `C${x0 + third} ${y0 + tangent[i] * third} ${x1 - third} ${y1 - tangent[i + 1] * third} ${x1} ${y1}`;
  }
  return path;
}

export function river(host, {months, bands, rows, format, table, label, onMonth, onBand}) {
  const svg = mark("svg", {class: "chart-plot river", role: "img", "aria-label": label, "aria-describedby": table});
  const grid = mark("g"), water = mark("g"), over = mark("g"), tip = element("div", undefined, "tip");
  tip.hidden = true;
  tip.setAttribute("aria-hidden", "true");
  svg.append(grid, water, over);
  host.classList.add("river-host");
  host.replaceChildren(svg, tip);
  const shapes = bands.map((band, k) => {
    const path = mark("path", {class: "band", fill: `var(--late-${k})`});
    water.append(path);
    return path;
  });
  // Months without all five shares cannot be stacked and stay open.
  const whole = months.map((month, i) => bands.every(({key}) => Number.isFinite(rows[i][key])));
  let chosen = months.length - 1, alone = null, pair = null, scale, height = 0, now = null, stop = () => {}, maximum = 100;

  function target() {
    if (alone !== null) {
      const highest = Math.max(...rows.map(row => row[bands[alone].key]).filter(Number.isFinite));
      maximum = [5, 10, 20, 25, 50, 100].find(size => size >= highest) ?? 100;
    } else maximum = 100;
    const y = value => 10 + (1 - value / maximum) * (height - 38);
    return months.map((month, i) => {
      let base = 0;
      return bands.map(({key}, k) => {
        const value = rows[i][key];
        if (alone !== null) return k === alone ? [y(0), y(value)] : k < alone ? [y(0), y(0)] : [y(value ?? 0), y(value ?? 0)];
        const low = base;
        base = Math.min(100, base + value);
        return [y(low), y(base)];
      });
    });
  }
  const usable = i => alone === null ? whole[i] : Number.isFinite(rows[i][bands[alone].key]);
  function paint() {
    shapes.forEach((shape, k) => {
      let path = "";
      for (let i = 0; i < months.length; i++) {
        if (!usable(i)) continue;
        const run = [];
        while (i < months.length && usable(i)) run.push(i++);
        const top = run.map(j => [scale.x(j), now[j][k][1]]), low = run.map(j => [scale.x(j), now[j][k][0]]).reverse();
        path += `M${top[0]}${curve(top)}L${low[0]}${curve(low)}Z`;
      }
      shape.setAttribute("d", path);
      shape.classList.toggle("aside", alone !== null && alone !== k);
    });
  }
  function dress() {
    const {x, left, right, gap} = scale, width = svg.clientWidth, y = value => 10 + (1 - value / maximum) * (height - 38);
    const lines = [], step = maximum / (maximum === 25 ? 5 : maximum === 100 ? 4 : 5);
    for (let level = 0; level <= maximum; level += step) lines.push(
      mark("line", {class: "grid", x1: left, x2: width - right, y1: y(level), y2: y(level)}),
      mark("text", {x: left - 10, y: y(level) + 4, "text-anchor": "end"}, count(level)));
    grid.replaceChildren(...lines);
    const nodes = months.map((month, i) => mark("text", {class: i === chosen ? "current" : "", x: x(i), y: height - 8, "text-anchor": "middle"},
      gap < 27 ? shortMonth(month)[0] : shortMonth(month)));
    nodes.push(...pairMarks(scale, pair, 10, height - 28), mark("line", {class: "index", x1: x(chosen), x2: x(chosen), y1: 0, y2: height - 28}));
    const flip = chosen > months.length / 2, end = target();
    bands.forEach(({key, label: name}, k) => {
      if (alone !== null && alone !== k) return;
      if (alone === k) months.forEach((month, i) => {
        if (Number.isFinite(rows[i][key])) nodes.push(mark("circle", {class: "point", cx: x(i), cy: end[i][k][1], r: i === chosen ? 5.5 : 3}));
      });
      if (usable(chosen)) {
        const [low, top] = end[chosen][k];
        if (alone === k) nodes.push(mark("text", {class: "band-value alone", x: x(chosen) + (flip ? -10 : 10), y: Math.max(26, top - 12),
          "text-anchor": flip ? "end" : "start"}, format(rows[chosen][key])));
        else if (low - top >= 16) nodes.push(mark("text", {class: "band-value on-" + k, x: x(chosen) + (flip ? -8 : 8), y: (low + top) / 2 + 5,
          "text-anchor": flip ? "end" : "start"}, format(rows[chosen][key])));
      }
      if (right > 60 && usable(months.length - 1)) {
        const [low, top] = end[months.length - 1][k];
        const text = mark("text", {class: "end band-name", x: width - right + 12, y: (low + top) / 2 + 4}, name);
        text.addEventListener("click", () => onBand(alone === k ? null : k));
        nodes.push(text);
      }
    });
    over.replaceChildren(...nodes);
  }
  function layout() {
    if (!svg.clientWidth) return;
    stop();
    height = svg.clientHeight;
    svg.setAttribute("viewBox", `0 0 ${svg.clientWidth} ${height}`);
    scale = monthScale(svg.clientWidth, months);
    now = target();
    paint();
    dress();
  }
  pressMonths(svg, offset => scale.place(offset), onMonth);
  svg.addEventListener("pointermove", event => {
    const box = svg.getBoundingClientRect(), i = scale.place(event.clientX - box.left), depth = event.clientY - box.top;
    const k = now[i].findIndex(([low, top]) => depth <= low && depth >= top);
    if (event.pointerType !== "touch") point(["month:" + months[i], ...(k < 0 ? [] : ["group:" + bands[k].key])]);
    tip.hidden = k < 0 || !usable(i) || event.pointerType === "touch";
    if (tip.hidden) return;
    tip.replaceChildren(element("b", format(rows[i][bands[k].key])), element("span", bands[k].label), element("span", monthName(months[i])));
    tip.style.transform = `translate(${Math.min(scale.x(i) + 12, box.width - 150)}px, ${Math.max(0, depth - 74)}px)`;
  });
  svg.addEventListener("pointerleave", () => { tip.hidden = true; point([]); });
  const near = mark("line", {class: "near"});
  svg.append(near);
  svg.dataset.reads = "";
  onLink(tokens => {
    const i = months.indexOf(linked(tokens, "month")), key = linked(tokens, "group");
    near.style.display = i < 0 || !scale ? "none" : "";
    if (i >= 0 && scale) for (const [name, value] of [["x1", scale.x(i)], ["x2", scale.x(i)], ["y1", 0], ["y2", height - 28]]) near.setAttribute(name, value);
    shapes.forEach((shape, k) => shape.classList.toggle("dim", Boolean(key) && alone === null && bands[k].key !== key));
  });
  new ResizeObserver(layout).observe(svg);
  return {
    choose(value) { chosen = value; if (now) dress(); },
    pair(value) { pair = value; if (now) dress(); },
    isolate(value) {
      alone = value;
      if (!now) return;
      stop();
      tip.hidden = true;
      const from = now, to = target();
      over.replaceChildren();
      grid.replaceChildren();
      stop = tween(part => {
        now = to.map((row, i) => row.map((edge, k) => edge.map((value, e) => from[i][k][e] + (value - from[i][k][e]) * part)));
        paint();
        if (part === 1) dress();
      });
    }
  };
}
