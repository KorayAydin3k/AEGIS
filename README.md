<p align="center"><img src="docs/assets/aegis-shield.png" width="108" height="108" alt="AEGIS gold shield with an A monogram on navy"></p>

# AEGIS · Credit Risk Modelling

AEGIS studies one-month payment-default risk for existing credit card clients. Its first milestone makes the dataset, scoring date and outcome reproducible before any model is trained.

## What the source audit found

| Measure | Result |
|---|---:|
| Customer records / distinct customer IDs | 30,000 / 30,000 |
| Positive October 2005 labels | 6,636 (22.12%) |
| Missing cells across 25 fields | 0 |
| Customers with at least one repayment-status code outside the published dictionary | 25,939 |
| Customers with at least one negative monthly statement | 1,930 |

Values 0 and −2 appear in the monthly repayment fields. A complete table can still have ambiguous data. AEGIS retains the codes and reports their frequencies. The event rate above describes the workbook. Model validation starts in a later milestone.

[Dataset and prediction contract](docs/dataset.md) · [Machine-readable audit and fingerprints](reports/uci350-audit.json)

## Reproduce in GitHub Codespaces

Open the repository in a Python 3.12 Codespace. The included dev container runs `make setup` when created. For local Linux development or a Codespace created before this configuration was added, run `make setup` first.

```sh
make test
make audit
```

The first audit downloads the official UCI archive and verifies its pinned SHA-256 checksum. Subsequent runs use the verified local cache. The command rewrites `reports/uci350-audit.json` after a successful audit. CI repeats the checks and compares the generated report with the committed version. A clean checkout needs Python 3.12, make, and internet access for initial setup and data retrieval.

## Next milestone

Freeze a reproducible, customer-disjoint split and an explicit as-of feature list. Then compare regularized logistic regression with a constant event-rate reference, reserving an untouched test set for the eventual model comparison.
