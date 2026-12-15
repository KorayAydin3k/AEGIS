"""Reproduce a selected SBA 2022 scenario using local evidence."""
import argparse
import json
from pathlib import Path

from .intervention import build


def verify(receipt):
    selection = receipt["selection"]
    mode = selection["scope"]
    if mode not in ("total", "marginal"):
        raise ValueError("Unknown review scope")
    a = receipt["scenario"]["assumptions"]
    scenario = build(a["all_in_review_cost_cents"], a["avoided_loss_per_success_cents"],
                     a["conditional_success_bps"])
    rows = scenario.pop("rows")
    for row in rows:
        if row["to_percent"] == selection["to_percent"]:
            expected = {
                "schema": "aegis.sba-2022.decision.v1",
                "scenario": scenario,
                "selection": {"scope": mode, "from_percent": 0 if mode == "total" else row["from_percent"],
                              "to_percent": row["to_percent"]},
                "results": {model: row[model][mode] for model in ("logistic", "boosting")},
            }
            # Keep JSON booleans distinct from integer amounts.
            if json.dumps(expected, sort_keys=True) != json.dumps(receipt, sort_keys=True):
                raise ValueError("Receipt differs from the reproduced scenario")
            return
    raise ValueError("Unknown review budget")


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    args = parser.parse_args()
    try:
        verify(json.loads(args.receipt.read_bytes(), object_pairs_hook=unique))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SystemExit(f"Verification failed: {exc}") from exc
    print("Selection reproduced from local SBA evidence and supplied assumptions.")
