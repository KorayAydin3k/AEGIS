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

## Freeze the modelling cohort

Run `make split` to create `data/processed/customer-splits.csv` and the [split report](reports/uci350-split.json). The manifest contains only the customer ID and partition. The report records its fingerprint, the input archive fingerprint and the 19 eligible September-close input fields.

We reserve 20% of each outcome class for validation and 20% for the final test, rounding each holdout to the nearest whole customer. The remainder goes to training. Within each class we sort the SHA-256 digest of the ASCII string `42:<customer_id>` (numeric ID breaks ties). A change in workbook row order therefore preserves assignment. Customer IDs are join keys. The outcome is used for stratification; neither is a model input.

Fit preprocessing and candidate models on training customers. Use validation for development decisions and preserve the test customers for the final locked-model evaluation. All labels refer to October 2005, so this split measures within-cohort generalization. Demographic fields remain available separately for segment audits.

## Next milestone

Train a constant event-rate reference and a regularized logistic regression baseline. Fit all learned transformations on training data and evaluate the first comparison on validation.
