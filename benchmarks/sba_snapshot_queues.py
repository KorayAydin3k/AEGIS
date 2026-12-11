"""Hold fitted models and matched loans fixed across the June and September SBA snapshots."""
import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from sba_holdout_2022 import models, sba
from sba_snapshot_revisions import JUNE_SHA, NEW_SHA, read_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("june", type=Path)
    parser.add_argument("september", type=Path)
    args = parser.parse_args()
    june, _ = read_snapshot(args.june, JUNE_SHA, "2026-06-30")
    september, _ = read_snapshot(args.september, NEW_SHA, "2026-09-30")
    keys = june.index.intersection(september.index).sort_values()
    parent = Path("reports/sba-snapshot-revisions.json").read_bytes()
    audit = json.loads(parent)
    if not len(keys) or len(keys) != audit["matched"] or audit["source_hashes"] != [JUNE_SHA, NEW_SHA]:
        raise ValueError("Matched cohort differs from the published revision audit")
    frames = [frame.loc[keys].assign(log_approval=lambda x: np.log1p(x.GrossApproval))
              for frame in (june, september)]
    old = Path("data/raw/sba7a") / sba.URL.rsplit("/", 1)[1]
    sba.download(old)
    data = pd.concat([sba.prepare(p)[0] for p in (old, args.september)], ignore_index=True)
    train = data[data.end < pd.Timestamp("2022-01-01")]
    tie = np.random.default_rng(42).permutation(len(keys))
    slots = (len(keys) + 9) // 10
    results = {}
    fixed = dict(models())
    for name in ("logistic_without_term", "hist_boost_without_term"):
        model = fixed[name].fit(train, train.target)
        scores = [model.predict_proba(frame)[:, 1] for frame in frames]
        first, second = [np.lexsort((tie, -score))[:slots] for score in scores]
        before = int(frames[0].target.iloc[first].sum())
        switched = int(frames[0].target.iloc[second].sum())
        after = int(frames[1].target.iloc[second].sum())
        results[name] = dict(scores_changed=int(np.count_nonzero(scores[0] != scores[1])),
                             replaced_slots=slots-len(np.intersect1d(first, second)),
                             june_caught=before, september_queue_june_labels=switched,
                             september_caught=after, queue_effect=switched-before, label_effect=after-switched)
    print(json.dumps(dict(matched=len(keys), reviewed_per_model=slots, training_loans=len(train),
                          training_source_hashes=[sba.SHA, NEW_SHA],
                          parent_audit_sha256=hashlib.sha256(parent).hexdigest(),
                          design="September training snapshots, outcome windows closed before 2022. Fixed fits, common sorted composite keys, shared seeded tie order. Queue changes evaluated first at June labels.",
                          models=results), indent=2))


if __name__ == "__main__":
    main()
