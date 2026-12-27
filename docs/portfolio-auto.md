# Bridgecrest 2024-1 | Monthly portfolio report

[Aggregate report](../reports/portfolio-auto.json) · [Runner](../benchmarks/portfolio_auto.py) · [Pinned EX-102 files](../benchmarks/auto_transfer_sources.json) · [Related model study](auto-transfer.md)

## Question

How do delinquency, charge-offs and recoveries of one public auto loan pool change from month to month? The report describes the pool. No model is fitted, and it is not one of the registered experiments.

## Findings

The active balance fell from USD 317.7 million in January to USD 218.8 million in October 2026. Monthly charge-offs stayed between USD 6.1 and 7.2 million from February on, so they grew relative to the balance.

| 2026 | Active balance, USD million | Charged off, USD million | Recovered, USD million | Charge-off rate | Net loss rate | Balance more than 60 days late |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| January | 317.7 | 8.70 | 2.53 | | | 14.5% |
| February | 306.3 | 6.76 | 2.36 | 2.13% | 1.38% | 13.3% |
| March | 294.8 | 6.43 | 2.65 | 2.10% | 1.23% | 13.6% |
| April | 283.3 | 6.84 | 2.24 | 2.32% | 1.56% | 13.8% |
| May | 271.6 | 7.20 | 1.79 | 2.54% | 1.91% | 13.6% |
| June | 261.5 | 6.13 | 2.27 | 2.26% | 1.42% | 15.2% |
| July | 250.2 | 6.74 | 1.74 | 2.58% | 1.91% | 15.7% |
| August | 239.8 | 6.05 | 1.76 | 2.42% | 1.72% | 15.3% |
| September | 229.1 | 6.57 | 1.69 | 2.74% | 2.03% | 16.6% |
| October | 218.8 | 6.27 | 1.56 | 2.74% | 2.06% | 16.2% |

Rates divide the month's amount by the active balance at the end of the month before. They are monthly and not annualized. The last column adds two rounded shares.

One month later, pooled over nine month pairs and weighted by balance:

| Days past due | Moved to a worse group | Charged off |
| --- | ---: | ---: |
| 0 | 14.6% | 0.2% |
| 1–30 | 19.3% | 0.7% |
| 31–60 | at least 31.5% | 1.5% |
| 61–90 | 28.5% | 13.4% |
| 91 or more | not applicable | 14.0% |

## Definitions

- **Active** means a reported ending balance above zero. A missing balance is unknown and does not count as zero. A closed loan can become active again.
- **Charged off** is the sum of `chargedoffPrincipalAmount` over all loans in the file, net of reversals. The loan count covers positive amounts only.
- **Recovered** is the sum of `recoveredAmount`, net of reversals. The [SEC schedule](https://www.law.cornell.edu/cfr/text/17/229.1125) defines it as amounts received after a charge-off.
- **Net loss** is charged off minus recovered in the same month.
- **Delinquency shares** cover active loans with a stated `currentDelinquencyStatus`. Loans without one are listed separately and never treated as current.
- **Moves** compare a loan with its own status one month later. A positive charge-off takes precedence over every other move.

## Small groups

Every published share or loan count describes at least 50 loans. A share built on 1 to 49 loans is merged with other cells until the group holds 50, so the remainder does not reveal it. Loan-months are rounded to the nearest 100 and missing balances to the nearest 50. The run stops if a monthly total would describe fewer than 50 loans.

## Limits

- **June recoveries.** 2,842 loans show a recovery in June against 1,102 to 1,299 in the other months. A separate one-off check, not part of the runner, places the excess in loans with no charge-off seen in these files, mostly with amounts of USD 50 to 250. The files do not state a reason. The June amount is within the range of the other months.
- **July status.** 4.7% of the active balance has no delinquency status in July. No reported field explains the gap.
- **No recovery rate.** Many recoveries belong to charge-offs before January. Recovered divided by charged off is neither a recovery rate nor one minus loss given default.
- **One trust, one sponsor, ten months.** The pool shrinks and ages, and loans that pay off leave it. A rising rate does not show that credit quality worsened for new loans or for the sector.
- **Seen data.** The months overlap with earlier AEGIS studies. The report cannot serve as a fresh test of a model or warning rule.

## Replay

Place the ten 2024-1 exhibits as described in the [auto transfer study](auto-transfer.md#replay), then run from the repository root:

```bash
.venv/bin/python benchmarks/portfolio_auto.py --check
```

The runner verifies the pinned digest of each file, rebuilds the report and compares it byte for byte. It downloads nothing. Never commit the raw files.
