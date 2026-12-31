# Three Bridgecrest auto pools at the same pool age

[Aggregate report](../reports/pool-comparison.json) · [Runner](../benchmarks/pool_comparison.py) · [Certificate reader](../benchmarks/pool_comparison_source.py) · [Monthly report on Bridgecrest 2024-1](portfolio-auto.md)

## Question

How do the balance, the delinquency and the gross charge-offs of Bridgecrest 2024-1, 2024-3 and 2025-1 look at the same number of months after the cutoff date? The source is one monthly servicer certificate per pool and month, filed with Form 10-D as Exhibit 99.1. The report covers pool ages 1 to 23, which all three pools have reached:

| Pool | Cutoff date | Months covered |
| --- | --- | --- |
| Bridgecrest 2024-1 | 31 December 2023 | January 2024 to November 2025 |
| Bridgecrest 2024-3 | 30 June 2024 | July 2024 to May 2026 |
| Bridgecrest 2025-1 | 31 December 2024 | January 2025 to November 2026 |

The report describes. It fits no model, ranks no pool, publishes no difference between pools and names no cause.

## How to read the tables

> Pool age counts months since the cutoff date. It is not the age of the loans. Bridgecrest 2024-1 and 2025-1 start in January, one year apart. Bridgecrest 2024-3 starts in July. Effects of pool age cannot be separated from season or calendar period.

> Counts are receivables as reported by the servicer. They were not verified as distinct loans or people. A measure is withheld for all three pools if any pool has fewer than 100 receivables in that group and month. Exact figures are public in the SEC filings.

> Shares use unrounded values. Rounded parts need not add up to a rounded total.

| Measure | Definition | Certificate lines |
| --- | --- | --- |
| Closing balance and receivables | Principal balance and number of receivables on the last day of the month | 9 |
| Remaining balance share | Closing balance divided by the original pool balance | 9 / 14 |
| 31-60, 61-90 and 91-120 days | Balance and receivables of the delinquency group on the last day of the month | 51, 52, 53 |
| 61+ days | Sum of the groups 61-90 and 91-120 days | 52 + 53 |
| Delinquency share | Balance of the group divided by the closing balance | 51, 52, 53 / 9 |
| Gross charge-offs | Amount charged off in the calendar month, before recoveries | 8 |
| Share of the opening balance | Gross charge-offs divided by the balance at the start of the month | 8 / 1 |

Delinquency describes one day, the end of the month. Gross charge-offs describe a whole month. The two have different denominators and must not be added.

Receivable counts round to the nearest 50, balances to the nearest USD 0.1 million and shares to one decimal. Ties round up. Recoveries, net losses, cumulative losses and the number of charge-offs are left out.

**The printed ratio for more than 60 days is not used.** Line 55 of the certificates prints a share of receivables more than 60 days past due. This report calculates 61+ from the amounts instead, as lines 52 + 53 divided by line 9. Up to August 2025 the two agree to the printed two decimals in all 42 certificates. From the September 2025 collection period on the printed ratio is higher than the calculated one in every month and pool: in all 45 certificates up to November 2026, by 0.04 to 1.14 percentage points. Within the compared pool ages this concerns ages 21 to 23 of Bridgecrest 2024-1, 15 to 23 of 2024-3 and 9 to 23 of 2025-1, by 0.04 to 0.92 points. The label of the line is the same in all certificates. The cause has not been established. The shares in this report were not adjusted to the printed ratio.

The tables show selected pool ages. The [aggregate report](../reports/pool-comparison.json) has all 23, with balances and receivable counts. It leaves out the number of receivables in the pool at pool ages 18 to 21.

## Pool balance

Remaining balance share at the end of the month, as a percentage of the original pool balance.

| Pool age | Bridgecrest 2024-1 | Bridgecrest 2024-3 | Bridgecrest 2025-1 |
| ---: | ---: | ---: | ---: |
| 1 | 98.3% | 98.2% | 98.1% |
| 2 | 96.5% | 96.2% | 96.3% |
| 3 | 94.2% | 94.3% | 94.3% |
| 4 | 91.9% | 91.9% | 92.2% |
| 6 | 87.3% | 86.4% | 87.6% |
| 9 | 79.5% | 79.2% | 80.3% |
| 12 | 72.9% | 72.6% | 73.4% |
| 15 | 66.3% | 65.9% | 66.5% |
| 18 | 59.9% | 59.2% | 60.2% |
| 21 | 53.2% | 53.2% | 54.1% |
| 23 | 49.2% | 49.5% | 50.1% |

> The balance falls through payments, charge-offs, repurchases and removals that the certificates call “Collateral Takeout & Unwinds”. Over pool ages 1 to 23 these removals equal 1.2%, 0.7% and 0.9% of the original balance of Bridgecrest 2024-1, 2024-3 and 2025-1. No document reviewed explains them. A lower share does not show faster repayment.

## Delinquency

Balance of each group at the end of the month, as a percentage of the closing balance of the same pool.

> The servicer says it modified its written servicing policy in January 2024 and July 2024. It states that this “did not result in any material modifications to the servicer’s servicing practices” and does not say what was changed. These dates are pool ages 1 and 7 for Bridgecrest 2024-1, age 1 for Bridgecrest 2024-3, and before the cutoff of Bridgecrest 2025-1. The same contract terms do not show the same servicing. Differences can reflect servicing as well as payment behavior.

The reviewed documents do not establish whether the servicing policy changed again after January 2025. The latest one that states a change is the Bridgecrest 2025-1 prospectus of that month. That no such document was found does not show that nothing changed. This concerns most of the compared months, and nearly all of those of Bridgecrest 2025-1. It is not known whether the three pools were serviced in the same way.

> The prospectuses of Bridgecrest 2024-1 and 2024-3 state numeric limits on payment extensions. The Bridgecrest 2025-1 prospectus does not. An extension can take a receivable out of a delinquency group, so lower delinquency does not by itself show better payment. The certificates also report monthly extension totals. This report does not use them.

### 31-60 days

| Pool age | Bridgecrest 2024-1 | Bridgecrest 2024-3 | Bridgecrest 2025-1 |
| ---: | ---: | ---: | ---: |
| 1 | 3.3% | 1.8% | 1.4% |
| 2 | 4.1% | 4.2% | 2.9% |
| 3 | 6.5% | 6.8% | 4.9% |
| 4 | 7.3% | 7.5% | 5.3% |
| 6 | 9.5% | 7.9% | 6.5% |
| 9 | 9.2% | 8.0% | 8.1% |
| 12 | 11.2% | 10.0% | 9.7% |
| 15 | 11.2% | 10.6% | 9.4% |
| 18 | 11.6% | 11.0% | 10.1% |
| 21 | 11.4% | 9.9% | 10.2% |
| 23 | 12.3% | 11.5% | 11.7% |

### 61-90 days

| Pool age | Bridgecrest 2024-1 | Bridgecrest 2024-3 | Bridgecrest 2025-1 |
| ---: | ---: | ---: | ---: |
| 1 | withheld | withheld | withheld |
| 2 | withheld | withheld | withheld |
| 3 | withheld | withheld | withheld |
| 4 | withheld | withheld | withheld |
| 6 | 5.1% | 5.1% | 3.6% |
| 9 | 4.3% | 3.2% | 3.7% |
| 12 | 7.0% | 5.4% | 6.1% |
| 15 | 6.3% | 7.0% | 5.1% |
| 18 | 7.4% | 7.7% | 6.2% |
| 21 | 8.2% | 6.2% | 6.3% |
| 23 | 7.9% | 6.4% | 6.0% |

### 91-120 days

| Pool age | Bridgecrest 2024-1 | Bridgecrest 2024-3 | Bridgecrest 2025-1 |
| ---: | ---: | ---: | ---: |
| 1 | withheld | withheld | withheld |
| 2 | withheld | withheld | withheld |
| 3 | withheld | withheld | withheld |
| 4 | withheld | withheld | withheld |
| 6 | 2.0% | 1.7% | 1.3% |
| 9 | 2.5% | 1.9% | 1.5% |
| 12 | 3.0% | 2.3% | 2.7% |
| 15 | 3.4% | 3.5% | 2.8% |
| 18 | 5.4% | 5.4% | 4.7% |
| 21 | 5.5% | 4.4% | 5.6% |
| 23 | 6.3% | 5.1% | 5.4% |

### 61+ days

| Pool age | Bridgecrest 2024-1 | Bridgecrest 2024-3 | Bridgecrest 2025-1 |
| ---: | ---: | ---: | ---: |
| 1 | withheld | withheld | withheld |
| 2 | 1.2% | 0.7% | 0.5% |
| 3 | 1.8% | 2.0% | 1.4% |
| 4 | 3.6% | 3.9% | 2.7% |
| 6 | 7.1% | 6.8% | 4.9% |
| 9 | 6.8% | 5.1% | 5.2% |
| 12 | 10.1% | 7.7% | 8.8% |
| 15 | 9.7% | 10.6% | 7.9% |
| 18 | 12.8% | 13.1% | 10.9% |
| 21 | 13.7% | 10.6% | 11.9% |
| 23 | 14.2% | 11.5% | 11.5% |

## Gross charge-offs

Each pool has its own table. The tables are not meant for a comparison between pools.

> Servicer-reported gross charge-offs for the calendar month, before recoveries. Whether reversed charge-offs are already deducted could not be verified for these months. The pools share contractual charge-off terms, but no document shows that the servicer applied them in the same way over time. The servicer modified its written policy in January 2024 and July 2024 without saying what was changed. Read each pool on its own.

### Bridgecrest 2024-1

| Pool age | Gross charge-offs in the month | Share of the opening balance |
| ---: | ---: | ---: |
| 1 | withheld | withheld |
| 2 | withheld | withheld |
| 3 | USD 6.5 million | 1.0% |
| 4 | USD 7.5 million | 1.1% |
| 6 | USD 9.6 million | 1.5% |
| 9 | USD 11.0 million | 1.9% |
| 12 | USD 10.1 million | 1.9% |
| 15 | USD 10.0 million | 2.1% |
| 18 | USD 9.4 million | 2.2% |
| 21 | USD 9.0 million | 2.3% |
| 23 | USD 7.8 million | 2.2% |

### Bridgecrest 2024-3

| Pool age | Gross charge-offs in the month | Share of the opening balance |
| ---: | ---: | ---: |
| 1 | withheld | withheld |
| 2 | withheld | withheld |
| 3 | USD 4.4 million | 0.6% |
| 4 | USD 7.9 million | 1.0% |
| 6 | USD 11.9 million | 1.7% |
| 9 | USD 9.2 million | 1.4% |
| 12 | USD 9.8 million | 1.6% |
| 15 | USD 9.9 million | 1.8% |
| 18 | USD 10.8 million | 2.2% |
| 21 | USD 8.4 million | 1.9% |
| 23 | USD 9.2 million | 2.2% |

### Bridgecrest 2025-1

| Pool age | Gross charge-offs in the month | Share of the opening balance |
| ---: | ---: | ---: |
| 1 | withheld | withheld |
| 2 | withheld | withheld |
| 3 | USD 3.3 million | 0.5% |
| 4 | USD 6.3 million | 0.9% |
| 6 | USD 7.0 million | 1.1% |
| 9 | USD 7.6 million | 1.3% |
| 12 | USD 9.5 million | 1.7% |
| 15 | USD 8.8 million | 1.8% |
| 18 | USD 8.3 million | 1.8% |
| 21 | USD 8.6 million | 2.1% |
| 23 | USD 8.3 million | 2.2% |

## Disclosure control

The unit is the receivable as the servicer reports it. A value is published only if at least 100 receivables stand behind it in each of the three pools. If one pool falls short, all three are withheld at that pool age.

| Withheld in all three pools | Pool ages | Reason |
| --- | --- | --- |
| 61+ days | 1 | Fewer than 100 receivables in at least one pool |
| 61-90 days and 91-120 days | 1 to 4 | The same, for one or both groups. Next to a published 61+ total, one alone would give the other away |
| Gross charge-offs | 1 and 2 | Fewer than 100 receivables in at least one pool |
| Receivables in the pool | 18 to 21 | Exact numbers in earlier AEGIS reports |

In total, 105 of 1,173 values are withheld. In the report they are `null` with the list of pool ages, never zero.

The last row is an additional precaution of the privacy review. The [auto transfer report](../reports/auto-transfer.json) gives exact numbers of loans for Bridgecrest 2025-1 at pool ages 18 to 20, and the [sponsor calibration report](../reports/auto-sponsor.json) gives one exact total for Bridgecrest 2024-3 at pool ages 20 and 21. A rounded number next to them would show within about 50 how many receivables the earlier report leaves out.

**These numbers are left out, not hidden from estimates.** Balances are published for the same months, and the average balance per receivable changes slowly between the published months before and after. A reader can therefore estimate them approximately. Tests of this method did not establish an exact number. For Bridgecrest 2024-3 the total in the sponsor calibration report narrows two of the numbers as well. For Bridgecrest 2025-1 the auto transfer report states three of them exactly.

The runner checks the following before it writes. If checks 2 to 9 fail or cannot be completed, it prints `NOT VERIFIED`. In every case it stops and leaves any earlier report as it was.

1. The list of source files has the approved SHA-256, and every certificate reconciles without a difference, also outside the 23 months.
2. The data calls for exactly the withheld values in the table above. A longer or a shorter list stops the run.
3. Only listed keys, texts, months and number formats may appear in the report.
4. Every published group has at least 100 receivables, and at least 100 remain in the pool outside the published delinquency groups.
5. Between any two months the number of receivables in a pool changes by at least 100. The check uses the exact numbers, also where they are withheld. It then uses only what a reader can see: the ranges behind the rounded numbers, the exact number at the cutoff date and the exact monthly numbers in earlier reports. Two numbers that are 100 apart after rounding stop the run, because the true change can be 51.
6. The two pool counts that the sponsor calibration report covers together fit its total. The runner reads the total, its months and its source list, and compares them with the verified ones. This comes in addition to the SHA-256 of the file. The total leaves out receivables without a usable later record, so it is a lower limit for the sum of the two counts. The total less its number of different receivables is a lower limit for each count. As a plausibility check, the total must also be at least twice the count at pool age 22. This is checked for the true values and for every alternative. Neither count may be published.
7. The delinquency total that the certificate prints on line 54 equals lines 51 + 52 + 53, separately for amounts and for receivables. A certificate that breaks this already stops at check 1, with `STOP`. This too is checked for the true values and for every alternative.
8. All other JSON files in `reports/` that name one of the pools have been assessed and are unchanged. A new one stops the run. Forecasts of the early warning study on Bridgecrest 2024-1 pass if they name no month before 2026.
9. For each withheld delinquency group and each withheld charge-off, in each pool, there are two alternatives. Two further sets change all of these groups together. Both are described below.

### Alternatives for the withheld groups

This part concerns the first three rows of the table. It does not concern the number of receivables in the pool at pool ages 18 to 21, which is far above 100. The runner builds other complete sets of values for the three pools, in two ways.

- **One group at a time.** For each of the 33 withheld groups, counted by pool and pool age, there are two sets. In the first the group is empty. In the second it has at least 100 receivables and at least USD 1 million. This shows that no single group can be placed on one side of 100. It does not show that all groups can differ within one set.
- **All groups at once.** Two more sets change all 33 groups together. Each group is empty in one of them and has at least 100 receivables and at least USD 1 million in the other. So the report does not fix on which side of 100 any of the 33 groups lies, also when all of them may differ together. It does fix relations between them: at pool ages 2 to 4 the two parts add up to the published 61+ group, and at each withheld age at least one pool is below 100 in the group or, for the parts of 61+, in one of the two.

"Complete" means the certificate lines that the runner reads: 1, 2, 3, 5, 6, 8, 9, 14, 15 and 51 to 54. Each set must

- give exactly the same report, including the list of withheld pool ages,
- differ from the true values in withheld groups only, so that totals, pool balances and everything stated in earlier AEGIS reports stay the same,
- fit the identities of the certificate: 61-90 and 91-120 days add up to 61+, line 54 equals its three groups, no group is negative, the delinquency groups fit into the pool, and charge-offs and principal collections of the month keep their sum.

Nothing in the report can tell the sets apart. A reader of the report alone can therefore not determine on which side of 100 a withheld group lies.

The method uses no upper bound for a withheld group and no rule on how receivables move. No such rule is established:

- **More than one group in a month is possible.** A receivable 60 days past due at the end of one month is 91 days past due after a month of 31 days without a payment. It then moves from 31-60 to 91-120 days. In the same way 30 days become 61. The [monthly report on Bridgecrest 2024-1](portfolio-auto.md) shows moves of two or more groups in 2026. The prospectuses allow changed due dates and extensions, and no limit on movement between groups was found in them.
- **A balance can grow.** No reviewed document rules out that the balance of a group rises without new receivables.
- **The fall of a pool does not bound its charge-offs.** The pool also changes through pledged receivables, takeouts, principal collections and purchases.

### What this does not cover

- **Likelihood.** The alternatives are possible, not likely. A reader can estimate that a group is small at a low pool age, for example because the prospectuses exclude receivables more than 30 days past due at the cutoff date. A reader who assumes that receivables move by at most one delinquency group a month can conclude that some withheld groups have at least 100 receivables, and that another one is below 100 in at least one pool, but not in which pool. The assumption is unproven. The monthly report on Bridgecrest 2024-1 gives a figure for a later period only. It covers nine pairs of consecutive months from January to October 2026, pool ages 25 to 34, outside the ages compared here. It counts active loans with a stated delinquency status. There, 0.5% of the opening balance of loan-months that started with 0 days past due stood two or more delinquency groups worse one month later. For those that started at 1-30 days it is also 0.5%. A loan enters once for each pair of months, and charged-off loans are counted apart. For loan-months that started at 31-60 days that report withholds the figure. The figures say nothing about other pools, other periods or the pool ages 1 to 4.
- **Values between the alternatives.** The check does not show that all of them are possible, nor every combination of large and small groups. Two sets that change all groups together are two examples.
- **Certificate lines that the runner does not read,** such as cumulative losses, recoveries, line 55 and extension totals. This report publishes none of them, and the alternatives do not give values for them.
- **Other sources.** The SEC filings contain the exact figures.
- **Text pages and later reports.** The runner reads JSON files only. A new report that names one of the pools, also as part of a study of another lender, stops the runner until someone has assessed it.
- **Assessment by reading.** That no earlier report gives a value for pool ages 1 to 4 was checked by reading the reports. The automatic test only looks for the names of the months.
- **Average charge-offs.** The auto transfer report gives exact numbers of charged-off loans for Bridgecrest 2025-1 at pool ages 19 to 22, all above 400. Together with the amounts here they give an average per loan, although this report leaves charge-off counts out.
- **Earlier reports themselves.** Some of them, such as the auto transfer report, contain exact numbers below 100. This report does not change them.

**What withholding means.** It is a rule for the output of this project. It hides nothing that is public already: anyone can read the exact figures, including the withheld ones, in the SEC filings. The report makes no claim of anonymity and does not protect individual borrowers. The limit of 100 is a safety margin. It does not prove that 100 distinct loans or people stand behind a value.

## Checks

A second calculation was written and fixed before its author read the runner. It reads the certificates with separate code and agrees with all 1,068 published values. It uses another method, but the same AI system had also written most of the certificate reader.

An earlier version of the privacy check relied on assumptions about monthly movement and on the fall of the pool. A review rejected them, and the method above replaces that version.

As an additional test, a separate attack tried to narrow the withheld numbers from all published values at once. It was run with and without those assumptions. For no withheld group could it show that fewer than 100 receivables stand behind it. With the unproven assumption of at most one delinquency group a month, it could show that some withheld groups have at least 100 receivables. Without it, it could not place any withheld group on either side of 100. This test supports the result and is not part of the proof.

Three runs with different hash seeds produced the same bytes.

All of this work, including the second calculation, was done with the same AI system. No independent person has reviewed it.

## Limits

- **One sponsor, three trusts.** The pools say nothing about other lenders or later pools.
- **Season and calendar.** Equal pool age means different calendar months, and for Bridgecrest 2024-3 a different season.
- **Servicer figures.** The report checks that the certificates add up. It cannot check that the servicer counted or classified correctly.
- **Source files are not in this repository.** The report names only the SHA-256 of a private list of source files. A reader without that list cannot confirm from the hash which filings were used, but can compare the values with the public certificates.

## Replay

With the private archive of certificates, from the repository root:

```bash
.venv/bin/python benchmarks/pool_comparison.py --archive FOLDER --check
```

The runner rebuilds the report and compares it byte for byte. It downloads nothing and changes nothing in the archive. Without the archive, the tests check the saved report against the fixed schema and run the calculation on synthetic certificates only. Never commit the source files.
