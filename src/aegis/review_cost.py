"""Conditional USD scenarios for the published SBA 2022 queues, in integer cents."""
import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field


class ReviewCost(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    cost_cents: int = Field(ge=0, le=10**10)
    benefit_cents: int = Field(ge=0, le=10**10)
    capacity_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


def evaluate_queues(request: ReviewCost, reports: Path = Path("reports")) -> dict:
    raw = (reports / "sba-capacity-2022.json").read_bytes()
    parent = (reports / "sba-holdout-2022.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != request.capacity_sha256:
        raise ValueError("Capacity report changed")
    data, reference = json.loads(raw), json.loads(parent)
    year = reference["periods"]["year"]
    if (data["parent_report_sha256"] != hashlib.sha256(parent).hexdigest()
            or data["source_hashes"] != reference["source_hashes"]
            or data["loans"] != year["loans"] or data["events"] != year["events"]):
        raise ValueError("Holdout mismatch")
    rows = []
    previous_slots = 0
    previous = {"logistic": 0, "boosting": 0}
    for budget, row in zip((5, 10, 15, 20), data["capacities"], strict=True):
        slots = row["reviewed_per_model"]
        if (row["capacity_percent"] != budget or type(slots) is not int
                or slots != (year["loans"] * budget + 99) // 100):
            raise ValueError("Unexpected workload")
        cost = slots * request.cost_cents
        result = {"budget": budget, "reviews": slots, "cost_cents": cost}
        for name, model in (("logistic", "logistic_without_term"), ("boosting", "hist_boost_without_term")):
            caught = row[name + "_caught"]
            if (type(caught) is not int or caught > year["events"]
                    or not 0 <= caught - previous[name] <= slots - previous_slots):
                raise ValueError("Invalid nested counts")
            if budget == 10:
                baseline = year["models"][model]
                if (slots, caught) != (baseline["reviewed"], baseline["caught"]):
                    raise ValueError("Reference queue mismatch")
            net = caught * request.benefit_cents - cost
            result[name] = {"net_cents": net, "increment_cents": net - (
                previous[name] * request.benefit_cents - previous_slots * request.cost_cents)}
            previous[name] = caught
        previous_slots = slots
        result["gap_cents"] = result["boosting"]["net_cents"] - result["logistic"]["net_cents"]
        rows.append(result)
    return {"capacity_sha256": request.capacity_sha256, "currency": "USD", "rows": rows}
