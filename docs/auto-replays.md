# Replaying the auto loan studies

The [inventory](../reports/recorded-auto-replays.json) records twelve comparisons of runner output with the exact published JSON bytes, including formatting and any embedded runtime metadata. Each runner also passed its own --check. The original reports are unchanged.

The first inventory was assembled from separate successful runs against cached SEC exhibits, using the same comparison and inventory functions as the [batch recorder](../benchmarks/record_auto_replays.py). The recorded source map covers the auto Python modules, source manifests and evaluation plans. It identifies content independently of the Git branch.

## Verify locally

Run from the repository root in the recorded environment. With the complete data/raw cache, run

```bash
.venv/bin/python benchmarks/record_auto_replays.py --check
```

For missing exhibits, set SEC_USER_AGENT to your organization and contact email and add --download. Downloads can require several gigabytes. Each runner checks its source hashes. Access failures or changed exhibits stop the run. Keep the raw filings out of Git.

To inspect a fresh candidate, redirect standard output to a separate temporary file. The recorder refuses to produce a complete inventory after any mismatch. Never redirect to the published inventory.

## What the dashboard checks

Open Benchmark Explorer and expand Recorded replay coverage. The browser hashes the served report, compares both recorded digests, and checks the associated runner and available manifest or plan metadata. The project tests separately compare the source map with the checkout. A dashboard recheck does not train models or download filings.

The comparison establishes reproducibility in the recorded environment. It cannot establish future performance, independent borrowers across trusts or consistent charge-off reporting across sponsors. The other eleven studies retain their own comparison rules.
