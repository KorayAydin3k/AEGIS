# Santander Drive 2024-3 · Separate trust evaluation

The fixed Santander adjustment met the primary criterion. It lowered log loss in each of three months on a trust excluded from both the original fit and the [sponsor study](auto-sponsor.md). Brier score increased slightly in October. The adjustment left the review queue unchanged.

| 2026 outcome | Labeled | Unknown | Raw log loss | Adjusted | Change and paired 95% interval | Brier change |
|---|---:|---:|---:|---:|---|---:|
| August | 39,022 | 1,513 | 0.049345 | 0.042345 | −0.007000 [−0.007648, −0.006331] | −0.000073 |
| September | 37,845 | 1,428 | 0.051783 | 0.044044 | −0.007739 [−0.008350, −0.007096] | −0.000196 |
| October | 36,765 | 1,344 | 0.052268 | 0.045757 | −0.006511 [−0.007194, −0.005802] | +0.000050 |

## What was held fixed

The [plan](../benchmarks/auto_confirmation_plan.json) fixes the trust, monthly windows, coefficients, metrics, seeds and dependency hashes. This is a retrospective analysis with a local protocol lock. There was no public preregistration. The runner reconstructs the Bridgecrest 2024-1 logistic model, checks its published metrics and applies the Santander Drive 2024-1 adjustment without fitting on the evaluation trust. Calibration outcomes were filed by June 15, before the first scoring filing on July 15.

Each June–August positive end balance enters the corresponding cohort. The event is a positive principal charge-off in the first full calendar month after the filing. Missing records, omitted amounts and negative amounts are unknown. Only labeled assets enter the monthly 10% queue, with fractional allocation at cutoff ties. This measures retrospective capture among labeled assets. Operational queues would also face unresolved labels.

Each interval uses 1,000 paired asset resamples within a month, with fixed predictions and no multiplicity correction. Assets can repeat across months. Overlap of borrowers across trusts is unknown. These are the same calendar months as the earlier sponsor analysis. The result provides evidence for one additional trust and leaves later periods and other sponsors open.

## Reproduce

[SEC submissions](https://data.sec.gov/submissions/CIK0002024522.json) · [Exhibit hashes](../benchmarks/auto_confirmation_sources.json) · [Runner](../benchmarks/auto_confirmation.py) · [Report](../reports/auto-confirmation.json)

Use the Batch 45 environment. Set SEC_USER_AGENT to your organization and contact email for downloads. Omit --download with complete local data. The dashboard uses the published report and does not require raw XML.

```bash
.venv/bin/python benchmarks/auto_confirmation.py --download --check
```

Open Benchmark Explorer → Auto loans · Sponsor-specific calibration → Separate trust · Santander Drive 2024-3.
