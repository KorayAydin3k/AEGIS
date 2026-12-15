import { decisionReceipt } from "./decision-receipt.js";
import { signedScale, usdTick } from "./signed-scale.js";

// All monetary results and thresholds come from the verified SBA scenario engine.
const money = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
const usd = cents => money.format(cents / 100);
const models = [["logistic", "Logistic"], ["boosting", "Boosting"]];
const threshold = x => x == null ? "Unattainable" : (x / 100).toFixed(2) + "%";
function scaled(input, max) {
  const value = input.value.trim();
  if (!/^\d+(?:\.\d{1,2})?$/.test(value)) return null;
  const [whole, fraction = ""] = value.split(".");
  const n = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  return n <= max ? n : null;
}

export function interventionPanel(digest, el, table) {
  const panel = el("details");
  panel.id = "intervention";
  const controls = el("div"), tools = el("div"), output = el("div"), status = el("p");
  controls.className = "sim-inputs";
  tools.className = "sim-tools";
  status.setAttribute("role", "status");
  function amount(title, initial) {
    const label = el("label", title), input = el("input");
    input.inputMode = "decimal";
    input.maxLength = 12;
    input.defaultValue = initial;
    label.append(input);
    controls.append(label);
    return input;
  }
  const cost = amount("All-in cost per review (USD)", "50");
  const avoided = amount("Loss avoided per success (USD)", "10000");
  const rate = amount("Success among captured cases (%)", "10");
  const slider = el("input");
  slider.type = "range";
  slider.min = "0"; slider.max = "100"; slider.step = "0.01"; slider.value = "10";
  slider.setAttribute("aria-label", "Adjust intervention success percentage");
  const scope = el("select");
  scope.setAttribute("aria-label", "Review scope");
  scope.add(new Option("Additional reviews", "marginal"));
  scope.add(new Option("Entire queue", "total"));
  const reset = el("button", "Reset example"), save = el("button", "Export JSON");
  const receipt = el("button", "Export selection");
  receipt.title = "Download this budget, assumptions, model results and source fingerprints as JSON";
  save.title = "Download the full scenario for all budgets";
  const retry = el("button", "Retry");
  retry.hidden = true;
  receipt.disabled = save.disabled = true;
  const hold = el("button", "Hold scale");
  hold.type = "button";
  hold.setAttribute("aria-pressed", "false");
  let floor = 0, currentLimit = 0;
  hold.disabled = true;
  hold.addEventListener("click", () => {
    floor = floor ? 0 : currentLimit;
    hold.setAttribute("aria-pressed", String(Boolean(floor)));
    render();
  });
  const assumptions = el("div"), sensitivity = el("div"), actions = el("div");
  assumptions.className = "sim-assumptions";
  sensitivity.className = "sim-sensitivity";
  actions.className = "sim-actions";
  actions.append(reset, save, receipt, retry);
  sensitivity.append(el("span", "Success rate"), el("span", "0%"), slider, el("span", "100%"));
  assumptions.append(controls, sensitivity);
  hold.title = "Keep the current range across scenarios. Larger values expand the scale.";
  tools.append(el("span", "Review scope"), scope, hold, actions);
  status.className = "sim-status";
  status.setAttribute("aria-atomic", "true");
  function message(text) {
    status.className = "sim-status";
    status.textContent = text;
  }
  panel.append(el("summary", "Economic Decision Simulator · SBA 2022"),
    el("p", "Hypothetical USD scenario · 36-month charge-offs. Both models use the same assumptions. Historical outcomes do not establish intervention effectiveness or realized savings."),
    assumptions, tools, status, output,
    el("p", "Expected savings = captured cases × success probability × loss avoided per success. Net value subtracts the cost of every review. Break-even is rounded up to the next 0.01 percentage point. Unattainable means even 100% success cannot cover costs."));
  let data, timer, controller, revision = 0, selected = 2;

  function render() {
    if (!data) return;
    const mode = scope.value, marginal = mode === "marginal";
    const rows = data.rows;
    const title = row => marginal ? row.from_percent + "% → " + row.to_percent + "%" : row.to_percent + "%";
    const chart = el("figure"), grid = el("div"), focus = el("div");
    chart.append(el("figcaption", (marginal ? "Additional" : "Cumulative") +
      " net value · USD · select a budget to inspect"), grid);
    const values = rows.flatMap(r => models.map(([id]) => r[id][mode].net_cents));
    const scale = signedScale(values, floor);
    currentLimit = scale.limit;
    if (floor) floor = currentLimit;
    hold.disabled = false;
    const axis = el("div"), ruler = el("div"), readout = el("div");
    axis.className = "sim-axis";
    ruler.className = "sim-ruler";
    readout.className = "sim-readout";
    readout.id = "sim-preview";
    const note = el("span", floor ? "Held · expands if needed" : "Auto scale");
    const ticks = scale.ticks.map(v => el("span", usdTick(v)));
    ruler.append(...ticks);
    axis.append(el("span", "Review budget"), ruler, note);
    grid.append(axis);
    chart.append(readout);
    function preview(i) {
      const row = rows[i];
      const parts = models.map(([id, name]) => {
        const x = row[id][mode];
        return name + " · " + x.captured + " cases · break-even " + threshold(x.break_even_bps);
      });
      readout.replaceChildren(el("strong", title(row)), ...parts.map(part => el("span", part)));
    }
    const buttons = rows.map((row, i) => {
      const button = el("button");
      button.className = "sim-band";
      button.type = "button";
      button.setAttribute("aria-describedby", readout.id);
      button.addEventListener("focus", () => preview(i));
      button.addEventListener("pointerenter", () => preview(i));
      button.addEventListener("pointerleave", () => {
        const focused = buttons.indexOf(document.activeElement);
        preview(focused < 0 ? selected : focused);
      });
      button.addEventListener("blur", () => preview(selected));
      button.addEventListener("keydown", event => {
        const step = {ArrowUp: -1, ArrowDown: 1}[event.key];
        if (!step) return;
        event.preventDefault();
        buttons[(i + step + rows.length) % rows.length].focus();
      });
      button.append(el("strong", title(row)));
      for (const [id, name] of models) {
        const net = row[id][mode].net_cents;
        const track = el("span"), bar = el("i");
        track.className = "sim-track";
        track.setAttribute("aria-hidden", "true");
        const {width, left} = scale.bar(net);
        bar.style.width = width + "%";
        bar.style.left = left + "%";
        bar.className = id;
        track.append(bar);
        button.append(el("span", name), track, el("b", usd(net)));
      }
      button.addEventListener("click", () => { selected = i; inspect(); });
      grid.append(button);
      return button;
    });
    function inspect() {
      preview(selected);
      buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(i === selected)));
      const row = rows[selected];
      const wrap = table(title(row) + " · " + row.boosting[mode].reviews.toLocaleString("en-US") +
        " reviews per model", ["Model", "Cases", "Review cost", "Expected savings", "Net value", "Break-even", "Costs covered"],
        models.map(([id, name]) => {
          const r = row[id][mode];
          return [name, r.captured, usd(r.cost_cents), usd(r.expected_savings_cents),
            usd(r.net_cents), threshold(r.break_even_bps), r.covers_cost ? "Yes" : "No"];
        }));
      wrap.tabIndex = 0;
      wrap.setAttribute("role", "region");
      wrap.setAttribute("aria-label", "Selected budget results");
      focus.replaceChildren(wrap);
      const selection = el("div");
      selection.append(el("span", marginal ? "Additional reviews" : "Entire queue"),
        el("strong", title(row)), el("small", row.boosting[mode].reviews.toLocaleString("en-US") +
          " reviews per model · " + threshold(data.assumptions.conditional_success_bps) + " success"));
      const results = models.map(([id, name]) => {
        const r = row[id][mode], cell = el("div");
        cell.className = "sim-" + id;
        cell.append(el("span", name + " · net value"), el("strong", usd(r.net_cents)),
          el("small", (r.covers_cost ? "Costs covered" : "Costs not covered") +
            " · Break-even " + threshold(r.break_even_bps)));
        return cell;
      });
      status.className = "sim-status sim-comparison";
      status.replaceChildren(selection, ...results);
    }
    inspect();
    output.replaceChildren(chart, focus);
    receipt.disabled = save.disabled = false;
  }

  function update() {
    const current = ++revision;
    clearTimeout(timer);
    controller?.abort();
    data = null;
    output.replaceChildren();
    hold.disabled = true;
    receipt.disabled = save.disabled = true;
    retry.hidden = true;
    const payload = {capacity_sha256: digest, cost_cents: scaled(cost, 1e10),
      avoided_cents: scaled(avoided, 1e10), success_bps: scaled(rate, 10000)};
    for (const [input, value] of [[cost, payload.cost_cents], [avoided, payload.avoided_cents], [rate, payload.success_bps]]) {
      input.setAttribute("aria-invalid", String(value == null));
    }
    if (payload.success_bps != null) slider.value = String(payload.success_bps / 100);
    slider.setAttribute("aria-valuetext", threshold(Math.round(Number(slider.value) * 100)));
    if (Object.values(payload).includes(null)) {
      message("Enter USD 0–100,000,000 and success 0–100%, with at most two decimal places.");
      return;
    }
    message("Updating scenario…");
    timer = setTimeout(async () => {
      controller = new AbortController();
      try {
        const response = await fetch("/api/v1/scenarios/sba-2022-intervention", {
          method: "POST", signal: controller.signal, headers: {"Content-Type": "application/json"},
          body: JSON.stringify(payload)
        });
        if (!response.ok) throw Error();
        const result = await response.json();
        if (current !== revision) return;
        const a = result.assumptions;
        if (result.research_id !== "sba-intervention-2022" || result.horizon_months !== 36 ||
            !/^[a-f0-9]{64}$/.test(result.parent_report_sha256) ||
            result.capacity_sha256 !== digest || result.currency !== "USD" ||
            result.rows.length !== 4 || a.conditional_success_bps !== payload.success_bps ||
            a.all_in_review_cost_cents !== payload.cost_cents ||
            a.avoided_loss_per_success_cents !== payload.avoided_cents) throw Error();
        data = result;
        render();
      } catch {
        if (current !== revision) return;
        data = null;
        message("Scenario unavailable. Check the evidence or retry.");
        retry.hidden = false;
      }
    }, 180);
  }
  controls.addEventListener("input", update);
  slider.addEventListener("input", () => { rate.value = slider.value; update(); });
  scope.addEventListener("change", render);
  reset.addEventListener("click", () => {
    for (const input of [cost, avoided, rate]) input.value = input.defaultValue;
    scope.value = "marginal";
    selected = 2;
    floor = 0;
    hold.setAttribute("aria-pressed", "false");
    update();
  });
  retry.addEventListener("click", update);
  function download(payload, filename) {
    const a = el("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], {type: "application/json"}));
    a.download = filename;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  }
  save.addEventListener("click", () => {
    if (data) download(data, "sba-2022-intervention.json");
  });
  receipt.addEventListener("click", () => {
    if (!data) return;
    const snapshot = decisionReceipt(data, selected, scope.value);
    const {scope: mode, from_percent: start, to_percent: end} = snapshot.selection;
    download(snapshot, `sba-2022-${mode}-${start}-${end}.json`);
  });
  panel.addEventListener("toggle", () => { if (panel.open && !revision) update(); });
  return panel;
}
