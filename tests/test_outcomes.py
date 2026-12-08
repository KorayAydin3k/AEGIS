import pytest
from pydantic import ValidationError

from aegis.api import MODEL_ID
from aegis.outcomes import FinalOutcome, SavedPrediction, next_month, read_records, reconcile


def score(key="a", p=.8, month="2024-12", cohort="fsc-taiwan-2005"):
    return SavedPrediction(prediction_id=key, score_month=month, model_id=MODEL_ID, cohort_id=cohort, default_probability=p)


def label(key="a", y=1, month="2025-01"):
    return FinalOutcome(prediction_id=key, outcome_month=month, event=y)


def test_reordered_join_month_rollover_and_threshold_ties():
    rows = reconcile([score(), score("b", .2), score("c", .4, "2025-01")],
                     [label("b", 0), label()], "2025-01", .8)["cohorts"]
    assert next_month("2024-12") == "2025-01"
    assert rows[0]["status"] == "complete"
    assert rows[0]["metrics"]["roc_auc"] == rows[0]["metrics"]["recall"] == 1
    assert rows[0]["metrics"]["reviewed"] == 1
    assert rows[1]["status"] == "awaiting_horizon" and rows[1]["metrics"] is None


def test_missing_labels_are_counted_without_estimating_performance():
    row, = reconcile([score(), score("b")], [label()], "2025-01", .5)["cohorts"]
    assert (row["status"], row["matched_final_outcomes"], row["metrics"]) == ("incomplete", 1, None)


@pytest.mark.parametrize("event", [0, 1])
def test_single_class_is_reportable(event):
    row, = reconcile([score()], [label(y=event)], "2025-01", .5)["cohorts"]
    m = row["metrics"]
    assert m["roc_auc"] is None and m["average_precision"] is None
    assert m["brier_score"] == pytest.approx((event - .8) ** 2)
    assert m["recall"] == (1 if event else None)


@pytest.mark.parametrize("preds,labels,cutoff", [
    ([score(), score()], [], "2025-01"), ([score()], [label(), label()], "2025-01"),
    ([score()], [label("b")], "2025-01"), ([score()], [label(month="2025-02")], "2025-02"),
    ([score()], [label()], "2024-12"), ([score()], [], "2024-11"), ([], [], "2025-01"),
])
def test_bad_joins_or_snapshot_fail(preds, labels, cutoff):
    with pytest.raises(ValueError):
        reconcile(preds, labels, cutoff, .5)


def test_invalid_input_has_line_number(tmp_path):
    path = tmp_path / "outcomes.jsonl"
    path.write_text(label().model_dump_json() + '\n{"event": false}')
    with pytest.raises(ValueError, match="line 2"):
        list(read_records(path, FinalOutcome))
    with pytest.raises(ValidationError):
        score(month="2025-13")


def test_cohort_identifier_is_reported_for_each_score_month():
    row, = reconcile([score(key="a", month="2025-01")], [label(key="a", y=1, month="2025-02")],
                     "2025-02", .8)["cohorts"]
    assert row["cohort_id"] == "fsc-taiwan-2005"
    assert row["score_month"] == "2025-01" and row["outcome_month"] == "2025-02"


def test_predictions_require_a_cohort_identifier():
    with pytest.raises(ValidationError):
        SavedPrediction(prediction_id="a", score_month="2024-12", model_id=MODEL_ID, default_probability=.8)


def test_one_score_month_cannot_mix_cohorts():
    with pytest.raises(ValueError, match="cohort"):
        reconcile([score("a"), score("b", cohort="uci350-2005")], [label("a"), label("b")], "2025-01", .5)
