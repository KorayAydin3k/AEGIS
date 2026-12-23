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

## Source labels

The files write three labels differently from the data dictionary. Tier 2 groups loans by the canonical label.

| Field | In the files | Canonical label | Meaning in the dictionary |
| --- | --- | --- | --- |
| `LoanStatus` | `P I F` | `PIF` | Paid in full |
| `RevolverStatus` | `N` | `0` | Term loan |
| `RevolverStatus` | `Y` | `1` | Revolving line of credit |

`CANCLD`, `CHGOFF`, `COMMIT`, `EXEMPT`, `PIF`, `0` and `1` are already canonical and keep their meaning.

**Rule.** Surrounding whitespace is stripped, and empty text is `missing`. The remaining text must equal a label in this section exactly, in its own field. Letter case and inner whitespace are not adjusted, so `p i f`, `P  I  F` and `0.0` are not recognized.

**Unrecognized text** is counted as `other`. It is never dropped, guessed or printed. It does not stop the run, and it does not change which loans qualify, the coverage or the class.

**Where it applies.** The label is translated in memory for each row before Tier 2 groups are counted, so every disclosure step sees canonical labels only. The CSV files are never changed. Tier 1 reads `CHGOFF` as before, and no other text maps to it.

**Definition and interpretation.** The dictionary defines the canonical labels. It lists neither `P I F` nor `N` and `Y`, so the mapping is this study's reading of the file format:

- `P I F` is `PIF` with spaces between the letters. No other dictionary status resembles it.
- `N` and `Y` are read as no and yes to "is this loan a revolver?". [SBA](https://www.sba.gov/partners/lenders/7a-loan-program/types-7a-loans) permits revolving lines in standard 7(a) lending only under SBA Express, Export Express or CAPLines. In all four files `Y` is rare in the standard, Preferred Lenders and International Trade programs and is the usual value in Working Capital CAPLines. The opposite reading would make nearly all standard loans revolvers.
- A [codebook for older SBA data](https://www.stats.uwo.ca/faculty/aim/2017/sdm/notebooks/01-sba/DataDescription-2017.pdf) defines its revolving credit flag as "Y = Yes" and does not define N.

**What stays uncertain.** No SBA document was found that defines `N` and `Y` for this field, and single loans may be flagged wrongly. Tier 2 never affects the class.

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
8. **Omit.** If no such cell is left, omit the whole breakdown and everything that depends on it, and return to step 2. An omitted coverage block also omits its indicator. An omitted breakdown is never restored. Its counts are checked in step 10.
9. **State the reason.** Label the omitted breakdown by the search outcome that caused it: `not_protectable` or `search_incomplete`, unless step 11 changes it.
10. **Final check.** Once step 6 passes, serialize the report and read it back as a reader would. From that text alone, take what is hidden, and search again for every withheld positive count, suppressed or in an omitted breakdown. For the first that does not pass, withhold the nearest printed cell and return to step 2. If none can be reached, omit the count's own breakdown if it is still published, otherwise coverage with its indicator, and return to step 2.
11. **State what stays open.** If nothing is left to withhold or omit, list the breakdown under `unprotected` and check the next count. It reads `search_incomplete` if any search for it was incomplete, and `not_protectable` only if every search completed and at least one count is proven fixed. Steps 1 to 11 end when step 10 changes nothing.
12. **Star Rule.** If steps 1 to 11 omitted every protected breakdown, go to step 13. Otherwise publish the text of steps 1 to 11 only if the table is a good centre or lies in the star of one, as defined below.
13. **Fall back.** Otherwise omit every protected breakdown, the indicator and the published relations, all labelled `search_incomplete`, and list every breakdown under `unprotected`. Nothing is claimed for this report.

Withheld cells read `suppressed`. Omitted breakdowns read `omitted`, with their reason.

### Witnesses

A witness for a withheld positive count is a second complete table that:

- holds only whole numbers of zero or more and satisfies every equation and constraint in the plan
- differs at that count
- preserves every published output: printed cells, mandatory exact counts, totals, shares, intervals, the coverage indicator, the class and the reason

The class and reason are recomputed from the witness with the locked order. The coverage indicator says whether charged-off coverage meets the minimum, falls below it or was skipped. It is a clue about the withheld counts, so it must stay the same too.

Witnesses move one loan between groups, term types, exit cells, coverage counts or contrast sides, in a fixed order. Bounds and failed attacks never prove protection. A witness is never published, and the report does not say which withheld count failed.

### Final check

Removing a breakdown does not by itself protect its counts. Suppose every loan in the file is charged off and at risk, and the CHGOFF row count is printed. It then fixes the coverage denominator, the published totals fix the numerator, and the numerator fixes one side of the contrast, even with coverage and contrast both omitted.

- **View.** The check reads the serialized report itself. Every printed value must match the exact analysis. This includes the disclosure metadata. Any mismatch, missing metadata or unknown field withholds that comparison, as described under Publication status.
- **Nearest cell.** Printed cells reached through the fewest lines, equations and constraints, passing hidden cells only. Among them the smallest, row totals last.
- **Published reason.** With the indicator omitted, the reason still limits coverage: `no_change` means that it met the minimum or was skipped, and `coverage_below_minimum` with sufficient overall coverage means that it fell below.
- **Search.** First the listed exchanges, for at most half of the budget, then branch and bound from the exact table: first with no cell moving by more than one, then over the whole domain.
- **Proof.** Only the search of the whole domain can prove that a count is fixed, and only when every branch is ruled out within the budget.
- **Public status.** The report names the omitted breakdown and one generic status. Which count, how many counts, their values, second tables, equations and search details are never published. No protection is claimed for a breakdown listed under `unprotected`.

### Star Rule

The pattern of suppression carries information. Suppose status groups hold 9, 10, 10, 40, 50, 60 and 70 loans. The first two are withheld and must total 19. A reader who reruns steps 1 to 11 on the possible splits finds that only 9 and 10 give the published text. The Star Rule publishes a text only when other tables provably get the same bytes from the complete algorithm.

**Definitions**

- **Publication view.** `text(T)` is the canonical serialization of everything that steps 1 to 11 publish for the exact counts `T`: printed cells, shares, intervals, published relations, omitted breakdowns with reasons, indicator, class, reason, totals and `unprotected`. Everything outside the protected breakdowns is constant for one comparison. The published relations are always in it, because a table whose breakdowns are all omitted never reaches this rule. Source digests identify the public files, and the list of attempts tells how long a run took. Both lie outside the guarantee.
- **Count box.** The range of each cell that the text itself leaves open: the printed value for a printed cell, and 0 up to the published total that caps it for a cell that is not printed.
- **States.** Every table of whole numbers inside the count box that satisfies all equations, published relations and constraints.
- **Moves.** `M` is an ordered list computed from the set of cells that the text does not print and from nothing else. For each such cell in canonical order, take the locked exchanges that touch it and change only such cells. Use the first 6, then 12 evenly spaced ones. Add each one and its inverse. The plan gives the exact rule.
- **Adjacent.** `T` and `V` are adjacent when both are states, `V = T + g` for a move `g` in `M`, and `text(V) = text(T)`.
- **Need.** `need(C)` holds the cells of `C` that are not printed and are positive. A cell that is never printed counts only from 1 through 9.
- **Good centre.** `C` is a good centre when every cell of `need(C)` has another value in some table adjacent to `C`.
- **Closed star.** `C` and every table adjacent to it.
- **Accept.** `accept(T)` holds when `T` is a good centre or is adjacent to one.
- **Publish.** `P(T)` is `text(T)` if `accept(T)` holds, and the report of step 13 otherwise.

**Proof**

1. *Adjacent tables use the same moves.* The cells that are not printed can be read from the text, and `M` depends on them alone. Equal texts give equal lists.
2. *Adjacency is symmetric.* Let `V = T + g` be adjacent to `T`. The inverse of `g` is in `M`, and `V` minus `g` is `T`. Both tables are states by definition, so totals, limits and signs hold at both ends. They are checked at both ends and not inferred from the inverse. The published relations are always part of a text that reaches this rule, so both tables satisfy the same equations. A step to a table that is not a state or has another text is no adjacency in either direction.
3. *A closed star is accepted as a whole.* Let `C` be a good centre and `V` adjacent to `C`. By step 2, `C` is adjacent to `V`. Whether `C` is a good centre depends on `C` alone. So `accept(V)` holds through `C`, even if `V` is not a good centre.
4. *Same bytes.* Let `accept(T)` hold through the good centre `C`. For every table `V` of the closed star of `C`, `P(V) = text(V) = text(C) = text(T) = P(T)`.
5. *Another value for every count.* Take a cell `k` of `need(T)`. If `C` differs from `T` at `k`, `C` is the second table. Otherwise `k` is in `need(C)`, and a table adjacent to `C` has another value there. ∎

**What the proof does not use.** Symmetry of moves does not make the neighbourhoods of two adjacent tables equal, and they usually differ. An adjacent table need not be a good centre. A rule that accepts only tables that are good centres themselves would therefore fail. Other tables with the same text may fall back. They are never used as second tables.

**Cost.** At most `1 + m` centres with `m` tables each, where `m` is the length of `M`: at most 36 for each cell that is not printed. Both bounds follow from the text. There is no recursion. A table whose evaluation fails does not have the same text.

### Published relations

For `ChargeOffDate` and `PaidInFullDate` the report says whether the exit cells sum to the status rows and whether exits that cannot be computed equal the unusable terms. A second table must have the same answers. Without this, a move could be possible in one direction only. When every breakdown is omitted, the relations are omitted too.

### Publication status

`publication_status` is `published` or `withheld` and is reported apart from the class and its reason.

- **Withheld.** No checked text exists. Class and reason are null and no count is published. The other comparison is not affected.
- **Reasons.** `publication_check_failed`: the serialized report failed its check. `internal_error`: an unexpected error. `time_limit_reached`: the clock ran out. `interrupted`: the attempt never ended.
- **Meaning.** This is a fault or limit of the run and not a finding about the data. The interpretation of a class does not apply.

### Attempts

| Attempt | Allowed | Time |
| --- | --- | --- |
| First | Once | 600 seconds |
| After `time_limit_reached` | Once for each comparison, with the same commit and modules, plan, sources, Python version and parameters | 3,600 seconds |
| After `publication_check_failed` or `internal_error` | Only once the defect is fixed in a new commit whose modules no earlier attempt used, with the same plan and sources | 600 seconds |

- At most three attempts for one comparison. A published comparison is never repeated, and neither is an interrupted attempt. Anything more needs an amendment.
- The clock is outside the algorithm. It decides whether a text is produced and never what the text says. A retry after a time limit can therefore turn `withheld` into `published`, but it cannot change the publication.
- A corrected defect may change the publication. Both attempts and both commits are then named.
- Each attempt writes a start record before it runs and an end record after it, both as new files. No record is ever replaced or deleted. One that cannot be read counts as interrupted. The plan lists the fields.
- The code commit is the last one that changed a module of the audit, so committing records is not a change of code.
- **One folder.** All records lie in `benchmarks/sba_term_attempt_records` of the repository that holds the audit. Any other folder is refused, also a nested one or one behind a link.
- **Git is the anchor.** Before anything runs, the records in every commit that a local or remote-tracking ref reaches are read, not only those of the current branch. Each must be in the folder with the same bytes. Two versions of one record are refused, and equal copies on several branches count once. A retry needs every earlier record of its comparison in a commit.
- **Refused history.** A shallow repository, a remote without any fetched branch, a git error, or a JSON file in the folder that is no record of the plan stops the run.

**Boundary.** Git shows only what this repository holds. These attempts stay unseen:

- records that were never committed and then deleted,
- records on a branch that was not fetched, or that is newer than the last fetch,
- records on a branch that was deleted here and is in no other ref,
- records in another clone that were never pushed and fetched.

Fetch before each run, and commit and push the records after it. The limit of three attempts therefore holds for the history in this repository and not across all machines. That would need an external register, which is a possible later addition and not part of this audit.

### Search outcomes

| Outcome | When | What follows |
| --- | --- | --- |
| `witness_found` | A second feasible table was constructed. An independent validation confirmed that it preserves every published output and differs at the withheld count. | The count is not unique under the modeled constraints and stays withheld. |
| `exhaustive_no_witness` | Only with an exhaustive proof that no other feasible table differs at that count: a complete enumeration, or valid lower and upper bounds that both equal the count. | Go to step 7. If the breakdown is omitted, it reads `not_protectable`. |
| `search_incomplete` | Exhausted search limit, solver failure, failed validation, or no witness found without an exhaustive proof. | Go to step 7. If the breakdown is omitted, it reads `search_incomplete`, never `not_protectable`. |

**`search_incomplete` is not proof of uniqueness.** Trying every listed exchange is a bounded search, not an exhaustive proof.

**Fail closed.** Every outcome other than `witness_found` counts as unprotected. The affected breakdown and its dependent outputs are never published in that state.

**Budget.** One withheld positive count may use at most 2,000 candidates in one evaluation of steps 1 to 11. Steps 6 and 10, all their rounds and all methods share this budget, and it never starts anew within the evaluation. One candidate is one complete table proposed by an exchange or an enumeration, or one partial table: a set of cell ranges examined by branch and bound. An exhausted budget gives `search_incomplete`. A proof counts only if it is complete within the budget.

**Budget and total cost.** Each further table that the Star Rule evaluates is a separate evaluation with its own budgets, because its text must not depend on who asked for it. The 2,000 candidates are therefore not a limit for the whole comparison. The total is bounded by the number of evaluations, and the clock limits the run.

The budget is fixed before the first run and reported.

**What a witness proves.** The published values, under the modeled equations and constraints, do not determine the withheld count. It does not prove immunity from arbitrary external auxiliary information, or from relations the plan does not list.

### Reconstruction tests

- At least 1,000 seeded synthetic tallies, half of them small, including zeros, single loans and every label.
- Every witness is rechecked by code that does not share the search, including every exact count, total, indicator, class and reason.
- Each mandatory exact count is set from 1 through 9 and must be published exactly while its subgroup counts stay protected.
- Attacks use coverage counts, exit totals, status margins, overlapping groups, snapshot differences, shares, intervals and the indicator, each on a report built to be vulnerable.
- With steps 3 to 9 disabled, the proof must fail.
- Boundaries 0, 1, 9 and 10 are covered, as are cases that force steps 7, 8 and 9.
- Four counts that could once be computed after omission stay as regression cases and must no longer be computable.
- Each breakdown is removed in turn, and every hidden positive count is rechecked against the serialized report alone.
- The branch and bound search is compared with brute force on small systems.
- A breakdown with both a fixed count and an incomplete search reads `search_incomplete`.
- The report in which rerunning the algorithm recovered a count stays as a regression case and must now fall back.
- An oracle enumerates every table of small state spaces. It builds moves and acceptance from this protocol and not from the program.
- Every table of used stars is rerun from nothing and must give the same bytes, including tables that are not good centres.
- Moves that only one side allows and tables with other published relations are refused.
- Candidates are counted across all rounds of one evaluation. Another evaluation starts with full budgets.
- A clock that runs out at any moment withholds the comparison and never changes a text.
- An error in one comparison leaves the bytes of the other unchanged.
- Attempt records are never replaced, and a retry outside the rules is refused. Real git repositories show that another folder, another branch, a shallow history or contradicting records do not buy an attempt.
- Changed or missing disclosure metadata must withhold the comparison, with class and reason null.
- Each search outcome is forced: a valid witness, a count proven unique, and a search stopped by its limit, by a solver failure and by a rejected witness. A stopped search must omit the breakdown and its dependents and must never read `not_protectable`.
- Shuffled rows give the same bytes. The class is the same with disclosure control on or off.

### What this is not

This is statistical disclosure control of a report. It is not anonymization: the SBA files are public and name borrowers. It is not differential privacy: no noise is added and no privacy budget is claimed. It does not protect against outside data. A reader who reruns the complete algorithm is covered by the Star Rule. It leaves at least two values possible for each withheld count and says nothing about how many there are or how likely they are. A report that falls back makes no such claim.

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

## Amendment 2

The amended plan (`69f7adeb…`, commit `0e7614d`) treated an omitted breakdown as final and did not check its counts again. In 4,000 synthetic reports, 14 omitted counts, four of them from 1 through 9, could still be computed from what stayed published. Steps 10 and 11 add a final check of the serialized report. Steps 12 and 13 add the Star Rule, because rerunning the algorithm on a synthetic report recovered a withheld count of 9. One budget of 2,000 candidates for each count replaces search limits that were left open. One constraint was added: an exit table holds at most as many loans as the file. Four relations between counts are now published. A comparison without a checked report is withheld without a class, and every attempt is recorded in one folder that is checked against every branch. Matching, changes, coverage and classification are unchanged. The amendment was made before any June file was downloaded and before any comparison was run.

## Amendment 3

The second amended plan (`bf26eb79…`, commit `fb3be6e`) took its status labels from the data dictionary. The files spell three of them differently, so loans marked `P I F`, `N` or `Y` would have been counted as `other`. The section Source labels adds the translation. Keys, matching, changes, coverage, classification, the Star Rule, suppression thresholds and source files are unchanged.

This amendment was made after the June files were downloaded. Each file had been checked for quality on its own: format, missing and invalid values, dates, repeated keys and label spellings. No loan had been matched between files, no term compared and no attempt started. No rule was changed because of those counts.

## Order of work

1. Commit this protocol, the plan and its digest.
2. Write the runner against synthetic files only.
3. Download the June files, then commit the missing P1 digest before analysis.
4. Run once and publish the result, whatever it is. Only a withheld comparison may be repeated, as described under Attempts.

Raw files contain borrower names and addresses. Keep keys in memory and publish aggregates only.
