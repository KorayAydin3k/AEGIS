# Does calibration carry across trusts from the same sponsor?

Santander Drive 2024-2 is the clearest candidate for further testing. Its sponsor adjustment reduced both log loss and Brier score in all three months. Bridgecrest 2025-1 illustrates why the metric matters. Each month log loss improved while Brier score worsened. The serving policy remains unchanged.

## August through October 2026

Counts show months with a lower score than the original logistic model. Each trust has three monthly comparisons. The final column counts paired 95% log loss intervals entirely below zero for sponsor minus raw.

| Trust | Earlier use | Lower log loss | Lower Brier | Interval below zero |
|---|---|---:|---:|---:|
| Santander Drive 2024-1 | Santander calibration | 3 | 1 | 3 |
| Santander Drive 2024-2 | Separate trust | 3 | 3 | 3 |
| Bridgecrest 2024-1 | Base model | 1 | 0 | 0 |
| Bridgecrest 2024-3 | Bridgecrest calibration | 3 | 0 | 0 |
| Bridgecrest 2025-1 | Separate trust | 3 | 0 | 3 |

Both sponsor fits beat the [Exeter adjustment](auto-transport.md) on log loss in every evaluated month. Log loss penalizes confident errors heavily. Brier measures squared probability errors. The positive fitted slopes preserved ordering, ties and fractional allocations at 10% review capacity. No additional events were captured.

## Design and limits

The [runner](../benchmarks/auto_sponsor.py) rebuilds the Bridgecrest 2024-1 model. It then fits an intercept and slope to its margins separately for each sponsor using February and March observations with April and May outcomes. [Source filings](../benchmarks/auto_sponsor_sources.json) were available by June 15, before the first evaluation filing on July 15. This reconstruction scores historical records retrospectively. It makes no claim that February forecasts existed then.

For positive balances, a positive principal charge in the first full month after filing counts as an event. Only explicit nonnegative amounts qualify for labeling. Missing rows, omitted amounts and negative values remain unknown. The [report](../reports/auto-sponsor.json) records repeat assets within the calibration trust. Null overlap for a separate trust means unmeasured. Borrower overlap across trusts is unknown.

All five trusts were previously inspected. Months can repeat loans. Each interval uses 1,000 paired asset resamples within one trust and month with fixed fits. Intervals omit fit uncertainty and multiple comparison adjustments. Confirm on an untouched trust before changing policy.

## Reproduction

Use the Batch 44 environment. Set `SEC_USER_AGENT` to your name and contact email for SEC downloads. Omit `--download` with a complete cache.

```bash
.venv/bin/python benchmarks/auto_sponsor.py --download --check
```

In Benchmark Explorer, open **Compare raw, Exeter and sponsor-specific probabilities**. Change the trust and measure, then open **Fit and uncertainty** for the log loss intervals.
