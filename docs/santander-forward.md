# Santander Drive 2024-3 · Forward evaluation protocol

**Planned only.** The [prior comparison](auto-confirmation.md) used August–October 2026 outcomes. This study asks whether the same fixed Santander adjustment still lowers log loss in later months on the same trust. Assets can recur. This cannot establish performance for new borrowers, different sponsors or Taiwan cards.

| Anchor period | Score after filing, by UTC month end | Outcome | Earliest possible label month |
| --- | --- | --- | --- |
| December 2026 | January 2027 | February 2027 | March 2027 |
| January 2027 | February 2027 | March 2027 | April 2027 |
| February 2027 | March 2027 | April 2027 | May 2027 |

## Before the first score

Commit the [protocol](../benchmarks/santander_forward.json), [digest](../benchmarks/santander_forward.sha256) and [runner](../benchmarks/santander_forward.py) before the first scoring filing. Preserve independently dated evidence of that commit. The local hash checks are reproducibility aids. Neither a Git author date nor a local clock proves prospective execution.

Run `.venv/bin/python benchmarks/santander_forward.py plan`. This requires no XML. Prepare the original Bridgecrest reference cache in advance using [auto replay instructions](auto-replays.md). The score command requires the existing data/raw/auto-transfer/2006743 files, reconstructs the original pipeline and checks its historical metrics. Retain the same runtime for every run. No target-period model fitting, threshold tuning or adjustment changes are allowed.

## Monthly collection and scoring

Use [SEC submissions for the trust](https://data.sec.gov/submissions/CIK0002024522.json). See a [historical ABS-EE example](https://www.sec.gov/Archives/edgar/data/1383094/000095013125001106/0000950131-25-001106-index.html). For each reporting month from December through April, confirm the first original ABS-EE for this trust, reporting date and EX-102 link against EDGAR. Archive the exact exhibit locally under data/raw/santander-forward/YYYY-MM.xml with a sibling YYYY-MM.json. Do not substitute amendments or infer filing dates from the schedule. Record amendments separately. If the trust, schema, timing or exhibit cannot be confirmed, stop and document the gap.

The metadata object requires five strings. Use cik 2024522, filed in YYYY-MM-DD, accession with dashes, url copied from the SEC exhibit link and sha256 of the downloaded XML bytes. The runner accepts the trust and depositor archive paths with sdart243ex102.xml. These metadata checks cannot authenticate locally supplied files. Retain official filing evidence for independent review.

In each scoring month run `.venv/bin/python benchmarks/santander_forward.py score` after the actual anchor filing. The command scores every positive-balance asset and creates an exclusive outcome-month receipt in the same directory. Preserve the receipt and independently timestamp its SHA-256 before the outcome month begins. Never publish asset identifiers or raw exhibits. A missed window invalidates the complete prospective comparison. No retrospective backfill or replacement month.

## Evaluation

After all five filings and all three receipts are available, run `.venv/bin/python benchmarks/santander_forward.py evaluate`. The runner reconstructs predictions and checks receipt equality before computing outcome metrics. Only call this prospective after independent review of source authenticity and receipt timing.

The primary criterion requires lower adjusted log loss in each of three months at eight-decimal precision. Report all monthly results, including failures. A positive reported principal charge-off is an event. Missing records, absent amounts and negative values remain unknown. Do not remove intervening charge-offs from the anchor population. Both classes are required each month. Show eligible, labeled and unknown counts, Brier score, ranking and fractional-tie capture at 10% of labeled assets. This queue conditions on label availability. The paired intervals use 1,000 asset draws within each month, conditional on fixed predictions. They do not account for multiple comparisons or between-month dependence. Do not pool repeated assets or claim intervention benefits.
