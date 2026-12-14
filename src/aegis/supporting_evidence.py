"""Record four supplemental replays. Serving checks files only and never executes a runner."""
import argparse
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import platform
import subprocess
import sys

INDEX = Path("reports/supporting-replays.json")
JOBS = {
    "uci350-group-ablation": ("group_ablation", {"comparison_sha256": "uci350-comparison"}),
    "uci350-refit-stability": ("refit_stability", {"comparison_sha256": "uci350-comparison"}),
    "uci350-subgroup-stability": ("subgroup_stability", {
        "refit_sha256": "uci350-refit-stability", "demographics_sha256": "uci350-demographics"}),
    "sba-intervention-2022": ("intervention", {
        "capacity_sha256": "sba-capacity-2022", "parent_report_sha256": "sba-holdout-2022"}),
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def evidence(study):
    runner, links = JOBS[study]
    path = Path(f"reports/{study}.json")
    report = json.loads(path.read_bytes())
    if report["research_id"] != study:
        raise ValueError("Research ID mismatch")
    parents = {}
    for key, name in links.items():
        p = f"reports/{name}.json"
        parents[p] = digest(p)
        if parents[p] != report[key]:
            raise ValueError(f"Parent mismatch: {name}")
    modules = {"supporting_evidence", runner}
    if study.startswith("uci"):
        modules.update("audit baseline calibration comparison group_ablation segments split xgb_calibration".split())
        if runner == "subgroup_stability":
            modules.update("refit_stability demographics holdout operating_point".split())
        split = json.loads(Path("reports/uci350-split.json").read_bytes())
        if (report["partition"] != "validation" or report["outcome_month"] != "2005-10"
                or any(report[k] != split[k] for k in ("manifest_sha256", "source_archive_sha256"))):
            raise ValueError("Unexpected validation cohort")
        sources = [report["source_archive_sha256"]]
    else:
        modules.add("review_cost")
        sources = json.loads(Path("reports/sba-capacity-2022.json").read_bytes())["source_hashes"]
    files = [f"src/aegis/{m}.py" for m in sorted(modules)]
    return dict(research_id=study, command=f".venv/bin/python -m aegis.{runner}",
                report_path=str(path), report_sha256=digest(path), parents=parents,
                dataset_sha256=sources, source_sha256={p: digest(p) for p in files})


def verify(record, current):
    return (record["comparison"] == "bytes" and record["rebuilt_sha256"] == current["report_sha256"]
            and all(record[k] == v for k, v in current.items()))


def status():
    try:
        inventory = json.loads(INDEX.read_bytes())
        records = inventory["records"]
        if inventory["schema_version"] != 1 or not isinstance(records, dict):
            raise ValueError("Unknown inventory")
    except (OSError, ValueError, TypeError, KeyError):
        records = {}
    results = {}
    for study in JOBS:
        try:
            current = evidence(study)
            ok = verify(records[study], current)
            if study == "uci350-subgroup-stability":
                ok = ok and results["uci350-refit-stability"]
            results[study] = ok
        except (OSError, ValueError, KeyError, TypeError):
            results[study] = False
    return results


def replay(check):
    records = {}
    for study, (runner, _) in JOBS.items():
        print(f"Rebuilding {study}", file=sys.stderr, flush=True)
        before = evidence(study)
        raw = subprocess.check_output([sys.executable, "-m", f"aegis.{runner}"])
        rebuilt = hashlib.sha256(raw).hexdigest()
        if before != evidence(study) or rebuilt != before["report_sha256"]:
            raise ValueError(f"Replay mismatch: {study}")
        records[study] = dict(**before, comparison="bytes", rebuilt_sha256=rebuilt)
    if check:
        if not all(status().values()) or json.loads(INDEX.read_bytes())["records"] != records:
            raise ValueError("Recorded lineage differs")
        print("Four supporting reports reproduced byte for byte.")
    else:
        env = {p: version(p) for p in ("numpy", "scikit-learn", "pydantic", "scipy", "xlrd")}
        import xgboost
        env.update(python=platform.python_version(), xgboost=xgboost.__version__, platform=platform.system(),
                   architecture=platform.machine())
        print(json.dumps(dict(schema_version=1, environment=env, records=records), indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    replay(parser.parse_args().check)
