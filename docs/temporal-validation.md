# Temporal validation and information availability

## Evidence available for the card model

The UCI workbook supplies six monthly histories per existing customer and one subsequent outcome. September repayment status, bill and payment are distinct fields. Their exact posting times and the historical timestamp of the credit limit are unknown. See the [source dictionary](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients).

Run `make availability` after the selected model and split have been built. The full-input reference must reproduce the published validation metrics. Two challengers are trained from scratch on the same 18,000 training accounts using the frozen tree parameters. The first omits September status. The second also omits September bill and payment. Both retain the credit limit. The preprocessing is fitted separately on the retained training columns. The endpoint, target month, scored customers and training budget are fixed. This simulates a different information set at September close. An August scoring simulation would require knowing when the credit limit was available. A later-period backtest would require new outcome months.

Compare the same 6,000 validation accounts using log loss, average precision, Brier score, AUC and capture at a 10% queue budget. Fractional ties preserve the review budget. Log-loss differences use 2,000 paired customer resamples. Capture differences rebuild both queues on each of 2,000 paired outcome-stratified resamples. Both use seed 42 and condition on the fitted models. Reuse of this validation sample makes these exploratory comparisons. The frozen operating threshold belongs to the full model. No challenger from this exercise is promoted.

## External data decision

| Candidate | Granularity and access | Decision |
|---|---|---|
| Later card servicing cohort matching the UCI contract | Requires monthly account inputs with equivalent units, code definitions, feature availability times and a comparable independently finalized next-month label. | Preferred for testing the existing model. No matching later cohort was established in this review. |
| American Express competition | Dated behavioural records and anonymised customer profiles. Feature correspondence to the 19 UCI fields has not been established. | Possible separate card study after verifying label horizon, sampling and release terms. |
| CFPB Consumer Credit Trends | Published aggregate origination measures. | Context for changes in lending, with insufficient detail to score individual accounts. |
| Freddie Mac Single-Family Loan-Level sample | Origination and monthly performance files by vintage. Registration via Clarity and applicable usage terms. | Candidate for a separate mortgage model. Profile one authorised sample before fixing calendar boundaries. Publish code and aggregate audit results. |

[American Express competition](https://www.kaggle.com/c/amex-default-prediction) · [CFPB card trends](https://www.consumerfinance.gov/data-research/consumer-credit-trends/credit-cards/) · [Freddie Mac data and terms](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset) · [Freddie Mac FAQ](https://www.freddiemac.com/fmac-resources/research/pdf/faq.pdf)

## Protocol before model fitting on a dated sample

1. Record source release, checksums, permitted use and the unit of observation. Measure duplicate account-months, gaps, revisions, exit codes, number of distinct months and accounts, and event coverage by month.
2. For a separate mortgage pilot, the proposed question is whether an active account reported below 90 days delinquent at month-end first reaches 90+ days delinquent during the next 12 calendar months of the window. Define the event from documented source statuses. Verify servicing, exceptional codes, and exit reasons against the release dictionary. Report confirmed prepayment as a competing exit; unresolved exits or incomplete follow-up require an explicit censoring policy. Count positive events observed before exit. Quantify the population excluded from complete-window evaluation.
3. Fix eligibility, feature availability time, label horizon and label availability time. Split by score date into earlier training, later validation and final test periods. For each simulated fitting or selection date, use only labels finalized by that date. Leave a horizon and publication-lag gap where necessary. Record dates before choosing model parameters. Repeated observations of an existing account reflect the servicing use case; report account overlap and use account-clustered uncertainty. Assess calendar variation separately.
4. Lock the pipeline, calibration mapping and threshold before opening the final period. For each mature month publish coverage, event prevalence, calibration, Brier, log loss, discrimination, review workload and capture. Report missing labels and intervals. A shift in feature distributions is evidence of population change. Investigate conditional outcome changes only with mature labels and after checking cohort mix, label revisions and coverage.
5. Record approved uses, checksums, ownership, independent review and sign-off in the model card. A drift alert opens an investigation. A new version needs evidence on a reserved period and explicit review before promotion.

## Later card cohort intake

Taiwan's Financial Supervisory Commission publishes monthly issuer-level credit card statistics. Its delinquency columns cover periods such as three to six months. These aggregates provide market context. Testing the frozen card model requires linked account-level outcomes. [Dataset dictionary](https://data.gov.tw/en/datasets/45209)

Run `.venv/bin/python -m aegis.temporal_intake metadata.csv --as-of YYYY-MM-DD` on a candidate's timing manifest. Supply one row per account and score month. The required CSV columns are `account_key,score_date,inputs_available_on,outcome_month,label_finalized_on`. Use pseudonymous keys, month-end score dates, the latest availability date across all 19 inputs, and the following calendar month in YYYY-MM form. Dates use YYYY-MM-DD. Leave the finalization date empty for pending outcomes. This intake uses month-close final labels and day-level cutoffs. Verify timestamps separately for intraday decisions.

The output counts accounts and finalized labels by outcome month. Across the full manifest, `unique_accounts` counts distinct keys and `accounts_in_multiple_score_months` counts each returning key once. These counts assume a stable pseudonymous key across months. It checks declared timing and coverage only. Before scoring, independently verify source release, units, status codes, observation availability and equivalence of the payment event. Passing a synthetic fixture exercises the reader only.

### Score a supplied snapshot

From the repository root, run this synthetic two-account smoke test and import the resulting JSON in Dashboard → Monthly outcomes.

```bash
.venv/bin/python -m aegis.cohort_replay examples/synthetic-cohort/metadata.csv examples/synthetic-cohort/accounts.jsonl --as-of 2025-01-31 --synthetic --source "Synthetic two-account replay" > monthly-demo.json
```

For a candidate cohort provide the same two file formats. Each JSONL row carries the pseudonymous key, score date, 19 account inputs in serving order by month, and a binary event or null while pending. Join keys must cover the entire timing manifest exactly once. Use a month-end snapshot and identify its source release. The output contains cohort aggregates. The source owner must verify field semantics, payment-event definition and posting times before interpreting a real cohort.

## Taiwan source review · Batch 34

| Source | What can be established | Decision |
|---|---|---|
| [UCI 350](https://archive.ics.uci.edu/dataset/350/defaultofcreditcardclients) | Six monthly histories from April through September 2005 precede the single payment outcome. | Keep the October customer holdout. Shifting input columns cannot manufacture later outcomes. |
| [Banking Bureau dataset 45209](https://data.gov.tw/dataset/45209) | Monthly card and revolving totals are reported by institution. | Market context only. No account linkage or individual outcome. |
| [JCIC research platform notice](https://www.jcic.org.tw/main_ch/docDetail.aspx?docid=22282&pid=69&uid=69) and [historical research access description](https://www.jcic.org.tw/main_ch/fileRename/fileRename.aspx?fid=711&kid=1) | The center documents research governance and historical controlled access. Neither source confirms present eligibility, export rights or a matching extract. | Potential institutional inquiry. No data obtained or approved. |

A later evaluation remains open. Request a dictionary and permitted-use statement before requesting records. Confirm account continuity, credit limits in TWD, six repayment codes, six statement amounts and six payments as actually available at month end. Require a separately finalized comparable next-month label, posting and finalization dates, and unresolved outcomes marked missing. Keep pseudonymous account records outside Git. If the label differs, register a separate study.

## Replaying the seven additional registry reports

Run `python benchmarks/replay_registry.py STUDY_ID` from a checkout with the source data. Use the project Python environment for Taiwan (including the research-catboost extra for CatBoost), or the SBA environment with pandas for SBA studies. The runner reads the pinned local CSV under data/raw/sba7a or the UCI archive and customer splits. It uses a temporary directory and the packaged model where needed. Use `--output NEW_PATH` for a separate new record. The dashboard reads recorded evidence without refitting.

The comparison, capacity, monitoring, CatBoost and SBA amount-only studies reproduced byte for byte. SBA challengers reproduced the same JSON values with a different object key order. The forest study compares the published JSON with the archived rebuild in reports/uci350-forest-study.rebuilt.json. The lineage record lists the actual differences for this checkout. Its record includes both digests and each changed value. Only forest result floats allow absolute differences up to 1e-12. Integer counts, configuration, keys and array order remain exact. This tolerance describes numerical reproduction and has no statistical interpretation. The recorded Git HEAD identifies the base of a working tree, not a clean release. Source digests identify the files used.

## Before opening later outcomes

The [UCI dictionary](https://archive.ics.uci.edu/dataset/350) describes six months of input history in 2005. The [Banking Bureau series](https://data.gov.tw/en/datasets/45209) describes institutions. The [historical JCIC platform description](https://member.jcic.org.tw/main_member/fileRename.aspx?fid=711&kid=1) documents controlled access. This review has established neither a permitted later account extract nor an equivalent label. The Taiwan temporal question remains open.

**First request only the dictionary and aggregate eligibility totals.** Ask the source owner for the release ID, allowed uses, account definition, six months of as-of inputs, exact payment-event rule, finalization policy and counts by outcome month. Clarify whether closed accounts and unresolved labels remain in the eligible population. Document any mismatch before obtaining records.

Freeze a calendar window and independent counts before looking at results. Use the [example schema](../examples/synthetic-cohort/controls.json) with sample set to `unverified` for a real candidate. Count eligible account-months, including pending outcomes, from a separate servicing census. Do not derive the controls from the timing CSV. Use a non-sensitive release ID. Keep manifests and outputs outside Git.

```bash
.venv/bin/python -m aegis.temporal_coverage examples/synthetic-cohort/metadata.csv examples/synthetic-cohort/controls.json --as-of 2025-01-31
```

The command reads timing metadata and counts only. Exit 0 means every declared month is populated, counts match and all supplied labels are marked final. Exit 2 returns a diagnostic report for missing, empty, mismatched, pending or incomplete months. Exit 1 indicates rejected inputs. A missing denominator produces a null share. Counts cannot detect substitutions of equal size, validate field semantics or prove the sample is genuine. The existing replay command remains independent.

Resolve discrepancies before evaluating the entire window. Preserve the original window and report exclusions. For an eligible cohort, lock the existing pipeline and threshold, reconcile observations one to one, report workload and performance by month and account for repeated accounts when estimating uncertainty. Keep the synthetic example out of the evidence registry.
