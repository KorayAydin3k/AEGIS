<p align="center">
  <img src="docs/assets/aegis-shield.png" width="76" alt="AEGIS shield">
</p>
<h1 align="center">AEGIS</h1>
<p align="center"><strong>Multi-Dataset Credit Risk Research &amp; Model Governance</strong></p>
<p align="center">
  <a href="#quickstart">Quickstart</a> ·
  <a href="#research-portfolio">Research portfolio</a> ·
  <a href="#governance-and-monitoring">Governance</a> ·
  <a href="#scenario-analysis-and-market-intelligence">Scenarios</a> ·
  <a href="#reproducibility">Reproducibility</a> ·
  <a href="RESEARCH.md">Technical reference</a> ·
  <a href="https://github.com/KorayAydin3k/AEGIS/actions/workflows/checks.yml">CI runs</a>
</p>

**What changes when a credit team can review only one loan in ten?** AEGIS compares the cases each model finds, checks whether predicted probabilities match observed outcomes and traces each result back to its data and code.

In the [2022 SBA study](#sba-7a-loans), two models each selected **4,529 loans**. Boosting captured **343 charge-offs** against **316** for logistic regression. Even with those **27 additional cases**, boosting underestimated the portfolio’s overall risk.

![AEGIS Research Command Center with four independent credit studies, Taiwan market data and the frozen card portfolio](docs/assets/workspace/command-center.png)

**Research use only.** The dashboard serves individual predictions for Taiwan cards. The other studies use independent models and evaluation protocols. Historical capture cannot establish the effect of a lending decision or intervention.

## Quickstart

Use **Python 3.12**, Make and Linux x86-64. In a Codespace or local checkout, run these commands from the repository root. The demo uses the bundled XGBoost model and published reports.

```bash
make setup
make demo-check
make api
```

Open [the dashboard](http://127.0.0.1:8000/dashboard) or [the API documentation](http://127.0.0.1:8000/docs). In Codespaces, open forwarded port **8000** and append `/dashboard` to the forwarded URL.

| Try a workflow | What to look for |
| --- | --- |
| [Explain a score](http://127.0.0.1:8000/dashboard) | Select **Two-account example**. Inspect the signed TreeSHAP contributions in log-odds and download the account report. |
| [Compare models](http://127.0.0.1:8000/dashboard/benchmarks) | Search by dataset, target or method. Open a study to inspect its population, report and replay evidence. |
| [Check calibration](http://127.0.0.1:8000/dashboard/validation#calibrationPanel) | Select a point or probability bin to see its size and the gap between observed and predicted risk. |
| [Run a scenario](http://127.0.0.1:8000/dashboard/scenarios) | Load the synthetic accounts and select a contribution bar to inspect the corresponding row. |

Use **Ctrl K** to find a view and **Compact tables** to change row spacing. These links use the local server. In Codespaces, use the same paths on the forwarded host.

## Research portfolio

The Research Evidence Registry covers **23 experiments** across four credit domains. Each has its own event definition, population and review policy. Compare results within the same study and evaluation partition.

| Study | Question | Evaluation |
| --- | --- | --- |
| [Taiwan credit cards](#taiwan-credit-cards) | Will an existing account record a payment default next month? | Stratified customer holdout within October 2005 |
| [SBA 7(a) loans](#sba-7a-loans) | Will a funded loan record a charge-off within 36 months of first disbursement? | Year-separated cohorts from retrospective loan snapshots |
| [South German Credit](#south-german-credit) | Which loans carry the recorded bad-credit label? | Five stratified folds with pooled out-of-fold scores |
| [Auto Credit Research](#auto-credit-research) | Which securitized loans record a positive principal charge-off in the first full month after filing? | Monthly queues within trusts, with separate tests across trusts and sponsors |

<details>
<summary><strong>Browse the registry and inspect replay coverage</strong></summary>

![Benchmark Explorer showing study populations, horizons and evaluation designs](docs/assets/workspace/benchmark-explorer.png)

**Recheck reports** compares the served files with recorded evidence. Training a model again requires its original inputs and environment. See [Reproducibility](#reproducibility).

</details>

### Taiwan credit cards

The frozen review policy flagged **580 of 6,000** held-out accounts. Those accounts contained **414 of 1,327** recorded payment defaults. The queue covered **9.67%** of accounts and captured **31.20%** of events. [Locked evaluation](reports/uci350-holdout.json)

The [UCI dataset](docs/dataset.md) contains 30,000 customers. The model uses 19 inputs covering the credit limit and six months of repayment status, bills and payments. The selection process compared logistic regression and XGBoost. The serving model uses raw XGBoost probabilities. AEGIS froze the review threshold at **0.569774** before scoring the holdout.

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

**Development validation** uses a separate set of 6,000 customers. In the 50–60% bin, the model predicted 55.30% on average and 67.25% of the 171 customers recorded an event. The overall error can hide local gaps. At the other extreme, the 90–100% bin contains one account, so a single outcome determines the entire observed rate.

![Development validation calibration by probability bin with account counts and predicted versus observed rates](docs/assets/workspace/calibration.png)

Across 2,000 bootstrap samples, reapplying each estimated threshold to the original validation customers gave a 2.5th–97.5th percentile range of **557–648 reviews**. This measures sampling variability within the cohort.

[Model comparison](reports/uci350-comparison.json) · [Calibration selection](reports/uci350-xgb-calibration.json) · [Threshold stability](reports/uci350-threshold-stability.json) · [Temporal validation protocol](docs/temporal-validation.md)

</details>

### SBA 7(a) loans

The target is a recorded charge-off within 36 months of first disbursement. In 2022 the two annual queues covered the same number of loans out of **45,285**, with **992** recorded charge-offs. The paired loan-bootstrap 95% interval for the difference in capture was **+2 to +56 cases**.

Boosting led in all four independently ranked quarterly queues. Its mean prediction was **1.49%** against **2.19%** observed. Quarterly counts need not sum to the annual result because each quarter has its own cutoff.

| Experiment | What changed | Finding |
| --- | --- | --- |
| [2017–2018](reports/sba7a-36m.json) | Amount alone versus five origination fields | 195 additional cases across two years at 10% review capacity. By published counts, 67 were already gained without loan term and 128 came when it was added. The term value at scoring time is unverified, so read this as provisional. See the [term assessment](reports/sba-term-assessment.json). |
| [2017–Sep 2019](reports/sba-challengers.json) | Logistic regression versus boosting with four common inputs | 587 versus 619 cases. Removing loan term after inspecting results makes this exploratory. |
| [2022](reports/sba-holdout-2022.json) | Same four inputs on a separately selected cohort | Boosting led by 27 cases at the same annual workload. |
| [Jan–Sep 2023](reports/sba-calibration-2023.json) | Intercept adjustment fitted on mature 2019 outcomes | Log loss worsened from 0.13208 to 0.13255. Both scores captured 275 cases. Mean risk fell from 1.65% to 1.60% against 3.07% observed. |

Retrospective snapshots cannot establish which field values were available at origination. The [revision audit](reports/sba-snapshot-revisions.json) and [period sensitivity analysis](reports/sba-temporal-sensitivity.json) examine this limitation. The [capacity study](reports/sba-capacity-2022.json) also supports cost scenarios using user-supplied assumptions. Capturing a case does not establish that a loss could have been prevented.

<details>
<summary><strong>Inspect the 2022 annual and quarterly queues</strong></summary>

The four common inputs are amount, sector, processing method and state. The design uses training outcomes whose observation windows closed before the evaluation period.

![SBA 2022 annual differences, paired interval and quarterly review counts](docs/assets/workspace/sba-review.png)

</details>

### South German Credit

Logistic regression ranked 1,000 loans using 17 inputs. Each loan received a score from a model trained on the other four folds. The highest-scored 100 loans contained **67 of 300 bad credits**, compared with **30** expected under random review. ROC-AUC was **0.771**. Log loss was **0.516** versus **0.611** for the training-fold event-rate baseline.

Because the sample overrepresents bad credits, the probabilities and review yield describe this sample. The dataset specifies no fixed prediction horizon. [Study code](benchmarks/south_german.py) · [Results](reports/south-german-credit.json) · [UCI source and attribution](RESEARCH.md#south-german-credit)

### Auto Credit Research

**Can probabilities improve while the review queue stays the same?** On Santander Drive 2024-3, an adjustment fitted on Santander Drive 2024-1 lowered log loss in **three of three months** and Brier score in **two of three**. Within each month, both methods selected exactly the same loans.

The study uses SEC ABS-EE filings. Loans may recur across months. The comparison excludes unknown outcomes and covers August–October 2026, the same months studied in other trusts. [Study design](docs/auto-confirmation.md) · [Monthly results](reports/auto-confirmation.json) · [Sponsor calibration](docs/auto-sponsor.md)

The [monthly portfolio report](docs/portfolio-auto.md) follows delinquency, charge-offs and recoveries of Bridgecrest 2024-1 over ten months. It is descriptive and adds no experiment.

<details>
<summary><strong>Inspect probability calibration and ranking across sponsors</strong></summary>

![Santander Drive 2024-3 monthly log loss and Brier changes after the fixed adjustment](docs/assets/workspace/auto-credit.png)

In the [Exeter comparison](reports/auto-exeter.json), the definition of a charge matters because the sponsor reports partial charges. For all positive principal charges, logistic regression captured the most cases and monotone boosting had the lowest portfolio log loss. The chart compares the selected pair at a fixed review budget.

![Exeter monthly differences in expected capture with paired intervals](docs/assets/workspace/exeter-charge-definitions.png)

</details>

**Planned evaluation** · The [Santander forward protocol](docs/santander-forward.md) specifies February–April 2027 outcomes. It remains outside the published count. A later test on the same trust can include returning loans.

## Governance and monitoring

Follow a prediction from the [model card](docs/model-card.md) to the [frozen policy](reports/uci350-operating-point.json), then inspect group-level errors and reconcile predictions with finalized outcomes.

<details>
<summary><strong>Model identity and demographic review</strong> · Selection rates, missed events and uncertainty</summary>

The governance workspace links the selected model to its booster and policy fingerprints. The audit uses validation customers. Focus the rate scale to compare groups while keeping the available confidence intervals in view.

![Validation selection rates, Wilson intervals and group calibration by recorded sex](docs/assets/workspace/governance.png)

Switching to **False negative rate** changes the denominator to customers with a recorded event. The intervals are marginal 95% Wilson intervals. Group differences warrant investigation and do not establish causality.

![False negative rates by age with missed events, denominators and Wilson intervals](docs/assets/workspace/demographic-audit.png)

[Demographic audit](reports/uci350-demographics.json) · [Repayment-code segments](reports/uci350-segments.json)

</details>

<details>
<summary><strong>Batch monitoring and monthly outcomes</strong> · Distribution shifts and label coverage</summary>

The population stability index compares validation and test distributions from October 2005. These customers share one outcome month, so the comparison cannot measure time drift.

![Validation and test score distributions with raw counts, percentages and population stability index](docs/assets/workspace/taiwan-score-differences.png)

The optional PostgreSQL ledger links recorded predictions to monthly results. AEGIS leaves performance metrics null while the outcome month is open or final labels are incomplete.

[Monitoring report](reports/uci350-monitoring.json) · [Ledger setup](RESEARCH.md#recorded-predictions-in-postgresql) · [Outcome reconciliation](RESEARCH.md#performance-after-outcomes-arrive)

</details>

For Taiwan, the holdout tests other customers in **October 2005**. Assessing later performance requires comparable account-level observations and finalized outcomes. [Eligibility protocol](docs/temporal-validation.md) · [Subgroup stability](docs/uci350-subgroup-stability.md)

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

Switch between base loss, stress loss and signed change. The chart displays up to eight accounts. Portfolio shares use the entire portfolio, including accounts outside the chart.

![Account contributions to the synthetic base loss of TWD 2,700](docs/assets/workspace/scenarios.png)

The user defines the event and supplies the assumptions. The engine makes no automatic substitution from the Taiwan payment score. These estimates do not represent an IFRS 9 allowance.

</details>

<details>
<summary><strong>Taiwan card market</strong> · Institution rankings and 141 months of disclosures</summary>

Explore cards in circulation, active cards and revolving balances in TWD million from January 2015 through September 2026. The source audit accepted 4,920 of 5,027 rows. Select an institution to inspect its history and check coverage for the selected month.

![Taiwan card market with September 2026 revolving balance rankings and institution-level card counts](docs/assets/workspace/market.png)

![Monthly revolving balances for a selected institution in TWD million](docs/assets/workspace/institution-history.png)

Institution-level data provide market context. They cannot validate account-level predictions. [Source and exclusions](docs/taiwan-card-market.md) · [Coverage report](reports/fsc45209-market.json)

</details>

## Reproducibility

The registry covers 6 Taiwan, 4 SBA, 1 South German and 12 auto experiments. Eleven individual lineage records and the [auto replay inventory](reports/recorded-auto-replays.json) connect primary reports to their sources. The [four supporting analyses](reports/supporting-replays.json) cover [feature ablation](docs/uci350-group-ablation.md), [refit stability](docs/uci350-refit-stability.md), [subgroup stability](docs/uci350-subgroup-stability.md) and [review economics](docs/sba-intervention-2022.md). The subgroup study reuses the 100 training refits. Only the default economic scenario belongs to this inventory. Run `.venv/bin/python -m aegis.supporting_evidence --check` in a prepared research checkout to rebuild all four.

| What to verify | Where to start |
| --- | --- |
| Inputs, splits and model selection | [Technical reference](RESEARCH.md) · [Model card](docs/model-card.md) |
| Published report and code fingerprints | [Source integrity](docs/source-integrity.md) · [Verification guide](RESEARCH.md#verify-research-evidence) |
| Study lineage | [Taiwan](reports/uci350-holdout.lineage.json) · [SBA 2022](reports/sba-holdout-2022.lineage.json) · [SBA 2023](reports/sba-calibration-2023.lineage.json) · [South German](reports/south-german-credit.lineage.json) |
| What is known about when a model input became available | [Feature Timing Catalog](docs/feature-timing-catalog.md) |
| Rebuild from raw filings | [Auto replay instructions](docs/auto-replays.md) |
| Implementation | [Python and FastAPI](src/aegis/) · [Dashboard](src/aegis/web/) · [Benchmark runners](benchmarks/) · [Published reports](reports/) |

For SBA 2022, the [current source receipt](reports/sba-holdout-2022.current-source.json) preserves the link to the original replay after a change to the recording helper. File hashes establish consistency with the recorded evidence. They cannot establish authorship or independent validation.

After setup, check the declared source files and report digests.

```bash
.venv/bin/python -m aegis.source_integrity
```

<details>
<summary><strong>Run the research release checks</strong></summary>

For the full checks, first [prepare the data](RESEARCH.md#reproduce-in-github-codespaces), [create the customer split](RESEARCH.md#freeze-the-modelling-cohort) and [rebuild the fitted model](RESEARCH.md#xgboost-probability-calibration). Then run the following from the repository root.

```bash
.venv/bin/python -m pip install -e '.[browser]'
.venv/bin/python -m playwright install --with-deps chromium
bash integration/check_research_release.sh
```

The release script checks dependencies, source integrity, the locked Taiwan evaluation, threshold stability and SBA period sensitivity. It runs unit, API and browser checks and rebuilds the supporting analyses. Individual replay rules may require identical bytes, equal parsed JSON or agreement within a stated numerical tolerance.

[PostgreSQL integration tests](RESEARCH.md#recorded-predictions-in-postgresql) require the ledger extra and a dedicated test database configured through `AEGIS_TEST_LEDGER_DSN`. Check the run output for skipped integrations. Rebuilding the auto studies from source filings is a separate operation.

</details>

[CI workflow](.github/workflows/checks.yml) · [Release evidence](docs/research-roadmap.md#release-evidence) · [Research roadmap](docs/research-roadmap.md) · [Historical review](docs/research-release-review.md)
