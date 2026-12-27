# Bridgecrest 2024-1 | Early warning rule

**Draft, not locked.** No real month has been forecast with these rules. [Values](../benchmarks/early_warning_plan.json) · [Digests](../benchmarks/early_warning_plan.sha256) · [Synthetic runner](../benchmarks/early_warning.py) · [Portfolio report](portfolio-auto.md)

## Question

Does the delinquency table of a monthly report predict the charge-off rate two months later better than a simple rule? The study covers one ageing pool. It fits no model and makes no claim about other pools, savings or the sector.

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

The six outcome months are December 2026 to May 2027, forecast from the reports of October 2026 to March 2027. Each forecast must be recorded before the report of its outcome month is public. A forecast missed or recorded late is never made up afterwards.

November 2026 is shown separately and never counted, because its report was probably public before the rule was written.

December 2026 and January 2027 will probably be recorded after the outcome month has begun, and December after it has ended. They test a forecast of an unpublished figure and not a warning ahead of time. The report states for each month whether the forecast was recorded before the outcome month began. The code cannot tell when a forecast was made. That proof belongs to the later steps.

## Success

The error is the absolute difference between a recorded forecast and the recorded actual rate, in percentage points. The simple rule with the lower mean error over the six months is the opponent. Rule C succeeds only if both conditions hold:

1. The mean error of C is lower than that of A and that of B.
2. The error of C is lower than that of the opponent in at least five of the six months.

An equal error is not a win. If A and B have the same mean error, C must beat both in a month to win it. If any of the six months is missing, the verdict is *incomplete* and success cannot be declared. A failure is published in the same way as a success.

If each month were a fair coin toss, five or more wins of six would occur in 7 of 64 cases, about 11%. Success would be a sign and not proof.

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

## Limitations

- **Volatile small groups.** In a group with few loans, one charge-off can move the rate strongly. Three such rates are averaged and applied to the whole balance the group has in month *t*. Rule C can therefore miss for reasons unrelated to delinquency. This applies mainly to loans without a reported status.
- **Unreported amounts.** If an amount is missing, the true loss is unknown and the calculated rate may be too low, or too high if the missing amount is a reversal. Every forecast and actual rate is published with the affected share of the balance. If fewer than 50 loans are concerned, only `below 50 loans` is shown. Any conclusion that rests on such a month must say so.

## Publication and replay

Group rates are not printed, because a group can hold fewer than 50 loans. Any later table of group rates must follow the 50-loan rule of the [portfolio report](portfolio-auto.md#small-groups).

`evaluate()` always requires the six test months of the plan and takes no other window. The synthetic run uses the separate `evaluate_synthetic()`, which accepts invented months of 2001 only and marks its result `synthetic`.

The runner has no option for a data file. It invents 400 loans, applies the rules and prints a result marked `synthetic`:

```bash
.venv/bin/python benchmarks/early_warning.py
```
