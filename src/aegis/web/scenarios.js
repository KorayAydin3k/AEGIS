"use strict";
const get = id => document.getElementById(id);
const mode = get("mode");
const message = get("message");
const run = get("evaluate");
const results = get("results");
let revision = 0;
let pending = 0;

function node(tag, text) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  return item;
}

function invalidate() {
  revision++;
  results.hidden = true;
  message.textContent = "";
  run.disabled = pending > 0;
}

function editor(key, title) {
  const box = node("div");
  const tools = node("div");
  tools.className = "editor-tools";
  const label = node("label", title + " JSON");
  const text = node("textarea");
  label.htmlFor = text.id = key + "-json";
  text.rows = 13;
  text.spellcheck = false;
  text.placeholder = "Paste JSON, import a file or load the synthetic example.";
  const example = node("button", "Load example");
  example.setAttribute("aria-label", "Load example for " + title);
  const upload = node("label", "Import JSON");
  upload.className = "upload";
  const file = node("input");
  file.type = "file";
  file.accept = ".json,application/json";
  file.setAttribute("aria-label", "Import " + title + " JSON");
  upload.append(file);
  tools.append(label, example, upload);
  box.append(tools, text);
  get("editors").append(box);
  let version = 0;
  async function load(source) {
    const current = ++version;
    pending++;
    invalidate();
    try {
      const raw = await source();
      if (current === version) text.value = raw;
    } catch {
      if (current === version) message.textContent = title + " could not be loaded. Try again.";
    } finally {
      pending--;
      run.disabled = pending > 0;
    }
  }
  example.onclick = () => load(async () => {
    const response = await fetch("/api/v1/scenarios/examples/" + key);
    if (!response.ok) throw Error();
    return response.text();
  });
  file.onchange = () => {
    const selected = file.files[0];
    file.value = "";
    if (selected) load(() => selected.text());
  };
  text.oninput = () => { version++; invalidate(); };
  return {box, text};
}

const base = editor("base", "Base");
const stress = editor("stress", "Stress");
function switchMode() {
  invalidate();
  stress.box.hidden = get("pair-note").hidden = mode.value === "base";
  run.textContent = stress.box.hidden ? "Calculate expected loss" : "Compare scenarios";
}
mode.onchange = switchMode;
switchMode();

// Keep decimal strings exact, including sub-cent changes and large exposures.
function amount(value) {
  const [whole, decimals = ""] = value.split(".");
  const fraction = decimals.replace(/0+$/, "").padEnd(2, "0");
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") + "." + fraction;
}

function render(data) {
  const paired = Boolean(data.stress);
  get("context").textContent = data.as_of + " · " + data.currency + " · " + data.default_event;
  const totals = get("totals");
  const sources = get("sources");
  totals.replaceChildren();
  sources.replaceChildren();
  for (const [label, scenario] of [["Base", data.base || data], ["Stress", data.stress]]) {
    if (!scenario) continue;
    const card = node("div", label + " loss · TWD");
    card.append(node("b", amount(scenario.total_expected_loss)), node("small", "EAD " + amount(scenario.total_ead)));
    totals.append(card);
    sources.append(node("p", label + " · " + scenario.scenario_id + " · " + scenario.assumption_source));
  }
  if (paired) {
    const change = node("div", "Stress minus base · TWD");
    change.append(node("b", amount(data.total_change)));
    totals.append(change);
  }
  const headings = node("tr");
  const columns = paired ? ["Account", "Base loss", "Stress loss", "Change"] : ["Account", "PD", "LGD", "EAD", "Expected loss"];
  for (const label of columns) headings.append(node("th", label));
  results.querySelector("thead").replaceChildren(headings);
  const rows = data.accounts.map(item => {
    const row = node("tr");
    const id = node("th", item.account_id);
    id.scope = "row";
    row.append(id);
    const values = paired ? [item.base_expected_loss, item.stress_expected_loss, item.change].map(amount)
      : [item.pd, item.lgd, amount(item.ead), amount(item.expected_loss)];
    for (const value of values) row.append(node("td", value));
    return row;
  });
  results.querySelector("tbody").replaceChildren(...rows);
  results.hidden = false;
}

run.onclick = async () => {
  invalidate();
  const current = revision;
  const payload = {base_json: base.text.value};
  if (!stress.box.hidden) payload.stress_json = stress.text.value;
  run.disabled = true;
  message.textContent = "Evaluating assumptions…";
  try {
    const response = await fetch("/api/v1/scenarios/evaluate", {
      method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
    });
    const data = await response.json();
    if (current !== revision) return;
    if (!response.ok) {
      message.textContent = typeof data.detail === "string" ? data.detail : "Check the submitted assumptions.";
      return;
    }
    render(data);
    message.textContent = "Calculated for " + data.accounts.length + " accounts.";
    results.scrollIntoView({block: "nearest"});
  } catch {
    if (current === revision) message.textContent = "Calculation unavailable. Try again.";
  } finally {
    if (current === revision) run.disabled = false;
  }
};
