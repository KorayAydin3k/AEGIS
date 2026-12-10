const byId = (name) => document.getElementById("sba-" + name);
const integer = new Intl.NumberFormat("en-US");
const signed = new Intl.NumberFormat("en-US", { signDisplay: "exceptZero" });

function comparison(period) {
  const a = period.models.logistic_without_term;
  const b = period.models.hist_boost_without_term;
  if (![a.reviewed, b.reviewed, a.caught, b.caught, period.loans, period.events].every(Number.isSafeInteger)
      || a.reviewed !== b.reviewed) throw new Error("Invalid comparison");
  return [a, b];
}

async function load() {
  try {
    const response = await fetch("/api/v1/benchmarks/sba-2022");
    if (!response.ok) throw new Error("Unavailable report");
    const report = await response.json();
    const year = report.periods.year;
    const [a, b] = comparison(year);
    byId("budget").textContent = integer.format(a.reviewed);
    byId("logistic").textContent = integer.format(a.caught);
    byId("boost").textContent = integer.format(b.caught);
    byId("gain").textContent = signed.format(b.caught - a.caught);
    const [low, high] = report.annual_extra_caught_paired_loan_bootstrap_95;
    byId("context").textContent = `Each model selected its highest-risk 10% of ${integer.format(year.loans)} loans. The cohort recorded ${integer.format(year.events)} charge-offs. The 95% bootstrap interval for additional charge-offs captured was ${signed.format(low)} to ${signed.format(high)}.`;
    for (let q = 1; q <= 4; q++) {
      const [first, second] = comparison(report.periods["Q" + q]);
      const row = byId("quarters").insertRow();
      const label = document.createElement("th");
      label.scope = "row";
      label.textContent = "Q" + q;
      row.append(label);
      for (const model of [first, second]) row.insertCell().textContent = integer.format(model.caught);
    }
    byId("result").hidden = false;
    byId("status").hidden = true;
  } catch {
    byId("status").textContent = "Unable to load the SBA report. Refresh the page to try again.";
  }
}
load();
