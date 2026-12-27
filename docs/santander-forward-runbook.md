# Santander forward study · Monthly runbook

The [protocol](santander-forward.md) decides. This page only says how to carry it out with the [evidence tool](../benchmarks/santander_forward_evidence.py). The tool never scores or evaluates a Santander month, and it changes none of the 16 locked files.

**No forecast before the SEC report is verified. A missed window is never replaced.**

## Before January

1. Hold the ten Bridgecrest 2024-1 exhibits in `data/raw/auto-transfer/2006743` with the hashes in [the manifest](../benchmarks/auto_transfer_sources.json).
2. Run `.\.venv\Scripts\python.exe benchmarks/santander_forward_evidence.py reference` on the computer that will score. It rebuilds the historical model, which must match the report exactly, and stores a fingerprint of every bit of it. If it does not, stop. Do not round, retry with other settings or change the model.
3. Keep that computer and Python environment unchanged until the evaluation in May 2027. The evaluation recomputes the predictions and accepts no difference in the last digit. The tool compares processor, libraries and model before every score.
4. Have `openssl` and a certificate bundle that holds DigiCert Trusted Root G4. Git for Windows ships both.

## Each scoring month (January, February, March 2027)

Set `SEC_USER_AGENT` for the terminal only, with a name and the contact address. Never write it into a file. The tool sends three requests with a pause before each and does not retry a refusal.

Run from the repository root, in the project environment and never with the system Python. In PowerShell, set these once per terminal:

```powershell
$py = ".\.venv\Scripts\python.exe"
$tool = "benchmarks/santander_forward_evidence.py"
$ssl = "C:\Program Files\Git\usr\bin\openssl.exe"
$roots = "C:\Program Files\Git\usr\ssl\certs\ca-bundle.crt"
```

| Step | Command | Stop when |
| --- | --- | --- |
| 1. Fetch and verify | `& $py $tool collect --month 2026-12` | the filing is absent, unclear or not the first original |
| 2. Check | `& $py $tool ready` | it does not print a deadline |
| 3. Score, once | `& $py benchmarks/santander_forward.py score` | anything is reported as changed |
| 4. Pack | `& $py $tool package` | the receipt does not fit |
| 5. Timestamp | `& $py $tool stamp --month 2027-02 --openssl $ssl --roots $roots` | the token does not verify. Try again before the deadline |
| 6. Verify | `& $py $tool verify --month 2027-02 --openssl $ssl` | any difference |

Use the reporting month in step 1 and the outcome month in steps 5 and 6. The deadline is the end of the scoring month in UTC, which is 03:00 on the first of the next month in Türkiye. Aim for three days after the filing. Copy the `santander-forward` folder to a second private disk after step 6.

In April and May run only step 1, for `2027-03` and `2027-04`. Before the evaluation run `reference` and `verify` once more.

The index page shows the acceptance time in New York time (`America/New_York`) without naming the zone. The submissions list gives it in UTC, marked with `Z`. `collect`, `ready`, `package` and `verify` compare the two instants and stop on any difference, missing value, other format or an hour that a clock change makes unclear.

If `collect` stops because EDGAR shows the filing in another form, save the pages and ask before going on. Do not write the metadata by hand to get past it.

## What is kept, only locally

Everything lies in `data/raw/santander-forward`, which Git ignores.

- `evidence/filing-<month>`: the submissions list, the index page with the acceptance time, and their hashes. Other filings of the same period, amendments included, are listed and not used.
- `evidence/reference.json`: the fingerprint of the rebuilt historical model and the runtime.
- `evidence/package-<outcome>/manifest.json`: canonical JSON (RFC 8785) with the receipt, its hash, the filing hashes, the time, the model fingerprint and the runtime. It holds no loan and no prediction, only their hash.
- `request.tsq` with the nonce, `response.tsr`, `token.der`, `chain.pem`, `root.pem` and `verification.json`.

The timestamp authority receives the SHA-256 of the manifest and a random nonce, nothing else.

## What this proves

The token shows that the manifest existed before the outcome month began. The manifest binds the receipt, and the receipt binds the predictions. It does not show that the SEC pages are authentic, that no other forecast was made or that the study was reviewed. Call the study prospective only after the independent review that the protocol requires. The access times belong to this project, not to a lender or an investor.
