# SBA 2022 · When does a larger review queue cover its cost?

The illustrative boosting queue captures 116 additional historical charge-offs when review capacity expands from 10% to 15%. The 2,264 extra reviews cost $113,200 at $50 each. If a successful intervention avoids $10,000 of loss, the additional band needs at least **9.76%** success among captured cases on a one-basis-point grid. At 10% assumed success the expected surplus is $2,800. At 9% it becomes an $8,800 shortfall.

## Marginal results

The [published scenario](../reports/sba-intervention-2022.json) uses $50 all-in cost per reviewed loan, $10,000 loss avoided per successful intervention and 10% conditional success. These are synthetic inputs. The [capacity report](../reports/sba-capacity-2022.json) supplies the historical counts for 45,285 loans and 992 recorded charge-offs within 36 months of first disbursement.

| Additional review band | Extra loans | Logistic cases | Logistic break-even | Logistic net | Boosting cases | Boosting break-even | Boosting net |
|---|---:|---:|---:|---:|---:|---:|---:|
| 0–5% | 2,265 | 199 | 5.70% | $85,750 | 210 | 5.40% | $96,750 |
| 5–10% | 2,264 | 117 | 9.68% | $3,800 | 133 | 8.52% | $19,800 |
| 10–15% | 2,264 | 108 | 10.49% | −$5,200 | 116 | 9.76% | $2,800 |
| 15–20% | 2,264 | 79 | 14.33% | −$34,200 | 67 | 16.90% | −$46,200 |

The cumulative 20% boosting queue still shows a positive $73,150 under these assumptions. The last band alone loses $46,200. Comparing cumulative totals with zero can hide the cost of expanding an existing queue.

## Interpretation

For each model, subtract adjacent cumulative counts to measure each band. Expected savings equal captured cases times conditional success probability times loss avoided per success. Subtract all reviews times unit cost. The minimum feasible probability is cost divided by potential savings at full success, rounded up to one basis point. Zero cost needs no savings. An unattainable threshold is null. Coverage uses exact arithmetic before rounding each scope to the nearest cent, with half cents rounded up.

The assumed benefit in the existing review calculator already includes success probability. Use $1,000 per captured case to reproduce this example there. Do not apply success twice.

This retrospective exercise assumes uniform effects and costs across loans and models. It cannot identify actual losses prevented, intervention effectiveness, net cash flows or a deployment budget. Source revisions, unobserved costs and uncertain case counts remain material. The original paired model intervals do not estimate uncertainty for adjacent bands.

## Reproduce

Run from the repository root. The second command changes the assumed success rate to 9% without modifying published evidence.

```bash
set -o pipefail
.venv/bin/python -m aegis.intervention | cmp - reports/sba-intervention-2022.json
.venv/bin/python -m aegis.intervention --cost-cents 5000 --avoided-cents 1000000 --success-bps 900
```

## Reproduce a selected budget

**Export JSON** downloads the full scenario across all budgets. **Export selection** records the active budget, assumptions, both model outcomes and parent report hashes. A keyboard or pointer preview leaves the selection unchanged. Entire queue starts at zero. Additional reviews start at the prior budget. Monetary amounts use USD cents and probabilities use basis points.

From the repository root, run `.venv/bin/python -m aegis.decision_receipt sba-2022-marginal-10-15.json` with the downloaded path. The checker recomputes both results using the local pinned evidence. A match establishes consistency with the supplied assumptions. It cannot establish authorship, actual savings or intervention effectiveness.
