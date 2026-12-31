// Shared direct controls. Each one works on an existing select or repeats published figures that stand beside it as text.
import {element} from "./figures.js";
import {cloud} from "./cloud.js";
import "./link.js";

// A gauge over the options of a select. Moving it previews the option, releasing it makes the choice.
export function gauge(select, host, {label, reversed = false, ticks = false}) {
  const box = element("div", undefined, "gauge"), range = element("input"), readout = element("output"), marks = element("div", undefined, "gauge-ticks");
  if (ticks) box.classList.add("stops");
  range.type = "range";
  range.min = 0;
  range.setAttribute("aria-label", label);
  marks.setAttribute("aria-hidden", "true");
  box.append(readout, range, marks);
  host.append(box);
  const option = () => select.options[reversed ? select.options.length - 1 - range.value : range.value];
  function preview() {
    readout.textContent = option()?.text ?? "";
    range.setAttribute("aria-valuetext", readout.textContent);
  }
  function sync() {
    const last = select.options.length - 1;
    box.hidden = last < 1;
    if (last < 1) return;
    range.max = last;
    range.disabled = select.disabled;
    range.value = reversed ? last - select.selectedIndex : select.selectedIndex;
    const names = Array.from(select.options, item => item.text);
    if (reversed) names.reverse();
    marks.replaceChildren(...(ticks ? names : [names[0], names.at(-1)]).map(name => element("span", name)));
    box.style.setProperty("--stops", last);
    preview();
  }
  range.addEventListener("input", preview);
  range.addEventListener("change", () => {
    option().selected = true;
    select.dispatchEvent(new Event("change"));
  });
  select.addEventListener("change", sync);
  new MutationObserver(sync).observe(select, {childList: true, attributes: true, attributeFilter: ["disabled"]});
  sync();
}

// One published interval against zero. The sentence beside it holds the same three figures.
export function interval(host, {low, value, high, format}) {
  const span = Math.max(high, 0) - Math.min(low, 0), start = Math.min(low, 0) - span * .12, wide = span * 1.24;
  const place = number => (number - start) / wide * 100 + "%";
  const box = element("div", undefined, "interval"), band = element("i"), point = element("b"), zero = element("em", "0");
  box.setAttribute("aria-hidden", "true");
  band.style.left = place(low);
  band.style.width = (high - low) / wide * 100 + "%";
  point.style.left = place(value);
  zero.style.left = place(0);
  box.append(zero, band, point, ...[low, value, high].map((number, i) => {
    const text = element("span", format(number), i === 1 ? "middle" : undefined);
    text.style.left = place(number);
    return text;
  }));
  host.replaceChildren(box);
}

// One dot for every recorded default. Both counts are published beside the drawing.
export function field(host, inside, outside) {
  const box = element("div", undefined, "field-dots"), canvas = element("canvas"), tools = element("div", undefined, "stage-tools"), all = inside + outside;
  canvas.setAttribute("aria-hidden", "true");
  box.append(canvas);
  host.replaceChildren(tools, box);
  const drawing = cloud(canvas, all, {tones: ["--gold", "--late-1", "--late-1", "--late-1", "--late-1", "--late-1", "--late-1", "--late-1"], onLost: () => host.closest("figure").hidden = true});
  if (!drawing) { host.closest("figure").hidden = true; return; }
  let split = true, wide = 0;
  // A fixed shuffle spreads the captured defaults over the joint field.
  const place = Array.from({length: all}, (_, i) => i);
  for (let i = all - 1, seed = 7; i > 0; i--) { seed = seed * 16807 % 2147483647; const j = seed % (i + 1); [place[i], place[j]] = [place[j], place[i]]; }
  function draw(time) {
    if (!wide) return;
    const step = Math.min(9, wide / 48), across = Math.floor(wide / step), gap = split ? step * 2 : 0, first = Math.ceil(inside / across) * step + gap;
    drawing.move((goal, about) => {
      for (let i = 0; i < all; i++) {
        const k = split ? (i < inside ? i : i - inside) : place[i], top = split && i >= inside ? first : 0;
        goal.set([(k % across + .5) * step, top + (Math.floor(k / across) + .5) * step, 0, step * .74], i * 4);
        about.set([i < inside ? 0 : 1, 0, 0, (i * .618) % 1], i * 4);
      }
    }, {time});
  }
  for (const [name, value] of [["All defaults", false], ["By review outcome", true]]) {
    const button = element("button", name);
    button.type = "button";
    button.setAttribute("aria-pressed", String(value));
    button.addEventListener("click", () => {
      split = value;
      [...tools.children].forEach(item => item.setAttribute("aria-pressed", String(item === button)));
      draw(1200);
    });
    tools.append(button);
  }
  tools.setAttribute("role", "group");
  tools.setAttribute("aria-label", "Arrangement of the defaults");
  new ResizeObserver(() => requestAnimationFrame(() => {
    if (!box.clientWidth || box.clientWidth === wide) return;
    wide = box.clientWidth;
    const step = Math.min(9, wide / 48), across = Math.floor(wide / step), tall = (Math.ceil(inside / across) + Math.ceil(outside / across) + 2) * step;
    box.style.height = tall + "px";
    drawing.size(wide, tall);
    draw(0);
  })).observe(box);
}
