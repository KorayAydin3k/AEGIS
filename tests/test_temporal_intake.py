from datetime import date

import pytest

from aegis.temporal_intake import audit

HEADER = "account_key,score_date,inputs_available_on,outcome_month,label_finalized_on\n"
ROW = "a,2024-12-31,2024-12-31,2025-01,2025-01-31\n"


def test_final_and_pending(tmp_path):
    path = tmp_path / "metadata.csv"
    path.write_text(HEADER + ROW + "b,2024-12-31,2024-12-20,2025-01,\n")
    assert audit(path, date(2025, 2, 1))["outcome_months"] == {"2025-01": {"accounts": 2, "final_labels": 1}}


@pytest.mark.parametrize("rows", [ROW * 2, ROW.replace(",2024-12-31,2025", ",2025-01-01,2025"),
                                  ROW.replace("2025-01-31", "2025-02-02"),
                                  ROW.replace("2025-01-31", "2025-01-01"),
                                  ROW.replace(",2025-01,", ",2025-02,"),
                                  "a,2005-09-30,2005-09-30,2005-10,2005-10-31\n"])
def test_reject_invalid_timing_or_duplicates(tmp_path, rows):
    path = tmp_path / "metadata.csv"
    path.write_text(HEADER + rows)
    with pytest.raises(ValueError, match="line"):
        audit(path, date(2025, 2, 1))


def test_repeated_accounts_count_once_across_months(tmp_path):
    path = tmp_path / "metadata.csv"
    path.write_text(HEADER + ROW +
                    "a,2025-01-31,2025-01-31,2025-02,\n"
                    "b,2025-01-31,2025-01-31,2025-02,\n"
                    "a,2025-02-28,2025-02-28,2025-03,\n")
    report = audit(path, date(2025, 2, 28))
    assert report["unique_accounts"] == 2
    assert report["accounts_in_multiple_score_months"] == 1
    assert sum(m["accounts"] for m in report["outcome_months"].values()) == 4
