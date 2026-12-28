# Bridgecrest 2024-1 | Portfolio concentration

[Aggregate report](../reports/portfolio-concentration.json) · [Runner](../benchmarks/portfolio_concentration.py) · [Pinned EX-102 files](../benchmarks/auto_transfer_sources.json) · [Monthly portfolio report](portfolio-auto.md)

## Question

Where does the balance of one public auto loan pool lie, and did it become more concentrated in ten months? The report describes the pool by state, vehicle make, original loan amount and vehicle model year. No model is fitted, and a large share says nothing about the risk of a group.

## Findings

In October 2026 the pool had USD 218.8 million in 12,414 active loans. Concentration hardly moved in ten months: every top 5 and top 10 share stayed within 0.3 percentage points.

| Active balance | January 2026 | October 2026 |
| --- | ---: | ---: |
| Top 5 states | 47.1% | 46.9% |
| Top 10 states | 65.2% | 65.1% |
| HHI, states | 630 | 623 |
| Top 5 makes | 68.0% | 68.0% |
| Top 10 makes | 88.1% | 88.0% |
| HHI, makes | 1,075 | 1,075 |

The five largest states in October are Texas (13.4%), Florida (11.7%), Georgia (8.9%), California (6.8%) and North Carolina (6.0%). The five largest makes are Chevrolet (16.5%), Ford (14.7%), Nissan (13.7%), Kia (12.6%) and Hyundai (10.5%).

Loans of USD 20,000 to under 30,000 at origination hold 81.8% of the balance, the sum of two rounded shares. The largest 1%, 5% and 10% of loans hold 1.7%, 7.4% and 14.1%, so no small set of loans dominates.

## Definitions

- **Active** means a reported ending balance above zero. All shares divide by the balance of the active loans of the same month.
- **State** is `obligorGeographicLocation`, the current state of the borrower as reported. **Make** is `vehicleManufacturerName` without case and punctuation, so a brand and not its parent company.
- **Named groups** have at least 50 active loans in each of the ten months. All others form Other. If Other held 1 to 49 loans in any month, the smallest named group would join it.
- **Original amount** uses five fixed bands. They were set after a first look at their distribution.
- **Model year** merges the oldest and the newest years by loan counts until each end holds at least 50 active loans in every month. A thin year in between joins the year before it.
- **Top 5 and top 10** rank the named groups anew in every month. Other is never ranked.
- **HHI** is the sum of squared unrounded shares on a scale to 10,000, with Other as one group. It is therefore slightly higher than with every small group counted separately. The report calls no level high or low.
- **Largest loans** are the n highest ending balances, where n is the percentage of active loans rounded up. Loans of equal balance at the cutoff do not change the share. The balance at the cutoff is not published.

Shares have one decimal and round half to even. HHI is a whole number. Loan counts round to the nearest 50.

## Disclosure control

The runner checks before it writes, and any failure stops it without a report.

1. Every published share describes at least 50 loans.
2. If the loans behind one published value contain those behind another of the same month, the difference is empty or at least 50 loans. The check covers all tables, the series, the largest loans, the complement to the whole pool and the delinquency groups of the [monthly portfolio report](portfolio-auto.md).
3. One list of named groups serves all ten months. A group that crossed the limit would otherwise reveal itself between two months.
4. The published counts of two tables isolate no small overlap. See [combinations of tables](#combinations-of-tables).
5. Only listed keys with listed types and ranges may appear in the report.
6. No loan number of any month appears in the final bytes.

### Combinations of tables

The report has no cross table. A reader can still combine two tables. If one group has a loans, a group of another table has b loans and the pool has N loans, their overlap lies between max(0, a + b − N) and min(a, b). Every whole number in this range is possible, so the smaller group size is an upper bound and not a lower one.

The runner derives these ranges from the values in the report. A rounded count r stands for r − 25 to r + 24 loans and at least 50. The exact pool total narrows this range further, and the groups of largest loans enter with their exact sizes. The runner stops if the largest possible overlap is below 50 or if the counts contradict the total. An overlap of 1 to 49 loans could be derived only in that case. A union of groups contains one of the checked cells, so its largest possible overlap is no smaller.

This does not mean that every real overlap holds at least 50 loans. Many combinations of two tables hold fewer, and the report gives no such combination. The runner checks counts only. A separate one-off check on the October 2026 loans, not part of the runner, also covered shares and HHI. It crossed all published groups, including the largest loans and the delinquency groups of the monthly portfolio report, and found 1,293 overlaps of 1 to 49 loans. For each of them, another assignment of group labels to the same loans gives the same published values and a different overlap. The report therefore fixes the exact size of none of them.

It does allow estimates. For 423 of these overlaps the check did not find an alternative of 50 or more loans, so a reader may be able to tell that they are small. The check moved one attribute at a time, covered cells of October only and did not consider outside knowledge about single loans.

**Remaining limit.** These rules block the known ways to an exact figure for fewer than 50 loans. They do not remove all information. Rounded monthly shares allow a rough estimate of how many loans left the part of the pool outside the top 5 or top 10. In a test on this pool the typical error of such an estimate was 7.1 loans with the ten-month series and 8.5 without it, and in 7 of 36 steps the true number was between 1 and 49. A second grouping of the same dimension or a second version of HHI must never be published, because the difference between two versions can describe a few loans.

## Checks

A second calculation, written and fixed before the runner was read, agrees with all 282 compared values. The monthly loan counts and balances match the published portfolio report. Three further runs with different hash seeds produced the same bytes. A separate comparison of all published loan sets, together with the published delinquency groups, found no difference of 1 to 49 loans.

## Limits

- **One trust, one sponsor, ten months.** The pool shrinks and ages. Shares can move because loans pay off or are charged off, not only because balances move.
- **October only for groups.** The report gives group tables for one month and no cross tables.
- **Rounding.** A table need not add up to 100% or to the number of active loans.

## Replay

Place the ten 2024-1 exhibits as described in the [auto transfer study](auto-transfer.md#replay), then run from the repository root:

```bash
.venv/bin/python benchmarks/portfolio_concentration.py --check
```

The runner verifies the pinned digest of each file, rebuilds the report and compares it byte for byte. It downloads nothing. Never commit the raw files.
