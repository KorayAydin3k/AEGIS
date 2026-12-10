"""Run from the repository root with the SBA benchmark environment."""
import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from shutil import copyfileobj

import numpy as np
import pandas as pd

from sba_challengers import models, sba

NEW_URL = sba.URL.replace("FY2010_FY2019", "FY2020_Present")
NEW_SHA = "b56194df6da2c22c318fcfc9f8f087152bc54e2be391c4cc70316514c37ef8e6"


def new_snapshot(path):
    if not path.exists():
        with NamedTemporaryFile(dir=path.parent, delete=False) as dest:
            tmp = Path(dest.name)
        try:
            with urlopen(NEW_URL, timeout=120) as src, tmp.open("wb") as out:
                copyfileobj(src, out)
            check(tmp)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
    check(path)


def check(path):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != NEW_SHA:
            raise ValueError("Unexpected FY2020+ file checksum")


def paired_interval(y, scores, tie):
    # Resample loans jointly, rebuilding both top-decile queues on every draw.
    rng = np.random.default_rng(2022)
    n = len(y)
    slots = (n + 9) // 10
    orders = [np.lexsort((tie, -p)) for p in scores.values()]
    deltas = []
    for _ in range(1000):
        w = np.bincount(rng.integers(n, size=n), minlength=n)
        caught = []
        for order in orders:
            before = np.cumsum(w[order]) - w[order]
            used = np.minimum(w[order], np.maximum(slots - before, 0))
            caught.append(int(used @ y[order]))
        deltas.append(caught[1] - caught[0])
    return np.percentile(deltas, [2.5, 97.5]).tolist()


def main():
    folder = Path("data/raw/sba7a")
    old = folder / sba.URL.rsplit("/", 1)[1]
    new = folder / NEW_URL.rsplit("/", 1)[1]
    sba.download(old)
    new_snapshot(new)
    data = pd.concat([sba.prepare(p)[0] for p in (old, new)], ignore_index=True)
    train = data[data.end < pd.Timestamp("2022-01-01")]
    test = data[data.FirstDisbursementDate.dt.year == 2022]
    scores = {}
    fixed = dict(models())
    for name in ("logistic_without_term", "hist_boost_without_term"):
        model = fixed[name].fit(train, train.target)
        scores[name] = model.predict_proba(test)[:, 1]
    y = test.target.to_numpy()
    tie = np.random.default_rng(42).permutation(len(y))
    result = dict(train=len(train), source_hashes=[sba.SHA, NEW_SHA], periods={})
    quarters = test.FirstDisbursementDate.dt.quarter.to_numpy()
    for period in range(5):
        keep = quarters > 0 if period == 0 else quarters == period
        metrics = {k: sba.evaluate(y[keep], p[keep], tie[keep]) for k, p in scores.items()}
        result["periods"]["year" if period == 0 else f"Q{period}"] = dict(
            loans=int(keep.sum()), events=int(y[keep].sum()), models=metrics)
    result["annual_extra_caught_paired_loan_bootstrap_95"] = paired_interval(y, scores, tie)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
