from io import BytesIO
from pathlib import Path
from urllib.error import URLError

import pytest

from aegis import audit


def customer(customer_id: int = 1, event: int = 0, **fields: int) -> dict:
    row = dict.fromkeys(audit.COLUMNS, 1)
    row.update(ID=customer_id, LIMIT_BAL=1000)
    row[audit.TARGET] = event
    row.update(fields)
    return row


def test_status_months_match_source():
    assert list(audit.STATUS_MONTH.items()) == [
        ("PAY_0", "2005-09"), ("PAY_2", "2005-08"), ("PAY_3", "2005-07"),
        ("PAY_4", "2005-06"), ("PAY_5", "2005-05"), ("PAY_6", "2005-04"),
    ]


def test_profile_distinguishes_unknown_codes_from_blanks():
    result = audit.profile([
        customer(1, 1, PAY_0=-2, PAY_2=0, EDUCATION=6, BILL_AMT1=-10),
        customer(2, 0, PAY_0=-1, LIMIT_BAL=0) | {"AGE": ""},
    ])
    assert result["observed_event_fraction"] == 0.5
    assert result["missing_by_column"]["AGE"] == 1
    assert result["missing_by_column"]["PAY_0"] == 0
    assert result["source_undocumented_codes"]["PAY_0"] == {"-2": 1}
    assert result["source_undocumented_codes"]["EDUCATION"] == {"6": 1}
    assert result["customers_with_any_undocumented_repayment_status"] == 1
    assert result["customers_with_any_negative_statement"] == 1
    assert result["customers_with_nonpositive_limit"] == 1


@pytest.mark.parametrize(("rows", "error"), [
    ([], "no customer"),
    ([customer(), customer()], "duplicate customer"),
    ([customer() | {"ID": ""}], "missing or duplicate"),
    ([customer(event=2)], "target must"),
    ([customer() | {audit.TARGET: None}], "target must"),
    ([customer() | {"AGE": 1.5}], "expected an integer"),
])
def test_invalid_rows(rows, error):
    with pytest.raises(ValueError, match=error):
        audit.profile(rows)


def test_changed_download_does_not_poison_cache(tmp_path, monkeypatch):
    archive = tmp_path / "data.zip"
    monkeypatch.setattr(audit, "urlopen", lambda *a, **kw: BytesIO(b"wrong bytes"))
    with pytest.raises(ValueError, match="SHA-256"):
        audit.load_archive(archive)
    assert not archive.exists()


def test_corrupt_cache_preserves_previous_report(tmp_path):
    archive = tmp_path / "source.zip"
    archive.write_bytes(b"changed input")
    output = tmp_path / "report.json"
    output.write_text("previous report")
    with pytest.raises(ValueError, match="SHA-256"):
        audit.run_audit(archive, output)
    assert output.read_text() == "previous report"


def test_download_failure_does_not_leave_cached_file(tmp_path, monkeypatch):
    def offline(*args, **kwargs):
        raise URLError("offline")
    monkeypatch.setattr(audit, "urlopen", offline)
    archive = tmp_path / "data.zip"
    with pytest.raises(URLError):
        audit.load_archive(archive)
    assert not archive.exists()
