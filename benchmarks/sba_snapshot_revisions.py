"""Compare mature 2022 disbursements in two FY2020+ SBA releases. Output aggregates only."""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from sba_holdout_2022 import NEW_SHA, NEW_URL, sba

JUNE_URL = NEW_URL.replace("260930", "260630")
JUNE_SHA = "6c1e9132b5141a19f82bdc8ccafb86c9a01662461cad41ddb36a3cf409d8a4fe"
KEY = ["BorrName", "BorrStreet", "BorrZip", "LocationID", "ApprovalDate"]
FIELDS = ["GrossApproval", "sector", "ProcessingMethod", "ProjectState", "ChargeOffDate", "target"]


def read_snapshot(path, digest, date):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Snapshot fingerprint mismatch: {path.name}")
    keys = pd.read_csv(path, usecols=KEY, dtype="string")
    for col in KEY:
        keys[col] = keys[col].str.strip().replace("", pd.NA)
    unique = keys.notna().all(axis=1) & ~keys.duplicated(keep=False)
    frame, _ = sba.prepare(path)
    if not frame.AsOfDate.eq(pd.Timestamp(date)).all():
        raise ValueError("Unexpected snapshot date")
    cohort = frame.loc[frame.FirstDisbursementDate.dt.year == 2022]
    kept = cohort.index[unique.loc[cohort.index]]
    rows = keys.loc[kept].join(cohort.loc[kept, FIELDS]).set_index(KEY)
    return rows, {"eligible": len(cohort), "missing_or_nonunique_key": len(cohort) - len(rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("june", type=Path)
    parser.add_argument("september", type=Path)
    args = parser.parse_args()
    early, a = read_snapshot(args.june, JUNE_SHA, "2026-06-30")
    late, b = read_snapshot(args.september, NEW_SHA, "2026-09-30")
    common = early.index.intersection(late.index)
    if not len(common):
        raise ValueError("No comparable rows")
    x, y = early.loc[common], late.loc[common]
    same = x.eq(y) | (x.isna() & y.isna())
    changed = ~same.fillna(False)
    a["unique_without_counterpart"] = len(early) - len(common)
    b["unique_without_counterpart"] = len(late) - len(common)
    print(json.dumps(dict(study="SBA FY2020+ snapshot revision audit", source_urls=[JUNE_URL, NEW_URL],
                          source_hashes=[JUNE_SHA, NEW_SHA], composite_key=KEY, june=a, september=b,
                          matched=len(common), changed={c: int(changed[c].sum()) for c in FIELDS},
                          any_model_input_changed=int(changed[FIELDS[:4]].any(axis=1).sum()),
                          target_zero_to_one=int(((x.target == 0) & (y.target == 1)).sum()),
                          target_one_to_zero=int(((x.target == 1) & (y.target == 0)).sum()),
                          limitation="Exact composite linkage among eligible 2022 disbursements in both FY2020+ releases. A changed key can prevent matching. Historical origination values remain unverified."), indent=2))


if __name__ == "__main__":
    main()
