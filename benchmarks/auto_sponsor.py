"""Compare fixed sponsor adjustments with raw and Exeter probabilities."""
import argparse
import json
import platform
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from scipy.special import expit
from threadpoolctl import threadpool_limits

import auto_transport as transfer
from auto_panel import ROOT, cohort, digest, read_month
from auto_recalibration import compare, fit, DRAWS

SOURCES = ROOT / "benchmarks/auto_sponsor_sources.json"
REPORT = ROOT / "reports/auto-sponsor.json"
DONORS = {"Santander": "Santander Drive 2024-1", "Bridgecrest": "Bridgecrest 2024-3"}
EXHIBITS = {"2004812": "sdart241ex102.xml", "2029465": "exh_102.xml"}


def validate(cik, files, first_score):
    if cik not in EXHIBITS or [f["month"] for f in files] != [f"2026-0{i}" for i in range(2, 6)]:
        raise ValueError("Unexpected calibration pool or window")
    for i, f in enumerate(files):
        end = date.fromisoformat(f["end"])
        filed = date.fromisoformat(f["filed"])
        if (end.isoformat()[:7] != f["month"] or (end + timedelta(days=1)).day != 1
                or filed <= end or f["filed"] >= first_score
                or (i < 2 and f["filed"] >= files[i+2]["month"] + "-01")):
            raise ValueError("Invalid chronology")
        prefix = f"https://www.sec.gov/Archives/edgar/data/{cik}/" + f["accession"].replace("-", "")
        if f["url"] != prefix + "/" + EXHIBITS[cik]:
            raise ValueError("Wrong calibration exhibit")


def load(folder, files, download):
    return [read_month(transfer.exhibit(folder, f, download), date.fromisoformat(f["end"])) for f in files]


def adjust(margin, c):
    return expit(c["intercept"] + c["slope"] * margin)


def evaluate(x, y, audit, ref, lr, local, exeter, seed):
    margin = lr.decision_function(x)
    calibrated = adjust(margin, local)
    raw = compare(y, lr.predict_proba(x)[:, 1], calibrated, seed)
    other = compare(y, adjust(margin, exeter), calibrated, seed)
    if (raw["raw"] != ref["raw"] or other["raw"] != ref["adjusted"]
            or any(ref[k] != audit[k] for k in ("labeled", "unknown", "events", "positive_balance"))):
        raise ValueError("Published evaluation changed")
    return dict(outcome=ref["outcome"], scored_after=ref["scored_after"], labeled=len(y),
                events=int(y.sum()), unknown=audit["unknown"], raw=raw["raw"], exeter=other["raw"],
                local=raw["adjusted"], queue_verified=raw["queue_verified"] and other["queue_verified"],
                vs_raw=dict(delta=raw["delta"], interval=raw["interval"]),
                vs_exeter=dict(delta=other["delta"], interval=other["interval"]))


@threadpool_limits.wrap(limits=1)
def build(data, download):
    exeter = transfer.frozen.protocol()["calibration"]
    published = json.loads(transfer.REPORT.read_bytes())
    if published["calibration"] != exeter:
        raise ValueError("Exeter coefficients changed")
    sources = json.loads(SOURCES.read_bytes())
    first = min(r["scored_after"] for d in published["pools"].values() for r in d["evaluations"])
    for cik in EXHIBITS:
        validate(cik, sources[cik], first)
    later = {}

    def observe(group, month, x, y, models):
        if group == "reference":
            later[month] = (x, y)

    _, models = transfer.external.fit_reference(data / "auto-transfer/2006743", download, observe)
    lr = models[0]
    fits, records, ids = {}, {}, {}
    for sponsor, donor in DONORS.items():
        cik = transfer.POOLS[donor][1]
        files = sources[cik]
        months = load(data / "auto-sponsor" / cik, files, download)
        samples = [cohort(*months[i:i+3]) for i in range(2)]
        z = lr.decision_function(np.vstack([s[0] for s in samples]))
        y = np.concatenate([s[1] for s in samples])
        ids[sponsor] = samples[0][2] | samples[1][2]
        a, b = fit(z, y)
        fits[sponsor] = dict(donor=donor, rows=len(y), events=int(y.sum()), assets=len(ids[sponsor]),
                             intercept=a, slope=b, labels_by=max(f["filed"] for f in files))
    for i, pool in enumerate(transfer.POOLS):
        sponsor = pool.split()[0]
        c = fits[sponsor]
        folder, files, refs, sha = transfer.reference(pool, max(c["labels_by"], exeter["labels_by"]))
        baseline = published["pools"][pool]
        if baseline["sha256"] != sha:
            raise ValueError("Reference report changed")
        training = pool == "Bridgecrest 2024-1"
        if not training:
            months = load(data / folder, files, download)
        rows = []
        for j, ref in enumerate(baseline["evaluations"]):
            if ref["scored_after"] != files[j]["filed"] or ref["outcome"] != files[j+2]["month"]:
                raise ValueError("Filing mismatch")
            if training:
                x, y = later[ref["outcome"]]
                audit = refs[j]
            else:
                x, y, keys, audit = cohort(*months[j:j+3])
            row = evaluate(x, y, audit, ref, lr, c, exeter, 4500 + 3*i + j)
            row["shared_assets"] = len(keys & ids[sponsor]) if pool == c["donor"] else None
            rows.append(row)
        records[pool] = dict(sponsor=sponsor, evaluations=rows)
    return dict(research_id="auto-sponsor", baseline_sha256=digest(transfer.REPORT),
                manifest_sha256=digest(SOURCES), calibration=fits, pools=records, draws=DRAWS,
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
            raise SystemExit("Sponsor replay mismatch")
    print(json.dumps(result, indent=2, allow_nan=False))
