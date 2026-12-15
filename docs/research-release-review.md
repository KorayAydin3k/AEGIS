# AEGIS | P0–P2 research release review

> Historical review. Counts and completion states describe this milestone. See the [current roadmap and release evidence](research-roadmap.md).

This review covers the local research workspace through batches 25 and 26. It updates the [initial capability audit](research-platform-review.md). The local working tree contained changes beyond the Git snapshot. The remote branch and ownership of individual changes were unverified.

## Capability audit before batches 25 and 26

| Area | Evidence inspected | Status and decision |
|---|---|---|
| Command Center and shell | index.html, workspace.js and overview.css | Implemented. Extend layout and navigation checks to all workspaces. |
| Taiwan portfolio | dashboard.js, FastAPI portfolio summary and frozen risk bands | Partial. An invalid replacement could overwrite the previous import before validation. Fix selection handling. |
| Explainability | Account report, signed margin contributions and waterfall | Implemented. Preserve backend calculations and download checks. |
| Validation and governance | Calibration bins, model card, demographic audits and interval views | Implemented. Preserve partition and missing-data checks. |
| Benchmark Explorer | research.js registry and four published lineage records | Partial. Eleven primary experiments have distinct scopes. Recorded replay evidence covers a subset. Verify every allowed report endpoint. |
| SBA research | Four experiments, snapshot matching, capacity and sensitivity | Implemented within retrospective limits. Availability at origination remains uncertain. |
| South German | Five-fold out-of-fold study and lineage | Implemented. Oversampling limits population interpretation. |
| Monitoring | PSI and monthly outcome imports | Implemented for supplied reports. Live ledger requires separate database verification. |
| Taiwan temporal validation | Timing manifest, repeated-account audit and cohort replay | Open. A comparable later account cohort with finalized labels is missing. |
| Market intelligence | Institution history and monthly coverage | Implemented separately from account scoring. |
| Scenarios | Base and stress losses and SBA review economics | Implemented with explicit assumptions. Intervention benefits remain unknown. |
| Robustness | Threshold resampling and repayment-code subgroups | Exploratory validation only. Keep the serving cutoff frozen. |
| Responsive and accessibility checks | Existing Chromium workflows, skip links and table navigation | Partial. Add browser error, navigation and layout checks. Formal accessibility conformance remains unverified. |

## Changes and integration

Batch 25 updates `src/aegis/web/dashboard.js`. A candidate portfolio must pass the existing summary API before replacing a valid import. Only the latest selection can activate an import. Syntax errors omit uploaded JSON excerpts. Successful imports reuse the API response. `integration/test_browser.py` exercises recovery, delayed reads and normal navigation with reduced motion. The smoke test checks browser errors, failed requests, duplicate IDs, active links, sidebar anchors and horizontal overflow on nine views at 390, 768, 1024, 1280 and 1440 pixels.

Batch 26 adds a catalog test in `integration/test_serving.py`. Every allowlisted research response must match its local JSON bytes. Unknown study IDs return 404. This checks delivery integrity. Separate tests check parent fingerprints and lineage. `integration/check_research_release.sh` combines dependency consistency, JavaScript syntax when Node is available, three deterministic report comparisons and the test suites. It does not stage files or publish a release.

Existing FastAPI routes, vanilla JavaScript modules, shared CSS tokens, model artifacts and experimental definitions are preserved. No dependencies or new research scores were added.

## Reproduction and release decision

From a prepared checkout with the model, UCI source archive, split, reports and Chromium available, run the following command.

```bash
bash integration/check_research_release.sh
```

The script verifies the locked Taiwan holdout, recomputes validation threshold stability and derives SBA temporal sensitivity from published counts. The latter does not refit the SBA models. Browser checks use the loopback API. The optional ledger tests require the ledger extra and a dedicated test database configured via `AEGIS_TEST_LEDGER_DSN`.

A passing local run covers this checkout only. Review pending changes and confirm CI on the exact candidate commit before tagging. Verify PostgreSQL separately if skipped. The project has no configured standalone lint or static type-check target. This check does not certify wheel installation, WCAG conformance or out-of-time performance.

Next priorities are independent later Taiwan outcomes, field-history evidence for SBA inputs, wider replay coverage and manual keyboard and screen-reader review.

## Local verification record

The local run passed 245 unit, serving and browser tests. Dependency checks, JavaScript syntax checks and all three report comparisons passed. The locked holdout reproduced 580 reviews and 414 captured events among 6,000 customers. The browser smoke test recorded no console errors or failed requests along the nine normal paths. PostgreSQL tests were skipped because no dedicated test DSN was configured. No release tag was created.
