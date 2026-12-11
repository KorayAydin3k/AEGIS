"""Check published replay records against their corresponding research artifacts."""
import hashlib
import json
from pathlib import Path

import pytest


REPORTS = Path(__file__).resolve().parents[1] / "reports"


@pytest.mark.parametrize("study", ["sba-calibration-2023", "uci350-holdout", "sba-holdout-2022", "south-german-credit"])
def test_published_replay_matches_report(study):
    report_path = REPORTS / f"{study}.json"
    manifest = json.loads((REPORTS / f"{study}.lineage.json").read_bytes())
    published = report_path.read_bytes()
    report = json.loads(published)
    assert manifest["schema_version"] == 1
    assert manifest["research_id"] == study
    assert manifest["evidence_type"] == "verified replay of published JSON"
    assert manifest["report_path"] == f"reports/{study}.json"
    assert manifest["report_sha256"] == hashlib.sha256(published).hexdigest()
    if study == "uci350-holdout":
        for key in ("source_archive_sha256", "manifest_sha256", "booster_sha256", "policy_sha256"):
            assert manifest[key] == report[key]
        assert manifest["feature_contract"] == report["feature_order"]
    elif study.startswith("sba-"):
        assert manifest["dataset_sha256_in_generator_order"] == report["source_hashes"]
    else:
        assert manifest["dataset_sha256"] == report["sha256"]
        assert manifest["feature_contract"] == report["inputs"]


@pytest.mark.parametrize(("child", "parent", "fingerprint"), [
    ("sba-snapshot-queues", "sba-snapshot-revisions", "parent_audit_sha256"),
    ("sba-capacity-2022", "sba-holdout-2022", "parent_report_sha256"),
])
def test_followup_references_published_parent(child, parent, fingerprint):
    followup = json.loads((REPORTS / f"{child}.json").read_bytes())
    assert followup[fingerprint] == hashlib.sha256((REPORTS / f"{parent}.json").read_bytes()).hexdigest()
