"""Apply the locked Santander calibration to a separate trust."""
import argparse
import json
from pathlib import Path

from threadpoolctl import threadpool_limits

import auto_sponsor as sponsor
from auto_panel import ROOT, cohort, digest

PLAN = ROOT / "benchmarks/auto_confirmation_plan.json"
SOURCES = ROOT / "benchmarks/auto_confirmation_sources.json"
REPORT = ROOT / "reports/auto-confirmation.json"
LOCK = "aad54970e367e2e483fac467127d377364a9ab371d3a468072ce5f45c4890651"


def protocol():
    if digest(PLAN) != LOCK:
        raise ValueError("Confirmation plan changed")
    plan = json.loads(PLAN.read_bytes())
    for path, expected in plan["sha256"].items():
        if digest(ROOT / path) != expected:
            raise ValueError("Changed dependency " + path)
    prior = json.loads(sponsor.REPORT.read_bytes())
    if (plan["trust"] in prior["pools"] or plan["draws"] != sponsor.DRAWS
            or plan["calibration"] != prior["calibration"]["Santander"]):
        raise ValueError("Invalid holdout or calibration")
    return plan


def schedule(plan, hashes):
    files = plan["files"]
    if set(hashes) != {f["month"] for f in files}:
        raise ValueError("Incomplete exhibits")
    for i, outcome in enumerate(plan["outcomes"]):
        anchor, target = files[i], files[i + 2]
        if not (plan["calibration"]["labels_by"] < anchor["filed"] < outcome + "-01"
                and target["month"] == outcome and target["filed"] > target["end"]):
            raise ValueError("Invalid filing schedule")
    return [dict(f, sha256=hashes[f["month"]]) for f in files]


@threadpool_limits.wrap(limits=1)
def build(data, download):
    plan = protocol()
    files = schedule(plan, json.loads(SOURCES.read_bytes()))
    base, models = sponsor.transfer.external.fit_reference(data / "auto-transfer/2006743", download)
    if base["training"]["labels_filed_by"] >= files[0]["filed"]:
        raise ValueError("Late training labels")
    months = sponsor.load(data / "auto-confirmation" / plan["cik"], files, download)
    rows = []
    for i, seed in enumerate(plan["seeds"]):
        x, y, _, audit = cohort(*months[i:i+3])
        lr = models[0]
        result = sponsor.compare(y, lr.predict_proba(x)[:, 1],
                                 sponsor.adjust(lr.decision_function(x), plan["calibration"]), seed)
        rows.append(dict(anchor=files[i]["month"], scored_after=files[i]["filed"],
                         outcome=files[i+2]["month"], labels_filed=files[i+2]["filed"], **audit, **result))
    return dict(research_id="auto-confirmation", plan_sha256=LOCK, manifest_sha256=digest(SOURCES),
                trust=plan["trust"], calibration=plan["calibration"], draws=plan["draws"],
                evaluations=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = build(args.data, args.download)
    if args.check and result != json.loads(REPORT.read_bytes()):
        raise SystemExit("Confirmation replay mismatch")
    print(json.dumps(result, indent=2, allow_nan=False))
