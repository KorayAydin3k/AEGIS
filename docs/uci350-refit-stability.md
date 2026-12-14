# Taiwan credit cards · Training sample sensitivity

How much does the review queue change when the training customers change? Across 100 refits, the median queue replaced **50 of 600 slots** (8.33%). Eight refits matched the published model's 429 captured events exactly. Even in those eight, 38 to 51 slots changed.

| Development validation | Published model | P05 | Median | P95 |
|---|---:|---:|---:|---:|
| Captured events | 429 | 419.95 | 427 | 434.05 |
| Slots replaced versus published queue | 0 | 40.95 | 50 | 58 |
| ROC-AUC | 0.78046 | 0.77316 | 0.77733 | 0.78007 |
| Log loss | 0.42532 | 0.42608 | 0.42826 | 0.43078 |

The percentiles use linear interpolation, which can produce fractional counts. They describe the distribution of refits conditional on this dataset. They are neither confidence intervals for future performance nor a basis for selecting a replacement model.

## Protocol

Resample 18,000 training customers with replacement within each outcome class, retaining 3,982 events. Refit the feature transformer and XGBoost with fixed hyperparameters and model seed. Score the same 6,000 validation customers with 1,327 recorded October 2005 payment events each time. Allocate 600 slots by rank, sharing boundary ties proportionally. Displacement is half the sum of absolute differences in allocation weights versus the reference. A single replacement counts once.

This exploratory design holds class prevalence fixed. Resampling creates duplicates and reduces the number of distinct training customers. The results do not isolate causal effects or measure temporal drift. Unlike the threshold sensitivity analysis, this study varies fitted scores at fixed capacity. The serving policy and locked test remain unchanged.

## Replay

Use the original archive, split manifest, selected artifact and matching project environment. The [report](../reports/uci350-refit-stability.json) contains all 100 aggregate rows, version information and parent fingerprints. Run from the repository root in Bash.

```bash
set -o pipefail
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m aegis.refit_stability | cmp - reports/uci350-refit-stability.json
```
