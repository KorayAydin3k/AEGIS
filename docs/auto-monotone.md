# Does monotonicity help across auto trusts?

This post-hoc experiment follows the [queue decomposition](auto-shift.md). It reuses the same inspected months. It cannot establish prospective improvement or justify a model switch.

The challenger adds only monotonic_cst=[1, 0, 0] to the published histogram boosting configuration. At fixed missingness and balance, increasing reported delinquency cannot decrease estimated risk. This is a modeling assumption. Charge-offs in a specific future month can follow a different pattern. Missing status keeps its indicator and zero fill.

The [runner](../benchmarks/auto_monotone.py) fits once on the original 47,399 Bridgecrest asset-months. It checks the [external replay](auto-external.md) and compares three models using the same labeled queues. Ties share remaining capacity proportionally. Each difference uses 1,000 paired bootstrap resamples with fixed models and recomputed cutoffs. Intervals are marginal and do not account for model selection, repeated months or multiple comparisons.

| Santander explicit amounts | Logistic | Boosting | Monotone | Monotone minus boosting (95%) |
|---|---:|---:|---:|---:|
| August 2026 | 306 | 176 | 209 | +33.00 [13.56, 53.74] |
| September 2026 | 277 | 152 | 188.96 | +36.96 [20.53, 54.05] |
| October 2026 | 289 | 147.80 | 187.53 | +39.73 [24.99, 57.38] |

The constrained model improved capture and log loss over unconstrained boosting each month on Santander. Logistic regression still led both measures, including under the alternative omission rule. On later Bridgecrest months the capture differences against unconstrained boosting were −10.62, +11 and −5. All three intervals include zero. Log loss increased slightly each month there.

In the 60–89 day band, August Santander captures rose from 133 to 169 with the constraint, compared with 249 for logistic regression. The analysis cannot isolate sponsor reporting differences from population effects. A future test should freeze the specification before opening another cohort.

## Replay

Follow the external study setup for SEC_USER_AGENT and cached filings. Remove --download for offline replay.

```bash
.venv/bin/python benchmarks/auto_monotone.py --download --check
```

[Aggregate results and configuration](../reports/auto-monotone.json) · [External evidence](../reports/auto-external.json) · [Reference evidence](../reports/auto-transfer.json)
