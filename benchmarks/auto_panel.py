"""Bridgecrest 2024-1 public filing pilot. Run from the AEGIS root."""
import argparse
import hashlib
import json
import math
import os
from datetime import date
from pathlib import Path
import shutil
import tempfile
import time
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "benchmarks/auto_panel_sources.json"
REPORT = ROOT / "reports/bridgecrest-2024-1-pilot.json"
NS = "{http://www.sec.gov/edgar/document/absee/autoloan/assetdata}"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def obtain(folder, source, download):
    path = folder / (source["month"] + ".xml")
    if not path.exists() and download:
        agent = os.environ.get("SEC_USER_AGENT", "")
        if "@" not in agent:
            raise ValueError("Set SEC_USER_AGENT with a descriptive name and contact email.")
        folder.mkdir(parents=True, exist_ok=True)
        time.sleep(1)
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            tmp = Path(temp) / "filing"
            with urlopen(Request(source["url"], headers={"User-Agent": agent}), timeout=180) as stream:
                with tmp.open("wb") as out:
                    shutil.copyfileobj(stream, out)
            if digest(tmp) != source["sha256"]:
                raise ValueError("Unexpected download for " + path.name)
            tmp.replace(path)
    if digest(path) != source["sha256"]:
        raise ValueError("Source fingerprint mismatch for " + path.name)
    return path


def read_month(path, end):
    rows = {}
    for _, row in ET.iterparse(path):
        if row.tag != NS + "assets":
            continue
        def field(key):
            return row.findtext(NS + key)

        def amount(key):
            value = field(key)
            if value is None:
                return None
            number = float(value)
            if not math.isfinite(number):
                raise ValueError("Invalid amount")
            return number

        key = field("assetNumber")
        if not key or key in rows or field("reportingPeriodEndingDate") != end.strftime("%m-%d-%Y"):
            raise ValueError("Duplicate or absent ID, or incorrect reporting date")
        rows[key] = (amount("reportingPeriodActualEndBalanceAmount"),
                     amount("currentDelinquencyStatus"), amount("chargedoffPrincipalAmount"))
        row.clear()
    if not rows:
        raise ValueError("No loan observations")
    return rows


def cohort(anchor, interim, target):
    x, y, ids = [], [], set()
    eligible = interim_events = 0
    for key, (balance, delinquency, _) in sorted(anchor.items()):
        if balance is None or balance <= 0:
            continue
        eligible += 1
        if key in interim and (interim[key][2] or 0) > 0:
            interim_events += 1
        if key not in target or target[key][2] is None or target[key][2] < 0:
            continue
        ids.add(key)
        x.append([delinquency or 0, int(delinquency is None), math.log1p(balance)])
        y.append(int(target[key][2] > 0))
    return np.array(x), np.array(y), ids, dict(positive_balance=eligible, unknown=eligible-len(y),
        intervening_positive_chargeoffs=interim_events, labeled=len(y), events=sum(y),
        missing_delinquency=sum(row[1] for row in x))


def evaluate(y, scores):
    slots = math.ceil(len(y) / 10)
    cutoff = np.sort(scores)[-slots]
    above, tied = scores > cutoff, scores == cutoff
    caught = float(y[above].sum() + y[tied].mean() * (slots - above.sum()))
    return dict(review_slots=slots, cutoff_ties=int(tied.sum()), expected_caught=round(caught, 4),
                capture=round(caught / int(y.sum()), 8), roc_auc=round(roc_auc_score(y, scores), 8),
                average_precision=round(average_precision_score(y, scores), 8),
                mean_prediction=round(float(scores.mean()), 8), log_loss=round(log_loss(y, scores), 8),
                brier=round(brier_score_loss(y, scores), 8))


def build(folder, download=False):
    sources = json.loads(SOURCES.read_bytes())
    if [s["month"] for s in sources] != [f"2026-{i:02}" for i in range(5, 11)]:
        raise ValueError("Expected six consecutive periods")
    months, audit = [], []
    for s in sources:
        path = obtain(folder, s, download)
        data = read_month(path, date.fromisoformat(s["end"]))
        months.append(data)
        audit.append(dict(month=s["month"], filed=s["filed"], rows=len(data),
            missing_balance=sum(r[0] is None for r in data.values()),
            positive_balance=sum(r[0] is not None and r[0] > 0 for r in data.values()),
            positive_chargeoffs=sum(r[2] is not None and r[2] > 0 for r in data.values())))
    if not (sources[0]["filed"] < "2026-07-01" and sources[2]["filed"] < sources[3]["filed"] < "2026-10-01"):
        raise ValueError("Training labels or predictors not available in time")
    x, y, ids, train = cohort(*months[:3])
    z, labels, later, test = cohort(*months[3:])
    results = {}
    for name, width in [("status", 2), ("status_balance", 3)]:
        model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, C=1.0))
        model.fit(x[:, :width], y)
        results[name] = evaluate(labels, model.predict_proba(z[:, :width])[:, 1])
    return dict(research_id="bridgecrest-2024-1-pilot", source_manifest_sha256=digest(SOURCES),
                target="Positive chargedoffPrincipalAmount in the first full calendar month after filing",
                monthly=audit, train=dict(anchor="2026-05", outcome="2026-07", **train),
                test=dict(anchor="2026-08", outcome="2026-10", **test), repeated_assets=len(ids & later),
                models=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/raw/bridgecrest-2024-1")
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    result = build(args.data, args.download)
    if args.check and result != json.loads(REPORT.read_bytes()):
        raise SystemExit("Replay differs from the published pilot")
    print(json.dumps(result, indent=2, allow_nan=False))
