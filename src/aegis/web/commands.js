// Fixed rules for the search field. It opens views of published reports and never answers with a figure.
// Every word has to be understood. One unknown word means that no command is offered.
import {stateNames} from "./places.js";

const names = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"];
const title = i => names[i][0].toUpperCase() + names[i].slice(1) + " 2026";
const filler = new Set(["and", "vs", "with", "to", "show", "open", "go", "the", "in", "on", "for", "days", "2026"]);
const groups = {"0": "0 days", "current": "0 days", "1-30": "1–30 days", "31-60": "31–60 days", "61-90": "61–90 days", "91+": "91+ days", "91": "91+ days"};
const key = {"current": "0", "91": "91+"};
export const help = "Try march, compare march october, texas, 31-60 days, play, depth or table.";

export function read(text) {
  let rest = text.toLowerCase().trim().replace(/[–—]/g, "-").replace(/\s+/g, " ");
  if (!rest) return null;
  if (/^(open )?tables?$/.test(rest)) return {title: "Open the first closed table on this page", act: "table"};
  if (/^(compact|standard) tables?$/.test(rest)) return {title: rest.startsWith("c") ? "Use compact tables" : "Use standard tables", act: rest.split(" ")[0]};
  const state = Object.entries(stateNames).find(([code, name]) => rest === code.toLowerCase() || rest.replace(/^(show|open) /, "") === name.toLowerCase());
  if (state) return {title: "Show " + state[1] + " on the state map", context: "Auto Concentration", path: "/dashboard/concentration", values: {state: state[0]}};
  const months = [], values = {}, said = [];
  let compare = false;
  for (const word of rest.split(" ")) {
    const number = /^2026-(\d\d)$/.exec(word), month = number ? Number(number[1]) - 1 : word.length > 2 ? names.findIndex(name => name === word || name.slice(0, 3) === word) : -1;
    if (month >= 0 && month < 12) months.push(month);
    else if (word === "compare") compare = true;
    else if (word in groups && !values.group) { values.group = key[word] ?? word; said.push(groups[word]); }
    else if (["dots", "bands", "depth", "3d"].includes(word) && !values.view) { values.view = word === "3d" ? "depth" : word; said.push("the " + values.view[0].toUpperCase() + values.view.slice(1) + " view"); }
    else if (word === "play") values.play = "yes";
    else if (!filler.has(word)) return null;
  }
  const outside = months.find(month => month > 9);
  if (outside !== undefined) return {problem: title(outside) + " has no published report. The reports cover January to October 2026."};
  if (months.length > 2 || (compare && months.length !== 2) || (months.length === 2 && months[0] === months[1])) return {problem: "A comparison needs two different months, for example compare march october."};
  if (months.length === 2) {
    [values.from, values.to] = months.sort((a, b) => a - b).map(month => "2026-" + String(month + 1).padStart(2, "0"));
    values.month = values.to;
    said.unshift("Compare " + title(months[0]) + " with " + title(months[1]));
  } else if (months.length) {
    values.month = "2026-" + String(months[0] + 1).padStart(2, "0");
    said.unshift(title(months[0]));
  }
  if (values.play) said.unshift("Play the ten months");
  if (!said.length) return null;
  return {title: (/^(Compare|Play)/.test(said[0]) ? "" : "Show ") + said.join(", "), context: "Auto Portfolio Risk", path: "/dashboard/portfolio", values};
}
