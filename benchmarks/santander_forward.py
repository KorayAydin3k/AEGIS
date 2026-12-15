"""Lock, score before the outcome month, then evaluate a later Santander window."""
import argparse
import hashlib
import json
import math
import re
from calendar import monthrange
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
from threadpoolctl import threadpool_limits

import auto_confirmation as prior
from auto_panel import ROOT, digest, read_month, cohort

PLAN = ROOT / "benchmarks/santander_forward.json"


def protocol():
    if digest(PLAN) != PLAN.with_suffix(".sha256").read_text().strip():
        raise ValueError("Forward protocol changed")
    plan = json.loads(PLAN.read_bytes())
    for name, sha in plan["dependencies"].items():
        if digest(ROOT / name) != sha:
            raise ValueError("Changed dependency " + name)
    original = prior.protocol()
    if (plan["calibration"] != original["calibration"] or plan["cik"] != original["cik"]
            or plan["trust"] != original["trust"] or plan["draws"] != original["draws"]):
        raise ValueError("Reference plan mismatch")
    return plan


def exhibit(folder, month, today):
    path = folder / (month + ".xml")
    info = json.loads(path.with_suffix(".json").read_bytes())
    end = date.fromisoformat(month + "-01")
    end = end.replace(day=monthrange(end.year, end.month)[1])
    if set(info) != {"filed", "cik", "accession", "sha256", "url"}:
        raise ValueError("Invalid exhibit metadata")
    filed = date.fromisoformat(info["filed"])
    accession = info["accession"]
    if (not end < filed <= today or info["filed"] != filed.isoformat()
            or info["cik"] != "2024522" or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", accession)):
        raise ValueError("Wrong trust or filing date")
    prefix = "https://www.sec.gov/Archives/edgar/data/"
    allowed = {prefix + cik + "/" + accession.replace("-", "") + "/sdart243ex102.xml"
               for cik in ("2024522", "1383094")}
    if info["url"] not in allowed or digest(path) != info["sha256"]:
        raise ValueError("Incorrect exhibit link or digest")
    rows = read_month(path, end)
    if digest(path) != info["sha256"]:
        raise ValueError("Exhibit changed")
    return info, rows


def check_time(window, filed, scored, today):
    if not (window["anchor"] < filed[:7] < window["outcome"]
            and date.fromisoformat(filed) <= scored <= today and scored.isoformat()[:7] == window["interim"]):
        raise ValueError("Outside the prespecified scoring window")


def predict(anchor, lr, calibration):
    keys = sorted(k for k, v in anchor.items() if v[0] is not None and v[0] > 0)
    if not keys:
        raise ValueError("No eligible assets")
    x = np.array([[anchor[k][1] or 0, int(anchor[k][1] is None), math.log1p(anchor[k][0])] for k in keys])
    raw = lr.predict_proba(x)[:, 1]
    adjusted = prior.sponsor.adjust(lr.decision_function(x), calibration)
    pairs = dict(zip(keys, zip(raw, adjusted, strict=True), strict=True))
    encoded = json.dumps(pairs, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()
    return pairs, hashlib.sha256(encoded).hexdigest()


def receipt(plan, window, folder, lr, scored, today):
    info, anchor = exhibit(folder, window["anchor"], today)
    check_time(window, info["filed"], scored, today)
    pairs, sha = predict(anchor, lr, plan["calibration"])
    return dict(plan_sha256=digest(PLAN), outcome=window["outcome"], scored_utc=scored.isoformat(),
                anchor=info, eligible=len(pairs), predictions_sha256=sha), anchor, pairs


def evaluate(plan, folder, lr, today):
    verified = []
    for w in plan["windows"]:
        saved = json.loads((folder / (w["outcome"] + ".receipt.json")).read_bytes())
        actual, anchor, pairs = receipt(plan, w, folder, lr, date.fromisoformat(saved["scored_utc"]), today)
        if actual != saved:
            raise ValueError("Score receipt mismatch")
        verified.append((w, actual, anchor, pairs))
    sources = {w["anchor"]: actual["anchor"] for w, actual, _, _ in verified}
    results = []
    for w, actual, anchor, pairs in verified:
        info, interim = exhibit(folder, w["interim"], today)
        source, target = exhibit(folder, w["outcome"], today)
        for month, metadata in ((w["interim"], info), (w["outcome"], source)):
            if sources.setdefault(month, metadata) != metadata:
                raise ValueError("Conflicting monthly exhibits")
        if len({v["accession"] for v in sources.values()}) != len(sources):
            raise ValueError("Repeated accession across months")
        _, y, ids, audit = cohort(anchor, interim, target)
        if len(np.unique(y)) != 2:
            raise ValueError("Incomplete comparison. Both outcome classes required")
        raw, adjusted = np.array([pairs[k] for k in sorted(ids)]).T
        comparison = prior.sponsor.compare(y, raw, adjusted, w["seed"])
        results.append(dict(receipt=actual, interim=info, target=source, **audit, **comparison))
    return dict(study=plan["study"], evaluations=results,
                lower_in_all_months=all(r["delta"] < 0 for r in results),
                limitation="Conditional on labeled assets. Local dates require independent timestamp review.")


@threadpool_limits.wrap(limits=1)
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["plan", "score", "evaluate"])
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw")
    args = parser.parse_args()
    plan = protocol()
    today = datetime.now(timezone.utc).date()
    if args.action == "plan":
        print(json.dumps(dict(plan_sha256=digest(PLAN), windows=plan["windows"]), indent=2))
        return
    windows = plan["windows"]
    current = next((w for w in windows if w["interim"] == today.isoformat()[:7]), None)
    if args.action == "score" and not current:
        raise ValueError("No scheduled scoring window this month")
    if args.action == "evaluate" and today.isoformat()[:7] <= windows[-1]["outcome"]:
        raise ValueError("Final outcome month has not closed")
    folder = args.data / "santander-forward"
    base, models = prior.sponsor.transfer.external.fit_reference(args.data / "auto-transfer/2006743", False)
    if max(base["training"]["labels_filed_by"], plan["calibration"]["labels_by"]) >= windows[0]["anchor"] + "-01":
        raise ValueError("Training cutoff violation")
    if args.action == "score":
        result, _, _ = receipt(plan, current, folder, models[0], today, today)
        with (folder / (current["outcome"] + ".receipt.json")).open("x") as file:
            file.write(json.dumps(result, indent=2) + "\n")
    else:
        result = evaluate(plan, folder, models[0], today)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, OSError, ValueError) as error:
        raise SystemExit(f"Forward study stopped: {error}") from error
