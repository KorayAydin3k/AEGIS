"""Render the account assessment as an offline, printable HTML document."""
from html import escape
from typing import TYPE_CHECKING

from .audit import BILLS, PAYMENTS, STATUS_MONTH

if TYPE_CHECKING:
    from .api import Account, Explanation, TestMetrics


STYLE = """
:root { color-scheme: light; font: 16px/1.5 "IBM Plex Sans",system-ui,sans-serif; color:#192d42; }
* { box-sizing:border-box }
body { margin:0; background:#edf1f3 }
main { margin:2rem auto; max-width:53rem; background:white; padding:2.4rem 3rem; border-top:6px solid #aa8134 }
header { display:flex; justify-content:space-between; align-items:baseline; flex-wrap:wrap; gap:.4rem;
         border-bottom:1px solid #ccd6dc; padding-bottom:1rem }
header b { letter-spacing:.13em }
h1 { font-family:Georgia,serif; font-size:2.5rem; line-height:1.12; margin:1.6rem 0 .4rem }
h2 { font-size:1.2rem; margin:1.6rem 0 .35rem }
p { margin:.4rem 0 .8rem }
code, td { font-variant-numeric:tabular-nums }
.score { font-size:2rem; font-weight:700 }
table { width:100%; border-collapse:collapse; margin:.7rem 0 1rem }
th,td { padding:.38rem .45rem; border-bottom:1px solid #dce3e7; text-align:right }
th:first-child,td:first-child { text-align:left }
small, .note { color:#455d6b }
@media(max-width:600px) { main { margin:0; padding:1rem } h1 { font-size:2rem } table { font-size:.85rem } }
@page { size:A4; margin:16mm }
@media print { body,main { background:white } main { max-width:none; margin:0; padding:0 }
  h2 { break-after:avoid } tr { break-inside:avoid } .detail { break-before:page } }
"""


def field_label(field: str) -> str:
    months = ("September", "August", "July", "June", "May", "April")
    if field == "LIMIT_BAL":
        return "Credit limit"
    if field in STATUS_MONTH:
        return f"{months[9 - int(STATUS_MONTH[field][-2:])]} repayment status"
    if field in BILLS:
        return f"{months[BILLS.index(field)]} statement"
    return f"{months[PAYMENTS.index(field)]} payment"


def render_report(account: "Account", result: "Explanation", test: "TestMetrics") -> str:
    """Render only validated model fields, aggregate metrics and signed contributions."""
    review = "Flagged for review" if result.flagged_for_review else "Below the review threshold"
    rows = []
    for entry in result.contributions:
        value = getattr(account, entry.feature)
        display = str(value) if entry.feature in STATUS_MONTH else f"{value:,} TWD"
        rows.append(f"<tr><td>{field_label(entry.feature)} <small>({escape(entry.feature)})</small></td>"
                    f"<td>{display}</td><td>{entry.log_odds:+.4f}</td></tr>")
    strongest = result.contributions[0]
    if strongest.log_odds == 0:
        headline = "All feature contributions are zero for this account."
    else:
        direction = "upward" if strongest.log_odds > 0 else "downward"
        headline = (f"{field_label(strongest.feature)} makes the largest contribution in absolute terms, "
                    f"moving the model score {direction} ({strongest.log_odds:+.4f} log-odds).")
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>AEGIS · Account risk assessment</title><style>{STYLE}</style></head>
<body><main><header><b>AEGIS</b><code>{escape(result.model_id)}</code></header>
<h1>Account risk assessment</h1><p>Estimated probability of a recorded payment default in the next month</p>
<div class="score">{result.default_probability:.2%}</div>
<p><strong>{review}.</strong> The research review threshold is {result.review_threshold:.2%}.
The flag uses the full-precision score and includes equality at the threshold.</p>
<h2>What shaped this score?</h2><p>{headline}</p>
<p>The base score is {result.base_log_odds:+.4f} log-odds. Adding the signed contributions gives
{result.model_log_odds:+.4f} before conversion to probability. Values shown are rounded.</p>
<h2>How the model performed</h2>
<p>Held-out evaluation on {test.customers:,} existing card accounts in {escape(test.cohort)}.
The recorded event occurred in {test.events:,} accounts.</p>
<table aria-label="Held-out performance"><thead><tr><th>Measure</th><th>Test result</th></tr></thead><tbody>
<tr><td>ROC-AUC</td><td>{test.roc_auc:.4f}</td></tr>
<tr><td>Average precision</td><td>{test.average_precision:.4f}</td></tr>
<tr><td>Brier score</td><td>{test.brier_score:.4f}</td></tr>
<tr><td>Log loss</td><td>{test.log_loss:.4f}</td></tr>
<tr><td>Events captured at the review threshold</td><td>{test.captured:,} / {test.events:,}</td></tr>
<tr><td>Accounts flagged</td><td>{test.reviewed:,} / {test.customers:,}</td></tr>
</tbody></table>
<p class="note">This model was evaluated on one historical Taiwanese credit card cohort.
Use in a different period or population requires separate validation. Review capacity is a research assumption.</p>
<section class="detail"><h2>Account inputs and model contributions</h2>
<p>Ranked by absolute contribution. Positive values raise the model score relative to its base value.
The contributions describe the fitted model and do not establish causal effects.</p>
<table aria-label="Feature contributions"><thead><tr><th>Feature</th><th>Submitted value</th>
<th>Log-odds contribution</th></tr></thead><tbody>{''.join(rows)}</tbody></table></section>
</main></body></html>
"""
