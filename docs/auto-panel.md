# Bridgecrest 2024-1 | Loan performance pilot

## Question

Among assets with positive reported ending balance, how well do two logistic regressions rank positive principal charge-offs in the first full calendar month after the anchor filing? This exploratory study follows a single US auto securitization pool. It is separate from the Taiwan serving model and the registered credit benchmarks.

## Public evidence and replay

[SEC EDGAR trust 2006743](https://www.sec.gov/edgar/browse/?CIK=2006743) · [Filing metadata](https://data.sec.gov/submissions/CIK0002006743.json) · [Pinned EX-102 files](../benchmarks/auto_panel_sources.json) · [Aggregate report](../reports/bridgecrest-2024-1-pilot.json)

The six selected monthly ABS-EE exhibits span May–October 2026. Each row represents an asset in a monthly disclosure. The 180,420 rows include zero-balance and incomplete records. They do not represent distinct borrowers. Raw XML and individual identifiers stay outside version control.

Run from the repository root. With existing XML files named YYYY-MM.xml in data/raw/bridgecrest-2024-1 use the following command.

```bash
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 .venv/bin/python benchmarks/auto_panel.py --check
```

To obtain missing exhibits, set SEC_USER_AGENT to your actual organization or project name and contact email and add --download. Follow the [SEC fair access guidance](https://www.sec.gov/os/accessing-edgar-data). Allow about 610 MB of disk space. The sequential downloader verifies pinned file hashes and refuses mismatches. The dashboard and tests work offline with the aggregate report. No raw file is uploaded by the batch.

## Design and timing

| Stage | Anchor | Public filing | Target month | Target filed |
|---|---|---|---|---|
| Fit | May 2026 | June 15 | July 2026 | August 17 |
| Evaluate | August 2026 | September 15 | October 2026 | November 16 |

Use assetNumber within this trust only. Reject duplicates and wrong reporting period ends. Require positive reportingPeriodActualEndBalanceAmount at the anchor. Label chargedoffPrincipalAmount above zero as an event in the specified target month. An explicit zero is a non-event for that month, including an account that already exited. Exclude absent, negative or missing target amounts and report their counts. Intervening positive charge-offs are counted separately without changing anchor eligibility. This endpoint measures a monthly accounting flow. It cannot estimate cumulative default incidence, loss severity or potential savings. The queue uses labeled observations only.

Both models standardize inputs on the training cohort, then fit L2 logistic regression with C=1. The first uses currentDelinquencyStatus as reported with zero fill and a separate missing flag. The second adds log(1 + ending balance). No asset identifier, interim observation or target-month input is a predictor. Review capacity rounds 10% up to the next whole slot. The expected count allocates tied cutoff slots uniformly. A fractional count is an expectation.

## Interpretation

All 13,255 labeled evaluation assets also appear in training. The July outcomes were public before the September scoring date. This tests later observations of existing assets in one trust. It cannot establish performance on unseen customers. The experiment was designed after inspecting source coverage and lacks an independent confirmation period.

At 1,326 review slots, expected capture was 99.17 of 338 with delinquency inputs and 99.00 with balance added. The small difference is descriptive. No significance test or model promotion is warranted. The next study should fix features, eligibility and evaluation windows before reviewing outcomes, add other trusts, and quantify variation across periods and repeated accounts. The pilot remains outside the primary registry until a separate recorded replay and review are complete.
