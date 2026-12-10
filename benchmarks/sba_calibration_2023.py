"""Evaluate a fixed log-odds offset on January through September 2023 SBA loans."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import brentq
from scipy.special import expit, logit

import aegis_sba_batch as sba
from sba_challengers import models
from sba_holdout_2022 import NEW_SHA, NEW_URL, new_snapshot


def main():
    folder = Path("data/raw/sba7a")
    old, new = [folder / url.rsplit("/", 1)[1] for url in (sba.URL, NEW_URL)]
    sba.download(old)
    new_snapshot(new)
    data = pd.concat([sba.prepare(path)[0] for path in (old, new)], ignore_index=True)
    date = data.FirstDisbursementDate
    train = data[data.end < "2022-01-01"]
    calibration = data[(date.dt.year == 2019) & (data.end < "2023-01-01")]
    test = data[(date >= "2023-01-01") & (date < "2023-10-01")]
    assert set(train.index).isdisjoint(calibration.index)
    model = dict(models())["hist_boost_without_term"].fit(train, train.target)
    historical_logits = logit(model.predict_proba(calibration)[:, 1])
    offset = brentq(lambda x: expit(historical_logits + x).mean() - calibration.target.mean(), -40, 40)
    raw = model.predict_proba(test)[:, 1]
    adjusted = expit(logit(raw) + offset)
    y = test.target.to_numpy()
    tie = np.random.default_rng(42).permutation(len(test))
    report = dict(model="hist_boost_without_term", method="intercept-only logistic recalibration",
                  source_hashes=[sba.SHA, NEW_SHA], train=len(train), calibration_year=2019,
                  calibration_loans=len(calibration), calibration_events=int(calibration.target.sum()),
                  log_odds_offset=offset, test_start="2023-01-01", test_stop_exclusive="2023-10-01",
                  periods={})
    for quarter in range(4):
        mask = np.ones(len(y), dtype=bool) if quarter == 0 else date.loc[test.index].dt.quarter.to_numpy() == quarter
        period = dict(loans=int(mask.sum()), events=int(y[mask].sum()), observed_rate=float(y[mask].mean()))
        for name, scores in (("raw", raw), ("calibrated", adjusted)):
            period[name] = sba.evaluate(y[mask], scores[mask], tie[mask])
        report["periods"]["all" if quarter == 0 else f"Q{quarter}"] = period
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
