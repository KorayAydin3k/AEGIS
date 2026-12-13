# Where the Santander queues diverge

The largest contribution to the external capture gap came from loans reported 60–89 days past due in each month. The models used identical budgets. The table shows the expected difference in captured cases, boosting minus logistic regression, under the explicit-amount rule.

| Outcome | 30–59 days | 60–89 days | 90–119 days | All bands |
|---|---:|---:|---:|---:|
| August 2026 | +5 | −116 | −19 | −130 |
| September 2026 | +6 | −121 | −10 | −125 |
| October 2026 | +3 | −131.2 | −13 | −141.2 |

In August, 120 of 1,496 Bridgecrest loans in the 30–59 band had a positive principal charge-off in the target month. Only 11 of 3,230 Santander loans in that band did. Boosting allocated 1,676 Santander reviews there. In the 60–89 band Santander recorded 254 events among 1,672 loans. Boosting allocated 660 reviews there against 1,605 for logistic regression.

The 60–89 band remains the largest contributor under the alternative omission rule. These are post-hoc diagnostics. Servicing rules, reporting lags, contract mix and selection into the labeled sample remain possible explanations. No change to either model has been evaluated here.

## Method and reproduction

The [runner](../benchmarks/auto_shift.py) replays the [external study](auto-external.md) and rejects a mismatch with its published results. Each loan above the monthly cutoff receives weight one. Remaining slots are divided equally among tied loans. Summing weights within each band gives expected reviews. Summing weights on positive events gives expected captures. Differences are additive before rounding. Missing delinquency has its own band.

The training distribution counts labeled asset-months. Reference rows use the later Bridgecrest 2024-1 queues for the same outcome months. The Santander rule changes only the external sample. Months can share assets. Do not infer independent replicates or causal effects.

Use the same environment and SEC_USER_AGENT as the external study. Omit --download for cached filings.

```bash
.venv/bin/python benchmarks/auto_shift.py --download --check
```

[Aggregate report](../reports/auto-shift.json) · [External evidence](../reports/auto-external.json) · [Reference evidence](../reports/auto-transfer.json)
