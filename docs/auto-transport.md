# Does Exeter recalibration transfer to other sponsors?

**Keep the original logistic probabilities for these five trusts.** The fixed Exeter adjustment increased log loss in every evaluated month. It preserved the full ranking and every fractional review allocation, so it did not improve capture at 10% capacity. This retrospective comparison does not change the serving policy.

## Evidence

Changes below are adjusted minus raw log loss. Positive values indicate worse forecasts. Each comparison uses the same labeled assets within a trust and month.

| Trust | August 2026 | September | October | Months with lower Brier score |
|---|---:|---:|---:|---:|
| Santander Drive 2024-1 | +0.001751 | +0.001338 | +0.001634 | 0 |
| Santander Drive 2024-2 | +0.001789 | +0.001345 | +0.001785 | 0 |
| Bridgecrest 2024-1 | +0.000937 | +0.001747 | +0.001309 | 2 |
| Bridgecrest 2024-3 | +0.001729 | +0.001072 | +0.001603 | 1 |
| Bridgecrest 2025-1 | +0.001440 | +0.001549 | +0.002300 | 0 |

For Santander Drive 2024-1 in August, the mean estimate moved from 1.81% to 1.54% against 1.30% observed. Both log loss and Brier score worsened. Matching the mean more closely does not guarantee better probabilities for individual loans.

The Bridgecrest 2024-1 trust supplied the original model fit. Its later observations may repeat training loans. The other four trusts were excluded from fitting. Borrower overlap across trusts is unknown. All five cohorts were inspected in prior studies. Reporting rules and loan composition differ, and the same loans may recur across months. The 15 comparisons are descriptive, not independent trials.

## Method and reproduction

The [runner](../benchmarks/auto_transport.py) verifies the [frozen coefficients](../benchmarks/auto_frozen_plan.json) from Exeter 2024-1. Its April and May outcomes were filed by June 30, before all five first evaluation filings. No new calibration is fitted. Primary outcomes require explicit nonnegative amounts and count positive principal charges. Omitted amounts and missing rows remain unknown. The runner checks original logistic metrics against [Bridgecrest](../reports/auto-transfer.json), [Santander 2024-1](../reports/auto-external.json) and [Santander 2024-2](../reports/auto-holdout.json).

All marginal 95% intervals for log loss changes lie above zero. Each uses 1,000 paired asset resamples with fixed predictions. They exclude parameter uncertainty and multiple-testing adjustments. No pooled score is computed.

Use the project environment and a descriptive SEC_USER_AGENT with contact email. Omit --download for cached filings.

```bash
.venv/bin/python benchmarks/auto_transport.py --download --check
```

The July 2026 Bridgecrest 2024-3 ABS-EE download returned HTTP 502 during this replay. The [matching 10-D exhibit](https://www.sec.gov/Archives/edgar/data/2029465/000110465926097644/exh_102.xml) passed the exact original SHA-256 check. The runner allows this fallback only for that accession on a network error.

[Aggregate report](../reports/auto-transport.json) · [Within-sponsor transfer](auto-frozen.md)
