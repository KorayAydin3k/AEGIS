import gzip
import json
from pathlib import Path

import pytest

from aegis.taiwan_cards import FIELDS, IDENTITY, SNAPSHOT, report


def fixture(*rows):
    return ("\ufeff" + ",".join([*IDENTITY, *FIELDS.values()]) + "\n" + "\n".join(rows)).encode()


def test_published_snapshot_matches_report():
    result = report(gzip.decompress(SNAPSHOT.read_bytes()))
    assert result == json.loads(Path("reports/fsc45209-market.json").read_text())
    assert result["accepted_rows"] + result["excluded_rows"] == result["source_rows"]


def test_rows_with_ambiguous_keys_or_periods_are_excluded():
    raw = fixture("115,08,B,A,1,1,0", "115,08,B,A,2,2,0", "115115,0908,B,AA,11,11,0",
                  "115,09,B,A,3,2,100", "115,09,B,C,1,,2")
    result = report(raw)
    assert result["selected_observation_month"] == "2026-09"
    assert [row["institution"] for row in result["institutions"]] == ["A"]
    assert [issue["line"] for issue in result["issues"]] == [2, 3, 4, 6]
    assert result["institutions"][0]["revolving_balance"] == 100
    assert report(raw, "2026-08")["institutions"] == []


def test_missing_month_and_schema_fail():
    with pytest.raises(ValueError, match="absent"):
        report(fixture("115,09,B,A,0,0,0"), "2026-12")
    with pytest.raises(ValueError, match="header"):
        report(b"year,month\n")
