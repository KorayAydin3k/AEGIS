"""Check the additional seven replay records without training in CI."""
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("rebuild", Path("benchmarks/replay_registry.py"))
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


@pytest.mark.parametrize("study", runner.JOBS)
def test_registry_rebuild(study):
    record = json.loads(Path(f"reports/{study}.lineage.json").read_bytes())
    raw = Path(f"reports/{study}.json").read_bytes()
    assert record["report_sha256"] == runner.sha(raw)
    assert record["research_id"] == study
    for path, digest in record["replay_source_sha256"].items():
        assert runner.sha(Path(path).read_bytes()) == digest
    report = json.loads(raw)
    if study.startswith("sba"):
        assert record["dataset_sha256"] == report["sha256"]
        assert record["feature_contract"] == report["features"]
    else:
        split = json.loads(Path("reports/uci350-split.json").read_bytes())
        assert record["feature_contract"] == split["candidate_inputs_at_september_close"]
        assert record["source_archive_sha256"] == split["source_archive_sha256"]
        assert record["manifest_sha256"] == report["manifest_sha256"]
    if study == "uci350-forest-study":
        rebuilt = (Path("reports") / "uci350-forest-study.rebuilt.json").read_bytes()
        assert runner.sha(rebuilt) == "c4219624cef5de6af0131c17ca82c787a40de7903d37f93ebf41de639197f262"
        for key, value in runner.compare(study, raw, rebuilt).items():
            assert record[key] == value
    elif record["comparison"] == "bytes":
        assert record["rebuilt_sha256"] == runner.sha(raw)
    elif record["comparison"] == "json":
        assert study == "sba-challengers"
        ordered = {k: report[k] for k in ("source", "sha256", "features", "note", "periods")}
        for period in ordered["periods"]:
            keys = ("logistic", "logistic_without_term", "spline_logistic", "hist_boost", "hist_boost_without_term")
            period["models"] = {k: period["models"][k] for k in keys}
        assert ordered == json.loads(raw)
        assert runner.sha((json.dumps(ordered, indent=2) + "\n").encode()) == record["rebuilt_sha256"]
    else:
        pytest.fail("Unexpected replay mode")



def test_only_forest_result_roundoff_is_eligible():
    before = b'{"metrics":{"score":0.5}}'
    after = b'{"metrics":{"score":0.50000000000001}}'
    assert runner.compare("uci350-forest-study", before, after)["comparison"] == "numeric"
    with pytest.raises(ValueError):
        runner.compare("uci350-comparison", before, after)
    with pytest.raises(ValueError):
        runner.compare("uci350-forest-study", before, b'{"metrics":{"score":0.501}}')
    with pytest.raises(ValueError):
        runner.compare("uci350-forest-study", b'{"events":1}', b'{"events":2}')
