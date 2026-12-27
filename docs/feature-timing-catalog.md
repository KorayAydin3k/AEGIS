# Feature Timing Catalog

A model input can carry a value that nobody had when the decision was made. The catalog records, for one field at a time, where its values come from, who could have seen them and when, and which studies use them. A question that the evidence leaves open stays open.

[Real records](../catalog/feature-timing/records/) · [Schemas](../catalog/feature-timing/schemas/0.1.1/) · [Record tests](../tests/test_feature_timing_records.py)

## What the records cover

| Field | Used by | Question | Result |
| --- | --- | --- | --- |
| SBA 7(a) `TermInMonths` | Term as an input in the [2017–2018 study](../reports/sba7a-36m.json) and three [challenger models](../reports/sba-challengers.json). `TermInMonths > 0` as a cohort filter. | Was the value available at original approval? At first disbursement? | Not established, for both |
| SEC ABS-EE `currentDelinquencyStatus`, Bridgecrest and Exeter | Inputs in the [transfer](auto-transfer.md), [Bridgecrest pilot](../reports/bridgecrest-2024-1-pilot.json) and [Exeter](auto-exeter.md) studies | Was the value of June, July or August 2026 available to the deciding party before scoring? | Not established, for all six company and month pairs |
| UCI 350 `LIMIT_BAL` | Input in the [logistic baseline](../reports/uci350-baseline.json), the [XGBoost model](model-card.md) that the research API serves and the [CatBoost study](../reports/uci350-catboost-study.json) | Was the published limit available at the September 2005 close? | Not established |
| The same three models and the scalers of the first two | The studies in the row above | Could the fitted step have existed at the September 2005 close? | Not ready, for all five |

**Not established** means that the cited files do not settle the question. It does not mean that the value was unavailable or that a model leaks.

**Not ready** means that the fitted step could not have existed at that moment. The three UCI models are fitted on October 2005 outcomes, which lie after the September close. The two scalers use no outcome themselves, but the split that chooses their training customers does. The project calls the review hypothetical and evaluates the models on other customers of the same month. The result is no finding of leakage and leaves those evaluations as they are.

For `TermInMonths`, the [SBA term assessment](../reports/sba-term-assessment.json) stays authoritative. It observed that published terms changed between two later snapshots and calls leakage in the four models that use the term potential, not proven. The catalog points to these findings and does not restate them as its own.

## What is still missing

- **SBA.** No file shows which term was on record at approval or first disbursement.
- **Auto.** The filing dates are declared by the studies. The repository holds no SEC response that confirms them and no acceptance times. The studies are retrospective and document neither a time at which a model ran nor a party that decided.
- **UCI.** The cited files do not say to which day a credit limit applies. The study lists the limit as an input at the September close but names no party that reads it and no channel.
- **Coverage.** Other auto studies use the delinquency status and other UCI analyses use the limit. They have no usage records yet. No other field has been examined.
- **Review.** Claude drafted the records from the pinned repository files. No human source review is recorded. The two-person external review is deferred.

## Check the records

The tests run every rule over the real records. They fail when a record no longer fits its schema, contradicts another record, cites a file or line that is not there, or when a result changes without a matching change in the test.

```bash
.venv/bin/python -m pytest -q tests/test_feature_timing_records.py
```

Every citation names a file at a fixed commit, so the check needs the full Git history. In a shallow copy the citation test is skipped.

To see each place that needs a person, run the admission command. It needs no network.

```bash
.venv/bin/python benchmarks/feature_timing_admission.py catalog/feature-timing/records/*.json
```

A clean run is no approval. It shows that the records are consistent and that the cited places exist. Whether a place supports the sentence that cites it remains a judgment for a human reviewer.

The files under [`fixtures`](../catalog/feature-timing/fixtures/) are examples for the tests and no findings.
