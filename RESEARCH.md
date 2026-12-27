<p align="center"><img src="docs/assets/aegis-shield.png" width="108" height="108" alt="AEGIS gold shield with an A monogram on navy"></p>

# AEGIS · Credit Risk Research and Model Governance

The Research Command Center at `/dashboard` connects four credit research domains and Taiwan institutional card statistics. Open `/dashboard/benchmarks` for study-specific results, methodology, source fingerprints and reproduction commands. [Current roadmap](docs/research-roadmap.md) · [Initial platform review](docs/research-platform-review.md)

The Taiwan serving model estimates the probability that an existing Taiwanese credit card account records a payment default in the following month. It connects each prediction to a frozen model, its evaluation evidence and the review policy that flagged the account.

## Verify research evidence

Choose the check that answers your question. Run commands from the repository root after setup.

| Question | Check | Scope |
| --- | --- | --- |
| Does the served report match its recorded evidence? | **Benchmark Explorer → Recheck reports** | Published bytes and study metadata. The browser reads existing evidence. |
| Are the declared source files consistent with the records? | `.venv/bin/python -m aegis.source_integrity` | Report digests followed by current file hashes. Auto studies share a source inventory. |
| Can I reproduce the supporting analyses? | `.venv/bin/python -m aegis.supporting_evidence --check` | Rebuilds four published outputs in a prepared research checkout. |
| Can I reproduce one SBA decision? | `.venv/bin/python -m aegis.decision_receipt sba-2022-marginal-10-15.json` | Supply the downloaded **Export selection** file. Recomputes both models’ results under the supplied assumptions. |

The [original SBA 2022 record](reports/sba-holdout-2022.lineage.json) preserves the historical recording helper. The [current source receipt](reports/sba-holdout-2022.current-source.json) links a separate replay to that history. Its revision identifies the checkout used to generate the receipt. The [source check](docs/source-integrity.md) accepts that documented helper change and checks the current files. File equality alone cannot establish authorship.

For SBA decisions, **Entire queue** starts at zero and **Additional reviews** starts at the previous budget. A preview leaves the selected row unchanged. The [selection format](docs/sba-intervention-2022.md#reproduce-a-selected-budget) uses integer USD cents and basis points. A successful check establishes arithmetic consistency under the chosen assumptions.

## Independent credit benchmarks

### Auto loan performance

The [auto workspace](http://127.0.0.1:8000/dashboard/benchmarks?study=auto) groups twelve experiments by calibration, ranking and coverage. A positive reported principal charge-off in the first full month after filing defines the primary event. The main comparison requires explicit nonnegative amounts. Omitted, negative and missing observations remain unknown. Reporting conventions differ across sponsors.

Start with the [Bridgecrest pilot](docs/auto-panel.md), then inspect [external evaluation](docs/auto-external.md), [frozen Exeter transfer](docs/auto-transport.md), [sponsor-specific calibration](docs/auto-sponsor.md) and the [separate Santander trust](docs/auto-confirmation.md). The same calendar months can recur across experiments. The [inventory](reports/recorded-auto-replays.json) records exact output comparisons and source fingerprints. See [reproduction instructions](docs/auto-replays.md) for the raw-data workflow.

### SBA 7(a) small-business loans

The study ranks funded loans by the risk of a recorded charge-off within 36 months of first disbursement. Each model trains on loans whose full outcome window closed before the evaluation year. Both models review the top 10% of that year's loans.

| Disbursement year | Loans reviewed | Charge-offs in cohort | Caught using amount alone | Caught using five origination fields |
|---|---:|---:|---:|---:|
| 2017 | 5,838 | 1,157 | 218 | 331 |
| 2018 | 5,352 | 932 | 166 | 248 |

At the same review capacity, the five-field model identified 195 additional cases across both years. By the published counts of nested models, 67 of these were already gained without loan term and 128 came when it was added. The split depends on the order in which fields are added and is not a causal estimate. The term value at scoring time is unverified and results that use it need re-evaluation, so read this gain as provisional ([term assessment](reports/sba-term-assessment.json)). Absolute risk was underestimated in 2018 (1.11% predicted on average versus 1.74% observed). The retrospective snapshot cannot reconstruct historical field revisions or reporting delays. [SBA study](benchmarks/aegis_sba_batch.py) · [Results](reports/sba7a-36m.json)

#### SBA challenger results

At a 10% review budget in each period (2017, 2018 and January–September 2019), histogram gradient boosting captured 619 recorded charge-offs versus 587 for logistic regression using the same four inputs and excluding loan term (+32 cases). The snapshot does not establish the loan term at origination. The term exclusion followed inspection of the results, making that comparison exploratory.

[Comparison code](benchmarks/sba_challengers.py) · [Results by period](reports/sba-challengers.json)

On the separately selected 2022 cohort (45,285 loans), the same four-input models reviewed 4,529 loans each. Boosting captured 343 of 992 recorded charge-offs versus 316 for logistic regression (+27, paired loan-bootstrap 95% interval +2 to +56). Boosting led in all four quarterly queues. Its mean predicted risk was 1.49% against 2.19% observed. Both models use retrospective SBA snapshots. [Holdout code](benchmarks/sba_holdout_2022.py) · [2022 report](reports/sba-holdout-2022.json)

#### SBA probability calibration

An intercept-only adjustment fitted on mature 2019 loan outcomes was evaluated on 36,655 loans funded from January through September 2023. The base model followed the 2022 training specification. Mean predicted risk moved from 1.65% to 1.60% against 3.07% observed. Log loss moved from 0.13208 to 0.13255. Both scores captured 275 charge-offs at the same 10% review budget. These figures describe a retrospective cohort. [Calibration code](benchmarks/sba_calibration_2023.py) · [2023 results](reports/sba-calibration-2023.json)

### South German Credit

A logistic regression uses 17 inputs and five stratified folds. Each loan receives a prediction from a model fitted on the other folds. Reviewing the highest-scored 100 of 1,000 loans captured 67 of the 300 bad credits. Random selection would capture 30 on average. ROC-AUC was 0.771 and log loss was 0.516, compared with 0.611 for the training-fold event rate. Bad credits were oversampled, so review yield and probabilities describe this sample. This experiment measures within-sample generalization across loans and supplies no evidence of later-period performance.

Run `python benchmarks/south_german.py` from the repository root using the project environment. The script downloads the original archive, verifies its checksum and regenerates the report. Source: Ulrike Grömping, *South German Credit*, UCI Machine Learning Repository, CC BY 4.0. [Dataset](https://doi.org/10.24432/C5X89F) · [License](https://creativecommons.org/licenses/by/4.0/) · [Results](reports/south-german-credit.json)

## Run the dashboard

From the repository root in a Python 3.12 Linux x86-64 Codespace:

```sh
make setup && make demo-check && make api
```

Open forwarded port **8000** and go to `/dashboard`. The bundled model supports the demo without retraining. Explore a risk band, select an example account to download its explanation, or open **Governance** to inspect the model card and demographic review rates. The API documentation is at `/docs`.

## What the evidence supports

| Question | Evidence |
|---|---|
| How well did the model predict October 2005 defaults? | On 6,000 held-out accounts, raw XGBoost achieved ROC-AUC **0.7753** and log loss **0.4316**. The split evaluates customers within one historical cohort. [Holdout report](reports/uci350-holdout.json) |
| What did the review threshold deliver? | The frozen 56.98% threshold flagged **580 of 6,000 accounts**. Those accounts contained **414 of 1,327 defaults** (31.20% capture). [Review policy](reports/uci350-operating-point.json) |
| How does the policy affect different groups? | Group counts, selection rates and uncertainty describe 6,000 development-validation accounts. The audit supports investigation of disparities. [Model card](docs/model-card.md) · [Demographic audit](reports/uci350-demographics.json) |
| What do later Taiwan observations measure? | Monthly Banking Bureau disclosures describe institutions, cards and revolving balances. Testing the model in a later period still requires linked account inputs and outcomes. [Taiwan card market](#taiwan-card-market) |
| Can a later cohort be evaluated? | The intake checks score dates, input availability, label finalization and account overlap. The replay scores supplied accounts in batches. The bundled example uses synthetic accounts. [Temporal validation protocol](docs/temporal-validation.md) |

## Taiwan card market

Open **Taiwan card market** in the dashboard sidebar. Select an observation month and compare reporting institutions by cards in circulation, active cards or revolving balance (TWD million). **Source and coverage** shows exclusions and the source file fingerprint.

The bundled Banking Bureau snapshot covers 141 months from January 2015 through September 2026. Of 5,027 source rows, 4,920 passed the intake checks. The report identifies 31 rows with unusable period fields and 76 with ambiguous institution-month keys. September 2026 has 33 usable institution records. Coverage can vary by month, so the dashboard reports institution observations individually.

These disclosures describe the card market at the institution level. Evaluating AEGIS on a later period requires account-level model inputs linked to the following month's payment outcome. Reproduce the selected month's observations from the bundled source with `.venv/bin/python -m aegis.taiwan_cards --month 2026-09`. [Official dataset](https://data.gov.tw/dataset/45209) · [Source and methodology](docs/taiwan-card-market.md) · [Published report](reports/fsc45209-market.json)

## Explore the implementation

- **Model research:** [source audit](#what-the-source-audit-found), [model comparison](#xgboost-comparison), [calibration](#xgboost-probability-calibration) and [local explanations](#explaining-the-selected-xgboost-model).
- **Risk analysis:** [portfolio summary](#portfolio-risk-summary), [review capacity](#review-capacity-sensitivity), the [monthly auto portfolio report](docs/portfolio-auto.md) and [hypothetical loss scenarios](#hypothetical-one-month-loss-scenario). Monetary scenario results depend on supplied PD, LGD and EAD assumptions.
- **Monitoring:** [batch score comparisons](#batch-monitoring), [optional PostgreSQL ledger](#recorded-predictions-in-postgresql) and [outcome reconciliation](#performance-after-outcomes-arrive). Monthly performance metrics require complete finalized labels.
- **Reproducibility:** [rebuild the research cohort](#freeze-the-modelling-cohort) or [verify the published release](#verify-the-published-model-release).

## What the source audit found

| Measure | Result |
|---|---:|
| Customer records / distinct customer IDs | 30,000 / 30,000 |
| Positive October 2005 labels | 6,636 (22.12%) |
| Missing cells across 25 fields | 0 |
| Customers with at least one repayment-status code outside the published dictionary | 25,939 |
| Customers with at least one negative monthly statement | 1,930 |

Values 0 and −2 appear in the monthly repayment fields. A complete table can still have ambiguous data. AEGIS retains the codes and reports their frequencies. The event rate above describes the workbook. The validation comparison appears below.

[Dataset and prediction contract](docs/dataset.md) · [Machine-readable audit and fingerprints](reports/uci350-audit.json)

## Reproduce in GitHub Codespaces

Open the repository in a Python 3.12 Codespace. The included dev container runs `make setup` when created. For local Linux development or a Codespace created before this configuration was added, run `make setup` first.

```sh
make test
make audit
```

The first audit downloads the official UCI archive and verifies its pinned SHA-256 checksum. Subsequent runs use the verified local cache. The command rewrites `reports/uci350-audit.json` after a successful audit. CI repeats the checks and compares the generated report with the committed version. A clean checkout needs Python 3.12, make, and internet access for initial setup and data retrieval.

## Freeze the modelling cohort

Run `make split` to create `data/processed/customer-splits.csv` and the [split report](reports/uci350-split.json). The manifest contains only the customer ID and partition. The report records its fingerprint, the input archive fingerprint and the 19 eligible September-close input fields.

We reserve 20% of each outcome class for validation and 20% for the final test, rounding each holdout to the nearest whole customer. The remainder goes to training. Within each class we sort the SHA-256 digest of the ASCII string `42:<customer_id>` (numeric ID breaks ties). A change in workbook row order therefore preserves assignment. Customer IDs are join keys. The outcome is used for stratification; neither is a model input.

Fit preprocessing and candidate models on training customers. Use validation for development decisions and preserve the test customers for the final locked-model evaluation. All labels refer to October 2005, so this split measures within-cohort generalization. Demographic fields remain available separately for segment audits.

## Validation baseline

Run `make setup && make test && make split && make baseline` from the repository root. The command verifies the customer manifest against the split report, trains on 18,000 customers and scores the 6,000 validation customers. The 6,000 final test customers are skipped. The reference assigns the training event rate to every customer.

The 6 monthly status fields use one-hot encoding so undocumented codes retain distinct categories. The 13 monetary fields are standardized. All transformations fit on training customers only. The logistic pipeline uses L2 regularization with C=1, the liblinear solver, seed 42 and ordinary unweighted observations. Its probabilities are the original model estimates. At 10% review capacity, ties at the cutoff receive proportional credit. This represents expected capture under random tie-breaking.

| Validation measure | Constant reference | Logistic regression |
|---|---:|---:|
| ROC-AUC | 0.5000 | 0.7706 |
| Average precision | 0.2212 | 0.5457 |
| Brier score | 0.1723 | 0.1346 |
| Log loss | 0.5284 | 0.4334 |
| Event capture at 10% review capacity | 10.00% | 31.65% |

The [validation report](reports/uci350-baseline.json) records metrics, feature order and source fingerprints. The local fitted pipeline is saved to `artifacts/baseline-v1.joblib`.

## Probability calibration

After `make setup` and `make split`, run `make calibration`. A sigmoid mapping is fitted on out-of-fold decision scores from five stratified training folds (seed 42). Each fold fits its own preprocessing. The underlying classifier is then fitted on all 18,000 training customers. Both variants are evaluated on the same 6,000 validation customers. Final test customers are excluded.

| Validation measure (lower is better) | Raw logistic | Sigmoid |
|---|---:|---:|
| Brier score | 0.134623 | 0.134700 |
| Log loss | 0.433375 | 0.433491 |
| Expected calibration error | 0.014671 | 0.017532 |

Retain raw logistic as the reference for the next model comparison. The differences in this cohort are small. ECE uses ten equal-width probability intervals and weights each absolute gap by its customer count. Empty intervals carry zero weight. Boundary values enter the upper interval and 1 belongs to the last interval. Results depend on the binning choice.

![Validation reliability diagram](reports/uci350-calibration.png)

For the raw model, the 50–60% interval contains 178 customers with mean predicted risk 55.6% and observed frequency 63.5%. The 90–100% interval contains only three raw predictions and two sigmoid predictions. Estimates there are particularly uncertain. The [calibration report](reports/uci350-calibration.json) includes the counts and observed frequencies for every interval.

## XGBoost comparison

Run `make setup && make test && make split && make compare`. Both models use the frozen training and validation partitions and the same 19 raw inputs. The tree pipeline uses dense, one-hot repayment codes and scaled numeric amounts, preserving explicit zeroes. The CPU challenger uses histogram trees, learning rate 0.05, minimum child weight 5, L2 regularization 1 and seed 42. Three stratified folds within training compare depths 3 and 4 and tree counts 100 and 220 by mean log loss. Depth 3 with 220 trees wins this search.

| Validation measure | Raw logistic | Raw XGBoost |
|---|---:|---:|
| Log loss | 0.433375 | 0.425319 |
| Brier score | 0.134623 | 0.132457 |
| ROC-AUC | 0.770586 | 0.780459 |
| Average precision | 0.545704 | 0.563384 |
| Event capture at 10% review capacity | 31.65% | 32.33% |
| ECE (ten fixed bins) | 0.014671 | 0.017887 |

Selection rule: advance XGBoost only if the upper endpoint of the paired 95% bootstrap interval for its change in log loss is below zero. Otherwise retain logistic regression. Resample the 6,000 validation customers with replacement in 2,000 draws using seed 42, keeping both predictions together. The mean change is −0.00806 with interval [−0.01197, −0.00436]. The interval describes validation sampling variation conditional on these fitted models and this historical cohort.

XGBoost advances for further validation. Its binned calibration error is higher, and the capture gain at fixed review capacity is modest. This selection used validation customers only. The [comparison report](reports/uci350-comparison.json) records all four training CV scores, validation metrics and per-band counts. The fitted challenger and its input contract are stored locally in `artifacts/xgboost-v1.joblib`.

### CatBoost challenger study

Four ordered-boosting configurations used the same 19 fields and three stratified training folds as the XGBoost search. CatBoost treated six repayment codes as native categories. Training CV selected depth 4 and 220 iterations. Both models were then scored on the same 6,000 development-validation accounts.

| Validation measure | Frozen XGBoost | CatBoost |
|---|---:|---:|
| Log loss (primary) | 0.42532 | 0.42568 |
| ROC-AUC | 0.78046 | 0.77960 |
| Average precision | 0.56338 | 0.56836 |
| Brier score | 0.13246 | 0.13250 |
| Fixed-bin calibration error | 0.01789 | 0.01259 |
| Events captured in 600 review slots | 429 | 429 |

CatBoost minus XGBoost log loss was +0.00036 (paired 95% bootstrap interval −0.00181 to +0.00258, 2,000 draws). XGBoost remains the serving model. The comparison is exploratory because this validation cohort informed previous model choices. The experiment used training and validation partitions only. [Study results and parameters](reports/uci350-catboost-study.json)

After preparing the split and selected XGBoost artifact, run:

```sh
.venv/bin/python -m pip install -e '.[research-catboost]'
.venv/bin/python -m aegis.catboost_study
```

## XGBoost probability calibration

Run `make calibrate-xgb` after `make split`. The command reads the training-selected hyperparameters from the comparison report and checks the data, split, feature order and XGBoost version. Five stratified folds within the 18,000 training customers produce out-of-fold tree margins for the sigmoid fit. Each fold fits its own preprocessing. One base model is then refitted on all training customers and scored both ways on the same 6,000 validation customers.

| Validation measure | Raw XGBoost | Sigmoid XGBoost |
|---|---:|---:|
| Log loss | 0.425319 | 0.425270 |
| Brier score | 0.132457 | 0.132431 |
| ECE (ten fixed bins) | 0.017887 | 0.018062 |

Retain the raw mapping unless the upper endpoint of the paired 95% bootstrap interval for sigmoid minus raw log loss falls below zero. The observed difference is −0.000049 with interval [−0.000151, 0.000041], so raw XGBoost advances. The interval holds both fitted models fixed. Reuse of the validation cohort for model and calibration selection makes an independent final evaluation necessary.

The [validation report](reports/uci350-xgb-calibration.json) records the selection, fingerprints, scores and counts per probability band. The [reliability diagram](reports/uci350-xgb-calibration.png) plots the observed event frequency against the mean prediction in each occupied band. The selected model is saved locally to `artifacts/selected-xgboost-v1.joblib`.

## Explaining the selected XGBoost model

Run `make explain` after `make calibrate-xgb`. The command loads the selected model, verifies its calibration report and computes native TreeSHAP contributions for each validation customer. The implementation adds together all one-hot contributions from each monthly repayment field, including inactive indicators. It then ranks the 19 original fields by their mean absolute grouped contribution. The method uses the fitted trees' internal reference distribution. See the [XGBoost prediction reference](https://xgboost.readthedocs.io/en/stable/prediction.html).

The largest mean absolute contributions are September repayment status (`PAY_0`, 0.369), credit limit (`LIMIT_BAL`, 0.185) and August repayment status (`PAY_2`, 0.143). Units are log-odds of the recorded next-month payment event. A positive local contribution moves the model score up from its reference value. Its magnitude in probability units depends on the starting score. Correlated monthly inputs can share attribution. These values describe model predictions and do not establish the effect of changing a customer's behaviour.

The [explanation report](reports/uci350-explanations.json) includes three validation examples selected by predicted risk, without consulting outcomes. Predictions are sorted in ascending order with ties in workbook order. Examples use the zero-based rank obtained by rounding down the 10th, 50th and 90th percentile positions. For example, the 90th-percentile customer has predicted risk 56.88%. August and September repayment status contribute +0.628 and +0.474 log-odds, respectively. The report contains all 19 signed contributions. For every row, AEGIS verifies that adding the contributions to the base value recovers the margin and that the logistic transformation recovers the selected pipeline's probability. The reported maximum probability discrepancy across 6,000 rows was below 0.000001.

## Validation review threshold and risk bands

Run `make operating-point` after `make calibrate-xgb`. AEGIS uses the existing 10% review-capacity scenario to set a score threshold from validation predictions alone. For each tenth, take the observed score at zero-based position floor(n × tenth / 10) in ascending order. Apply these nine fixed boundaries to future scores. Assign equality to the higher band and include every customer tied at the review cutoff. Ties or a different score distribution can change the review volume.

On this cohort the cutoff was 0.5697740316390991. Of 6,000 validation customers, 600 met or exceeded the cutoff. Of those customers, 429 experienced the recorded next-month event and 171 did not. The queue captured 32.33% of the 1,327 events and its observed event rate was 71.50%. Another 898 events occurred outside the queue. Gini was 0.5609 and the maximum separation between true- and false-positive rates (KS) was 0.4524 across all score thresholds.

The [operating-point report](reports/uci350-operating-point.json) records all score cutoffs at full precision, the confusion matrix and the predicted and observed rates in each band. The threshold describes a hypothetical review queue. No review budget, loss severity or decision costs are available to establish a profit-optimal policy. The final evaluation below uses these recorded cutoffs.

## Final held-out evaluation

Run `make holdout` with the selected artifact from `make calibrate-xgb`. A fresh checkout also requires `make setup`, `make audit` and `make split` before calibration. The evaluator reads the operating-point report committed in `44f92c6`, checks its SHA-256 digest, checks the booster and split fingerprints, and scores the test customers with the existing pipeline. The nine validation band boundaries and the review threshold are fixed.

| Measure | Validation | Held-out test |
|---|---:|---:|
| ROC-AUC | 0.780459 | 0.775281 |
| Average precision | 0.563384 | 0.551328 |
| Brier score | 0.132457 | 0.135511 |
| Log loss | 0.425319 | 0.431559 |
| ECE, ten fixed probability bins | 0.017887 | 0.009763 |
| Customers reviewed | 600 / 6,000 | 580 / 6,000 |
| Recorded events captured | 429 / 1,327 | 414 / 1,327 |

At the fixed threshold of 0.5697740316390991, the test queue contained 414 customers with the event and 166 without it. A further 913 events occurred outside the queue. The queue event rate was 71.38%, and it captured 31.20% of all recorded events. Mean predicted risk was 21.79% against an observed 22.12%.

The 95% bootstrap interval for test ROC-AUC was 0.7607–0.7893. Intervals use 2,000 customer resamples with replacement within each observed outcome class, seed 42, with the model and review policy held fixed. They describe sampling uncertainty within this cohort at its observed event frequency. All outcomes are from October 2005. Generalization to a later period requires a separately dated cohort. This holdout has now been evaluated and should no longer serve as an untouched benchmark for models changed using its results. [Full test metrics, risk bands and intervals](reports/uci350-holdout.json)

## Prediction and explanation API

From a fresh checkout on Linux x86-64 with Python 3.12, run `make setup && make demo-check && make api` at the repository root. Open port 8000 in Codespaces. The demo uses the versioned research pipeline in `src/aegis/models/` and the published reports. Startup verifies the complete model file before deserialization, then checks the booster and research policy. Rebuilding the research evaluation with `make release-check` also requires the training artifacts and dataset described below.

Open port 8000 through Codespaces and append `/docs`. The two risk endpoints include a synthetic account under **Try it out**. Enter the 19 numeric model fields as JSON integers. Monthly fields run from September to April in the historical feature contract. Statement amounts may be negative. Monetary values are whole New Taiwan dollars. The status codes include the observed values −2 and 0 and the documented codes −1 and 1 through 9.

| Method | Path | Result |
|---|---|---|
| GET | `/health` | Readiness after model loading |
| POST | `/api/v1/portfolio/summary` | Account-weighted risk, expected event count, frozen review queue and ten risk bands |
| POST | `/api/v1/risk/predict` | One-month event probability, model ID, frozen threshold and review flag |
| POST | `/api/v1/risk/explain` | Same prediction plus base margin and all 19 signed contributions in log-odds |
| GET | `/api/v1/models` | Model ID, target, population and validation scope |
| GET | `/api/v1/models/uci350-xgb-raw-v1/metrics` | Held-out cohort size, event count, discrimination, probability quality and review counts |

The review flag includes equality at the threshold. Its use is a hypothetical review queue for existing card accounts. Validation errors return HTTP 422. Global explanations and complete band-level evaluation remain available in the versioned reports.

### Download an account assessment

In `/docs`, open `POST /api/v1/risk/report` and run the same request as `/predict`.
Download the returned HTML file and open it locally. It works offline and can be printed from the browser. The first page summarizes the one-month prediction, review threshold, leading contribution and held-out performance. The detail table pairs each of the 19 inputs with its signed TreeSHAP contribution. The API builds the document from the submitted account and the loaded model at request time.

## Batch monitoring

Run `make monitor` after producing the selected model and split manifest. The [monitoring report](reports/uci350-monitoring.json) compares the 6,000 validation customers with the 6,000 held-out customers. Both belong to the October 2005 outcome cohort. This example measures differences between customer samples within one period. A temporal assessment requires a separately dated incoming batch.

The command uses the frozen review-policy boundaries for scores. For each numeric input, it sorts validation values and takes the observations at zero-based positions floor(n × j / 10) for j from 1 through 9, collapsing duplicate cutoffs. Equality enters the higher bin. The end bins extend to the tails. The report counts current values outside the reference minimum and maximum separately. Each repayment-status code from −2 through 9 has its own bin.

For each distribution, add 0.5 to every bin count in each sample and normalize each sample to sum to one. With validation proportions p and current proportions q, PSI is the sum of (q − p) × ln(q / p) over bins. The JSON includes cutoffs and unsmoothed counts so readers can reproduce the statistic. Sample size, binning and smoothing affect its interpretation, particularly for small batches. No universal alert threshold is assumed. [Yurdakul and Naranjo, *Statistical Properties of the Population Stability Index*](https://files.wmich.edu/s3fs-public/attachments/u730/2022/PSIfinal.pdf)

The observed score PSI was 0.004496. The fixed review rule flagged 600 validation customers and 580 held-out customers. Distribution comparisons use only inputs and model scores. Measuring a change in discrimination or calibration requires observed outcomes.

For an incoming batch, supply one JSON object per nonblank line with the same 19 integer inputs as `/api/v1/risk/predict`. Run from the repository root with the validation workbook, split manifest and selected artifact available. The command writes an aggregate report to standard output. Invalid records stop processing and identify the input line.

```sh
.venv/bin/python -m aegis.monitor --input accounts.jsonl > batch-monitoring.json
```

## Performance after outcomes arrive

Run `make outcomes` to reproduce the [historical outcome report](reports/uci350-outcomes.json) with the selected artifact. This September-to-October 2005 replay uses the same 6,000 held-out accounts as the published evaluation. Its prediction IDs are replay-only row keys. It provides an end-to-end reconciliation check. Evidence about later periods requires separate monthly snapshots.

To evaluate your own snapshot, save the full-precision probability and model ID returned at scoring time. The caller supplies a unique prediction ID and a score month and retains the complete prediction ledger, including accounts below the review threshold. The standard prediction endpoint leaves storage to the caller. The optional recorded endpoint below can retain predictions in PostgreSQL. Final labels must describe the next calendar month's recorded payment event using the same target definition. Supply both exports as known at the end of the last fully closed calendar month.

Example line in `predictions.jsonl` (synthetic account):

```json
{"prediction_id":"demo-1","model_id":"uci350-xgb-raw-v1","score_month":"2024-12","default_probability":0.5938276648521423}
```

Corresponding line in `outcomes.jsonl` (illustrative final label):

```json
{"prediction_id":"demo-1","outcome_month":"2025-01","event":1}
```

```sh
.venv/bin/python -m aegis.outcomes --predictions predictions.jsonl \
  --outcomes outcomes.jsonl --closed-through 2025-01 > monthly-performance.json
```

The command joins IDs regardless of file order and scores the saved probabilities against the original review threshold. It reports counts for cohorts awaiting their horizon and for closed cohorts with missing outcomes. It computes metrics only when every supplied prediction in that month has a final label. An empty outcome file represents zero received labels. Duplicate IDs, unmatched labels and labels from the wrong month fail validation.

Each complete cohort reports observed and predicted event rates, Brier score, log loss, ten-bin ECE and event capture. A cohort with both classes also receives ROC-AUC and average precision. Single-class cohorts return null for these ranking metrics. Recall is null when there are no events. Interpret month-to-month differences alongside cohort sizes and event counts. The report summarizes observed performance without an automatic degradation threshold.


## Portfolio risk summary

Open `POST /api/v1/portfolio/summary` in `/docs` and execute the two-account example. Send an object with an `accounts` array containing 1 to 6,000 accounts from the same observation month. Each row uses the same 19-field schema as the prediction endpoint. The caller supplies one row per account. Identical feature vectors can represent distinct accounts and each row receives equal weight. An invalid row causes the entire request to return HTTP 422.

The response reports the mean one-month event probability, the sum of probabilities (the model-implied expected number of accounts with an event), the number and share flagged for review, and a breakdown across all ten frozen validation bands. Each band includes its account count, share and mean predicted probability. Empty bands have a null mean. The nine cutoffs appear in ascending order and a score on a boundary enters the higher band. The last band is the review queue. The endpoint returns aggregate counts and probabilities without labels or monetary loss estimates.

The two synthetic accounts in the API example have a mean predicted probability of 37.16% and one account flagged. Submitting the 6,000 historical test inputs gives a mean predicted probability of 21.79%, an expected event count of 1,307.59, and 580 flagged accounts. The realized event count in the independent archived evaluation is 1,327. [Held-out evaluation](reports/uci350-holdout.json)

## Research dashboard

Run `make api` and open `/dashboard` on the forwarded port. The default view shows aggregate results for the October 2005 held-out accounts. Select the synthetic two-account example or import a JSON file using the portfolio API's `{"accounts": [...]}` body. The dashboard sends that batch to the existing portfolio endpoint. For a submitted account it also calls the explanation endpoint and displays the five largest signed contributions. Imported accounts are held in page memory until the page is reloaded.

The default chart pairs the mean prediction with the observed next-month default rate in each of the ten frozen risk bands. Select a band to inspect its rates and account count. The review card shows event capture across the full cohort and the observed default rate among flagged accounts. For synthetic and imported accounts, the chart shows predicted risk and the card reports queue volume. The model evidence section stays tied to the historical evaluation as the selected portfolio changes. It includes validation model comparisons, held-out calibration and within-cohort score PSI. Prospective performance still requires later cohorts with observed outcomes.

## Validation by repayment status

Open **Model validation** in the dashboard or visit `/dashboard/validation`. The study compares frozen XGBoost predictions with a benchmark trained on September repayment code alone. On the 6,000 development-validation accounts the benchmark and XGBoost achieved log loss of 0.44590 and 0.42532, respectively. At equal 10% review capacity their expected capture was 32.82% and 32.33%, respectively, with proportional credit for ties. The capture difference includes a paired outcome-stratified interval from 2,000 bootstrap samples (seed 42), rebuilding each queue on every sample. The paired log-loss comparison has a 95% customer bootstrap interval conditional on the fitted models.

The segment view uses the inclusive frozen XGBoost threshold. Exploratory groups follow the raw code boundary at 2. Smaller codes include undocumented values. Within each group, counts and Wilson intervals accompany capture, and the account table compares average predictions with observed rates. All results on this page come from the validation cohort. Run `make segments` after `make split` and `make calibrate-xgb` to reproduce them.

[Validation report](reports/uci350-segments.json) · [Research and engineering priorities](docs/research-roadmap.md)

### Information availability study

Run `make availability` after building the frozen model and customer split. Two refitted challengers measure sensitivity to unavailable September fields in the historical validation cohort. [Availability report](reports/uci350-availability.json) · [External data assessment and temporal protocol](docs/temporal-validation.md)

### Model card and demographic audit

[Model card](docs/model-card.md) · [Validation demographic audit](reports/uci350-demographics.json). Run `make demographics` after generating the selected artifact and split. The report evaluates the same frozen review policy across source-recorded sex, age and education, with error-rate denominators and interval estimates.

### Review capacity sensitivity

Run `make capacity` with the selected model artifact and frozen split. The [capacity report](reports/uci350-capacity.json) compares raw XGBoost with the training-derived September repayment-code benchmark on 6,000 validation accounts (1,327 events). Each model ranks the same accounts at each budget. Review slots are allocated uniformly in expectation among customers tied at the boundary. Fractional event counts average over that tie allocation.

| Validation review slots | Status-only capture | XGBoost capture | Difference in percentage points (95% interval) |
|---:|---:|---:|---:|
| 300 (5%) | 16.71% | 17.33% | +0.62 (−0.29 to +1.70) |
| 600 (10%) | 32.82% | 32.33% | −0.50 (−1.47 to +0.50) |
| 1,200 (20%) | 48.54% | 53.14% | +4.61 (+3.21 to +5.91) |

Intervals are pointwise, conditional on the fitted models and observed event count, from 2,000 paired customer resamples stratified by outcome. Both queues are rebuilt for each resample. At 20% capacity XGBoost captures about 61 additional recorded events relative to the benchmark at the same workload. Review costs and intervention effects would be required to estimate savings or select an economically optimal capacity. The serving policy continues to use its published validation threshold.

## Hypothetical one-month loss scenario

Run `make loss-scenario` to calculate undiscounted expected losses for two synthetic accounts. To evaluate a custom scenario, copy [the JSON example](examples/loss-scenario.json) and run:

```sh
.venv/bin/python -m aegis.loss_scenario my-scenario.json > scenario-result.json
```

One input file describes one as-of date, next-month event definition, assumption source and currency (TWD). Enter each account once. PD is the assumed probability of that event within the horizon. EAD is the assumed exposure in TWD if the event occurs. LGD is the assumed fraction of that exposure lost given the event. Supply rates between zero and one with up to eight decimal places, and nonnegative exposures with up to two decimal places. Use decimal strings for portable numeric precision.

Under fixed conditional EAD and LGD, each row contributes PD × LGD × EAD. The portfolio total sums individual contributions before rounding. The example yields 700 TWD plus 2,000 TWD, for 2,700 TWD of expected loss on 150,000 TWD of assumed exposure. Values and event definitions are supplied by the scenario author. The UCI model targets a provider-defined payment event with unknown days-past-due criteria. Its scores cannot be substituted for the example's 90-day event without evidence of target alignment. The scenario contains illustrative severity and exposure assumptions. An accounting allowance would also require, among other inputs, discounting and probability-weighted forward-looking outcomes. [IFRS 9 measurement considerations](https://www.ifrs.org/news-and-events/updates/ifric/2022/ifric-update-march-2022/)

### Compare a base case and a stress case

Run `make loss-stress` or pass `--stress other-scenario.json` to the loss scenario command. Give each scenario a distinct ID and describe its assumptions. Both files must use the same as-of date, currency, horizon, event definition and account IDs. Accounts are paired by ID regardless of input order. The signed change is stress loss less base loss, calculated before rounding.

In the [synthetic stress example](examples/loss-stress.json) PD rises by 50% relative to base for both accounts, LGD rises to 40% and 60%, and the second account's assumed exposure at default rises to 55,000 TWD. Exposure totals rise from 150,000 to 155,000 TWD. Conditional expected loss rises from 2,700 to 5,160 TWD. Of the 2,460 TWD increase, 500 comes from the first account and 1,960 from the second. This sensitivity exercise compares two sets of user-supplied assumptions. It assigns no occurrence probability to either scenario.

### Verify the published model release

After `make setup && make audit && make split && make calibrate-xgb`, run `make release-check`. It recomputes the October 2005 holdout report in memory, verifies the archived file's SHA-256 fingerprint, and compares the complete serialized evaluation byte for byte. It then runs the HTTP integration suite, including two fixed synthetic requests on opposite sides of the review threshold. Their expected probabilities are recorded independently of the loaded artifact, with absolute tolerance 1e-7. CI runs the same check after rebuilding the selected model. The historical test cohort is reused here to detect software or artifact changes. Independent evidence for a new model version requires another evaluation cohort.

### Recorded predictions in PostgreSQL

Generate a local development password once, retain it for the lifetime of the volume, and run these commands from the repo root. The example assumes a hex password. Set the DSN in the process that starts the API.

```bash
export AEGIS_DB_PASSWORD="$(openssl rand -hex 24)"
docker compose -f compose.ledger.yml up -d --wait
export AEGIS_LEDGER_DSN="postgresql://aegis:${AEGIS_DB_PASSWORD}@127.0.0.1:55432/aegis"
.venv/bin/python -m pip install -e '.[ledger]'
.venv/bin/python -m aegis.ledger init
AEGIS_TEST_LEDGER_DSN="$AEGIS_LEDGER_DSN" .venv/bin/python -m pytest -q integration/test_ledger.py
```

POST to `/api/v1/risk/predict-recorded` with a caller-generated UUID in `prediction_id`, the observation month in `score_month` (YYYY-MM), and the standard prediction payload in `account`. Keep the UUID to join the finalized next-month outcome. Identical retries return the stored score and timestamp. Reusing the UUID with changed account inputs or month returns 409. A failed ledger write returns 503. The table stores the account input digest, score, threshold, model ID, score month and insertion time. It omits the raw financial inputs.

Export a snapshot with `.venv/bin/python -m aegis.ledger export > predictions.jsonl` for the outcome reconciliation command above. The export streams all recorded predictions. For a historical as-of analysis use a snapshot taken at that cutoff. Replayed historical observations carry their actual insertion time.

To evaluate one score month directly from the current ledger, set `AEGIS_LEDGER_DSN` and run from the repository root after the following calendar month closes:

```bash
.venv/bin/python -m aegis.ledger evaluate --score-month 2024-12 --outcomes january-final.jsonl
```

For a snapshot before the outcome month closes, supply the last finalized month with
`--closed-through YYYY-MM` and an empty outcomes file. The cohort is reported
as `awaiting_horizon`. Omitting the option assumes the outcome month has closed.

Supply finalized January 2025 labels for the December 2024 predictions using the JSONL format above. An empty file means zero labels received. Read coverage as `matched_final_outcomes / predictions`. Incomplete cohorts have null metrics. Rerun with the cumulative label file when more outcomes arrive. The query reads currently stored rows for that score month, including later inserts. Use a retained snapshot to reproduce what was known on an earlier date.

In the dashboard, choose **Monthly outcomes → Import outcome report** and select the JSON output of the evaluation command (redirect stdout to a file). For a working example, open `reports/uci350-outcomes.json`, the historical October 2005 replay. The browser reads the file locally. Score and outcome months, matched labels, pending labels and model metrics refer to the imported report, independently of the portfolio selector.
