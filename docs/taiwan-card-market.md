# Taiwan card market observations

From the repository root, reproduce the published report with
`make taiwan-cards`, or print it with `python -m aegis.taiwan_cards` in the
AEGIS environment. Select another period with `--month 2020-01`. Supply a
local official CSV or gzip file as the positional argument to evaluate a
different download.

Source: Taiwan Financial Supervisory Commission, Banking Bureau,
[dataset 45209](https://data.gov.tw/dataset/45209), distributed under the
[Open Government Data License v1.0](https://data.gov.tw/license).
The bundled gzip preserves the downloaded CSV bytes, including its BOM and
line endings. SHA-256 identifies the uncompressed source. To acquire another
snapshot without replacing the reference, use:

```sh
curl --fail --location 'https://www.banking.gov.tw/webdowndoc?file=%2Fstat%2Fopendata%2Fbanking66.csv' -o /tmp/banking66.csv
python -m aegis.taiwan_cards /tmp/banking66.csv
```

The observation month comes from the period-end month and ROC calendar year
(year + 1911). The catalogue modification date describes metadata and is
excluded from period selection. Columns preserve institution names and types
as published, including name suffixes. Cards are counts and revolving
balances are millions of New Taiwan dollars. A reported zero is retained.

The snapshot has 5,027 rows. In 31 rows the period fields appear concatenated.
Another 76 rows share a period, institution type and institution name with
another row. All members of ambiguous groups are excluded; the report lists
the original CSV line numbers. The 33 accepted rows for September 2026
describe reporting institutions including card companies. Coverage may be
incomplete. Differences in names over time may also reflect reporting changes.
The report supplies institution observations without computing a market total.
These data cannot be linked to the UCI account outcomes or used to evaluate
the frozen model.
