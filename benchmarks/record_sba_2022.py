"""Replay the SBA 2022 experiment and attest equality with its published JSON."""
import hashlib
import json
import os
from importlib.metadata import version
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parents[1]
REPORT = Path("reports/sba-holdout-2022.json")
MANIFEST = Path("reports/sba-holdout-2022.lineage.json")
GENERATOR = "benchmarks/sba_holdout_2022.py"
SOURCES = (GENERATOR, "benchmarks/sba_challengers.py", "benchmarks/aegis_sba_batch.py",
           "benchmarks/record_sba_2022.py")


def fingerprints():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in SOURCES}


def main():
    code = fingerprints()
    reference = (ROOT / REPORT).read_bytes()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    output = subprocess.check_output([sys.executable, GENERATOR], cwd=ROOT,
                                     env={**os.environ, "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "1"})
    result = json.loads(output)
    if result != json.loads(reference):
        raise SystemExit("Replay differs from the published report. Manifest was not updated.")
    if fingerprints() != code or (ROOT / REPORT).read_bytes() != reference:
        raise SystemExit("Inputs changed during replay. Run again.")
    manifest = {
        "schema_version": 1, "research_id": "sba-holdout-2022",
        "evidence_type": "verified replay of published JSON",
        "replay_checkout_head": revision, "replay_source_sha256": code,
        "runtime": {"python": platform.python_version(),
                    **{p: version(p) for p in ("numpy", "pandas", "scikit-learn", "scipy")}},
        "target": "Recorded charge-off within 36 months of first disbursement",
        "training_cutoff": "Outcome windows closed before 2022-01-01",
        "evaluation_cohort": "First disbursement in calendar year 2022",
        "feature_contract": ["log_approval", "sector", "ProcessingMethod", "ProjectState"],
        "dataset_sha256_in_generator_order": result["source_hashes"],
        "report_path": str(REPORT), "report_sha256": hashlib.sha256(reference).hexdigest(),
        "reproduction_command": "python benchmarks/record_sba_2022.py",
        "limitation": "Retrospective snapshots cannot establish historical field availability."
    }
    dest = ROOT / MANIFEST
    with NamedTemporaryFile(dir=dest.parent, delete=False) as f:
        temp = Path(f.name)
    try:
        temp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)
    print(f"Verified {REPORT} and wrote {MANIFEST}")


if __name__ == "__main__":
    main()
