# Changelog

## [1.0.0] - 2026-12-17

### Research scope

The Benchmark Explorer indexes 23 experiments across four independent credit studies. Each study defines its own population, event, horizon and review policy.

- **Taiwan cards.** The frozen XGBoost policy flagged 580 of 6,000 held-out accounts and captured 414 of 1,327 recorded defaults. The holdout shares the October 2005 outcome month with development data.
- **SBA 7(a).** With 4,529 reviews per model in 2022, boosting captured 343 charge-offs versus 316 for logistic regression. The paired bootstrap interval for the difference was +2 to +56 cases. Boosting still underestimated absolute risk. The separate 2023 intercept adjustment worsened log loss.
- **South German Credit.** The 100 highest out-of-fold scores captured 67 of 300 bad credits. Oversampling limits population-level interpretation.
- **Auto credit.** The Santander Drive 2024-3 calibration comparison improved log loss in all three evaluated months. Within each month the review queue stayed unchanged. The 2027 forward evaluation remains planned.

### Dashboard and evidence

- Inspect calibration bins, risk bands, TreeSHAP contributions, group error rates and batch distributions.
- Compare review budgets under explicit cost assumptions and inspect account contributions to conditional loss scenarios.
- Explore Taiwan institution disclosures separately from customer predictions.
- Trace 23 experiment reports and four supporting analyses through the evidence registry and replay records.

Research use only. Historical capture does not establish intervention effectiveness or realized savings.
