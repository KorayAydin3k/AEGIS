# Dataset and prediction contract

**Research question.** Given the available history of an existing Taiwanese credit card client at the September 2005 close, what is the probability of receiving the provider’s positive payment-default label in October 2005?

One row represents one client. The proposed feature cutoff assumes September statements, payments and status are available before scoring. Within-month posting times and a days-past-due rule for the target are unspecified. Customers with earlier delays remain eligible, so the outcome includes the possibility of continuing payment difficulty. The same target month applies to everyone. A future split by customer can evaluate this cohort. Out-of-time validation needs later labelled cohorts.

## Data dictionary

| Workbook field | Meaning and unit | Planned treatment |
|---|---|---|
| ID | Provider's client identifier | Check uniqueness, use only for bookkeeping and split integrity. |
| LIMIT_BAL | Credit limit in New Taiwan dollars, including supplementary credit | Candidate input. Require a positive denominator for ratios. |
| SEX, EDUCATION, MARRIAGE, AGE | Coded demographics and age in years | Reserve for appropriate segment audits. Exclude from the initial predictive input list. |
| PAY_0, PAY_2, PAY_3, PAY_4, PAY_5, PAY_6 | Repayment status from September backwards to April | Documented codes are −1 and 1 through 9. Retain raw codes, including 0 and −2. Evaluate explicitly categorical encodings during modelling. |
| BILL_AMT1 … BILL_AMT6 | Monthly statement amounts in New Taiwan dollars, September backwards to April | Keep signed values. Distinguish statement-to-limit ratios from transaction-level utilization. |
| PAY_AMT1 … PAY_AMT6 | Monthly amounts paid in New Taiwan dollars, September backwards to April | Preserve the calendar alignment. Reconcile billing cycles before constructing payment-to-statement ratios. |
| default payment next month | Provider's binary October outcome | 1 indicates the recorded event. Use only as a label. |

The public dictionary gives education codes 1–4 and marital-status codes 1–3. The audit counts values outside these published sets separately from missing cells. Negative statements are flagged for investigation and retained. The workbook supplies no individual explanation for a negative amount.

## Attribution and limits

I-Cheng Yeh (2009), *Default of Credit Card Clients*. UCI Machine Learning Repository, DOI 10.24432/C55S3H. The source data are available under CC BY 4.0. The audit reads the original data and publishes derived aggregate counts. Source and terms are available from [UCI](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients) and [Creative Commons](https://creativecommons.org/licenses/by/4.0/).

The original publication describes 25,000 observations. The downloadable workbook audited here contains 30,000. The audit identifies the exact archive and workbook by SHA-256. The cause of the sample-size difference is unresolved. [Yeh and Lien (2009)](https://doi.org/10.1016/j.eswa.2007.12.020)

The result is conditional on an existing account in a single historical cohort. It does not establish performance for applicants, contemporary portfolios, 90-day regulatory default, a twelve-month horizon or financial losses.
