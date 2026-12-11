"""Explore equal annual review budgets in the previously evaluated SBA 2022 cohort."""
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from sba_holdout_2022 import NEW_SHA, NEW_URL, models, new_snapshot, sba


def paired_intervals(y, orders, slots, draws=1000, seed=2022):
    """Reuse each paired loan draw across budgets, with fixed fitted models."""
    rng = np.random.default_rng(seed)
    differences = []
    for _ in range(draws):
        weights = np.bincount(rng.integers(len(y), size=len(y)), minlength=len(y))
        captures = []
        for order in orders:
            ranked = weights[order]
            before = ranked.cumsum() - ranked
            captures.append([int(np.minimum(ranked, np.maximum(k - before, 0)) @ y[order])
                             for k in slots])
        differences.append(np.subtract(captures[1], captures[0]))
    return np.percentile(differences, [2.5, 97.5], axis=0).T.tolist()


def main():
    folder = Path("data/raw/sba7a")
    old, new = [folder / url.rsplit("/", 1)[1] for url in (sba.URL, NEW_URL)]
    sba.download(old)
    new_snapshot(new)
    data = pd.concat([sba.prepare(p)[0] for p in (old, new)], ignore_index=True)
    train = data[data.end < pd.Timestamp("2022-01-01")]
    test = data[data.FirstDisbursementDate.dt.year == 2022]
    y = test.target.to_numpy()
    tie = np.random.default_rng(42).permutation(len(y))
    fixed = dict(models())
    names = ("logistic_without_term", "hist_boost_without_term")
    orders = []
    for name in names:
        model = fixed[name].fit(train, train.target)
        orders.append(np.lexsort((tie, -model.predict_proba(test)[:, 1])))

    reference = Path("reports/sba-holdout-2022.json").read_bytes()
    year = json.loads(reference)["periods"]["year"]
    if (len(y), int(y.sum())) != (year["loans"], year["events"]):
        raise ValueError("Evaluation cohort differs from the published annual cohort.")
    rows = []
    for percent in (5, 10, 15, 20):
        slots = (len(y) * percent + 99) // 100
        a, b = (int(y[order[:slots]].sum()) for order in orders)
        if percent == 10:
            for name, caught in zip(names, (a, b), strict=True):
                ref = year["models"][name]
                if (slots, caught) != (ref["reviewed"], ref["caught"]):
                    raise ValueError(f"Top-decile replay differs for {name}")
        rows.append(dict(capacity_percent=percent, reviewed_per_model=slots,
                         logistic_caught=a, boosting_caught=b, difference=b-a))
    intervals = paired_intervals(y, orders, [row["reviewed_per_model"] for row in rows])
    for row, interval in zip(rows, intervals, strict=True):
        row["paired_95_interval"] = interval
        if row["capacity_percent"] == 10 and interval != json.loads(reference)["annual_extra_caught_paired_loan_bootstrap_95"]:
            raise ValueError("Top-decile bootstrap differs from the published interval.")
    print(json.dumps(dict(study="SBA 2022 annual capacity sensitivity", loans=len(y),
                          events=int(y.sum()), train=len(train), source_hashes=[sba.SHA, NEW_SHA],
                          parent_report_sha256=hashlib.sha256(reference).hexdigest(),
                          scope="Exploratory follow-up on the same retrospective cohort. Pointwise 95% percentile intervals for extra cases use 1,000 paired loan resamples (seed 2022). Models stay fixed and queues are rebuilt. Coverage is per budget.",
                          capacities=rows), indent=2))


if __name__ == "__main__":
    main()
