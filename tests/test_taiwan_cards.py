import gzip
import json
from pathlib import Path

import pytest

from aegis.taiwan_cards import FIELDS, IDENTITY, report_with_months


def fixture(*rows):
    return ("\ufeff" + ",".join([*IDENTITY, *FIELDS.values()]) + "\n" + "\n".join(rows)).encode()


def test_published_snapshot_matches_report():
    with gzip.open(Path("data/reference/fsc45209.csv.gz"), 'rb') as f:
        raw = f.read()
    result_dict, _ = report_with_months(raw)
    expected_dict = json.loads(Path("reports/fsc45209-market.json").read_bytes().decode("utf-8"))
    assert result_dict == expected_dict
    assert result_dict["accepted_rows"] + result_dict["excluded_rows"] == result_dict["source_rows"]
    assert result_dict["source"] == "https://data.gov.tw/dataset/45209"
    assert result_dict["license"] == "Open Government Data License, version 1.0"


def test_rows_with_ambiguous_keys_or_periods_are_excluded():
    raw = fixture("115,08,B,A,1,1,0", "115,08,B,A,2,2,0", "115115,0908,B,AA,11,11,0",
                  "115,09,B,A,3,2,100", "115,09,B,C,1,,2")
    result_dict, _ = report_with_months(raw)
    assert result_dict["selected_observation_month"] == "2026-09"
    assert [row["institution"] for row in result_dict["institutions"]] == ["A"]
    assert [issue["line"] for issue in result_dict["issues"]] == [2, 3, 4, 6]
    assert result_dict["institutions"][0]["revolving_balance"] == 100
    assert report_with_months(raw, "2026-08")[0]["institutions"] == []


def test_missing_month_and_schema_fail():
    with pytest.raises(ValueError, match="absent"):
        report_with_months(fixture("115,09,B,A,0,0,0"), "2026-12")[0]
    with pytest.raises(ValueError, match="header"):
        report_with_months(b"year,month\n")[0]
