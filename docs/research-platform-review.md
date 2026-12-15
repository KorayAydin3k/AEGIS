# AEGIS research platform engineering review

> Historical review. Counts and completion states describe this milestone. See the [current roadmap and release evidence](research-roadmap.md).

## Initial capability audit

Inspected the main working tree at eeab73a, including changes outside the committed snapshot. Existing frontend and report files determined the implementation scope. Authorship of individual uncommitted changes was unavailable.

| Capability | Initial implementation | Initial status | Action taken |
|---|---|---|---|
| Overview | Taiwan portfolio and SBA 2022 panel | Partial | Added the Research Command Center and domain navigation |
| Application shell | Navy and gold rail, server-served HTML, responsive CSS | Complete | Extended existing navigation |
| Taiwan scoring | Historical portfolio, synthetic example, JSON import, fixed risk bands | Complete | Preserved workflow and added links to research evidence |
| SBA | Four JSON reports, one dashboard comparison | Partial | Added four experiment panels |
| South German | Reproduction script and JSON | Partial | Added pooled out-of-fold evidence panel |
| Benchmark Explorer | Separate files and README descriptions | Missing | Added study navigation and report-driven comparisons |
| Explainability | Backend contributions, top five visible, downloadable HTML | Partial | Exposed signed contributions, frozen threshold and margins |
| Validation | Separate validation page and locked-test report | Complete | Linked distinct evaluation partitions |
| Governance | Model card and demographic group audit | Complete | Preserved controls and independent error states |
| Monitoring | PSI and monthly outcome import | Complete | Exposed PSI scope in Explorer |
| Market | Month selector, coverage, sorting and provenance | Partial | Added institution history across accepted months |
| Scenarios | CLI base and stress calculations with explicit assumptions | Partial | Retained CLI. A dashboard requires a separate assumption-entry and validation workflow |
| Responsive layout | Existing desktop rail and narrow layout | Partial | Added wrapping study navigation, responsive domain cards and scrollable tables |
| Evidence registry | Versioned JSON and README commands | Partial | Added study-level evidence disclosures and reproduction commands |

## Implementation and integration

The FastAPI router in `src/aegis/dashboard.py` serves the Explorer and an allowlist of versioned reports. The existing 2022 endpoint supplies both views. Existing model artifacts, report generators, data splits and scoring logic remain the source of analytical results.

The entry points are `src/aegis/web/index.html` and `src/aegis/web/benchmarks.html`. Shared table, field and disclosure functions in `src/aegis/web/research.js` present eleven report panels across three studies. Each report loads independently. Dataset-level context precedes individual experiments. Unavailable results have an explicit state. The registry exposes report IDs, file paths, commands, source hashes and available split, model and policy identifiers. Configuration granularity varies across the original reports.

The shell extends existing design tokens through `src/aegis/web/research.css`. The hierarchy runs from research domain to experimental design, results and inspectable evidence. Native links support direct navigation and browser history. Semantic table headers, captions and native disclosure controls support keyboard navigation. No frontend package manager, charting framework or external font was introduced.

The account panel in `src/aegis/web/dashboard.js` consumes the existing explanation endpoint. The market history reader in `src/aegis/taiwan_cards.py` uses the same accepted rows and duplicate-key rules as the monthly view. The history interface in `src/aegis/web/market.html` and `market.js` matches institution type and name, omits unavailable months and retains TWD million for balances.

## Evidence checks

Taiwan uses a stratified holdout from the October 2005 cohort. A validation-derived threshold yielded 580 reviewed customers and 414 captured events in the locked test. South German has five stratified folds and an oversampled bad-credit class. Its pooled top 100 captured 67 cases against a random expectation of 30.

SBA comparisons preserve each study's input contract and review budget. The 2017–2018 feature comparison yielded 195 additional captures. The exploratory four-input comparison yielded 32. The separately selected 2022 annual queue yielded 27, with a paired 95% interval from 2 to 56. Quarterly queues are formed independently. In 2023 the adjustment lowered mean predicted risk to 1.60% while the observed rate was 3.07%. Log loss increased and capture was unchanged.

## Verification and limits

Used the actual FastAPI app and Chromium on loopback. Browser coverage includes navigation, account report downloads, monthly import and incomplete matching, market selection and failure recovery, demographic controls, Explorer report equality with local JSON artifacts, and institution history. Layout checks cover 390, 768, 1024, 1280 and 1440 pixels. See `integration/test_research_workspace.py` for the new regression cases. This is functional and responsive testing. Full WCAG conformance, a live PostgreSQL ledger session and remote Codespaces deployment were outside the verified results.

## Next engineering priorities

1. Version the experiment manifest alongside each generator, including source revision, input availability and missing uncertainty metadata. The frontend registry currently joins report fields with curated study descriptions.
2. Audit SBA snapshot revisions across vintages before interpreting additional temporal results. Seek a compatible account-level Taiwan cohort with forward outcomes for later-period validation.
3. Extend the scenario CLI to an assumption-entry workspace after specifying currency, horizon and input provenance. Extend market history with coverage-aware visualizations.
4. Add automated accessibility checks and direct browser coverage for malformed portfolio JSON and keyboard-only workflows.

The combined unit, serving and browser run passed 170 tests. The release check verified the published holdout SHA-256. The matched stress example also completed. Benchmarks used published artifacts for this interface review. No new model fit or later-period Taiwan evaluation was performed.
