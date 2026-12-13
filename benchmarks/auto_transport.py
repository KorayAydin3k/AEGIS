"""Apply one fixed Exeter calibration across published auto trust queues."""
import argparse
import json
import platform
from datetime import date
from pathlib import Path
from urllib.error import URLError

import numpy as np
import sklearn
from scipy.special import expit
from threadpoolctl import threadpool_limits

import auto_external as external
import auto_frozen as frozen
import auto_holdout as holdout
import auto_recalibration as calibration
import auto_transfer as base
from auto_panel import ROOT, cohort, digest, obtain, read_month

REPORT = ROOT / "reports/auto-transport.json"
POOLS = {
    "Santander Drive 2024-1": ("auto-external", "2004812"),
    "Santander Drive 2024-2": ("auto-holdout", "2018245"),
    **{"Bridgecrest " + k: ("auto-transfer", v) for k, v in base.TRUSTS.items()},
}


def exhibit(folder, f, download):
    try:
        return obtain(folder, f, download)
    except URLError:
        if not download or f["accession"] != "0001104659-26-097645":
            raise
        # The corresponding 10-D includes the identical EX-102. Keep the ABS-EE digest.
        alternate = f["url"].replace("/000110465926097645/", "/000110465926097644/")
        return obtain(folder, dict(f, url=alternate), download)


def reference(pool, cutoff):
    key, cik = POOLS[pool]
    folder = Path(key) / cik
    report = ROOT / "reports" / (key + ".json")
    manifest = ROOT / "benchmarks" / (key.replace("-", "_") + "_sources.json")
    d = json.loads(report.read_bytes())
    if d["manifest_sha256"] != digest(manifest):
        raise ValueError("Manifest mismatch")
    files = json.loads(manifest.read_bytes())
    if key == "auto-transfer":
        trust = pool.split()[-1]
        files = files[trust]
        base.validate_calendar(trust, files)
        files = files[-5:]
        rows = [r for r in d["evaluations"] if r["pool"] == trust]
    elif key == "auto-external":
        external.validate(files, cutoff)
        rows = d["evaluations"]
    else:
        holdout.validate(files, holdout.protocol(), cutoff)
        rows = [r for r in d["evaluations"] if r["group"] == "strict"]
    if len(rows) != 3 or any(f["filed"] <= cutoff for f in files):
        raise ValueError("Invalid evaluation schedule")
    return folder, files, rows, digest(report)


def compare(x, y, audit, model, c, ref, seed):
    scores = model.predict_proba(x)[:, 1]
    adjusted = expit(c["intercept"] + c["slope"] * model.decision_function(x))
    result = calibration.compare(y, scores, adjusted, seed)
    if result["raw"] != ref["logistic"] or any(ref[k] != v for k, v in audit.items()):
        raise ValueError("Original queue replay mismatch")
    return dict(outcome=ref["outcome"], scored_after=ref["scored_after"],
                labels_filed=ref["labels_filed"], **audit, **result)


@threadpool_limits.wrap(limits=1)
def build(data, download):
    c = frozen.protocol()["calibration"]
    cutoff = max(c["labels_by"], c["training_by"])
    records = {}
    for i, pool in enumerate(POOLS):
        folder, files, refs, sha = reference(pool, cutoff)
        for j, ref in enumerate(refs):
            if (ref["scored_after"] != files[j]["filed"] or ref["outcome"] != files[j+2]["month"]
                    or ref["labels_filed"] != files[j+2]["filed"]):
                raise ValueError("Filing dates changed")
        records[pool] = dict(source=folder.parts[0], sha256=sha, evaluations=[])

    def observe(group, month, x, y, models):
        if group != "reference":
            return
        name = "Bridgecrest 2024-1"
        refs = reference(name, cutoff)[2]
        j = next(i for i, r in enumerate(refs) if r["outcome"] == month)
        audit = dict(labeled=len(y), events=int(y.sum()), unknown=refs[j]["unknown"],
                     positive_balance=refs[j]["positive_balance"])
        row = compare(x, y, audit, models[0], c, refs[j], 4400 + 3*list(POOLS).index(name) + j)
        records[name]["evaluations"].append(row)

    _, models = external.fit_reference(data / "auto-transfer/2006743", download, observe)
    for i, pool in enumerate(POOLS):
        if pool == "Bridgecrest 2024-1":
            continue
        folder, files, refs, _ = reference(pool, cutoff)
        months = [read_month(exhibit(data / folder, f, download), date.fromisoformat(f["end"])) for f in files]
        for j, ref in enumerate(refs):
            x, y, _, audit = cohort(*months[j:j+3])
            records[pool]["evaluations"].append(compare(x, y, audit, models[0], c, ref, 4400 + 3*i + j))
    return dict(research_id="auto-transport", calibration=c, calibration_sha256=digest(calibration.REPORT),
                pools=records, draws=calibration.DRAWS,
                runtime=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = build(args.data, args.download)
    if args.check:
        expected = json.loads(REPORT.read_bytes())
        if result.keys() != expected.keys() or any(result[k] != expected[k] for k in result if k != "runtime"):
            raise SystemExit("Transfer replay mismatch")
    print(json.dumps(result, indent=2, allow_nan=False))
