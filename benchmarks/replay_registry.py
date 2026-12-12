"""Rebuild a registry report in isolation. Never replace published reports."""
import argparse
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
JOBS = {
    "uci350-comparison": "comparison",
    "uci350-capacity": "capacity",
    "uci350-monitoring": "monitor",
    "uci350-forest-study": "forest_study",
    "uci350-catboost-study": "catboost_study",
    "sba7a-36m": "aegis_sba_batch",
    "sba-challengers": "sba_challengers",
}
TOL = 1e-12


def sha(content):
    return hashlib.sha256(content).hexdigest()


def compare(study, published, rebuilt):
    """Require matching keys, types, list order and values. Limit float tolerance to forest results."""
    differences = []

    def check(left, right, path):
        if type(left) is type(right):
            if isinstance(left, dict) and left.keys() == right.keys():
                for key in left:
                    check(left[key], right[key], path + "/" + key)
                return
            if isinstance(left, list) and len(left) == len(right):
                for i, (a, b) in enumerate(zip(left, right)):
                    check(a, b, path + "/" + str(i))
                return
            if isinstance(left, float) and not (math.isfinite(left) and math.isfinite(right)):
                raise ValueError("Non-finite number at " + path)
            if left == right:
                return
            if (study == "uci350-forest-study" and isinstance(left, float)
                    and path.startswith(("/metrics/", "/paired_log_loss/", "/paired_capture/"))
                    and abs(left - right) <= TOL):
                differences.append(dict(path=path, published=left, rebuilt=right))
                return
        raise ValueError(f"{study} differs at {path}")

    check(json.loads(published), json.loads(rebuilt), "")
    mode = "numeric" if differences else "bytes" if published == rebuilt else "json"
    return dict(comparison=mode, rebuilt_sha256=sha(rebuilt), differences=differences,
                absolute_tolerance=TOL if mode == "numeric" else 0)


def rebuild(study, work):
    job = JOBS[study]
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"), OMP_NUM_THREADS="2", OPENBLAS_NUM_THREADS="1")
    (work / "reports").mkdir()
    if study.startswith("sba"):
        source = json.loads((ROOT / "reports" / (study + ".json")).read_bytes())["source"]
        csv = ROOT / "data/raw/sba7a" / source.split("/")[-1]
        return subprocess.check_output([sys.executable, str(ROOT / "benchmarks" / (job + ".py")),
                                        "--csv", str(csv)], cwd=work, env=env)
    for name in ("data/raw/uci-350.zip", "data/processed/customer-splits.csv", "reports/uci350-split.json",
                 "reports/uci350-holdout.json", "reports/uci350-operating-point.json",
                 "reports/uci350-xgb-calibration.json"):
        (work / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(ROOT / name, work / name)
    (work / "artifacts").mkdir()
    shutil.copyfile(ROOT / "src/aegis/models/selected-xgboost-v1.joblib",
                    work / "artifacts/selected-xgboost-v1.joblib")
    subprocess.run([sys.executable, "-m", "aegis." + job], cwd=work, env=env, check=True)
    return (work / "reports" / (study + ".json")).read_bytes()


def evidence(study, rebuilt):
    path = "reports/" + study + ".json"
    published = (ROOT / path).read_bytes()
    report = json.loads(published)
    sba = study.startswith("sba")
    packages = ["numpy", "scipy", "scikit-learn"] + (["pandas"] if sba else ["xlrd", "xgboost-cpu" if
                sys.platform == "linux" and platform.machine() == "x86_64" else "xgboost"])
    if study == "uci350-catboost-study":
        packages.append("catboost")
    if sba:
        sources = ["benchmarks/aegis_sba_batch.py", "benchmarks/" + JOBS[study] + ".py"]
        contract = dict(dataset_sha256=report["sha256"], feature_contract=report["features"])
    else:
        modules = {"audit", "baseline", "split", "calibration", "comparison", JOBS[study]}
        if study != "uci350-comparison":
            modules.update(["segments", "capacity", "xgb_calibration", "holdout"])
        if study == "uci350-monitoring":
            modules.update(["api", "release_model"])
        sources = ["src/aegis/" + name + ".py" for name in sorted(modules)]
        if study != "uci350-comparison":
            sources.append("src/aegis/models/selected-xgboost-v1.joblib")
        split = json.loads((ROOT / "reports/uci350-split.json").read_bytes())
        contract = dict(feature_contract=split["candidate_inputs_at_september_close"],
                        source_archive_sha256=split["source_archive_sha256"],
                        manifest_sha256=split["manifest_sha256"])
        for key in ("booster_sha256", "policy_sha256"):
            if key in report:
                contract[key] = report[key]
    return dict(schema_version=1, research_id=study, evidence_type="verified replay of published JSON",
                replay_checkout_head=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
                replay_source_sha256={name: sha((ROOT / name).read_bytes()) for name in sources},
                report_path=path, report_sha256=sha(published), **contract, **compare(study, published, rebuilt),
                runtime={"python": platform.python_version(), **{name: version(name) for name in packages}},
                reproduction_command="python benchmarks/replay_registry.py " + study,
                limitation="Local working tree over the recorded Git base. Use the listed file digests for identity. "
                           "This replay checks reproducibility only. It supplies no new evaluation cohort.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=JOBS)
    parser.add_argument("--output", type=Path, help="Write a new evidence file only if the path is unused")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        record = evidence(args.study, rebuild(args.study, Path(tmp)))
    if args.output:
        with args.output.open("x") as out:
            json.dump(record, out, indent=2, allow_nan=False)
            out.write("\n")
    print(args.study, record["comparison"], record["rebuilt_sha256"])
