# Exeter 2024-1 · Ranking and probability estimates

A positive-slope logistic recalibration reduced log loss in each previously inspected month. Brier score improved only in September. The adjustment preserved every score rank, tie and review weight. It did not identify additional cases.

| Outcome | Raw log loss | Adjusted | Raw Brier | Adjusted | Cases in either queue |
|---|---:|---:|---:|---:|---:|
| August | 0.087280 | 0.085631 | 0.019740 | 0.019761 | 285 |
| September | 0.089609 | 0.087292 | 0.020165 | 0.020112 | 280 |
| October | 0.092567 | 0.090760 | 0.021152 | 0.021157 | 278 |

## Information available at scoring

The original Bridgecrest fit used labels filed by June 15, 2026. We retrospectively scored Exeter February and March anchors with that model. These scores were not live predictions made in February or March. The [SEC exhibits](../benchmarks/auto_recalibration_sources.json) supplied April and May outcomes by June 30. We used 36,942 labeled asset-months from 18,744 distinct loans with 709 positive principal charges to estimate one intercept and slope by unpenalized logistic likelihood on the original decision margin. Both parameters remained fixed for all evaluation months. The first evaluation anchor was filed July 30.

The [original study](auto-exeter.md) defines the explicit-amount target and eligibility. Each month only one labeled loan was absent from the calibration sample. This is a later observation analysis on recurring loans. It cannot establish performance on new borrowers. Outcomes had already been inspected before choosing recalibration, so this is exploratory.

The [report](../reports/auto-recalibration.json) contains 95% percentile intervals for adjusted minus raw log loss from 1,000 paired resamples of labeled loans per month. Intervals condition on fixed predictions, exclude fitting uncertainty and do not adjust for multiple comparisons. Months overlap. No Brier intervals were estimated. The serving model is unchanged.

## Reproduce

Use the existing project environment and set SEC_USER_AGENT with your name and contact email. Omit --download for cached filings.

```bash
.venv/bin/python benchmarks/auto_recalibration.py --download --check
```

The runner verifies the original logistic metrics and checks the full ranking and fractional queue weights before publishing aggregate comparisons.
