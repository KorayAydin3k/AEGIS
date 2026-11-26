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
