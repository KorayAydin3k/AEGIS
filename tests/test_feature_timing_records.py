"""The real records of the Feature Timing Catalog, held to every check that the examples are held to.

A green run says that the records are well formed, agree with each other and cite places that exist unchanged. It is no human
review, no approval and no statement about leakage. Which places need a person is what the admission command lists.
"""
import json
import subprocess

import pytest

from test_feature_timing_semantics import RECORDS as EXAMPLES, ROOT, SCHEMAS

import feature_timing_admission as admission  # test_feature_timing_semantics puts benchmarks on the path
import feature_timing_semantics as semantics

FILES = sorted((ROOT / "catalog/feature-timing/records").glob("*.json"))
RECORDS, PROBLEMS = semantics._read(SCHEMAS, FILES)
CITED = {node["commit"] for record in RECORDS for _, node in semantics.nodes(record) if "file_sha256" in node}


def git(*words):
    return subprocess.run(["git", "-C", str(ROOT), *words], capture_output=True, text=True)


# Only a shallow copy may lack a cited commit. In a full copy a missing commit is a failure.
SHALLOW = (git("rev-parse", "--is-shallow-repository").stdout.strip() == "true"
           and any(git("cat-file", "-e", sha).returncode for sha in CITED))
UNREADABLE = {  # what the rules say of a cited file that they cannot read
    ("LOC-1", "the commit is not in this copy of the repository"), ("LABEL-1", "the cited label day cannot be read here")}

# A result may only change by a deliberate change here, next to the evidence for it.
RESULTS = dict.fromkeys((
    "ftc:assessment:us-sba.7a-foia.terminmonths.availability-at-original-approval",
    "ftc:assessment:us-sba.7a-foia.terminmonths.availability-at-first-disbursement",
    *(f"ftc:assessment:us-sec.abs-ee.{company}.currentdelinquencystatus.availability-input-2026-{month}"
      for company in ("bridgecrest", "exeter") for month in ("06", "07", "08")),
    "ftc:assessment:uci.350.limit-bal.availability"), "not_established") | dict.fromkeys((
    f"ftc:assessment:uci.350.{step}-readiness" for step in (
        "logistic.scaler", "xgboost.scaler", "logistic.model", "xgboost.model", "catboost.model")), "not_ready")


def kind(name):
    return [record for record in RECORDS if record["record_type"] == name]


def test_every_file_fits_the_schemas():
    assert RECORDS and CITED and PROBLEMS == []


def test_no_real_record_takes_the_name_of_an_example():
    assert {record["record_id"] for record in RECORDS} & set(EXAMPLES) == set()


def test_no_rule_refuses_a_record():
    stages = admission.check(RECORDS, ROOT)  # without trusted roles, because no record here needs one yet
    assert None not in stages.values()
    assert [item for found in stages.values() for item in found if item.outcome != "human_check"
            and not (SHALLOW and item.outcome == "not_checked" and (item.rule, item.reason) in UNREADABLE)] == []


@pytest.mark.skipif(SHALLOW, reason="a shallow copy lacks the commit that the records cite")
def test_every_cited_place_exists_unchanged_at_its_commit():
    assert {item.outcome for item in semantics.loc_1(RECORDS, ROOT)} == {"human_check"}


def test_no_result_changes_unnoticed():
    """An assessment without a result of its own points to the authoritative SBA document instead."""
    assert {record["record_id"]: record["outcome"] for record in kind("assessment") if "outcome" in record} == RESULTS
    assert {record["authority"] for record in kind("assessment") if "outcome" not in record} == {"external_reference"}


def test_every_official_term_is_the_one_in_the_cited_report():
    """An SBA assessment repeats terms such as potential_not_proven. The report is read here, so a shallow copy checks it too."""
    cited = [(term["term"], term["location"]) for record in kind("assessment") for term in record.get("source_terms", [])]
    assert {place["path"] for _, place in cited} == {"reports/sba-term-assessment.json"}
    report = json.loads((ROOT / "reports/sba-term-assessment.json").read_bytes())
    assert [term for term, _ in cited] == [semantics.resolve(report, place["json_pointer"]) for _, place in cited]


def test_no_usage_disappears():
    """How often each field is used by a model, a cohort rule or a report. A lost usage would hide a dependency."""
    pilots = {"us-sba.7a": 5, "us-sec.abs-ee": 15, "uci.350": 3}
    assert {pilot: sum(record["record_id"].startswith(f"ftc:feature-usage:{pilot}.") for record in kind("feature-usage"))
            for pilot in pilots} == pilots and len(kind("feature-usage")) == sum(pilots.values())


def test_the_uci_models_learn_from_an_outcome_after_the_decision():
    context, = [record for record in kind("decision-context") if record["record_id"].startswith("ftc:decision-context:uci.350.")]
    assert [context[name]["value"]["in"]["value"] for name in ("decision_time", "score_time", "outcome_window")
            ] == ["2005-09", "2005-09", "2005-10"]
    assert {record["record_id"].removeprefix("ftc:learned-transformation:uci.350."): record["label_use"]
            for record in kind("learned-transformation")} == {
        "logistic.scaler": "no_labels", "xgboost.scaler": "no_labels", "logistic.fitted-model": "uses_labels",
        "xgboost.fitted-model": "uses_labels", "catboost.fitted-model": "uses_labels"}


def test_nobody_is_said_to_have_reviewed_a_record():
    assert sorted((record["reviewed_record"]["record_id"], record["status"], record["visible_notice"])
                  for record in kind("review-record")) == sorted(
        (name, "external_review_deferred", "The two-person external review is deferred. Nobody has independently reviewed this "
         "assessment.") for name in RESULTS)
