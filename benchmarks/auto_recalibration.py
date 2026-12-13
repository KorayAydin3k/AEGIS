"""Retrospective Exeter recalibration of the original Bridgecrest logistic score."""
import argparse
import json
import platform
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from scipy.optimize import minimize
from scipy.special import expit
from threadpoolctl import threadpool_limits

import auto_exeter as ex
from auto_panel import ROOT, cohort, digest, evaluate, obtain, read_month
from auto_shift import weights

SOURCES = ROOT / "benchmarks/auto_recalibration_sources.json"
REPORT = ROOT / "reports/auto-recalibration.json"
DRAWS = 1000


def validate(files, first_score, training_cutoff):
    if [f["month"] for f in files] != [f"2026-0{i}" for i in range(2, 6)]:
        raise ValueError("Unexpected calibration months")
    if training_cutoff >= first_score:
        raise ValueError("Base model unavailable")
    for i, f in enumerate(files):
        end = date.fromisoformat(f["end"])
        filed = date.fromisoformat(f["filed"])
        if (end.isoformat()[:7] != f["month"] or (end + timedelta(days=1)).day != 1 or filed <= end
                or f["filed"] >= first_score or (i < 2 and f["filed"] >= files[i+2]["month"] + "-01")):
            raise ValueError("Calibration chronology")
        prefix = "https://www.sec.gov/Archives/edgar/data/2005087/" + f["accession"].replace("-", "")
        if any(f[k] != prefix + "/eart2024-1_exhibit10" + n for k, n in
               (("url", "2.xml"), ("notes_url", "3.xml"))):
            raise ValueError("Wrong trust or exhibit")


def load(folder, files, download):
    for f in files:
        notes = obtain(folder, dict(month=f["month"] + "-notes", url=f["notes_url"],
                                    sha256=f["notes_sha256"]), download)
        if b"small balance write-downs" not in notes.read_bytes():
            raise ValueError("Review disclosure convention")
        yield read_month(obtain(folder, f, download), date.fromisoformat(f["end"]))


def fit(z, y):
    if len(np.unique(y)) != 2 or not np.isfinite(z).all() or np.ptp(z) == 0:
        raise ValueError("Degenerate calibration sample")

    def objective(params):
        eta = params[0] + params[1]*z
        residual = expit(eta) - y
        return np.mean(np.logaddexp(0, eta) - y*eta), [residual.mean(), (residual*z).mean()]

    opt = minimize(objective, [0., 1.], jac=True, method="BFGS", tol=1e-9)
    if not opt.success or not np.isfinite(opt.x).all() or opt.x[1] <= 0:
        raise ValueError("No valid increasing fit")
    return opt.x.tolist()


def compare(y, raw, adjusted, seed):
    if (not np.array_equal(np.unique(raw, return_inverse=True)[1], np.unique(adjusted, return_inverse=True)[1])
            or not np.array_equal(weights(raw), weights(adjusted))):
        raise ValueError("Ranking, ties or review allocation changed")
    def losses(p):
        if not np.all((p > 0) & (p < 1)):
            raise ValueError("Invalid probability")
        return -np.where(y == 1, np.log(p), np.log1p(-p))
    changes = losses(adjusted) - losses(raw)
    rng = np.random.default_rng(seed)
    draws = [changes[rng.integers(len(y), size=len(y))].mean() for _ in range(DRAWS)]
    return dict(raw=evaluate(y, raw), adjusted=evaluate(y, adjusted),
                delta=round(float(changes.mean()), 8),
                interval=np.quantile(draws, [.025, .975]).round(8).tolist(), queue_verified=True)


@threadpool_limits.wrap(limits=1)
def build(training, data, download):
    baseline = json.loads(ex.REPORT.read_bytes())
    later = json.loads(ex.SOURCES.read_bytes())
    earlier = json.loads(SOURCES.read_bytes())
    cutoff = baseline["training"]["labels_filed_by"]
    ex.validate(later, ex.protocol(), cutoff)
    validate(earlier, later[0]["filed"], cutoff)
    if baseline["manifest_sha256"] != digest(ex.SOURCES):
        raise ValueError("Evaluation manifest changed")
    lr = ex.replay_models(training, download, json.loads(ex.prior.REPORT.read_bytes()))["logistic"]
    months = list(load(data, earlier, download))
    samples = [cohort(*months[i:i+3]) for i in range(2)]
    z = lr.decision_function(np.vstack([s[0] for s in samples]))
    y = np.concatenate([s[1] for s in samples])
    ids = samples[0][2] | samples[1][2]
    a, b = fit(z, y)
    calibration = dict(rows=len(y), events=int(y.sum()), assets=len(ids), intercept=a, slope=b,
                       labels_by=max(f["filed"] for f in earlier), training_by=cutoff,
                       outcomes=[f["month"] for f in earlier[2:]])
    months = list(load(data, later, download))
    rows = []
    for i in range(3):
        x, y, keys, audit = cohort(*months[i:i+3])
        ref = next(r for r in baseline["evaluations"] if r["group"] == "strict"
                   and r["outcome"] == later[i+2]["month"])
        metrics = compare(y, lr.predict_proba(x)[:, 1], expit(a + b*lr.decision_function(x)), 4200+i)
        if metrics["raw"] != ref["logistic"] or any(ref[k] != v for k, v in audit.items()):
            raise ValueError("Published logistic replay mismatch")
        rows.append(dict(outcome=ref["outcome"], scored_after=later[i]["filed"],
                         shared_assets=len(keys & ids), **audit, **metrics))
    return dict(research_id="auto-recalibration", pool=baseline["pool"], baseline_sha256=digest(ex.REPORT),
                manifest_sha256=digest(SOURCES), calibration=calibration, draws=DRAWS, evaluations=rows,
                runtime=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--training", type=Path, default=ROOT / "data/raw/auto-transfer/2006743")
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-exeter/2005087")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = build(args.training, args.data, args.download)
    if args.check:
        expected = json.loads(REPORT.read_bytes())
        if result.keys() != expected.keys() or any(result[k] != expected[k] for k in result if k != "runtime"):
            raise SystemExit("Recalibration replay mismatch")
    print(json.dumps(result, indent=2, allow_nan=False))
