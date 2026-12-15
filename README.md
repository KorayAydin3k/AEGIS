<p align="center">
  <img src="docs/assets/aegis-shield.png" width="76" alt="AEGIS shield">
</p>
<h1 align="center">AEGIS</h1>
<p align="center"><strong>Multi-Dataset Credit Risk Research &amp; Model Governance</strong></p>
<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#research-portfolio">Research portfolio</a> ·
  <a href="#governance-and-monitoring">Governance</a> ·
  <a href="#reproducibility">Reproducibility</a> ·
  <a href="RESEARCH.md">Technical reference</a> ·
  <a href="https://github.com/KorayAydin3k/AEGIS/actions/workflows/checks.yml">CI runs</a>
</p>

**Which accounts should a team review when capacity is limited?** AEGIS measures how many recorded events a review queue captures, how closely predicted risks match observed rates, and how the answers change across customer groups.

![Research Command Center showing four credit research domains, market intelligence and the Taiwan holdout portfolio](docs/assets/workspace/command-center.png)

On the **Taiwan holdout**, the model flagged **580 of 6,000 accounts** for review. Those accounts contained **414 of 1,327 recorded payment defaults**. The queue covered **9.67%** of customers and captured **31.20%** of events. [Inspect the frozen evaluation](reports/uci350-holdout.json)

## Quickstart

Use **Python 3.12**, Make and Linux x86-64. In a Codespace or local checkout, run these commands from the repository root. The demo uses the bundled XGBoost model and published reports.

```bash
make setup
make demo-check
make api
```

Open [the dashboard](http://127.0.0.1:8000/dashboard) or [the API documentation](http://127.0.0.1:8000/docs). In Codespaces, open forwarded port **8000** and append `/dashboard` to the forwarded URL.

**Try it first** · Choose **Two-account example** in the portfolio selector. Switch between the accounts to see which features moved each score above or below the review threshold. Download the account report to inspect the signed TreeSHAP contributions in log-odds.

## Research portfolio

In **Benchmark Explorer**, search **23 experiments** across four credit research domains by dataset, target or method. Each study has its own population, outcome and evaluation design. Compare models within a study. Only the Taiwan card model serves individual predictions.

The [supporting replay inventory](reports/supporting-replays.json) tracks four additional analyses separately. Search for [feature ablation](docs/uci350-group-ablation.md), [training stability](docs/uci350-refit-stability.md), [subgroup turnover](docs/uci350-subgroup-stability.md) or [intervention break-even](docs/sba-intervention-2022.md). The subgroup study reuses the same 100 training refits. Only the default SBA scenario is recorded. Interactive exports reflect user assumptions.

Run `.venv/bin/python -m aegis.supporting_evidence --check` in a prepared research checkout to reproduce all four outputs and verify their parent and source fingerprints. The dashboard checks recorded evidence without fitting models. A digest match establishes consistency with the recorded files, not independent validation or a signed attestation.

![Benchmark Explorer with four credit research domains and searchable replay evidence](docs/assets/workspace/benchmark-explorer.png)

| Study | Question | Evaluation |
| --- | --- | --- |
| [Taiwan credit cards](#taiwan-credit-cards) | Will an existing account record a payment default next month? | Stratified customer holdout within October 2005 |
| [SBA 7(a) loans](#sba-7a-loans) | Will a funded loan record a charge-off within 36 months of first disbursement? | Year-separated cohorts from retrospective loan snapshots |
| [South German Credit](#south-german-credit) | Which loans carry the recorded bad-credit label? | Five stratified folds with pooled out-of-fold scores |
| [Auto Credit Research](#auto-credit-research) | Which loans record a positive principal charge-off in the first full month after filing? | Monthly queues within securitized trusts, including separate-trust evaluations |

### Taiwan credit cards

The [UCI dataset](docs/dataset.md) contains 30,000 customers. The model uses 19 inputs covering the credit limit and six months of repayment status, bills and payments. Development validation favored raw XGBoost. AEGIS froze the review threshold at **0.569774** before scoring the holdout.

| Locked test · 6,000 customers | Result |
| --- | ---: |
| ROC-AUC | 0.775281 |
| Average precision | 0.551328 |
| Brier score | 0.135511 |
| Log loss | 0.431559 |
| Expected calibration error · 10 bins | 0.009763 |

**Why did the queue fall below 10%?** The cutoff selected 600 of 6,000 validation customers. Applying that same cutoff to the test customers selected 580. The policy fixes the score threshold, so the workload can change.

<details>
<summary><strong>Inspect the frozen test, calibration and threshold sensitivity</strong></summary>

The locked test measures generalization to other customers in the same historical cohort. A later account-level cohort with finalized next-month outcomes is still needed.

![Frozen Taiwan holdout with model inputs, the fixed threshold, review counts and evaluation metrics](docs/assets/workspace/taiwan-holdout.png)

**Development validation** uses a separate set of 6,000 customers. In the 50–60% bin, the model predicted 55.30% on average and 67.25% of the 171 customers recorded an event. The overall error can hide differences within a bin.

![Development validation calibration by probability bin with account counts and predicted versus observed rates](docs/assets/workspace/calibration.png)

Across 2,000 bootstrap samples, reapplying each estimated threshold to the original validation customers gave a 2.5th–97.5th percentile range of **557–648 reviews**. This measures sampling variability within the cohort.

[Model comparison](reports/uci350-comparison.json) · [Calibration selection](reports/uci350-xgb-calibration.json) · [Threshold stability](reports/uci350-threshold-stability.json) · [Temporal validation protocol](docs/temporal-validation.md)

</details>

### SBA 7(a) loans

**Same workload, 27 more recorded charge-offs.** In the separately selected 2022 cohort, each model reviewed 4,529 of 45,285 loans. Histogram gradient boosting captured **343** of 992 charge-offs and logistic regression captured **316**. The paired loan-bootstrap 95% interval for the difference was **+2 to +56 cases**.

Ranking and calibration tell different stories. Boosting captured more cases in all four quarterly queues, yet its annual mean risk estimate was **1.49%** against **2.19%** observed.

| Experiment | What changed | Finding |
| --- | --- | --- |
| [2017–2018](reports/sba7a-36m.json) | Amount alone versus five origination fields | 195 additional cases across two years at 10% review capacity |
| [2017–Sep 2019](reports/sba-challengers.json) | Logistic regression versus boosting with four common inputs | 587 versus 619 cases. Removing loan term after inspecting results makes this exploratory. |
| [2022](reports/sba-holdout-2022.json) | Same four inputs on a separately selected cohort | Boosting led by 27 cases at the same annual workload. |
| [Jan–Sep 2023](reports/sba-calibration-2023.json) | Intercept adjustment fitted on mature 2019 outcomes | Log loss worsened from 0.13208 to 0.13255. Both scores captured 275 cases. |

Retrospective snapshots cannot establish which field values were available at origination. The [revision audit](reports/sba-snapshot-revisions.json) and [period sensitivity analysis](reports/sba-temporal-sensitivity.json) examine this limitation. The [capacity study](reports/sba-capacity-2022.json) also supports cost scenarios using user-supplied assumptions. Capturing a case does not establish that a loss could have been prevented.

### South German Credit

Logistic regression ranked 1,000 loans using 17 inputs. Each loan received a score from a model trained on the other four folds. The highest-scored 100 loans contained **67 of 300 bad credits**, compared with **30** expected under random review. Log loss was **0.516** versus **0.611** for the training-fold event-rate baseline.

Because the sample overrepresents bad credits, the probabilities and review yield describe this sample. The dataset specifies no fixed prediction horizon. [Study code](benchmarks/south_german.py) · [Results](reports/south-german-credit.json) · [UCI source and attribution](RESEARCH.md#south-german-credit)

### Auto Credit Research

[Explore the auto studies](http://127.0.0.1:8000/dashboard/benchmarks?study=auto) to trace how a model trained on Bridgecrest loans behaves across trusts and sponsors. The 12 experiments use SEC ABS-EE filings and examine coverage, ranking at a fixed review budget and probability calibration.

**Did recalibration improve the review queue?** On Santander Drive 2024-3, the fixed adjustment lowered log loss in all three evaluation months and Brier score in two. Both models selected the same loans. The improvement affected estimated probabilities without increasing the number of charge-offs captured.

![Santander Drive 2024-3 comparison showing monthly log loss, Brier changes and unchanged review allocation](docs/assets/workspace/auto-credit.png)

The evaluation spans August through October 2026, the same months examined in earlier trusts. Loans can recur. The comparison excludes unknown outcomes and cannot establish performance in later months. [Study design](docs/auto-confirmation.md) · [Monthly results](reports/auto-confirmation.json) · [Replay protocol](docs/auto-replays.md)

<details>
<summary><strong>Exeter · Ranking at a fixed review budget</strong></summary>

The selected comparison shows monotone boosting against boosting. Logistic regression captured the most cases overall. Monotone boosting had the lowest portfolio log loss. The preferred model depends on the question.

![Exeter 2024-1 monthly differences in expected cases with paired 95% intervals at 10% capacity](docs/assets/workspace/exeter-charge-definitions.png)

</details>

## Governance and monitoring

Follow a prediction from the [model card](docs/model-card.md) to the [frozen policy](reports/uci350-operating-point.json), then inspect group-level errors and reconcile predictions with finalized outcomes.

<details>
<summary><strong>Model identity and demographic review</strong> · Selection rates, missed events and uncertainty</summary>

The governance workspace links the selected model to its booster and policy fingerprints. The audit uses validation customers and reports group counts alongside rates.

![Model governance showing the selected model identity, artifact fingerprints and selection rates by recorded sex](docs/assets/workspace/governance.png)

Switching to **False negative rate** changes the denominator to customers with a recorded event. The intervals are marginal 95% Wilson intervals. Group differences warrant investigation and do not establish causality.

![False negative rates by age with missed events, denominators and Wilson intervals](docs/assets/workspace/demographic-audit.png)

[Demographic audit](reports/uci350-demographics.json) · [Repayment-code segments](reports/uci350-segments.json)

</details>

<details>
<summary><strong>Batch monitoring and monthly outcomes</strong> · Distribution shifts and label coverage</summary>

The population stability index compares validation and test distributions from October 2005. These customers share one outcome month, so the comparison cannot measure time drift.

![Validation and test score distributions with raw counts, percentages and population stability index](docs/assets/workspace/monitoring.png)

The optional PostgreSQL ledger links recorded predictions to monthly results. AEGIS leaves performance metrics null while the outcome month is open or final labels are incomplete.

[Monitoring report](reports/uci350-monitoring.json) · [Ledger setup](RESEARCH.md#recorded-predictions-in-postgresql) · [Outcome reconciliation](RESEARCH.md#performance-after-outcomes-arrive)

</details>

<details>
<summary><strong>Taiwan · Where the score distribution changed</strong></summary>

The largest absolute difference is 1.50 percentage points. Both partitions share the October 2005 outcome month, so this comparison cannot establish temporal drift.

![Validation and test score shares, signed percentage-point changes and a PSI of 0.004496](docs/assets/workspace/taiwan-score-differences.png)

</details>

## Scenario analysis and market intelligence

<details>
<summary><strong>SBA 2022</strong> · Would another 2,264 reviews cover their cost?</summary>

In **Benchmark Explorer → SBA 7(a) → Economic Decision Simulator**, select **Additional reviews** and the **10% → 15%** band. The example assumes $50 per review, $10,000 avoided per successful intervention and a 10% success rate among captured cases.

| Model | Additional charge-offs captured | Break-even success rate | Hypothetical net value |
| --- | ---: | ---: | ---: |
| Logistic regression | 108 | 10.49% | −$5,200 |
| Histogram gradient boosting | 116 | 9.76% | +$2,800 |

Lower the success rate to 9% and the boosting estimate falls to **−$8,800**. The historical data measure capture. They cannot tell us how often an intervention would work.

**Export selection** saves the active budget, assumptions, both results and source fingerprints. **Export JSON** keeps all budgets. [Reproduce the selection](docs/sba-intervention-2022.md#reproduce-a-selected-budget) · [Default scenario](reports/sba-intervention-2022.json)

</details>

<details>
<summary><strong>Expected loss</strong> · Compare base and stress assumptions in TWD</summary>

Load the [base](examples/loss-scenario.json) and [stress](examples/loss-stress.json) examples. For each account, the scenario engine multiplies the supplied probability of default, loss given default and exposure at default. The synthetic one-month total rises from **TWD 2,700 to TWD 5,160**.

![Expected loss workspace with separate base and stress JSON inputs and matched comparison controls](docs/assets/workspace/scenarios.png)

The user defines the event and supplies the assumptions. The engine makes no automatic substitution from the Taiwan payment score. These estimates do not represent an IFRS 9 allowance.

</details>

<details>
<summary><strong>Taiwan card market</strong> · Institution rankings and 141 months of disclosures</summary>

Explore cards in circulation, active cards and revolving balances in TWD million from January 2015 through September 2026. The source audit accepted 4,920 of 5,027 rows. Select an institution to inspect its history and check coverage for the selected month.

![Taiwan card market with September 2026 revolving balance rankings and institution-level card counts](docs/assets/workspace/market.png)

Institution-level data provide market context. They cannot validate account-level predictions. [Source and exclusions](docs/taiwan-card-market.md) · [Coverage report](reports/fsc45209-market.json)

</details>

<details>
<summary><strong>Taiwan market · One institution over time</strong></summary>

The selected institution reports TWD 892 million in revolving balances in September 2026. The series contains 140 accepted months. Gaps indicate unavailable observations.

![Monthly revolving balance for one institution from January 2015 through September 2026](docs/assets/workspace/institution-history.png)

</details>

## Reproducibility

**Python 3.12** · FastAPI · scikit-learn · XGBoost · PostgreSQL (optional) · Playwright

The [technical reference](RESEARCH.md) covers the data audit, customer split, training, API contracts and model verification. The registry covers 6 Taiwan, 4 SBA, 1 South German and 12 auto experiments. Eleven individual lineage files and one [auto replay inventory](reports/recorded-auto-replays.json) record the evidence. Each experiment retains its own comparison rule. **Recheck reports** compares the served files with recorded evidence. It does not retrain the models.

[Taiwan holdout](reports/uci350-holdout.lineage.json) · [SBA 2022](reports/sba-holdout-2022.lineage.json) · [SBA 2023](reports/sba-calibration-2023.lineage.json) · [South German Credit](reports/south-german-credit.lineage.json)

**Verify the checkout** with `.venv/bin/python -m aegis.source_integrity` after setup. The command checks the primary reports and four supporting analyses, then compares the declared source files with recorded hashes. [Source integrity](docs/source-integrity.md) · [Verification guide](RESEARCH.md#verify-research-evidence)

For the full checks, first [prepare the data](RESEARCH.md#reproduce-in-github-codespaces), [create the customer split](RESEARCH.md#freeze-the-modelling-cohort) and [rebuild the fitted model](RESEARCH.md#xgboost-probability-calibration). Then run the following from the repository root.

```bash
.venv/bin/python -m pip install -e '.[browser]'
.venv/bin/python -m playwright install --with-deps chromium
bash integration/check_research_release.sh
```

The script verifies the locked Taiwan holdout, threshold stability and SBA period sensitivity, runs unit and API checks, and rebuilds the four supporting analyses. It shares the `make browser-check` target with CI, including every `integration/test_auto_*_browser.py` module. Browser checks use published reports. [Rebuilding the auto studies](docs/auto-replays.md) requires source filings and is a separate operation. [PostgreSQL integration tests](RESEARCH.md#recorded-predictions-in-postgresql) run when `AEGIS_TEST_LEDGER_DSN` is configured with the ledger extra installed.

[CI workflow](.github/workflows/checks.yml) · [Research reports](reports/) · [Current review](docs/research-roadmap.md#release-evidence) · [Historical review](docs/research-release-review.md) · [Research roadmap](docs/research-roadmap.md)
