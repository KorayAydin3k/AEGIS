import pytest
from aegis import source_integrity as audit


def test_current_sources():
    audit.audit()


@pytest.mark.parametrize("name", [audit.RECORDER, "src/aegis/holdout.py",
                                   "benchmarks/auto_confirmation.py", "reports/sba-holdout-2022.json"])
def test_detect_drift(monkeypatch, name):
    original = audit.digest
    monkeypatch.setattr(audit, "digest", lambda path: "0" * 64 if str(path) == name else original(path))
    with pytest.raises(ValueError, match="mismatch"):
        audit.audit()


@pytest.mark.parametrize("field", ["historical_manifest_sha256", "report_sha256", "replay_checkout_head"])
def test_receipt_conflicts(field):
    receipt = audit.read(audit.RECEIPT)
    receipt[field] = "invalid"
    with pytest.raises(ValueError):
        audit.current_sba(audit.read(audit.HISTORY), receipt)


def test_missing_source_entry():
    receipt = audit.read(audit.RECEIPT)
    del receipt["replay_source_sha256"][audit.RECORDER]
    with pytest.raises(ValueError, match="inventory"):
        audit.current_sba(audit.read(audit.HISTORY), receipt)
