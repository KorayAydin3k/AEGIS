# Exeter Automobile Receivables Trust 2024-1

The Exeter evaluation asks whether a delinquency constraint improves histogram boosting at a third sponsor. The [local plan](../benchmarks/auto_exeter_plan.json) was fixed after reviewing disclosure conventions and before evaluating loans. It was not externally registered. The three original specifications use Bridgecrest training data only. The months match the Santander studies, so this tests another pool and sponsor within the same period.

## What changed across objectives?

At a 10% monthly review budget, logistic regression captured the most reported charges every month. Monotone boosting achieved the lowest log loss across all labeled loans each month. Log loss measures the quality of probability forecasts across the sample. It does not isolate calibration or measure top-decile capture.

| Outcome | Events / labeled | Logistic | Boosting | Monotone | Monotone minus boosting (95% interval) |
|---|---:|---:|---:|---:|---:|
| August 2026 | 330 / 16,656 | 285 | 132 | 167 | +35 [16.46, 53.81] |
| September 2026 | 319 / 16,155 | 280 | 130.14 | 177.21 | +47.07 [28.82, 69.67] |
| October 2026 | 332 / 15,693 | 278 | 137 | 197 | +60 [36.30, 81.35] |

Counts reflect proportional allocation at tied scores. Intervals use 1,000 paired asset resamples per month, with fixed models and recalculated queue cutoffs. Intervals are marginal. Assets may repeat. Borrower overlap across trusts is unknown.

## Reporting rules

[Exeter EX-103](https://www.sec.gov/Archives/edgar/data/2005087/000092963826002760/eart2024-1_exhibit103.xml) describes reported delinquency in days. A payment reaching 90% of the scheduled amount can qualify as current. Zero can also describe a charged-off account. Anchor balances must be positive.

The primary target is positive reported principal charged off during the first full calendar month after the anchor filing. It includes small write-downs, partial charges and bankruptcy adjustments. In sensitivity analysis a charge counts only when the target balance is zero. A positive charge on a continuing positive balance then counts as a non-event. Missing or negative target balances are excluded in this sensitivity. Zero balance alone cannot establish that a loss was a full charge-off.

Both rules exclude missing rows, omitted charges and reversals. The sensitivity removed 5, 2 and 4 events respectively without changing the monthly leaders. Outcome availability conditions these retrospective queues. The October outcome was filed on December 1. No October information entered the August anchor scores.

## Replay

The [runner](../benchmarks/auto_exeter.py) verifies pinned inputs and reference metrics before scoring. Set SEC_USER_AGENT to a descriptive name and contact email. Omit --download for cached filings.

```bash
.venv/bin/python benchmarks/auto_exeter.py --download --check
```

[SEC exhibit fingerprints](../benchmarks/auto_exeter_sources.json) · [Results](../reports/auto-exeter.json) · [Santander holdout](auto-holdout.md)
