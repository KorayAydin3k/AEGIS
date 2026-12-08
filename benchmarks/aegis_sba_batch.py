# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["pandas==3.1.2", "numpy==2.3.5", "scikit-learn==1.8.0"]
# ///
"""AEGIS SBA 7(a) retrospective research batch. Run: uv run aegis_sba_batch.py"""
import argparse
import hashlib
import json
import math
import os
import tempfile
from pathlib import Path
from urllib.request import urlopen
from shutil import copyfileobj

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

URL = ("https://data.sba.gov/sites/default/files/uploaded_resources/"
       "FOIA_7a_FY2010_FY2019_asof_260930.csv")
SHA = "39aa32b71fb5dbb4bfb178c9b3d597c92bb6903622027c2f8360d13e57d0abb2"
DATES = ["ApprovalDate", "FirstDisbursementDate", "ChargeOffDate", "AsOfDate"]
NUM = ["log_approval", "term_years"]
CAT = ["sector", "ProcessingMethod", "ProjectState"]


def verify(path):
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != SHA:
        raise ValueError(f"Unexpected SBA snapshot checksum: {digest}")


def download(path):
    if path.exists():
        verify(path)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temp = Path(out.name)
    try:
        with urlopen(URL, timeout=120) as source, temp.open("wb") as out:
            copyfileobj(source, out)
        verify(temp)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def prepare(path):
    cols = DATES + ["LoanStatus", "GrossApproval", "TermInMonths", "NaicsCode",
                    "ProcessingMethod", "ProjectState"]
    data = pd.read_csv(path, usecols=cols, dtype={"NaicsCode": "string"}, low_memory=False)
    for col in DATES:
        data[col] = pd.to_datetime(data[col], format="%Y-%m-%d", errors="raise")
    score = data.FirstDisbursementDate
    event = data.ChargeOffDate
    end = score + pd.DateOffset(months=36)
    eligible = (score.notna() & (data.ApprovalDate <= score) & (end <= data.AsOfDate)
                & (data.GrossApproval > 0) & (data.TermInMonths > 0)
                & (event.isna() | ((event >= score) & (event <= data.AsOfDate)))
                & ~((data.LoanStatus == "CHGOFF") & event.isna()))
    frame = data.loc[eligible].copy()
    frame["target"] = event[eligible].le(end[eligible]).astype(int)
    frame["end"] = end[eligible]
    frame["log_approval"] = np.log1p(frame.GrossApproval)
    frame["term_years"] = frame.TermInMonths / 12
    frame["sector"] = frame.NaicsCode.str[:2]
    frame[CAT] = frame[CAT].fillna("unknown").astype(str)
    return frame, {"source_rows": len(data), "eligible": len(frame),
                   "missing_disbursement": int(score.isna().sum()),
                   "other_exclusions_after_disbursement": int((score.notna() & ~eligible).sum())}


def evaluate(y, prob, tie):
    slots = math.ceil(len(y) / 10)
    order = np.lexsort((tie, -prob))
    caught = int(y[order[:slots]].sum())
    return dict(reviewed=slots, caught=caught, capture=caught / int(y.sum()),
                review_precision=caught / slots, roc_auc=float(roc_auc_score(y, prob)),
                average_precision=float(average_precision_score(y, prob)),
                log_loss=float(log_loss(y, prob)), brier=float(brier_score_loss(y, prob)),
                mean_prediction=float(prob.mean()))


def backtest(data):
    years = []
    for year in (2017, 2018):
        start = pd.Timestamp(year=year, month=1, day=1)
        train = data.loc[data.end < start]
        test = data.loc[data.FirstDisbursementDate.dt.year == year]
        y = test.target.to_numpy()
        tie = np.random.default_rng(42).permutation(len(y))
        row = dict(year=year, train=len(train), tested=len(test), events=int(y.sum()),
                   observed_rate=float(y.mean()), random_expected_caught=math.ceil(len(y)/10)*float(y.mean()))
        for name, numbers, categories in [("amount_only", ["log_approval"], []),
                                           ("origination", NUM, CAT)]:
            pre = ColumnTransformer([("numeric", StandardScaler(), numbers),
                                     ("category", OneHotEncoder(handle_unknown="ignore"), categories)])
            model = make_pipeline(pre, LogisticRegression(max_iter=1000, solver="lbfgs"))
            model.fit(train, train.target)
            scores = model.predict_proba(test)[:, 1]
            row[name] = evaluate(y, scores, tie)
        years.append(row)
    return years


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Use an existing copy of the pinned SBA file")
    parser.add_argument("--out", type=Path, default=Path("reports/sba7a-36m.json"))
    args = parser.parse_args()
    path = args.csv or Path("data/raw/sba7a") / URL.rsplit("/", 1)[1]
    if args.csv:
        verify(path)
    else:
        download(path)
    data, counts = prepare(path)
    report = dict(source=URL, sha256=SHA, dataset="SBA 7(a) FY2010-FY2019",
                  snapshot="2026-09-30", target="Recorded charge-off by first disbursement + 36 calendar months (inclusive)",
                  features=NUM + CAT, counts=counts, annual=backtest(data),
                  limitations=["Single retrospective snapshot. Historical field revisions and reporting lags are unavailable.",
                               "No dated charge-off through the horizon counts as zero, including EXEMPT records.",
                               "Evaluation covers funded SBA loans and a retrospective annual 10% review budget."])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(report, indent=2, allow_nan=False)
    with tempfile.NamedTemporaryFile(mode="w", dir=args.out.parent, delete=False) as tmp:
        tmp.write(payload + "\n")
    os.replace(tmp.name, args.out)
    print(payload)


if __name__ == "__main__":
    main()
