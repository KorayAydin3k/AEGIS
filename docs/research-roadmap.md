# AEGIS research and engineering priorities

AEGIS estimates the provider's next-month payment-default label for existing card accounts. The strongest current evidence covers the October 2005 Taiwanese cohort. The research use case is review prioritisation. Data on actual reviews, intervention effectiveness, collateral recovery and lending decisions would be needed to estimate financial benefits from acting on the score.

## Evidence and remaining questions

| Area | Current evidence | Next decision or experiment |
|---|---|---|
| Data and labels | Source checksum, 30,000 unique clients, customer splits, signed statements and undocumented status codes preserved. Exact intramonth posting times and the target's days-past-due definition are unknown. | Test sensitivity to the latest month across development folds. Document when each candidate feature would actually become available. Use an ablation to measure the cost of delayed reporting. |
| Models and explanations | Logistic and XGBoost comparisons, out-of-fold calibration, grouped TreeSHAP reconstruction and a one-field benchmark. | Run development-only ablations for payment history, statements and payment amounts. Compare probability quality and capacity-constrained capture with paired intervals. Freeze the experiment before examining a new test period. |
| Review decisions | A validation-frozen threshold, queue sizes, missed events and descriptive segment capture. | Produce a capacity curve for 5%, 10% and 20% review budgets, with explicit ties. Compare gains and paired uncertainty. If costs become available, distinguish hypothetical costs from measured losses and intervention benefits. |
| Segment disparities | Two exploratory repayment-code segments, event denominators, Wilson intervals and calibration gaps. Demographics are excluded from prediction. | Define an audit question and eligible groups before computing results. Keep demographic fields in a separate audit path. Show sample sizes, incomplete or unknown groups, queue selection, false-negative rates and calibration with uncertainty. |
| Temporal evidence | One outcome month, same-period PSI and an outcome reconciliation workflow. | Evaluate a separately dated series with mature outcomes. For repeated account observations, account for customer dependence and overlapping label windows. Show missing-label coverage and calibration, discrimination and capture by month. |
| Product and usability | Portfolio analysis, account reporting, imported portfolios and a dedicated historical validation view. | Test three workflows: identify a missed segment, explain one account and inspect a batch with incomplete labels. Add a monitoring view when dated observations support it. Verify loading, empty and error states, keyboard navigation, contrast and mobile layout. |
| Release engineering | Codespace configuration, CI, pinned direct dependencies, frozen model and report fingerprints. | Build and test a clean serving container. Verify the whole preprocessing-plus-model artifact before loading, lock the runtime, reconcile the holdout report in CI and add a repeatable browser smoke check. Record request latency, throughput and memory for one account and a maximum supported batch on a named machine. |
| Portfolio presentation | Versioned reports, dashboard, printable individual assessment and a detailed README. | Publish a compact model card and an example decision walkthrough linked to the evidence. Record exactly which tests, data, model and thresholds belong to the version released. |

## Delivery order

1. **Validation workspace**. Reproduce the segment totals, equal-capacity benchmark and paired log-loss interval with `make segments`. The posted study uses validation customers only.
2. **Decision study and model card**. Prespecify the capacity/ablation study, document limitations and release the analysis even when the simple benchmark wins. Preserve the existing holdout as a published result. Reusing it for tuning would require a new independent evaluation.
3. **Distributable research demo**. From a fresh checkout build the container, start the API, compare golden predictions with offline scores, open the dashboard and publish measured resource usage. Use a deterministic fixture for UI checks.
4. **Longitudinal study**. First audit a dated sample, terms, product, event definitions and coverage. Freddie Mac monthly mortgage performance is a candidate for a separate mortgage experiment. Define the eligible population, anchor date, future horizon and treatment of prepayment, missing months and censoring before training. Reserve a later matured period. Different loan products and labels require their own model IDs and dashboards.
5. **Advanced financial analytics**. A monetary loss estimate requires defensible exposure and severity inputs. With suitable data, start with a transparent cash-flow example, document recoveries and discounting, and backtest against measured losses. Until then report expected event counts and review workload.

## Methodology references

- UCI documents the Taiwanese credit card sample and monthly variables. [Dataset](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients)
- The Federal Reserve's revised guidance describes conceptual soundness, outcomes analysis and ongoing monitoring. These concepts informed the questions above. [Model risk management](https://www.federalreserve.gov/frrs/guidance/supervisory-guidance-on-model-risk-management.htm)
- Fairlearn describes disaggregated evaluation and uncertainty for smaller groups. [Assessment](https://fairlearn.org/main/user_guide/assessment/)
- The UK Government Analysis Function describes accessible chart labels and alternatives to colour-only encodings. [Accessibility and colour](https://analysisfunction.civilservice.gov.uk/support/communicating-analysis/introduction-to-data-visualisation-e-learning/data-visualisation-e-learning-module-3-accessibility-and-colour-palettes/)
- Freddie Mac documents registration, usage terms and monthly loan performance data. [Dataset and user guide](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset)

## Measuring the research demo

Start the API with `make api`. In a second terminal run `.venv/bin/python benchmarks/serving.py` from the repository root. The client sends 30 sequential requests per endpoint after one warm-up. It measures wall time through reading the full HTTP response, excluding client-side JSON encoding and result validation. The 6,000-account workload repeats one synthetic account. Record the server configuration, CPU allocation and other load when comparing runs. These measurements describe warm sequential service on the measured machine. Concurrency, startup time and peak memory require separate measurements.

### Browser regression check

After `make setup`, install the optional test tools with `.venv/bin/python -m pip install -e '.[browser]'` and `.venv/bin/playwright install --with-deps --only-shell chromium`. Run `make browser-check` from the repository root. The suite starts its own loopback API on a free port, opens a fresh browser context per test and covers dark validation navigation, selected-account report downloads and incomplete monthly outcomes. CI runs it with the packaged pipeline before training. To use an existing compatible Chromium executable, set `AEGIS_CHROMIUM_PATH` to its absolute path.
