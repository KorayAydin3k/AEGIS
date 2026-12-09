"""Market-level panel model for Taiwan card delinquency (FSC 45209).

Fits a lagged institution-month regression for the current month's delinquency ratio
using only information available at the previous month-end. Train <= 2022,
validation 2023-24, test >= 2025. This is a market-level forecast, not an
account-level probability, and it cannot be linked to the UCI account outcomes
or used to evaluate the frozen card model.
"""
import argparse
import csv
import gzip
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .audit import atomic_write

SOURCE = "https://data.gov.tw/dataset/45209"
PUBLISHER = "Financial Supervisory Commission, Banking Bureau, Taiwan"
LICENSE = "Open Government Data License, version 1.0"
REFERENCE = Path("data/reference/fsc45209.csv.gz")
REPORT_PATH = Path("reports/fsc-taiwan-panel-v1.json")

COLUMNS = [
    "年", "月-期底", "機構類型名稱", "機構名稱",
    "流通卡數-張", "有效卡數-張", "本月發卡數-張", "本月停卡數-張",
    "循環信用餘額-新臺幣百萬元", "本月簽帳金額-新臺幣百萬元", "本月預借現金金額-新臺幣百萬元", "逾期帳款比率-%",
    "備抵呆帳提足率-%", "本月轉銷呆帳金額-新臺幣百萬元", "循環信用利息收入-新臺幣百萬元",
    "簽帳手續費收入-新臺幣百萬元", "預借現金手續費-新臺幣百萬元", "收單特約商店家數-家",
]

MEASURES = COLUMNS[4:]

MODEL_ID = "fsc-taiwan-panel-v1"
MIN_MONTHS = 130
TRAIN_CUTOFF = 2022
VALID_END = 2024


def parse_period(year: str, month: str) -> tuple[int, int] | None:
    year = year.strip()
    month = month.strip()
    if len(year) == 3 and len(month) == 2 and month.isdigit() and 1 <= int(month) <= 12:
        return 1911 + int(year), int(month)
    return None


def load_panel(path: Path = REFERENCE) -> dict[tuple[str, tuple[int, int]], dict]:
    raw = gzip.open(path, "rb").read()
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if reader.fieldnames is None or set(reader.fieldnames) != set(COLUMNS):
        raise ValueError("FSC CSV header differs from the expected 18 columns")
    records: dict[tuple[str, tuple[int, int]], dict] = {}
    for row in reader:
        if None in row or None in row.values():
            continue
        period = parse_period(row["年"], row["月-期底"])
        if period is None:
            continue
        key = (row["機構名稱"].strip(), period)
        if key in records:
            continue  # keep first valid observation for ambiguous groups
        values = {}
        for col in MEASURES:
            try:
                values[col] = float(row[col])
            except (TypeError, ValueError):
                values[col] = None
        records[key] = values
    return records


def build_panel(records: dict, min_months: int = MIN_MONTHS):
    by_institution: dict[str, dict[tuple[int, int], dict]] = defaultdict(dict)
    for (inst, period), values in records.items():
        by_institution[inst][period] = values

    eligible = sorted(
        inst for inst, periods in by_institution.items() if len(periods) >= min_months
    )

    X, y, meta = [], [], []
    for inst in eligible:
        periods = sorted(by_institution[inst])
        values = by_institution[inst]
        for i in range(1, len(periods)):
            prev = values[periods[i - 1]]
            cur = values[periods[i]]
            if any(prev[c] is None for c in MEASURES) or cur["逾期帳款比率-%"] is None:
                continue
            active = prev["有效卡數-張"]
            revolving = prev["循環信用餘額-新臺幣百萬元"]
            X.append([
                revolving * 1_000_000 / max(active, 1.0),  # TWD per active card
                prev["本月預借現金金額-新臺幣百萬元"] / max(revolving, 1.0),  # cash advance share
                prev["本月發卡數-張"] / max(prev["流通卡數-張"] - prev["本月停卡數-張"], 1.0),  # issuance rate
                prev["本月簽帳金額-新臺幣百萬元"] / max(active, 1.0),  # billing per active card
                prev["逾期帳款比率-%"],
                prev["備抵呆帳提足率-%"],
                prev["循環信用利息收入-新臺幣百萬元"],
                prev["簽帳手續費收入-新臺幣百萬元"],
                prev["本月轉銷呆帳金額-新臺幣百萬元"],
                active,
            ])
            y.append(cur["逾期帳款比率-%"])
            meta.append((inst, periods[i]))

    X = np.asarray(X, dtype=float)
    y = np.asarray(y, dtype=float)
    return X, y, meta, eligible


def temporal_split(meta):
    years = np.array([period[0] for _, period in meta])
    train = years <= TRAIN_CUTOFF
    valid = (years >= 2023) & (years <= VALID_END)
    test = years >= VALID_END + 1
    return train, valid, test


def fit_model(X_train, y_train):
    return make_pipeline(
        StandardScaler(),
        HistGradientBoostingRegressor(
            max_depth=3,
            max_iter=300,
            learning_rate=0.05,
            min_samples_leaf=20,
            l2_regularization=1.0,
            random_state=42,
        ),
    ).fit(X_train, y_train)


FEATURE_NAMES = [
    "revolving_twd_per_active_card",
    "cash_advance_share_of_revolving",
    "new_card_issuance_rate",
    "billing_twd_per_active_card",
    "lag_delinquency_ratio",
    "lag_allowance_ratio",
    "lag_interest_income",
    "lag_merchant_fee_income",
    "lag_charge_off_amount",
    "lag_active_cards",
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=REFERENCE,
                        help="Official FSC CSV or gzip download. Defaults to the bundled reference copy.")
    parser.add_argument("--output", type=Path, default=REPORT_PATH,
                        help="Write the panel report to this path.")
    parser.add_argument("--min-months", type=int, default=MIN_MONTHS,
                        help="Minimum usable months per institution to enter the panel.")
    args = parser.parse_args()
    try:
        records = load_panel(args.source)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Taiwan panel failed: {error}\n")
    raw = gzip.open(args.source, "rb").read()
    X, y, meta, eligible = build_panel(records, args.min_months)
    train, valid, test = temporal_split(meta)
    X_train, y_train = X[train], y[train]
    X_valid, y_valid = X[valid], y[valid]
    X_test, y_test = X[test], y[test]

    model = fit_model(X_train, y_train)
    y_pred = model.predict(X_test)
    baseline = np.full_like(y_test, y_train.mean())

    all_periods = sorted({p for _, p in records.keys()})
    report = {
        "model_id": MODEL_ID,
        "source": SOURCE,
        "publisher": PUBLISHER,
        "license": LICENSE,
        "csv_sha256": hashlib.sha256(raw).hexdigest(),
        "first_observation_month": f"{all_periods[0][0]}-{all_periods[0][1]:02d}",
        "last_observation_month": f"{all_periods[-1][0]}-{all_periods[-1][1]:02d}",
        "observed_month_count": len(all_periods),
        "institutions_in_panel": len(eligible),
        "panel_rows": int(len(X)),
        "split": {"train": f"<={TRAIN_CUTOFF}", "validation": f"{2023}-{VALID_END}", "test": f">={VALID_END + 1}"},
        "train_rows": int(train.sum()),
        "validation_rows": int(valid.sum()),
        "test_rows": int(test.sum()),
        "features": FEATURE_NAMES,
        "target": "current_month delinquency_ratio (%)",
        "metrics": {
            "test_mae": float(mean_absolute_error(y_test, y_pred)),
            "test_r2": float(r2_score(y_test, y_pred)),
            "baseline_mae": float(mean_absolute_error(y_test, baseline)),
            "baseline_r2": float(r2_score(y_test, baseline)),
        },
        "note": ("Market-level institution-month panel regression. Predicts the current-month "
                 "delinquency ratio from previous-month institution aggregates only. Cannot be linked to "
                 "UCI account outcomes and cannot be used to evaluate the frozen card model."),
    }
    payload = (json.dumps(report, indent=2) + "\n").encode("utf-8")
    atomic_write(args.output, payload)
    print(f"Model {MODEL_ID}: trained on {int(train.sum()):,} institution-months; "
          f"evaluated on {int(test.sum()):,} test institution-months.")
    print(f"Test MAE {report['metrics']['test_mae']:.4f} (baseline {report['metrics']['baseline_mae']:.4f}); "
          f"R2 {report['metrics']['test_r2']:+.4f} (baseline {report['metrics']['baseline_r2']:+.4f})")


if __name__ == "__main__":
    main()
