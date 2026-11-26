"""Compare the same review workloads on frozen validation customers."""
import json
from pathlib import Path

import numpy as np

from .audit import atomic_write
from .baseline import capacity_capture
from .comparison import DRAWS, SEED
from .segments import capture_difference, validation_scores


def queue_metrics(y: np.ndarray, scores: np.ndarray, slots: int) -> dict:
    capture = capacity_capture(y, scores, slots)
    expected = capture * int(y.sum())
    return {"event_capture": capture, "expected_events_reviewed": expected,
            "expected_events_outside": int(y.sum()) - expected,
            "expected_queue_precision": expected / slots}


def main() -> None:
    contract, policy, _, y, reference, candidate, _ = validation_scores()
    scenarios = []
    for percent in (5, 10, 20):
        slots = len(y) * percent // 100
        scenarios.append({
            "capacity_percent": percent, "slots": slots,
            "status_only": queue_metrics(y, reference, slots),
            "xgboost": queue_metrics(y, candidate, slots),
            "capture_difference": capture_difference(y, reference, candidate, slots),
        })
    report = {"partition": "validation", "outcome_month": "2005-10", "customers": len(y),
              "events": int(y.sum()), "manifest_sha256": contract["manifest_sha256"],
              "booster_sha256": policy["booster_sha256"], "bootstrap_draws": DRAWS, "seed": SEED,
              "tie_policy": "uniform allocation among customers tied for the remaining slots",
              "scenarios": scenarios}
    atomic_write(Path("reports/uci350-capacity.json"), (json.dumps(report, indent=2) + "\n").encode())
    for scenario in scenarios:
        print(f"{scenario['slots']} slots: status-only {scenario['status_only']['event_capture']:.2%}, "
              f"XGBoost {scenario['xgboost']['event_capture']:.2%}")


if __name__ == "__main__":
    main()
