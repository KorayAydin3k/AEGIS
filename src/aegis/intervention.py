"""Conditional SBA 2022 review economics. No observed intervention outcomes."""
import argparse
import hashlib
import json
from pathlib import Path

from .review_cost import ReviewCost, evaluate_queues

CAPACITY_SHA = "6f19cd6efe86f4d8d304ea2224946f49d880816d8184e439b778fa3ea6696caf"
BP = 10_000


def economics(reviews, caught, cost_cents, avoided_cents, success_bps):
    """Use integer arithmetic. Round expected savings once per reported scope."""
    for n in (reviews, caught, cost_cents, avoided_cents, success_bps):
        if type(n) is not int or n < 0:
            raise ValueError("Nonnegative integers required")
    if caught > reviews or success_bps > BP or max(cost_cents, avoided_cents) > 10**10:
        raise ValueError("Invalid workload, probability or amount")
    cost = reviews * cost_cents
    potential = caught * avoided_cents
    minimum = (cost * BP + potential - 1) // potential if potential else None
    if cost == 0:
        minimum = 0
    attainable = minimum is not None and minimum <= BP
    savings = (potential * success_bps + BP // 2) // BP
    return dict(reviews=reviews, captured=caught, cost_cents=cost, expected_savings_cents=savings,
                net_cents=savings - cost, break_even_bps=minimum if attainable else None,
                attainable=attainable, covers_cost=potential * success_bps >= cost * BP)


def build(cost_cents=5000, avoided_cents=1_000_000, success_bps=1000, reports=Path("reports")):
    economics(0, 0, cost_cents, avoided_cents, success_bps)
    # Read the counts explicitly from the same pinned bytes after the existing checks.
    request = ReviewCost(cost_cents=cost_cents, benefit_cents=0, capacity_sha256=CAPACITY_SHA)
    verified = evaluate_queues(request, reports)
    raw = (reports / "sba-capacity-2022.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != CAPACITY_SHA:
        raise ValueError("Capacity report changed during evaluation")
    source = json.loads(raw)
    rows = []
    previous = dict(budget=0, reviews=0, logistic=0, boosting=0)
    for workload, record in zip(verified["rows"], source["capacities"], strict=True):
        budget, slots = workload["budget"], workload["reviews"]
        row = dict(from_percent=previous["budget"], to_percent=budget)
        for name in ("logistic", "boosting"):
            n = record[name + "_caught"]
            assumptions = (cost_cents, avoided_cents, success_bps)
            row[name] = dict(total=economics(slots, n, *assumptions),
                             marginal=economics(slots - previous["reviews"], n - previous[name], *assumptions))
            previous[name] = n
        rows.append(row)
        previous.update(budget=budget, reviews=slots)
    return dict(research_id="sba-intervention-2022", capacity_sha256=CAPACITY_SHA,
                parent_report_sha256=source["parent_report_sha256"], currency="USD",
                loans=source["loans"], events=source["events"], horizon_months=36,
                scope="Hypothetical sensitivity on retrospective SBA 2022 queues. No causal effect estimated.",
                assumptions=dict(all_in_review_cost_cents=cost_cents, avoided_loss_per_success_cents=avoided_cents,
                                 conditional_success_bps=success_bps), rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cost-cents", type=int, default=5000)
    parser.add_argument("--avoided-cents", type=int, default=1_000_000)
    parser.add_argument("--success-bps", type=int, default=1000)
    args = parser.parse_args()
    print(json.dumps(build(args.cost_cents, args.avoided_cents, args.success_bps), indent=2, allow_nan=False))
