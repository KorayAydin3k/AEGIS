# AEGIS research and engineering priorities

**Next research decision — Can the frozen Taiwan model be evaluated on a later cohort?** The October 2005 test measures generalization to other customers in the same month. A new dataset is useful for this question only if the input timing, account population and outcome definition are comparable.

[Research portfolio](../README.md#research-portfolio) · [Verification guide](../RESEARCH.md#verify-research-evidence) · [Temporal protocol](temporal-validation.md)

[Santander forward evaluation](santander-forward.md) · Planned February–April 2027 outcomes. This independent study remains outside the published experiment count pending evidence.

## Current priorities

| Priority | Evidence available | Remaining decision |
| --- | --- | --- |
| P0 · Product and navigation | The Command Center and Benchmark Explorer separate four credit domains from institution-level market data. Shared navigation, compact tables and keyboard previews are implemented. | Check the candidate build across five widths, keyboard navigation and screen readers. |
| P1 · Evidence and lineage | The registry covers 23 experiments. Four supporting analyses have their own [inventory](../reports/supporting-replays.json). [Source verification](source-integrity.md) checks recorded paths. | Investigate changes before accepting a new replay. Preserve earlier records and identify the generating revision. |
| P1 · Taiwan temporal evaluation | [Timing intake and replay](temporal-validation.md) support later account cohorts. Comparable finalized outcomes remain unavailable. | [Reconcile independent monthly counts](temporal-validation.md#before-opening-later-outcomes) before opening candidate results. |
| P1 · SBA robustness | The [snapshot audit](../reports/sba-snapshot-revisions.json) found six input changes and two target changes among 39,917 matched loans. [Period sensitivity](../reports/sba-temporal-sensitivity.json) uses published counts. | Seek records of field values at origination. Changed keys and unmatched loans limit the revision audit. |
| P2 · Review economics | The [SBA simulator](sba-intervention-2022.md) separates marginal from cumulative budgets. Selected scenarios can be reproduced. | Estimate realized benefits only with observed costs and credible evidence of intervention effects. |
| P2 · Model robustness | [Feature ablation](uci350-group-ablation.md), [training refits](uci350-refit-stability.md) and [subgroup stability](uci350-subgroup-stability.md) use Taiwan development evidence. | Prespecify subgroup denominators, missing outcomes and uncertainty before testing a later cohort. |

## Later-cohort eligibility

1. Obtain permitted-use terms and a data dictionary. Confirm the same existing-account population, units, six statement months and 19 inputs available at score time.
2. Confirm a comparable next-month payment label and its finalization date. Keep pending outcomes missing. Check stable account keys, overlap and repeated observations.
3. Freeze the candidate window, exclusions, model version, threshold and evaluation plan. Report label coverage by month before interpreting discrimination, calibration and review capture.
4. If the target or population differs materially, register an independent study. Taiwan market disclosures describe institutions. South German Credit uses an oversampled sample and stratified folds. [Auto studies](auto-confirmation.md) can share months and recurring loans. None supplies later Taiwanese customer labels.

## Release evidence

| Evidence | Establishes | Still required |
| --- | --- | --- |
| [Registry](../README.md#research-portfolio) | 6 Taiwan, 4 SBA, 1 South German and 12 auto experiments with study-specific comparison rules | Rebuild from original inputs for fresh replication. |
| [Research release script](../integration/check_research_release.sh) | Runs source, holdout, sensitivity, unit, API, supporting replay and browser checks in a prepared environment | Inspect the exit status and any skipped checks for the candidate revision. PostgreSQL requires a dedicated test DSN. |
| [CI workflow](../.github/workflows/checks.yml) | Defines the automated checks and PostgreSQL service | Confirm a successful run for the exact remote commit. |

For manual acceptance, inspect 1440, 1280, 1024, 768 and 390 px. Check navigation, visible keyboard focus, review selection, incomplete monthly outcomes and table overflow. Confirm the simulator clears stale results when inputs change. A local check cannot certify a remote release.

### Historical reviews

[Initial platform audit](research-platform-review.md) · [Batches 25–26](research-release-review.md)

## Methodology references

- UCI documents the Taiwanese credit card sample and monthly variables. [Dataset](https://archive.ics.uci.edu/dataset/350/default+of+credit+card+clients)
- The Federal Reserve's revised guidance describes conceptual soundness, outcomes analysis and ongoing monitoring. These concepts informed the questions above. [Model risk management](https://www.federalreserve.gov/frrs/guidance/supervisory-guidance-on-model-risk-management.htm)
- Fairlearn describes disaggregated evaluation and uncertainty for smaller groups. [Assessment](https://fairlearn.org/main/user_guide/assessment/)
- The UK Government Analysis Function describes accessible chart labels and alternatives to colour-only encodings. [Accessibility and colour](https://analysisfunction.civilservice.gov.uk/support/communicating-analysis/introduction-to-data-visualisation-e-learning/data-visualisation-e-learning-module-3-accessibility-and-colour-palettes/)
- Freddie Mac documents registration, usage terms and monthly loan performance data. [Dataset and user guide](https://www.freddiemac.com/research/datasets/sf-loanlevel-dataset)

## Measuring the research demo

Start the API with `make api`. In a second terminal run `.venv/bin/python benchmarks/serving.py` from the repository root. The client sends 30 sequential requests per endpoint after one warm-up. It measures wall time through reading the full HTTP response, excluding client-side JSON encoding and result validation. The 6,000-account workload repeats one synthetic account. Record the server configuration, CPU allocation and other load when comparing runs. These measurements describe warm sequential service on the measured machine. Concurrency, startup time and peak memory require separate measurements.

### Browser regression check

After `make setup`, install the optional test tools with `.venv/bin/python -m pip install -e '.[browser]'` and `.venv/bin/playwright install --with-deps --only-shell chromium`. Run `make browser-check` from the repository root. The suite starts its own loopback API on a free port, opens a fresh browser context per test and covers dark validation navigation, selected-account report downloads and incomplete monthly outcomes. CI runs it with the packaged pipeline before training. To use an existing compatible Chromium executable, set `AEGIS_CHROMIUM_PATH` to its absolute path.
