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

## Disclosure control

The class always comes from exact counts. Disclosure control is the last step and cannot change it. The plan holds the exact order, equations and constraints.

**One system.** The whole report is protected together, not table by table. That includes row and column totals, both term tables, exit tables, the contrast, coverage counts, shares, intervals, the class and the coverage indicator. P1 and P2 share no loan and no equation, so each is solved with its own published values, and nothing pooled is published.

### Mandatory exact counts

Five kinds of count are deliberate reporting exceptions to primary suppression. They are published exactly, even from 1 through 9:

| Exception | Published as |
| --- | --- |
| Exclusion counts | Each reason in the June file, and incomplete, repeated and unmatched keys in the September file |
| Clean term-change count | One total per comparison |
| Ambiguous term-change count | One total per comparison |
| Missing-value counts | Approved amount and initial interest rate, per field and file |
| Invalid-value counts | Approved amount and initial interest rate, per field and file |

**Small-cell suppression does not protect these counts.** They carry the finding, its uncertainty and the quality of the data, so hiding them would hide the result.

The exception covers only the totals in this table. It does not extend to any subgroup, cross-tabulation or overlapping breakdown of them. Missing, zero and invalid terms by loan status or revolver status stay protected.

File, at-risk, qualifying and matched rows and overall coverage are report denominators, not breakdown cells. They are also published exactly and are intentionally unprotected.

The small-cell suppression guarantee covers neither the five exceptions nor these denominators.

**Protected.** Both Tier 2 term tables, both exit tables, the contrast of loans that move to charge-off with all others, and the charged-off coverage counts. Tier 2 covers the June file only, so that no difference between files is available. "Multiple of 12" is never printed but follows from the rest of its row, so it is protected too. Exits whose gap cannot be computed are one more exit cell.

### Algorithm

1. **Primary.** Withhold every protected count from 1 through 9. Zero is printed unless a later step needs it.
2. **Dependents.** A withheld group row count withholds its term counts. A withheld contrast loan count withholds the whole contrast. A withheld charged-off row count, numerator or denominator withholds both coverage counts. Every share and interval that uses a withheld count is withheld.
3. **Lines.** In each row, column and table total, while a positive count is withheld and either fewer than two cells are withheld or they total below 10, withhold the smallest printed cell, zero included.
4. **Links.** In each equation that joins tables, never leave exactly one member withheld. Withhold the smallest printed member, row totals last.
5. **Repeat** steps 2 to 4 until nothing changes. Ties go to the earlier cell in the order fixed by the plan.
6. **Proof.** Search for a witness for every withheld positive count, as defined below. Only `witness_found` passes.
7. **Extend.** If a count does not pass, withhold the smallest printed cell sharing a line or equation with it, row totals last, and return to step 2.
8. **Omit.** If no such cell is left, omit the whole breakdown and everything that depends on it, and return to step 2. An omitted coverage block also omits its indicator. An omitted breakdown is final and is not searched again.
9. **State the reason.** Label the omitted breakdown by the search outcome that caused it: `not_protectable` or `search_incomplete`.

Withheld cells read `suppressed`. Omitted breakdowns read `omitted`, with their reason.

### Witnesses

A witness for a withheld positive count is a second complete table that:

- holds only whole numbers of zero or more and satisfies every equation and constraint in the plan
- differs at that count
- preserves every published output: printed cells, mandatory exact counts, totals, shares, intervals, the coverage indicator, the class and the reason

The class and reason are recomputed from the witness with the locked order. The coverage indicator says whether charged-off coverage meets the minimum, falls below it or was skipped. It is a clue about the withheld counts, so it must stay the same too.

Witnesses move one loan between groups, term types, exit cells, coverage counts or contrast sides, in a fixed order. Bounds and failed attacks never prove protection. A witness is never published, and the report does not say which withheld count failed.

### Search outcomes

| Outcome | When | What follows |
| --- | --- | --- |
| `witness_found` | A second feasible table was constructed. An independent validation confirmed that it preserves every published output and differs at the withheld count. | The count is not unique under the modeled constraints and stays withheld. |
| `exhaustive_no_witness` | Only with an exhaustive proof that no other feasible table differs at that count: a complete enumeration, or valid lower and upper bounds that both equal the count. | Go to step 7. If the breakdown is omitted, it reads `not_protectable`. |
| `search_incomplete` | Timeout, exhausted search limit, solver failure, failed validation, or no witness found without an exhaustive proof. | Go to step 7. If the breakdown is omitted, it reads `search_incomplete`, never `not_protectable`. |

**`search_incomplete` is not proof of uniqueness.** Trying every listed exchange is a bounded search, not an exhaustive proof.

**Fail closed.** Every outcome other than `witness_found` counts as unprotected. The affected breakdown and its dependent outputs are never published in that state.

Search limits are counted in candidate tables, fixed before the first run and reported. A wall-clock timeout is reported as such.

**What a witness proves.** The published values, under the modeled equations and constraints, do not determine the withheld count. It does not prove immunity from arbitrary external auxiliary information, or from relations the plan does not list.

### Reconstruction tests

- At least 1,000 seeded synthetic tallies, half of them small, including zeros, single loans and every label.
- Every witness is rechecked by code that does not share the search, including every exact count, total, indicator, class and reason.
- Each mandatory exact count is set from 1 through 9 and must be published exactly while its subgroup counts stay protected.
- Attacks use coverage counts, exit totals, status margins, overlapping groups, snapshot differences, shares, intervals and the indicator, each on a report built to be vulnerable.
- With steps 3 to 9 disabled, the proof must fail.
- Boundaries 0, 1, 9 and 10 are covered, as are cases that force steps 7, 8 and 9.
- Each search outcome is forced: a valid witness, a count proven unique, and a search stopped by its limit, by a solver failure and by a rejected witness. A stopped search must omit the breakdown and its dependents and must never read `not_protectable`.
- Shuffled rows give the same bytes. The class is the same with disclosure control on or off.

### What this is not

This is statistical disclosure control of a report. It is not anonymization: the SBA files are public and name borrowers. It is not differential privacy: no noise is added and no privacy budget is claimed. It does not protect against outside data, or against what a reader could infer by rerunning the published algorithm on candidate counts.

## Interpretation

- A change shows that the published field is mutable. It may be a correction. It does not show that model performance was inflated.
- No observed change covers three months only. It cannot rule out an earlier edit.
- After evidence of change, stop describing term as an origination input and relabel the affected results. After either other class, its availability stays unverified.
- Do not write "confirmed leakage" unless the value was unavailable at the prediction date and entered a model or eligibility rule.

## Known before the rules were fixed

The protocol is not blind. Published AEGIS totals with and without term were known, as was a summary of an [outside article](https://hyperresearch.ai/guides/sba-7a-loan-default-rates) reporting an unusual link between loan status and non-standard terms. That article calls its rewriting explanation an inference. It was not opened while drafting, and its figures are not used here. The multiple-of-12 description overlaps with it, which is one reason Tier 2 cannot affect the class.

Unmatched loans may differ from matched loans, for example after a borrower changes name or address. In the [2022 revision audit](../reports/sba-snapshot-revisions.json), 4,901 of 45,209 September loans had a missing or repeated key.

## Amendment 1

The first plan (`d825eb48…`, commit `cec3117`) withheld breakdown cells below 10 without saying which counts are breakdown cells, whether zero is one, or which file Tier 2 describes. On synthetic data, other published numbers revealed withheld cells. The rules under Disclosure control replace that line. Matching, changes, coverage and classification are unchanged. The amendment was made before any June file was downloaded and before any comparison was run.

## Order of work

1. Commit this protocol, the plan and its digest.
2. Write the runner against synthetic files only.
3. Download the June files, then commit the missing P1 digest before analysis.
4. Run once and publish the result, whatever it is.

Raw files contain borrower names and addresses. Keep keys in memory and publish aggregates only.
