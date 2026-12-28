# Bridgecrest 2024-1 | Early warning rule

**Locked** by a [digest list](../benchmarks/early_warning_lock.json) with an RFC 3161 [timestamp](../benchmarks/early_warning_lock.stamp). No real month had been forecast with these rules before the lock. [Values](../benchmarks/early_warning_plan.json) · [Digests](../benchmarks/early_warning_plan.sha256) · [Synthetic runner](../benchmarks/early_warning.py) · [Study script](../benchmarks/early_warning_run.py) · [Source check](../benchmarks/early_warning_sources.py) · [Portfolio report](portfolio-auto.md)

## Question

Does the delinquency table of a monthly report predict the charge-off rate two months later better than a simple rule? The study covers one ageing pool. It fits no model and makes no claim about other pools, savings or the sector.

## Data

Each month comes from the loan-level exhibit (EX-102) of the pool's Form ABS-EE. The reports for January to October 2026 are pinned by digest in the [source list](../benchmarks/auto_transfer_sources.json).

- **Official pages.** Every month, the pinned ones included, needs two stored SEC pages: the submissions list of the pool (CIK 2006743) and the index page of the filing. Without both, the run stops. All values below come from these pages and none is entered by hand.
- **Original report.** The first original ABS-EE of the month counts. Amendments and later originals are named in the record and never used.
- **Agreement.** Form, accession number, filing date, reporting period and pool must agree on both pages. The acceptance time must be the same instant, in UTC on the list and in New York time on the index page.
- **Exhibit.** The index page must list exactly one XML document of type EX-102, in the folder of this filing. The file name alone proves nothing. The file itself must hold loan records with the same reporting period. Later reports must list the loans of the pinned pool.
- **Pinned reports.** Accession number, filing date, filing folder and file name on their pages, and the digest of the local file, must match the source list, which holds no acceptance time. The company folder in the address may differ, because a filing with two filers is reachable through either. A missing time is never derived from the filing date.
- **Record.** Every record gives form, document type, accession number, period, filing date, acceptance time, both addresses and the digests of the exhibit and of both pages. The pages are kept in `reports/early-warning/evidence`, so anyone can compare them with the SEC.
- **Fields.** Balance is `reportingPeriodActualEndBalanceAmount`, status is `currentDelinquencyStatus` and loss is `chargedoffPrincipalAmount`. Loans are matched by `assetNumber`.
- **Absent and unusable values.** An absent field is not reported and is not zero. An empty field, a value that is no number, a repeated loan or another reporting date stops the run.

## Target

A report for month *t* appears around the middle of month *t*+1. The first full month after it is *t*+2.

- **Active loan.** Reported ending balance above zero in month *t*. A missing balance is unknown, so the loan is not active.
- **Denominator.** Sum of the ending balances of all active loans in month *t*.
- **Loss.** Sum of `chargedoffPrincipalAmount` reported for the same loans in month *t*+2 alone, net of reversals and before recoveries. A loan charged off in month *t*+1 stays in the denominator and adds no loss.
- **Actual rate, R(*t*).** Loss divided by denominator.
- **Unreported amount.** An absent amount in month *t*+2 is unreported and not an observed zero. It adds no loss to the calculation. The share of the denominator it concerns is reported, or `below 50 loans` if fewer loans are concerned. The same note is given for each past period behind a forecast.
- **Same loans.** All months in use must list the same loans. Otherwise the run stops.

## Observation window

A forecast at month *t* knows outcomes up to month *t*. The last three known periods start in *t*−4, *t*−3 and *t*−2 and end in *t*−2, *t*−1 and *t*. The rules therefore need the five months *t*−4 to *t*. If one is missing, no forecast is made and the average is never shortened. Later months are never read.

## Rules

- **Rule A, last rate:** R(*t*−2).
- **Rule B, average:** [R(*t*−4) + R(*t*−3) + R(*t*−2)] / 3.
- **Rule C, delinquency table:** place each active loan in one group by its status at the start of a period. For each group *g* and period *s*, r(*g*, *s*) is the loss of the group divided by its balance in month *s*. The expected rate of a group is the plain average of its three r values. Rule C is the average of the expected rates, weighted by the balance of each group in month *t*.

| Group | Days past due |
| --- | --- |
| 0 | 0 |
| 1–30 | 1 to 30 |
| 31–60 | 31 to 60 |
| 61–90 | 61 to 90 |
| 91+ | 91 or more |
| Not reported | No `currentDelinquencyStatus`. Never treated as 0 days. |

The status of an active loan in month *t* or at the start of a period must be a whole number of days, zero or more. Another value there stops the run. Statuses that no rule uses are not checked.

If the balance share of every group stays the same in all four starting months, C equals B before rounding. The two rules use the same past, so a difference between them comes only from the delinquency table.

**Group without balance in a period.** Its rate does not exist there. The average uses the periods in which the group has a balance. If there is none, the group takes the rate of rule B and is named in the output.

## Recorded numbers

Rates are percentages, computed as exact fractions and recorded with six decimals, ties away from zero. Errors, warnings and the verdict use the recorded numbers, so anyone can repeat the decision from the published table. A rate with more than six decimals is rejected.

## Test months

The six outcome months are December 2026 to May 2027, forecast from the reports of October 2026 to March 2027. Each forecast is recorded once.

A forecast is valid if its RFC 3161 timestamp lies after the lock, strictly after the SEC accepted all five reports behind it, and before the SEC accepted the report of its outcome month. Equal times are not enough. These conditions are checked again whenever a forecast is used. The time noted in the record and the presence of a file on a computer prove nothing. A forecast missed or stamped late is never made up afterwards.

If a report does not appear, changes its format or lists other loans, the months that need it are missing. The other months are still reported, and no success is declared.

July to November 2026 can be shown as a rehearsal, after the forecast for December 2026 is recorded and stamped. If that forecast is missed, there is no rehearsal. A rehearsal is not part of the test. November 2026 is shown separately and never counted, because its report was public before the lock.

December 2026 and January 2027 will probably be recorded after the outcome month has begun, and December after it has ended. They test a forecast of an unpublished figure and not a warning ahead of time. The report states for each month whether the forecast was recorded before the outcome month began.

## Success

The error is the absolute difference between a recorded forecast and the recorded actual rate, in percentage points. The simple rule with the lower mean error over the six months is the opponent. Rule C succeeds only if both conditions hold:

1. The mean error of C is lower than that of A and that of B.
2. The error of C is lower than that of the opponent in at least five of the six months.

An equal error is not a win. If A and B have the same mean error, C must beat both in a month to win it. If any of the six months is missing, the verdict is *incomplete* and success cannot be declared. A failure is published in the same way as a success.

If each month were a fair coin toss, five or more wins of six would occur in 7 of 64 cases, about 11%. This assumes independent months. The rules reuse the same history, so neighbouring months can resemble each other. In a simple simulation with a correlation of 0.5 or 0.7 between neighbouring months, the chance rises to about 21% or 28%. Success would be a sign and not proof. No significance test is reported, because six overlapping forecasts are too few for one.

## Warning

A month carries a warning if C ≥ 1.10 × B. The threshold is inclusive. If B is zero or negative, no warning is defined. A month counts as a high-loss month if the actual rate is at least 1.10 × B. The report lists both side by side. Warnings do not affect the verdict, because six months are too few to judge them.

## Confirmed decisions

The plan left seven points open. The project owner confirmed them on 28 December 2026. This was not an external review.

1. **Group rate in rule C.** Plain average of the three past rates, not pooled over the periods.
2. **Small groups.** Groups with fewer than 50 loans are used as observed. Rule B does not replace them because of their size.
3. **Group without history.** A group with balance in month *t* and none in the three past periods takes the rate of rule B and is named in the output.
4. **Opponent.** The simple rule with the lower mean absolute error over the six months. If A and B tie, C must beat both.
5. **Correct warning.** The actual rate is at least 1.10 × B. This is judged apart from the success criterion.
6. **Unreported charge-off amounts.** They add zero to the calculation and are described as unreported, never as an observed zero.
7. **Reversals.** They lower the loss, as in the portfolio report.

## Known before the lock

The rules were written after the reports for January to October 2026 had been studied. Known were the monthly totals, the delinquency tables, the moves between groups and rough hand calculations of rules A and B for the outcomes of July to October 2026. Rule C was not calculated on real data. The SEC accepted the report for November 2026 on 23 December 2026. Only its entry in the submissions list was seen and the report was not opened.

## Corrections after the lock

A correction is allowed only if the code departs from the locked text, and only before the SEC accepts the report for December 2026. The old lock, its timestamp and any forecast made under it move to a dated folder in `reports/early-warning/superseded` and stay public. The difference is described, and the new version gets its own lock, timestamp and forecast. Any later change is exploratory and not part of this test.

## Limitations

- **Volatile small groups.** In a group with few loans, one charge-off can move the rate strongly. Three such rates are averaged and applied to the whole balance the group has in month *t*. Rule C can therefore miss for reasons unrelated to delinquency. This applies mainly to loans without a reported status.
- **SEC pages.** The checks compare stored copies and cannot prove that a copy came from the SEC or that the local exhibit is the file at the stated address. Addresses, times and digests are published so that others can check both.
- **Unreported amounts.** If an amount is missing, the true loss is unknown and the calculated rate may be too low, or too high if the missing amount is a reversal. Every forecast and actual rate is published with the affected share of the balance. If fewer than 50 loans are concerned, only `below 50 loans` is shown. Any conclusion that rests on such a month must say so.

## Publication and replay

Group rates are not printed, because a group can hold fewer than 50 loans. Any later table of group rates must follow the 50-loan rule of the [portfolio report](portfolio-auto.md#small-groups).

`evaluate()` always requires the six test months of the plan and takes no other window. The synthetic run uses the separate `evaluate_synthetic()`, which accepts invented months of 2001 only and marks its result `synthetic`.

The [study script](../benchmarks/early_warning_run.py) reads the reports, records forecasts and outcomes and applies the criterion. It works only after the lock and stops if a locked file changed. It refuses to replace a record, and it refuses a forecast if a file or a stored submissions list already shows the report of the outcome month. This only guards against mistakes. The timestamp decides.

The timestamp authority receives a SHA-256 and a random number, nothing else. The timestamp shows that a file existed at that time. It does not show that the rule is right or that anyone reviewed it.

The synthetic runner has no option for a data file. It invents 400 loans, applies the rules and prints a result marked `synthetic`:

```bash
.venv/bin/python benchmarks/early_warning.py
```
