# SBA loan term · Availability protocol

**Planned only.** No loan-level term has been compared. This study asks whether the published SBA 7(a) `TermInMonths` value changes after a loan has been disbursed. The [plan](../benchmarks/sba_term_availability_plan.json) holds the exact rules and its [digest](../benchmarks/sba_term_availability_plan.sha256) fixes them.

## Why it matters

The five-field model in [sba7a-36m](../reports/sba7a-36m.json) and three models in [sba-challengers](../reports/sba-challengers.json) use loan term as an input. Every SBA study also requires a positive term through the shared eligibility filter. The [SBA data dictionary](https://data.sba.gov/sites/default/files/uploaded_resources/7a_504_foia_data_dictionary.xlsx) defines the field as "Length of loan term". It does not say whether the value is fixed at approval or kept current.

The pipeline scores loans at `FirstDisbursementDate`. The credit decision is `ApprovalDate`. The two dates are reported separately.

## Comparisons

| ID | Files | What it can show |
| --- | --- | --- |
| P1 | FY2010–FY2019, June 30 and September 30, 2026 | Late changes in the loans used by the term models. Their 36-month outcome windows closed by September 2022, so earlier edits are invisible. |
| P2 | FY2020 onward, same dates | Changes in newer loans, including some still inside their 36-month window |

The comparisons are never pooled.

## Evidence

**Tier 1 · Direct.** A loan qualifies when it was disbursed by June 30, 2026, its five-part key is complete and unique in both files, and its disbursement date and approved amount agree. A clean change is a different positive term with an unchanged initial interest rate. The dictionary defines that rate as of approval, which makes it a check on false matches. The audit does not apply the positive-term filter, because a term that becomes zero is itself a change.

**Tier 2 · Indirect.** Unusual terms and the gap between term and exit date are described with fixed bins. They never affect the classification.

**Tier 3 · Model implication.** The result is applied to the existing uses of the field. No model is retrained.

## Definitions

**Numeric equality.** Approved amount (`GrossApproval`) and initial interest rate (`InitialInterestRate`) are read as Python `Decimal` values directly from the stripped text. They never pass through binary floating point and are never rounded. Equal numbers match, so 6.5 equals 6.50.

- Accepted text is an optional sign, digits with an optional decimal point and an optional exponent. The plan holds the exact pattern.
- Empty text is missing. Anything else is invalid, including NaN, infinities, currency symbols and digit grouping such as 1,000.
- Missing and invalid values are counted separately for each field and file. Neither equals anything, including another missing or invalid value.
- Without two valid, equal amounts a loan does not qualify. Without two valid, equal rates a term difference is ambiguous and cannot be a clean change.

**Completed months.** Count calendar months between two dates. A month is complete only once the starting day of the month is reached. Reversing the dates reverses the sign. There is no month-end adjustment. These counts feed the Tier 2 descriptions only and never the classification.

| From | To | Completed months |
| --- | --- | ---: |
| January 15 | February 14 | 0 |
| January 15 | February 15 | 1 |
| February 14 | January 15 | 0 |
| February 15 | January 15 | -1 |
| January 31 | February 28 | 0 |
| January 31 | March 1 | 1 |

## Classification

Apply the first rule that matches, separately for each comparison.

1. A digest, schema or date check fails, or no loan qualifies: `not_determinable`
2. At least one clean change: `evidence_of_post_origination_change`
3. Only ambiguous changes: `not_determinable`
4. Coverage below 80% overall or among charged-off loans: `not_determinable`
5. Otherwise: `no_change_observed_in_available_window`

Always report the number and share of changed loans beside the class. The 80% minimum is a judgment made before seeing the data.

## Interpretation

- A change shows that the published field is mutable. It may be a correction. It does not show that model performance was inflated.
- No observed change covers three months only. It cannot rule out an earlier edit.
- After evidence of change, stop describing term as an origination input and relabel the affected results. After either other class, its availability stays unverified.
- Do not write "confirmed leakage" unless the value was unavailable at the prediction date and entered a model or eligibility rule.

## Known before the rules were fixed

The protocol is not blind. Published AEGIS totals with and without term were known, as was a summary of an [outside article](https://hyperresearch.ai/guides/sba-7a-loan-default-rates) reporting an unusual link between loan status and non-standard terms. That article calls its rewriting explanation an inference. It was not opened while drafting, and its figures are not used here. The multiple-of-12 description overlaps with it, which is one reason Tier 2 cannot affect the class.

Unmatched loans may differ from matched loans, for example after a borrower changes name or address. In the [2022 revision audit](../reports/sba-snapshot-revisions.json), 4,901 of 45,209 September loans had a missing or repeated key.

## Order of work

1. Commit this protocol, the plan and its digest.
2. Write the runner against synthetic files only.
3. Download the June files, then commit the missing P1 digest before analysis.
4. Run once and publish the result, whatever it is.

Raw files contain borrower names and addresses. Keep keys in memory and publish aggregates only.
