"""The admission gate of the Feature Timing Catalog: the four rules, the trusted roles and the one command that runs everything.

Everything here is synthetic. No real record is made, no real person has reviewed anything, and no test says so.
"""
import copy
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from test_feature_timing_semantics import FIXTURES, LINKS, RECORDS, ROOT, SCHEMAS, VALID, edited, load, ref
from test_feature_timing_availability import (AFTER_BOTH, AT_DECISION, NEW, PHASE_2B, PUBLICATION_DAY, RELEASE_CHECK,
                                               RELEASED, SOMEWHERE, about, between, day, for_others, needs_history, on,
                                               publications, refusal, stated)
from test_feature_timing_reviews import NEW_REVIEWS, PHASE_2C, ROLES

import feature_timing_admission as admission
import feature_timing_catalog as catalog
import feature_timing_reviews as reviews
import feature_timing_semantics as semantics

ADMISSION = load("synthetic/admission-cases.json")["cases"]
EXAMPLES = [*RECORDS.values(), *PHASE_2B.values(), *PHASE_2C]  # every example that no rule may refuse
ASSESSMENT, ACCESS = "ftc:assessment:example.balance.availability", "ftc:evidence-record:example.access-1"
BY_RULE = {"TEXT-1": "text_1", "REF-3": "ref_3", "MARK-1": "mark_1", "VER-4": "ver_4"}


def of(rule):
    return pytest.mark.parametrize("case", [case for case in ADMISSION if case["rule"] == rule], ids=lambda case: case["name"])


def altered(case):
    return edited(case["base"], {change["path"]: change["value"] for change in case["changes"]})


def places(findings):
    return [[item.path, item.outcome] for item in findings]


def assert_case(case):
    """The structure answers as the case says, and the rule finds exactly what it says, on the changed record only."""
    record = altered(case)
    assert bool(catalog.structural_issues(SCHEMAS, record)) == (case["structure"] == "rejected")
    found = list(getattr(admission, BY_RULE[case["rule"]])([record]))
    assert places(found) == case["findings"]
    assert {(item.record, item.rule) for item in found} <= {(record["record_id"], case["rule"])}


# TEXT-1: placeholders and characters that nobody sees

@of("TEXT-1")
def test_text_1(case):
    assert_case(case)


def test_text_1_accepts_every_example():
    assert list(admission.text_1(EXAMPLES)) == []


def test_text_1_never_repeats_the_text_and_leaves_it_as_it_is():
    record = edited(ASSESSMENT, rationale="Secret\u200bword", limitations=["UNKNOWN"])
    before = copy.deepcopy(record)
    found = list(admission.text_1([record]))
    assert len(found) == 2 and record == before
    assert not re.search("secret|word|unknown|u?200b", " ".join(map(str, found)), re.IGNORECASE)


def test_text_1_looks_for_hidden_characters_in_every_string_but_for_placeholders_only_in_text():
    record = edited("ftc:evidence-record:example.access-1", {"/access_channel/value/channel_id": "unknown"})
    assert list(admission.text_1([record])) == []
    record["access_channel"]["value"]["channel_id"] = "example\u200b"
    assert places(admission.text_1([record])) == [["$.access_channel.value.channel_id", "error"]]


def text_fields():
    """The names of all fields that the schemas give a free text."""
    names = set()
    for path in (FIXTURES.parent / f"schemas/{catalog.VERSION}").glob("*.schema.json"):
        for node in catalog._subschemas(json.loads(path.read_bytes())):
            for name, field in node["properties"].items() if isinstance(node.get("properties"), dict) else ():
                targets = [part.get("$ref", "") for part in (field, field.get("items")) if isinstance(part, dict)] \
                    if isinstance(field, dict) else []
                if any(target.endswith(("/text", "/text_list", "/maybe_text")) for target in targets):
                    names.add(name)
    return names


def test_text_1_knows_every_free_text_field_of_the_schemas():
    assert admission.TEXT_FIELDS == text_fields()


# REF-3: the types that a reference may lead to

@of("REF-3")
def test_ref_3(case):
    assert_case(case)


def test_ref_3_accepts_every_example():
    assert list(admission.ref_3(EXAMPLES)) == []


def test_ref_3_has_a_case_for_every_type_in_every_place():
    named = [case["name"].split(": ") for case in ADMISSION if case["rule"] == "REF-3"]
    places = {"reviewed record", "affected record", "excluded record", "source of a usage", "target of a usage"}
    assert {tuple(name) for name in named} == {(place, kind) for place in places for kind in catalog.RECORD_TYPES}


USAGE = next(record for record in RECORDS.values() if "dependencies" in record)


def test_ref_3_looks_at_both_ends_and_at_every_entry():
    wrong = {"record": ref(RECORDS[ASSESSMENT])}
    record = edited(USAGE["record_id"])
    record["dependencies"] = [record["dependencies"][0], record["dependencies"][0] | {"source": wrong, "target": wrong}]
    assert places(admission.ref_3([record])) == [["$.dependencies[1].source.record", "error"],
                                                 ["$.dependencies[1].target.record", "error"]]


def test_ref_3_looks_at_every_affected_record():
    trigger = next(record for record in RECORDS.values() if record["record_type"] == "reassessment-trigger")
    record = edited(trigger["record_id"], affected=[ref(RECORDS[ASSESSMENT]), ref(RECORDS[ACCESS])])
    assert places(admission.ref_3([record])) == [["$.affected[1]", "error"]]


def test_ref_3_refuses_a_type_that_the_catalog_does_not_know():
    record = edited("ftc:review-record:example.review-1", {"/reviewed_record/record_id": "ftc:invented:example"})
    assert places(admission.ref_3([record])) == [["$.reviewed_record", "error"]]


def test_ref_3_leaves_other_references_alone():
    """A claim about a release is right, although a usage may not name one: there is no one list for all references."""
    claim = next(record for record in RECORDS.values() if record.get("dimension") == "publication")
    assert claim["subject"]["record_id"].startswith("ftc:source-release:") and list(admission.ref_3([claim])) == []


# MARK-1: the date that a source gives for itself

@of("MARK-1")
def test_mark_1(case):
    assert_case(case)


def test_mark_1_accepts_every_example():
    assert list(admission.mark_1(EXAMPLES)) == []


def test_mark_1_has_nothing_to_say_when_the_source_gives_no_date():
    release = next(record for record in RECORDS.values() if record["record_type"] == "source-release"
                   and record["declared_marker"]["state"] != "present")
    assert list(admission.mark_1([release])) == []


def test_mark_1_never_repeats_or_changes_the_value():
    record = edited("ftc:source-release:sba-7a.fy2020-present-2026-06-30", {"/declared_marker/value": "2026-02-30"})
    before = copy.deepcopy(record)
    assert "2026-02-30" not in str([item._replace(record="") for item in admission.mark_1([record])]) and record == before


# VER-4: what a check really shows

@of("VER-4")
def test_ver_4(case):
    assert_case(case)


def test_ver_4_accepts_every_example():
    assert list(admission.ver_4(EXAMPLES)) == []


CLAIM = "ftc:temporal-claim:example.balance.available"
NOTE = {"state": "present", "value": "Half of the compared rows did not match.",
        "source": {"evidence": ref(RECORDS["ftc:evidence-record:example.study-protocol"])}}
OPEN = {"/basis": "independently_checked", "/verification/exceptions": NOTE, "/verification/material_exceptions": "unresolved"}
DIFFERS = OPEN | {"/verification/result": "differences_found"}
DISCREPANCY = {"statement": "One invented difference.", "scope": "One invented row."}


def doubted(changes, *others, leave_out=(), **fields):
    """What VER-4 finds about the supports of a record, when the evidence of the approved claim is changed like this."""
    evidence = edited(ACCESS, changes, **fields)
    for record in (evidence, *others):
        assert catalog.structural_issues(SCHEMAS, record) == []
    whole = {record["record_id"]: record for record in [*RECORDS.values(), evidence, *others]
             if record["record_id"] not in leave_out}
    return sorted((item.path, item.outcome, item.reason, item.related) for item in admission.ver_4(list(whole.values())))


@pytest.mark.parametrize("changes, reason", [
    (OPEN, "an exception of the check is open"),
    (OPEN | {"/verification/material_exceptions": "not_determined"}, "nobody has said whether the exceptions matter"),
    (DIFFERS, "the check found a difference"),
    (OPEN | {"/verification/result": "inconclusive"}, "the check is inconclusive"),
    (DIFFERS | {"/basis": "reported_external_check"}, "the check found a difference"),
    (OPEN | {"/basis": "reported_external_check"}, "an exception of the check is open"),
    ({"/basis": "independently_checked", "/coverage": "partial"}, "the check did not cover its whole scope"),
    ({"/basis": "independently_checked", "/coverage": "unknown"}, "the check did not cover its whole scope"),
], ids=["open exception", "undetermined exception", "difference", "inconclusive", "reported difference", "reported exception",
        "partial", "unknown scope"])
def test_ver_4_refuses_a_claim_and_a_positive_assessment_behind_which_a_check_leaves_a_doubt(changes, reason):
    assert doubted(changes) == [("$.verification", "not_established", reason, name) for name in (ASSESSMENT, CLAIM)]


def test_ver_4_refuses_an_independent_check_that_does_not_say_whether_exceptions_matter():
    evidence = edited(ACCESS, OPEN)
    del evidence["verification"]["material_exceptions"]
    assert catalog.structural_issues(SCHEMAS, evidence) == []
    found = list(admission.ver_4([RECORDS[CLAIM], evidence]))
    assert [(item.outcome, item.reason) for item in found] == [
        ("not_established", "nobody has said whether the exceptions matter")]


def other_claim(**fields):
    """A claim about another kind of time that only lists the evidence."""
    source = next(record for record in RECORDS.values() if record.get("dimension") == "observation"
                  and record["statement"]["state"] == "present")
    return edited(source["record_id"], record_id="ftc:temporal-claim:example.difference",
                  evidence=[ref(RECORDS[ACCESS])], **fields)


def test_ver_4_leaves_it_to_a_person_whether_another_claim_stays_within_a_confirmed_difference():
    found = doubted(DIFFERS, other_claim(), leave_out=(CLAIM, ASSESSMENT), confirmed_discrepancy=DISCREPANCY)
    assert found == [("$.verification", "human_check",
                      "whether the record says no more than this check shows needs a person",
                      "ftc:temporal-claim:example.difference")]


INCONCLUSIVE = OPEN | {"/verification/result": "inconclusive"}


@pytest.mark.parametrize("changes, reason", [
    (INCONCLUSIVE, "the check is inconclusive"), (OPEN, "an exception of the check is open"),
    (DIFFERS, "the check found a difference")], ids=["inconclusive", "open exception", "difference that is not confirmed"])
def test_ver_4_lets_no_other_result_rest_on_a_check_that_did_not_come_out(changes, reason):
    cited = [ref(RECORDS[ACCESS])]
    selection = edited("ftc:assessment:sba.chargeoff.selection", outcome="no_such_use_found", evidence=cited)
    meaning = next(record for record in RECORDS.values() if record["record_type"] == "semantic-claim")
    meaning = edited(meaning["record_id"], evidence=cited)
    context = next(record for record in RECORDS.values() if record["record_type"] == "decision-context"
                   and "source" in record["decision_time"])
    context = edited(context["record_id"], {"/decision_time/source": {"evidence": cited[0]}})
    leakage = edited(ASSESSMENT, family="feature_leakage", outcome="excluded", evidence=cited)  # only the outcome matters here
    records = [selection, meaning, context, leakage, other_claim()]
    found = admission.ver_4([edited(ACCESS, changes), *records])
    assert sorted((item.outcome, item.reason, item.related) for item in found) == sorted(
        ("not_established", reason, record["record_id"]) for record in records)


def test_ver_4_leaves_it_to_a_person_whether_a_part_that_was_checked_is_enough_for_another_record():
    partial = {"/basis": "independently_checked", "/coverage": "partial"}
    found = doubted(partial, other_claim(), leave_out=(CLAIM, ASSESSMENT))
    assert [item[1:3] for item in found] == [
        ("human_check", "whether the record says no more than this check shows needs a person")]


def test_ver_4_shows_a_claim_in_which_a_check_found_a_difference_also_when_the_claim_does_not_say_so():
    claim = other_claim()
    claim["evidence"] = [ref(RECORDS["ftc:evidence-record:example.study-protocol"])]
    found = doubted(DIFFERS, claim, leave_out=(CLAIM, ASSESSMENT), about_claims=[ref(claim)])
    assert [item[1:] for item in found] == [
        ("human_check", "a check found a difference in what this record says", claim["record_id"])]


def test_ver_4_does_not_let_a_confirmed_difference_support_the_very_claim_that_it_contradicts():
    claim = other_claim()
    found = doubted(DIFFERS, claim, leave_out=(CLAIM, ASSESSMENT), confirmed_discrepancy=DISCREPANCY, about_claims=[ref(claim)])
    assert [item[1:] for item in found] == [("not_established", "the check found a difference", claim["record_id"])]


def test_ver_4_does_not_count_evidence_that_a_record_names_as_speaking_against_it():
    other = ref(RECORDS["ftc:evidence-record:example.study-protocol"])
    observed = edited("ftc:assessment:sba.chargeoff.mutability", conflicting_evidence=[ref(RECORDS[ACCESS]), other])
    assert doubted(DIFFERS, observed, leave_out=(CLAIM, ASSESSMENT)) == []
    observed["evidence"] = [ref(RECORDS[ACCESS])]
    found = doubted(DIFFERS, observed, leave_out=(CLAIM, ASSESSMENT), confirmed_discrepancy=DISCREPANCY)
    assert [item[1:] for item in found] == [
        ("human_check", "whether the record says no more than this check shows needs a person", observed["record_id"])]


def test_ver_4_says_nothing_about_an_assessment_without_a_result():
    undecided = edited(ASSESSMENT, outcome="conflicting", unmet_conditions=["The conflict is open."],
                       conflicting_evidence=[ref(RECORDS[ACCESS]), ref(RECORDS["ftc:evidence-record:example.study-protocol"])])
    del undecided["support"]
    assert doubted(DIFFERS, undecided, leave_out=(CLAIM,)) == []


def test_ver_4_says_nothing_about_a_record_that_makes_no_positive_statement():
    claim = other_claim(statement={"state": "not_investigated", "open_question": "When was it observed?"})
    assert doubted(DIFFERS, claim, leave_out=(CLAIM, ASSESSMENT)) == []


def test_ver_4_refuses_a_learned_step_that_is_called_ready_on_a_doubtful_check():
    ready = next(record for record in EXAMPLES if record.get("family") == "learned_transformation_readiness")
    ready = copy.deepcopy(ready) | {"outcome": "supported", "evidence": [ref(RECORDS[ACCESS])]}
    found = admission.ver_4([edited(ACCESS, DIFFERS, confirmed_discrepancy=DISCREPANCY), ready])
    assert [(item.outcome, item.related) for item in found] == [("not_established", ready["record_id"])]


def test_ver_4_judges_no_replaced_check_or_claim_but_what_still_rests_on_a_replaced_check():
    old = edited(ACCESS, {"/verification/steps/source": {"assumption": "Invented."}} | OPEN)
    new = edited(ACCESS, record_id="ftc:evidence-record:example.access-1b",
                 supersedes={"record": ref(old, record_sha256="a" * 64), "relation": "correction", "reason": "Invented."})
    assert list(admission.ver_4([old, new])) == []
    [item] = admission.ver_4([old, new, RECORDS[CLAIM]])
    assert (item.record, item.outcome, item.related) == (ACCESS, "not_established", CLAIM)
    later = edited(CLAIM, record_id="ftc:temporal-claim:example.later", evidence=[ref(new)],
                   supersedes=new["supersedes"] | {"record": ref(RECORDS[CLAIM], record_sha256="a" * 64)})
    later["direct_access_support"]["evidence"] = ref(new)
    assert [item.related for item in admission.ver_4([edited(ACCESS, OPEN), RECORDS[CLAIM]])] == [CLAIM]
    assert list(admission.ver_4([edited(ACCESS, OPEN), RECORDS[CLAIM], later])) == []


# The trusted roles

PREPARER, OWNER, VERIFIER = "contributor-001", "project-owner-001", "external-verifier-001"
ACTORS = ROLES  # those of the synthetic examples of Phase 2C; these are no people


def saved(path, value):
    path.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8", newline="\n")
    return path


def test_the_roles_come_with_their_version_and_the_hash_of_the_file(tmp_path):
    path = saved(tmp_path / "roles.json", {"version": 3, "actors": ACTORS})
    assert admission.read_roles(path) == (3, hashlib.sha256(path.read_bytes()).hexdigest(), ACTORS)


def test_a_file_that_names_nobody_is_read_and_gives_no_roles(tmp_path):
    assert admission.read_roles(saved(tmp_path / "roles.json", {"version": 1, "actors": {}})).actors == {}


def test_the_id_of_an_actor_says_nothing_about_the_role(tmp_path):
    """An id that sounds like an owner gets the roles in the file and no other."""
    path = saved(tmp_path / "roles.json", {"version": 1, "actors": {OWNER: ["preparer"]}})
    assert admission.read_roles(path).actors == {OWNER: ["preparer"]}


WRONG_FORM, IN_CONFLICT = "the file of trusted roles does not have the expected form", "the trusted roles contradict each other"


@pytest.mark.parametrize("content, reason", [
    ("Jane Secret", WRONG_FORM), ("[]", WRONG_FORM), ({}, WRONG_FORM), (ACTORS, WRONG_FORM),
    ({"version": 1}, WRONG_FORM), ({"actors": ACTORS}, WRONG_FORM), ({"version": 0, "actors": ACTORS}, WRONG_FORM),
    ({"version": True, "actors": ACTORS}, WRONG_FORM), ({"version": "Jane Secret", "actors": ACTORS}, WRONG_FORM),
    ({"version": 1, "actors": ACTORS, "names": {PREPARER: "Jane Secret"}}, WRONG_FORM),
    ({"version": 1, "actors": [PREPARER]}, WRONG_FORM), ({"version": 1, "actors": {"Jane Secret": ["preparer"]}}, WRONG_FORM),
    ({"version": 1, "actors": {"org-aegis": ["preparer"]}}, WRONG_FORM),
    ({"version": 1, "actors": {PREPARER: "preparer"}}, WRONG_FORM),
    ({"version": 1, "actors": {PREPARER: ["Jane Secret"]}}, WRONG_FORM),
    ({"version": 1, "actors": {PREPARER: [["preparer"]]}}, WRONG_FORM),
    ({"version": 1, "actors": {PREPARER: ["preparer", "preparer"]}}, IN_CONFLICT),
    ({"version": 1, "actors": {OWNER: ["project_owner", "independent_reviewer"]}}, IN_CONFLICT),
    ('{"version": 1, "actors": {"contributor-001": ["preparer"], "contributor-001": ["project_owner"]}}', IN_CONFLICT),
])
def test_roles_that_are_malformed_or_in_conflict_are_refused_without_showing_them(content, reason, tmp_path):
    with pytest.raises(admission.RolesError) as error:
        admission.read_roles(saved(tmp_path / "roles.json", content))
    assert str(error.value) == reason


def test_roles_that_cannot_be_read_are_refused(tmp_path):
    with pytest.raises(admission.RolesError, match="^the file of trusted roles cannot be read$"):
        admission.read_roles(tmp_path / "missing.json")


@pytest.mark.parametrize("place", ["benchmarks/feature_timing_admission.py", "catalog/../roles.json"])
def test_roles_inside_the_repository_are_refused(place):
    with pytest.raises(admission.RolesError, match="^the file of trusted roles has to be kept outside the repository$"):
        admission.read_roles(ROOT / place)


def test_roles_inside_the_repository_are_refused_however_the_path_is_written(monkeypatch):
    monkeypatch.chdir(ROOT / "benchmarks")
    with pytest.raises(admission.RolesError, match="outside the repository$"):
        admission.read_roles(Path("roles.json"))


def test_roles_inside_the_repository_that_is_looked_up_are_refused_too(tmp_path):
    path = saved(tmp_path / "roles.json", {"version": 1, "actors": ACTORS})
    with pytest.raises(admission.RolesError, match="outside the repository$"):
        admission.read_roles(path, tmp_path)
    with pytest.raises(admission.RolesError, match="outside the repository$"):
        admission.read_roles(ROOT / "roles.json", tmp_path)


def link(path, target):
    try:
        path.symlink_to(target)
    except OSError:
        pytest.skip("this computer does not let the tests make a link")
    return path


def test_a_link_inside_the_repository_does_not_keep_the_roles_outside(tmp_path):
    (tmp_path / "repository").mkdir()
    outside = saved(tmp_path / "roles.json", {"version": 1, "actors": ACTORS})
    with pytest.raises(admission.RolesError, match="outside the repository$"):
        admission.read_roles(link(tmp_path / "repository/roles.json", outside), tmp_path / "repository")


def test_a_link_that_leads_to_itself_is_refused_without_showing_the_path(tmp_path):
    with pytest.raises(admission.RolesError, match="^the file of trusted roles cannot be read$"):
        admission.read_roles(link(tmp_path / "roles.json", tmp_path / "roles.json"))


UNKNOWN = "the trusted roles name no role for this person"
NO_OWNER = "the trusted roles do not name exactly one project owner, so nobody is known to be someone else"
CONTRADICTED = "the trusted roles do not give this person the role that is needed here"
OWNS = "a project owner is no independent reviewer or verifier"
REVIEW, APPROVAL = "ftc:review-record:example.review-1", "ftc:review-record:example.approval"
REVIEWER = RECORDS[REVIEW]["actor"]["actor_id"]


def role_1(actors, *records):
    return sorted((item.record, item.path, item.outcome, item.reason) for item in admission.role_1(records, actors))


def test_role_1_accepts_every_example_with_its_roles():
    assert role_1(ACTORS, *EXAMPLES) == []


def test_role_1_does_not_pass_a_reviewer_an_owner_or_a_verifier_whom_the_roles_do_not_know():
    records = [RECORDS[REVIEW], RECORDS[APPROVAL], RECORDS[ACCESS]]
    for actors in (None, {}, {PREPARER: ["preparer"]}, {REVIEWER: [], OWNER: [], VERIFIER: []}):
        assert role_1(actors, *records) == [
            (ACCESS, "$.verification.verifier", "not_checked", UNKNOWN),
            (APPROVAL, "$.actor", "not_checked", UNKNOWN), (REVIEW, "$.actor", "not_checked", UNKNOWN)]


def prepared():
    return edited(REVIEW, status="prepared", actor_role="preparer", actor={"actor_id": PREPARER, "actor_type": "person"})


OTHER_OWNER = {"project-owner-002": ["project_owner"]}  # so that someone else owns the project


@pytest.mark.parametrize("record, person, names, reason", [
    (RECORDS[REVIEW], REVIEWER, ["preparer"], CONTRADICTED),
    (RECORDS[REVIEW], REVIEWER, ["project_owner"], OWNS),
    (RECORDS[REVIEW], REVIEWER, ["preparer", "project_owner"], OWNS),
    (RECORDS[REVIEW], REVIEWER, ["independent_reviewer", "project_owner"], OWNS),
    (RECORDS[APPROVAL], OWNER, ["preparer"], CONTRADICTED),
    (RECORDS[APPROVAL], OWNER, ["independent_reviewer"], CONTRADICTED),
    (RECORDS[APPROVAL], OWNER, ["preparer", "independent_reviewer"], CONTRADICTED),
    (RECORDS[ACCESS], VERIFIER, ["preparer"], CONTRADICTED),
    (RECORDS[ACCESS], VERIFIER, ["project_owner"], OWNS),
    (RECORDS[ACCESS], VERIFIER, ["independent_reviewer", "project_owner"], OWNS),
    (prepared(), PREPARER, ["independent_reviewer"], CONTRADICTED),
    (prepared(), PREPARER, ["project_owner"], CONTRADICTED)])
def test_role_1_refuses_every_role_that_contradicts_the_trusted_roles(record, person, names, reason):
    others = {} if "project_owner" in names else OTHER_OWNER
    [item] = role_1({person: names} | others, record)
    assert item[0] == record["record_id"] and item[2:] == ("error", reason)
    assert item[1] == ("$.verification.verifier" if record is RECORDS[ACCESS] else "$.actor")


@pytest.mark.parametrize("status", ["changes_requested", "reviewed_with_unresolved_disagreement", "independently_reviewed"])
def test_role_1_looks_at_the_role_whatever_the_review_says(status):
    assert [item[2] for item in role_1({REVIEWER: ["preparer"]} | OTHER_OWNER, edited(REVIEW, status=status))] == ["error"]


@pytest.mark.parametrize("name, record, person, role", [
    ("review", RECORDS[REVIEW], REVIEWER, "independent_reviewer"),
    ("check", RECORDS[ACCESS], VERIFIER, "independent_reviewer"), ("preparer", prepared(), PREPARER, "preparer")])
def test_role_1_accepts_the_declared_role_also_among_others(name, record, person, role):
    assert role_1({person: ["preparer", role] if role != "preparer" else ["preparer"]} | OTHER_OWNER, record) == []


def test_role_1_does_not_know_who_is_independent_or_owns_the_project_without_exactly_one_owner():
    two = {OWNER: ["project_owner"]} | OTHER_OWNER
    for actors, record in (({REVIEWER: ["independent_reviewer"]}, RECORDS[REVIEW]),
                           ({VERIFIER: ["independent_reviewer"]}, RECORDS[ACCESS]),
                           ({REVIEWER: ["independent_reviewer"]} | two, RECORDS[REVIEW]), (two, RECORDS[APPROVAL])):
        assert [item[2:] for item in role_1(actors, record)] == [("not_checked", NO_OWNER)]
    assert role_1({PREPARER: ["preparer"]}, prepared()) == []


@pytest.mark.parametrize("basis", ["independently_checked", "independently_verified"])
@pytest.mark.parametrize("names, outcome", [
    (["project_owner"], "error"), (["preparer"], "error"), ([], "not_checked"), (["independent_reviewer"], None)])
def test_role_1_asks_for_the_role_of_a_verifier_for_every_independent_basis(basis, names, outcome):
    others = {} if "project_owner" in names else OTHER_OWNER
    found = role_1({VERIFIER: names} | others, edited(ACCESS, basis=basis))
    assert [item[2] for item in found] == ([outcome] if outcome else [])


@pytest.mark.parametrize("names, outcome", [(["project_owner"], "error"), (["preparer"], "error"), ([], "not_checked")])
def test_role_1_judges_a_replaced_check_as_long_as_something_current_rests_on_it(names, outcome):
    old, second = RECORDS[ACCESS], "external-verifier-002"
    new = replacing(old, record_id=f"{ACCESS}.new", record_version=1)
    new["verification"] = edited(ACCESS, {"/verification/verifier/value/actor_id": second})["verification"]
    actors = {VERIFIER: names, second: ["independent_reviewer"]} | ({} if "project_owner" in names else OTHER_OWNER)
    claim, assessment = RECORDS[CLAIM], RECORDS[ASSESSMENT]
    assert role_1(actors, old, new) == role_1(actors, old | about(claim), new, without(claim)) == []
    assert [item[0::2] for item in role_1(actors, old, new, claim)] == [(ACCESS, outcome)]
    later = replacing(claim)  # it still rests on the replaced check, over a replaced claim or by itself
    assert [item[2] for item in role_1(actors, old, new, claim, later, assessment)] == [outcome]
    assert role_1(actors, old, new, claim, without(replacing(claim))) == []


@pytest.mark.parametrize("status, outcomes", [
    ("independently_reviewed", ["error"]), ("project_approved", ["error"]), ("changes_requested", [])])
def test_role_1_judges_a_replaced_check_as_long_as_a_current_review_or_approval_is_about_it(status, outcomes):
    old = RECORDS[ACCESS]
    second = "external-verifier-002"
    new = replacing(old, record_id=f"{ACCESS}.new", record_version=1)
    new["verification"] = edited(ACCESS, {"/verification/verifier/value/actor_id": second})["verification"]
    review = edited(APPROVAL if status == "project_approved" else REVIEW, status=status, reviewed_record=ref(old))
    actors = ACTORS | {VERIFIER: ["preparer"], second: ["independent_reviewer"]}
    assert [item[2] for item in role_1(actors, old, new, review)] == outcomes
    assert role_1(actors, old, new, review, replacing(review, record_id=f"{review['record_id']}.new", record_version=1,
                                                      reviewed_record=ref(new))) == []


def without(claim):
    """A claim that cites no evidence."""
    return {name: value for name, value in claim.items() if name not in ("direct_access_support", "evidence")}


def test_role_1_knows_no_role_of_an_organization_whatever_it_declares():
    organization = {"actor_id": "org-aegis", "actor_type": "organization"}
    for record in (RECORDS[REVIEW], RECORDS[APPROVAL], prepared()):
        assert [item[2:] for item in role_1(ACTORS, record | {"actor": organization})] == [("not_checked", UNKNOWN)]


def test_role_1_takes_no_role_from_an_id():
    named_like_a_reviewer = edited(REVIEW, {"/actor/actor_id": "contributor-007"})
    assert role_1({"contributor-007": ["independent_reviewer"]} | OTHER_OWNER, named_like_a_reviewer) == []
    assert [item[2] for item in role_1({REVIEWER: ["preparer"]} | OTHER_OWNER, RECORDS[REVIEW])] == ["error"]


def test_role_1_does_not_ask_for_the_role_of_a_check_that_is_only_reported():
    assert role_1(ACTORS, next(record for record in EXAMPLES if record.get("basis") == "reported_external_check")) == []


def test_roles_with_more_than_one_project_owner_are_refused(tmp_path):
    path = saved(tmp_path / "roles.json", {"version": 1, "actors": {OWNER: ["project_owner"]} | OTHER_OWNER})
    with pytest.raises(admission.RolesError, match="^the trusted roles name more than one project owner$"):
        admission.read_roles(path)


# PREP-1: who answers for a record

HISTORICAL = load("valid/aegis-examples.json")["records"]


def test_the_81_examples_of_an_organization_are_known_by_their_whole_content():
    assert len(HISTORICAL) == 81 and all(record["prepared_by"]["actor_id"] == "org-aegis" for record in HISTORICAL)
    assert [admission.is_historical(record) for record in HISTORICAL] == [True] * 81
    assert list(admission.prep_1(EXAMPLES)) == []


def test_prep_1_refuses_a_new_or_changed_record_for_which_only_an_organization_answers():
    new = HISTORICAL[0] | {"record_id": f"{HISTORICAL[0]['record_id']}.new"}
    changed = HISTORICAL[0] | {"notes": "Changed for this case."}
    found = [(item.record, item.path, item.outcome) for item in admission.prep_1([new, changed])]
    assert found == [(record["record_id"], "$.prepared_by", "not_established") for record in (new, changed)]


def test_prep_1_accepts_a_later_version_by_a_person_and_leaves_the_old_one_as_it_was():
    old = next(record for record in HISTORICAL if record["record_type"] == "source-field")
    new = old | {"record_version": 2, "prepared_by": {"actor_id": PREPARER, "actor_type": "person"},
                 "supersedes": {"record": ref(old, record_sha256=catalog.record_sha256(SCHEMAS, old)),
                                "relation": "new_version", "reason": "Prepared again by a person."}}
    assert catalog.structural_issues(SCHEMAS, new) == [] and list(admission.prep_1([old, new])) == []


BAD_EXAMPLES = {  # what stands in the file of the examples: the reason why it cannot be used
    "missing": (None, "cannot be read"),
    "no JSON": ("Jane Secret", "is no valid JSON"),
    "empty": ("", "is no valid JSON"),
    "repeated key": ('{"records": [], "records": []}', "is no valid JSON"),
    "a list": (HISTORICAL, "holds no list of records"),
    "no records": ({"Secret": 1}, "holds no list of records"),
    "records of another type": ({"records": {"Secret": 1}}, "holds no list of records"),
    "records as text": ({"records": "Secret"}, "holds no list of records"),
    "null records": ({"records": None}, "holds no list of records"),
    "a text among the records": ({"records": [*HISTORICAL[1:], "Secret"]}, "holds something that is no record"),
    "null among the records": ({"records": [*HISTORICAL, None]}, "holds something that is no record"),
    "a list among the records": ({"records": [HISTORICAL]}, "holds something that is no record"),
    "one missing": ({"records": HISTORICAL[1:]}, "does not hold the approved records"),
    "none": ({"records": []}, "does not hold the approved records"),
    "one twice": ({"records": [*HISTORICAL, HISTORICAL[0]]}, "does not hold the approved records"),
    "one changed": ({"records": [HISTORICAL[0] | {"notes": "Secret"}, *HISTORICAL[1:]]}, "does not hold the approved records")}


@pytest.fixture
def examples_as(tmp_path, monkeypatch):
    def replace(content):
        path = tmp_path / "Secret" / "examples.json"
        path.parent.mkdir()
        monkeypatch.setattr(admission, "EXAMPLES", path if content is None else saved(path, content))
        admission._historical.cache_clear()
    yield replace
    admission._historical.cache_clear()


@pytest.mark.parametrize("name", BAD_EXAMPLES)
def test_the_command_checks_nothing_when_the_81_examples_cannot_be_trusted(name, examples_as, tmp_path, capsys):
    content, reason = BAD_EXAMPLES[name]
    examples_as(content)
    for record in (plain_record(), {"records": HISTORICAL}):
        answer = admission.main([str(saved(tmp_path / "record.json", record))])
        assert answer == f"the file of the 81 approved examples {reason}, so nothing was checked."
        assert capsys.readouterr() == ("", "")


def test_the_command_checks_nothing_when_an_example_cannot_be_hashed(examples_as, tmp_path, monkeypatch):
    examples_as({"records": HISTORICAL})

    def refuse(_):
        raise catalog.CatalogError("Secret")
    monkeypatch.setattr(catalog, "canonical_bytes", refuse)
    answer = admission.main([str(saved(tmp_path / "record.json", plain_record()))])
    assert answer == "the file of the 81 approved examples holds something that is no record, so nothing was checked."


def test_no_example_is_taken_for_a_new_record_when_the_examples_cannot_be_trusted(examples_as):
    examples_as({"records": HISTORICAL[1:]})
    for question in (lambda: admission.is_historical(HISTORICAL[0]), lambda: list(admission.prep_1(HISTORICAL)),
                     lambda: admission.check(HISTORICAL, None, ACTORS)):
        with pytest.raises(admission.ExamplesError):
            question()


def test_the_examples_are_read_whatever_order_they_have(examples_as):
    examples_as({"records": HISTORICAL[::-1]})
    assert all(map(admission.is_historical, HISTORICAL))


# Which findings that are not certain stand behind a definite conclusion

CLAIM, CONTEXT = "ftc:temporal-claim:example.balance.available", "ftc:decision-context:example.decision"
BEHIND = {kind: f"a definite {kind} conclusion is affected by it, so it is refused" for kind in ("positive", "negative")}
APART = "no definite conclusion is affected by it, so it stays open"
NOT_KNOWN = "whether a definite conclusion is affected by it is not known, so it is refused"


def uncertain(record, rule="TIME-1", related=""):
    return semantics._finding(record, "$", rule, "indeterminate", "Invented.", related)


def bearing(record, *records, **more):
    return tuple(admission.bearing(records or [record], uncertain(record, **more)))[:2]


def undecided(outcome="indeterminate"):
    """An assessment that came to no conclusion."""
    return refusal() | {"outcome": outcome}


def without_claim(record_id=CLAIM):
    """A claim that states no time."""
    return edited(record_id, statement={"state": "unknown", "reason": "Invented."})


def negative_case(name="negative", number=0):
    """A definite negative about a field of its own and all that stands behind it. The order of its times is open."""
    release = [record for record in RECORDS.values() if record["record_type"] == "source-release"
               and record["record_id"] != RELEASED["subject"]["record_id"]
               and record["data_source"]["record_id"] != semantics.AUTO_SOURCE][number]
    field = edited("ftc:source-field:example.balance", record_id=f"ftc:source-field:example.{name}",
                   data_source=release["data_source"], observed_in=[ref(release)])
    [publication] = publications(AT_DECISION)
    publication |= {"record_id": f"ftc:temporal-claim:example.{name}", "subject": ref(release)}
    context = for_others() | {"record_id": f"ftc:decision-context:example.{name}"}
    check = RELEASE_CHECK | about(publication) | {"record_id": f"ftc:evidence-record:example.{name}"}
    assessment = refusal() | {"record_id": f"ftc:assessment:example.{name}", "temporal_claims": [ref(publication)],
                              "decision_context": ref(context), "subject": ref(field)}
    return assessment, context, publication, check, field


def outcomes_of_the_schema():
    found = set()
    schema = json.loads((FIXTURES.parent / f"schemas/{catalog.VERSION}/assessment.schema.json").read_bytes())
    for node in catalog._subschemas(schema):
        field = node["properties"].get("outcome") if isinstance(node.get("properties"), dict) else None
        found |= set(field.get("enum", [field["const"]] if "const" in field else [])) if isinstance(field, dict) else set()
    return found


def test_every_outcome_of_an_assessment_is_positive_or_negative_or_no_conclusion():
    groups = admission.POSITIVE, admission.NEGATIVE, admission.NO_CONCLUSION
    assert set().union(*groups) == outcomes_of_the_schema() and sum(map(len, groups)) == len(outcomes_of_the_schema())


@pytest.mark.parametrize("outcome, conclusion", [
    ("supported_in_scope", "positive"), ("supported", "positive"), ("observed", "positive"), ("confirmed", "positive"),
    ("demonstrated_in_scope", "positive"), ("uses_post_decision_information", "positive"),
    ("not_available_through_release_and_channel", "negative"), ("not_ready", "negative"), ("excluded", "negative"),
    ("not_observed_in_window", "negative"), ("no_material_effect_in_stated_test", "negative"),
    ("no_such_use_found", "negative"),
    ("indeterminate", "undecided"), ("not_established", "undecided"), ("conflicting", "undecided"),
    ("not_assessed", "undecided"), ("not_determinable", "undecided"), ("not_applicable", "undecided"),
    ("potential_not_proven", "undecided"), ("not_demonstrated", "undecided"), ("a new outcome", None)])
def test_a_missing_proof_is_no_negative_conclusion(outcome, conclusion):
    assessment = undecided(outcome)
    assert admission._conclusion(assessment) == conclusion
    answer = admission.bearing([assessment], uncertain(assessment))
    assert answer == {"undecided": (False, "", ""), None: (None, "", "")}.get(conclusion, (True, ASSESSMENT, conclusion))


def test_what_counts_as_undecided_for_a_check_is_no_conclusion_here_either():
    assert set(admission.UNDECIDED) - {None} <= admission.NO_CONCLUSION


def test_a_finding_on_a_positive_claim_or_assessment_stands_behind_it():
    for name in (CLAIM, ASSESSMENT, "ftc:review-record:example.review-1", "ftc:review-record:example.approval"):
        assert bearing(RECORDS[name]) == (True, name)


def test_a_finding_on_a_definite_negative_stands_behind_it():
    assert bearing(refusal()) == (True, ASSESSMENT)
    assert bearing(RECORDS[CONTEXT], RECORDS[CONTEXT], refusal()) == (True, ASSESSMENT)


def test_a_finding_on_an_undecided_record_stands_behind_no_conclusion():
    for record in (undecided(), without_claim()):
        assert bearing(record) == (False, "")
    review = edited("ftc:review-record:example.review-1", status="changes_requested", reviewed_record=ref(undecided()))
    assert bearing(review, review, undecided()) == (False, "")


def test_a_finding_stands_behind_every_positive_claim_that_rests_on_its_record_also_over_others():
    access, claim, assessment = map(RECORDS.get, (ACCESS, CLAIM, ASSESSMENT))
    assert bearing(access, access, claim) == (True, CLAIM)
    middle = without_claim()
    assert bearing(access, access, middle, assessment) == (True, ASSESSMENT)
    assert bearing(RECORDS[CONTEXT], RECORDS[CONTEXT], undecided(), assessment | {"record_id": f"{ASSESSMENT}.other"}) == (
        True, f"{ASSESSMENT}.other")


def test_a_finding_on_what_only_an_undecided_assessment_rests_on_stands_behind_no_conclusion():
    assert bearing(RECORDS[CONTEXT], RECORDS[CONTEXT], undecided()) == (False, "")


def test_evidence_about_a_positive_claim_stands_behind_it_also_when_the_claim_does_not_cite_it():
    assessment, context, publication, check, *_ = open_result("indeterminate")
    assert bearing(check, assessment, context, publication, check) == (True, publication["record_id"])


def test_a_finding_that_names_a_positive_claim_stands_behind_it():
    assert bearing(undecided(), undecided(), RECORDS[CLAIM], related=CLAIM) == (True, CLAIM)


def test_what_a_conclusion_only_names_as_its_predecessor_does_not_affect_it():
    unsettled = of_another_field(undecided())
    assert bearing(unsettled, unsettled, RECORDS[CLAIM] | {"supersedes": {"record": ref(unsettled)}}) == (False, "")


@pytest.mark.parametrize("field, record", [("conflicts_with", RECORDS[CLAIM]), ("conflicting_evidence", refusal())],
                         ids=["positive", "negative"])
def test_a_finding_on_what_a_conclusion_names_as_a_contradiction_calls_it_into_question(field, record):
    access = elsewhere_seen(RECORDS[ACCESS]) | {"record_id": f"{ACCESS}.other"}
    other = of_another_field(undecided())
    named, other = record | {field: [ref(access)]}, other | {"evidence": [ref(access)]}
    assert bearing(access, access, named) == bearing(access, access, named, other) == (True, record["record_id"])


def test_a_finding_on_what_contradicts_the_evidence_of_a_conclusion_calls_it_into_question():
    first, claim = RECORDS[ACCESS], RECORDS[CLAIM]
    second = elsewhere_seen(first) | {"record_id": f"{ACCESS}.other"}
    other = of_another_field(undecided()) | {"evidence": [ref(second)]}
    for pair in ([first, second | {"conflicts_with": [ref(first)]}], [first | {"conflicts_with": [ref(second)]}, second]):
        assert bearing(second, *pair, claim, other) == (True, CLAIM)


@pytest.mark.parametrize("field, record", [("conflicts_with", RECORDS[CLAIM]), ("conflicting_evidence", refusal())],
                         ids=["positive", "negative"])
def test_a_newer_version_of_a_contradiction_calls_the_same_conclusion_into_question(field, record):
    first = elsewhere_seen(RECORDS[ACCESS])
    second = replacing(first)
    latest, other = replacing(second), of_another_field(undecided())
    other |= {"evidence": [ref(second), ref(latest)]}
    for finding in (second, latest):
        named = without_support(record) | {field: [ref(first)]}
        assert bearing(finding, first, second, latest, named, other) == (True, record["record_id"])


def elsewhere_seen(access):
    """The same access to another field, so that it is about another question."""
    return edited(access["record_id"], {"/access_observation/source_field/record_id": "ftc:source-field:example.another"})


@pytest.mark.parametrize("conclusion", [RECORDS[CLAIM], RECORDS[ASSESSMENT], refusal()], ids=["claim", "positive", "negative"])
@pytest.mark.parametrize("change, answer", [
    ({}, True), ({"source_field/record_id": "ftc:source-field:example.another"}, False),
    ({"accessing_party/party_class": "another-party"}, False), ({"access_channel/channel_id": "another-channel"}, False)],
    ids=["same question", "another field", "another party", "another channel"])
def test_an_access_that_no_conclusion_names_affects_those_about_the_same_question(change, answer, conclusion):
    alone = without_support(conclusion)
    changes = {f"/access_observation/{path}": value for path, value in change.items()}
    access = edited(ACCESS, changes, record_id=f"{ACCESS}.other")
    other = of_another_field(undecided("not_established")) | {"evidence": [ref(access)]}
    found = bearing(access, access, RECORDS[CONTEXT], alone, other)
    assert found == ((True, conclusion["record_id"]) if answer else (False, ""))


def of_another_field(assessment):
    """The assessment under another id and about another field, so that it answers another question."""
    subject = {"record_id": "ftc:source-field:example.unrelated", "record_version": 1}
    return assessment | {"record_id": f"{ASSESSMENT}.other", "subject": subject}


@pytest.mark.parametrize("conclusion", [RECORDS[CLAIM], RECORDS[ASSESSMENT], refusal()], ids=["claim", "positive", "negative"])
def test_what_an_undecided_result_rests_on_affects_a_conclusion_about_the_same_question(conclusion):
    """The evidence tells no question itself, but the undecided assessment does. The other field is the control."""
    alone, context = without_support(conclusion), RECORDS[CONTEXT]
    check = RELEASE_CHECK | about() | {"record_id": "ftc:evidence-record:example.other"}
    same = undecided() | {"record_id": f"{ASSESSMENT}.other", "evidence": [ref(check)]}
    assert bearing(check, check, context, alone, same) == (True, conclusion["record_id"])
    assert bearing(check, check, context, alone, of_another_field(same)) == (False, "")


def test_it_is_not_known_whether_an_external_answer_to_the_same_question_is_affected():
    access = edited(ACCESS, record_id=f"{ACCESS}.other")
    external = without_support(RECORDS[ASSESSMENT]) | {"authority": "external_reference"}
    del external["outcome"]
    other = of_another_field(undecided()) | {"evidence": [ref(access)]}
    assert bearing(access, access, RECORDS[CONTEXT], external, other) == (None, "")
    assert bearing(access, access, RECORDS[CONTEXT], of_another_field(external) | {"record_id": f"{ASSESSMENT}.external"},
                   other | {"subject": {"record_id": "ftc:source-field:example.third", "record_version": 1}}) == (False, "")


def test_what_a_review_or_a_trigger_brings_against_a_conclusion_calls_it_into_question():
    check = RELEASE_CHECK | about() | {"record_id": "ftc:evidence-record:example.other"}
    other = of_another_field(undecided()) | {"evidence": [ref(check)]}
    review = edited("ftc:review-record:example.review-1", status="changes_requested", reviewed_record=ref(refusal()),
                    own_check={"sources": [{"evidence": ref(check)}]})
    trigger = next(record for record in EXAMPLES if record["record_type"] == "reassessment-trigger")
    trigger = trigger | {"evidence": [ref(check)], "affected": [ref(refusal())]}
    for record in (review, trigger):
        assert bearing(check, check, refusal(), other, record) == (True, ASSESSMENT)
    assert bearing(review, review, refusal()) == (True, ASSESSMENT)


def test_a_replaced_conclusion_about_the_same_question_is_no_longer_asserted():
    old = without_support(refusal())
    newer = replacing(old, outcome="indeterminate")
    assert bearing(newer, newer, old, RECORDS[CONTEXT]) == (False, "")


def without_support(record):
    return {field: value for field, value in record.items() if field not in ("evidence", "support", "direct_access_support",
                                                                             "temporal_claims")}


def test_what_a_conclusion_does_not_say_about_its_party_or_channel_may_be_the_same():
    access = edited(ACCESS, record_id=f"{ACCESS}.other")
    other = of_another_field(undecided()) | {"evidence": [ref(access)]}
    vague = {field: value for field, value in without_support(RECORDS[CLAIM]).items() if field != "access"}
    assert bearing(access, access, vague, other) == (True, CLAIM)
    assert bearing(access, access, without_support(refusal()), other) == (True, ASSESSMENT)  # its context is not there


def test_a_claim_about_another_time_than_availability_is_not_about_the_question_of_an_access():
    access, label = edited(ACCESS, record_id=f"{ACCESS}.other"), PHASE_2B["ftc:temporal-claim:example.balance.label"]
    other = of_another_field(undecided()) | {"evidence": [ref(access)]}
    assert bearing(access, access, label, other) == (False, "")


def test_two_undecided_results_about_the_same_question_do_not_make_each_other_definite():
    access, first = RECORDS[ACCESS], undecided()
    assert bearing(access, access, RECORDS[CONTEXT], first | {"evidence": [ref(access)]}, without_claim()) == (False, "")


@pytest.mark.parametrize("change, answer", [
    ({}, True), ({"/subject/record_id": "ftc:source-release:example.another"}, False),
    ({"/publication_channel/channel_id": "another-channel"}, False)], ids=["same file", "another file", "another channel"])
def test_two_claims_about_the_publication_of_one_file_are_about_the_same_question(change, answer):
    """The first claim says no time, and only it rests on the check."""
    check = RELEASE_CHECK | about() | {"record_id": "ftc:evidence-record:example.other"}
    dated = {field: value for field, value in RELEASED.items() if field != "evidence"}
    unstated = dated | {"record_id": "ftc:temporal-claim:example.other", "evidence": [ref(check)],
                        "statement": {"state": "unknown", "reason": "Invented."}}
    for path, value in change.items():
        _, field, name = path.split("/")
        unstated |= {field: unstated[field] | {name: value}}
    assert bearing(check, check, dated, unstated) == ((True, dated["record_id"]) if answer else (False, ""))


def test_an_uncertain_context_affects_only_the_conclusions_that_use_it():
    """The same field, party and channel were assessed for two decisions, or the open result was settled in another context."""
    certain, uncertain_one = RECORDS[CONTEXT], RECORDS[CONTEXT] | {"record_id": f"{CONTEXT}.other"}
    first = undecided() | {"record_id": f"{ASSESSMENT}.other", "decision_context": ref(uncertain_one)}
    for definite in (refusal(), RECORDS[ASSESSMENT], replacing(first, outcome=admission.availability.NEGATIVE,
                                                               decision_context=ref(certain))):
        assert bearing(uncertain_one, certain, uncertain_one, first, definite) == (False, "")
        used = definite | {"decision_context": ref(uncertain_one)}
        assert bearing(uncertain_one, certain, uncertain_one, first, used) == (True, definite["record_id"])


def test_another_access_about_the_same_question_is_no_conclusion():
    access, second = RECORDS[ACCESS], edited(ACCESS, record_id=f"{ACCESS}.other")
    result = undecided() | {"evidence": [ref(access)]}
    assert bearing(access, access, second, RECORDS[CONTEXT], result) == (False, "")


def test_an_assessment_of_another_kind_is_not_about_the_question_of_an_access():
    access = edited(ACCESS, record_id=f"{ACCESS}.other")
    other = of_another_field(undecided()) | {"evidence": [ref(access)]}
    leakage = without_support(RECORDS[ASSESSMENT]) | {"family": "feature_leakage", "outcome": "excluded"}
    assert bearing(access, access, RECORDS[CONTEXT], leakage, other) == (False, "")


def test_evidence_without_an_access_is_about_no_question_that_others_could_share():
    check = RELEASE_CHECK | about() | {"record_id": "ftc:evidence-record:example.other"}
    other = of_another_field(undecided()) | {"evidence": [ref(check)]}
    leakage = without_support(RECORDS[ASSESSMENT]) | {"family": "feature_leakage", "outcome": "excluded"}
    assert bearing(check, check, leakage, other) == (False, "")


def test_a_contradiction_alone_never_makes_a_finding_harmless():
    access = RECORDS[ACCESS]
    assert bearing(access, access, undecided() | {"evidence": [], "conflicting_evidence": [ref(access)]}) == (None, "")


def test_a_review_is_about_a_record_and_does_not_rest_on_it():
    review = edited("ftc:review-record:example.review-1", reviewed_record=ref(undecided()))
    assert bearing(undecided(), undecided(), review) == (False, "")


def test_it_is_not_taken_for_harmless_when_nothing_shows_what_rests_on_a_finding():
    context, usage = RECORDS[CONTEXT], edited(USAGE["record_id"], decision_context=ref(RECORDS[CONTEXT]))
    elsewhere = edited(ASSESSMENT, authority="external_reference")
    del elsewhere["outcome"]
    unknown = undecided() | {"outcome": "a new outcome"}
    for record, records in ((context, [context]), (context, [undecided()]), (context, [context, usage]),
                            (context, [context, usage, undecided()]), (context, [context, elsewhere, undecided()]),
                            (elsewhere, [elsewhere]), (unknown, [unknown])):
        assert bearing(record, *records) == (None, "")
    assert bearing(undecided(), undecided(), related="ftc:temporal-claim:example.missing") == (None, "")
    newer = context | {"record_version": 2}
    assert bearing(newer, newer, context, undecided()) == (None, "")


def test_an_assessment_of_another_source_is_never_taken_for_harmless():
    elsewhere = edited(ASSESSMENT, authority="external_reference", record_id=f"{ASSESSMENT}.elsewhere")
    del elsewhere["outcome"]
    assert bearing(elsewhere, elsewhere, undecided() | {"evidence": [ref(elsewhere)]}) == (None, "")


def replacing(record, **fields):
    return record | {"record_version": record["record_version"] + 1} | fields | {
        "supersedes": {"record": ref(record), "relation": "correction", "reason": "Invented."}}


def test_a_finding_on_a_newer_version_also_stands_behind_what_rests_on_the_replaced_one():
    context, positive = RECORDS[CONTEXT], edited(ASSESSMENT)
    newer = replacing(context)
    latest = replacing(newer)
    unsettled = undecided() | {"record_id": f"{ASSESSMENT}.unsettled", "decision_context": ref(latest)}
    for record in (newer, latest):
        assert bearing(record, context, newer, latest, positive, unsettled) == (True, ASSESSMENT)
    assert bearing(latest, context, newer, latest, unsettled) == (False, "")


def test_a_result_that_corrects_a_positive_one_does_not_stand_behind_it():
    negative = admission.availability.NEGATIVE
    for outcome, answer in ((negative, (True, ASSESSMENT, "negative")), ("indeterminate", (False, "", ""))):
        newer = replacing(RECORDS[ASSESSMENT], outcome=outcome)
        assert admission.bearing([newer, RECORDS[ASSESSMENT]], uncertain(newer)) == answer


def test_a_trigger_settles_nothing_about_a_finding_and_does_not_disturb_an_undecided_assessment():
    trigger = next(record for record in EXAMPLES if record["record_type"] == "reassessment-trigger")
    access = RECORDS[ACCESS]
    excluded = trigger | {"evidence": [ref(access)], "excluded": [{"record": ref(RECORDS[ASSESSMENT]), "reason": "Invented."}]}
    assert bearing(access, access, excluded) == bearing(excluded, excluded) == (None, "")
    for fields in ({"affected": [ref(undecided())]}, {"excluded": [{"record": ref(undecided()), "reason": "Invented."}]}):
        assert bearing(undecided(), undecided(), trigger | fields) == (False, "")


def test_what_rests_on_a_record_that_a_finding_names_counts_too():
    assert bearing(undecided(), undecided(), RECORDS[ACCESS], RECORDS[CLAIM], related=ACCESS) == (True, CLAIM)
    assert bearing(undecided(), undecided(), RECORDS[CLAIM] | {"record_version": 2}, related=CLAIM) == (True, CLAIM)
    source = RECORDS["ftc:data-source:uci-350"]
    assert bearing(undecided(), undecided(), source, related=source["record_id"]) == (None, "")


def test_a_circle_of_records_ends():
    first, second = edited(ASSESSMENT), undecided() | {"record_id": f"{ASSESSMENT}.second"}
    first |= {"outcome": "not_established", "evidence": [ref(second)]}
    second |= {"evidence": [ref(first)]}
    assert bearing(first, first, second) == (False, "")
    context = RECORDS[CONTEXT] | {"record_id": f"{CONTEXT}.first"}
    other = RECORDS[CONTEXT] | {"supersedes": {"record": ref(context)}}
    context |= {"supersedes": {"record": ref(other)}}
    assert bearing(context, context, other) == (None, "")


# The whole gate

NAMES = ["Phase 2A", "Phase 2B", "Phase 2C", "TEXT-1", "REF-3", "MARK-1", "VER-4", "ROLE-1", "PREP-1"]
FILES = (*VALID, LINKS, NEW, NEW_REVIEWS)
PROVES_NOTHING = ("No record is admitted or approved by this. It is no proof of an independent human review, of the absence of "
                  "leakage or of model validity.")


def run(tmp_path, *files, actors=ACTORS, repository=ROOT):
    content = actors if isinstance(actors, str) else {"version": 1, "actors": actors}
    options = [] if actors is None else ["--roles", str(saved(tmp_path / "roles.json", content))]
    command = [sys.executable, "-B", str(ROOT / "benchmarks/feature_timing_admission.py"), "--repository", str(repository)]
    return subprocess.run([*command, *options, *map(str, files)], capture_output=True, text=True, encoding="utf-8")


def stages(text):
    return dict(line.removeprefix("Stage ").split(": ", 1) for line in text.splitlines() if line.startswith("Stage "))


def lines_of(name, text):
    return [line for line in text.splitlines() if line.startswith(f"{name}: ")]


def test_the_gate_runs_the_phases_as_they_are_and_then_each_rule_of_its_own():
    records = [edited(ACCESS, {"/verification/steps/source": {"assumption": "Invented."}}, scope="TBD"),
               *(record for record in EXAMPLES if record["record_id"] != ACCESS)]
    result = admission.check(records, ROOT, ACTORS)
    phases = reviews.check(records, ROOT, ACTORS)
    assert list(result) == NAMES
    assert sorted(result["Phase 2A"] + result["Phase 2B"]) == phases.before and result["Phase 2C"] == phases.reviews
    of_2a = {rule.__name__.upper().replace("_", "-") for rule in semantics.RULES} | {"LOC-1"}
    assert {item.rule for item in result["Phase 2A"]} <= of_2a
    assert {item.rule for item in result["Phase 2B"]} <= reviews.OF_PHASE_2B
    assert places(result["TEXT-1"]) == [["$.scope", "error"]]
    assert places(result["VER-4"]) == [["$.verification.steps", "not_established"]]


def test_the_rules_of_the_gate_run_also_when_phase_2a_stopped_the_others():
    records = [edited(ACCESS, scope="TBD"), edited(ACCESS, scope="TBD")]
    result = admission.check(records, None, ACTORS)
    assert result["Phase 2B"] is None and result["Phase 2C"] is None and "ID-1" in {item.rule for item in result["Phase 2A"]}
    assert places(result["TEXT-1"]) == [["$.scope", "error"]]


@needs_history
def test_the_command_refuses_no_example_and_shows_every_stage(tmp_path):
    result = run(tmp_path, *FILES)
    assert (result.returncode, result.stderr) == (0, "")
    shown = stages(result.stdout)
    assert list(shown) == NAMES
    people = {name: len(lines_of(name, result.stdout)) for name in NAMES}
    assert sum(people.values()) == 159 and shown == {name: f"no refusal, {people[name]} for a person" for name in NAMES}
    digest = hashlib.sha256((tmp_path / "roles.json").read_bytes()).hexdigest()
    assert f"Trusted roles: version 1, SHA-256 {digest}" in result.stdout.splitlines()
    assert "123 records: 42 looked at as records put forward, 81 historical examples of an organization counted apart." in \
        result.stdout.splitlines()
    assert result.stdout.splitlines()[-1] == (
        f"No rule refused a record. 159 places need a person and are not confirmed. {PROVES_NOTHING}")


@needs_history
def test_the_command_fails_without_roles_where_a_role_decides_something(tmp_path):
    for actors in (None, {}):
        result = run(tmp_path, *FILES, actors=actors)
        assert result.returncode == 1 and "Phase 2C: " in result.stderr and ": not_checked: " in result.stderr
        assert ("Trusted roles: none were given" if actors is None else "Trusted roles: version 1, ") in result.stdout
        assert PROVES_NOTHING not in result.stdout


def test_the_command_fails_when_the_roles_do_not_know_someone_whose_role_decides(tmp_path):
    known = {person: names for person, names in ACTORS.items() if person != VERIFIER}
    result = run(tmp_path, *FILES, actors=known)
    assert result.returncode == 1 and lines_of("ROLE-1", result.stderr)
    assert all(": not_checked: " in line for line in lines_of("ROLE-1", result.stderr))


@needs_history
@pytest.mark.parametrize("person, names", [
    (VERIFIER, ["preparer"]), (REVIEWER, ["preparer"]), (OWNER, ["independent_reviewer"])])
def test_the_command_fails_when_the_roles_contradict_a_record(person, names, tmp_path):
    others = OTHER_OWNER if person == OWNER else {}
    result = run(tmp_path, *FILES, actors=ACTORS | others | {person: names})
    assert result.returncode == 1 and lines_of("ROLE-1", result.stderr)
    assert all(line.endswith(f": error: {CONTRADICTED}") for line in lines_of("ROLE-1", result.stderr))


def test_the_command_checks_nothing_with_two_project_owners(tmp_path):
    result = run(tmp_path, *FILES, actors=ACTORS | OTHER_OWNER)
    assert result.returncode == 1 and result.stdout == ""
    assert result.stderr.strip() == "the trusted roles name more than one project owner, so nothing was checked."


def test_the_command_needs_no_roles_where_no_role_decides(tmp_path):
    alone = saved(tmp_path / "record.json", {"records": [plain_record()]})
    result = run(tmp_path, alone, actors=None)
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("1 record: 1 looked at as a record put forward, 0 historical examples of an organization")


def plain_record():
    """A data source for which a person answers."""
    return edited("ftc:data-source:uci-350", prepared_by={"actor_id": PREPARER, "actor_type": "person"},
                  record_id="ftc:data-source:example.plain", terms_of_use={"state": "not_applicable", "reason": "Invented."})


@pytest.mark.parametrize("content", ["Jane Secret", '{"version": 1, "actors": {"Jane Secret": ["preparer"]}}'])
def test_the_command_checks_nothing_with_roles_that_it_cannot_use_and_shows_nothing_of_them(content, tmp_path):
    result = run(tmp_path, *FILES, actors=content)
    assert result.returncode == 1 and result.stdout == "" and "Secret" not in result.stderr
    assert result.stderr.strip() == f"{WRONG_FORM}, so nothing was checked."


def test_the_command_never_shows_who_has_a_role(tmp_path):
    result = run(tmp_path, *FILES)
    shown = result.stdout + result.stderr
    assert not any(person in shown for person in ACTORS) and str(tmp_path) not in shown


def test_the_command_stops_at_the_structure(tmp_path):
    wrong = saved(tmp_path / "record.json", edited(ASSESSMENT, rationale=""))
    result = run(tmp_path, wrong)
    assert result.returncode == 1 and result.stdout == ""
    assert result.stderr.splitlines()[-1] == "The structure is wrong, so no other rule was run."


def test_the_command_says_what_did_not_run_after_an_error_of_phase_2a(tmp_path):
    twice = saved(tmp_path / "record.json", {"records": [plain_record(), plain_record() | {"notes": "tbd"}]})
    result = run(tmp_path, twice)
    shown = stages(result.stdout)
    assert result.stdout.startswith("2 records: 2 looked at as records put forward, 0 historical examples of an organization")
    assert result.returncode == 1 and shown["Phase 2A"].startswith("1 error, ")
    assert shown["Phase 2B"] == shown["Phase 2C"] == "not run, because Phase 2A did not pass"
    assert lines_of("TEXT-1", result.stderr) == [
        "TEXT-1: ftc:data-source:example.plain version 1: $.notes: TEXT-1: error: the text is only a placeholder"]


def gate(tmp_path, *records):
    """The answer of the command for the examples together with some records, and the lines about what is not certain."""
    result = run(tmp_path, *FILES, saved(tmp_path / "more.json", {"records": list(records)}))
    texts = (result.stdout, result.stderr)
    return result, *([line for line in text.splitlines() if ": indeterminate: " in line and not line.startswith("Undecided")]
                     for text in texts)


def open_context(outcome):
    """An assessment with this outcome in a context of its own, for which it is not certain that its decision time holds."""
    assessment, _, *others = negative_case()
    alone = edited(CONTEXT, {"/decision_time/value": between(day("2030-03-10"), SOMEWHERE | {"value": "2030-03-10"})},
                   record_id="ftc:decision-context:example.alone")
    return [assessment | {"outcome": outcome, "decision_context": ref(alone)}, alone, *others]


@needs_history
def test_the_command_passes_with_an_open_order_apart_from_any_conclusion_and_shows_it(tmp_path):
    result, [shown], refused = gate(tmp_path, *open_context("indeterminate"))
    assert (result.returncode, result.stderr, refused) == (0, "", [])
    assert shown.startswith("Phase 2A: ftc:decision-context:example.alone version 1: $.decision_time.value: TIME-1: ")
    assert shown.endswith(f" [{APART}]")
    assert stages(result.stdout)["Phase 2A"].startswith("1 indeterminate, ")
    assert "1 finding is indeterminate. No definite conclusion is affected by it, but it is not resolved." in result.stdout
    assert not re.search(r"\b(verified|passed|confirmed)\b", shown)


@needs_history
def test_the_same_open_order_fails_the_command_behind_a_definite_negative(tmp_path):
    result, shown, refused = gate(tmp_path, *open_context(admission.availability.NEGATIVE))
    assert result.returncode == 1 and shown == []
    assert any("ftc:decision-context:example.alone" in line and
               line.endswith(f" [{BEHIND['negative']}: ftc:assessment:example.negative]") for line in refused)


@needs_history
def test_the_command_fails_for_an_uncertain_publication_behind_not_available(tmp_path):
    result, shown, [refused] = gate(tmp_path, *negative_case())
    assert result.returncode == 1 and shown == [] and result.stderr.splitlines() == [refused]
    assert refused.startswith("Phase 2B: ftc:assessment:example.negative version 1: $.temporal_claims: PUB-1: indeterminate: ")
    assert refused.endswith(f" [{BEHIND['negative']}: ftc:assessment:example.negative]")
    assert PROVES_NOTHING not in result.stdout


@needs_history
def test_the_command_fails_for_an_uncertain_contradiction_of_a_definite_negative(tmp_path):
    """An undecided assessment that also cites the evidence does not make it harmless."""
    (assessment, *others), odd = late_case(), SOMEWHERE | {"value": "2030-03-20"}
    access = edited(ACCESS, {"/collected_at/value": between(day("2030-03-20"), odd),
                             "/access_observation/access_channel/channel_id": "another-channel"}, record_id=f"{ACCESS}.other")
    named = [ref(access), ref(RECORDS[ACCESS])]
    second, *more = open_result("indeterminate", "second", 1)
    second |= {"evidence": [ref(access)]}
    result, shown, refused = gate(tmp_path, assessment | {"conflicting_evidence": named}, *others, access, second, *more)
    assert result.returncode == 1 and shown == []
    assert any(": $.collected_at.value: TIME-1: " in line and
               line.endswith(f" [{BEHIND['negative']}: ftc:assessment:example.negative]") for line in refused)


@needs_history
def test_the_command_fails_for_an_uncertain_access_that_a_definite_negative_leaves_out(tmp_path):
    """Phase 2B would count this access against the negative when it is early, whoever cites it."""
    assessment, context, publication, *others = late_case()
    seen = {"source_field": assessment["subject"], "observed_object": {"release": publication["subject"]},
            "accessing_party": context["accessing_party"]["value"], "access_channel": context["access_channel"]["value"]}
    access = edited(ACCESS, {f"/access_observation/{field}": value for field, value in seen.items()} | {
        "/access_observation/accessed_at": on(PUBLICATION_DAY | {"value": "2030-03-20"}),
        "/collected_at/value": between(day("2030-03-20"), SOMEWHERE | {"value": "2030-03-20"})}, record_id=f"{ACCESS}.other")
    second, *more = open_result("indeterminate", "second", 1)
    second |= {"evidence": [ref(access)]}
    result, shown, refused = gate(tmp_path, assessment, context, publication, *others, access, second, *more)
    assert result.returncode == 1 and shown == [] and len(refused) == 1
    assert refused[0].endswith(f" [{BEHIND['negative']}: ftc:assessment:example.negative]")


def replaced(tmp_path, *records):
    """One file with the examples, in which some records are replaced or added."""
    everything = {record["record_id"]: record for record in [*EXAMPLES, *records]}
    return saved(tmp_path / "all.json", {"records": list(everything.values())})


UNCERTAIN_RELEASE = stated(RELEASED, on(PUBLICATION_DAY))  # the claim about the file says a moment of that day


@needs_history
def test_the_command_fails_for_an_uncertain_publication_behind_available(tmp_path):
    result = run(tmp_path, replaced(tmp_path, UNCERTAIN_RELEASE))
    [refused] = result.stderr.splitlines()
    assert result.returncode == 1 and ": $.publication_support: PUB-1: indeterminate: " in refused
    assert refused.endswith(f" [{BEHIND['positive']}: ftc:temporal-claim:example.balance.published]")


def late_case():
    """The negative case with a publication that certainly came after the decision and the score."""
    assessment, context, publication, *others = negative_case()
    return [assessment, context, stated(publication, AFTER_BOTH), *others]


def open_result(outcome, *case):
    """The negative case with an assessment that came to no conclusion. Its publication is as uncertain as before."""
    assessment, *others = negative_case(*case)
    return [assessment | {"outcome": outcome}, *others]


def both(tmp_path, *records):
    """The answers of the Phase 2B command alone and of the whole command."""
    everything = replaced(tmp_path, *records)
    command = [sys.executable, "-B", str(ROOT / "benchmarks/feature_timing_availability.py"), str(everything)]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8"), run(tmp_path, everything)


@needs_history
@pytest.mark.parametrize("outcome, codes", [(admission.availability.NEGATIVE, (1, 1)), ("indeterminate", (1, 0))])
def test_the_two_commands_differ_only_when_no_conclusion_is_affected(outcome, codes, tmp_path):
    alone, whole = both(tmp_path, *open_context(outcome))
    assert (alone.returncode, whole.returncode) == codes
    assert ("example.alone" in alone.stderr) and ("example.alone" in whole.stdout + whole.stderr)


@needs_history
@pytest.mark.parametrize("records, code", [
    ([], 0), ([UNCERTAIN_RELEASE], 1), (late_case(), 0), (negative_case(), 1), (open_result("indeterminate"), 0),
    (open_result("not_established"), 0)],
    ids=["available", "available, uncertain", "not available", "not available, uncertain", "indeterminate", "not established"])
def test_phase_2b_alone_and_the_whole_command_agree_about_an_availability(records, code, tmp_path):
    alone, whole = both(tmp_path, *records)
    assert (alone.returncode, whole.returncode) == (code, code)
    refused = [line.removeprefix("Phase 2B: ").split(" [")[0] for line in whole.stderr.splitlines()]
    assert refused == alone.stderr.splitlines()


OPEN_RESULT = "it states no conclusion and is not resolved"


def unassessed(assessment):
    """The same question, which nobody has examined."""
    left_out = "evidence", "rationale", "temporal_claims", "unmet_conditions"
    kept = {field: value for field, value in assessment.items() if field not in left_out}
    return kept | {"outcome": "not_assessed", "evidence_coverage": "none", "open_question": "Invented question?"}


@needs_history
@pytest.mark.parametrize("outcome", ["not_assessed", "indeterminate", "not_established"])
def test_an_undecided_availability_stays_visibly_open_and_is_never_confirmed(outcome, tmp_path):
    assessment = open_result(outcome)[0]
    if outcome == "not_assessed":
        assessment = unassessed(assessment)
    result = run(tmp_path, replaced(tmp_path, *open_result(outcome)[1:], assessment))
    [line] = [line for line in result.stdout.splitlines() if line.startswith("Undecided: ftc:assessment:example.negative ")]
    assert (result.returncode, result.stderr) == (0, "")
    assert line == f"Undecided: ftc:assessment:example.negative version 1: $.outcome: {outcome}: {OPEN_RESULT}"
    assert "8 assessments came to no conclusion and are not resolved." in result.stdout


def test_only_a_result_that_is_in_force_and_undecided_is_listed_as_open(capsys, monkeypatch, tmp_path):
    first = undecided()
    newer = replacing(first, outcome=admission.availability.NEGATIVE, record_id=f"{ASSESSMENT}.newer", record_version=1)
    newer["supersedes"]["record"]["record_sha256"] = catalog.record_sha256(SCHEMAS, first)
    monkeypatch.setattr(admission, "check", lambda *_: dict.fromkeys(NAMES, []))
    for records, count in (([first], 1), ([first, newer], 0), ([refusal()], 0), ([RECORDS[ASSESSMENT]], 0)):
        assert admission.main([str(saved(tmp_path / "records.json", {"records": records}))]) == 0
        printed = capsys.readouterr().out
        assert printed.count("Undecided: ") == count
        assert printed.count("1 assessment came to no conclusion and is not resolved.") == count


def open_claim(name="open"):
    """A positive claim for which it is not certain that it allows for its access."""
    limit = {"limit": SOMEWHERE, "inclusive": False}
    return edited(CLAIM, {"/statement/value/boundary": limit}, record_id=f"ftc:temporal-claim:example.{name}")


@needs_history
def test_the_command_fails_for_an_open_order_behind_a_positive_claim(tmp_path):
    result, shown, refused = gate(tmp_path, open_claim())
    assert result.returncode == 1 and shown == [] and refused
    assert all(line.endswith(f" [{BEHIND['positive']}: ftc:temporal-claim:example.open]") for line in refused)
    assert {line.split(": ")[0] for line in result.stderr.splitlines()} == {"Phase 2B"}
    assert all(": indeterminate: " in line for line in result.stderr.splitlines())  # so nothing else made it fail


@needs_history
def test_only_the_open_order_behind_the_positive_claim_makes_the_command_fail(tmp_path):
    result, [shown], refused = gate(tmp_path, open_claim(), *open_context("indeterminate"))
    assert result.returncode == 1 and refused and "example.alone" in shown and APART in shown
    assert "example.alone" not in result.stderr and PROVES_NOTHING not in result.stdout


@needs_history
def test_several_open_orders_apart_from_any_conclusion_pass_together(tmp_path):
    first, alone, *others = open_context("indeterminate")
    second = alone | {"record_id": "ftc:decision-context:example.second"}
    result, shown, _ = gate(tmp_path, first, alone, *others, second,
                            first | {"record_id": "ftc:assessment:example.second", "decision_context": ref(second)})
    assert result.returncode == 0 and len(shown) == 2
    said = "2 findings are indeterminate. No definite conclusion is affected by them, but they are not resolved."
    assert said in result.stdout


@needs_history
def test_the_command_fails_when_nothing_shows_whether_a_conclusion_rests_on_an_open_order(tmp_path):
    alone = RECORDS[CONTEXT] | {"record_id": "ftc:decision-context:example.alone"}
    alone = json.loads(json.dumps(alone))
    alone["decision_time"]["value"] = between(day("2030-03-10"), SOMEWHERE | {"value": "2030-03-10"})
    result, shown, [refused] = gate(tmp_path, alone)
    assert result.returncode == 1 and shown == []
    assert refused.startswith("Phase 2A: ftc:decision-context:example.alone ") and refused.endswith(f" [{NOT_KNOWN}]")


@pytest.mark.parametrize("outcome, passes", [("error", False), ("not_established", False), ("indeterminate", False),
                                             ("not_checked", False), ("human_check", True)])
def test_every_outcome_but_human_check_fails_the_command(outcome, passes, monkeypatch, capsys, tmp_path):
    finding = semantics.Finding(ASSESSMENT, "$", "TEXT-1", outcome, "Invented.")
    monkeypatch.setattr(admission, "check", lambda *_: dict.fromkeys(NAMES, []) | {"TEXT-1": [finding]})
    answer = admission.main([str(saved(tmp_path / "record.json", plain_record()))])
    line, printed = f"TEXT-1: {ASSESSMENT} version 1: $: TEXT-1: {outcome}: Invented.", capsys.readouterr().out
    assert (answer == 0) == passes and (line in printed) == passes and (line in str(answer)) != passes
    assert not re.search(r"\b(verified|passed|approved record)\b", printed)


def test_a_stage_names_each_outcome_and_calls_what_was_not_checked_no_refusal():
    found = [semantics.Finding(ASSESSMENT, "$", "TEXT-1", outcome, "Invented.")
             for outcome in ("not_checked", "error", "not_checked", "human_check")]
    assert admission._state(found) == "1 error, 2 not_checked, 1 for a person"


def test_the_command_does_not_depend_on_the_order_of_the_files(tmp_path):
    first, second = run(tmp_path, *FILES), run(tmp_path, *reversed(FILES))
    assert (first.stdout, first.stderr, first.returncode) == (second.stdout, second.stderr, second.returncode)


def test_the_command_writes_nothing_and_opens_no_connection(tmp_path):
    """An audit hook ends the program at the first file opened for writing and the first use of a socket."""
    script = saved(tmp_path / "watch.py", f"""
import os, runpy, sys
def watch(event, details):
    if event.startswith("socket.") or event == "open" and isinstance(details[1], str) and set(details[1]) & set("wax+"):
        print("REFUSED", event); os._exit(3)
sys.path.insert(0, {str(ROOT / "benchmarks")!r})
sys.argv = ["gate", {str(saved(tmp_path / "record.json", plain_record()))!r}]
sys.addaudithook(watch)
runpy.run_module("feature_timing_admission", run_name="__main__")
""")
    result = subprocess.run([sys.executable, "-B", str(script)], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0 and "REFUSED" not in result.stdout, result.stdout + result.stderr
