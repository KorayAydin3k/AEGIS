"""Derive exploratory sensitivity checks from published SBA challenger counts."""
import hashlib
import json
from pathlib import Path

REPORTS = Path(__file__).resolve().parents[1] / "reports"
WINDOWS = [
    ("2017-01-01", "2018-01-01"),
    ("2018-01-01", "2019-01-01"),
    ("2019-01-01", "2019-10-01"),
]


def derive(raw):
    data = json.loads(raw)
    periods = data["periods"]
    if [(p["start"], p["stop_exclusive"]) for p in periods] != WINDOWS:
        raise ValueError("Expected the three published disbursement windows")
    if data["features"] != ["log_approval", "term_years", "sector", "ProcessingMethod", "ProjectState"]:
        raise ValueError("Unexpected challenger inputs")
    rows = []
    for p in periods:
        n, events = p["tested"], p["events"]
        if type(n) is not int or type(events) is not int or not 0 < events <= n:
            raise ValueError("Invalid cohort counts")
        slots = (n + 9) // 10
        row = dict(start=p["start"], stop_exclusive=p["stop_exclusive"], events=events, reviewed=slots)
        for family in ("logistic", "hist_boost"):
            for suffix in ("", "_without_term"):
                name = family + suffix
                model = p["models"][name]
                count = model["caught"]
                if model["reviewed"] != slots or type(count) is not int or not (
                    max(0, slots + events - n) <= count <= min(slots, events)
                ):
                    raise ValueError(f"Incompatible queue counts for {name}")
                row[name] = count
            row[family + "_term_gain"] = row[family] - row[family + "_without_term"]
        row["gap"] = row["hist_boost_without_term"] - row["logistic_without_term"]
        rows.append(row)
    omissions = []
    for omitted in rows:
        kept = [r for r in rows if r is not omitted]
        events = sum(r["events"] for r in kept)
        gap = sum(r["gap"] for r in kept)
        omissions.append(dict(omitted=omitted["start"], events=events,
                              reviewed=sum(r["reviewed"] for r in kept),
                              gap=gap, capture_gap_pp=100 * gap / events))
    return dict(research_id="sba-temporal-sensitivity", parent="reports/sba-challengers.json",
                parent_sha256=hashlib.sha256(raw).hexdigest(), source_sha256=data["sha256"],
                design="Omit one evaluation window at a time. Retain the original 10% queues and fitted models.",
                limitation="Exploratory analysis of retrospective counts. Term availability at origination is unverified.",
                periods=rows, omissions=omissions)


if __name__ == "__main__":
    result = derive((REPORTS / "sba-challengers.json").read_bytes())
    print(json.dumps(result, indent=2, allow_nan=False))
