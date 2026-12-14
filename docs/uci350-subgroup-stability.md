# Taiwan credit cards · Who leaves the review queue after refitting?

Across 100 refits, customers with September repayment codes below 2 had a higher median exit share despite fewer exits. Their original queue was much smaller. This comparison concerns the stability of review assignments on the same 6,000 validation customers.

| September PAY_0 | Accounts | Events | Original slots | Median exits | Median entries | Exit share, median [P05, P95] | Median event capture |
|---|---:|---:|---:|---:|---:|---:|---:|
| Below 2 | 5,377 | 878 | 82 | 16 | 18 | 19.51% [8.54%, 31.77%] | 4.78% |
| At least 2 | 623 | 449 | 518 | 33 | 31 | 6.37% [5.01%, 8.89%] | 85.75% |

Exit share divides the review weight lost by original queue weight in the group. Capture divides reviewed event weight by all events in the group. Entries and exits are measured against the original queue on every run. Separately computed group medians need not sum to the overall median. Boundary ties receive proportional weight.

## Design and limits

The [report](../reports/uci350-subgroup-stability.json) also covers recorded sex, age and education using the existing [demographic audit](../reports/uci350-demographics.json) definitions. These demographic labels are used only after scoring. PAY_0 is a model input and the lower group includes undocumented codes. The groups describe associations within October 2005. They do not establish causality, discrimination or performance in future cohorts.

The study repeats the [training bootstrap](uci350-refit-stability.md) and checks every run against its saved aggregate metrics. Each refit ranks the same validation customers for one shared 600-slot budget. No group quotas apply. The original allocation matches the frozen policy here. Refit queues use rank rather than the serving threshold.

P05, median and P95 are interpolated percentiles across refits conditional on the validation sample. They do not quantify population uncertainty. Small groups require particular caution. Education code 4 has 26 accounts, three events and no original slots, so exit share is null. Each dimension partitions the same accounts. Never pool totals across dimensions.

## Reproduction

From a prepared checkout with the Batch 56 report, UCI archive, customer split and selected model, run in Bash.

```bash
set -o pipefail
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1 .venv/bin/python -m aegis.subgroup_stability | cmp - reports/uci350-subgroup-stability.json
```
