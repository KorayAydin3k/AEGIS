# Santander Drive 2024-2 · Trust holdout

The next numbered Santander Drive trust tests whether the ordering observed on 2024-1 recurs on a different pool. The [analysis plan](../benchmarks/auto_holdout_plan.json) was fixed locally before inspecting outcomes. There was no external preregistration. The sponsor and calendar months are shared and borrower overlap is unknown. This is a trust holdout. Later-period and new-sponsor performance remain open questions.

## Results

Expected charge-offs captured in the highest-scored 10% of labeled assets, using explicit nonnegative amounts. Tied scores split the last slots proportionally.

| Outcome | Logistic | Boosting | Monotone | Monotone minus boosting (95% interval) |
|---|---:|---:|---:|---:|
| August 2026 | 408 | 233.74 | 262.21 | +28.47 [6.92, 47.37] |
| September 2026 | 348 | 191.13 | 232.00 | +40.87 [19.50, 57.98] |
| October 2026 | 391 | 185.00 | 249.50 | +64.50 [42.68, 86.29] |

The constraint improved capture over standard boosting in all three monthly queues. Logistic regression still captured more cases and had lower log loss than either tree model each month. The ordering persisted when omitted charge amounts on present rows counted as no positive disclosure. Absent rows remained unknown. These retrospective queues depend on outcome availability.

## Evidence and replay

The [runner](../benchmarks/auto_holdout.py) verifies the pinned code and reports, refits on the original Bridgecrest 2024-1 sample, and checks all three models against the published Bridgecrest reference metrics before opening the new pool. It uses no Santander data for tuning or calibration. The [manifest](../benchmarks/auto_holdout_sources.json) identifies the SEC ABS-EE data and explanatory exhibits by accession and SHA-256.

June–August anchor balances must be positive. The outcome is positive principal charged off in the first complete calendar month after the anchor filing. Intervals use 1,000 paired resamples per queue and fixed models with recomputed cutoffs. Intervals are marginal. Assets recur and the months must not be pooled as independent evidence.

Use the project environment and set SEC_USER_AGENT with a descriptive name and contact email. Omit --download for cached exhibits.

```bash
.venv/bin/python benchmarks/auto_holdout.py --download --check
```

[Holdout report](../reports/auto-holdout.json) · [Earlier exploratory study](auto-monotone.md)
