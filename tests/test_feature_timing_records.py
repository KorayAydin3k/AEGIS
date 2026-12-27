"""The real records of the Feature Timing Catalog, held to every check that the examples are held to.

A green run says that the records are well formed, agree with each other and cite places that exist unchanged. It is no human
review, no approval and no statement about leakage. Which places need a person is what the admission command lists.
"""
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

# A result may only leave this list by a deliberate change here, next to the evidence that settles it.
NOT_ESTABLISHED = {
    "ftc:assessment:us-sba.7a-foia.terminmonths.availability-at-original-approval",
    "ftc:assessment:us-sba.7a-foia.terminmonths.availability-at-first-disbursement",
    *(f"ftc:assessment:us-sec.abs-ee.{company}.currentdelinquencystatus.availability-input-2026-{month}"
      for company in ("bridgecrest", "exeter") for month in ("06", "07", "08"))}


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


def test_an_open_availability_question_stays_open():
    assert {record["record_id"]: record["outcome"] for record in kind("assessment")
            if record["family"] == "point_in_time_availability"} == dict.fromkeys(NOT_ESTABLISHED, "not_established")


def test_nobody_is_said_to_have_reviewed_a_record():
    assert {record["reviewed_record"]["record_id"]: record["status"] for record in kind("review-record")
            } == dict.fromkeys(NOT_ESTABLISHED, "external_review_deferred")
