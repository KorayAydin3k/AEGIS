from datetime import date
import importlib
import json
import numpy as np
import pytest


@pytest.fixture
def study(monkeypatch):
    monkeypatch.syspath_prepend("benchmarks")
    return importlib.import_module("santander_forward")


def test_forward_protocol(study):
    assert study.digest(study.PLAN) == "23ae67fe58a5919ab848455b03cd3faf812ae6f5f2109bac6a45ac3ee7a72d7f"
    plan = study.protocol()
    assert [w["outcome"] for w in plan["windows"]] == ["2027-02", "2027-03", "2027-04"]
    assert plan["windows"][0]["anchor"] > max(study.prior.protocol()["outcomes"])


@pytest.mark.parametrize("filed,scored", [
    ("2027-01-17", "2027-01-16"), ("2027-02-01", "2027-02-01"),
    ("2027-01-12", "2027-02-01"), ("2027-01-12", "2027-01-31")])
def test_reject_late_or_future_scores(study, filed, scored):
    with pytest.raises(ValueError):
        study.check_time(study.protocol()["windows"][0], filed, date.fromisoformat(scored), date(2027, 1, 30))


class SyntheticModel:
    def decision_function(self, x):
        return x[:, 0] - 4

    def predict_proba(self, x):
        p = 1 / (1 + np.exp(-self.decision_function(x)))
        return np.column_stack([1-p, p])


def test_synthetic_forward_replay(study, tmp_path):
    from auto_panel import NS
    plan = study.protocol()
    model = SyntheticModel()
    today = date(2027, 5, 31)
    for i, month in enumerate(["2026-12", "2027-01", "2027-02", "2027-03", "2027-04"]):
        end = study.monthrange(*map(int, month.split("-")))[1]
        xml = tmp_path / (month + ".xml")
        rows = "".join(f"""<assets><assetNumber>test-{j}</assetNumber>
        <reportingPeriodEndingDate>{month[5:]}-{end}-{month[:4]}</reportingPeriodEndingDate>
        <reportingPeriodActualEndBalanceAmount>100</reportingPeriodActualEndBalanceAmount>
        <currentDelinquencyStatus>{j}</currentDelinquencyStatus>
        <chargedoffPrincipalAmount>{[0, 1, -1][j]}</chargedoffPrincipalAmount></assets>""" for j in range(3))
        xml.write_text(f'<root xmlns="{NS[1:-1]}">{rows}</root>')
        accession = f"0000000000-27-00000{i}"
        url = "https://www.sec.gov/Archives/edgar/data/2024522/" + accession.replace("-", "") + "/sdart243ex102.xml"
        xml.with_suffix(".json").write_text(json.dumps(dict(cik="2024522", accession=accession,
            filed=f"2027-0{i+1}-15", sha256=study.digest(xml), url=url)))
        if i < 3:
            scored = date(2027, i+1, 16)
            receipt, _, _ = study.receipt(plan, plan["windows"][i], tmp_path, model, scored, scored)
            assert receipt["eligible"] == 3 and "test-" not in json.dumps(receipt)
            path = tmp_path / (receipt["outcome"] + ".receipt.json")
            path.write_text(json.dumps(receipt))
    report = study.evaluate(plan, tmp_path, model, today)
    assert len(report["evaluations"]) == 3
    for row in report["evaluations"]:
        assert row["labeled"] == 2 and row["unknown"] == 1 and row["events"] == 1
    receipt["predictions_sha256"] = "0" * 64
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="receipt mismatch"):
        study.evaluate(plan, tmp_path, model, today)
