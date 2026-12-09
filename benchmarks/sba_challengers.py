"""Compare fixed SBA challengers with the published origination logistic model."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, SplineTransformer, StandardScaler

import aegis_sba_batch as sba


def models():
    for name, numbers, trans in [("logistic", sba.NUM, StandardScaler()),
                                 ("logistic_without_term", ["log_approval"], StandardScaler()),
                        ("spline_logistic", sba.NUM, SplineTransformer(n_knots=5, degree=2, include_bias=False))]:
        prep = ColumnTransformer([("numeric", trans, numbers),
                                  ("category", OneHotEncoder(handle_unknown="ignore"), sba.CAT)])
        yield name, make_pipeline(prep, LogisticRegression(max_iter=1000))
    for name, numbers in [("hist_boost", sba.NUM), ("hist_boost_without_term", ["log_approval"])]:
        prep = ColumnTransformer([("numeric", "passthrough", numbers),
                                  ("category", OneHotEncoder(handle_unknown="ignore", sparse_output=False,
                                                             dtype=np.float32), sba.CAT)])
        yield name, make_pipeline(prep, HistGradientBoostingClassifier(
            max_iter=150, max_leaf_nodes=15, min_samples_leaf=100, learning_rate=0.06,
            l2_regularization=2, early_stopping=False, random_state=42))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    path = args.csv or Path("data/raw/sba7a") / sba.URL.rsplit("/", 1)[1]
    if args.csv:
        sba.verify(path)
    else:
        sba.download(path)
    data, _ = sba.prepare(path)
    rows = []
    for year in (2017, 2018, 2019):
        start = pd.Timestamp(year, 1, 1)
        stop = pd.Timestamp(2019, 10, 1) if year == 2019 else pd.Timestamp(year + 1, 1, 1)
        train = data.loc[data.end < start]
        test = data.loc[(data.FirstDisbursementDate >= start) & (data.FirstDisbursementDate < stop)]
        y = test.target.to_numpy()
        tie = np.random.default_rng(42).permutation(len(y))
        row = dict(start=str(start.date()), stop_exclusive=str(stop.date()), train=len(train),
                   tested=len(test), events=int(y.sum()), observed_rate=float(y.mean()), models={})
        for name, model in models():
            model.fit(train, train.target)
            prob = model.predict_proba(test)[:, 1]
            row["models"][name] = sba.evaluate(y, prob, tie)
        rows.append(row)
    print(json.dumps(dict(source=sba.URL, sha256=sba.SHA, features=sba.NUM+sba.CAT,
                          note="Models ending in without_term exclude term_years. Snapshot terms at origination are unverified. The ablation was added after inspecting results.",
                          periods=rows), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
