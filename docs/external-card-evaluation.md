# External credit card evaluation

The frozen Taiwan model needs the 19 September-close fields rolled forward to a later score date, with matching units, code semantics and the next month's recorded payment-default outcome. Obtain a permitted, pseudonymous extract from the original provider or a compatible card issuer. Record product eligibility, label definition, publication delays, extract version and coverage before scoring. Request all eligible accounts, including those below the review threshold.

| Candidate | Research use | Admission decision |
|---|---|---|
| Taiwan Banking Bureau 45209 | Institution-month balances and card counts | Market context only. No borrower-level feature and label pairs. |
| Philadelphia Fed Large Bank Data | Quarterly aggregate credit-card trends | Market context only. Public tables aggregate the underlying supervisory records. |
| American Express Default Prediction | Separate account-level modelling benchmark | Check competition access and permitted uses. Anonymized variables and the competition target require a separate contract. |
| Later issuer extract | Evaluate the frozen Taiwan model | Pending a data dictionary, score-time availability evidence and mature linked outcomes. |

For each score date, freeze eligibility and include only inputs available by that date. Split chronologically for any retraining. Fit preprocessing and select parameters on training folds, using only labels finalized by each simulated fitting date. Document recurring accounts and cluster uncertainty by account when pooling repeated observations. Freeze the model version, threshold, primary log loss and review budget before opening the final period. Record missing outcomes and defer monthly performance metrics until coverage is complete.

The existing October 2005 test result is published. Additional comparisons on the reused validation partition are exploratory. For example, the fixed forest slightly increased validation AUC but increased log loss and captured six fewer events in 600 review slots. The primary probability metric supports retaining raw XGBoost.

[Same-dataset model comparison](https://doi.org/10.3390/jrfm18010023) · [Taiwan data](https://data.gov.tw/dataset/45209) · [Philadelphia Fed data access](https://www.philadelphiafed.org/surveys-and-data/y14-frequently-asked-questions) · [Amex competition](https://www.kaggle.com/competitions/amex-default-prediction/data) · [AEGIS intake and replay](temporal-validation.md)
