"""Phase 2C of the Feature Timing Catalog: do the review records support what they say about reviews and approvals?

Everything here is synthetic. No real person has reviewed anything, and no test says so.
"""
import copy
import json
import subprocess
import sys

import pytest

from test_feature_timing_semantics import CASES, FIXTURES, LINKS, RECORDS, ROOT, SCHEMAS, VALID, changed, edited, load, ref
from test_feature_timing_availability import NEW, PHASE_2B, needs_history

import feature_timing_availability as availability
import feature_timing_catalog as catalog
import feature_timing_reviews as reviews
import feature_timing_semantics as semantics

ASSESSMENT, ACCESS = "ftc:assessment:example.balance.availability", "ftc:evidence-record:example.access-1"
CLAIM, PROTOCOL = "ftc:temporal-claim:example.balance.available", "ftc:evidence-record:example.study-protocol"
FIRST, SECOND, APPROVAL, PENDING, SINGLE = (
    f"ftc:review-record:example.{name}" for name in ("review-1", "review-2", "approval", "approval-pending", "approval-single"))
PREPARER, OWNER, ANN, BOB, CEM = ("contributor-001", "project-owner-001", "independent-reviewer-001",
                                  "independent-reviewer-002", "independent-reviewer-003")
VERIFIER = "external-verifier-001"  # made the independent checks of the synthetic evidence
ROLES = {PREPARER: ["preparer"], OWNER: ["project_owner"]} | {
    name: ["independent_reviewer"] for name in (ANN, BOB, CEM, VERIFIER)}
AT_REVIEWS = "$.approval.external_review"
AT_FIRST, AT_SECOND = (f"{AT_REVIEWS}.independent_reviews[{position}]" for position in (0, 1))
OTHERS = [record for record in [*RECORDS.values(), *PHASE_2B.values()] if record["record_type"] != "review-record"]


def pin(record):
    return ref(record, record_sha256=catalog.record_sha256(SCHEMAS, record))


def by(name):
    """The fields of a record that this person signs and writes."""
    person = {"actor_id": name, "actor_type": "person"}
    return {"actor": person, "prepared_by": person}


def judged(*records, roles=ROLES):
    """The findings for these records among all others that are no reviews. A record replaces one with the same id."""
    for record in records:
        assert catalog.structural_issues(SCHEMAS, record) == []
    whole = {record["record_id"]: record for record in [*OTHERS, *records]}
    return reviews.judge(list(whole.values()), roles)


def found(rule, *records, roles=ROLES):
    """What one rule finds: the record, the place, the outcome and the reason."""
    return [(item.record, item.path, item.outcome, item.reason) for item in judged(*records, roles=roles) if item.rule == rule]


def failing(findings):
    return [item for item in findings if item[2] != "human_check"]


# REV-4: is the reviewer someone else than those who made the record and what it rests on?

PREPARED = "the reviewer prepared the record"
OTHER_PREPARER = "the review names another preparer than the record"
OF_ORGANIZATION = "an organization prepared the record, so independence is not shown"
MADE_PART = "the reviewer made part of what the record relies on"
PART_OF_ORGANIZATION = "an organization prepared part of what the record relies on, so a person has to say who made it"
ORGANIZATION = {"actor_id": "org-aegis", "actor_type": "organization"}


def review(record=None, name=ANN, id="new-review", **fields):
    """A finished independent review of a record, the approved assessment unless another one is given."""
    record = record or RECORDS[ASSESSMENT]
    base = edited(FIRST, record_id=f"ftc:review-record:example.{id}", reviewed_record=pin(record)) | by(name)
    if record["prepared_by"]["actor_type"] == "person":
        base["independence"]["preparer_id"] = record["prepared_by"]["actor_id"]
    return base | copy.deepcopy(fields)


def objection(record=None, name=CEM, id="objection", **fields):
    return review(record, name, id, **{"status": "reviewed_with_unresolved_disagreement", "disagreement": "Invented."} | fields)


def made_by(record_id, name):
    return edited(record_id, prepared_by={"actor_id": name, "actor_type": "person"} if name[:4] != "org-" else ORGANIZATION)


def test_rev_4_accepts_a_reviewer_who_made_nothing_of_the_record():
    assert found("REV-4", RECORDS[FIRST], RECORDS[SECOND]) == []


def test_rev_4_refuses_the_preparer_as_reviewer():
    item = review(name=PREPARER)
    assert found("REV-4", item) == [(item["record_id"], "$.actor", "error", PREPARED)]


def test_rev_4_refuses_a_reviewer_who_states_elsewhere_to_have_prepared_the_record():
    prepared = {name: value for name, value in review(id="prepared", status="prepared", actor_role="preparer").items()
                if name not in ("independence", "own_check", "review_process")}
    item = review()
    assert found("REV-4", item, prepared) == [(item["record_id"], "$.actor", "error", PREPARED)]


def test_rev_4_refuses_a_review_that_names_another_preparer():
    item = review()
    item["independence"]["preparer_id"] = "contributor-002"
    assert found("REV-4", item) == [(item["record_id"], "$.independence.preparer_id", "error", OTHER_PREPARER)]


@pytest.mark.parametrize("record_id", [CLAIM, ACCESS])
def test_rev_4_refuses_a_reviewer_who_prepared_the_claim_or_evidence_behind_the_record(record_id):
    item = review()
    assert found("REV-4", item, made_by(record_id, ANN)) == [(item["record_id"], "$.actor", "not_established", MADE_PART)]


def test_rev_4_refuses_a_reviewer_who_made_the_check_behind_the_record():
    checked = edited(ACCESS, {"/verification/verifier/value/actor_id": ANN})
    item, own = review(), review(checked, id="review-of-evidence")
    assert found("REV-4", item, own, checked) == [
        (record["record_id"], "$.actor", "not_established", MADE_PART) for record in (item, own)]


def successor(record, name=PREPARER, id="successor", relation="correction", **fields):
    """A record with an id of its own that replaces another one."""
    kind = record["record_id"].split(":")[1]
    return copy.deepcopy(record) | {
        "record_id": f"ftc:{kind}:example.{id}", "prepared_by": {"actor_id": name, "actor_type": "person"},
        "supersedes": {"record": pin(record), "relation": relation, "reason": "Invented."}} | fields


def test_rev_4_refuses_a_reviewer_who_prepared_an_earlier_version():
    old = made_by(ASSESSMENT, ANN)
    middle = successor(old, id="middle")
    last = successor(middle, id="last")
    item = review(last)
    assert found("REV-4", old, middle, last, item) == [(item["record_id"], "$.actor", "not_established", MADE_PART)]


@pytest.mark.parametrize("record_id", [PROTOCOL, "ftc:source-field:example.balance", "ftc:decision-context:example.decision"])
def test_rev_4_does_not_count_an_unrelated_contribution(record_id):
    """The assessment does not rest on these. The protocol only says who checked the evidence."""
    assert found("REV-4", review(), made_by(record_id, ANN)) == []


def test_rev_4_does_not_count_evidence_that_only_contradicts_the_record():
    against = made_by(ACCESS, ANN)
    evidence = edited(PROTOCOL, consistency="conflicting", conflicts_with=[ref(against)])
    assert found("REV-4", evidence, against, review(evidence)) == []


def test_rev_4_does_not_show_independence_from_an_organization():
    record = made_by(ASSESSMENT, "org-aegis")
    item = review(record)
    assert found("REV-4", record, item) == [(item["record_id"], "$.independence", "not_established", OF_ORGANIZATION)]


def test_rev_4_does_not_punish_an_objection_to_a_record_of_an_organization():
    record = made_by(ASSESSMENT, "org-aegis")
    assert found("REV-4", record, objection(record)) == []
    assert found("REV-4", made_by(ACCESS, "org-aegis"), objection()) == []


def test_rev_4_does_not_count_a_claim_that_an_assessment_names_without_resting_on_it():
    named = made_by(CLAIM, ANN) | {"record_id": "ftc:temporal-claim:example.named"}
    assessment = edited(ASSESSMENT, temporal_claims=[*RECORDS[ASSESSMENT]["temporal_claims"], ref(named)])
    assert found("REV-4", assessment, named, review(assessment)) == []


def test_rev_4_leaves_the_part_of_an_organization_to_a_person():
    item = review()
    assert found("REV-4", made_by(ACCESS, "org-aegis"), item) == [
        (item["record_id"], "$.independence", "human_check", PART_OF_ORGANIZATION)]


def approval(*cited, record=None, id="new-approval", process=None, state="completed", name=OWNER, **fields):
    """An approval by the project owner that cites these reviews. Unless said otherwise, their process is one of two people."""
    process = process or cited[0]["review_process"]
    external = {"process": process, "state": state} | ({"independent_reviews": [pin(item) for item in cited]} if cited else {})
    notice = {} if state == "completed" else {"visible_notice": "Invented notice."}
    return edited(APPROVAL, record_id=f"ftc:review-record:example.{id}", reviewed_record=pin(record or RECORDS[ASSESSMENT]),
                  approval=RECORDS[APPROVAL]["approval"] | {"external_review": external}) | by(name) | notice | fields


def test_rev_4_shows_that_an_owner_approved_a_record_of_their_own():
    record = made_by(ASSESSMENT, OWNER)
    item = approval(review(record), review(record, BOB, "b"), record=record)
    assert found("REV-4", record, item) == [
        (item["record_id"], "$.actor", "human_check",
         "the owner approved a record of their own; that is no independent review")]


def test_rev_4_shows_that_nobody_answers_for_an_approved_record_of_an_organization():
    record = made_by(ASSESSMENT, "org-aegis")
    item = approval(review(record), review(record, BOB, "b"), record=record)
    assert found("REV-4", record, item) == [
        (item["record_id"], "$.reviewed_record", "human_check",
         "an organization prepared the approved record; whether a person answers for it needs a person")]


def test_rev_4_does_not_fail_when_the_reviewed_record_is_missing():
    item = review() | {"reviewed_record": pin(RECORDS[ASSESSMENT]) | {"record_id": "ftc:assessment:example.nowhere"}}
    assert judged(item) == []


# REV-5: who owns the project? Only the trusted roles can say so.

IS_OWNER = "the reviewer is a project owner"
NO_OWNER = "the trusted roles do not name this person as a project owner"
UNKNOWN_ROLE = "the trusted roles do not know this person"
NO_ROLES = "no trusted roles were given, so nobody is known as a project owner or as someone else"


def test_rev_5_accepts_a_known_reviewer_and_the_known_owner():
    assert found("REV-5", *map(RECORDS.get, (FIRST, SECOND, APPROVAL))) == []


def test_rev_5_refuses_a_project_owner_as_reviewer():
    item = review(name=OWNER)
    assert found("REV-5", item) == [(item["record_id"], "$.actor", "error", IS_OWNER)]


def test_rev_5_knows_an_owner_whose_id_does_not_say_so():
    roles = ROLES | {ANN: ["independent_reviewer", "project_owner"]}
    assert found("REV-5", review(), roles=roles)[0][2:] == ("error", IS_OWNER)


def test_rev_5_takes_no_owner_from_the_beginning_of_an_id():
    item = review(name="project-owner-002")
    assert found("REV-5", item) == [(item["record_id"], "$.actor", "human_check", UNKNOWN_ROLE)]
    assert found("REV-5", item, roles=ROLES | {"project-owner-002": ["independent_reviewer"]}) == []


def test_rev_5_takes_no_owner_from_what_a_record_says():
    """Bob calls himself the owner in an approval. That makes Bob neither the owner nor a wrong reviewer."""
    one, two = review(), review(name=BOB, id="b")
    item = approval(one, two, name=BOB)
    assert found("REV-5", one, two, item) == [(item["record_id"], "$.actor", "error", NO_OWNER)]


def test_rev_5_leaves_an_approval_by_an_unknown_person_to_a_person():
    item = approval(RECORDS[FIRST], RECORDS[SECOND], name="project-owner-002")
    assert found("REV-5", item) == [(item["record_id"], "$.actor", "human_check", UNKNOWN_ROLE)]


def test_rev_5_is_not_checked_without_trusted_roles():
    one, item = review(), approval(RECORDS[FIRST], RECORDS[SECOND])
    assert found("REV-5", one, item, roles=None) == [
        (record["record_id"], "$.actor", "not_checked", NO_ROLES) for record in (item, one)]


# REV-6: did the one who reviewed or approved also write the record?

SOMEONE = {"prepared_by": {"actor_id": PREPARER, "actor_type": "person"}}


def test_rev_6_accepts_a_review_and_an_approval_written_by_their_actors():
    assert found("REV-6", *map(RECORDS.get, (FIRST, SECOND, APPROVAL))) == []


@pytest.mark.parametrize("make", [review, objection])
def test_rev_6_refuses_a_review_that_someone_else_wrote(make):
    item = make(**SOMEONE)
    assert found("REV-6", item) == [(item["record_id"], "$.prepared_by", "not_established", "someone else wrote the review")]


@pytest.mark.parametrize("writer", [SOMEONE, {"prepared_by": ORGANIZATION}], ids=["person", "organization"])
def test_rev_6_does_not_take_an_approval_that_someone_else_wrote_for_that_of_the_owner(writer):
    item = approval(RECORDS[FIRST], RECORDS[SECOND], **writer)
    assert found("REV-6", item) == [
        (item["record_id"], "$.prepared_by", "human_check",
         "someone else wrote the approval; whether the owner gave it needs a person")]


# REV-1: is every review that an approval cites in the catalog?

MISSING = "the cited review is not in the catalog as cited"


def test_rev_1_accepts_reviews_that_are_in_the_catalog_as_cited():
    assert found("REV-1", *map(RECORDS.get, (FIRST, SECOND, APPROVAL, PENDING, SINGLE))) == []


def test_rev_1_refuses_a_review_that_is_not_in_the_catalog():
    assert found("REV-1", RECORDS[FIRST], RECORDS[APPROVAL]) == [(APPROVAL, AT_SECOND, "not_established", MISSING)]


def test_rev_1_refuses_a_review_that_is_not_the_one_that_was_cited():
    changed_later = edited(SECOND, notes="Changed after the approval.")
    assert found("REV-1", RECORDS[FIRST], changed_later, RECORDS[APPROVAL]) == [
        (APPROVAL, AT_SECOND, "not_established", MISSING)]


# REV-2: is the review about exactly the approved record, in the same process?

ELSEWHERE = "the review is about another record or version"
OTHER_PROCESS = "the review belongs to another process"
MADE_FOR_OTHER = "the review was made for another process, so it does not count before a person has judged it"
REPLACED_RECORD = "the approved record was replaced; the approval does not cover the newer one"


def process(name="example.consistency-1", kind="two_person_consistency"):
    return {"process_id": name, "kind": kind}


ALONE = process("example.single-1", "single_independent_review")


def test_rev_2_accepts_reviews_of_the_approved_version_in_the_same_process():
    assert found("REV-2", *map(RECORDS.get, (FIRST, SECOND, APPROVAL, PENDING))) == []


@pytest.mark.parametrize("field, value", [("record_id", "ftc:assessment:example.other"), ("record_sha256", "cd" * 32)])
def test_rev_2_refuses_a_review_of_another_record_or_content(field, value):
    other = review(name=BOB, id="b")
    other["reviewed_record"][field] = value
    item = approval(RECORDS[FIRST], other)
    assert found("REV-2", RECORDS[FIRST], other, item) == [(item["record_id"], AT_SECOND, "not_established", ELSEWHERE)]


def test_rev_2_refuses_a_review_of_the_version_before_the_approved_one():
    new = successor(RECORDS[ASSESSMENT])
    one, two = review(), review(new, BOB, "b")
    item = approval(one, two, record=new)
    assert found("REV-2", new, one, two, item) == [(item["record_id"], AT_FIRST, "not_established", ELSEWHERE)]


@pytest.mark.parametrize("other", [process("example.consistency-2"), process(kind="single_independent_review"), ALONE])
def test_rev_2_refuses_a_review_of_another_process_in_a_process_of_two_people(other):
    two = review(name=BOB, id="b", review_process=other)
    item = approval(RECORDS[FIRST], two)
    assert found("REV-2", RECORDS[FIRST], two, item) == [(item["record_id"], AT_SECOND, "not_established", OTHER_PROCESS)]


def test_rev_2_leaves_a_borrowed_review_in_a_process_of_one_person_to_a_person():
    """The approved example cites a review that was written for the process of two people."""
    assert found("REV-2", RECORDS[FIRST], RECORDS[SINGLE]) == [(SINGLE, AT_FIRST, "human_check", MADE_FOR_OTHER)]


def test_rev_2_shows_that_the_approved_record_was_replaced():
    new = successor(RECORDS[ASSESSMENT])
    assert found("REV-2", new, *map(RECORDS.get, (FIRST, SECOND, APPROVAL))) == [
        (APPROVAL, "$.reviewed_record", "human_check", REPLACED_RECORD)]


# REV-7: was the review finished, current and earlier than the approval? All times are only stated.

UNFINISHED = "the cited record is no finished review"
REPLACED = "the review has been replaced"
TOO_LATE = "the review is later than the approval"
SAME_TIME = "it is not certain that the review came first"
OLDER = "the record is older than the one that it is about"
SAME_AS_RECORD = "it is not certain that the review came after the record"
ONLY_STATED = "the stated times are in order; whether they are true needs a person"
IN_ORDER = ("$.created_at", "human_check", ONLY_STATED)


def test_rev_7_accepts_the_order_but_not_as_proven():
    assert found("REV-7", *map(RECORDS.get, (FIRST, SECOND, APPROVAL))) == [(APPROVAL, *IN_ORDER)]


@pytest.mark.parametrize("time, answer", [
    ("2030-04-05T08:00:01Z", ("error", TOO_LATE)), ("2030-04-05T08:00:00Z", ("indeterminate", SAME_TIME))])
def test_rev_7_refuses_a_review_that_is_not_earlier_than_the_approval(time, answer):
    two = review(name=BOB, id="b", created_at=time)
    item = approval(two, RECORDS[FIRST])
    assert failing(found("REV-7", RECORDS[FIRST], two, item)) == [(item["record_id"], AT_FIRST, *answer)]


@pytest.mark.parametrize("time, answer", [
    ("2030-04-01T07:59:59Z", ("error", OLDER)), ("2030-04-01T08:00:00Z", ("indeterminate", SAME_AS_RECORD))])
def test_rev_7_refuses_a_review_that_is_not_later_than_the_record(time, answer):
    item = review(created_at=time)
    assert found("REV-7", item) == [(item["record_id"], "$.created_at", *answer)]
    whole = approval(item, process=process(), state="pending")
    assert (whole["record_id"], *IN_ORDER) not in found("REV-7", item, whole)


def test_rev_7_refuses_an_approval_that_is_older_than_the_record():
    item = approval(process=process(), state="pending", created_at="2030-03-01T08:00:00Z")
    assert found("REV-7", item) == [(item["record_id"], "$.created_at", "error", OLDER)]


def test_rev_7_accepts_a_deferral_written_together_with_the_record():
    deferral = RECORDS["ftc:review-record:auto.zero-filled.availability.deferred"]
    assert deferral["created_at"] == RECORDS[deferral["reviewed_record"]["record_id"]]["created_at"]
    assert judged(deferral) == []


def test_rev_7_refuses_an_objection_and_an_approval_as_review():
    against, other = objection(), approval(RECORDS[FIRST], RECORDS[SECOND], id="other")
    item = approval(against, other, created_at="2030-04-06T08:00:00Z")
    assert failing(found("REV-7", RECORDS[FIRST], RECORDS[SECOND], against, other, item)) == [
        (item["record_id"], place, "not_established", UNFINISHED) for place in (AT_FIRST, AT_SECOND)]
    assert len(found("REV-2", RECORDS[FIRST], RECORDS[SECOND], against, other, item)) == 0


def test_rev_7_refuses_a_review_that_has_been_replaced():
    new = review(name=BOB, id="b", created_at="2030-04-04T08:00:00Z", supersedes={
        "record": pin(RECORDS[SECOND]), "relation": "correction", "reason": "Invented."})
    assert failing(found("REV-7", RECORDS[FIRST], RECORDS[SECOND], RECORDS[APPROVAL], new)) == [
        (APPROVAL, AT_SECOND, "not_established", REPLACED)]


# REV-3: are two different reviewers left, and for a process of one person (REV-1, REV-4) one?

IDS_DIFFER = "the ids differ; whether they are two independent people needs a person"
TOO_FEW = "fewer than two different reviewers are left, so the process is still pending"
TO_JUDGE = "too few reviews count before a person has judged the others, so the process is still pending"
NONE_LEFT = "no review is left, so the process is still pending"
ONE_PERSON = "whether the reviewer is an independent person needs a person"


def alone(**fields):
    return review(id="alone", review_process=ALONE, **fields)


def test_rev_3_leaves_two_different_ids_to_a_person():
    """One person behind two ids looks the same as two people. No program can disprove that, so the result is never more."""
    assert found("REV-3", *map(RECORDS.get, (FIRST, SECOND, APPROVAL))) == [(APPROVAL, AT_REVIEWS, "human_check", IDS_DIFFER)]


def test_rev_3_refuses_two_reviews_by_the_same_person():
    one, two = review(), review(id="again", created_at="2030-04-03T08:00:00Z")
    item = approval(one, two)
    assert found("REV-3", one, two, item) == [(item["record_id"], AT_REVIEWS, "not_established", TOO_FEW)]


def test_rev_3_accepts_a_third_person_beside_two_reviews_by_the_same_person():
    cited = [review(), review(id="again", created_at="2030-04-03T08:00:00Z"), review(name=CEM, id="c")]
    item = approval(*cited)
    assert found("REV-3", *cited, item) == [(item["record_id"], AT_REVIEWS, "human_check", IDS_DIFFER)]


@pytest.mark.parametrize("fields", [
    SOMEONE, {"created_at": "2030-04-06T08:00:00Z"}, {"created_at": "2030-03-01T08:00:00Z"},
    {"review_process": process("example.consistency-2")},
    {"status": "reviewed_with_unresolved_disagreement", "disagreement": "Invented."}, by(OWNER), by(PREPARER)],
    ids=["REV-6", "after the approval", "before the record", "REV-2", "unfinished", "REV-5", "REV-4"])
def test_rev_3_does_not_count_a_review_that_another_rule_refuses(fields):
    one, two = review(), review(name=BOB, id="b", **fields)
    item = approval(one, two)
    assert found("REV-3", one, two, item) == [(item["record_id"], AT_REVIEWS, "not_established", TOO_FEW)]


@pytest.mark.parametrize("cited", [[], [FIRST]])
def test_rev_3_leaves_a_pending_process_pending(cited):
    item = approval(*map(RECORDS.get, cited), process=process(), state="pending")
    assert found("REV-3", *map(RECORDS.get, cited), item) == []


def test_rev_3_does_not_count_a_review_that_needs_a_person():
    one, two = review(), review(name="independent-reviewer-009", id="unknown")
    item = approval(one, two)
    assert found("REV-3", one, two, item) == [(item["record_id"], AT_REVIEWS, "human_check", TO_JUDGE)]
    without_roles = found("REV-3", *map(RECORDS.get, (FIRST, SECOND, APPROVAL)), roles=None)
    assert without_roles == [(APPROVAL, AT_REVIEWS, "human_check", TO_JUDGE)]


def test_a_process_of_one_person_needs_no_second_reviewer():
    one = alone()
    item = approval(one)
    assert found("REV-3", one, item) == found("REV-1", one, item) == []
    assert found("REV-4", one, item) == [(item["record_id"], AT_REVIEWS, "human_check", ONE_PERSON)]


def test_a_process_of_one_person_needs_one_review_that_counts():
    one = alone(**SOMEONE)
    item = approval(one)
    assert found("REV-1", one, item) == [(item["record_id"], AT_REVIEWS, "not_established", NONE_LEFT)]


def test_a_borrowed_review_does_not_complete_a_process_of_one_person():
    assert found("REV-4", RECORDS[FIRST], RECORDS[SINGLE]) == [(SINGLE, AT_REVIEWS, "human_check", TO_JUDGE)]


def test_one_review_never_completes_a_process_of_two_people():
    """The schema refuses one review as complete. A review of a process of one person does not become the second one."""
    one, two = review(), review(name=BOB, id="b", review_process=ALONE)
    item = approval(one, two)
    assert found("REV-3", one, two, item) == [(item["record_id"], AT_REVIEWS, "not_established", TOO_FEW)]
    short = approval(one, process=process())
    assert catalog.structural_issues(SCHEMAS, short) != []


# REV-8: does an objection still stand against the record, an earlier or a later version of it?

STANDS = "an open objection stands in this process"
STANDS_ELSEWHERE = "an open objection stands against this record or another version of it"
MAYBE_CLOSED = "whether the objection was closed needs a person"
IS_OPEN = "the objection is open"
NOT_THEIRS = "only the one who objected can replace an objection"


def closing(old, record=None, name=CEM, id="closing", time="2030-04-04T08:00:00Z", make=review, **fields):
    """A later record in place of an objection, by default the finished review of the one who objected."""
    return make(record, name, id, created_at=time, supersedes={
        "record": pin(old), "relation": "replacement", "reason": "Invented."}, **fields)


def on_approval(*records, item=RECORDS[APPROVAL]):
    """What REV-8 finds about the approved approval of two people beside these records, without the place."""
    findings = found("REV-8", RECORDS[FIRST], RECORDS[SECOND], *records, item)
    assert all(path == AT_REVIEWS for record, path, *_ in findings if record == item["record_id"])
    return [(outcome, reason) for record, _, outcome, reason in findings if record == item["record_id"]]


def test_rev_8_finds_nothing_without_an_objection():
    assert on_approval() == []


def changes(**fields):
    base = objection(**fields)
    del base["disagreement"]
    return base | {"status": "changes_requested", "requested_changes": ["Invented."]}


@pytest.mark.parametrize("against", [
    objection(), changes(), objection(**SOMEONE), objection(created_at="2030-04-06T08:00:00Z")],
    ids=["disagreement", "changes", "written by someone else", "after the approval"])
def test_rev_8_refuses_a_completed_review_with_an_open_objection(against):
    assert on_approval(against) == [("not_established", STANDS)]


def asked_by_the_owner():
    return {name: value for name, value in changes(id="request", name=OWNER).items()
            if name not in ("independence", "own_check", "review_process")} | {"actor_role": "project_owner"}


def test_rev_8_does_not_close_a_request_of_the_owner_by_an_approval():
    """An approval is no review, so the request stays visible for a person."""
    request = asked_by_the_owner()
    item = approval(RECORDS[FIRST], RECORDS[SECOND], supersedes=closing(request)["supersedes"])
    assert on_approval(request, item=item) == [("human_check", STANDS_ELSEWHERE)]
    assert found("REV-8", request, item)[-1] == (request["record_id"], "$.status", "human_check", IS_OPEN)


def test_rev_8_lists_every_open_objection_also_without_an_approval():
    """That holds for the requests of the owner too, which have no process."""
    request, against = asked_by_the_owner(), objection()
    assert found("REV-8", against, request) == [
        (item["record_id"], "$.status", "human_check", IS_OPEN) for item in (against, request)]


def test_rev_8_accepts_an_objection_that_its_author_closed():
    against = objection()
    assert found("REV-8", RECORDS[FIRST], RECORDS[SECOND], RECORDS[APPROVAL], against, closing(against)) == []


@pytest.mark.parametrize("name", [PREPARER, OWNER, ANN])
def test_rev_8_does_not_let_another_person_close_an_objection(name):
    against = objection()
    other = closing(against, name=name)
    assert on_approval(against, other) == [("not_established", STANDS)]
    assert (other["record_id"], "$.supersedes.record", "error", NOT_THEIRS) in found("REV-8", against, other)


def test_rev_8_does_not_let_a_deferral_or_an_approval_replace_an_objection():
    against = objection()
    other = approval(RECORDS[FIRST], RECORDS[SECOND], id="other", state="pending",
                     supersedes=closing(against)["supersedes"], created_at="2030-04-04T08:00:00Z")
    assert on_approval(against, other) == [("not_established", STANDS)]
    assert (other["record_id"], "$.supersedes.record", "error", NOT_THEIRS) in found("REV-8", against, other)


@pytest.mark.parametrize("fields", [
    {"review_process": process("example.consistency-2")}, SOMEONE, {"time": "2030-04-03T08:00:00Z"},
    {"time": "2030-04-02T08:00:00Z"}, {"record": RECORDS["ftc:assessment:auto.zero-filled.availability"]}],
    ids=["another process", "written by someone else", "same time", "earlier", "another record"])
def test_rev_8_does_not_close_an_objection_with_a_review_that_does_not_answer_it(fields):
    against = objection(created_at="2030-04-03T08:00:00Z")
    assert on_approval(against, closing(against, **fields)) == [("not_established", STANDS)]


def test_rev_8_needs_a_new_approval_when_an_objection_was_closed_after_the_approval():
    before, after = objection(), objection(created_at="2030-04-06T08:00:00Z")
    assert on_approval(before, closing(before, time="2030-04-06T08:00:00Z")) == [("not_established", STANDS)]
    assert on_approval(before, closing(before, time="2030-04-05T08:00:00Z")) == [("not_established", STANDS)]
    same = objection(created_at="2030-04-05T08:00:00Z")
    assert on_approval(same, closing(same, time="2030-04-07T08:00:00Z")) == [("not_established", STANDS)]
    assert on_approval(after, closing(after, time="2030-04-07T08:00:00Z")) == []


def test_rev_8_reports_only_the_newer_of_two_objections_by_the_same_person():
    old = objection()
    new = closing(old, make=objection)
    item = RECORDS[APPROVAL]
    findings = [found for found in judged(RECORDS[FIRST], RECORDS[SECOND], item, old, new) if found.rule == "REV-8"]
    assert [(found.record, found.outcome, found.related) for found in findings] == [
        (item["record_id"], "not_established", new["record_id"]), (new["record_id"], "human_check", "")]


def test_rev_8_follows_an_objection_over_several_links():
    first = objection()
    second = closing(first, id="second", time="2030-04-03T08:00:00Z", make=objection)
    third = closing(second, id="third")
    fourth = closing(third, id="fourth", time="2030-04-04T09:00:00Z")
    assert on_approval(first, second, third) == on_approval(first, second, third, fourth) == []
    last = closing(fourth, id="last", time="2030-04-04T10:00:00Z", make=objection)
    assert on_approval(first, second, third, fourth, last) == [("not_established", STANDS)]


def test_rev_8_does_not_close_an_objection_over_a_link_by_another_person():
    first = objection()
    second = closing(first, name=BOB, id="second", time="2030-04-03T08:00:00Z")
    third = closing(second, id="third")
    assert on_approval(first, second, third) == [("not_established", STANDS)]


def test_rev_8_still_counts_an_objection_whose_closing_review_someone_else_replaced():
    first = objection()
    second = closing(first, id="second")
    third = closing(second, name=BOB, id="third", time="2030-04-04T09:00:00Z")
    assert on_approval(first, second, third) == [("not_established", STANDS)]


def test_rev_8_keeps_an_objection_in_another_process_visible():
    against = objection(review_process=process("example.earlier"))
    assert on_approval(against) == [("human_check", STANDS_ELSEWHERE)]


def test_rev_8_leaves_a_pending_process_with_an_objection_to_a_person():
    item = approval(RECORDS[FIRST], process=process(), state="pending")
    assert on_approval(objection(), item=item) == [("human_check", STANDS_ELSEWHERE)]


def test_rev_8_counts_an_objection_in_the_process_of_a_borrowed_review():
    assert on_approval(objection(), item=RECORDS[SINGLE]) == [("not_established", STANDS)]


def test_rev_8_does_not_count_an_objection_to_another_record_in_a_process_of_the_same_name():
    assert on_approval(objection(RECORDS["ftc:assessment:auto.zero-filled.availability"])) == []


def versions():
    """An approval of a corrected assessment, with both versions."""
    new = successor(RECORDS[ASSESSMENT], created_at="2030-04-03T08:00:00Z")
    one, two = (review(new, name, name, created_at="2030-04-04T08:00:00Z") for name in (ANN, BOB))
    return new, [new, one, two], approval(one, two, record=new)


def test_rev_8_carries_an_objection_over_to_the_next_version():
    new, records, item = versions()
    against = objection()
    assert on_approval(*records, against, item=item) == [("not_established", STANDS)]
    assert on_approval(*records, against, closing(against, new), item=item) == []


def test_rev_8_shows_an_objection_to_a_later_version():
    new, records, _ = versions()
    against = objection(new, created_at="2030-04-04T08:00:00Z")
    assert on_approval(*records, against) == [("human_check", STANDS_ELSEWHERE)]


def test_rev_8_does_not_close_an_objection_with_a_review_of_an_earlier_version():
    new, records, item = versions()
    against = objection(new, created_at="2030-04-03T09:00:00Z")
    assert on_approval(*records, against, closing(against, RECORDS[ASSESSMENT]), item=item) == [("not_established", STANDS)]


def test_rev_8_does_not_close_an_objection_to_the_approved_version_with_a_review_of_a_later_one():
    new, records, _ = versions()
    against = objection()
    assert on_approval(*records, against, closing(against, new)) == [("not_established", STANDS)]


def test_rev_8_leaves_a_closing_review_that_needs_a_person_to_a_person():
    against = objection(name="independent-reviewer-009")
    again = closing(against, name="independent-reviewer-009")
    assert on_approval(against, again) == [("human_check", MAYBE_CLOSED)]


@pytest.mark.parametrize("fields, reason", [
    ({"review_process": process("example.consistency-2")}, IS_OPEN), ({"name": "independent-reviewer-009"}, MAYBE_CLOSED)])
def test_rev_8_lists_an_objection_whose_replacement_does_not_surely_close_it(fields, reason):
    against = objection(name=fields.get("name", CEM))
    assert (against["record_id"], "$.status", "human_check", reason) in found("REV-8", against, closing(against, **fields))


# VER-2: does evidence that points to review records have a review that counts?

AT_PROMISE = "$.verification.independent_review"
NO_REVIEW = "no review of exactly this evidence counts"
ONE_REVIEW = "whether the reviewer is an independent person, and whether the stated times are true, needs a person"
REVIEW_TO_JUDGE = "no review of this evidence counts before a person has judged it"
EVIDENCE_OPEN = "an open objection stands against this evidence or another version of it"


def promised(says="see_review_records", **fields):
    """Evidence that says where its independent review is."""
    return edited(ACCESS, {AT_PROMISE[1:].replace(".", "/"): says}, record_id="ftc:evidence-record:example.promised", **fields)


def reviewed_alone(record):
    """A finished review in a process that asks for one person."""
    return review(record, review_process=ALONE)


def on_promise(*records, evidence=None):
    return [(outcome, reason) for record, path, outcome, reason in found("VER-2", evidence or promised(), *records)
            if (record, path) == ("ftc:evidence-record:example.promised", AT_PROMISE)]


def test_ver_2_leaves_a_review_that_counts_to_a_person():
    assert on_promise(reviewed_alone(promised())) == [("human_check", ONE_REVIEW)]


def test_ver_2_refuses_evidence_without_a_review():
    assert on_promise() == [("not_established", NO_REVIEW)]


@pytest.mark.parametrize("item", [
    review(edited(ACCESS)), review(promised(), **SOMEONE), review(promised(), OWNER), review(promised(), PREPARER),
    review(promised(), "external-verifier-001"), objection(promised()),
    review(promised(notes="Another content."))],
    ids=["other evidence", "REV-6", "REV-5", "REV-4", "the verifier", "an objection", "other content"])
def test_ver_2_does_not_count_a_review_that_is_refused_or_of_something_else(item):
    assert on_promise(item)[0] == ("not_established", NO_REVIEW)


def test_ver_2_does_not_count_a_review_that_has_been_replaced():
    old = review(promised())
    assert on_promise(old, closing(old, promised(), name=ANN, make=objection)) == [("not_established", NO_REVIEW)]


def test_ver_2_does_not_count_a_review_that_needs_a_person():
    assert on_promise(review(promised(), "independent-reviewer-009")) == [("human_check", REVIEW_TO_JUDGE)]


def test_ver_2_refuses_evidence_with_an_open_objection():
    against = objection(promised())
    assert on_promise(review(promised()), against) == [("not_established", EVIDENCE_OPEN)]
    assert on_promise(reviewed_alone(promised()), against, closing(against, promised())) == [("human_check", ONE_REVIEW)]


def test_ver_2_leaves_an_objection_in_another_process_to_a_person():
    against = objection(promised(), review_process=process("example.earlier"))
    assert sorted(on_promise(reviewed_alone(promised()), against)) == [
        ("human_check", EVIDENCE_OPEN), ("human_check", ONE_REVIEW)]


@pytest.mark.parametrize("says", ["not_requested", "pending", "deferred"])
def test_ver_2_asks_nothing_of_evidence_that_promises_no_review(says):
    assert on_promise(evidence=promised(says)) == []


# VER-3: an approval is no independent verification

ONLY_APPROVED = "an approval is no independent review"


def test_ver_3_does_not_take_an_approval_for_the_review_of_evidence():
    evidence = promised()
    item = approval(process=process(), record=evidence, state="pending")
    assert found("VER-3", evidence, item) == [(evidence["record_id"], AT_PROMISE, "not_established", ONLY_APPROVED)]
    assert on_promise(item) == [("not_established", NO_REVIEW)]


def test_ver_3_accepts_an_approval_beside_a_review_of_evidence():
    evidence = promised()
    item = approval(process=process(), record=evidence, state="pending")
    assert found("VER-3", evidence, item, review(evidence)) == []


def test_ver_3_shows_an_independent_check_by_the_project_owner():
    checked = edited(ACCESS, {"/verification/verifier/value/actor_id": OWNER})
    assert found("VER-3", checked) == [
        (ACCESS, "$.verification.verifier", "human_check",
         "the verifier is a project owner; whether the check was independent needs a person")]


def test_ver_3_finds_nothing_in_a_check_that_does_not_call_itself_independent():
    reported = "ftc:evidence-record:auto.edgar-check"
    checker = copy.deepcopy(RECORDS[ACCESS]["verification"]["verifier"])
    checker["value"]["actor_id"] = OWNER
    assert found("VER-3", edited(reported, {"/verification/verifier": checker})) == []


def test_ver_3_changes_no_finding_of_the_phase_before():
    """No approval or review makes any evidence stronger."""
    denied = edited(ACCESS, {"/access_observation/access_result": "access_denied"})
    records = [denied if record["record_id"] == ACCESS else record for record in OTHERS]
    approved = approval(review(denied), review(denied, BOB, "b"), record=denied)
    findings = availability.judge(records)
    assert ("DA-1", "not_established") in {(item.rule, item.outcome) for item in findings}
    assert availability.judge([*records, approved, review(denied), review(denied, BOB, "b")]) == findings


def test_ver_3_relies_on_the_schema_for_an_approval_that_calls_itself_a_verification():
    item = edited(APPROVAL, {"/approval/counts_as_independent_verification": True})
    assert catalog.structural_issues(SCHEMAS, item) != []


# The command

NEW_REVIEWS = FIXTURES / "synthetic/phase-2c-reviews.json"
PHASE_2C = load("synthetic/phase-2c-reviews.json")["records"]
CATALOG = (*VALID, LINKS, NEW)
CONFIRMS_NOTHING = ("This program confirms no review and no approval. This is no statement about leakage, performance, model "
                    "validity or the independence of real people.")


def saved(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def run(tmp_path, *files, roles=ROLES, repository=ROOT):
    options = [] if roles is None else ["--roles", str(saved(tmp_path / "roles.json", roles))]
    command = [sys.executable, "-B", str(ROOT / "benchmarks/feature_timing_reviews.py"), "--repository", str(repository)]
    return subprocess.run([*command, *options, *map(str, files)], capture_output=True, text=True, encoding="utf-8")


def of_phase(name, text):
    return [line for line in text.splitlines() if line.startswith(f"{name}: ")]


@needs_history
def test_the_command_succeeds_for_the_approved_catalog(tmp_path):
    result = run(tmp_path, *CATALOG)
    *lines, last = result.stdout.splitlines()
    assert result.returncode == 0 and result.stderr == "" and all(": human_check: " in line for line in lines)
    assert len(of_phase("Phase 2A", result.stdout)) + len(of_phase("Phase 2B", result.stdout)) == 150
    assert last == (f"115 records: no rule of Phase 2A, 2B or 2C refused a record. {len(lines)} places need a person. External "
                    "reviews: 2 stated as completed, of which 1 does not count yet, 2 pending or deferred. 0 objections are "
                    f"open. 81 records were prepared by an organization, so no person is known to "
                    f"answer for them. {CONFIRMS_NOTHING}")


@needs_history
def test_the_command_succeeds_for_the_records_of_this_phase(tmp_path):
    result = run(tmp_path, *CATALOG, NEW_REVIEWS)
    assert result.returncode == 0 and "123 records: " in result.stdout
    assert "3 stated as completed, of which 1 does not count yet" in result.stdout
    assert "159 places need a person" in result.stdout and "0 objections are open" in result.stdout


@needs_history
def test_the_command_is_not_satisfied_without_trusted_roles(tmp_path):
    result = run(tmp_path, *CATALOG, roles=None)
    lines = result.stderr.splitlines()
    assert result.returncode == 1 and lines and all(": not_checked: " in line for line in lines)
    assert {line.split(": ")[3] for line in lines} == {"REV-5", "VER-3"}


def test_the_command_reports_the_phases_apart_and_together(tmp_path):
    """What Phase 2B refuses hides nothing of this phase."""
    denied = edited(ACCESS, {"/access_observation/access_result": "access_denied"})
    records = [*OTHERS, denied, review(name=PREPARER)]
    result = run(tmp_path, saved(tmp_path / "all.json", {"records": list({r["record_id"]: r for r in records}.values())}))
    assert result.returncode == 1 and "refused a record" not in result.stdout
    assert any(": DA-1: not_established: " in line for line in of_phase("Phase 2B", result.stderr))
    assert any(": REV-4: error: " in line for line in of_phase("Phase 2C", result.stderr))
    assert len(result.stderr.splitlines()) == sum(len(of_phase(f"Phase 2{letter}", result.stderr)) for letter in "ABC")


def test_the_command_stops_after_an_error_of_phase_2a_and_says_so(tmp_path):
    result = run(tmp_path, saved(tmp_path / "one.json", {"records": [review(name=PREPARER)]}))
    assert result.returncode == 1 and ": REF-1: error: " in result.stderr and "REV-" not in result.stderr
    assert result.stderr.splitlines()[-1] == "Phase 2A did not pass, so Phase 2B and Phase 2C were not run."
    stopped = reviews.check([review(**SOMEONE)], ROOT, ROLES)
    assert not stopped.judged and stopped.before and stopped.reviews == []


def test_the_command_stops_at_the_structure(tmp_path):
    result = run(tmp_path, saved(tmp_path / "one.json", {"records": [RECORDS[FIRST] | {"status": 5}]}))
    assert result.returncode == 1 and result.stdout == ""
    assert result.stderr.splitlines()[-1] == "The structure is wrong, so the semantic rules were not run."


def test_the_command_counts_no_review_where_there_is_none(tmp_path):
    record = RECORDS["ftc:data-source:uci-350"]
    result = run(tmp_path, saved(tmp_path / "one.json", record), roles=None, repository=tmp_path)
    assert result.returncode == 0 and result.stdout == (
        "1 record: no rule of Phase 2A, 2B or 2C refused a record. 0 places need a person. External reviews: 0 stated as "
        "completed, of which 0 do not count yet, 0 pending or deferred. 0 objections are open. 1 record was "
        f"prepared by an organization, so no person is known to answer for them. {CONFIRMS_NOTHING}\n")


@pytest.mark.parametrize("roles", [
    [], {}, {"Ann Example": ["preparer"]}, {"ann@example.invalid": ["preparer"]}, {ANN: "independent_reviewer"},
    {ANN: ["owner"]}, {ANN: [5]}, {f"{ANN}1": ["preparer"]}, {"org-aegis": ["project_owner"]}])
def test_the_command_refuses_a_file_that_is_no_list_of_roles_and_shows_nothing_of_it(roles, tmp_path):
    result = run(tmp_path, *CATALOG, roles=roles)
    assert (result.returncode, result.stdout, result.stderr) == (
        1, "", "The file of trusted roles is no map of ids like contributor-001 to lists of preparer, independent_reviewer and "
        "project_owner, so nothing was checked.\n")


def test_the_command_refuses_roles_that_it_cannot_read(tmp_path):
    broken = tmp_path / "broken.json"
    broken.write_text(f'{{"{ANN}": ["preparer"], "{ANN}": ["project_owner"]}}', encoding="utf-8")  # the same id twice
    for path in (broken, tmp_path / "missing.json"):
        assert "nothing was checked" in reviews.main(["--roles", str(path), str(NEW_REVIEWS)])


def test_the_command_does_not_depend_on_the_order_of_the_files(tmp_path):
    files = [*CATALOG, NEW_REVIEWS]
    first, second = run(tmp_path, *files), run(tmp_path, *files[::-1])
    assert first.stdout and (first.returncode, first.stdout, first.stderr) == (second.returncode, second.stdout, second.stderr)


def test_messages_hold_no_values_and_no_people(tmp_path):
    secret = "do-not-print"
    records = [*OTHERS, review(name=PREPARER, notes=secret), objection(disagreement=secret)]
    result = run(tmp_path, saved(tmp_path / "all.json", {"records": records}))
    shown = result.stdout + result.stderr
    assert result.returncode == 1 and ": REV-4: error: " in shown and ": REV-8: human_check: " in shown
    assert not any(value in shown for value in (secret, PREPARER, CEM, "2030-", "consistency-1"))


@pytest.mark.parametrize("outcome, passes", [
    ("error", False), ("not_established", False), ("indeterminate", False), ("not_checked", False), ("human_check", True)])
def test_every_outcome_but_human_check_fails_the_command(outcome, passes, monkeypatch, capsys):
    result = reviews.Result([], [semantics.Finding(FIRST, "$", "REV-1", outcome, "Invented.")], True)
    monkeypatch.setattr(reviews, "check", lambda *arguments: result)
    answer = reviews.main([str(NEW_REVIEWS)])
    line, printed = f"Phase 2C: {FIRST} version 1: $: REV-1: {outcome}: Invented.", capsys.readouterr().out
    assert (answer == 0 and printed.startswith(f"{line}\n8 records: ")) if passes else (answer, printed) == (line, "")
# What a fresh reviewer found: cases that passed although the rules above were in place

PENDING_PROCESS = "only one person has reviewed this evidence in a process of two people, so the process is still pending"
NO_ROLE = "the trusted roles do not name this person as an independent reviewer"


def late_objection(old, time="2030-04-06T08:00:00Z"):
    return closing(old, make=objection, id="late-objection", time=time)


def test_rev_8_does_not_lose_an_objection_that_a_newer_one_replaced_after_the_approval():
    first = objection()
    newer = late_objection(first)
    last = closing(newer, time="2030-04-07T08:00:00Z")
    assert on_approval(first, newer) == [("not_established", STANDS), ("not_established", STANDS)]
    assert on_approval(first, newer, last) == [("not_established", STANDS)]


def test_rev_8_accepts_an_objection_that_was_closed_before_the_approval_and_reviewed_again_after_it():
    first = objection()
    closed = closing(first)
    again = closing(closed, id="again", time="2030-04-06T08:00:00Z")
    assert on_approval(first, closed, again) == []
    by_another = closing(closed, name=BOB, id="again", time="2030-04-06T08:00:00Z")
    assert on_approval(first, closed, by_another) == [("not_established", STANDS)]


def test_rev_8_counts_an_objection_under_the_same_process_id_whatever_its_kind_says():
    against = objection(review_process=process(kind="two_person_consistency"))
    single = review(id="single", review_process=process(kind="single_independent_review"))
    item = approval(single)
    assert [finding[2] for finding in found("REV-8", against, single, item) if finding[0] == item["record_id"]] == [
        "not_established"]


def test_rev_4_refuses_a_reviewer_who_prepared_evidence_that_a_supporting_claim_lists():
    person = {"prepared_by": by(PREPARER)["prepared_by"]}
    claim = edited("ftc:temporal-claim:uci-350.limit-bal.observation", **person)
    evidence = made_by("ftc:evidence-record:uci.limit-time", ANN)
    record = edited("ftc:assessment:uci.limit-bal.availability", temporal_claims=[ref(claim)],
                    evidence=[ref(RECORDS[ACCESS])], **person)
    item = review(record)
    assert found("REV-4", claim, evidence, record, item) == [(item["record_id"], "$.actor", "not_established", MADE_PART)]
    by_organization = made_by(evidence["record_id"], "org-aegis")
    assert found("REV-4", claim, by_organization, record, item) == [
        (item["record_id"], "$.independence", "human_check", PART_OF_ORGANIZATION)]


def test_rev_4_refuses_a_reviewer_who_prepared_the_evidence_of_a_label_event():
    claim = next(record for record in OTHERS if record.get("label_event", {}).get("evidence"))
    reference = claim["label_event"]["evidence"]
    reference = reference[0] if isinstance(reference, list) else reference
    person = {"prepared_by": by(PREPARER)["prepared_by"]}
    claim = claim | {"evidence": [ref(RECORDS[ACCESS])]} | person
    record = edited("ftc:assessment:uci.limit-bal.availability", temporal_claims=[ref(claim)],
                    evidence=[ref(RECORDS[ACCESS])], **person)
    item = review(record)
    assert (item["record_id"], "$.actor", "not_established", MADE_PART) in found(
        "REV-4", claim, record, PHASE_2B[reference["record_id"]] | {"prepared_by": by(ANN)["prepared_by"]}, item)


def replaced(record_id, old, **fields):
    """This record as the correction of an older one."""
    return edited(record_id, supersedes={"record": pin(old), "relation": "correction", "reason": "Invented."}, **fields)


@pytest.mark.parametrize("record_id", [CLAIM, ACCESS])
def test_rev_4_refuses_a_reviewer_who_prepared_an_earlier_version_of_the_support(record_id):
    old = made_by(record_id, ANN) | {"record_id": record_id + ".old"}
    item = review()
    assert found("REV-4", old, replaced(record_id, old), item) == [
        (item["record_id"], "$.actor", "not_established", MADE_PART)]


def test_rev_4_refuses_a_reviewer_who_made_the_check_of_an_earlier_version():
    old = edited(ACCESS, {"/verification/verifier/value/actor_id": ANN}) | {"record_id": ACCESS + ".old"}
    new = replaced(ACCESS, old)
    item = review(new)
    assert found("REV-4", old, new, item) == [(item["record_id"], "$.actor", "not_established", MADE_PART)]


def test_rev_4_accepts_a_record_of_an_organization_that_a_person_took_over():
    """The person who prepared the new version answers for it. The old one stays as it is."""
    original = made_by(ASSESSMENT, "org-aegis")
    adopted = successor(original)
    assert found("REV-4", original, adopted, review(adopted)) == []


def test_rev_4_still_counts_a_statement_to_have_prepared_the_record_after_it_was_replaced():
    prepared = {name: value for name, value in review(id="prepared", status="prepared", actor_role="preparer").items()
                if name not in ("independence", "own_check", "review_process")}
    withdrawn = prepared | by(PREPARER) | {
        "record_id": "ftc:review-record:example.withdrawn", "created_at": "2030-04-03T08:00:00Z",
        "supersedes": {"record": pin(prepared), "relation": "correction", "reason": "Invented."}}
    item = review()
    assert (item["record_id"], "$.actor", "error", "the reviewer prepared the record") in found(
        "REV-4", prepared, withdrawn, item)


def test_rev_4_leaves_a_reviewer_who_made_the_claim_that_the_evidence_is_about_to_a_person():
    evidence = next(record for record in OTHERS if record.get("about_claims"))
    known = {record["record_id"]: record for record in OTHERS}
    claim = known[evidence["about_claims"][0]["record_id"]] | {"prepared_by": by(ANN)["prepared_by"]}
    evidence = evidence | {"prepared_by": by(PREPARER)["prepared_by"]}
    item = review(evidence)
    assert (item["record_id"], "$.actor", "human_check", "the reviewer made a claim that this evidence is about") in found(
        "REV-4", claim, evidence, item)


@pytest.mark.parametrize("names", [["preparer"], []])
def test_rev_5_leaves_a_reviewer_without_that_role_to_a_person(names):
    item, roles = review(), ROLES | {ANN: names}
    assert found("REV-5", item, roles=roles) == [(item["record_id"], "$.actor", "human_check", NO_ROLE)]
    whole = approval(item, review(name=BOB, id="b"))
    assert found("REV-3", item, review(name=BOB, id="b"), whole, roles=roles) == [
        (whole["record_id"], AT_REVIEWS, "human_check", TO_JUDGE)]


def test_rev_7_does_not_call_the_times_in_order_beside_a_late_review():
    late = review(name=BOB, id="late", created_at="2030-04-05T09:00:00Z")
    item = approval(review(), late)
    assert found("REV-7", review(), late, item) == [
        (item["record_id"], AT_SECOND, "error", "the review is later than the approval")]


def test_rev_3_does_not_count_reviews_of_a_record_that_is_not_in_the_catalog():
    gone = edited(ASSESSMENT, record_id="ftc:assessment:example.gone")
    one, two = review(gone), review(gone, BOB, "b")
    item = approval(one, two, record=gone)
    assert [finding[2] for finding in found("REV-3", one, two, item)] == ["not_established"]


def test_ver_2_does_not_take_one_review_for_a_finished_process_of_two_people():
    evidence = promised()
    assert on_promise(review(evidence)) == [("human_check", PENDING_PROCESS)]
    assert on_promise(review(evidence), review(evidence, id="again")) == [("human_check", PENDING_PROCESS)]
    assert on_promise(review(evidence), review(evidence, BOB, "b")) == [("human_check", ONE_REVIEW)]
    other = review(evidence, BOB, "b", review_process=process("example.consistency-2"))
    assert on_promise(review(evidence), other) == [("human_check", PENDING_PROCESS)]


def test_ver_2_refuses_an_objection_in_the_process_of_a_review_that_needs_a_person():
    against, unknown = objection(promised()), review(promised(), "independent-reviewer-009")
    assert sorted(on_promise(unknown, against)) == [("human_check", REVIEW_TO_JUDGE), ("not_established", EVIDENCE_OPEN)]


def test_ver_3_is_not_checked_without_trusted_roles_and_leaves_an_unknown_verifier_to_a_person():
    path = "$.verification.verifier"
    assert (ACCESS, path, "not_checked", "no trusted roles were given, so nobody is known as a project owner or as someone else"
            ) in found("VER-3", roles=None)
    assert (ACCESS, path, "human_check", "the trusted roles do not know the verifier") in found(
        "VER-3", roles={name: names for name, names in ROLES.items() if name != VERIFIER})
    assert found("VER-3") == []


@needs_history
def test_the_command_says_when_a_stated_review_does_not_count_yet(tmp_path):
    one, two = review(id="one"), review(name="independent-reviewer-009", id="two")
    result = run(tmp_path, saved(tmp_path / "all.json", {"records": [*OTHERS, one, two, approval(one, two)]}))
    assert result.returncode == 0 and "1 stated as completed, of which 1 does not count yet, 0 pending" in result.stdout




# Closing: the cases that Phase 1 left open, the approved records and what covers which rule

LEFT_OPEN = [case for case in CASES if case.get("open_semantic_rule", "").startswith("REV-")]


@pytest.mark.parametrize("case", LEFT_OPEN, ids=lambda case: case["name"])
def test_an_open_case_is_now_refused_by_the_rule_it_names(case):
    """The case of REV-3 changes nothing itself. The second review by the same person is made here for the approval."""
    item, others = changed(case), {FIRST: RECORDS[FIRST], SECOND: RECORDS[SECOND]}
    if case["open_semantic_rule"] == "REV-3":
        others[SECOND] = edited(SECOND) | by(ANN)
        item["approval"]["external_review"]["independent_reviews"][1] = pin(others[SECOND])
    others[item["record_id"]] = item
    assert failing(found(case["open_semantic_rule"], *others.values())) != []


def test_all_open_cases_are_covered():
    assert sorted(case["open_semantic_rule"] for case in LEFT_OPEN) == ["REV-2", "REV-3", "REV-4", "REV-5"]


def test_the_approved_records_have_no_failing_finding_and_no_completed_result():
    approved = [record for record in RECORDS.values() if record["record_type"] == "review-record"]
    assert len(approved) == 6 and {(item.record, item.rule, item.outcome) for item in judged(*approved)} == {
        (APPROVAL, "REV-3", "human_check"), (SINGLE, "REV-2", "human_check"), (SINGLE, "REV-4", "human_check"),
        *((record, "REV-7", "human_check") for record in (APPROVAL, PENDING, SINGLE))}


def test_the_records_of_this_phase_are_synthetic_and_need_only_a_person():
    assert all("Synthetic." in record["notes"] and record["created_at"] > "2030" for record in PHASE_2C)
    assert {(item.rule, item.outcome) for item in judged(*PHASE_2C)} == {
        ("REV-3", "human_check"), ("REV-7", "human_check"), ("VER-2", "human_check")}
    against = next(record for record in PHASE_2C if record.get("status") in reviews.OBJECTIONS)
    assert reviews._fate(reviews.Case(availability.view(PHASE_2C), ROLES), against) == reviews.CLOSED


def test_no_finding_depends_on_the_order_of_the_records():
    records = [*OTHERS, *PHASE_2C, review(name=PREPARER), objection(), *map(RECORDS.get, (FIRST, SECOND, APPROVAL, SINGLE))]
    assert reviews.judge(records, ROLES) == reviews.judge(records[::-1], ROLES) != []


# Every rule has the tests whose names begin with it. The scenarios of the brief are covered by these tests.
RULES = ("REV-1", "REV-2", "REV-3", "REV-4", "REV-5", "REV-6", "REV-7", "REV-8", "VER-2", "VER-3")
SCENARIOS = {
    "one person behind several ids": ("REV-3", test_rev_3_leaves_two_different_ids_to_a_person),
    "a third reviewer beside two equal ids": ("REV-3", test_rev_3_accepts_a_third_person_beside_two_reviews_by_the_same_person),
    "an objection replaced by an objection": ("REV-8", test_rev_8_reports_only_the_newer_of_two_objections_by_the_same_person),
    "an objection closed over several links": ("REV-8", test_rev_8_follows_an_objection_over_several_links),
    "an objection in another process": ("REV-8", test_rev_8_keeps_an_objection_in_another_process_visible),
    "a review of the version before": ("REV-2", test_rev_2_refuses_a_review_of_the_version_before_the_approved_one),
    "a review after or at the time of the approval": (
        "REV-7", test_rev_7_refuses_a_review_that_is_not_earlier_than_the_approval),
    "an approval as the review of evidence": ("VER-3", test_ver_3_does_not_take_an_approval_for_the_review_of_evidence),
    "a record of an organization": ("REV-4", test_rev_4_does_not_show_independence_from_an_organization),
    "an owner who approves an own record": ("REV-4", test_rev_4_shows_that_an_owner_approved_a_record_of_their_own),
    "an approval written by someone else": (
        "REV-6", test_rev_6_does_not_take_an_approval_that_someone_else_wrote_for_that_of_the_owner)}


@pytest.mark.parametrize("rule", RULES)
def test_every_rule_has_a_test_that_it_accepts_and_one_that_it_does_not(rule):
    prefix = f"test_{rule.lower().replace('-', '_')}_"
    names = [name.removeprefix(prefix) for name in globals() if name.startswith(prefix)]
    assert any(name.startswith(("accepts", "finds_nothing", "leaves")) for name in names)
    assert any(name.startswith(("refuses", "does_not")) for name in names)


def test_the_rules_are_exactly_the_ten_approved_ones():
    assert [rule.__name__.upper().replace("_", "-") for rule in reviews.RULES] == list(RULES)
    assert all(test.__name__.startswith(f"test_{rule.lower().replace('-', '_')}_") for rule, test in SCENARIOS.values())
