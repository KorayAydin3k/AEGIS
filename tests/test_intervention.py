import json
from pathlib import Path

import pytest

from aegis.intervention import build, economics
from aegis.review_cost import ReviewCost, evaluate_queues


def test_replay_and_legacy_totals():
    d = build()
    assert d == json.loads(Path("reports/sba-intervention-2022.json").read_bytes())
    prior = evaluate_queues(ReviewCost(cost_cents=5000, benefit_cents=100000,
                                      capacity_sha256=d["capacity_sha256"]))
    for row, old in zip(d["rows"], prior["rows"], strict=True):
        for name in ("logistic", "boosting"):
            assert row[name]["total"]["net_cents"] == old[name]["net_cents"]
            assert row[name]["marginal"]["net_cents"] == old[name]["increment_cents"]
    assert d["rows"][2]["boosting"]["marginal"]["net_cents"] == 280000
    assert d["rows"][3]["boosting"]["marginal"]["net_cents"] == -4620000


def test_break_even_rounds_up_for_every_band():
    for row in build()["rows"]:
        for model in ("logistic", "boosting"):
            for result in row[model].values():
                args = (result["reviews"], result["captured"], 5000, 1000000)
                rate = result["break_even_bps"]
                assert economics(*args, rate)["covers_cost"]
                assert not economics(*args, rate - 1)["covers_cost"]


def test_unattainable_and_zero_cost():
    for caught, avoided in [(0, 100), (1, 0), (1, 99)]:
        r = economics(1, caught, 100, avoided, 10000)
        assert r["break_even_bps"] is None and not r["attainable"]
    assert economics(10, 0, 0, 0, 0)["break_even_bps"] == 0
    assert economics(1, 1, 100, 100, 10000)["covers_cost"]


def test_rounding_does_not_decide_cost_coverage():
    r = economics(1, 1, 1, 1, 5000)
    assert r["net_cents"] == 0 and not r["covers_cost"]


@pytest.mark.parametrize("bad", [-1, 10001, 0.2, True])
def test_bad_probability(bad):
    with pytest.raises(ValueError):
        build(success_bps=bad)


def test_stale_report(tmp_path):
    for name in ("sba-capacity-2022.json", "sba-holdout-2022.json"):
        (tmp_path / name).write_bytes((Path("reports") / name).read_bytes() + b" ")
    with pytest.raises(ValueError, match="Capacity report changed"):
        build(reports=tmp_path)
