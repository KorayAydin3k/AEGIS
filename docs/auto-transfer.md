# Bridgecrest | Later months and held-out trusts

[Aggregate report](../reports/auto-transfer.json) · [20 SEC EX-102 exhibits](../benchmarks/auto_transfer_sources.json) · [Runner](../benchmarks/auto_transfer.py) · [Original pilot](auto-panel.md)

## Design

The unit is an asset-month within a trust. The 673,800 disclosure rows include inactive accounts. Each exhibit has a pinned digest, filing accession, publication date and period end. The public submission indexes are [2024-1](https://data.sec.gov/submissions/CIK0002006743.json), [2024-3](https://data.sec.gov/submissions/CIK0002029465.json) and [2025-1](https://data.sec.gov/submissions/CIK0002050168.json).

| Role | Trust | Anchor months in 2026 | Outcome months in 2026 |
|---|---|---|---|
| Training | 2024-1 | January–March | March–May |
| Later observations | 2024-1 | June–August | August–October |
| Held-out pools | 2024-3 and 2025-1 | June–August | August–October |

Fit once on 47,399 labeled observations from 16,228 assets. Training outcomes were public by June 15, before any evaluation anchor was filed. Dates simulate access to public reports. There was no prospective deployment. The first pilot already examined part of this period, and its training design differs. This is an exploratory extension outside the primary registry.

Use the pilot's positive ending balance rule and observed positive chargedoffPrincipalAmount during the first complete calendar month after the anchor filing. An explicit zero is a non-event for that specific month, even after an intervening exit. Exclude missing, absent or negative target values and retain their counts. Eligibility is based solely on the anchor. Interim events are descriptive. Neither lender loss nor cumulative default probability is estimated.

Both models use reported delinquency with missing values filled by zero, a separate missing indicator and log(1 + ending balance). Logistic regression uses training-only standardization, L2 regularization and C=1. Histogram gradient boosting uses 100 iterations, learning rate 0.05, seven leaves, minimum leaf size 100, L2 penalty 2 and no early stopping. No asset ID or trust ID is a predictor.

## Reading the evidence

Each labeled pool-month uses the same top 10% capacity rounded up. Expected counts include fractional allocations for ties. The interval is the 2.5th to 97.5th percentile of boosting minus logistic expected counts from 1,000 paired asset draws with replacement within that queue. Both queues are rebuilt at every draw. Fitted models are fixed. Intervals are descriptive, unadjusted for multiple comparisons and exclude refitting uncertainty.

Boosting captured more expected cases and had lower log loss in all nine queues. For October in 2025-1 the two models captured 211 and 261 of 505 cases in 2,077 slots. The difference was 50 cases, with a paired interval from 17 to 79. This result does not identify savings or support a serving policy change.

All later 2024-1 assets appeared in training. The other trusts share the same sponsor family. Asset identifiers are scoped to their trust and borrower overlap is unknown. Months repeat assets, so avoid treating nine queues as independent trials. Further evidence would require a separately selected sponsor and an untouched period with a fixed evaluation protocol.

## Replay

The dashboard and tests use the aggregate report. To reproduce from raw XML place YYYY-MM.xml files under data/raw/auto-transfer/CIK/ using the seven-digit CIK in each exhibit URL. Alternatively set SEC_USER_AGENT to an actual organization name and contact email and add --download, subject to [SEC fair access guidance](https://www.sec.gov/os/accessing-edgar-data). Allow roughly 2.3 GB for source XML. Never commit the raw files.

```bash
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 .venv/bin/python benchmarks/auto_transfer.py --check
```

The check compares all report fields except runtime versions after rounding metrics at the precision in the runner. A second local run also reproduced the complete JSON byte for byte.
