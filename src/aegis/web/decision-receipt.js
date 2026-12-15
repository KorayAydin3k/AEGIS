// Preserve the selected results as supplied by the server. Hover only changes the preview.
export function decisionReceipt(data, index, scope) {
  if (!["total", "marginal"].includes(scope) || !Number.isInteger(index) ||
      index < 0 || index >= data.rows.length) throw RangeError("Invalid selection");
  const row = data.rows[index];
  const {rows, ...context} = data;
  return {
    schema: "aegis.sba-2022.decision.v1",
    scenario: context,
    selection: {
      scope,
      from_percent: scope === "total" ? 0 : row.from_percent,
      to_percent: row.to_percent
    },
    results: {logistic: row.logistic[scope], boosting: row.boosting[scope]}
  };
}
