// Where one starting group stood a month later. Dots of 0.1% run along ribbons of the same width.
// A joint share stays one hatched ribbon with one stream and is never split.
import {element, mark, tween} from "./figures.js";
import {cloud} from "./cloud.js";

const tones = ["move-better", "move-same", "move-worse", "move-worst", "move-loss", "move-quiet", "move-joint", "move-joint"];
export function flow(host, {outcomes, label, table}) {
  const svg = mark("svg", {class: "flow-plot", role: "img", "aria-label": label, "aria-describedby": table});
  const defs = mark("defs"), hatch = mark("pattern", {id: "joint-hatch", width: 7, height: 7, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)"});
  hatch.append(mark("rect", {width: 7, height: 7, class: "hatch-ground"}), mark("rect", {width: 2.5, height: 7, class: "hatch-line"}));
  defs.append(hatch);
  const drawing = mark("g"), labels = element("div", undefined, "flow-labels"), canvas = element("canvas"), again = element("button", "Run again", "flow-again");
  const note = element("p", "One dot is 0.1% of the starting balance. Its speed carries no meaning.", "stage-note");
  labels.setAttribute("aria-hidden", "true");
  canvas.setAttribute("aria-hidden", "true");
  again.type = "button";
  svg.append(defs, drawing);
  const box = element("div", undefined, "flow");
  box.append(svg, canvas, labels);
  host.replaceChildren(box, again, note);
  const slot = 42, gap = 6, parts = item => item.value === null ? 0 : Math.round(item.value * 10);
  const field = cloud(canvas, Math.max(...outcomes.map(list => list.reduce((sum, item) => sum + parts(item), 0))),
    {tones: tones.map(name => "--" + name), onLost: plain});
  function plain() { canvas.hidden = again.hidden = note.hidden = true; box.classList.add("plain"); }
  if (!field) plain();
  let group = 0, shapes = new Map(), stop = () => {}, started = false, waiting = 0;
  const bar = value => Math.max(2.5, value * 2.5);
  // Every group uses one height, so a new choice does not move the page.
  const tall = Math.max(...outcomes.map(list => list.reduce((sum, item) => sum + Math.max(slot, item.value === null ? 0 : bar(item.value)) + gap, 0)));
  svg.style.height = tall + "px";
  // Ten dots fill 2.5 px of height at every size: the block is four steps squared wide.
  const step = () => svg.clientWidth < 420 ? 3.25 : 5, block = () => step() ** 2 * 4;
  function place(list) {
    const next = new Map();
    const used = list.reduce((sum, item) => sum + Math.max(slot, item.value === null ? 0 : bar(item.value)) + gap, -gap);
    let right = (tall - used) / 2, left = (tall - 250) / 2;
    for (const item of list) {
      const size = item.value === null ? 0 : bar(item.value), room = Math.max(slot, size), start = right + (room - size) / 2;
      next.set(item.key, {item, mid: right + room / 2, edges: [left, left + (item.value ?? 0) * 2.5, start, start + size]});
      left += (item.value ?? 0) * 2.5;
      right += room + gap;
    }
    return next;
  }
  function paint(next, wide, part) {
    const thick = block(), start = thick, end = wide - thick, bend = (end - start) * .5;
    const nodes = [mark("rect", {class: "flow-start", x: 0, y: (tall - 250) / 2, width: thick, height: 250, fill: `var(--late-${group})`})];
    for (const [key, {item, edges}] of next) {
      if (item.value === null) { nodes.push(mark("rect", {class: "flow-none", x: end + .5, y: next.get(key).mid - 10, width: thick - 1, height: 20})); continue; }
      const from = shapes.get(key)?.edges ?? [edges[0], edges[0], edges[2], edges[2]];
      const [a, b, c, d] = edges.map((value, i) => from[i] + (value - from[i]) * part);
      const path = `M${start} ${a}C${start + bend} ${a} ${end - bend} ${c} ${end} ${c}V${d}C${end - bend} ${d} ${start + bend} ${b} ${start} ${b}Z`;
      const fill = item.joint ? "url(#joint-hatch)" : `var(--${item.tone})`;
      nodes.push(mark("path", {class: "ribbon", d: path, fill}), mark("rect", {class: "flow-end", x: end, y: c, width: thick, height: Math.max(1, d - c), fill}));
    }
    drawing.replaceChildren(...nodes);
  }
  function stream(time) {
    const wide = svg.clientWidth;
    if (!field || !wide || !shapes.size) return;
    const gapOf = step(), across = gapOf * 4, thick = block(), top = (tall - 250) / 2, begin = [];
    field.size(wide, tall);
    field.move((goal, about) => {
      goal.fill(0);
      let i = 0;
      for (const {item, edges} of shapes.values()) {
        const many = parts(item), deep = Math.ceil(many / across) * gapOf, from = (edges[2] + edges[3] - deep) / 2;
        for (let k = 0; k < many; k++, i++) {
          begin.push([(i % across + .5) * gapOf, top + (Math.floor(i / across) + .5) * gapOf, 0, gapOf * .74]);
          goal.set([wide - thick + (k % across + .5) * gapOf, from + (Math.floor(k / across) + .5) * gapOf, 0, gapOf * .74], i * 4);
          about.set([item.joint ? 6 : tones.indexOf(item.tone), 0, 0, Math.abs(Math.sin((i + 1) * 78.233) * 43758.5453) % 1], i * 4);
        }
      }
    }, {time, flow: true, from: start => begin.forEach((spot, i) => start.set(spot, i * 4))});
  }
  function layout() {
    const wide = svg.clientWidth;
    if (!wide || !shapes.size) return;
    svg.setAttribute("viewBox", `0 0 ${wide} ${tall}`);
    paint(shapes, wide, 1);
    stream(0);
  }
  new ResizeObserver(() => requestAnimationFrame(layout)).observe(svg);
  // The first run waits until the drawing is in view.
  new IntersectionObserver(([entry], watch) => {
    if (!entry.isIntersecting) return;
    watch.disconnect();
    started = true;
    waiting = setTimeout(() => stream(2600), 250);
  }, {threshold: .4}).observe(svg);
  again.addEventListener("click", () => { clearTimeout(waiting); stream(2600); });
  return function choose(value) {
    stop();
    clearTimeout(waiting);
    const next = place(outcomes[value]);
    group = value;
    labels.replaceChildren(...[...next.values()].map(({item, mid}) => {
      const line = element("div", undefined, item.value === null ? "empty" : item.joint ? "joint" : "");
      line.style.transform = `translateY(calc(${mid}px - 50%))`;
      line.append(element("b", item.text), element("span", item.name));
      return line;
    }));
    const wide = svg.clientWidth;
    if (!wide || !shapes.size) { shapes = next; return layout(); }
    canvas.style.opacity = 0;
    stop = tween(part => {
      paint(next, wide, part);
      if (part < 1) return;
      shapes = next;
      canvas.style.opacity = 1;
      stream(started ? 2600 : 0);
    }, 260);
  };
}
