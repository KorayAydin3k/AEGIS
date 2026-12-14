# Taiwan credit cards · Which inputs change the review queue?

The full XGBoost model captured 429 of 1,327 payment events in 600 review slots on October 2005 development validation. Each challenger drops one family and refits the preprocessing and trees on training customers using the original hyperparameters. The remaining families stay available. These exploratory comparisons use the same 6,000 validation customers.

| Removed family | Expected events in queue | Displaced slots | Capture change in percentage points (95% interval) | Log loss change |
|---|---:|---:|---:|---:|
| Six repayment status codes | 338 | 300 | −6.86 [−8.67, −5.12] | +0.042694 |
| Six statement balances | 426 | 35 | −0.23 [−0.75, +0.53] | −0.000721 |
| Six payment amounts | 425 | 38 | −0.30 [−0.90, +0.53] | +0.000041 |
| Credit limit | 429 | 24 | 0.00 [−0.45, +0.60] | +0.002652 |

Repayment status contributed the most to ranking in these refits. Removing credit limit preserved the event count while changing the queue and worsening log loss. The small apparent loss reduction without statements has a paired interval spanning zero. Keep the serving model and threshold frozen.

Each queue assigns equal fractional weight to accounts tied at the boundary. Displaced slots measure half the sum of absolute differences between selection weights. This equals the number replaced for untied queues. The fixed budget differs from applying a common score cutoff.

The [report](../reports/uci350-group-ablation.json) gives challenger minus full-model changes. Paired customer bootstrap intervals use 2,000 draws. Capture resamples within outcome classes and rebuilds both queues. Log loss resamples customers without stratification. Intervals are pointwise, conditional on fitted models and unadjusted for multiple comparisons. Correlated inputs can substitute for one another. This study establishes neither causal effects nor later-cohort performance. The locked test remains outside the analysis.

## Reproduce

With the original UCI archive, split manifest, published model and project environment available, run from the repository root in Bash.

```bash
set -o pipefail
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m aegis.group_ablation | cmp - reports/uci350-group-ablation.json
```
