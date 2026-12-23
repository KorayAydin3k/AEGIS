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
GENERATOR = "benchmarks/sba_holdout_2022.py"
SOURCES = (GENERATOR, "benchmarks/sba_challengers.py", "benchmarks/aegis_sba_batch.py",
           "benchmarks/record_sba_2022.py")


def fingerprints(sources):
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in sources}


def record_replay(study, report, generator, sources, cohort, command):
    code = fingerprints(sources)
    reference = (ROOT / report).read_bytes()
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    output = subprocess.check_output([sys.executable, generator], cwd=ROOT,
                                     env={**os.environ, "OMP_NUM_THREADS": "2", "OPENBLAS_NUM_THREADS": "1"})
    result = json.loads(output)
    if result != json.loads(reference):
        raise SystemExit("Replay differs from the published report. Manifest was not updated.")
    if fingerprints(sources) != code or (ROOT / report).read_bytes() != reference:
        raise SystemExit("Inputs changed during replay. Run again.")
    manifest = {
        "schema_version": 1, "research_id": study,
        "evidence_type": "verified replay of published JSON",
        "replay_checkout_head": revision, "replay_source_sha256": code,
        "runtime": {"python": platform.python_version(),
                    **{p: version(p) for p in ("numpy", "pandas", "scikit-learn", "scipy")}},
        "target": "Recorded charge-off within 36 months of first disbursement",
        "training_cutoff": "Outcome windows closed before 2022-01-01",
        "evaluation_cohort": cohort,
        "feature_contract": ["log_approval", "sector", "ProcessingMethod", "ProjectState"],
        "dataset_sha256_in_generator_order": result["source_hashes"],
        "report_path": report.as_posix(), "report_sha256": hashlib.sha256(reference).hexdigest(),
        "reproduction_command": command,
        "limitation": "Retrospective snapshots cannot establish historical field availability."
    }
    if "calibration_year" in result:
        manifest["calibration"] = {key: result[key] for key in
                                   ("method", "calibration_year", "calibration_loans", "log_odds_offset")}
    dest = (ROOT / report).with_suffix(".lineage.json")
    with NamedTemporaryFile(dir=dest.parent, delete=False) as f:
        temp = Path(f.name)
    try:
        temp.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
        temp.replace(dest)
    finally:
        temp.unlink(missing_ok=True)
    print(f"Verified {report} and wrote {dest.name}")


if __name__ == "__main__":
    record_replay("sba-holdout-2022", REPORT, GENERATOR, SOURCES,
                  "First disbursement in calendar year 2022", "python benchmarks/record_sba_2022.py")
