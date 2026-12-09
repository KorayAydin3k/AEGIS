<p align="center"><img src="docs/assets/aegis-shield.png" width="108" height="108" alt="AEGIS gold shield with an A monogram on navy"></p>

# AEGIS · Credit Risk Modelling

AEGIS studies one-month payment-default risk for existing credit card clients. AEGIS compares logistic regression and XGBoost, evaluates their probability calibration and explains the selected raw XGBoost model. The frozen model scored ROC-AUC 0.7753 on 6,000 held-out customers from the same historical cohort. The published evidence remains anchored to that cohort. `config/datasets.yaml` registers each dated cohort with its source, and the outcome, intake and replay commands accept separately dated cohorts without changing the frozen model, threshold or policy digests. [Final evaluation](#final-held-out-evaluation) · [Later-cohort intake](#later-cohort-intake-and-cohort-replay)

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
make api-check
make browser-check
```

The first audit downloads the official UCI archive and verifies its pinned SHA-256 checksum. Subsequent runs use the verified local cache. The command rewrites `reports/uci350-audit.json` after a successful audit. CI repeats the checks and compares the generated report with the committed version. A clean checkout needs Python 3.12, make, and internet access for initial setup and data retrieval. `make api-check` runs the HTTP integration suite against the published artifact. `make browser-check` runs the Chromium dashboard suite and needs the `browser` extra and a Chromium binary. The `ledger` extra and a local PostgreSQL instance are required only for the recorded prediction workflow described below.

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

## Retraining on all development data (v2 candidate)

Run `make holdout-v2` to retrain the raw XGBoost pipeline on train + validation (24,000 customers instead of 18,000) and evaluate once on the frozen 6,000-customer test cohort. This measures whether using the validation customers for training too improves held-out discrimination, without changing the v1 release.

The command uses identical frozen hyperparameters to v1 raw XGBoost (histogram trees, depth 3, 220 trees, learning rate 0.05, minimum child weight 5, L2 regularization 1, seed 42). The v1 review threshold 0.5697740316390991 is carried forward unchanged, so the review policy is identical between versions and no test data influences the threshold.

| Measure | v1 (train 18,000) | v2 (train 24,000) |
|---|---:|---:|
| ROC-AUC | 0.775281 | 0.777336 |
| Average precision | 0.551328 | 0.554840 |
| Brier score | 0.135511 | 0.134898 |
| Log loss | 0.431559 | 0.430094 |
| Customers reviewed at frozen threshold | 580 / 6,000 | 591 / 6,000 |
| Recorded events captured | 414 / 1,327 | 422 / 1,327 |
| Recall at frozen threshold | 0.3120 | 0.3180 |

The 95% bootstrap interval for v2 test ROC-AUC was 0.7624–0.7916 (2,000 customer resamples, seed 42). It overlaps the v1 interval 0.7607–0.7893, so the improvement from using validation customers for training too is small and not statistically significant at the 95% level. The model card and selected artefact remain v1.

The evaluation saves `artifacts/selected-xgboost-v2.joblib` (local only, not committed) and writes [the v2 held-out report](reports/uci350-holdout-v2.json) with booster fingerprint `054de15dfb193876249b9d266bb7f3e0bc84038dca49985602760a746981be21`. The v1 report [`reports/uci350-holdout.json`](reports/uci350-holdout.json) and artefact are unchanged. CI recomputes the report and compares it byte for byte with `make holdout-v2 --check`.

This is a candidate only: promotion to a release requires a separate governance decision, a new model ID, and an independent evaluation cohort. The v2 evaluation used the test cohort once; further iteration on v2 using these test results would require a new untouched cohort. [Research and engineering priorities](docs/research-roadmap.md)

## Taiwan card market panel model (market-level, later cohort)

Run `make taiwan-panel` to fit a market-level delinquency model on the Taiwan Banking Bureau FSC card statistics panel (dataset 45209). The bundled reference copy is `data/reference/fsc45209.csv.gz` (18 columns, monthly 2015-01 through 2026-09, 40 institutions). This is a **market-level institution-month panel regression**, not an account-level probability model. It predicts each institution's current-month delinquency ratio from that institution's previous-month aggregates only, so every feature is known at the previous month-end.

The split is temporal: train <= 2022, validation 2023–24, test >= 2025. Institutions with fewer than 130 usable months are excluded.

| Measure | Value |
|---|---:|
| Model id | fsc-taiwan-panel-v1 |
| Source | Taiwan FSC Banking Bureau, dataset 45209 |
| Licence | Open Government Data License v1.0 |
| Observed months | 141 (2015-01 to 2026-09) |
| Institutions in panel | 32 |
| Panel rows | 4,458 |
| Train rows (<= 2022) | 3,040 |
| Validation rows (2023–24) | 757 |
| Test rows (>= 2025) | 661 |
| Test MAE | 0.0547 (baseline train mean 0.2106) |
| Test R² | +0.9392 (baseline −0.0011) |

The out-of-time test (2025–2026) beats the naive baseline that always predicts the training mean delinquency ratio. Features are lagged institution aggregates: revolving balance per active card, cash-advance share, new-card issuance rate, billing per active card, and the previous month's delinquency, allowance, interest income, merchant fee, charge-off and active-card counts.

The evaluation writes [`reports/fsc-taiwan-panel-v1.json`](reports/fsc-taiwan-panel-v1.json) with the source CSV SHA-256 `d4fb2450509de48073eb972cb3e0d070e31f7a85384bba84842b049f499009fd`. CI regenerates the report and compares it byte for byte with `make taiwan-panel --check`.

This model is a **market context indicator only**. It cannot be linked to the UCI account outcomes by account, cannot produce account-level probabilities, and cannot be used to evaluate or replace the frozen `uci350-xgb-raw-v1` card model. Account-level later-cohort evidence would require dated microdata with labels; no such cohort has been acquired or scored. [Taiwan card market observations](#taiwan-card-market-observations) · [Later-cohort data sources](#later-cohort-data-sources)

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
| GET | `/api/v1/dashboard/evidence` | Versioned held-out evidence, portfolio aggregates, comparison metrics and score PSI |
| GET | `/api/v1/dashboard/validation` | Development-cohort segment study under the frozen policy |
| GET | `/api/v1/governance/model-card` | Published model card bytes from `docs/model-card.md` |
| GET | `/api/v1/governance/demographics` | Published demographic audit bytes from `reports/uci350-demographics.json` |
| GET | `/api/v1/market/taiwan-cards` | Institution-level card market observations for a registered cohort and observation month |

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

### Multi-cohort population-shift monitoring

Run `make monitor-multi` to compare several dated incoming batches against the frozen validation cohort. Each `--input` is one unlabeled JSON Lines batch; pass `--cohort-id` for each batch in the same order. The command reports per-cohort score PSI against validation, mean prediction, implied event fraction, review-queue volume and the full score-bin comparison, ordered by cohort id. This monitors population shift for one fixed model and one historical outcome cohort; it does not validate labels.

```sh
.venv/bin/python -m aegis.monitor_multi \
  --input batch-2025-01.jsonl --cohort-id 2025-01 \
  --input batch-2025-02.jsonl --cohort-id 2025-02 \
  --as-of 2025-03-01 > monitoring-2025-03.json
```

Each cohort's score PSI uses the frozen validation band cutoffs with a 0.5 pseudocount per bin, so small cohorts are smoothed before normalizing. Read PSI alongside cohort size: a large PSI on a small cohort is weaker evidence than a moderate PSI on a large cohort. No universal alert threshold is assumed.

## Performance after outcomes arrive

Run `make outcomes` to reproduce the [historical outcome report](reports/uci350-outcomes.json) with the selected artifact. This September-to-October 2005 replay uses the same 6,000 held-out accounts as the published evaluation. Its prediction IDs are replay-only row keys and its cohort identifier is `uci350-2005`. It provides an end-to-end reconciliation check. Evidence about later periods requires separate monthly snapshots.

To evaluate your own snapshot, save the full-precision probability and model ID returned at scoring time. The caller supplies a unique prediction ID, a score month, the cohort identifier of the dated source and retains the complete prediction ledger, including accounts below the review threshold. The standard prediction endpoint leaves storage to the caller. The optional recorded endpoint below can retain predictions in PostgreSQL. Final labels must describe the next calendar month's recorded payment event using the same target definition. Supply both exports as known at the end of the last fully closed calendar month.

Example line in `predictions.jsonl` (synthetic account):

```json
{"prediction_id":"demo-1","model_id":"uci350-xgb-raw-v1","score_month":"2024-12","cohort_id":"uci350-2005","default_probability":0.5938276648521423}
```

Corresponding line in `outcomes.jsonl` (illustrative final label):

```json
{"prediction_id":"demo-1","outcome_month":"2025-01","event":1}
```

```sh
.venv/bin/python -m aegis.outcomes --predictions predictions.jsonl \
  --outcomes outcomes.jsonl --closed-through 2025-01 > monthly-performance.json
```

Every prediction carries the cohort identifier of its dated source, the model identifier, the score month and the full-precision probability. The cohort identifier is required and is not inferred from the file name. The command joins IDs regardless of file order and scores the saved probabilities against the original review threshold. It reports one row per score month, with the cohort identifier of that month, and rejects a score month that mixes cohort identifiers. A score month whose outcome month has not closed at the cutoff is reported as `awaiting_horizon` with null metrics. A closed score month with missing labels is reported as `incomplete`, with the matched count recorded and no performance estimated. Metrics are computed only when every supplied prediction in that month has a final label. An empty outcome file represents zero received labels. Duplicate IDs, unmatched labels and labels from the wrong month fail validation.

Each complete cohort reports observed and predicted event rates, Brier score, log loss, ten-bin ECE and event capture. A cohort with both classes also receives ROC-AUC and average precision. Single-class cohorts return null for these ranking metrics. Recall is null when there are no events. Interpret month-to-month differences alongside cohort sizes and event counts. The report summarizes observed performance without an automatic degradation threshold.


## Later-cohort intake and cohort replay

Run `.venv/bin/python -m aegis.temporal_intake metadata.csv --as-of YYYY-MM-DD` on a candidate's timing manifest before any scoring. The required CSV columns are `account_key,score_date,inputs_available_on,outcome_month,label_finalized_on`. Use pseudonymous keys, month-end score dates, the latest availability date across all 19 inputs and the following calendar month in YYYY-MM form. Leave the finalization date empty for pending outcomes. Dates use YYYY-MM-DD. The command counts accounts and finalized labels by outcome month, reports `unique_accounts` and `accounts_in_multiple_score_months`, and counts each returning account key once. It checks declared timing and coverage only. Passing a synthetic fixture exercises the reader only. [Timing protocol](docs/temporal-validation.md)

Run `.venv/bin/python -m aegis.cohort_replay metadata.csv accounts.jsonl --as-of YYYY-MM-DD --source "description" > monthly-demo.json` to score a supplied snapshot. Each JSONL row carries the pseudonymous key, score date, the 19 account inputs in serving order by month and a binary event or null while pending. Join keys must cover the timing manifest exactly once. The cutoff must be a month end and the source description must be non-empty. Rows are scored in bounded batches of 1,024 accounts and the batched scores are joined back to the manifest rows in file order. An unmatched, duplicated or inconsistent observation fails the run and identifies the input line.

The output is the cohort report described above, with the cohort identifier set to the supplied source. Metrics are computed only when every prediction in a score month has a final label. A score month whose outcome month has not closed is reported as `awaiting_horizon` with null metrics. No later cohort has been acquired or scored. The October 2005 result remains the historical benchmark. [Later-cohort data sources](docs/temporal-data-sources.md)

## Portfolio risk summary

Open `POST /api/v1/portfolio/summary` in `/docs` and execute the two-account example. Send an object with an `accounts` array containing 1 to 6,000 accounts from the same observation month. Each row uses the same 19-field schema as the prediction endpoint. The caller supplies one row per account. Identical feature vectors can represent distinct accounts and each row receives equal weight. An invalid row causes the entire request to return HTTP 422.

The response reports the mean one-month event probability, the sum of probabilities (the model-implied expected number of accounts with an event), the number and share flagged for review, and a breakdown across all ten frozen validation bands. Each band includes its account count, share and mean predicted probability. Empty bands have a null mean. The nine cutoffs appear in ascending order and a score on a boundary enters the higher band. The last band is the review queue. The endpoint returns aggregate counts and probabilities without labels or monetary loss estimates.

The two synthetic accounts in the API example have a mean predicted probability of 37.16% and one account flagged. Submitting the 6,000 historical test inputs gives a mean predicted probability of 21.79%, an expected event count of 1,307.59, and 580 flagged accounts. The realized event count in the independent archived evaluation is 1,327. [Held-out evaluation](reports/uci350-holdout.json)

## Research dashboard

Run `make api` and open `/dashboard` on the forwarded port. The default view shows aggregate results for the October 2005 held-out accounts. Select the synthetic two-account example or import a JSON file using the portfolio API's `{"accounts": [...]}` body. The dashboard sends that batch to the existing portfolio endpoint. For a submitted account it also calls the explanation endpoint and displays the five largest signed contributions. Imported accounts are held in page memory until the page is reloaded.

The default chart pairs the mean prediction with the observed next-month default rate in each of the ten frozen risk bands. Select a band to inspect its rates and account count. The review card shows event capture across the full cohort and the observed default rate among flagged accounts. For synthetic and imported accounts, the chart shows predicted risk and the card reports queue volume. The model evidence section stays tied to the historical evaluation as the selected portfolio changes. It includes validation model comparisons, held-out calibration and within-cohort score PSI. Prospective performance still requires later cohorts with observed outcomes.

The navigation also links **Model validation**, **Taiwan card market** and **Governance**. The validation page serves the development-cohort segment study under the frozen policy. The market page lists institution-level card observations for the selected month with the number of excluded rows for that month and across the source file. The governance page serves the published model card and the demographic validation audit. Imported and submitted portfolios remain in page memory and are not sent to these pages.

## Governance dashboard

Open **Governance** in the dashboard navigation or visit `/dashboard/governance`. The page serves the published research model card and the demographic validation audit from the versioned repository files. The model card is returned as `text/plain` and the audit as `application/json`, so the browser reads the same bytes used by the release check. A missing or unreadable file returns HTTP 503 and the page reports the gap instead of substituting an empty panel.

| Method | Path | Result |
|---|---|---|
| GET | `/api/v1/governance/model-card` | Published model card bytes from `docs/model-card.md` |
| GET | `/api/v1/governance/demographics` | Published demographic audit bytes from `reports/uci350-demographics.json` |

The audit panel groups the validation cohort by source-recorded sex, age and education. Each dimension partitions the same 6,000 accounts, and the table reports the flagged count, the selection rate and its 95% Wilson interval. The figures are the ones in the [demographic audit report](reports/uci350-demographics.json) and the model card. The page adds no new evidence and no new estimate.

## Validation by repayment status

Open **Model validation** in the dashboard or visit `/dashboard/validation`. The study compares frozen XGBoost predictions with a benchmark trained on September repayment code alone. On the 6,000 development-validation accounts the benchmark and XGBoost achieved log loss of 0.44590 and 0.42532, respectively. At equal 10% review capacity their expected capture was 32.82% and 32.33%, respectively, with proportional credit for ties. The capture difference includes a paired outcome-stratified interval from 2,000 bootstrap samples (seed 42), rebuilding each queue on every sample. The paired log-loss comparison has a 95% customer bootstrap interval conditional on the fitted models.

The segment view uses the inclusive frozen XGBoost threshold. Exploratory groups follow the raw code boundary at 2. Smaller codes include undocumented values. Within each group, counts and Wilson intervals accompany capture, and the account table compares average predictions with observed rates. All results on this page come from the validation cohort. Run `make segments` after `make split` and `make calibrate-xgb` to reproduce them.

[Validation report](reports/uci350-segments.json) · [Research and engineering priorities](docs/research-roadmap.md)

### Information availability study

Run `make availability` after building the frozen model and customer split. Two refitted challengers measure sensitivity to unavailable September fields in the historical validation cohort. [Availability report](reports/uci350-availability.json) · [External data assessment and temporal protocol](docs/temporal-validation.md)

### Later-cohort data sources

Reviewed 2026-12-07. No qualifying later cohort was acquired or scored. The review covers provider documentation only. The October 2005 result remains the historical benchmark. [Later-cohort data assessment](docs/temporal-data-sources.md)

| Provider | Decision |
|---|---|
| Original investigators or issuer | First route for the original label rule and a later comparable extract, subject to availability and approval. |
| Taiwan Joint Credit Information Center and a participating issuer | Best alternative partnership lead. Confirm eligibility, dated historical coverage, actual payment amounts and status mapping before requesting records. |
| Taiwan public banking statistics | Market context. Neither release permits prediction-to-outcome matching by account. |
| Federal Reserve FR Y-14M | Useful reporting definitions. Public extracts cannot validate individual probabilities. |
| American Express Default Prediction | Separate card-model benchmark with its own endpoint and sampling design. |
| Home Credit Default Risk | A previous card's monthly observations cannot be paired with the current application target. |
| Freddie Mac Single-Family Loan-Level Dataset | Suitable for a separately scoped temporal mortgage study. |

Before acquiring microdata, request a blank data dictionary, the sampling frame and the available calendar months; reconcile account units and statement timing; agree the next-month event definition, the denominator and the missing-label policy before observing outcomes; freeze the model fingerprint, preprocessing, threshold and mapping; and describe a later cohort from a different issuer as an external, later-period evaluation.

### Taiwan card market observations

Run `make taiwan-cards` to reproduce the published report, or `python -m aegis.taiwan_cards` to print it. Select another period with `--month 2020-01` and evaluate a different download by passing a local official CSV or gzip file as the positional argument. [Market report](reports/fsc45209-market.json) · [Source notes](docs/taiwan-card-market.md)

Source: Taiwan Financial Supervisory Commission, Banking Bureau, [dataset 45209](https://data.gov.tw/dataset/45209), distributed under the [Open Government Data License v1.0](https://data.gov.tw/license). The bundled gzip preserves the downloaded CSV bytes, including its BOM and line endings. The report records the SHA-256 of the uncompressed source, `d4fb2450509de48073eb972cb3e0d070e31f7a85384bba84842b049f499009fd`.

| Snapshot measure | Value |
|---|---:|
| Source rows | 5,027 |
| Accepted rows | 4,920 |
| Excluded rows | 107 |
| Observed months | 141 (2015-01 to 2026-09) |
| Institutions reported for 2026-09 | 33 |

The observation month comes from the period-end month and the ROC calendar year. The catalogue modification date describes metadata and is excluded from period selection. In 31 rows the period fields appear concatenated. Another 76 rows share a period, institution type and institution name with another row. All members of ambiguous groups are excluded and the report lists the original CSV line numbers. Cards are counts and revolving balances are millions of New Taiwan dollars. A reported zero is retained. The report supplies institution observations without computing a market total. Coverage may be incomplete, and differences in names over time may also reflect reporting changes.

These data cannot be linked to the UCI account outcomes or used to evaluate the frozen model. They provide market context for a later cohort, not account-level evidence. The dashboard market page serves the same observations from the registered cohort and reports the same exclusions.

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

### v1 vs v2 at fixed review capacity (held-out test)

Run `make capacity-v2` to compare v1 (`uci350-xgb-raw-v1`, trained on train 18,000) with v2 (`uci350-xgb-raw-v2`, trained on train + validation 24,000) at fixed 5%, 10% and 20% review capacity on the frozen 6,000-customer test cohort. Both models use identical hyperparameters and the frozen v1 review threshold, so only held-out discrimination differs.

| Capacity | Slots | v1 capture | v2 capture | v2 minus v1 (95% interval) |
|---|---:|---:|---:|---:|
| 5% | 300 | 0.1722 | 0.1711 | −0.0006 (−0.0075 to +0.0060) |
| 10% | 600 | 0.3210 | 0.3240 | +0.0011 (−0.0045 to +0.0075) |
| 20% | 1,200 | 0.5019 | 0.5026 | +0.0011 (−0.0060 to +0.0083) |

The paired bootstrap intervals all contain zero, so v2 does not meaningfully outperform v1 at fixed review capacity. The [capacity-v2 report](reports/uci350-capacity-v2.json) records booster fingerprints, slot counts and per-scenario metrics. CI regenerates it with `make capacity-v2 --check`.

This is a candidate comparison only: v1 remains the released model. [Research and engineering priorities](docs/research-roadmap.md)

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

POST to `/api/v1/risk/predict-recorded` with a caller-generated UUID in `prediction_id`, the observation month in `score_month` (YYYY-MM), and the standard prediction payload in `account`. The cohort identifier of the dated source may be supplied in `cohort_id`; it defaults to the registered research cohort. Keep the UUID to join the finalized next-month outcome. Identical retries return the stored score and timestamp. Reusing the UUID with changed account inputs, month or cohort returns 409. A failed ledger write returns 503. The table stores the account input digest, score, threshold, model ID, score month, cohort identifier and insertion time. It omits the raw financial inputs.

Export a snapshot with `.venv/bin/python -m aegis.ledger export > predictions.jsonl` for the outcome reconciliation command above. The export streams all recorded predictions with their cohort identifier. For a historical as-of analysis use a snapshot taken at that cutoff. Replayed historical observations carry their actual insertion time.

To evaluate one score month directly from the current ledger, set `AEGIS_LEDGER_DSN` and run from the repository root after the following calendar month closes:

```bash
.venv/bin/python -m aegis.ledger evaluate --score-month 2024-12 --outcomes january-final.jsonl
```

For a snapshot before the outcome month closes, supply the last finalized month with
`--closed-through YYYY-MM` and an empty outcomes file. The cohort is reported
as `awaiting_horizon`, with no matched labels and null metrics. Omitting the option assumes the outcome month has closed. A label dated after the closed-through month fails the run, and a score month that mixes cohort identifiers is rejected.

Supply finalized January 2025 labels for the December 2024 predictions using the JSONL format above. An empty file means zero labels received. Read coverage as `matched_final_outcomes / predictions`. Incomplete cohorts have null metrics. Rerun with the cumulative label file when more outcomes arrive. The query reads currently stored rows for that score month, including later inserts. Use a retained snapshot to reproduce what was known on an earlier date.

In the dashboard, choose **Monthly outcomes → Import outcome report** and select the JSON output of the evaluation command (redirect stdout to a file). For a working example, open `reports/uci350-outcomes.json`, the historical October 2005 replay. The browser reads the file locally. Score and outcome months, matched labels, pending labels and model metrics refer to the imported report, independently of the portfolio selector.
