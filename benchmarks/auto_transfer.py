"""Fixed, filing-aware comparisons for three Bridgecrest auto trusts."""
import argparse
import json
import math
import platform
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import sklearn
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from auto_panel import ROOT, cohort, digest, evaluate, obtain, read_month

MANIFEST = ROOT / "benchmarks/auto_transfer_sources.json"
REPORT = ROOT / "reports/auto-transfer.json"
TRUSTS = {"2024-1": "2006743", "2024-3": "2029465", "2025-1": "2050168"}
DRAWS = 1000
SEED = 36
TREE = dict(max_iter=100, learning_rate=0.05, max_leaf_nodes=7,
            min_samples_leaf=100, l2_regularization=2.0, early_stopping=False, random_state=SEED)


def validate_calendar(pool, files):
    expected = range(1 if pool == "2024-1" else 6, 11)
    if [f["month"] for f in files] != [f"2026-{i:02}" for i in expected]:
        raise ValueError("Incomplete or overlapping months")
    for f in files:
        end = date.fromisoformat(f["end"])
        filing = date.fromisoformat(f["filed"])
        next_day = end + timedelta(days=1)
        if (end.isoformat()[:7] != f["month"] or next_day.day != 1 or filing < next_day
                or filing.replace(day=1) != next_day):
            raise ValueError("Unexpected publication lag")
        if f["url"] != f"https://www.sec.gov/Archives/edgar/data/{TRUSTS[pool]}/{f['accession'].replace('-', '')}/exh_102.xml":
            raise ValueError("Wrong trust or accession")


def ranked(y, scores):
    # All accounts at each distinct score share the marginal review probability.
    _, inverse = np.unique(-scores, return_inverse=True)
    slots = math.ceil(len(y) / 10)

    def caught(weights):
        counts = np.bincount(inverse, weights=weights)
        hits = np.bincount(inverse, weights=weights * y)
        n = np.cumsum(counts)
        j = np.searchsorted(n, slots)
        return hits[:j].sum() + hits[j] * (slots - n[j] + counts[j]) / counts[j]

    return caught


def paired_interval(y, left, right, seed):
    a, b = ranked(y, left), ranked(y, right)
    rng = np.random.default_rng(seed)
    changes = []
    for _ in range(DRAWS):
        weights = np.bincount(rng.integers(len(y), size=len(y)), minlength=len(y))
        changes.append(b(weights) - a(weights))
    return np.quantile(changes, [.025, .975]).round(4).tolist()


@threadpool_limits.wrap(limits=1)
def run(folder, download):
    files = json.loads(MANIFEST.read_bytes())
    for pool in TRUSTS:
        validate_calendar(pool, files[pool])
    latest = files["2024-1"][4]["filed"]
    if any(latest >= files[k][-5]["filed"] for k in TRUSTS):
        raise ValueError("Training outcomes were not yet public")
    results, counts = [], {}
    for pool, cik in TRUSTS.items():
        months = {}
        for source in files[pool]:
            path = obtain(folder / cik, source, download)
            months[int(source["month"][-2:])] = read_month(path, date.fromisoformat(source["end"]))
        counts[pool] = [len(m) for m in months.values()]

        def sample(i):
            return cohort(months[i], months[i+1], months[i+2])

        if pool == "2024-1":
            training = [sample(i) for i in (1, 2, 3)]
            ids = set.union(*(r[2] for r in training))
            x = np.vstack([r[0] for r in training])
            y = np.concatenate([r[1] for r in training])
            train = dict(pool=pool, rows=len(y), events=int(y.sum()), distinct_assets=len(ids),
                         labels_filed_by=latest, cohorts=[r[3] for r in training])
            lr = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000)).fit(x, y)
            gb = HistGradientBoostingClassifier(**TREE).fit(x, y)
        for i in (6, 7, 8):
            inputs, target, assets, audit = sample(i)
            left, right = [m.predict_proba(inputs)[:, 1] for m in (lr, gb)]
            a, b = evaluate(target, left), evaluate(target, right)
            offset = i - 6
            anchor, _, outcome = files[pool][-5:][offset:offset+3]
            results.append(dict(pool=pool, anchor=anchor["month"], scored_after=anchor["filed"],
                                outcome=outcome["month"], labels_filed=outcome["filed"],
                                same_trust_training_assets=len(assets & ids) if pool == train["pool"] else None,
                                **audit, logistic=a, boosting=b,
                                expected_caught_delta=round(b["expected_caught"] - a["expected_caught"], 4),
                                interval=paired_interval(target, left, right, SEED + len(results))))
    return dict(research_id="auto-transfer", manifest_sha256=digest(MANIFEST), training=train,
                rows_by_trust=counts, features=["delinquency_zero_filled", "missing_indicator", "log1p_end_balance"],
                boosting=TREE, draws=DRAWS, evaluations=results,
                runtime=dict(python=platform.python_version(), numpy=np.__version__, sklearn=sklearn.__version__))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/auto-transfer")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = run(args.data, args.download)
    if args.check:
        expected = json.loads(REPORT.read_bytes())
        for key in result.keys() - {"runtime"}:
            if result[key] != expected[key]:
                raise SystemExit("Rebuild differs in " + key)
    print(json.dumps(result, indent=2, allow_nan=False))
