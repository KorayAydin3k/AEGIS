#!/usr/bin/env bash
# Run from a prepared research checkout. Do not regenerate or stage published evidence.
set -euo pipefail
cd "$(dirname "$0")/.."
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=1
python=.venv/bin/python
"$python" -m pip check
"$python" -m aegis.source_integrity
if command -v node >/dev/null; then
  for file in src/aegis/web/*.js; do node --input-type=module --check < "$file"; done
else
  echo "Node unavailable. Skipping standalone JavaScript syntax checks."
fi
"$python" -m aegis.holdout --check
"$python" -m aegis.threshold_stability | cmp - reports/uci350-threshold-stability.json
"$python" benchmarks/sba_temporal_sensitivity.py | cmp - reports/sba-temporal-sensitivity.json
echo "Reproduced the locked holdout, threshold stability and SBA temporal sensitivity reports."
"$python" -m pytest -q tests integration/test_serving.py
"$python" -m aegis.supporting_evidence --check
make browser-check
if [[ -n "${AEGIS_TEST_LEDGER_DSN:-}" ]]; then
  "$python" -m pytest -q integration/test_ledger.py
else
  echo "Ledger tests skipped. No AEGIS_TEST_LEDGER_DSN configured."
fi
echo "Research checks completed. Review working tree differences before release."
git status --short --branch --untracked-files=no
