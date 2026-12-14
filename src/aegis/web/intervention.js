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
  const retry = el("button", "Retry");
  retry.hidden = true;
  save.disabled = true;
  tools.append(scope, reset, save, retry);
  panel.append(el("summary", "Economic Decision Simulator · SBA 2022"),
    el("p", "Hypothetical USD scenario · 36-month charge-offs. Both models use the same assumptions. Historical outcomes do not establish intervention effectiveness or realized savings."),
    controls, slider, tools, status, output,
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
    const max = Math.max(1, ...rows.flatMap(r => models.map(([id]) => Math.abs(r[id][mode].net_cents))));
    const buttons = rows.map((row, i) => {
      const button = el("button");
      button.className = "sim-band";
      button.append(el("strong", title(row)));
      for (const [id, name] of models) {
        const net = row[id][mode].net_cents;
        const track = el("span"), bar = el("i");
        track.className = "sim-track";
        track.setAttribute("aria-hidden", "true");
        const width = 50 * Math.abs(net) / max;
        bar.style.width = width + "%";
        bar.style.left = (net < 0 ? 50 - width : 50) + "%";
        bar.className = id;
        track.append(bar);
        button.append(el("span", name), track, el("b", usd(net)));
      }
      button.addEventListener("click", () => { selected = i; inspect(); });
      grid.append(button);
      return button;
    });
    function inspect() {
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
      status.textContent = title(row) + " · Logistic " + usd(row.logistic[mode].net_cents) +
        " · Boosting " + usd(row.boosting[mode].net_cents) + " · assumed success " +
        threshold(data.assumptions.conditional_success_bps);
    }
    inspect();
    output.replaceChildren(chart, focus);
    save.disabled = false;
  }

  function update() {
    const current = ++revision;
    clearTimeout(timer);
    controller?.abort();
    data = null;
    output.replaceChildren();
    save.disabled = true;
    retry.hidden = true;
    const payload = {capacity_sha256: digest, cost_cents: scaled(cost, 1e10),
      avoided_cents: scaled(avoided, 1e10), success_bps: scaled(rate, 10000)};
    for (const [input, value] of [[cost, payload.cost_cents], [avoided, payload.avoided_cents], [rate, payload.success_bps]]) {
      input.setAttribute("aria-invalid", String(value == null));
    }
    if (payload.success_bps != null) slider.value = String(payload.success_bps / 100);
    if (Object.values(payload).includes(null)) {
      status.textContent = "Enter USD 0–100,000,000 and success 0–100%, with at most two decimal places.";
      return;
    }
    status.textContent = "Updating scenario…";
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
        if (result.capacity_sha256 !== digest || result.currency !== "USD" ||
            result.rows.length !== 4 || a.conditional_success_bps !== payload.success_bps ||
            a.all_in_review_cost_cents !== payload.cost_cents ||
            a.avoided_loss_per_success_cents !== payload.avoided_cents) throw Error();
        data = result;
        render();
      } catch {
        if (current !== revision) return;
        data = null;
        status.textContent = "Scenario unavailable. Check the evidence or retry.";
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
    update();
  });
  retry.addEventListener("click", update);
  save.addEventListener("click", () => {
    if (!data) return;
    const a = el("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {type: "application/json"}));
    a.download = "sba-2022-intervention.json";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  });
  panel.addEventListener("toggle", () => { if (panel.open && !revision) update(); });
  return panel;
}
