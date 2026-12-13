# Auto loans · External evaluation

Can the two Bridgecrest models rank charge-offs in Santander Drive Auto Receivables Trust 2024-1?

The [report](../reports/auto-external.json) shows a consistent advantage for logistic regression in this trust. Both models overpredicted the event rate each month. The review budget is the ceiling of 10% of **labeled** assets per month. Fractional counts represent expected allocation across tied scores.

| Outcome in 2026 | Labeled | Unknown | Events | Logistic | Boosting | Boosting minus logistic, marginal 95% interval |
|---|---:|---:|---:|---:|---:|---:|
| August | 25,747 | 1,099 | 334 | 306 | 176 | −130 [−152.16, −103.39] |
| September | 24,937 | 1,019 | 314 | 277 | 152 | −125 [−149.00, −103.59] |
| October | 24,123 | 1,002 | 330 | 289 | 147.8 | −141.2 [−166.00, −118.00] |

## Design

The [reference run](../reports/auto-transfer.json) uses Bridgecrest 2024-1 January–March 2026 anchors and March–May outcomes. The external runner refits the same standardized logistic and histogram boosting specifications on those 47,399 asset-months. It checks all six later same-trust metric sets before scoring Santander. No Santander data enters fitting or calibration.

Each June–August anchor uses positive end balances, log balance, reported delinquency and a missing-status indicator. The target is a positive reported principal charge-off in the first full month after publication. Intervening charge-offs are counted separately. This retrospective queue conditions on outcome availability. A live review queue could include assets excluded here.

The primary rule requires an explicit nonnegative amount. [Santander EX-103, item 3(i)(1)](https://www.sec.gov/Archives/edgar/data/2004812/000119312526390938/sdart241ex103.xml) describes omissions before a first charge-off. The sensitivity run includes present rows with omitted amounts as having no positive disclosure. This adds 536, 527 and 497 observations respectively. Logistic regression still leads each month. Both rules exclude absent rows and negative amounts.

Intervals use 1,000 paired asset resamples per month with fixed models and recomputed queue boundaries. Assets recur across months. Do not pool the intervals or infer independent borrower counts. Sponsor reporting conventions, servicing practices and pool composition may all contribute to the gap. One external trust cannot establish a general model ranking or a causal explanation.

## Reproduce

Use the project environment and a descriptive SEC_USER_AGENT with your contact email. The [external manifest](../benchmarks/auto_external_sources.json) pins five pairs of SEC exhibits. The [reference manifest](../benchmarks/auto_transfer_sources.json) supplies ten Bridgecrest filings. Keep raw data outside Git.

```bash
.venv/bin/python benchmarks/auto_external.py --download --check
```

Omit --download for cached inputs. The check excludes runtime metadata. The dashboard reads the published JSON and does not train models or download filings.
