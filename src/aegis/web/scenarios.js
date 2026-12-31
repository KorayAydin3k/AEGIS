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
  if (get("copy-base")) updateCopy();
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
  const heading = node("h3", title + " case");
  tools.append(heading, example, upload);
  const fields = node("div");
  fields.className = "loss-fields";
  const raw = node("details");
  raw.append(node("summary", title + " JSON"), label, text);
  const note = node("p");
  box.append(tools, fields, note, raw);
  get("editors").append(box);
  let version = 0;
  let draft;
  const metadata = {scenario_id:"Scenario ID", as_of:"As of", default_event:"Default event", assumption_source:"Assumption source"};
  const columns = {account_id:"Account ID", pd:"PD", lgd:"LGD", ead:"EAD · TWD"};
  const blank = () => ({account_id:"", pd:"", lgd:"", ead:""});
  function sync() {
    version++;
    text.value = JSON.stringify(draft, null, 2);
    invalidate();
  }
  function input(obj, name, caption) {
    const field = node(["default_event", "assumption_source"].includes(name) ? "textarea" : "input");
    field.setAttribute("aria-label", title + " " + caption);
    field.value = obj[name];
    field.required = true;
    field.autocomplete = "off";
    if (["pd","lgd","ead"].includes(name)) field.inputMode = "decimal";
    else field.maxLength = 250;
    if (name === "as_of") field.placeholder = "YYYY-MM-DD";
    field.oninput = () => { obj[name] = field.value; sync(); };
    return field;
  }
  // The slider writes a new value only when it moves. A typed value keeps every digit.
  function slider(field, label) {
    const range = node("input");
    range.type = "range";
    range.max = 1;
    range.step = .01;
    range.setAttribute("aria-label", label);
    const follow = () => {
      const value = Number(field.value);
      range.value = value >= 0 && value <= 1 ? value : 0;
      range.setAttribute("aria-valuetext", field.value || "Not entered");
    };
    range.oninput = () => {
      field.value = Number(range.value).toFixed(2);
      field.dispatchEvent(new Event("input"));
    };
    field.addEventListener("input", follow);
    follow();
    return range;
  }
  function draw() {
    fields.replaceChildren();
    const meta = node("div");
    meta.className = "loss-meta";
    for (const [name, caption] of Object.entries(metadata)) {
      const wrap = node("label", caption);
      wrap.append(input(draft, name, caption));
      meta.append(wrap);
    }
    const grid = node("div");
    grid.className = "loss-grid";
    grid.tabIndex = 0;
    grid.setAttribute("role", "region");
    grid.setAttribute("aria-label", title + " assumptions");
    const table = node("table");
    const head = table.createTHead().insertRow();
    for (const caption of [...Object.values(columns), ""]) head.append(node("th", caption));
    const body = table.createTBody();
    draft.accounts.forEach((account, index) => {
      const row = body.insertRow();
      for (const [name, caption] of Object.entries(columns)) {
        const cell = row.insertCell();
        cell.dataset.field = caption;
        const field = input(account, name, caption + " row " + (index + 1));
        cell.append(field);
        if (name === "pd" || name === "lgd") cell.append(slider(field, `Adjust ${name === "pd" ? "probability of default" : "loss given default"}, ${title.toLowerCase()} account ${index + 1}`));
      }
      const remove = node("button", "×");
      remove.setAttribute("aria-label", "Remove " + title + " row " + (index + 1));
      remove.disabled = draft.accounts.length === 1;
      remove.onclick = () => {
        draft.accounts.splice(index, 1);
        sync();
        draw();
        fields.querySelectorAll("tbody tr")[Math.min(index, draft.accounts.length - 1)].querySelector("input").focus();
      };
      row.insertCell().append(remove);
    });
    grid.append(table);
    const add = node("button", "+ Add account");
    add.setAttribute("aria-label", "Add account to " + title);
    add.disabled = draft.accounts.length >= 100;
    add.onclick = () => {
      draft.accounts.push(blank());
      sync();
      draw();
      fields.querySelector("tbody tr:last-child input").focus();
    };
    fields.append(meta, grid, add);
  }
  function refresh() {
    const strings = (obj, keys) => Object.keys(keys).every(k =>
      typeof obj[k] === "string" && (["default_event", "assumption_source"].includes(k) || !/[\n\r]/.test(obj[k])));
    try {
      const data = JSON.parse(text.value);
      // Keep numeric JSON literals in the original payload for Decimal parsing.
      if (!strings(data, metadata) || data.currency !== "TWD" || data.horizon_months !== 1 ||
          !Array.isArray(data.accounts) || !data.accounts.length || data.accounts.length > 100 ||
          !data.accounts.every(a => strings(a, columns)) || Object.keys(data).length !== 7 ||
          data.accounts.some(a => Object.keys(a).length !== 4)) throw Error();
      draft = data;
      fields.hidden = note.hidden = false;
      note.textContent = "Up to 100 rows in the editor · Import up to 6,000 in JSON.";
      draw();
    } catch {
      fields.hidden = true;
      note.textContent = "JSON mode preserves your original input. The form requires 1–100 rows with quoted decimal values and all required fields.";
      raw.open = true;
    }
  }
  draft = {scenario_id:"", as_of:"", default_event:"", assumption_source:"",
    currency:"TWD", horizon_months:1, accounts:[blank()]};
  sync();
  refresh();
  function copyFrom(other) {
    if (other.fields.hidden || text.value !== initial) return;
    draft = JSON.parse(other.text.value);
    draft.scenario_id = "";
    draft.assumption_source = "";
    sync();
    refresh();
    fields.querySelector("input").focus();
  }
  const initial = text.value;
  async function load(source) {
    const current = ++version;
    pending++;
    invalidate();
    try {
      const raw = await source();
      if (current === version) { text.value = raw; refresh(); updateCopy(); }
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
  text.oninput = () => { version++; refresh(); invalidate(); };
  return {box, text, fields, copyFrom, pristine: () => text.value === initial};
}

const base = editor("base", "Base");
const stress = editor("stress", "Stress");
const copy = node("button", "Copy base accounts to stress");
copy.id = "copy-base";
copy.onclick = () => stress.copyFrom(base);
get("pair-note").after(copy);
function updateCopy() {
  copy.hidden = mode.value !== "compare" || !stress.pristine() || base.fields.hidden || base.pristine();
}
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

// The API quantizes both rates to eight decimal places, including 1E-8.
function lossRate(value) {
  const [whole, decimals] = (Number(value) * 100).toFixed(6).split(".");
  return whole + "." + decimals.replace(/0+$/, "").padEnd(2, "0") + "%";
}

// Compare exact API amounts at the finest possible PD × LGD × EAD scale.
// Only visual widths and the displayed share are rounded.
function lossUnits(value) {
  const [whole, fraction = ""] = value.replace(/^-/, "").split(".");
  return (value.startsWith("-") ? -1n : 1n) * BigInt(whole + fraction.padEnd(18, "0"));
}

function lossDrivers(data, rows) {
  const paired = Boolean(data.stress);
  const panel = node("section");
  panel.id = "loss-drivers";
  panel.setAttribute("aria-labelledby", "driver-heading");
  const heading = node("h3", "Largest contributions · TWD");
  heading.id = "driver-heading";
  const header = node("div");
  header.className = "driver-header";
  header.append(heading);
  const choice = node("select");
  choice.setAttribute("aria-label", "Contribution measure");
  if (paired) {
    choice.add(new Option("Stress minus base", "change"));
    choice.add(new Option("Base loss", "base_expected_loss"));
    choice.add(new Option("Stress loss", "stress_expected_loss"));
    header.append(choice);
  }
  const note = node("p");
  note.setAttribute("aria-live", "polite");
  const chart = node("div");
  panel.append(header, note, chart);
  const abs = x => x < 0n ? -x : x;
  const ratio = (x, y) => Number((abs(x) * 10000n + y / 2n) / y) / 100;
  function draw() {
    const key = paired ? choice.value : "expected_loss";
    const signed = key === "change";
    const entries = data.accounts.map((item, index) => ({
      item, index, value: lossUnits(item[key]),
    }));
    const total = signed ? null : lossUnits(
      (paired ? (key === "base_expected_loss" ? data.base : data.stress) : data).total_expected_loss
    );
    entries.sort((a, b) => abs(a.value) === abs(b.value) ? a.index - b.index :
      abs(a.value) > abs(b.value) ? -1 : 1);
    const scale = signed ? abs(entries[0]?.value ?? 0n) : total;
    chart.replaceChildren();
    if (scale === 0n) {
      note.textContent = signed ? "No account changed its expected loss." :
        "Total expected loss is zero. Portfolio shares are undefined.";
      return;
    }
    const top = entries.slice(0, 8);
    note.textContent = (entries.length > top.length ? "Top 8 of " + entries.length + " accounts. " : "") +
      (signed ? "Largest absolute change sets the scale. Left of zero means lower loss under stress, right means higher." :
        "Bars show each account’s share of total expected loss across all accounts.") +
      " Select an account to inspect its row.";
    for (const {item, index, value} of top) {
      const button = node("button");
      button.type = "button";
      button.className = "driver-row";
      const track = node("span");
      track.className = signed ? "driver-track diverging" : "driver-track";
      track.setAttribute("aria-hidden", "true");
      const bar = node("i");
      const share = ratio(value, scale);
      bar.style.width = (signed ? share / 2 : share) + "%";
      if (signed) {
        bar.style.left = (value < 0n ? 50 - share / 2 : 50) + "%";
        if (value > 0n) bar.className = "increase";
      }
      track.append(bar);
      const label = node("span", item.account_id);
      const amountText = (signed && value > 0n ? "+" : "") + amount(item[key]);
      const figure = node("strong", amountText);
      if (!signed) {
        const pct = share === 0 && value > 0n ? "<0.01" : share.toFixed(2);
        figure.append(node("small", " · " + pct + "%"));
      }
      button.append(label, track, figure);
      button.addEventListener("click", () => {
        const target = rows[index];
        target.tabIndex = -1;
        target.focus({preventScroll:true});
        target.scrollIntoView({block:"nearest", inline:"nearest"});
      });
      chart.append(button);
    }
  }
  choice.addEventListener("change", draw);
  draw();
  return panel;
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
      : [lossRate(item.pd), lossRate(item.lgd), amount(item.ead), amount(item.expected_loss)];
    for (const value of values) row.append(node("td", value));
    return row;
  });
  results.querySelector("tbody").replaceChildren(...rows);
  get("loss-drivers")?.remove();
  sources.after(lossDrivers(data, rows));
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
