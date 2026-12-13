# Exeter 2024-2 · Frozen calibration transfer

The [analysis plan](../benchmarks/auto_frozen_plan.json) fixed the pool, coefficients, endpoints and resampling seeds locally before scoring. It was not externally registered. The next numbered Exeter trust tests transfer within the same sponsor and calendar months. Trust membership alone cannot establish independent borrowers. Asset numbers are scoped to their trust.

## Findings

The frozen adjustment reduced log loss and Brier score in all three months. All three marginal intervals for the log loss difference exclude zero. It left every score rank, tie and fractional review weight unchanged. The adjusted model still overpredicted average risk in September at 2.08% against 1.64% observed.

| Month | Labeled | Raw log loss | Adjusted | Adjusted minus raw, 95% interval | Raw Brier | Adjusted | Captured in either queue |
|---|---:|---:|---:|---:|---:|---:|---:|
| August | 21,138 | 0.085894 | 0.083616 | [−0.003858, −0.000850] | 0.019846 | 0.019650 | 344 |
| September | 20,418 | 0.079675 | 0.076013 | [−0.005314, −0.002223] | 0.017629 | 0.017180 | 290 |
| October | 19,757 | 0.093908 | 0.091237 | [−0.004408, −0.001000] | 0.021612 | 0.021487 | 348 |

## Design

The [runner](../benchmarks/auto_frozen.py) rebuilds the original Bridgecrest model and verifies the historical reference scores. It reads the exact intercept and slope from the locked [Exeter 2024-1 calibration](../reports/auto-recalibration.json). Those April and May labels were public by June 30, before the July 30 first evaluation filing. No Exeter 2024-2 outcomes enter fitting or selection.

June–August anchors require positive balances. The target is a positive principal charge in the first full calendar month after the anchor filing. Exeter charges include small write-downs and partial charges. Missing rows, missing amounts and reversals are excluded. The 10% budget rounds up on labeled observations only. This retrospective sample differs from a live queue.

Each log loss interval uses 1,000 paired asset resamples with fixed predictions. Intervals exclude fitting uncertainty and multiple-comparison adjustment. Assets can recur across months. No pooled test or Brier interval is reported. The serving policy is unchanged.

## Replay

Set SEC_USER_AGENT to a descriptive name and contact address. Omit --download for cached exhibits.

```bash
.venv/bin/python benchmarks/auto_frozen.py --download --check
```

[SEC exhibit manifest](../benchmarks/auto_frozen_sources.json) · [Frozen results](../reports/auto-frozen.json) · [Calibration design](auto-recalibration.md)
