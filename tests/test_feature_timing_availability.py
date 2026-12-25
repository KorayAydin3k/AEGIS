"""Phase 2B of the Feature Timing Catalog: is a claim that a value was available backed by the evidence that it cites?"""
import runpy
import subprocess
import sys

import pytest

from test_feature_timing_semantics import (BRIDGECREST, CASES, CLAIM, COMMITS, LINKS, RECORDS, ROOT, SCHEMAS, VALID, changed,
                                          edited, load, places, ref, renamed, supersedes, written)

import feature_timing_availability as availability  # test_feature_timing_semantics puts benchmarks on the path
import feature_timing_catalog as catalog
import feature_timing_semantics as semantics

ACCESS = "ftc:evidence-record:example.access-1"
ASSESSMENT = "ftc:assessment:example.balance.availability"
AT_EVIDENCE = "$.direct_access_support.evidence"
AT_CLAIM = "$.support.availability_claims[0]"


def judged(*changed, add=(), integrity=None):
    """Findings for the whole catalog, with some records replaced or added. Each of them fits its schema."""
    for record in (*changed, *add):
        assert catalog.structural_issues(SCHEMAS, record) == []
    replaced = {record["record_id"]: record for record in changed}
    records = [replaced.get(record["record_id"], record) for record in RECORDS.values()] + list(add)
    return availability.judge(records, integrity)


def found(rule, *changed, add=(), integrity=None):
    """The findings of one rule."""
    return [item for item in judged(*changed, add=add, integrity=integrity) if item.rule == rule]


def without(record, *names):
    return {name: value for name, value in record.items() if name not in names}


def reasons(findings):
    return [item.reason for item in findings]


# A shallow copy of the repository, such as the one of the GitHub checks, lacks commits that the records cite.

SHALLOW = any(subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", sha], capture_output=True).returncode
              for sha in COMMITS)
needs_history = pytest.mark.skipif(SHALLOW, reason="this copy of the repository lacks a commit that the records cite")


def looked_up(records):
    """What Phase 2A finds. A shallow copy leaves out the cited files that it cannot read, for tests that are not about them."""
    return [item for item in semantics.check(records, ROOT)
            if not (SHALLOW and (item.rule, item.outcome) == ("LOC-1", "not_checked"))]


# Time

UTC, BERLIN = {"kind": "iana", "name": "UTC"}, {"kind": "iana", "name": "Europe/Berlin"}
UNKNOWN = {"kind": "unknown", "detail": {"state": "not_investigated", "open_question": "Which zone?"}}
NO_SUCH_ZONE = {"kind": "iana", "name": "Europe/Atlantis"}


def at(value, precision="second", zone=UTC):
    return {"granularity": "instant", "value": value, "precision": precision, "original_zone": zone}


def day(value, zone=UTC):
    return {"granularity": "day", "value": value, "zone": zone}


def month(value, zone=UTC):
    return {"granularity": "month", "value": value, "zone": zone}


def until(limit, inclusive=True):
    return {"limit": limit, "inclusive": inclusive}


def exact(point):
    return {"form": "exact", "at": point}


def on(point):
    return {"form": "date_only", "on": point}


def between(start, end):
    return {"form": "interval", "start": until(start), "end": until(end)}


def one_sided(form, limit, inclusive=True):
    return {"form": form, "boundary": until(limit, inclusive)}


RULE = {"granularity": "rule", "base_field": {"record_id": "ftc:source-field:example.balance", "record_version": 1},
        "shift": {"amount": 1, "unit": "calendar_day", "month_end_rule": "not_used"}, "result_granularity": "day", "zone": UTC,
        "rule": "Invented rule.", "established_at": {
            "commit": "ab" * 20, "path": "docs/rule.md", "file_sha256": "cd" * 32, "lines": {"start": 1, "end": 1}}}
LATER_RULE = RULE | {"shift": RULE["shift"] | {"amount": 5}}
MARCH_4 = day("2030-03-04")
CLOCK_CHANGE = day("2030-03-31", BERLIN)  # 23 hours long, until 22:00:00Z
SOMEWHERE = day("2030-03-04", UNKNOWN)


@pytest.mark.parametrize("boundary, point, answer", [
    (until(at("2030-03-04T14:05:00Z")), at("2030-03-04T14:05:00Z"), True),
    (until(at("2030-03-04T14:05:00Z"), False), at("2030-03-04T14:05:00Z"), False),
    (until(at("2030-03-04T14:05:00Z"), False), at("2030-03-04T14:04:59Z"), True),
    (until(at("2030-03-04T14:05:00Z", "minute")), at("2030-03-04T14:05:59Z"), True),
    (until(at("2030-03-04T14:05:00Z", "minute")), at("2030-03-04T14:06:00Z"), False),
    (until(at("2030-03-04T14:05:30Z")), at("2030-03-04T14:05:00Z", "minute"), None),
    (until(MARCH_4), MARCH_4, True),
    (until(MARCH_4, False), MARCH_4, False),
    (until(MARCH_4), day("2030-03-05"), False),
    (until(MARCH_4), day("2030-03-04", BERLIN), True),
    (until(day("2030-03-04", BERLIN)), MARCH_4, None),
    (until(MARCH_4), at("2030-03-04T23:59:59Z"), True),
    (until(MARCH_4, False), at("2030-03-04T00:00:00Z"), False),
    (until(at("2030-03-04T14:05:00Z")), MARCH_4, None),
    (until(month("2030-03")), day("2030-03-31"), True),
    (until(month("2030-03")), day("2030-04-01"), False),
    (until(month("2030-03"), False), day("2030-02-28"), True),
    (until(CLOCK_CHANGE), at("2030-03-31T21:59:59Z"), True),
    (until(CLOCK_CHANGE), at("2030-03-31T22:00:00Z"), False),
    (until(CLOCK_CHANGE, False), at("2030-03-30T22:59:59Z"), True),
    (until(SOMEWHERE), SOMEWHERE, True),
    (until(SOMEWHERE, False), SOMEWHERE, None),
    (until(SOMEWHERE), MARCH_4, None),
    (until(SOMEWHERE), day("2030-03-02", UNKNOWN), None),
    (until(SOMEWHERE, False), day("2030-03-01", UNKNOWN), True),
    (until(SOMEWHERE), day("2030-03-06", UNKNOWN), None),
    (until(SOMEWHERE), at("2030-03-07T00:00:00Z"), False),
    (until(RULE), MARCH_4, None), (until(MARCH_4), RULE, None), (until(RULE), RULE, None),
    (until(day("2030-03-04", NO_SUCH_ZONE)), MARCH_4, None)])
def test_covers_says_whether_a_latest_limit_reaches_a_point(boundary, point, answer):
    assert availability.covers(boundary, point) is answer


@pytest.mark.parametrize("boundary, other, answer", [
    (until(MARCH_4), until(MARCH_4), True), (until(MARCH_4, False), until(MARCH_4, False), True),
    (until(MARCH_4), until(MARCH_4, False), True), (until(MARCH_4, False), until(MARCH_4), False),
    (until(MARCH_4), until(day("2030-03-05"), False), True), (until(MARCH_4), until(day("2030-03-05")), False),
    (until(MARCH_4), until(at("2030-03-04T23:59:59Z")), True), (until(MARCH_4), until(at("2030-03-05T00:00:00Z")), False),
    (until(SOMEWHERE), until(SOMEWHERE), True), (until(SOMEWHERE), until(SOMEWHERE, False), None),
    (until(SOMEWHERE), until(day("2030-03-01")), True), (until(SOMEWHERE), until(day("2030-03-07")), False),
    (until(SOMEWHERE), until(day("2030-03-05")), None),
    (until(RULE), until(RULE), None), (until(RULE), until(MARCH_4), None), (until(MARCH_4), until(RULE), None),
    (until(MARCH_4), until(day("2030-03-04", NO_SUCH_ZONE)), None)])
def test_reaches_says_whether_a_latest_limit_reaches_another(boundary, other, answer):
    assert availability.reaches(boundary, other) is answer


FIRST, LAST = day("2030-03-04"), day("2030-03-08")


@pytest.mark.parametrize("value, first, last", [
    (exact(at("2030-03-04T14:05:00Z")), at("2030-03-04T14:05:00Z"), at("2030-03-04T14:05:00Z")),
    (on(FIRST), FIRST, FIRST),
    ({"form": "month", "in": month("2030-03")}, month("2030-03"), month("2030-03")),
    ({"form": "reporting_period", "first_day": FIRST, "last_day": LAST}, FIRST, LAST),
    (between(FIRST, LAST), FIRST, LAST), (between(RULE, LAST), None, LAST), (between(FIRST, RULE), FIRST, None),
    (one_sided("not_before", FIRST), FIRST, None), (one_sided("not_after", LAST), None, LAST),
    (one_sided("not_before", RULE), None, None), (one_sided("not_after", RULE), None, None),
    ({"form": "rule_derived", "at": RULE}, None, None)])
def test_earliest_and_latest_name_the_outer_points_of_a_time(value, first, last):
    assert (availability.earliest(value), availability.latest(value)) == (first, last)


@pytest.mark.parametrize("value, answer", [
    (on(MARCH_4), True), (on(day("2030-03-05")), False), (exact(at("2030-03-04T14:05:00Z")), True),
    ({"form": "month", "in": month("2030-03")}, None), ({"form": "month", "in": month("2030-02")}, True),
    ({"form": "reporting_period", "first_day": day("2030-03-01"), "last_day": day("2030-03-05")}, False),
    (one_sided("not_after", MARCH_4), True), (one_sided("not_after", day("2030-03-05"), False), True),
    (one_sided("not_after", day("2030-03-05")), False),
    (between(day("2030-03-01"), MARCH_4), True), (between(day("2030-03-01"), day("2030-03-05")), False),
    ({"form": "interval", "start": until(MARCH_4), "end": until(day("2030-03-05"), False)}, True),
    (one_sided("not_before", day("2030-03-01")), None), (one_sided("not_after", RULE), None),
    (between(MARCH_4, RULE), None), ({"form": "rule_derived", "at": RULE}, None)])
def test_follows_says_whether_a_limit_reaches_the_latest_point_of_a_time(value, answer):
    assert availability.follows(until(MARCH_4), value) is answer


INSTANTS, DAYS, GAP = "reliable_instants", "different_days_same_known_zone", "three_calendar_day_gap_zone_uncertain"
PLUS_ONE = {"kind": "utc_offset", "offset": "+01:00"}


@pytest.mark.parametrize("limit, point, names", [
    (at("2030-03-04T14:05:00Z"), at("2030-03-04T14:05:01Z"), {INSTANTS}),
    (at("2030-03-04T14:05:00Z"), at("2030-03-07T00:00:00Z"), {INSTANTS, GAP}),
    (at("2030-03-04T14:05:00Z"), at("2030-03-04T14:05:00Z"), set()),
    (at("2030-03-04T14:05:01Z"), at("2030-03-04T14:05:00Z"), set()),
    (MARCH_4, day("2030-03-05"), {DAYS}), (MARCH_4, day("2030-03-06"), {DAYS}), (MARCH_4, day("2030-03-07"), {DAYS, GAP}),
    (MARCH_4, at("2030-03-05T09:00:00Z"), {DAYS}), (at("2030-03-04T09:00:00Z"), day("2030-03-05"), {DAYS}),
    (month("2030-02"), MARCH_4, {DAYS, GAP}), (month("2030-02"), day("2030-03-02"), {DAYS}),
    (day("2030-03-04", PLUS_ONE), day("2030-03-05", PLUS_ONE), {DAYS}),
    (day("2030-03-04", BERLIN), day("2030-03-05"), set()),
    (MARCH_4, MARCH_4, set()),
    (SOMEWHERE, day("2030-03-06", UNKNOWN), set()), (SOMEWHERE, day("2030-03-07", UNKNOWN), {GAP}),
    (SOMEWHERE, at("2030-03-07T00:00:00Z"), {GAP}),
    (RULE, LATER_RULE, set()), (MARCH_4, None, set())])
def test_bases_names_every_reason_that_holds_for_an_order(limit, point, names):
    assert availability.bases(limit, point) == names


# DA-1

def observed(changes):
    return edited(ACCESS, {f"/access_observation/{name}": value for name, value in changes.items()})


def reproducible(*sources, coverage="full_for_stated_scope"):
    """The access evidence with the basis repository_reproducible and these corroborating sources."""
    record = without(edited(ACCESS, basis="repository_reproducible", coverage=coverage), "verification")
    if sources:
        record["access_observation"]["corroboration"]["sources"] = list(sources)
    return record


LOG = {"repository": {"commit": "ab" * 20, "path": "docs/access-log.txt", "file_sha256": "cd" * 32,
                      "lines": {"start": 1, "end": 1}}}
NOT_REPRODUCED = "nothing in the repository reproduces the access"
NOT_COVERED = "the evidence does not cover its whole scope"
NO_TIME = "the claim gives no time of availability"


def test_da_1_refuses_a_denied_access_behind_a_positive_claim():
    denied = edited(ACCESS, {"/access_observation/access_result": "access_denied"})
    assert places(found("DA-1", denied)) == [(CLAIM, "$.direct_access_support.evidence", "not_established")]


@pytest.mark.parametrize("result", ["value_retrieved", "value_viewable"])
def test_da_1_accepts_a_value_that_was_obtained(result):
    assert found("DA-1", observed({"access_result": result})) == []


@pytest.mark.parametrize("result, reason", [
    ("access_denied", "access was denied"), ("stored_only", "storage is not access"),
    ("asserted_only", "an assertion is not access")])
def test_da_1_names_why_the_value_was_not_obtained(result, reason):
    [item] = found("DA-1", observed({"access_result": result}))
    assert item[1:6] == (AT_EVIDENCE, "DA-1", "not_established", reason, ACCESS)


def test_da_1_refuses_evidence_that_is_not_in_the_catalog():
    gone = "ftc:evidence-record:example.gone"
    claim = edited(CLAIM, {"/direct_access_support/evidence/record_id": gone})
    [item] = found("DA-1", claim)
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-1", "not_established", "the evidence is not in the catalog", gone)


def test_da_1_refuses_evidence_that_is_not_an_observed_access():
    other = "ftc:evidence-record:example.study-protocol"
    [item] = [item for item in judged(edited(CLAIM, {"/direct_access_support/evidence/record_id": other}))
              if item.record == CLAIM]  # no other rule speaks about this claim
    assert (item.rule, *item[4:6]) == ("DA-1", "the evidence is not an observed access", other)


@pytest.mark.parametrize("basis", ["declared", "reported_external_check", "independently_checked"])
def test_da_1_refuses_an_access_that_is_not_verified(basis):
    record = edited(ACCESS, basis=basis)
    if basis == "declared":
        del record["verification"]
    assert reasons(found("DA-1", record)) == ["the access is not verified"]


def test_da_1_accepts_an_access_that_the_repository_reproduces():
    assert found("DA-1", reproducible(LOG)) == []


def test_da_1_refuses_a_reproducible_basis_without_a_repository_location():
    assert reasons(found("DA-1", reproducible())) == [NOT_REPRODUCED]


@pytest.mark.parametrize("coverage", ["partial", "unknown"])
def test_da_1_refuses_a_reproducible_access_that_does_not_cover_its_scope(coverage):
    assert reasons(found("DA-1", reproducible(LOG, coverage=coverage))) == [NOT_COVERED]


def test_da_1_accepts_a_repository_location_among_other_sources():
    website = {"external_url": "https://example.invalid/access-log"}
    assert found("DA-1", reproducible(website, LOG)) == found("DA-1", reproducible(LOG, website)) == []


@pytest.mark.parametrize("moment, accessed, expected", [
    ("2030-03-04T14:04:59Z", exact(at("2030-03-04T14:05:00Z")), ["the access is not verified"]),
    ("2030-03-04T14:05:00Z", exact(at("2030-03-04T14:05:00Z")), []),
    ("2030-03-03T23:59:59Z", on(day("2030-03-04")), ["the access is not verified"]),
    ("2030-03-04T08:00:00Z", on(day("2030-03-04")), []),
    ("2030-03-03T08:00:00Z", on(day("2030-03-04", UNKNOWN)), [])],
    ids=["second before", "same second", "day before", "same day", "unknown zone"])
def test_da_1_refuses_a_check_that_was_certainly_made_before_the_access(moment, accessed, expected):
    assert reasons(found("DA-1", made_at(moment, observed({"accessed_at": accessed})))) == expected


def test_da_1_reports_every_problem_of_one_evidence_record():
    record = reproducible(coverage="partial")
    record["access_observation"]["access_result"] = "stored_only"
    assert reasons(found("DA-1", record)) == [NOT_REPRODUCED, "storage is not access", NOT_COVERED]


def unstated():
    claim = without(edited(CLAIM), "availability_basis", "direct_access_support")
    claim["statement"] = {"state": "not_investigated", "open_question": "When?"}
    return claim


def observation_time():
    return without(edited(CLAIM, dimension="observation", observation_event="not_determined"),
                   "access", "availability_basis", "direct_access_support")


@pytest.mark.parametrize("claim", [None, unstated, observation_time], ids=["missing", "no value", "other dimension"])
def test_da_1_refuses_an_assessment_on_a_claim_without_a_time_of_availability(claim):
    relied = "ftc:temporal-claim:example.other"
    assessment = edited(ASSESSMENT, {"/support/availability_claims": [{"record_id": CLAIM, "record_version": 1},
                                                                      {"record_id": relied, "record_version": 1}]})
    added = [] if claim is None else [claim() | {"record_id": relied}]
    [item] = found("DA-1", assessment, add=added)
    assert item[:6] == (ASSESSMENT, "$.support.availability_claims[1]", "DA-1", "not_established", NO_TIME, relied)


@pytest.mark.parametrize("record_id", [CLAIM, ASSESSMENT], ids=["claim", "assessment"])
def test_da_1_does_not_judge_a_replaced_record(record_id):
    if record_id == CLAIM:
        old = edited(CLAIM, {"/direct_access_support/evidence/record_id": "ftc:evidence-record:example.gone"})
    else:
        old = edited(ASSESSMENT, {"/support/availability_claims/0/record_id": "ftc:temporal-claim:example.gone"})
    assert found("DA-1", old) != []
    later = renamed(record_id, "example.heir", supersedes=supersedes(old, "replacement"))  # an assessment has one version only
    assert found("DA-1", old, add=[later]) == []


# DA-2

FIELD, RELEASE = "ftc:source-field:example.balance", "ftc:source-release:example.release-1"
OTHER_FIELD = "ftc:source-field:uci-350.limit-bal"
OTHER_RELEASE = "ftc:source-release:bridgecrest-2024-1.2026-06"
ANOTHER_RELEASE = "the evidence is about another release"


def later_release(**fields):
    """Version 2 of the release of the example, which has the same bytes unless sha256 is given."""
    return edited(RELEASE, record_version=2, supersedes=supersedes(RECORDS[RELEASE]), **fields)


def test_da_2_accepts_the_example():
    assert found("DA-2") == []


def test_da_2_accepts_another_version_of_the_release_with_the_same_bytes():
    release = later_release()
    assert found("DA-2", edited(CLAIM, source_release=ref(release)), add=[release]) == []


def test_da_2_accepts_another_version_of_the_field():
    field = edited(FIELD, record_version=2, supersedes=supersedes(RECORDS[FIELD]))
    assert found("DA-2", edited(CLAIM, subject=ref(field)), add=[field]) == []


def test_da_2_refuses_evidence_about_another_field():
    [item] = found("DA-2", observed({"source_field": ref(RECORDS[OTHER_FIELD])}))
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-2", "not_established", "the evidence is about another field", ACCESS)


def test_da_2_refuses_another_release():
    assert reasons(found("DA-2", observed({"observed_object": {"release": ref(RECORDS[OTHER_RELEASE])}}))) == [ANOTHER_RELEASE]


def test_da_2_refuses_another_version_of_the_release_with_other_bytes():
    release = later_release(sha256="cd" * 32)
    assert reasons(found("DA-2", edited(CLAIM, source_release=ref(release)), add=[release])) == [ANOTHER_RELEASE]


def test_da_2_does_not_take_the_same_bytes_under_another_id_for_the_same_release():
    release = renamed(RELEASE, "example.copy")
    assert reasons(found("DA-2", edited(CLAIM, source_release=ref(release)), add=[release])) == [ANOTHER_RELEASE]


def test_da_2_does_not_assume_the_bytes_of_a_release_that_is_not_in_the_catalog():
    claim = edited(CLAIM, {"/source_release/record_version": 2})
    assert reasons(found("DA-2", claim)) == [ANOTHER_RELEASE]


def test_da_2_refuses_a_claim_without_a_release():
    assert reasons(found("DA-2", without(edited(CLAIM), "source_release"))) == ["the claim names no release"]


def test_da_2_refuses_a_system_extract():
    extract = {"system_id": "example-system", "extract_id": "example-extract", "content_sha256": "cd" * 32}
    record = observed({"observed_object": {"system_extract": extract}})
    assert reasons(found("DA-2", record)) == ["a claim cannot name a system extract"]


def test_da_2_refuses_an_assessment_of_another_field_than_the_claim():
    [item] = found("DA-2", edited(ASSESSMENT, subject=ref(RECORDS[OTHER_FIELD])))
    assert item[:6] == (ASSESSMENT, AT_CLAIM, "DA-2", "not_established", "the claim is about another field", CLAIM)


# DA-3

IDS_AGREE = "the ids of party and channel agree; whether they mean the same people and route needs a person"
PART = "access was seen for part of the party only"
OTHER_PARTY = observed({"accessing_party/party_class": "another-party"})
PARTLY = observed({"party_coverage/extent": "part_of_class"})
OTHER_CHANNEL = observed({"access_channel/channel_id": "another-channel"})


def test_da_3_leaves_the_meaning_of_agreeing_ids_to_a_person():
    [item] = found("DA-3")
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-3", "human_check", IDS_AGREE, ACCESS)


@pytest.mark.parametrize("record, reason", [(OTHER_PARTY, "the party differs"), (PARTLY, PART)], ids=["other", "part"])
def test_da_3_refuses_another_party_or_part_of_it(record, reason):
    [item] = found("DA-3", record)
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-3", "not_established", reason, ACCESS)


def test_da_3_asks_no_person_when_the_channel_differs():
    assert found("DA-3", OTHER_CHANNEL) == []


def test_da_3_reports_another_party_and_part_of_it_together():
    record = observed({"accessing_party/party_class": "another-party", "party_coverage/extent": "part_of_class"})
    assert reasons(found("DA-3", record)) == [PART, "the party differs"]


# DA-4

def test_da_4_refuses_an_access_through_another_channel():
    [item] = found("DA-4", OTHER_CHANNEL)
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-4", "not_established", "the channel differs", ACCESS)


def test_da_4_compares_the_channel_of_the_access_not_the_one_of_the_evidence():
    collected_elsewhere = edited(ACCESS, {"/access_channel/value/channel_id": "another-channel"})
    assert found("DA-4", collected_elsewhere) == []
    assert reasons(found("DA-3", collected_elsewhere)) == [IDS_AGREE]


def test_da_4_is_not_disturbed_by_a_denied_access_on_another_channel():
    denied = renamed(ACCESS, "example.denied")
    denied["access_observation"]["access_result"] = "access_denied"
    denied["access_observation"]["access_channel"]["channel_id"] = "another-channel"
    assert catalog.structural_issues(SCHEMAS, denied) == []
    records = list(RECORDS.values())
    assert availability.judge([*records, denied]) == availability.judge(records)
    assert found("DA-4", add=[denied]) == []


# DA-5

def claimed(limit, inclusive=True):
    """The claim of the example with another latest limit."""
    return edited(CLAIM, {"/statement/value/boundary": until(limit, inclusive)})


ACCESS_DAY = "2030-03-04"
NOT_ALLOWED = "it is not certain that the claim allows for the access"


@pytest.mark.parametrize("claim, accessed", [
    (claimed(at("2030-03-04T14:05:00Z")), exact(at("2030-03-04T14:05:00Z"))),
    (claimed(day(ACCESS_DAY)), on(day(ACCESS_DAY))),
    (claimed(day(ACCESS_DAY, UNKNOWN)), on(day(ACCESS_DAY, UNKNOWN)))], ids=["same instant", "same day", "same unknown zone"])
def test_da_5_accepts_a_limit_that_reaches_the_access(claim, accessed):
    assert found("DA-5", claim, observed({"accessed_at": accessed})) == []


@pytest.mark.parametrize("claim", [claimed(at("2030-03-04T14:04:59Z")), claimed(day("2030-03-03")),
                                   claimed(day(ACCESS_DAY), inclusive=False)], ids=["second", "day", "exclusive"])
def test_da_5_refuses_a_claim_that_is_earlier_than_the_access(claim):
    [item] = found("DA-5", claim)
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-5", "error", "the claim says earlier than the access shows", ACCESS)


@pytest.mark.parametrize("claim", [claimed(day(ACCESS_DAY, UNKNOWN), inclusive=False), claimed(day("2030-03-05", UNKNOWN))],
                         ids=["exclusive", "neighbouring day"])
def test_da_5_is_not_certain_about_near_days_in_an_unknown_zone(claim):
    [item] = found("DA-5", claim, observed({"accessed_at": on(day(ACCESS_DAY, UNKNOWN))}))
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-5", "indeterminate", NOT_ALLOWED, ACCESS)


def test_da_5_is_not_certain_about_an_instant_on_an_access_day():
    assert reasons(found("DA-5", observed({"accessed_at": on(day(ACCESS_DAY))}))) == [NOT_ALLOWED]


def test_da_5_does_not_raise_for_a_zone_that_does_not_exist():
    assert reasons(found("DA-5", claimed(day(ACCESS_DAY, NO_SUCH_ZONE)))) == [NOT_ALLOWED]


# DA-6

CONTEXT = "ftc:decision-context:example.decision"
AT_BASIS = "$.support.ordering_basis"
NOT_SHOWN = "; this does not show that the value was unavailable"
AFTER_DECISION = f"the time is not before the decision{NOT_SHOWN}"
AFTER_SCORE = f"the time is not before the score{NOT_SHOWN}"
NOT_CERTAIN = "it is not certain that the time is before the decision and the score"
OPEN = {"state": "not_investigated", "open_question": "When?"}
UNSCORED = edited(CONTEXT, score_time=OPEN, completeness="incomplete")


def context(**times):
    """The context of the example, whose score is at 08:00Z and whose decision is at 09:00Z on 2030-03-10, with other times."""
    return edited(CONTEXT, {f"/{name}_time/value": value for name, value in times.items()})


def resting_on(basis, *claims):
    """The assessment of the example with this basis for the order and with these claims, or its own one."""
    claims = [ref(claim) for claim in claims or [RECORDS[CLAIM]]]
    return edited(ASSESSMENT, {"/support/ordering_basis": basis, "/support/availability_claims": claims})


def other_claim(limit, name="example.other"):
    return claimed(limit) | {"record_id": f"ftc:temporal-claim:{name}"}


DECISION_DAY = "2030-03-10"
BOTH_ON_DAY = context(score=on(day(DECISION_DAY)), decision=on(day(DECISION_DAY)))


@pytest.mark.parametrize("records", [
    [], [claimed(at("2030-03-10T07:59:59Z"))],
    [claimed(day("2030-03-07", UNKNOWN)), resting_on(GAP)],
    [claimed(day("2030-03-09")), resting_on(DAYS)],
    [context(score=on(day(DECISION_DAY)))],
    [context(score=on(day(DECISION_DAY))), resting_on(DAYS)],
    [context(decision=between(at("2030-03-10T09:00:00Z"), at("2030-03-10T12:00:00Z")))],
    [context(decision=one_sided("not_before", at("2030-03-10T09:00:00Z")))]],
    ids=["example", "a second", "three days", "a day", "for the decision", "for the score", "interval", "not before"])
def test_da_6_accepts_a_time_that_is_surely_before_both(records):
    assert found("DA-6", *records) == []


def test_da_6_refuses_a_time_between_score_and_decision():
    [item] = found("DA-6", claimed(at("2030-03-10T08:30:00Z")))
    assert item[:6] == (ASSESSMENT, AT_BASIS, "DA-6", "not_established", AFTER_SCORE, CLAIM)


def test_da_6_refuses_a_time_after_both():
    items = found("DA-6", claimed(at("2030-03-10T09:30:00Z")), resting_on(DAYS))
    assert places(items) == [(ASSESSMENT, AT_BASIS, "not_established")] * 2
    assert reasons(items) == [AFTER_DECISION, AFTER_SCORE]


def test_da_6_refuses_a_time_after_the_latest_possible_decision():
    decided = context(decision=one_sided("not_after", at("2030-03-03T09:00:00Z")))
    assert reasons(found("DA-6", decided)) == [AFTER_DECISION]


def test_da_6_does_not_repeat_as_uncertain_what_it_refuses():
    decided = context(decision=on(day(DECISION_DAY)))
    assert reasons(found("DA-6", claimed(at("2030-03-10T08:30:00Z")), decided)) == [AFTER_SCORE]


@pytest.mark.parametrize("records", [
    [claimed(day(DECISION_DAY)), BOTH_ON_DAY],
    [claimed(at("2030-03-10T08:00:00Z"))],
    [claimed(day("2030-03-08", UNKNOWN))],
    [context(decision={"form": "rule_derived", "at": RULE})],
    [context(decision=one_sided("not_after", at("2030-03-10T09:00:00Z")))],
    [claimed(at("2030-03-10T07:00:00Z")),
     context(decision=between(at("2030-03-10T06:00:00Z"), at("2030-03-10T09:00:00Z")))],
    [claimed(day("2030-03-04", NO_SUCH_ZONE))]],
    ids=["same day", "same instant", "two days", "rule", "only not after", "inside an interval", "no such zone"])
def test_da_6_is_not_certain_about_an_order_that_is_open(records):
    [item] = found("DA-6", *records)
    assert item[:6] == (ASSESSMENT, AT_BASIS, "DA-6", "indeterminate", NOT_CERTAIN, CLAIM)


def test_da_6_refuses_a_basis_that_holds_for_no_comparison():
    [item] = found("DA-6", resting_on(DAYS))
    assert item[:6] == (ASSESSMENT, AT_BASIS, "DA-6", "error", "the stated basis for the order does not hold", "")


def test_da_6_says_nothing_about_the_basis_of_an_order_that_is_not_certain():
    assert reasons(found("DA-6", claimed(at("2030-03-10T08:00:00Z")), resting_on(DAYS))) == [NOT_CERTAIN]


def test_da_6_accepts_a_basis_that_holds_for_one_of_two_claims():
    other = other_claim(day("2030-03-09"))
    for basis in (INSTANTS, DAYS):
        assert found("DA-6", resting_on(basis, RECORDS[CLAIM], other), add=[other]) == []


def test_da_6_judges_every_claim_on_its_own():
    late = other_claim(at("2030-03-10T09:30:00Z"))
    for claims in ([RECORDS[CLAIM], late], [late, RECORDS[CLAIM]]):
        items = found("DA-6", resting_on(INSTANTS, *claims), add=[late])
        assert reasons(items) == [AFTER_DECISION, AFTER_SCORE] and {item.related for item in items} == {late["record_id"]}


def test_da_6_compares_the_other_time_when_one_is_missing():
    assert found("DA-6", UNSCORED) == []
    assert found("DA-6", UNSCORED, resting_on(DAYS)) == []  # the basis may hold for the time that is missing
    assert reasons(found("DA-6", UNSCORED, claimed(at("2030-03-10T09:30:00Z")))) == [AFTER_DECISION]


def test_da_6_leaves_a_missing_context_to_da_8():
    assert found("DA-6", edited(ASSESSMENT, {"/decision_context/record_version": 9})) == []


def computed_claim(name, *inputs):
    """A claim about a derived feature that rests on the claims with these ids."""
    feature = next(record for record in RECORDS.values() if record["record_type"] == "derived-feature")
    return without(edited(CLAIM, record_id=f"ftc:temporal-claim:{name}", subject=ref(feature),
                          availability_basis="latest_required_input",
                          input_claims=[{"record_id": item, "record_version": 1} for item in inputs]), "direct_access_support")


def test_da_6_leaves_claims_without_a_latest_time_to_other_rules():
    late = computed_claim("example.other", CLAIM)
    late["statement"]["value"] = exact(at("2030-03-10T09:30:00Z"))
    assert found("DA-6", resting_on(DAYS, RECORDS[CLAIM], late), add=[late]) == []
    assert found("DA-6", resting_on(DAYS, RECORDS[CLAIM], other_claim(MARCH_4))) == []  # not in the catalog


# DA-3 and DA-4 against the decision context. The access itself fits the claim in all of these tests.

def on_assessment(rule, *changed, add=()):
    return [item for item in found(rule, *changed, add=add) if item.record == ASSESSMENT]


BOTH_RULES = pytest.mark.parametrize("rule, field, name, reason", [
    ("DA-3", "accessing_party", "party_class", "the party differs"),
    ("DA-4", "access_channel", "channel_id", "the channel differs")], ids=["DA-3", "DA-4"])


@BOTH_RULES
def test_da_3_and_da_4_refuse_a_context_of_another_party_or_channel(rule, field, name, reason):
    [item] = on_assessment(rule, edited(CONTEXT, {f"/{field}/value/{name}": "another-one"}))
    assert item[:6] == (ASSESSMENT, AT_CLAIM, rule, "not_established", reason, CLAIM)


@BOTH_RULES
def test_da_3_and_da_4_compare_claims_that_rest_on_no_access_of_their_own(rule, field, name, reason):
    other = computed_claim("example.other", CLAIM)
    other["access"][field]["value"][name] = "another-one"
    [item] = on_assessment(rule, resting_on(INSTANTS, RECORDS[CLAIM], other), add=[other])
    assert item[1:6] == ("$.support.availability_claims[1]", rule, "not_established", reason, other["record_id"])


@pytest.mark.parametrize("changes", [{"accessing_party": OPEN}, {"access_channel": OPEN}], ids=["party", "channel"])
def test_da_3_and_da_4_compare_only_what_the_context_gives(changes):
    vague = edited(CONTEXT, completeness="incomplete", **changes)
    assert on_assessment("DA-3", vague) + on_assessment("DA-4", vague) == []


def test_da_3_and_da_4_compare_the_party_when_the_channel_is_open():
    vague = edited(CONTEXT, {"/accessing_party/value/party_class": "another-one", "/access_channel": OPEN},
                   completeness="incomplete")
    assert reasons(on_assessment("DA-3", vague)) == ["the party differs"]


def test_da_3_and_da_4_leave_a_missing_context_or_claim_to_other_rules():
    for changes in ({"/decision_context/record_version": 9}, {"/support/availability_claims/0/record_id": f"{CLAIM}.gone"}):
        lost = edited(ASSESSMENT, changes)
        assert on_assessment("DA-3", lost) + on_assessment("DA-4", lost) == []


# DA-7

def test_da_7_leaves_the_scope_of_seen_values_to_a_person():
    [item] = found("DA-7")
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-7", "human_check",
                        "whether the scope of the evidence covers the claim needs a person", ACCESS)


def test_da_7_refuses_evidence_that_saw_only_the_field():
    [item] = found("DA-7", observed({"value_coverage": "field_present_only"}))
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-7", "not_established", "only the presence of the field was seen", ACCESS)


# DA-8 and the support chain

PUBLICATION = "ftc:temporal-claim:bridgecrest-2024-1.2026-06.publication"
PROTOCOL = "ftc:evidence-record:example.study-protocol"
CHECKED, PRESENT = "ftc:evidence-record:example.checked", "ftc:evidence-record:example.present"
AT_CONTEXT, INCOMPLETE = "$.decision_context", "the context is incomplete"
CONTEXT_CORRECTED = "the context was corrected later"
SUPPORT_REPLACED = "the support has been replaced"
ASSUMED = {"assumption": "Invented assumption."}
CHECKS = [edited(ACCESS, record_id=CHECKED), edited(ACCESS, record_id=PRESENT)]


def published_claim(name):
    """A claim that rests on a publication and on two evidence records."""
    backing = {"source_release": ref(RECORDS[RELEASE]), "publication_claim": ref(RECORDS[PUBLICATION]),
               "publication_verification": ref(CHECKS[0]), "field_presence": ref(CHECKS[1])}
    return without(edited(CLAIM, record_id=f"ftc:temporal-claim:{name}", availability_basis="verified_publication",
                          publication_support=backing), "direct_access_support")


def supporting(assessment, *records):
    """The ids of the records in the support chain of an assessment, each of them once."""
    for record in (assessment, *records):
        assert catalog.structural_issues(SCHEMAS, record) == []
    catalogued = availability.view([*RECORDS.values(), *records])
    chain = [record["record_id"] for record in availability.support(catalogued, assessment)]
    assert len(chain) == len(set(chain))
    return set(chain)


def test_support_holds_the_claim_and_its_evidence():
    assert supporting(RECORDS[ASSESSMENT]) == {CLAIM, ACCESS}


def test_support_follows_input_claims_and_publications():
    published = published_claim("example.published")
    nested = computed_claim("example.nested", CLAIM)
    top = computed_claim("example.top", nested["record_id"], published["record_id"])
    assert supporting(resting_on(INSTANTS, top), top, nested, published, *CHECKS) == {
        top["record_id"], nested["record_id"], published["record_id"], CLAIM, ACCESS, PUBLICATION, CHECKED, PRESENT}


def test_support_leaves_out_the_evidence_of_a_label():
    label = label_claim(CHECKS[0])
    top = computed_claim("example.top", label["record_id"])
    assert supporting(resting_on(INSTANTS, top), top, label, *CHECKS) == {top["record_id"], label["record_id"]}


def test_support_ends_when_claims_rest_on_each_other():
    first = computed_claim("example.one", "ftc:temporal-claim:example.two")
    second = computed_claim("example.two", first["record_id"])
    assert supporting(resting_on(INSTANTS, first), first, second) == {first["record_id"], second["record_id"]}


def test_support_leaves_out_what_is_not_in_the_catalog():
    assert supporting(resting_on(INSTANTS, other_claim(MARCH_4), RECORDS[CLAIM])) == {CLAIM, ACCESS}


def test_da_8_accepts_the_example():
    assert found("DA-8") == []


def refusal():
    """A definite negative for the field and the context of the example."""
    return without(edited(ASSESSMENT, outcome="not_available_through_release_and_channel",
                          unmet_conditions=["Invented condition."]), "support")


@pytest.mark.parametrize("assessment", [RECORDS[ASSESSMENT], refusal()], ids=["positive", "negative"])
def test_da_8_refuses_a_result_in_an_incomplete_context(assessment):
    [item] = found("DA-8", assessment, UNSCORED)
    assert item[:6] == (ASSESSMENT, AT_CONTEXT, "DA-8", "not_established", INCOMPLETE, CONTEXT)
    [item] = found("DA-8", assessment | {"decision_context": {"record_id": CONTEXT, "record_version": 9}})  # not in the catalog
    assert item[:6] == (ASSESSMENT, AT_CONTEXT, "DA-8", "not_established", INCOMPLETE, CONTEXT)


def test_da_8_accepts_a_definite_negative_in_a_complete_context():
    assert found("DA-8", refusal()) == []


def test_da_8_asks_no_complete_context_of_an_open_result():
    assert found("DA-8", refusal() | {"outcome": "not_established"}, UNSCORED) == []


@pytest.mark.parametrize("assessment", [RECORDS[ASSESSMENT], refusal()], ids=["positive", "negative"])
@pytest.mark.parametrize("fields", [["accessing_party"], ["access_channel"], ["decision_time"], ["score_time"],
                                    ["accessing_party", "score_time"]], ids="-".join)
def test_da_8_does_not_take_a_context_that_rests_on_an_assumption_for_a_complete_one(fields, assessment):
    [item] = found("DA-8", assessment, edited(CONTEXT, {f"/{field}/source": ASSUMED for field in fields}))
    assert item[:6] == (ASSESSMENT, AT_CONTEXT, "DA-8", "not_established", INCOMPLETE, CONTEXT)


def test_da_8_accepts_an_assumption_about_another_part_of_the_context():
    assert found("DA-8", edited(CONTEXT, {"/label_observation/method": {"state": "present", "value": "Invented method.",
                                                                        "source": ASSUMED}})) == []


@pytest.mark.parametrize("assessment", [RECORDS[ASSESSMENT], refusal()], ids=["positive", "negative"])
@pytest.mark.parametrize("fields", [{}, {"record_id": CONTEXT, "record_version": 2}], ids=["other id", "next version"])
def test_da_8_asks_a_person_when_the_context_was_corrected(fields, assessment):
    newer = heir(RECORDS[CONTEXT]) | fields
    [item] = found("DA-8", assessment, add=[newer])
    assert item[:6] == (ASSESSMENT, AT_CONTEXT, "DA-8", "human_check", CONTEXT_CORRECTED, newer["record_id"])


def test_da_8_asks_no_person_when_the_context_was_replaced_or_the_result_is_open():
    assert found("DA-8", add=[heir(RECORDS[CONTEXT], "replacement")]) == []
    assert found("DA-8", refusal() | {"outcome": "not_established"}, add=[heir(RECORDS[CONTEXT])]) == []


def heir(record, relation="correction"):
    """A record with another id that replaces this one."""
    kind = record["record_id"].split(":")[1]
    return record | {"record_id": f"ftc:{kind}:example.heir", "supersedes": supersedes(record, relation)}


@pytest.mark.parametrize("record_id", [CLAIM, ACCESS], ids=["claim", "evidence"])
def test_da_8_refuses_support_that_has_been_replaced(record_id):
    [item] = on_assessment("DA-8", add=[heir(RECORDS[record_id])])
    assert item[:6] == (ASSESSMENT, AT_CLAIM, "DA-8", "not_established", SUPPORT_REPLACED, record_id)


@pytest.mark.parametrize("record_id", [CLAIM, ACCESS, PUBLICATION, CHECKED, PRESENT])
def test_da_8_refuses_replaced_support_behind_another_claim(record_id):
    published = published_claim("example.published")
    top = computed_claim("example.top", CLAIM, published["record_id"])
    sound = other_claim(MARCH_4) | {"direct_access_support": {"evidence": ref(RECORDS[PROTOCOL])}}
    assessment, records = resting_on(INSTANTS, sound, top), [sound, top, published, *CHECKS]
    assert found("DA-8", assessment, add=records) == []
    old = next(record for record in [*RECORDS.values(), *records] if record["record_id"] == record_id)
    [item] = on_assessment("DA-8", assessment, add=[*records, heir(old)])
    assert item[1:2] + item[5:6] == ("$.support.availability_claims[1]", record_id)


def test_da_8_accepts_new_versions_of_context_field_and_release():
    newer = [edited(name, record_version=2, supersedes=supersedes(RECORDS[name])) for name in (CONTEXT, FIELD, RELEASE)]
    assert found("DA-8", add=newer) == []


def test_da_8_does_not_look_for_replaced_support_of_other_results():
    assert on_assessment("DA-8", refusal(), add=[heir(RECORDS[CLAIM])]) == []


def without_assessments(*changed, add=()):
    """What DA-8 says about these records when no assessment lists any claim."""
    for record in (*changed, *add):
        assert catalog.structural_issues(SCHEMAS, record) == []
    records = RECORDS | {record["record_id"]: record for record in (*changed, *add)}
    items = availability.judge([record for record in records.values() if record["record_type"] != "assessment"])
    return [item for item in items if item.rule == "DA-8"]


@pytest.mark.parametrize("relation", ["correction", "replacement"])
def test_da_8_refuses_a_claim_whose_evidence_has_been_replaced_listed_or_not(relation):
    [item] = without_assessments(add=[heir(RECORDS[ACCESS], relation)])
    assert item[:6] == (CLAIM, AT_EVIDENCE, "DA-8", "not_established", SUPPORT_REPLACED, ACCESS)
    assert item in found("DA-8", add=[heir(RECORDS[ACCESS], relation)])


@pytest.mark.parametrize("record_id", [CHECKED, PRESENT])
def test_da_8_refuses_a_published_claim_whose_evidence_has_been_replaced(record_id):
    published = published_claim("example.published")
    assert without_assessments(add=[published, *CHECKS]) == []
    old = next(record for record in CHECKS if record["record_id"] == record_id)
    [item] = without_assessments(add=[published, *CHECKS, heir(old)])
    assert item[:6] == (published["record_id"], "$.publication_support", "DA-8", "not_established", SUPPORT_REPLACED, record_id)


def test_da_8_judges_only_standing_claims_that_give_a_time_by_their_evidence():
    assert without_assessments(unstated(), add=[heir(RECORDS[ACCESS])]) == []
    again = other_claim(MARCH_4, "example.again") | {"supersedes": supersedes(RECORDS[CLAIM], "correction"),
                                                     "direct_access_support": {"evidence": ref(heir(RECORDS[ACCESS]))}}
    assert without_assessments(add=[heir(RECORDS[ACCESS]), again]) == []


# DA-8: access denied later. The claim of the example allows access by 14:05Z on 2030-03-04; the decision is on 2030-03-10.

DENIAL = "ftc:evidence-record:example.denial"
DENIED = "access was denied after the claimed time"


MAYBE_DENIED = "it is not certain whether access was denied after the claimed time"


def denial(accessed=exact(at("2030-03-05T10:00:00Z")), **changes):
    """Evidence that the access of the example was refused at this time, with other parts of the observation changed."""
    record = observed({"access_result": "access_denied", "accessed_at": accessed} | changes)
    return record | {"record_id": DENIAL}


def decided(value):
    return context(decision=value)


def denied_at(value):
    return denial(exact(at(value)))


def test_da_8_refuses_a_claim_when_access_was_denied_later():
    [item] = found("DA-8", add=[denial()])
    assert item[:6] == (ASSESSMENT, AT_CLAIM, "DA-8", "not_established", DENIED, DENIAL)


@pytest.mark.parametrize("changed, added", [
    ([decided(between(at("2030-03-10T09:00:00Z"), at("2030-03-10T12:00:00Z")))], denied_at("2030-03-10T10:00:00Z")),
    ([decided(one_sided("not_before", at("2030-03-10T09:00:00Z")))], denied_at("2030-03-10T10:00:00Z")),
    ([edited(CONTEXT, decision_time=OPEN, completeness="incomplete")], denied_at("2030-03-11T10:00:00Z")),
    ([edited(ASSESSMENT, {"/decision_context/record_version": 9})], denied_at("2030-03-11T10:00:00Z")),
    ([], denied_at("2030-03-10T09:00:00Z")),
    ([], denial(on(day(DECISION_DAY)))),
    ([claimed(at("2030-03-04T14:05:00Z"), inclusive=False)], denied_at("2030-03-04T14:05:00Z"))],
    ids=["interval", "not before", "no decision time", "no context", "at the decision", "on the decision day",
         "exclusive limit"])
def test_da_8_refuses_a_denial_that_is_not_certainly_after_the_decision(changed, added):
    assert DENIED in reasons(found("DA-8", *changed, add=[added]))


@pytest.mark.parametrize("changed, added", [
    ([], denied_at("2030-03-04T14:05:00Z")),
    ([], denied_at("2030-03-03T10:00:00Z")),
    ([], denied_at("2030-03-10T09:00:01Z")),
    ([decided(one_sided("not_after", at("2030-03-10T09:00:00Z")))], denied_at("2030-03-10T10:00:00Z")),
    ([], denial(**{"access_channel/channel_id": "another-channel"})),
    ([], denial(**{"accessing_party/party_class": "another-party"})),
    ([], denial(**{"source_field/record_id": OTHER_FIELD})),
    ([], denial(**{"observed_object/release/record_id": OTHER_RELEASE})),
    ([], denial(observed_object={"system_extract": {"system_id": "example-system", "extract_id": "example-extract",
                                                    "content_sha256": "ab" * 32}})),
    ([without(edited(CLAIM), "source_release")], denial()),
    ([], denial(access_result="stored_only")),
    ([claimed(day(ACCESS_DAY, UNKNOWN))], denial(on(day("2030-03-05", UNKNOWN))))],
    ids=["at the limit", "before the limit", "after the decision", "after the latest decision", "channel", "party", "field",
         "release", "system extract", "claim without release", "not denied", "day in an unknown zone"])
def test_da_8_accepts_a_record_that_shows_no_later_denial_of_this_access(changed, added):
    assert DENIED not in reasons(found("DA-8", *changed, add=[added]))


@pytest.mark.parametrize("changed, added", [
    ([], denial(on(day("2030-03-04")))), ([], denial(on(day("2030-03-06", UNKNOWN)))),
    ([claimed(day(ACCESS_DAY, UNKNOWN))], denial(on(day("2030-03-05", UNKNOWN)))),
    ([edited(CONTEXT, decision_time=OPEN, completeness="incomplete")], denial(on(day("2030-03-04"))))],
    ids=["same day", "day in an unknown zone", "both in an unknown zone", "no decision time"])
def test_da_8_is_not_certain_about_a_denial_whose_order_to_the_claimed_time_is_open(changed, added):
    [item] = [item for item in found("DA-8", *changed, add=[added]) if item.path != AT_CONTEXT]
    assert item[:6] == (ASSESSMENT, AT_CLAIM, "DA-8", "indeterminate", MAYBE_DENIED, DENIAL)


@pytest.mark.parametrize("changed, added", [
    ([decided(exact(at("2030-03-03T09:00:00Z")))], denial(on(day("2030-03-04")))),
    ([], denied_at("2030-03-04T14:05:00Z")),
    ([], denial(on(day("2030-03-04")), **{"access_channel/channel_id": "another-channel"}))],
    ids=["after the decision", "at the limit", "channel"])
def test_da_8_is_certain_about_a_denial_that_cannot_matter(changed, added):
    assert found("DA-8", *changed, add=[added]) == []


@pytest.mark.parametrize("accessed, outcome, reason", [
    (exact(at("2030-03-05T10:00:00Z")), "not_established", DENIED), (on(MARCH_4), "indeterminate", MAYBE_DENIED)],
    ids=["later", "same day"])
def test_da_8_looks_for_a_denial_behind_every_claim_of_the_support(accessed, outcome, reason):
    sound = other_claim(MARCH_4) | {"subject": ref(RECORDS[OTHER_FIELD])}
    nested = computed_claim("example.nested", CLAIM)
    top = computed_claim("example.top", nested["record_id"])
    [item] = found("DA-8", resting_on(INSTANTS, sound, top), add=[sound, nested, top, denial(accessed)])
    assert item[:6] == (ASSESSMENT, "$.support.availability_claims[1]", "DA-8", outcome, reason, DENIAL)


def test_da_8_counts_a_denial_of_another_version_of_the_release_with_the_same_bytes():
    record = denial(**{"observed_object/release/record_version": 2})
    assert reasons(found("DA-8", add=[later_release(), record])) == [DENIED]


def test_da_8_does_not_count_a_replaced_denial():
    assert found("DA-8", add=[denial(), heir(denied_at("2030-03-03T10:00:00Z") | {"record_id": DENIAL})]) == []


# VER-1. In the example external-verifier-001 checked the access and contributor-001 prepared the claim and the evidence.

AT_VERIFIER = "$.verification.verifier"
PREPARED = "the verifier prepared the claim"
RECORDED = "the verifier recorded the access"
BY_ORGANIZATION = "an organization prepared the claim, so independence is not shown"
NOT_CONFIRMED = "the check did not confirm the claim"
ONLY_ASSUMED = "who checked and when is only assumed"
VERIFIER = {"actor_id": "external-verifier-001", "actor_type": "person"}
ORGANIZATION = {"actor_id": "org-example", "actor_type": "organization"}
LABEL = "ftc:temporal-claim:sba-7a.target.label-observation"


def checked(result="differences_found", name="example.check", basis="independently_checked", **fields):
    """An independent check of something else than an access, with this result."""
    record = without(edited(ACCESS, {"/verification/result": result}, basis=basis, evidence_type="external_verification",
                            record_id=f"ftc:evidence-record:{name}"), "access_observation")
    return record | fields


def about(*claims):
    return {"about_claims": [ref(claim) for claim in claims]}


def label_claim(evidence, **fields):
    """A claim about when a label was seen that relies on this evidence."""
    return edited(LABEL, record_id="ftc:temporal-claim:example.label", statement=RECORDS[CLAIM]["statement"],
                  prepared_by=RECORDS[CLAIM]["prepared_by"],
                  label_event={"kind": "label_observed", "evidence": ref(evidence)}) | fields


def relying(way, evidence, **fields):
    """A claim that relies on this evidence in one of the four ways that there are."""
    if way == "label":
        return label_claim(evidence, **fields)
    if way == "access":
        return other_claim(MARCH_4) | {"direct_access_support": {"evidence": ref(evidence)}} | fields
    claim = published_claim("example.published") | fields
    claim["publication_support"][way] = ref(evidence)
    return claim


def on_check(check, add):
    """What VER-1 says about one check when the records cite others too."""
    return [item for item in found("VER-1", add=[check, *add]) if item.record == check["record_id"]]


EVERY_WAY = pytest.mark.parametrize("way", ["access", "publication_verification", "field_presence", "label"])


def test_ver_1_accepts_a_verifier_who_is_someone_else():
    assert found("VER-1") == []


def test_ver_1_refuses_a_verifier_who_prepared_the_claim():
    [item] = found("VER-1", edited(CLAIM, prepared_by=VERIFIER))
    assert item[:6] == (ACCESS, AT_VERIFIER, "VER-1", "error", PREPARED, CLAIM)


@EVERY_WAY
def test_ver_1_finds_every_claim_that_relies_on_the_evidence(way):
    check = checked("all_compared_items_match")
    claim = relying(way, check, prepared_by=VERIFIER)
    [item] = on_check(check, add=[*CHECKS, claim])
    assert item[:6] == (check["record_id"], AT_VERIFIER, "VER-1", "error", PREPARED, claim["record_id"])


@pytest.mark.parametrize("fields", [["verifier"], ["verified_at"], ["verifier", "verified_at"]], ids="-".join)
@pytest.mark.parametrize("basis", ["independently_checked", "independently_verified"])
def test_ver_1_refuses_a_check_whose_verifier_or_time_is_only_assumed(basis, fields):
    record = edited(ACCESS, {f"/verification/{field}/source": ASSUMED for field in fields}, basis=basis)
    [item] = found("VER-1", record)
    assert item[:6] == (ACCESS, AT_VERIFIER, "VER-1", "not_established", ONLY_ASSUMED, "")


def test_ver_1_accepts_an_assumption_about_another_part_of_the_check_and_in_a_reported_one():
    assert found("VER-1", edited(ACCESS, {"/verification/steps/source": ASSUMED})) == []
    assert found("VER-1", edited(ACCESS, {"/verification/verifier/source": ASSUMED}, basis="reported_external_check")) == []


@pytest.mark.parametrize("basis", ["independently_checked", "independently_verified"])
def test_ver_1_compares_the_claims_that_the_evidence_is_about(basis):
    claim = other_claim(MARCH_4) | {"prepared_by": VERIFIER}
    check = checked("all_compared_items_match", basis=basis, **about(RECORDS[CLAIM], claim))
    [item] = on_check(check, add=[claim])
    assert item[:6] == (check["record_id"], AT_VERIFIER, "VER-1", "error", PREPARED, claim["record_id"])


def test_ver_1_refuses_a_verifier_who_recorded_the_access():
    [item] = found("VER-1", edited(ACCESS, prepared_by=VERIFIER))
    assert item[:6] == (ACCESS, AT_VERIFIER, "VER-1", "not_established", RECORDED, "")


def test_ver_1_lets_a_verifier_record_a_check_that_is_no_access():
    assert found("VER-1", add=[checked(prepared_by=VERIFIER)]) == []


def test_ver_1_does_not_see_independence_from_an_organization():
    [item] = found("VER-1", edited(CLAIM, prepared_by=ORGANIZATION))
    assert item[:6] == (ACCESS, AT_VERIFIER, "VER-1", "not_established", BY_ORGANIZATION, CLAIM)


def test_ver_1_accepts_a_check_about_a_claim_of_an_organization_that_does_not_rely_on_it():
    claim = other_claim(MARCH_4) | {"prepared_by": ORGANIZATION, "direct_access_support": {"evidence": ref(RECORDS[PROTOCOL])}}
    assert found("VER-1", add=[claim, checked(**about(claim))]) == []


@EVERY_WAY
@pytest.mark.parametrize("result", ["inconclusive", "differences_found"])
def test_ver_1_refuses_a_claim_that_relies_on_a_check_that_did_not_confirm_it(way, result):
    check = checked(result)
    claim = relying(way, check)
    [item] = on_check(check, add=[*CHECKS, claim])
    assert item[:6] == (check["record_id"], AT_VERIFIER, "VER-1", "not_established", NOT_CONFIRMED, claim["record_id"])


def test_ver_1_accepts_a_confirmed_discrepancy_that_no_claim_relies_on():
    discrepancy = {"statement": "One invented difference.", "scope": "One invented row."}
    assert found("VER-1", add=[checked(confirmed_discrepancy=discrepancy, **about(RECORDS[CLAIM]))]) == []


def test_ver_1_refuses_a_confirmed_discrepancy_by_the_one_who_prepared_the_claim():
    discrepancy = {"statement": "One invented difference.", "scope": "One invented row."}
    claim = other_claim(MARCH_4) | {"prepared_by": VERIFIER, "direct_access_support": {"evidence": ref(RECORDS[PROTOCOL])}}
    [item] = found("VER-1", add=[claim, checked(confirmed_discrepancy=discrepancy, **about(claim))])
    assert item[3:6] == ("error", PREPARED, claim["record_id"])


def test_ver_1_reports_every_problem():
    by_itself = observed({}) | {"prepared_by": VERIFIER, "basis": "independently_checked"}
    by_itself["verification"] = by_itself["verification"] | {"result": "inconclusive"}
    other = other_claim(MARCH_4) | {"prepared_by": ORGANIZATION}
    items = found("VER-1", by_itself, edited(CLAIM, prepared_by=VERIFIER), add=[other])
    assert sorted((item.reason, item.related) for item in items) == [
        (BY_ORGANIZATION, "ftc:temporal-claim:example.other"), (NOT_CONFIRMED, CLAIM),
        (NOT_CONFIRMED, "ftc:temporal-claim:example.other"), (PREPARED, CLAIM), (RECORDED, "")]


def test_ver_1_judges_only_independent_checks():
    reported = checked(basis="reported_external_check")
    assert found("VER-1", add=[reported, relying("label", reported, prepared_by=VERIFIER)]) == []


def corrected(claim):
    """The correction of a claim. It has another preparer and relies on other evidence."""
    return heir(claim) | {name: RECORDS[CLAIM][name] for name in ("prepared_by", "direct_access_support")}


@pytest.mark.parametrize("result, preparer, reason", [
    ("all_compared_items_match", VERIFIER, PREPARED), ("all_compared_items_match", ORGANIZATION, BY_ORGANIZATION),
    ("differences_found", RECORDS[CLAIM]["prepared_by"], NOT_CONFIRMED)], ids=["verifier", "organization", "not confirmed"])
def test_ver_1_does_not_count_a_replaced_claim_that_relied_on_the_evidence(result, preparer, reason):
    check = checked(result)
    claim = relying("access", check, prepared_by=preparer)
    assert reasons(on_check(check, add=[claim])) == [reason]
    assert on_check(check, add=[claim, corrected(claim)]) == []


def test_ver_1_still_counts_a_replaced_claim_that_the_evidence_is_about():
    claim = other_claim(MARCH_4) | {"prepared_by": VERIFIER}
    check = checked("all_compared_items_match", **about(claim))
    [item] = on_check(check, add=[claim, corrected(claim)])
    assert item[3:6] == ("error", PREPARED, claim["record_id"])


def test_ver_1_builds_a_problem_once_for_a_claim_that_relies_on_the_evidence_and_is_named():
    check = checked("all_compared_items_match")
    claim = relying("access", check, prepared_by=VERIFIER)
    catalogued = availability.view([*RECORDS.values(), check | about(claim), claim])
    assert reasons(availability.ver_1(catalogued)) == [PREPARED]  # judge() would hide a second one


def test_ver_1_does_not_judge_replaced_evidence():
    check = checked()
    claim = relying("label", check)
    assert found("VER-1", add=[check, claim, heir(check)]) == []


def test_ver_1_does_not_raise_for_a_claim_that_is_not_in_the_catalog():
    assert found("VER-1", add=[checked(**about(other_claim(MARCH_4)))]) == []


# Conflicts. Every record of the example, also the assessment, was created at 08:00Z on 2030-04-01.

BEFORE, SAME_TIME, AFTER, LATER = (f"2030-0{number}-01T08:00:00Z" for number in (3, 4, 5, 6))


def rival(created=BEFORE, name="example.rival", **fields):
    """Another claim about the field, release, party and channel of the example. It names no conflict itself."""
    return other_claim(MARCH_4, name) | {"created_at": created} | fields


def rival_evidence(created=BEFORE, name="example.rival", **fields):
    """Another observation of the access of the example. Its basis allows it to name a conflict."""
    return reproducible(LOG) | {"record_id": f"ftc:evidence-record:{name}", "created_at": created} | fields


def against(*records):
    return {"conflicts_with": [ref(record) for record in records]}


def successor(record, created, relation="correction"):
    """A later record that takes the place of this one and names no conflict itself."""
    return without(heir(record, relation), "conflicts_with") | {"created_at": created}


def conflicts_of(record_id, *changed, add=()):
    """What conflicts() returns for the record with this id."""
    for record in (*changed, *add):
        assert catalog.structural_issues(SCHEMAS, record) == []
    records = RECORDS | {record["record_id"]: record for record in (*changed, *add)}
    catalogued = availability.view(records.values())
    return availability.conflicts(catalogued, records[record_id])


def moment(text):
    return availability._moment({"created_at": text})


def open_since(other, created):
    """An open conflict of the same scope."""
    return availability.Conflict((other["record_id"], 1), moment(created), False, False)


def test_moments_are_compared_and_not_their_text():
    assert moment("2030-04-01T08:00:00Z") < moment("2030-04-01T08:00:00.5Z") == moment("2030-04-01T08:00:00.500Z")


def test_conflicts_finds_nothing_in_the_example():
    assert conflicts_of(CLAIM) == conflicts_of(ACCESS) == []


def test_conflicts_reads_a_link_between_claims_from_both_sides():
    other = rival(**against(RECORDS[CLAIM]))
    assert conflicts_of(CLAIM, add=[other]) == [open_since(other, BEFORE)]
    assert conflicts_of(other["record_id"], add=[other]) == [open_since(RECORDS[CLAIM], BEFORE)]


def test_conflicts_reads_a_link_between_evidence_from_both_sides():
    other = rival_evidence(**against(RECORDS[ACCESS]))
    assert conflicts_of(ACCESS, add=[other]) == [open_since(other, BEFORE)]
    assert conflicts_of(other["record_id"], add=[other]) == [open_since(RECORDS[ACCESS], BEFORE)]


@pytest.mark.parametrize("created", [BEFORE, AFTER])
def test_conflicts_exist_since_the_record_that_carries_the_link(created):
    other = rival(created)
    assert conflicts_of(CLAIM, edited(CLAIM, **against(other)), add=[other]) == [open_since(other, SAME_TIME)]


@pytest.mark.parametrize("created, since", [(BEFORE, BEFORE), (AFTER, SAME_TIME)])
def test_conflicts_exist_since_the_earlier_link_when_both_carry_one(created, since):
    other = rival(created, **against(RECORDS[CLAIM]))
    claim = edited(CLAIM, **against(other))
    assert conflicts_of(CLAIM, claim, add=[other]) == [open_since(other, since)]
    assert conflicts_of(other["record_id"], claim, add=[other]) == [open_since(claim, since)]


def test_conflicts_counts_a_check_that_found_differences():
    check = checked(**about(RECORDS[CLAIM])) | {"created_at": BEFORE}
    assert conflicts_of(CLAIM, add=[check]) == [open_since(check, BEFORE)]
    assert conflicts_of(check["record_id"], add=[check]) == [open_since(RECORDS[CLAIM], BEFORE)]


@pytest.mark.parametrize("result", ["all_compared_items_match", "inconclusive"])
def test_conflicts_counts_no_other_result_of_a_check(result):
    assert conflicts_of(CLAIM, add=[checked(result, **about(RECORDS[CLAIM]))]) == []


def test_conflicts_never_follows_the_conflicts_of_the_other_record():
    second = rival(name="example.second")
    first = rival(name="example.first", **against(RECORDS[CLAIM], second))
    assert conflicts_of(CLAIM, add=[first, second]) == [open_since(first, BEFORE)]
    assert conflicts_of(second["record_id"], add=[first, second]) == [open_since(first, BEFORE)]


def test_conflicts_counts_a_record_that_names_itself():
    claim = edited(CLAIM, **against(RECORDS[CLAIM]))
    assert conflicts_of(CLAIM, claim) == [open_since(claim, SAME_TIME)]
    [item] = on_assessment("DA-8", claim)
    assert item[4:6] == (IN_CONFLICT, CLAIM)


def test_conflicts_keeps_a_record_that_is_not_in_the_catalog():
    gone = rival()
    assert conflicts_of(CLAIM, edited(CLAIM, **against(gone))) == [open_since(gone, SAME_TIME)]


@pytest.mark.parametrize("side", ["own", "other"])
@pytest.mark.parametrize("created, relation, closed", [
    (AFTER, "correction", True), (SAME_TIME, "correction", False), (BEFORE, "correction", False),
    (AFTER, "replacement", False)], ids=["later correction", "at the same time", "earlier correction", "replacement"])
def test_conflicts_are_closed_only_by_a_later_correction_of_a_side(side, created, relation, closed):
    other = rival(SAME_TIME, **against(RECORDS[CLAIM]))
    old = RECORDS[CLAIM] if side == "own" else other
    [item] = conflicts_of(CLAIM, add=[other, successor(old, created, relation)])
    assert item.closed is closed


@pytest.mark.parametrize("created, closed", [(SAME_TIME, False), (AFTER, False), (LATER, True)],
                         ids=["between the links", "with the last link", "after both links"])
@pytest.mark.parametrize("first, last", [(BEFORE, AFTER), (AFTER, BEFORE)], ids=["claim is last", "other is last"])
def test_conflicts_are_closed_only_by_a_correction_after_the_last_link(first, last, created, closed):
    other = rival(first, **against(RECORDS[CLAIM]))
    claim = edited(CLAIM, created_at=last, **against(other))
    expected = open_since(other, BEFORE)._replace(closed=closed)  # it still exists since the first link
    assert conflicts_of(CLAIM, claim, add=[other, successor(other, created)]) == [expected]
    assert conflicts_of(other["record_id"], claim, add=[other, successor(claim, created)]) == [
        expected._replace(other=(CLAIM, 1))]


def test_conflicts_of_a_later_record_are_not_closed_by_an_earlier_correction():
    other = rival(**against(RECORDS[CLAIM]))
    again = heir(RECORDS[CLAIM], "replacement") | {"record_id": "ftc:temporal-claim:example.again", "created_at": AFTER}
    again |= against(other)
    assert conflicts_of(again["record_id"], add=[other, successor(other, SAME_TIME), again]) == [open_since(other, AFTER)]


def test_conflicts_are_not_closed_by_the_correction_of_another_record():
    other = rival(**against(RECORDS[CLAIM]))
    [item] = conflicts_of(CLAIM, add=[other, successor(RECORDS[ACCESS], AFTER)])
    assert not item.closed


EXTRACT = {"system_extract": {"system_id": "example-system", "extract_id": "example-extract", "content_sha256": "ab" * 32}}


def with_access(record, field, value):
    """A copy of a claim whose access names another party or channel, or leaves it open."""
    return record | {"access": record["access"] | {field: value}}


def elsewhere(field, name):
    """A party or channel of a claim, with another id."""
    given = RECORDS[CLAIM]["access"][field]
    return given | {"value": given["value"] | {name: "another-one"}}


def published(release=RELEASE, channel="example-portal"):
    """A claim that a release was published through a channel. Its subject is the release."""
    return edited(PUBLICATION, record_id="ftc:temporal-claim:example.publication", subject=ref(RECORDS[release]),
                  publication_channel={"channel_id": channel, "description": "Invented channel."}, **against(RECORDS[CLAIM]))


def unstated_access(field):
    """A claim that gives no time and leaves the party or the channel open."""
    return with_access(unstated(), field, OPEN) | {"record_id": "ftc:temporal-claim:example.rival"}


@pytest.mark.parametrize("other, differs", [
    (rival(), False),
    (rival(subject=ref(RECORDS[OTHER_FIELD])), True),
    (rival(source_release=ref(RECORDS[OTHER_RELEASE])), True),
    (without(rival(), "source_release"), False),
    (with_access(rival(), "accessing_party", elsewhere("accessing_party", "party_class")), True),
    (with_access(rival(), "access_channel", elsewhere("access_channel", "channel_id")), True),
    (unstated_access("accessing_party"), False), (unstated_access("access_channel"), False),
    (rival(scope="Another invented scope."), False),
    (published(), False), (published(release=OTHER_RELEASE), True), (published(channel="another-channel"), True)],
    ids=["same", "field", "release", "no release", "party", "channel", "open party", "open channel", "free text",
         "publication", "publication of another release", "publication elsewhere"])
def test_conflicts_between_claims_have_another_scope_only_when_both_give_different_ids(other, differs):
    other = other | against(RECORDS[CLAIM])
    assert [item.other_scope for item in conflicts_of(CLAIM, add=[other])] == [differs]
    assert [item.other_scope for item in conflicts_of(other["record_id"], add=[other])] == [differs]


SEEN = pytest.mark.parametrize("changes, differs", [
    ({}, False), ({"source_field": ref(RECORDS[OTHER_FIELD])}, True),
    ({"observed_object": {"release": ref(RECORDS[OTHER_RELEASE])}}, True), ({"observed_object": EXTRACT}, False),
    ({"accessing_party/party_class": "another-party"}, True), ({"access_channel/channel_id": "another-channel"}, True)],
    ids=["same", "field", "release", "system extract", "party", "channel"])


@SEEN
def test_conflicts_between_evidence_compare_what_was_observed(changes, differs):
    other = rival_evidence(**against(RECORDS[ACCESS])) | {"access_observation": observed(changes)["access_observation"]}
    assert [item.other_scope for item in conflicts_of(ACCESS, add=[other])] == [differs]


def differing(claim, changes=()):
    """An older independent check that observed the access of the example, with these changes, and contradicts the claim."""
    check = observed(dict(changes)) | {"record_id": "ftc:evidence-record:example.check", "basis": "independently_checked",
                                       "created_at": BEFORE}
    check["verification"] = check["verification"] | {"result": "differences_found"}
    return check | about(claim)


@SEEN
def test_conflicts_of_a_check_about_a_claim_compare_only_the_access_that_it_observed(changes, differs):
    assert [item.other_scope for item in conflicts_of(CLAIM, add=[differing(RECORDS[CLAIM], changes)])] == [differs]


COMPUTED = pytest.mark.parametrize("kind", ["derived-feature", "learned-transformation"])


def claim_about(kind, name="example.one"):
    """A claim about a derived feature or a learned transformation, with the release, party and channel of the example."""
    return unstated() | {"record_id": "ftc:temporal-claim:example.top",
                         "subject": {"record_id": f"ftc:{kind}:{name}", "record_version": 1}}


@COMPUTED
def test_conflicts_never_have_another_scope_because_a_computed_value_is_not_a_source_field(kind):
    top = claim_about(kind)
    for other in (differing(top), rival(**against(top))):
        assert conflicts_of(top["record_id"], add=[top, other]) == [open_since(other, BEFORE)]
        assert conflicts_of(other["record_id"], add=[top, other]) == [open_since(top, BEFORE)]


@COMPUTED
def test_conflicts_between_computed_values_have_another_scope_when_these_differ(kind):
    top = claim_about(kind)
    for name, differs in ("example.one", False), ("example.another-one", True):
        other = claim_about(kind, name) | {"record_id": "ftc:temporal-claim:example.rival"} | against(top)
        assert [item.other_scope for item in conflicts_of(top["record_id"], add=[top, other])] == [differs]


def test_conflicts_of_a_computed_claim_still_compare_release_party_and_channel():
    top = claim_about("derived-feature")
    for changes in ({"observed_object": {"release": ref(RECORDS[OTHER_RELEASE])}},
                    {"accessing_party/party_class": "another-party"}, {"access_channel/channel_id": "another-channel"}):
        assert [item.other_scope for item in conflicts_of(top["record_id"], add=[top, differing(top, changes)])] == [True]


def test_conflicts_with_evidence_that_observed_no_access_have_the_same_scope():
    elsewhere_collected = checked(**against(RECORDS[ACCESS]))
    elsewhere_collected["access_channel"] = elsewhere("access_channel", "channel_id")
    elsewhere_collected["sources"] = [{"release": ref(RECORDS[OTHER_RELEASE])}]
    assert [item.other_scope for item in conflicts_of(ACCESS, add=[elsewhere_collected])] == [False]


def test_conflicts_compare_releases_by_their_bytes_when_the_versions_differ():
    for fields, differs in ({}, False), ({"sha256": "cd" * 32}, True):
        release = later_release(**fields)
        other = rival(source_release=ref(release), **against(RECORDS[CLAIM]))
        records = [*RECORDS.values(), release, other]
        [item] = availability.conflicts(availability.view(records), RECORDS[CLAIM])
        assert item.other_scope is differs


# CON-1

AT_SUPPORT, AT_CLAIMS, AT_LIST = "$.support", "$.temporal_claims", "$.evidence"
NOT_NAMED = "a conflict that existed was not named"
OUT_OF_SCOPE = "a conflict has another scope"
CLOSED = "the conflict was closed by a correction"
LATE = "a later conflict calls for a new assessment"
OPEN_OUTCOMES = ["indeterminate", "not_established", "conflicting"]


def result(outcome):
    """The assessment of the example with another outcome than a positive one. It lists the claim and its evidence."""
    extra = {"conflicting_evidence": [ref(RECORDS[ACCESS]), ref(RECORDS[PROTOCOL])]} if outcome == "conflicting" else {}
    return refusal() | {"outcome": outcome} | extra


def naming(assessment, *records):
    """The assessment, with these records added to the list for their type."""
    lists = {"temporal-claim": "temporal_claims", "evidence-record": "evidence"}
    for record in records:
        name = lists[record["record_type"]]
        assessment = assessment | {name: [*assessment[name], ref(record)]}
    return assessment


EITHER_SIDE = pytest.mark.parametrize("claim, other", [
    (RECORDS[CLAIM], rival(**against(RECORDS[CLAIM]))),
    (edited(CLAIM, created_at=BEFORE), rival(SAME_TIME, **against(RECORDS[CLAIM]))),
    (edited(CLAIM, created_at=BEFORE, **against(rival())), rival(SAME_TIME)),
    (edited(CLAIM, **against(rival())), rival())],
    ids=["older rival", "newer rival", "older claim", "newer claim"])  # the only record that carries the link
POSITIVE_OR_NOT = pytest.mark.parametrize("assessment, place", [
    (RECORDS[ASSESSMENT], AT_SUPPORT), (refusal(), AT_CLAIMS), *((result(outcome), AT_CLAIMS) for outcome in OPEN_OUTCOMES)],
    ids=["positive", "negative", *OPEN_OUTCOMES])


def test_con_1_accepts_records_without_a_conflict():
    assert found("CON-1") == found("CON-1", refusal()) == []


@POSITIVE_OR_NOT
@EITHER_SIDE
def test_con_1_refuses_an_existing_conflict_that_is_not_named(assessment, place, claim, other):
    [item] = found("CON-1", assessment, claim, add=[other])
    assert item[:6] == (ASSESSMENT, place, "CON-1", "error", NOT_NAMED, other["record_id"])


@POSITIVE_OR_NOT
@EITHER_SIDE
def test_con_1_accepts_an_existing_conflict_that_is_named(assessment, place, claim, other):
    assert found("CON-1", naming(assessment, other), claim, add=[other]) == []


@pytest.mark.parametrize("assessment, place", [(RECORDS[ASSESSMENT], AT_SUPPORT), (refusal(), AT_LIST)],
                         ids=["positive", "negative"])
def test_con_1_also_looks_at_the_evidence(assessment, place):
    other = rival_evidence(**against(RECORDS[ACCESS]))
    [item] = found("CON-1", assessment, add=[other])
    assert item[:6] == (ASSESSMENT, place, "CON-1", "error", NOT_NAMED, other["record_id"])
    assert found("CON-1", naming(assessment, other), add=[other]) == []


def test_con_1_accepts_evidence_that_is_named_as_conflicting():
    other = rival_evidence(**against(RECORDS[ACCESS]))
    named = result("conflicting") | {"conflicting_evidence": [ref(RECORDS[ACCESS]), ref(other)]}
    assert found("CON-1", named, add=[other]) == []


def test_con_1_counts_a_check_that_found_differences():
    check = checked(**about(RECORDS[CLAIM])) | {"created_at": BEFORE}
    assert reasons(found("CON-1", add=[check])) == [NOT_NAMED]
    assert found("CON-1", naming(RECORDS[ASSESSMENT], check), add=[check]) == []


@POSITIVE_OR_NOT
def test_con_1_leaves_a_conflict_of_another_scope_to_a_person(assessment, place):
    for created in (BEFORE, AFTER):
        other = rival(created, subject=ref(RECORDS[OTHER_FIELD]), **against(RECORDS[CLAIM]))
        for records in ([other], [other, successor(other, LATER)]):  # nothing else is said, also when it is closed
            [item] = found("CON-1", assessment, add=records)
            assert item[:6] == (ASSESSMENT, place, "CON-1", "human_check", OUT_OF_SCOPE, other["record_id"])


@POSITIVE_OR_NOT
def test_con_1_leaves_a_conflict_that_was_closed_to_a_person(assessment, place):
    for created in (BEFORE, AFTER):
        other = rival(created, **against(RECORDS[CLAIM]))
        [item] = found("CON-1", assessment, add=[other, successor(other, LATER)])
        assert item[:6] == (ASSESSMENT, place, "CON-1", "human_check", CLOSED, other["record_id"])


@pytest.mark.parametrize("created, relation", [(BEFORE, "correction"), (LATER, "replacement")])
def test_con_1_does_not_take_another_successor_for_an_answer(created, relation):
    other = rival(SAME_TIME, **against(RECORDS[CLAIM]))
    assert reasons(found("CON-1", add=[other, successor(other, created, relation)])) == [NOT_NAMED]


@pytest.mark.parametrize("outcome", ["not_available_through_release_and_channel", *OPEN_OUTCOMES])
def test_con_1_asks_for_a_new_assessment_after_a_later_conflict(outcome):
    other = rival(AFTER, **against(RECORDS[CLAIM]))
    [item] = found("CON-1", result(outcome), add=[other])
    assert item[:6] == (ASSESSMENT, AT_CLAIMS, "CON-1", "human_check", LATE, other["record_id"])


def test_con_1_leaves_a_later_conflict_of_a_positive_result_to_da_8():
    assert found("CON-1", add=[rival(AFTER, **against(RECORDS[CLAIM]))]) == []


def test_con_1_looks_at_the_whole_support_of_a_positive_result():
    top, other = computed_claim("example.top", CLAIM), rival(**against(RECORDS[CLAIM]))
    assessment = resting_on(INSTANTS, top) | {"temporal_claims": [ref(top)]}
    [item] = found("CON-1", assessment, add=[top, other])
    assert item[1:2] + item[4:6] == (AT_SUPPORT, NOT_NAMED, other["record_id"])


def test_con_1_counts_a_check_of_an_input_field_against_a_computed_claim():
    top = computed_claim("example.top", CLAIM)
    check, assessment = differing(top), resting_on(INSTANTS, top) | {"temporal_claims": [ref(top)]}
    [item] = found("CON-1", assessment, add=[top, check])
    assert item[1:6] == (AT_SUPPORT, "CON-1", "error", NOT_NAMED, check["record_id"])
    assert found("CON-1", naming(assessment, check), add=[top, check]) == []


def test_con_1_accepts_a_conflict_inside_the_support():
    other = rival(**against(RECORDS[CLAIM]))
    assessment = without(resting_on(INSTANTS, RECORDS[CLAIM], other), "temporal_claims")
    assert found("CON-1", assessment, add=[other]) == []


def test_con_1_reports_only_direct_conflicts():
    second = rival(name="example.second")
    first = rival(name="example.first", **against(RECORDS[CLAIM], second))
    assert [item.related for item in found("CON-1", add=[first, second])] == [first["record_id"]]


def test_con_1_does_not_judge_what_is_replaced_or_not_assessed():
    other = rival(**against(RECORDS[CLAIM]))
    settled = naming(RECORDS[ASSESSMENT], other) | {"record_id": "ftc:assessment:example.heir",
                                                    "supersedes": supersedes(RECORDS[ASSESSMENT], "correction")}
    assert found("CON-1", add=[other, settled]) == []
    unassessed = without(refusal(), "evidence", "rationale", "unmet_conditions") | {
        "outcome": "not_assessed", "open_question": "When?", "evidence_coverage": "none"}
    assert found("CON-1", unassessed, add=[other]) == []


def test_con_1_does_not_raise_for_records_that_are_not_in_the_catalog():
    gone = rival()
    [item] = found("CON-1", edited(CLAIM, **against(gone)))
    assert item[4:6] == (NOT_NAMED, gone["record_id"])
    other = rival(**against(gone | {"record_id": "ftc:temporal-claim:example.gone"}))
    listed = refusal() | {"temporal_claims": [{"record_id": "ftc:temporal-claim:example.gone", "record_version": 1}]}
    [item] = found("CON-1", listed, add=[other])
    assert item[1:2] + item[4:6] == (AT_CLAIMS, NOT_NAMED, other["record_id"])


# DA-8: open conflicts

IN_CONFLICT = "an open conflict affects the support"
CONFLICT_LATER = "a conflict was recorded after this assessment"
WHEN = pytest.mark.parametrize("created, reason", [
    (BEFORE, IN_CONFLICT), (SAME_TIME, IN_CONFLICT), (AFTER, CONFLICT_LATER)], ids=["before", "same time", "after"])


@WHEN
def test_da_8_refuses_support_with_an_open_conflict(created, reason):
    for other in (rival(created, **against(RECORDS[CLAIM])), rival_evidence(created, **against(RECORDS[ACCESS])),
                  checked(**about(RECORDS[CLAIM])) | {"created_at": created}):
        for assessment in (RECORDS[ASSESSMENT], naming(RECORDS[ASSESSMENT], other)):  # naming a conflict does not settle it
            [item] = on_assessment("DA-8", assessment, add=[other])
            assert item[:6] == (ASSESSMENT, AT_CLAIM, "DA-8", "not_established", reason, other["record_id"])


@pytest.mark.parametrize("created", [BEFORE, AFTER])
def test_da_8_asks_a_person_about_a_claim_with_an_open_conflict_listed_or_not(created):
    for other, path in ((rival(created, **against(RECORDS[CLAIM])), "$.conflicts_with"),
                        (checked(**about(RECORDS[CLAIM])) | {"created_at": created}, "$.conflicts_with"),
                        (rival_evidence(created, **against(RECORDS[ACCESS])), AT_EVIDENCE)):
        [item] = [item for item in without_assessments(add=[other]) if item.record == CLAIM]
        assert item[:6] == (CLAIM, path, "DA-8", "human_check", IN_CONFLICT, other["record_id"])
        assert item in found("DA-8", add=[other])
        settled = without(successor(other, LATER), "about_claims")  # a check that still finds the difference settles nothing
        assert without_assessments(add=[other, settled]) == []


@pytest.mark.parametrize("record", CHECKS, ids=["verification", "presence"])
def test_da_8_asks_a_person_about_a_published_claim_whose_evidence_has_an_open_conflict(record):
    published, other = published_claim("example.published"), rival_evidence(**against(record))
    [item] = without_assessments(add=[published, *CHECKS, other])
    assert item[:6] == (published["record_id"], "$.publication_support", "DA-8", "human_check", IN_CONFLICT, other["record_id"])


def test_da_8_leaves_a_conflict_of_another_scope_out_of_what_it_says_about_a_claim():
    other = rival(subject=ref(RECORDS[OTHER_FIELD]), **against(RECORDS[CLAIM]))
    assert without_assessments(add=[other]) == []


def test_da_8_asks_a_person_about_a_computed_claim_only_for_its_own_conflicts():
    top = computed_claim("example.top", CLAIM)
    items = without_assessments(add=[top, rival(**against(RECORDS[CLAIM]))])
    assert sorted(item.record for item in items) == [CLAIM, "ftc:temporal-claim:example.rival"]
    [item] = without_assessments(add=[top, differing(top)])
    assert item[:2] + item[3:5] == (top["record_id"], "$.conflicts_with", "human_check", IN_CONFLICT)


@EITHER_SIDE
def test_da_8_reads_a_conflict_from_both_sides(claim, other):
    [item] = on_assessment("DA-8", claim, add=[other])
    assert item[4:6] == (IN_CONFLICT, other["record_id"])


@WHEN
def test_da_8_names_the_claim_whose_support_has_the_conflict(created, reason):
    sound = other_claim(MARCH_4) | {"direct_access_support": {"evidence": ref(RECORDS[PROTOCOL])}}
    top, other = computed_claim("example.top", CLAIM), rival(created, **against(RECORDS[CLAIM]))
    [item] = on_assessment("DA-8", resting_on(INSTANTS, sound, top), add=[sound, top, other])
    assert item[1:2] + item[4:6] == ("$.support.availability_claims[1]", reason, other["record_id"])


def test_da_8_counts_a_check_of_an_input_field_against_a_computed_claim():
    top = computed_claim("example.top", CLAIM)
    [item] = on_assessment("DA-8", resting_on(INSTANTS, top), add=[top, differing(top)])
    assert item[1:6] == (AT_CLAIM, "DA-8", "not_established", IN_CONFLICT, "ftc:evidence-record:example.check")


def test_da_8_counts_only_direct_conflicts():
    second = rival(name="example.second")
    first = rival(name="example.first", **against(RECORDS[CLAIM], second))
    assert [item.related for item in on_assessment("DA-8", add=[first, second])] == [first["record_id"]]
    assert on_assessment("DA-8", add=[rival(name="example.first", **against(second)), second]) == []


@pytest.mark.parametrize("assessment", [RECORDS[ASSESSMENT], refusal()], ids=["positive", "negative"])
def test_da_8_leaves_closed_conflicts_and_those_of_another_scope_to_con_1(assessment):
    for created in (BEFORE, AFTER):
        other = rival(created, **against(RECORDS[CLAIM]))
        assert found("DA-8", assessment, add=[other, successor(other, LATER)]) == []
        assert found("DA-8", assessment, add=[other | {"subject": ref(RECORDS[OTHER_FIELD])}]) == []


def test_da_8_does_not_take_a_replacement_for_an_answer():
    other = rival(**against(RECORDS[CLAIM]))
    for assessment in (RECORDS[ASSESSMENT], refusal()):
        assert reasons(on_assessment("DA-8", assessment, add=[other, successor(other, LATER, "replacement")])) == [IN_CONFLICT]


@pytest.mark.parametrize("created", [BEFORE, SAME_TIME])
def test_da_8_refuses_a_definite_negative_on_a_claim_with_an_open_conflict(created):
    other = rival(created, **against(RECORDS[CLAIM]))
    for assessment in (refusal(), naming(refusal(), rival_evidence())):
        [item] = on_assessment("DA-8", assessment, add=[other, rival_evidence()])
        assert item[:6] == (ASSESSMENT, AT_CLAIMS, "DA-8", "not_established", IN_CONFLICT, other["record_id"])


def test_da_8_leaves_a_later_conflict_and_one_of_the_evidence_of_a_negative_to_con_1():
    assert on_assessment("DA-8", refusal(), add=[rival(AFTER, **against(RECORDS[CLAIM]))]) == []
    assert on_assessment("DA-8", refusal(), add=[rival_evidence(**against(RECORDS[ACCESS]))]) == []


@pytest.mark.parametrize("outcome", OPEN_OUTCOMES)
def test_da_8_refuses_no_open_result_for_a_conflict(outcome):
    assert on_assessment("DA-8", result(outcome), add=[rival(**against(RECORDS[CLAIM]))]) == []


# PUB-1. In the fixture the release was published at 09:00Z on 2030-03-05 and the claim says not after that moment.

PHASE_2B = {record["record_id"]: record for record in load("synthetic/phase-2b-availability.json")["records"]}
RELEASED = PHASE_2B["ftc:temporal-claim:example.release-1.publication"]
RELEASE_CHECK = PHASE_2B["ftc:evidence-record:example.release-1.publication-check"]
FIELD_SEEN = PHASE_2B["ftc:evidence-record:example.balance.presence"]
OPEN_FILE = PHASE_2B["ftc:temporal-claim:example.balance.published"]
AT_PUBLICATION = "$.publication_support"
UNVERIFIED = "the publication is not verified"
ABOUT_ANOTHER = "the check is about another claim"
UNPUBLISHED = "the publication of this release is not shown"
CHANNEL = "the channel differs"
NO_FIELD = "the field is not shown in this release"
UNVERIFIED_FIELD = "the presence of the field is not verified"
TOO_EARLY = "the claim says earlier than the publication shows"
MAYBE_TOO_EARLY = "it is not certain that the claim allows for the publication"
ASK = ("whether the evidence shows the values of this field in the file, and whether the party could use the channel, "
       "needs a person")
ELSEWHERE = {"channel_id": "another-channel", "description": "Invented channel."}
WEBSITE = [{"external_url": "https://example.invalid/release-1"}]


def with_fixture(rule, *changed, add=(), gone=()):
    """What a rule says about the fixture of this phase, with some records replaced, added or left out."""
    chain = PHASE_2B | {record["record_id"]: record for record in changed if record["record_id"] in PHASE_2B}
    return found(rule, *changed, add=[*(record for name, record in chain.items() if name not in gone), *add])


def pub_1(*changed, add=(), gone=()):
    return with_fixture("PUB-1", *changed, add=add, gone=gone)


def backed_by(**references):
    """The claim of the fixture, with other references behind it."""
    return OPEN_FILE | {"publication_support": OPEN_FILE["publication_support"] | references}


def stated(record, value):
    return record | {"statement": {"state": "present", "value": value}}


def on_basis(record, basis):
    """The evidence with this basis, and with the type that belongs to it."""
    if basis in ("declared", "repository_reproducible"):
        kind = "source_declaration" if basis == "declared" else "repository_observation"
        return without(record, "verification") | {"basis": basis, "evidence_type": kind}
    return record | {"basis": basis}


def test_the_whole_catalog_with_the_new_records_has_no_failing_integrity_finding():
    assert not PHASE_2B.keys() & RECORDS.keys()
    records = [*RECORDS.values(), *PHASE_2B.values()]
    assert [catalog.structural_issues(SCHEMAS, record) for record in PHASE_2B.values()] == [[]] * len(PHASE_2B)
    assert semantics.is_consistent(looked_up(records))


def test_the_new_records_leave_only_what_a_person_has_to_decide():
    items = judged(add=PHASE_2B.values())
    limit, access = "ftc:temporal-claim:example.limit.available", "ftc:evidence-record:example.access-2"
    assert [item[:6] for item in items if item.record in PHASE_2B] == [
        (LABEL_SEEN["record_id"], AT_LABEL, "LABEL-1", "human_check", STATES_EVENT, LABEL_CHECK["record_id"]),
        (OPEN_FILE["record_id"], AT_PUBLICATION, "PUB-1", "human_check", ASK, FIELD_SEEN["record_id"]),
        *((limit, *item[1:5], access) for item in judged() if item.record == CLAIM)]  # as for the access of the example
    assert [item for item in items if item.record not in PHASE_2B] == judged()


@pytest.mark.parametrize("basis", ["declared", "repository_reproducible", "reported_external_check", "independently_checked"])
def test_pub_1_refuses_a_publication_that_is_not_verified(basis):
    [item] = pub_1(on_basis(RELEASE_CHECK, basis))
    assert item[:6] == (OPEN_FILE["record_id"], AT_PUBLICATION, "PUB-1", "not_established", UNVERIFIED,
                        RELEASE_CHECK["record_id"])


def test_pub_1_refuses_a_verification_that_is_not_in_the_catalog():
    [item] = pub_1(gone=[RELEASE_CHECK["record_id"]])
    assert item[3:6] == ("not_established", UNVERIFIED, RELEASE_CHECK["record_id"])


@pytest.mark.parametrize("claims", [
    {}, about(RECORDS[CLAIM]), {"about_claims": [ref(RELEASED, record_version=2)]}], ids=["none", "another", "version"])
def test_pub_1_refuses_a_check_that_does_not_name_the_publication(claims):
    [item] = pub_1(without(RELEASE_CHECK, "about_claims") | claims)
    assert item[1:6] == (AT_PUBLICATION, "PUB-1", "not_established", ABOUT_ANOTHER, RELEASE_CHECK["record_id"])


def test_pub_1_accepts_a_check_that_names_other_claims_too():
    assert reasons(pub_1(RELEASE_CHECK | about(RECORDS[CLAIM], RELEASED))) == [ASK]


def observed_at_publication():
    """The claim about the publication, turned into one about the time of an observation of the field."""
    return without(RELEASED, "publication_channel") | {
        "dimension": "observation", "observation_event": "not_determined", "subject": ref(RECORDS[FIELD])}


@pytest.mark.parametrize("changed, add", [
    ([observed_at_publication()], []), ([RELEASED | {"statement": OPEN}], []), ([], [heir(RELEASED)]),
    ([RELEASED | {"subject": ref(RECORDS[OTHER_RELEASE])}], []), ([without(OPEN_FILE, "source_release")], []),
    ([OPEN_FILE | {"source_release": ref(RECORDS[OTHER_RELEASE])}], [])],
    ids=["dimension", "no value", "replaced", "other release", "claim without release", "claim of other release"])
def test_pub_1_refuses_a_publication_of_this_release_that_is_not_shown(changed, add):
    [item] = pub_1(*changed, add=add)
    assert item[1:6] == (AT_PUBLICATION, "PUB-1", "not_established", UNPUBLISHED, RELEASED["record_id"])


def test_pub_1_refuses_a_publication_that_is_not_in_the_catalog():
    [item] = pub_1(gone=[RELEASED["record_id"]])
    assert item[3:6] == ("not_established", UNPUBLISHED, RELEASED["record_id"])


def test_pub_1_refuses_support_that_names_another_release():
    assert reasons(pub_1(backed_by(source_release=ref(RECORDS[OTHER_RELEASE])))) == [NO_FIELD, UNPUBLISHED]


@pytest.mark.parametrize("fields, expected", [({}, [ASK]), ({"sha256": "cd" * 32}, [UNPUBLISHED])], ids=["same", "other"])
def test_pub_1_compares_two_versions_of_a_release_by_their_bytes(fields, expected):
    release = later_release(**fields)
    assert reasons(pub_1(RELEASED | {"subject": ref(release)}, add=[release])) == expected


@pytest.mark.parametrize("changed", [
    RELEASED | {"publication_channel": ELSEWHERE},
    with_access(OPEN_FILE, "access_channel", elsewhere("access_channel", "channel_id"))], ids=["publication", "claim"])
def test_pub_1_refuses_a_publication_through_another_channel(changed):
    [item] = pub_1(changed)
    assert item[1:6] == (AT_PUBLICATION, "PUB-1", "not_established", CHANNEL, RELEASED["record_id"])


@pytest.mark.parametrize("changed", [
    [edited(FIELD, observed_in=[ref(RECORDS[OTHER_RELEASE])])],
    [OPEN_FILE | {"subject": ref(RECORDS[FIELD], record_version=9)}],
    [OPEN_FILE | {"subject": {"record_id": "ftc:learned-transformation:uci.baseline.scaler", "record_version": 1}}],
    [FIELD_SEEN | {"sources": WEBSITE}], [FIELD_SEEN | {"sources": [{"release": ref(RECORDS[OTHER_RELEASE])}]}]],
    ids=["seen elsewhere", "unknown field", "no field", "no release", "other release"])
def test_pub_1_refuses_a_field_that_is_not_shown_in_the_release(changed):
    [item] = pub_1(*changed)
    assert item[1:6] == (AT_PUBLICATION, "PUB-1", "not_established", NO_FIELD, FIELD_SEEN["record_id"])


def test_pub_1_refuses_evidence_of_the_field_that_is_not_in_the_catalog():
    [item] = pub_1(gone=[FIELD_SEEN["record_id"]])
    assert item[3:6] == ("not_established", NO_FIELD, FIELD_SEEN["record_id"])


def present_by(access, **fields):
    """What PUB-1 says when this observed access shows the field."""
    access = access | {"record_id": PRESENT} | fields
    return reasons(pub_1(backed_by(field_presence=ref(access)), add=[access]))


@pytest.mark.parametrize("changes, expected", [
    ({}, [ASK]), ({"access_result": "value_viewable"}, [ASK]), ({"source_field/record_version": 2}, [ASK]),
    ({"source_field": ref(RECORDS[OTHER_FIELD])}, [NO_FIELD]),
    ({"access_result": "access_denied"}, [NO_FIELD]), ({"access_result": "stored_only"}, [NO_FIELD]),
    ({"access_result": "asserted_only"}, [NO_FIELD]),
    ({"observed_object": {"release": ref(RECORDS[OTHER_RELEASE])}}, [NO_FIELD]), ({"observed_object": EXTRACT}, [NO_FIELD])],
    ids=["retrieved", "viewable", "field version", "other field", "denied", "stored", "asserted", "other release",
         "system extract"])
def test_pub_1_finds_the_field_only_in_an_access_that_saw_it_in_this_release(changes, expected):
    assert present_by(observed(changes)) == expected  # its sources name this release in every case
    assert present_by(observed(changes), sources=WEBSITE) == expected


@pytest.mark.parametrize("access, expected", [
    (reproducible(LOG), [ASK]), (reproducible(), [UNVERIFIED_FIELD]),
    (reproducible(LOG, coverage="partial"), [UNVERIFIED_FIELD]), (reproducible(coverage="unknown"), [UNVERIFIED_FIELD])],
    ids=["good", "no location", "partial", "both"])
def test_pub_1_asks_of_a_reproducible_access_to_the_field_what_da_1_asks(access, expected):
    assert present_by(access) == expected


def test_pub_1_refuses_a_field_whose_access_was_checked_before_it_happened():
    assert present_by(made_at("2030-03-04T14:04:59Z", RECORDS[ACCESS])) == [UNVERIFIED_FIELD]


def test_pub_1_does_not_report_one_cause_as_a_missing_and_as_an_unverified_field():
    backed, unbacked = reproducible(LOG), reproducible()
    for record in (backed, unbacked):
        record["access_observation"]["access_result"] = "access_denied"
    assert present_by(backed) == [NO_FIELD]
    assert present_by(unbacked) == [NO_FIELD, UNVERIFIED_FIELD]  # two causes


def test_pub_1_finds_the_release_among_several():
    other, release = ref(RECORDS[OTHER_RELEASE]), later_release()
    field = edited(FIELD, observed_in=[other, ref(release)])
    seen = FIELD_SEEN | {"sources": [*WEBSITE, {"release": other}, {"release": ref(release)}]}
    assert reasons(pub_1(field, seen, add=[release])) == [ASK]


@pytest.mark.parametrize("basis", ["declared", "reported_external_check", "independently_checked"])
def test_pub_1_refuses_a_field_whose_presence_is_not_verified(basis):
    [item] = pub_1(on_basis(FIELD_SEEN, basis))
    assert item[1:6] == (AT_PUBLICATION, "PUB-1", "not_established", UNVERIFIED_FIELD, FIELD_SEEN["record_id"])


def test_pub_1_accepts_a_field_whose_presence_the_repository_reproduces():
    assert reasons(pub_1(on_basis(FIELD_SEEN, "repository_reproducible"))) == [ASK]


PUBLISHED_AT, PUBLICATION_DAY = at("2030-03-05T09:00:00Z"), day("2030-03-05")


@pytest.mark.parametrize("limit, value", [
    (until(at("2030-03-05T09:00:01Z")), exact(PUBLISHED_AT)), (until(PUBLICATION_DAY), exact(PUBLISHED_AT)),
    (until(PUBLICATION_DAY), on(PUBLICATION_DAY)), (until(PUBLICATION_DAY), one_sided("not_after", PUBLICATION_DAY)),
    (until(PUBLICATION_DAY), between(MARCH_4, PUBLICATION_DAY))], ids=["later", "that day", "day", "not after", "interval"])
def test_pub_1_accepts_a_limit_that_reaches_the_publication(limit, value):
    claim = stated(OPEN_FILE, {"form": "not_after", "boundary": limit})
    assert reasons(pub_1(claim, stated(RELEASED, value))) == [ASK]


@pytest.mark.parametrize("limit, value", [
    (until(at("2030-03-05T08:59:59Z")), exact(PUBLISHED_AT)), (until(PUBLISHED_AT, False), exact(PUBLISHED_AT)),
    (until(MARCH_4), on(PUBLICATION_DAY)), (until(MARCH_4), between(MARCH_4, PUBLICATION_DAY))],
    ids=["earlier", "exclusive", "day", "interval"])
def test_pub_1_refuses_a_claim_that_is_earlier_than_the_publication(limit, value):
    [item] = pub_1(stated(OPEN_FILE, {"form": "not_after", "boundary": limit}), stated(RELEASED, value))
    assert item[1:6] == (AT_PUBLICATION, "PUB-1", "error", TOO_EARLY, RELEASED["record_id"])


@pytest.mark.parametrize("value", [on(PUBLICATION_DAY), one_sided("not_before", MARCH_4)], ids=["that day", "not before"])
def test_pub_1_is_not_certain_about_a_publication_that_may_be_later(value):
    [item] = pub_1(stated(RELEASED, value))
    assert item[1:6] == (AT_PUBLICATION, "PUB-1", "indeterminate", MAYBE_TOO_EARLY, RELEASED["record_id"])


def test_pub_1_compares_no_time_with_the_publication_of_another_release():
    late = stated(RELEASED, on(day("2030-03-20"))) | {"subject": ref(RECORDS[OTHER_RELEASE])}
    assert reasons(pub_1(late)) == [UNPUBLISHED]


def test_pub_1_reports_every_problem():
    items = pub_1(on_basis(RELEASE_CHECK, "independently_checked") | about(RECORDS[CLAIM]),
                  stated(RELEASED, on(day("2030-03-20"))) | {"publication_channel": ELSEWHERE},
                  on_basis(FIELD_SEEN, "declared") | {"sources": WEBSITE})
    assert reasons(items) == [TOO_EARLY, CHANNEL, ABOUT_ANOTHER, NO_FIELD, UNVERIFIED_FIELD, UNVERIFIED]
    assert reasons(pub_1(RELEASED | {"publication_channel": ELSEWHERE, "statement": OPEN})) == [CHANNEL, UNPUBLISHED]


def test_pub_1_does_not_raise_when_nothing_that_is_cited_is_in_the_catalog():
    gone = [record["record_id"] for record in (RELEASED, RELEASE_CHECK, FIELD_SEEN)]
    assert reasons(pub_1(gone=gone)) == [NO_FIELD, UNVERIFIED, UNPUBLISHED]


CHECKED_AT = at("2030-03-20T10:00:00Z")


def checked_by_access(changes=(), claim=RELEASED):
    """A verification of the publication that rests on an observed access, by default to this file through this channel."""
    access = observed({"accessed_at": exact(CHECKED_AT)} | dict(changes))
    return access | {"record_id": "ftc:evidence-record:example.access-check"} | about(claim)


ACCESSES = pytest.mark.parametrize("changes, counts", [
    ({}, True), ({"access_result": "value_viewable"}, True), ({"access_result": "access_denied"}, False),
    ({"access_result": "stored_only"}, False), ({"access_result": "asserted_only"}, False),
    ({"observed_object": {"release": ref(RECORDS[OTHER_RELEASE])}}, False), ({"observed_object": EXTRACT}, False),
    ({"access_channel/channel_id": "another-channel"}, False)],
    ids=["retrieved", "viewable", "denied", "stored", "asserted", "other release", "system extract", "other channel"])


@ACCESSES
def test_pub_1_counts_a_check_by_access_only_when_it_got_this_release_through_this_channel(changes, counts):
    check = checked_by_access(changes)
    [item] = pub_1(backed_by(publication_verification=ref(check)), add=[check])
    assert item[3:6] == (("human_check", ASK, FIELD_SEEN["record_id"]) if counts
                         else ("not_established", UNVERIFIED, check["record_id"]))


def test_pub_1_does_not_raise_for_a_check_by_access_of_something_that_is_no_publication():
    check = checked_by_access()
    claim = backed_by(publication_verification=ref(check))
    assert reasons(pub_1(claim, observed_at_publication(), add=[check])) == [UNVERIFIED, UNPUBLISHED]
    assert reasons(pub_1(claim, add=[check], gone=[RELEASED["record_id"]])) == [UNVERIFIED, UNPUBLISHED]


def made_at(moment, check=RELEASE_CHECK):
    """A check that was made at this moment."""
    checked_at = check["verification"]["verified_at"] | {"value": exact(at(moment))}
    return check | {"verification": check["verification"] | {"verified_at": checked_at}}


@pytest.mark.parametrize("moment, value, expected", [
    ("2030-03-04T23:59:59Z", on(PUBLICATION_DAY), [UNVERIFIED]), ("2030-03-05T08:59:59Z", exact(PUBLISHED_AT), [UNVERIFIED]),
    ("2030-03-05T09:00:00Z", exact(PUBLISHED_AT), [ASK]), ("2030-03-05T08:00:00Z", on(PUBLICATION_DAY), [ASK]),
    ("2030-03-01T08:00:00Z", one_sided("not_after", PUBLICATION_DAY), [ASK]),
    ("2030-03-03T23:59:59Z", between(MARCH_4, PUBLICATION_DAY), [UNVERIFIED])],
    ids=["day before", "second before", "same second", "same day", "only not after", "before an interval"])
def test_pub_1_refuses_a_check_that_was_certainly_made_before_the_publication(moment, value, expected):
    claim = stated(OPEN_FILE, one_sided("not_after", PUBLICATION_DAY))
    assert reasons(pub_1(claim, stated(RELEASED, value), made_at(moment))) == expected


@pytest.mark.parametrize("accessed, value, expected", [
    (exact(at("2030-03-05T08:59:59Z")), exact(PUBLISHED_AT), UNVERIFIED), (exact(PUBLISHED_AT), exact(PUBLISHED_AT), ASK),
    (on(MARCH_4), on(PUBLICATION_DAY), UNVERIFIED), (on(PUBLICATION_DAY), on(PUBLICATION_DAY), ASK),
    (on(day("2030-03-04", UNKNOWN)), on(PUBLICATION_DAY), ASK),
    (on(MARCH_4), one_sided("not_after", PUBLICATION_DAY), ASK)],
    ids=["second before", "same second", "day before", "same day", "unknown zone", "only not after"])
def test_pub_1_refuses_a_check_whose_access_was_certainly_before_the_publication(accessed, value, expected):
    check = checked_by_access({"accessed_at": accessed})  # verified later in every case
    claim = backed_by(publication_verification=ref(check))
    assert reasons(pub_1(stated(claim, one_sided("not_after", PUBLICATION_DAY)), stated(RELEASED, value),
                         add=[check])) == [expected]


def test_pub_1_refuses_a_check_that_was_made_before_its_own_access():
    check = made_at("2030-03-10T08:00:00Z", checked_by_access())  # after the publication, but before the access
    assert reasons(pub_1(backed_by(publication_verification=ref(check)), add=[check])) == [UNVERIFIED]


@pytest.mark.parametrize("moment, value, expected", [
    ("2030-03-04T12:00:00Z", one_sided("not_before", MARCH_4, False), UNVERIFIED),
    ("2030-03-04T12:00:00Z", one_sided("not_before", MARCH_4), MAYBE_TOO_EARLY),
    ("2030-03-05T00:00:00Z", one_sided("not_before", MARCH_4, False), MAYBE_TOO_EARLY),
    ("2030-03-04T12:00:00Z", one_sided("not_before", SOMEWHERE, False), MAYBE_TOO_EARLY),
    ("2030-03-01T12:00:00Z", one_sided("not_before", SOMEWHERE, False), UNVERIFIED),
    ("2030-03-04T12:00:00Z", between(MARCH_4, PUBLICATION_DAY) | {"start": until(MARCH_4, False)}, UNVERIFIED),
    ("2030-03-04T12:00:00Z", between(MARCH_4, PUBLICATION_DAY), ASK)],
    ids=["exclusive", "inclusive", "next day", "unknown zone", "unknown zone, far", "exclusive interval", "inclusive interval"])
def test_pub_1_leaves_out_the_whole_unit_of_an_exclusive_start_of_the_publication(moment, value, expected):
    claim, publication = stated(OPEN_FILE, one_sided("not_after", PUBLICATION_DAY)), stated(RELEASED, value)
    by_access = checked_by_access({"accessed_at": exact(at(moment))})
    backed = claim | {"publication_support": backed_by(publication_verification=ref(by_access))["publication_support"]}
    for items in (pub_1(claim, publication, made_at(moment)), pub_1(backed, publication, add=[by_access])):
        assert (UNVERIFIED in reasons(items)) is (expected == UNVERIFIED) and expected in reasons(items)


def test_pub_1_compares_a_check_only_with_the_time_of_a_publication():
    assert reasons(pub_1(observed_at_publication(), made_at("2030-03-01T08:00:00Z"))) == [UNPUBLISHED]


OF_TWO_RELEASES = {"source_release": ref(RECORDS[OTHER_RELEASE])}


def test_pub_1_refuses_a_publication_claim_that_names_two_releases():
    [item] = pub_1(RELEASED | OF_TWO_RELEASES)
    assert item[1:6] == (AT_PUBLICATION, "PUB-1", "not_established", UNPUBLISHED, RELEASED["record_id"])
    assert reasons(pub_1(RELEASED | {"source_release": RELEASED["subject"]})) == [ASK]
    release = later_release()
    assert reasons(pub_1(RELEASED | {"source_release": ref(release)}, add=[release])) == [ASK]


def test_pub_1_judges_only_current_claims_that_rest_on_a_publication():
    assert found("PUB-1") == []
    wrong = OPEN_FILE | {"source_release": ref(RECORDS[OTHER_RELEASE])}
    assert places(pub_1(wrong, add=[heir(OPEN_FILE)])) == [("ftc:temporal-claim:example.heir", AT_PUBLICATION, "human_check")]


# PUB-1 for a definite negative. The score of the example is at 08:00Z and the decision at 09:00Z on 2030-03-10.

ASK_EARLIER = "whether an earlier publication existed needs a person"
NOT_CERTAINLY_AFTER = "it is not certain that the publication came after the decision and the score"
NO_PROOF = "unknown or late access does not show that the value was unavailable"
AFTER_BOTH, BETWEEN, BEFORE_BOTH = (exact(at(f"2030-03-10T{time}Z")) for time in ("09:00:01", "08:30:00", "07:59:59"))
AT_DECISION = exact(at("2030-03-10T09:00:00Z"))
LATE_PUBLICATION = stated(RELEASED, AFTER_BOTH)


def publications(*values):
    """A publication claim for each of these times."""
    return [stated(RELEASED, value) | {"record_id": f"ftc:temporal-claim:example.publication-{number}"}
            for number, value in enumerate(values)]


def for_others(record=RECORDS[CONTEXT]):
    """A context for another party, so that the claim of the example, which gives an earlier time, does not speak about it."""
    return record | {"accessing_party": elsewhere("accessing_party", "party_class")}


def negative(*claims, unlisted=(), check=None, decision=None, changed=(), add=(), **fields):
    """What PUB-1 says about a definite negative that lists these claims. One check has verified them and the unlisted ones."""
    assessment = refusal() | {"temporal_claims": [ref(claim) for claim in claims or [RECORDS[CLAIM]]]} | fields
    publications = [*claims, *unlisted]
    return found("PUB-1", assessment, decision or for_others(), *changed,
                 add=[*publications, check or RELEASE_CHECK | about(*publications), *add])


@pytest.mark.parametrize("value, outcome, reason", [
    (AFTER_BOTH, "human_check", ASK_EARLIER),
    (on(day("2030-03-11")), "human_check", ASK_EARLIER),
    (one_sided("not_before", at("2030-03-10T09:00:01Z")), "human_check", ASK_EARLIER),
    (between(day("2030-03-11"), day("2030-03-20")), "human_check", ASK_EARLIER),
    (AT_DECISION, "indeterminate", NOT_CERTAINLY_AFTER),
    (on(day(DECISION_DAY)), "indeterminate", NOT_CERTAINLY_AFTER),
    (on(day("2030-03-11", UNKNOWN)), "indeterminate", NOT_CERTAINLY_AFTER),
    (one_sided("not_before", at("2030-03-10T09:00:00Z")), "indeterminate", NOT_CERTAINLY_AFTER),
    (BETWEEN, "not_established", NO_PROOF),
    (BEFORE_BOTH, "not_established", NO_PROOF),
    (one_sided("not_before", MARCH_4), "not_established", NO_PROOF),
    (between(MARCH_4, day("2030-03-20")), "not_established", NO_PROOF),
    (one_sided("not_after", MARCH_4), "not_established", NO_PROOF),
    (one_sided("not_after", day("2030-03-20")), "not_established", NO_PROOF),
    (one_sided("not_after", day(DECISION_DAY)), "not_established", NO_PROOF)],
    ids=["after both", "next day", "not before a later time", "later interval", "at the decision", "decision day",
         "next day in an unknown zone", "not before the decision", "between", "before both", "not before an earlier time",
         "interval around both", "not after an earlier time", "not after a later time", "not after that day"])
def test_pub_1_judges_a_definite_negative_by_the_time_of_the_publication(value, outcome, reason):
    [item] = negative(*publications(value))
    assert item[:6] == (ASSESSMENT, AT_CLAIMS, "PUB-1", outcome, reason, "")


@pytest.mark.parametrize("values, reason", [
    ([AFTER_BOTH, BEFORE_BOTH], NO_PROOF), ([AFTER_BOTH, BETWEEN], NO_PROOF),
    ([AFTER_BOTH, one_sided("not_after", MARCH_4)], NO_PROOF), ([AT_DECISION, BEFORE_BOTH], NO_PROOF),
    ([AFTER_BOTH, AT_DECISION, BEFORE_BOTH], NO_PROOF),
    ([AFTER_BOTH, AT_DECISION], NOT_CERTAINLY_AFTER),
    ([AT_DECISION, one_sided("not_after", day("2030-03-20"))], NOT_CERTAINLY_AFTER),
    ([AFTER_BOTH, one_sided("not_after", day("2030-03-20"))], ASK_EARLIER),
    ([AFTER_BOTH, on(day("2030-03-20"))], ASK_EARLIER)],
    ids=["later and earlier", "later and between", "later and not after an earlier time", "uncertain and earlier", "all three",
         "later and uncertain", "uncertain and open", "later and open", "both later"])
def test_pub_1_never_lets_a_later_publication_hide_another(values, reason):
    for order in (values, values[::-1]):
        assert reasons(negative(*publications(*order))) == [reason]


@pytest.mark.parametrize("times, value, reason", [
    (decided(between(at("2030-03-10T09:00:00Z"), at("2030-03-10T12:00:00Z"))), AFTER_BOTH, NOT_CERTAINLY_AFTER),
    (decided(between(at("2030-03-10T09:00:00Z"), at("2030-03-10T12:00:00Z"))), on(day("2030-03-11")), ASK_EARLIER),
    (decided(one_sided("not_before", at("2030-03-10T09:00:00Z"))), on(day("2030-03-20")), NOT_CERTAINLY_AFTER),
    (decided(one_sided("not_after", at("2030-03-10T09:00:00Z"))), AFTER_BOTH, ASK_EARLIER),
    (decided(one_sided("not_after", at("2030-03-10T09:00:00Z"))), BETWEEN, NOT_CERTAINLY_AFTER),
    (UNSCORED, AFTER_BOTH, NOT_CERTAINLY_AFTER), (UNSCORED, BETWEEN, NO_PROOF),
    (edited(CONTEXT, decision_time=OPEN, completeness="incomplete"), AFTER_BOTH, NOT_CERTAINLY_AFTER),
    (edited(CONTEXT, decision_time=OPEN, score_time=OPEN, completeness="incomplete"), AFTER_BOTH, NOT_CERTAINLY_AFTER),
    (edited(CONTEXT, decision_time=OPEN, score_time=OPEN, completeness="incomplete"), one_sided("not_after", MARCH_4),
     NO_PROOF)],
    ids=["inside the decision", "after a decision interval", "open decision", "latest decision", "before the latest decision",
         "no score", "no score, before the decision", "no decision", "no times", "no times, not after"])
def test_pub_1_compares_the_publication_with_the_times_that_the_context_gives(times, value, reason):
    assert reasons(negative(*publications(value), decision=for_others(times))) == [reason]


OTHER_BYTES = later_release(sha256="cd" * 32)


@pytest.mark.parametrize("claim, others", [
    (RECORDS[CLAIM], {}),
    (LATE_PUBLICATION | {"statement": OPEN}, {}),
    (LATE_PUBLICATION | {"publication_channel": ELSEWHERE}, {}),
    (LATE_PUBLICATION | {"subject": ref(RECORDS[OTHER_RELEASE])}, {}),
    (LATE_PUBLICATION | {"subject": ref(OTHER_BYTES)}, {"add": [OTHER_BYTES]}),
    (LATE_PUBLICATION, {"add": [heir(LATE_PUBLICATION)]}),
    (LATE_PUBLICATION, {"decision": for_others(edited(CONTEXT, access_channel=OPEN, completeness="incomplete"))}),
    (LATE_PUBLICATION, {"decision_context": ref(RECORDS[CONTEXT], record_version=9)}),
    (LATE_PUBLICATION, {"subject": ref(RECORDS[FIELD], record_version=9)}),
    (LATE_PUBLICATION, {"subject": {"record_id": "ftc:derived-feature:sba-7a.term-years", "record_version": 1}}),
    (LATE_PUBLICATION, {"check": without(RELEASE_CHECK, "about_claims")}),
    (LATE_PUBLICATION, {"check": RELEASE_CHECK | about(RECORDS[CLAIM])}),
    (LATE_PUBLICATION, {"check": on_basis(RELEASE_CHECK, "independently_checked")}),
    (LATE_PUBLICATION, {"check": on_basis(RELEASE_CHECK, "repository_reproducible")}),
    (LATE_PUBLICATION, {"add": [without(heir(RELEASE_CHECK), "about_claims")]})],
    ids=["no publication", "no value", "channel", "release", "other bytes", "replaced", "open channel", "no context",
         "unknown field", "derived feature", "check names nothing", "check of another claim", "not verified", "reproducible",
         "replaced check"])
def test_pub_1_refuses_a_definite_negative_without_a_usable_publication(claim, others):
    [item] = negative(*([] if claim is RECORDS[CLAIM] else [claim]), **{"check": RELEASE_CHECK} | others)
    assert item[:6] == (ASSESSMENT, AT_CLAIMS, "PUB-1", "not_established", NO_PROOF, "")


@pytest.mark.parametrize("access", [denial(), observed({"access_result": "stored_only"}) | {"record_id": DENIAL}],
                         ids=["denied", "stored"])
def test_pub_1_does_not_take_a_denial_or_storage_for_unavailability(access):
    listed = naming(refusal(), access)
    assert reasons(found("PUB-1", listed, for_others(), add=[access])) == [NO_PROOF]


def test_pub_1_does_not_raise_for_a_listed_claim_that_is_not_in_the_catalog():
    listed = refusal() | {"temporal_claims": [ref(RELEASED), ref(LATE_PUBLICATION, record_version=2)]}
    assert reasons(found("PUB-1", listed, for_others())) == [NO_PROOF]


def test_pub_1_counts_a_publication_of_the_same_bytes_under_another_version():
    release = later_release()
    assert reasons(negative(LATE_PUBLICATION | {"subject": ref(release)}, add=[release])) == [ASK_EARLIER]


@pytest.mark.parametrize("value, reason", [
    (BEFORE_BOTH, NO_PROOF), (BETWEEN, NO_PROOF), (one_sided("not_after", MARCH_4), NO_PROOF),
    (AT_DECISION, NOT_CERTAINLY_AFTER), (AFTER_BOTH, ASK_EARLIER), (one_sided("not_after", day("2030-03-20")), ASK_EARLIER)],
    ids=["earlier", "between", "not after an earlier time", "uncertain", "later", "open"])
def test_pub_1_also_looks_at_publications_that_a_definite_negative_does_not_list(value, reason):
    listed, unlisted = publications(AFTER_BOTH, value)
    assert reasons(negative(listed, unlisted=[unlisted])) == [reason]


@pytest.mark.parametrize("value, reason", [(AFTER_BOTH, NO_PROOF), (AT_DECISION, NOT_CERTAINLY_AFTER)],
                         ids=["later", "uncertain"])
def test_pub_1_counts_a_later_publication_only_when_it_is_listed(value, reason):
    assert reasons(negative(unlisted=publications(value))) == [reason]


EARLY_PUBLICATION = publications(AFTER_BOTH, BEFORE_BOTH)[1]


@pytest.mark.parametrize("others", [
    {"unlisted": [EARLY_PUBLICATION | {"publication_channel": ELSEWHERE}]},
    {"unlisted": [EARLY_PUBLICATION | {"subject": ref(RECORDS[OTHER_RELEASE])}]},
    {"unlisted": [EARLY_PUBLICATION | OF_TWO_RELEASES]},
    {"unlisted": [EARLY_PUBLICATION | {"statement": OPEN}]},
    {"unlisted": [EARLY_PUBLICATION], "add": [heir(EARLY_PUBLICATION)]},
    {"add": [EARLY_PUBLICATION]},
    {"add": [EARLY_PUBLICATION, checked_by_access({"access_result": "access_denied"}, EARLY_PUBLICATION)]},
    {"add": [EARLY_PUBLICATION, made_at("2030-03-10T07:59:58Z", checked_by_access(claim=EARLY_PUBLICATION))]}],
    ids=["channel", "release", "two releases", "no value", "replaced", "not verified", "denied", "checked before"])
def test_pub_1_ignores_an_unlisted_publication_that_is_not_usable(others):
    assert reasons(negative(LATE_PUBLICATION, **others)) == [ASK_EARLIER]


@ACCESSES
def test_pub_1_counts_a_check_by_access_for_a_definite_negative_only_when_it_got_the_file(changes, counts):
    late = negative(LATE_PUBLICATION, check=checked_by_access(changes, LATE_PUBLICATION))
    assert reasons(late) == [ASK_EARLIER if counts else NO_PROOF]
    hidden = negative(LATE_PUBLICATION, add=[EARLY_PUBLICATION, checked_by_access(changes, EARLY_PUBLICATION)])
    assert reasons(hidden) == [NO_PROOF if counts else ASK_EARLIER]


@pytest.mark.parametrize("moment, value, reason", [
    ("2030-03-10T09:00:00Z", AFTER_BOTH, NO_PROOF), ("2030-03-10T09:00:01Z", AFTER_BOTH, ASK_EARLIER),
    ("2030-03-10T23:59:59Z", on(day("2030-03-11")), NO_PROOF), ("2030-03-11T08:00:00Z", on(day("2030-03-11")), ASK_EARLIER),
    ("2030-03-10T23:59:59Z", on(day("2030-03-11", UNKNOWN)), NOT_CERTAINLY_AFTER)],
    ids=["second before", "same second", "day before", "same day", "unknown zone"])
def test_pub_1_does_not_use_a_publication_that_was_checked_before_it_for_a_definite_negative(moment, value, reason):
    [publication] = publications(value)
    assert reasons(negative(publication, check=made_at(moment) | about(publication))) == [reason]


@pytest.mark.parametrize("accessed, reason", [("2030-03-10T09:00:00Z", NO_PROOF), ("2030-03-10T09:00:01Z", ASK_EARLIER)],
                         ids=["second before", "same second"])
def test_pub_1_does_not_use_a_publication_that_was_accessed_before_it_for_a_definite_negative(accessed, reason):
    check = checked_by_access({"accessed_at": exact(at(accessed))}, LATE_PUBLICATION)
    assert reasons(negative(LATE_PUBLICATION, check=check)) == [reason]


@pytest.mark.parametrize("inclusive, reason", [(True, ASK_EARLIER), (False, NO_PROOF)], ids=["inclusive", "exclusive"])
def test_pub_1_does_not_use_a_publication_whose_exclusive_start_is_after_its_check(inclusive, reason):
    [publication] = publications(one_sided("not_before", day("2030-03-11"), inclusive))
    assert reasons(negative(publication, check=made_at("2030-03-11T12:00:00Z") | about(publication))) == [reason]


# "Before 2030-03-10" is before the score at 08:00Z, and "before 09:00Z" is before the decision. With that unit neither is.
EXCLUSIVE_DAY = pytest.mark.parametrize("limit, inclusive, early", [
    (day("2030-03-10"), False, True), (day("2030-03-10"), True, False), (day("2030-03-11"), False, False),
    (at("2030-03-10T09:00:00Z"), False, True), (at("2030-03-10T09:00:00Z"), True, False),
    (day("2030-03-10", UNKNOWN), False, False), (day("2030-03-07", UNKNOWN), False, True)],
    ids=["exclusive", "inclusive", "next day", "exclusive moment", "inclusive moment", "unknown zone", "unknown zone, far"])


@EXCLUSIVE_DAY
def test_pub_1_leaves_out_the_whole_unit_of_an_exclusive_limit_of_an_earlier_publication(limit, inclusive, early):
    listed, other = publications(AFTER_BOTH, one_sided("not_after", limit, inclusive))
    assert reasons(negative(listed, unlisted=[other])) == [NO_PROOF if early else ASK_EARLIER]


@pytest.mark.parametrize("inclusive, reason", [(True, NOT_CERTAINLY_AFTER), (False, NO_PROOF)], ids=["inclusive", "exclusive"])
def test_pub_1_leaves_out_the_first_unit_of_an_exclusive_start_of_the_decision(inclusive, reason):
    start = one_sided("not_before", day("2030-03-12"), inclusive)
    noon = publications(exact(at("2030-03-12T12:00:00Z")))
    assert reasons(negative(*noon, decision=for_others(context(score=start, decision=start)))) == [reason]


def test_pub_1_still_takes_the_exclusive_start_of_a_publication_for_its_earliest_time():
    [publication] = publications(one_sided("not_before", day("2030-03-09"), False))
    assert reasons(negative(publication)) == [NO_PROOF]  # as before: this errs to the safe side


def test_pub_1_does_not_use_a_publication_claim_that_names_two_releases():
    assert reasons(negative(LATE_PUBLICATION | OF_TWO_RELEASES)) == [NO_PROOF]


FIELD_ELSEWHERE = edited(FIELD, record_version=2, supersedes=supersedes(RECORDS[FIELD]),
                         observed_in=[ref(RECORDS[OTHER_RELEASE])])  # version 1 was seen in the release of the example


OTHER_KNOWN = "an earlier time is known for another release"


@pytest.mark.parametrize("field, late, other", [(RECORDS[FIELD], RELEASE, OTHER_RELEASE),
                                                (FIELD_ELSEWHERE, OTHER_RELEASE, RELEASE)], ids=["first", "second"])
def test_pub_1_judges_a_definite_negative_only_by_the_releases_whose_publication_it_lists(field, late, other):
    def judge(*claims, **others):
        items = negative(*claims, subject=ref(field), add=[FIELD_ELSEWHERE], **others)
        assert {item[:3] for item in items} == {(ASSESSMENT, AT_CLAIMS, "PUB-1")}
        return [item[3:6] for item in items]
    of_other = {"subject": ref(RECORDS[other])}
    listed = LATE_PUBLICATION | {"subject": ref(RECORDS[late])}
    early, uncertain = (claim | of_other for claim in publications(BEFORE_BOTH, AT_DECISION))
    also_late = LATE_PUBLICATION | of_other | {"record_id": "ftc:temporal-claim:example.also-late"}
    asked, known = ("human_check", ASK_EARLIER, ""), ("human_check", OTHER_KNOWN, early["record_id"])
    assert judge(listed) == judge(listed, unlisted=[uncertain]) == [asked]
    assert judge(listed, unlisted=[early]) == [known, asked]
    assert judge(LATE_PUBLICATION | of_other) == [("not_established", NO_PROOF, "")]  # not in the assessed version of the field
    assert judge(listed, early) == judge(listed, also_late, unlisted=[early]) == [("not_established", NO_PROOF, "")]
    assert judge(listed, uncertain) == [("indeterminate", NOT_CERTAINLY_AFTER, "")]


def test_pub_1_does_not_let_another_release_replace_what_it_says_about_the_listed_one():
    early, uncertain = (claim | {"subject": ref(RECORDS[OTHER_RELEASE])} for claim in publications(BEFORE_BOTH, AT_DECISION))
    [same] = publications(AT_DECISION)
    same["record_id"] = "ftc:temporal-claim:example.same"
    items = negative(LATE_PUBLICATION, unlisted=[early, uncertain, same], add=[FIELD_ELSEWHERE])
    assert [item[3:6] for item in items] == [
        ("human_check", OTHER_KNOWN, early["record_id"]), ("indeterminate", NOT_CERTAINLY_AFTER, "")]


# PUB-1: a check of the publication that has an open conflict

def doubted(check, created=AFTER):
    """Evidence of the same scope that contradicts this check."""
    return checked("inconclusive", "example.doubt", **against(check)) | {"created_at": created, "consistency": "conflicting"}


def test_pub_1_does_not_use_a_later_publication_whose_only_check_has_an_open_conflict():
    check = RELEASE_CHECK | about(LATE_PUBLICATION)
    second = check | {"record_id": "ftc:evidence-record:example.second-check"}
    doubt = doubted(check)
    for created in (BEFORE, AFTER):
        assert reasons(negative(LATE_PUBLICATION, add=[doubted(check, created)])) == [NO_PROOF]
    assert reasons(negative(LATE_PUBLICATION, add=[doubt, second])) == [ASK_EARLIER]
    assert reasons(negative(LATE_PUBLICATION, add=[doubt, doubted(second) | {"record_id": "ftc:evidence-record:example.doubt-2"},
                                                   second])) == [NO_PROOF]
    assert reasons(negative(LATE_PUBLICATION, add=[doubt, successor(doubt, LATER) | {"consistency": "single_source"}])) == [
        ASK_EARLIER]


@pytest.mark.parametrize("value, reason", [(BEFORE_BOTH, NO_PROOF), (AT_DECISION, NOT_CERTAINLY_AFTER)],
                         ids=["early", "uncertain"])
def test_pub_1_still_counts_another_publication_whose_check_has_an_open_conflict(value, reason):
    listed, other = publications(AFTER_BOTH, value)
    check = RELEASE_CHECK | about(other) | {"record_id": "ftc:evidence-record:example.second-check"}
    assert reasons(negative(listed, add=[other, check, doubted(check)])) == [reason]


# PUB-1: a claim that gives an earlier time. The one of the example does so for the field, party and channel of its context.

EARLIER_CLAIM = "another claim gives an earlier time"


SEEN_LATE = observed({"accessed_at": exact(at("2030-03-20T09:00:00Z"))})


def contested(*changed, decision=RECORDS[CONTEXT], add=(), access=SEEN_LATE, **fields):
    """What PUB-1 says about a definite negative with a later publication, in the context of the example itself.

    The access of the example shows an earlier time on its own, so it is a later one in the tests about claims.
    """
    return negative(LATE_PUBLICATION, decision=decision, changed=[access, *changed], add=add, **fields)


@pytest.mark.parametrize("claim", [RECORDS[CLAIM], claimed(at("2030-03-10T08:30:00Z")), claimed(day("2030-03-09"))],
                         ids=["before both", "before the decision", "day before"])
def test_pub_1_refuses_a_definite_negative_when_another_claim_gives_an_earlier_time(claim):
    [item] = contested(claim)
    assert item[:6] == (ASSESSMENT, AT_CLAIMS, "PUB-1", "not_established", EARLIER_CLAIM, CLAIM)


@EXCLUSIVE_DAY
def test_pub_1_leaves_out_the_whole_unit_of_an_exclusive_limit_of_an_earlier_claim(limit, inclusive, early):
    assert reasons(contested(claimed(limit, inclusive))) == [EARLIER_CLAIM if early else ASK_EARLIER]


def test_pub_1_names_every_claim_that_gives_an_earlier_time_whatever_its_basis():
    items = [item for item in contested(add=[OPEN_FILE, other_claim(MARCH_4)]) if item.record == ASSESSMENT]
    assert [(item.reason, item.related) for item in items] == [
        (EARLIER_CLAIM, name) for name in sorted([CLAIM, OPEN_FILE["record_id"], "ftc:temporal-claim:example.other"])]


def test_pub_1_finds_an_earlier_time_of_a_computed_value():
    computed = computed_claim("example.computed", CLAIM)
    computed["statement"]["value"] = exact(at("2030-03-10T07:00:00Z"))
    [item] = contested(add=[computed], subject=computed["subject"])
    assert item[4:6] == (EARLIER_CLAIM, computed["record_id"])


@pytest.mark.parametrize("claim", [
    claimed(at("2030-03-10T09:00:00Z")), claimed(day(DECISION_DAY)), claimed(day("2030-03-09", UNKNOWN)),
    claimed(day("2030-03-20")), unstated(), edited(CLAIM, subject=ref(RECORDS[OTHER_FIELD])),
    with_access(RECORDS[CLAIM], "accessing_party", elsewhere("accessing_party", "party_class")),
    with_access(RECORDS[CLAIM], "access_channel", elsewhere("access_channel", "channel_id"))],
    ids=["at the decision", "decision day", "unknown zone", "later", "no value", "field", "party", "channel"])
def test_pub_1_does_not_count_a_claim_that_gives_no_earlier_time_for_this_access(claim):
    assert reasons(contested(claim)) == [ASK_EARLIER]


def test_pub_1_does_not_count_a_replaced_claim_that_gave_an_earlier_time():
    later = heir(RECORDS[CLAIM]) | {"statement": claimed(day("2030-03-20"))["statement"]}
    assert reasons(contested(add=[later])) == [ASK_EARLIER]


def test_pub_1_asks_a_person_about_a_claim_that_gives_an_earlier_time_for_another_release():
    items = contested(edited(CLAIM, source_release=ref(RECORDS[OTHER_RELEASE])))
    assert [item[3:6] for item in items] == [("human_check", OTHER_KNOWN, CLAIM), ("human_check", ASK_EARLIER, "")]


def test_pub_1_counts_a_claim_that_names_no_release_or_the_same_bytes():
    release = later_release()
    assert reasons(contested(without(edited(CLAIM), "source_release"))) == [EARLIER_CLAIM]
    assert reasons(contested(edited(CLAIM, source_release=ref(release)), add=[release])) == [EARLIER_CLAIM]


def test_pub_1_compares_every_release_when_a_definite_negative_lists_no_publication():
    of_other = edited(CLAIM, source_release=ref(RECORDS[OTHER_RELEASE]))
    assert reasons(found("PUB-1", refusal(), SEEN_LATE, of_other)) == [EARLIER_CLAIM]


# PUB-1: an access that shows an earlier time, whether a claim cites it or not

EARLIER_ACCESS = "an access shows an earlier time"
NO_CLAIM = claimed(day("2030-03-20"))  # the claim of the example gives no earlier time


@pytest.mark.parametrize("changes", [
    {}, {"access_result": "value_viewable"}, {"party_coverage/extent": "part_of_class"},
    {"accessed_at": exact(at("2030-03-10T08:59:59Z"))}, {"accessed_at": on(day("2030-03-09"))}, {"observed_object": EXTRACT}],
    ids=["before both", "viewable", "part of the party", "before the decision", "day before", "system extract"])
def test_pub_1_refuses_a_definite_negative_when_an_access_shows_an_earlier_time(changes):
    [item] = contested(NO_CLAIM, access=observed(changes))
    assert item[:6] == (ASSESSMENT, AT_CLAIMS, "PUB-1", "not_established", EARLIER_ACCESS, ACCESS)


@pytest.mark.parametrize("access", [
    observed({"access_result": "access_denied"}), observed({"access_result": "stored_only"}),
    edited(ACCESS, basis="independently_checked"), reproducible(LOG, coverage="partial"),
    observed({"accessed_at": exact(at("2030-03-10T09:00:00Z"))}), observed({"accessed_at": on(day(DECISION_DAY))}),
    observed({"accessed_at": on(day("2030-03-09", UNKNOWN))}), OTHER_PARTY, OTHER_CHANNEL,
    observed({"source_field/record_id": OTHER_FIELD})],
    ids=["denied", "stored", "not verified", "partial", "at the decision", "decision day", "unknown zone", "party", "channel",
         "field"])
def test_pub_1_does_not_count_an_access_that_does_not_show_an_earlier_time(access):
    assert reasons(contested(NO_CLAIM, access=access)) == [ASK_EARLIER]


def test_pub_1_does_not_count_an_access_that_was_replaced_or_when_the_context_leaves_the_party_open():
    assert reasons(contested(NO_CLAIM, access=RECORDS[ACCESS], add=[heir(SEEN_LATE)])) == [ASK_EARLIER]
    open_party = edited(CONTEXT, {"/accessing_party": OPEN}, completeness="incomplete")
    assert reasons(contested(NO_CLAIM, access=RECORDS[ACCESS], decision=open_party)) == [ASK_EARLIER]


def test_pub_1_asks_a_person_about_an_access_to_another_release():
    items = contested(NO_CLAIM, access=observed({"observed_object/release/record_id": OTHER_RELEASE}))
    assert [item[3:6] for item in items] == [("human_check", OTHER_KNOWN, ACCESS), ("human_check", ASK_EARLIER, "")]


def test_pub_1_names_an_earlier_claim_and_an_earlier_access():
    items = contested(access=RECORDS[ACCESS])
    assert [(item.reason, item.related) for item in items] == [(EARLIER_ACCESS, ACCESS), (EARLIER_CLAIM, CLAIM)]


@pytest.mark.parametrize("field, reason", [("accessing_party", ASK_EARLIER), ("access_channel", NO_PROOF)])
def test_pub_1_compares_no_claim_with_a_context_that_leaves_party_or_channel_open(field, reason):
    assert reasons(contested(decision=edited(CONTEXT, {f"/{field}": OPEN}, completeness="incomplete"))) == [reason]


def test_pub_1_compares_no_claim_when_the_context_or_its_times_are_missing():
    untimed = edited(CONTEXT, decision_time=OPEN, score_time=OPEN, completeness="incomplete")
    assert reasons(contested(decision=untimed)) == [NOT_CERTAINLY_AFTER]
    assert reasons(contested(decision_context=ref(RECORDS[CONTEXT], record_version=9))) == [NO_PROOF]


@pytest.mark.parametrize("outcome", OPEN_OUTCOMES)
def test_pub_1_does_not_judge_an_open_or_replaced_result(outcome):
    assert found("PUB-1", result(outcome)) == []
    settled = result(outcome) | {"record_id": "ftc:assessment:example.heir", "supersedes": supersedes(refusal(), "correction")}
    assert found("PUB-1", refusal(), add=[settled]) == []


# DER-2. In the fixture the utilization is computed from the balance (there by 14:05Z on 2030-03-04) and, if there is one, the
# limit (10:00Z on 2030-03-05). High utilization is computed from the utilization. The standardized balance needs a learned step
# that was ready at 08:00Z on 2030-03-06.

LIMIT_FIELD, LIMIT_KNOWN = PHASE_2B["ftc:source-field:example.limit"], PHASE_2B["ftc:temporal-claim:example.limit.available"]
UTILIZATION, UTILIZATION_KNOWN = (PHASE_2B[f"ftc:{name}"] for name in (
    "derived-feature:example.utilization", "temporal-claim:example.utilization.available"))
HIGH_KNOWN = PHASE_2B["ftc:temporal-claim:example.high-utilization.available"]
SCALER = PHASE_2B["ftc:learned-transformation:example.balance-scaler"]
SCALED_KNOWN = PHASE_2B["ftc:temporal-claim:example.balance-standardized.available"]
AT_INPUTS = "$.input_claims"
ONLY_LATEST = "only a latest time can be derived"
NO_RELEASE = "the claim names no release"
NO_INPUT_TIME = "the time of an input is unknown"
FALLBACK = "the fallback text does not show that the input was not needed"
OTHER_ACCESS = "an input was available to another party or channel"
INPUT_RELEASE = "the input claim is about another release"
ASK_RELEASE = "whether this release belongs to the feature needs a person"
BEFORE_INPUT = "the feature is said to be available before its input"
MAYBE_BEFORE_INPUT = "it is not certain that the feature follows its inputs"
NO_INPUT = "this is not an input of the feature"
NOT_READY = "it is not known when the learned step was ready"
BEFORE_STEP = "the feature is said to be available before its learned step"
GONE = {"record_id": "ftc:temporal-claim:example.gone", "record_version": 1}


def der_2(*changed, about=None, add=(), gone=()):
    """What DER-2 says about the fixture of this phase, or about one claim of it."""
    items = with_fixture("DER-2", *changed, add=add, gone=gone)
    return [item for item in items if about in (None, item.record)]


def says(items, *expected):
    """Compare findings about the utilization with an outcome, a reason and a related id for each."""
    assert [item[:3] for item in items] == [(UTILIZATION_KNOWN["record_id"], AT_INPUTS, "DER-2")] * len(expected)
    assert [item[3:6] for item in items] == list(expected)


def computed_from(*claims, record=UTILIZATION_KNOWN):
    """The claim about the utilization, or another one, that rests on these claims or references."""
    return record | {"input_claims": [ref(claim) for claim in claims]}


def another(claim, **fields):
    return claim | {"record_id": "ftc:temporal-claim:example.another"} | fields


def seen_value(field):
    """A claim about the time to which the values of this field belong, which is no time of availability."""
    return observation_time() | {"record_id": "ftc:temporal-claim:example.another", "subject": ref(field)}


def test_der_2_accepts_the_fixture():
    assert der_2() == []


@pytest.mark.parametrize("value", [
    exact(at("2030-03-06T00:00:00Z")), exact(at("2030-03-01T00:00:00Z")), on(MARCH_4), between(MARCH_4, day("2030-03-20")),
    one_sided("not_before", day("2030-03-20"))], ids=["exact", "too early", "day", "interval", "not before"])
def test_der_2_derives_only_a_latest_time(value):
    says(der_2(stated(UTILIZATION_KNOWN, value), about=UTILIZATION_KNOWN["record_id"]), ("not_established", ONLY_LATEST, ""))


def test_der_2_refuses_a_claim_without_a_release():
    items = der_2(without(UTILIZATION_KNOWN, "source_release"), about=UTILIZATION_KNOWN["record_id"])
    says(items, ("not_established", NO_RELEASE, ""))


@pytest.mark.parametrize("name", [UTILIZATION["record_id"], UTILIZATION["derivation"]["record_id"]],
                         ids=["feature", "derivation"])
def test_der_2_refuses_a_feature_whose_inputs_are_not_in_the_catalog(name):
    says(der_2(gone=[name]), ("not_established", NO_INPUT_TIME, name))


def test_der_2_still_reports_the_claim_itself_when_its_inputs_are_not_in_the_catalog():
    claim = without(stated(UTILIZATION_KNOWN, on(MARCH_4)), "source_release")
    items = der_2(claim, about=claim["record_id"], gone=[UTILIZATION["record_id"]])
    assert reasons(items) == [ONLY_LATEST, NO_RELEASE, NO_INPUT_TIME]


INPUTS = pytest.mark.parametrize("field, known, other, reason", [
    (RECORDS[FIELD], RECORDS[CLAIM], LIMIT_KNOWN, NO_INPUT_TIME), (LIMIT_FIELD, LIMIT_KNOWN, RECORDS[CLAIM], FALLBACK)],
    ids=["required", "optional"])


@INPUTS
def test_der_2_refuses_an_input_without_a_time(field, known, other, reason):
    expected = "not_established", reason, field["record_id"]
    says(der_2(computed_from(other)), expected)
    says(der_2(computed_from(other, GONE)), expected)
    observed_value = seen_value(field)
    says(der_2(computed_from(other, observed_value), add=[observed_value]), expected)
    unknown = unstated() | {"record_id": known["record_id"], "subject": ref(field)}
    says(der_2(unknown, about=UTILIZATION_KNOWN["record_id"]), expected)


@INPUTS
def test_der_2_asks_every_claim_about_an_input_for_a_time(field, known, other, reason):
    expected = "not_established", reason, field["record_id"]
    for claim in (another(unstated(), subject=ref(field)), seen_value(field)):
        for order in ([known, claim, other], [other, claim, known]):
            says(der_2(computed_from(*order), add=[claim]), expected)


@INPUTS
@pytest.mark.parametrize("relation", ["correction", "replacement"])
def test_der_2_takes_no_time_from_a_claim_that_has_been_replaced(field, known, other, reason, relation):
    expected = "not_established", reason, field["record_id"]
    late, newer = stated(known, one_sided("not_after", day("2030-03-20"))), heir(known, relation)
    for claims in ([late, other], [late, newer, other]):  # and nothing is said about the late time
        says(der_2(late, computed_from(*claims), about=UTILIZATION_KNOWN["record_id"], add=[newer]), expected)
    assert der_2(late, computed_from(newer, other), about=UTILIZATION_KNOWN["record_id"], add=[newer]) == []


def test_der_2_reports_every_input_without_a_time():
    says(der_2(computed_from(GONE)), ("not_established", FALLBACK, LIMIT_FIELD["record_id"]),
         ("not_established", NO_INPUT_TIME, FIELD))


def test_der_2_refuses_a_further_claim_that_is_not_in_the_catalog():
    says(der_2(computed_from(RECORDS[CLAIM], LIMIT_KNOWN, GONE)), ("not_established", NO_INPUT_TIME, GONE["record_id"]))


def test_der_2_accepts_several_claims_about_one_input():
    assert der_2(computed_from(RECORDS[CLAIM], OPEN_FILE, LIMIT_KNOWN)) == []


def test_der_2_accepts_a_claim_about_another_version_of_an_input():
    field = edited(FIELD, record_version=2, supersedes=supersedes(RECORDS[FIELD]))
    assert der_2(edited(CLAIM, subject=ref(field)), add=[field]) == []


@pytest.mark.parametrize("claim", [
    another(RECORDS[CLAIM], subject=ref(RECORDS[OTHER_FIELD])), HIGH_KNOWN, UTILIZATION_KNOWN, RELEASED,
    another(unstated(), subject=ref(RECORDS[OTHER_FIELD])), another(unstated(), subject=ref(SCALER))],
    ids=["other field", "other feature", "itself", "publication", "no value", "learned step"])
def test_der_2_refuses_a_claim_about_something_that_is_no_input(claim):
    added = [] if claim["record_id"] in PHASE_2B else [claim]
    items = der_2(computed_from(RECORDS[CLAIM], LIMIT_KNOWN, claim), about=UTILIZATION_KNOWN["record_id"], add=added)
    says(items, ("error", NO_INPUT, claim["record_id"]))


def test_der_2_does_not_take_the_input_of_an_input_for_an_input():
    items = der_2(computed_from(RECORDS[CLAIM], record=HIGH_KNOWN))
    assert [item[:1] + item[3:6] for item in items] == [
        (HIGH_KNOWN["record_id"], "error", NO_INPUT, CLAIM),
        (HIGH_KNOWN["record_id"], "not_established", NO_INPUT_TIME, UTILIZATION["record_id"])]


def test_der_2_passes_on_that_the_time_of_a_real_field_is_unknown():
    unknown = RECORDS["ftc:temporal-claim:sba-7a.firstdisbursementdate.availability"]
    window_end = RECORDS["ftc:derived-feature:sba-7a.window-end"]
    claim = computed_claim("example.window-end", unknown["record_id"]) | {
        "subject": ref(window_end), "source_release": unknown["source_release"]}
    [item] = found("DER-2", add=[claim])
    assert item[:5] == (claim["record_id"], AT_INPUTS, "DER-2", "not_established", NO_INPUT_TIME)
    assert item.related == "ftc:source-field:sba-7a.firstdisbursementdate"


# DER-2: party, channel and release

ELSEWHERE_IN = {"accessing_party": elsewhere("accessing_party", "party_class"),
                "access_channel": elsewhere("access_channel", "channel_id")}


@pytest.mark.parametrize("fields", [["accessing_party"], ["access_channel"], ["accessing_party", "access_channel"]],
                         ids=["party", "channel", "both"])
@pytest.mark.parametrize("claim", [RECORDS[CLAIM], LIMIT_KNOWN], ids=["required", "optional"])
def test_der_2_refuses_an_input_for_another_party_or_channel(fields, claim):
    for field in fields:
        claim = with_access(claim, field, ELSEWHERE_IN[field])
    items = der_2(claim, about=UTILIZATION_KNOWN["record_id"])
    says(items, ("not_established", OTHER_ACCESS, claim["record_id"]))


def test_der_2_asks_every_claim_about_an_input_for_the_same_party():
    other = another(with_access(RECORDS[CLAIM], "accessing_party", ELSEWHERE_IN["accessing_party"]))
    says(der_2(computed_from(RECORDS[CLAIM], other, LIMIT_KNOWN), add=[other]),
         ("not_established", OTHER_ACCESS, other["record_id"]))


OF_OTHER_RELEASE = {"source_release": ref(RECORDS[OTHER_RELEASE])}


@pytest.mark.parametrize("claim", [LIMIT_KNOWN | OF_OTHER_RELEASE, without(LIMIT_KNOWN, "source_release")],
                         ids=["other release", "no release"])
def test_der_2_refuses_an_input_claim_about_another_release_than_the_one_that_holds_the_field(claim):
    says(der_2(claim), ("not_established", INPUT_RELEASE, claim["record_id"]))


@pytest.mark.parametrize("fields, refused", [({}, False), ({"sha256": "cd" * 32}, True)], ids=["same", "other"])
def test_der_2_compares_two_versions_of_a_release_by_their_bytes(fields, refused):
    release = later_release(**fields)
    claim = LIMIT_KNOWN | {"source_release": ref(release)}
    says(der_2(claim, add=[release]), *[("not_established", INPUT_RELEASE, claim["record_id"])] * refused)


@pytest.mark.parametrize("claim", [LIMIT_KNOWN, LIMIT_KNOWN | OF_OTHER_RELEASE, without(LIMIT_KNOWN, "source_release")],
                         ids=["this release", "other release", "no release"])
def test_der_2_asks_a_person_about_a_field_that_was_not_seen_in_the_release(claim):
    field = LIMIT_FIELD | {"observed_in": [ref(RECORDS[OTHER_RELEASE])]}
    says(der_2(claim, field), ("human_check", ASK_RELEASE, claim["record_id"]))
    says(der_2(claim, gone=[field["record_id"]]), ("human_check", ASK_RELEASE, claim["record_id"]))


def test_der_2_knows_the_releases_of_every_version_of_a_field():
    first = LIMIT_FIELD | {"observed_in": [ref(RECORDS[OTHER_RELEASE])]}
    second = LIMIT_FIELD | {"record_version": 2, "supersedes": supersedes(first)}
    assert der_2(first, add=[second]) == []
    says(der_2(first, LIMIT_KNOWN | OF_OTHER_RELEASE, add=[second]),
         ("not_established", INPUT_RELEASE, LIMIT_KNOWN["record_id"]))


@pytest.mark.parametrize("claim", [UTILIZATION_KNOWN | OF_OTHER_RELEASE, without(UTILIZATION_KNOWN, "source_release")],
                         ids=["other release", "no release"])
def test_der_2_asks_a_person_about_an_input_feature_of_another_release(claim):
    [item] = der_2(claim, about=HIGH_KNOWN["record_id"])
    assert item[1:6] == (AT_INPUTS, "DER-2", "human_check", ASK_RELEASE, claim["record_id"])


# DER-2: time

INPUT_AT, INPUT_DAY = at("2030-03-05T10:00:00Z"), day("2030-03-05")


@pytest.mark.parametrize("limit, value", [
    (until(INPUT_AT), one_sided("not_after", INPUT_AT)), (until(INPUT_AT, False), one_sided("not_after", INPUT_AT, False)),
    (until(INPUT_DAY), one_sided("not_after", INPUT_AT)), (until(INPUT_DAY), one_sided("not_after", INPUT_DAY)),
    (until(INPUT_DAY), one_sided("not_after", day("2030-03-06"), False))],
    ids=["same moment", "both exclusive", "that day", "same day", "exclusive next day"])
def test_der_2_accepts_a_limit_that_reaches_every_input(limit, value):
    claim = stated(UTILIZATION_KNOWN, {"form": "not_after", "boundary": limit})
    assert der_2(claim, stated(LIMIT_KNOWN, value), about=claim["record_id"]) == []


@pytest.mark.parametrize("limit, value", [
    (until(at("2030-03-05T09:59:59Z")), one_sided("not_after", INPUT_AT)),
    (until(INPUT_AT, False), one_sided("not_after", INPUT_AT)), (until(INPUT_DAY, False), one_sided("not_after", INPUT_AT)),
    (until(INPUT_AT), one_sided("not_after", INPUT_DAY)), (until(INPUT_DAY), one_sided("not_after", day("2030-03-06")))],
    ids=["second", "exclusive", "exclusive day", "end of that day", "next day"])
def test_der_2_refuses_a_feature_before_one_of_its_inputs(limit, value):
    claim = stated(UTILIZATION_KNOWN, {"form": "not_after", "boundary": limit})
    says(der_2(claim, stated(LIMIT_KNOWN, value), about=claim["record_id"]), ("error", BEFORE_INPUT, LIMIT_KNOWN["record_id"]))


@pytest.mark.parametrize("limit", [day("2030-03-09", UNKNOWN), day("2030-03-07", UNKNOWN), day("2030-03-05", NO_SUCH_ZONE)],
                         ids=["same day", "near day", "no such zone"])
def test_der_2_is_not_certain_about_a_limit_whose_zone_is_not_known(limit):
    claim = stated(UTILIZATION_KNOWN, one_sided("not_after", day("2030-03-09")))
    items = der_2(claim, stated(LIMIT_KNOWN, one_sided("not_after", limit)), about=claim["record_id"])
    says(items, ("indeterminate", MAYBE_BEFORE_INPUT, LIMIT_KNOWN["record_id"]))


def test_der_2_compares_every_claim_about_an_input():
    late = another(stated(RECORDS[CLAIM], one_sided("not_after", day("2030-03-20"))))
    for claims in ([RECORDS[CLAIM], late, LIMIT_KNOWN], [late, LIMIT_KNOWN, RECORDS[CLAIM]]):
        says(der_2(computed_from(*claims), add=[late]), ("error", BEFORE_INPUT, late["record_id"]))


@pytest.mark.parametrize("value, expected", [
    (exact(INPUT_AT), []), (exact(at("2030-03-05T10:00:01Z")), [("error", BEFORE_INPUT)]),
    (on(INPUT_DAY), [("indeterminate", MAYBE_BEFORE_INPUT)]),
    (one_sided("not_before", MARCH_4), [("indeterminate", MAYBE_BEFORE_INPUT)])], ids=["same", "later", "that day", "open"])
def test_der_2_compares_every_form_of_the_time_of_an_input_feature(value, expected):
    items = der_2(stated(UTILIZATION_KNOWN, value), about=HIGH_KNOWN["record_id"])
    assert [item[3:6] for item in items] == [(*problem, UTILIZATION_KNOWN["record_id"]) for problem in expected]


def test_der_2_judges_an_input_feature_through_its_own_claim():
    says(der_2(stated(LIMIT_KNOWN, one_sided("not_after", day("2030-03-20")))),
         ("error", BEFORE_INPUT, LIMIT_KNOWN["record_id"]))  # and nothing about the feature that is built on it


def test_der_2_reports_every_problem_of_an_input():
    late = with_access(stated(LIMIT_KNOWN, one_sided("not_after", day("2030-03-20"))), "access_channel",
                       ELSEWHERE_IN["access_channel"]) | OF_OTHER_RELEASE
    says(der_2(late), *((outcome, reason, late["record_id"]) for outcome, reason in [
        ("error", BEFORE_INPUT), ("not_established", OTHER_ACCESS), ("not_established", INPUT_RELEASE)]))


# DER-2 and DA-2: versions of a feature

UTILIZATION_RULE = PHASE_2B[UTILIZATION["derivation"]["record_id"]]
HIGH_RULE = PHASE_2B["ftc:derivation:example.high-utilization"]
NEWER_RULE = UTILIZATION_RULE | {"record_version": 2, "supersedes": supersedes(UTILIZATION_RULE)}
OTHER_RULE = UTILIZATION_RULE | {"record_id": "ftc:derivation:example.other",
                                 "inputs": [{"input": HIGH_KNOWN["subject"], "requirement": "required"}]}


def second_version(rule):
    """Version 2 of the utilization, computed by this derivation."""
    return UTILIZATION | {"record_version": 2, "supersedes": supersedes(UTILIZATION), "derivation": ref(rule)}


ABOUT_VERSION_2 = UTILIZATION_KNOWN | {"subject": ref(second_version(UTILIZATION_RULE))}
VERSIONS = pytest.mark.parametrize("claim, add, gone, same", [
    (ABOUT_VERSION_2, [second_version(UTILIZATION_RULE)], [], True),
    (ABOUT_VERSION_2, [second_version(NEWER_RULE), NEWER_RULE], [], False),
    (ABOUT_VERSION_2, [second_version(OTHER_RULE), OTHER_RULE], [], False),
    (ABOUT_VERSION_2, [], [], False),
    (ABOUT_VERSION_2, [second_version(UTILIZATION_RULE)], [UTILIZATION["record_id"]], False),
    (UTILIZATION_KNOWN, [], [UTILIZATION["record_id"]], True)],
    ids=["same derivation", "its next version", "other derivation", "unknown claimed version", "unknown named version",
         "same unknown version"])


@VERSIONS
def test_der_2_takes_no_time_from_a_claim_about_a_version_that_is_computed_differently(claim, add, gone, same):
    late = stated(claim, one_sided("not_after", day("2030-03-20")))  # its time is only compared when it counts
    for requirement, reason in (("required", NO_INPUT_TIME), ("optional_with_fallback", FALLBACK)):
        rule = HIGH_RULE | {"inputs": [{"input": ref(UTILIZATION), "requirement": requirement}
                                       | ({} if requirement == "required" else {"fallback": "Invented fallback."})]}
        [item] = der_2(late, rule, about=HIGH_KNOWN["record_id"], add=add, gone=gone)
        assert item[3:6] == (("error", BEFORE_INPUT, claim["record_id"]) if same else
                             ("not_established", reason, UTILIZATION["record_id"]))


@VERSIONS
def test_da_2_refuses_a_claim_about_a_version_that_is_computed_differently(claim, add, gone, same):
    assessment = resting_on(INSTANTS, claim) | {"subject": ref(UTILIZATION)}
    items = with_fixture("DA-2", assessment, claim, add=add, gone=gone)
    assert [item[:6] for item in items] == ([] if same else [
        (ASSESSMENT, AT_CLAIM, "DA-2", "not_established", "the claim is about another field", claim["record_id"])])


# DER-2: claims that rest on themselves. Version 2 of the utilization is computed from what is computed from version 1.

def test_der_2_takes_no_time_from_the_claim_itself():
    rule = OTHER_RULE | {"inputs": [{"input": ref(UTILIZATION), "requirement": "optional_with_fallback",
                                     "fallback": "Invented fallback."}]}
    version = second_version(rule)
    claim = another(UTILIZATION_KNOWN, subject=ref(version))
    claim = computed_from(claim, record=claim)
    assert [item[3:6] for item in der_2(add=[rule, version, claim])] == [
        ("not_established", FALLBACK, UTILIZATION["record_id"]), ("not_established", NO_INPUT_TIME, claim["record_id"])]


def test_der_2_takes_no_time_from_a_claim_that_leads_back():
    version, late = second_version(OTHER_RULE), one_sided("not_after", day("2030-03-20"))
    first = another(UTILIZATION_KNOWN, subject=ref(version), input_claims=[ref(HIGH_KNOWN)])
    second = computed_from(first, record=stated(HIGH_KNOWN, late))  # the first claim is not compared with this time
    leading_in = stated(first, late) | {"record_id": "ftc:temporal-claim:example.leading-in"}
    items = der_2(second, add=[OTHER_RULE, version, first, leading_in])
    assert [item[:1] + item[3:6] for item in items] == [
        (first["record_id"], "not_established", NO_INPUT_TIME, second["record_id"]),
        (second["record_id"], "not_established", NO_INPUT_TIME, UTILIZATION["record_id"]),  # for the other version
        (second["record_id"], "not_established", NO_INPUT_TIME, first["record_id"])]


# DER-2: corrected features, derivations and learned steps

@pytest.mark.parametrize("relation, expected", [("correction", True), ("replacement", False)])
@pytest.mark.parametrize("record", [UTILIZATION, UTILIZATION_RULE], ids=["feature", "derivation"])
def test_der_2_does_not_judge_the_inputs_of_what_has_been_corrected(record, relation, expected):
    late = stated(LIMIT_KNOWN, one_sided("not_after", day("2030-03-20")))
    says(der_2(late, add=[heir(record, relation)]), ("not_established", NO_INPUT_TIME, record["record_id"]) if expected else
         ("error", BEFORE_INPUT, LIMIT_KNOWN["record_id"]))


@pytest.mark.parametrize("relation, expected", [
    ("correction", ("not_established", NOT_READY)), ("replacement", ("error", BEFORE_STEP))])
def test_der_2_does_not_use_the_time_of_a_learned_step_that_has_been_corrected(relation, expected):
    [item] = der_2(ready(on(day("2030-03-07"))), add=[heir(SCALER, relation)])
    assert item[:1] + item[3:6] == (SCALED_KNOWN["record_id"], *expected, SCALER["record_id"])


# DER-2: learned steps

def ready(value):
    return SCALER | {"parameters_ready": SCALER["parameters_ready"] | {"value": value}}


@pytest.mark.parametrize("changed, gone", [
    ([SCALER | {"parameters_ready": OPEN}], []), ([], [SCALER["record_id"]]),
    ([SCALER | {"parameters_ready": SCALER["parameters_ready"] | {"source": ASSUMED}}], [])],
    ids=["no value", "missing", "assumed"])
@pytest.mark.parametrize("value, others", [(SCALED_KNOWN["statement"]["value"], []), (on(MARCH_4), [ONLY_LATEST])],
                         ids=["latest time", "other form"])
def test_der_2_refuses_a_learned_step_that_was_ready_at_an_unknown_time(changed, gone, value, others):
    items = der_2(stated(SCALED_KNOWN, value), *changed, gone=gone)
    assert [item[:3] for item in items] == [(SCALED_KNOWN["record_id"], AT_INPUTS, "DER-2")] * len(items)
    assert [item[3:6] for item in items] == [
        ("not_established", NOT_READY, SCALER["record_id"]), *(("not_established", reason, "") for reason in others)]


@pytest.mark.parametrize("value, expected", [
    (exact(at("2030-03-06T08:00:00Z")), []), (on(day("2030-03-05")), []),
    (one_sided("not_after", at("2030-03-06T08:00:01Z"), False), []),
    (exact(at("2030-03-06T08:00:01Z")), [("error", BEFORE_STEP)]), (on(day("2030-03-07")), [("error", BEFORE_STEP)]),
    (one_sided("not_after", day("2030-03-06")), [("error", BEFORE_STEP)]),
    (on(day("2030-03-06")), [("indeterminate", MAYBE_BEFORE_INPUT)]),
    (one_sided("not_before", MARCH_4), [("indeterminate", MAYBE_BEFORE_INPUT)]),
    ({"form": "rule_derived", "at": RULE}, [("indeterminate", MAYBE_BEFORE_INPUT)])],
    ids=["same moment", "day before", "exclusive", "second later", "next day", "end of that day", "that day", "open", "rule"])
def test_der_2_compares_the_claim_with_the_time_when_the_learned_step_was_ready(value, expected):
    items = der_2(ready(value))
    assert [item[:1] + item[3:6] for item in items] == [
        (SCALED_KNOWN["record_id"], *problem, SCALER["record_id"]) for problem in expected]


def test_der_2_does_not_compare_a_learned_step_with_another_form_of_time():
    assert reasons(der_2(stated(SCALED_KNOWN, on(MARCH_4)))) == [ONLY_LATEST]


def test_der_2_reports_an_input_and_a_learned_step_together():
    claim = stated(SCALED_KNOWN, one_sided("not_after", day("2030-03-01")))
    assert [(item.reason, item.related) for item in der_2(claim)] == [
        (BEFORE_INPUT, CLAIM), (BEFORE_STEP, SCALER["record_id"])]


def test_der_2_does_not_raise_when_nothing_that_is_cited_is_in_the_catalog():
    records = [UTILIZATION_KNOWN, UTILIZATION, PHASE_2B[UTILIZATION["derivation"]["record_id"]], SCALED_KNOWN]
    assert reasons(availability.judge(records[:1])) == [NO_INPUT_TIME]
    assert reasons(availability.judge(records[:3])) == [FALLBACK, NO_INPUT_TIME]
    assert reasons(availability.judge(records)) == [NO_INPUT_TIME, FALLBACK, NO_INPUT_TIME]  # the first is for the other claim


def test_der_2_does_not_judge_a_replaced_claim():
    wrong = computed_from(LIMIT_KNOWN)
    assert len(der_2(wrong)) == 1
    assert der_2(wrong, about=wrong["record_id"], add=[heir(UTILIZATION_KNOWN)]) == []


# LABEL-1. The fixture holds a claim about the day on which an outcome was seen and the evidence that names this claim.

LABEL_SEEN = PHASE_2B["ftc:temporal-claim:example.balance.label"]
LABEL_CHECK = PHASE_2B["ftc:evidence-record:example.balance.label-check"]
AT_LABEL, AT_LABEL_DAY = "$.label_event.evidence", "$.label_observation.time.source"
STATES_EVENT = "whether the evidence states the label event needs a person"
NOT_THIS_LABEL = "the evidence is not about this label"
OTHER_EVENT = "the cited value is another event"
OTHER_DAY = "the cited label day is another day"
DAY_NOT_READ = "the cited label day cannot be read here"
MONTHLY = sorted(name for name, record in RECORDS.items() if "monthly_period" in record)


@pytest.fixture(scope="module")
def integrity():
    """What Phase 2A finds in the unchanged catalog, with the cited files of this repository."""
    return looked_up(list(RECORDS.values()))


def label_claims(*changed, add=(), gone=()):
    """What LABEL-1 says about claims in the fixture. The decision contexts have their own tests."""
    return [item for item in with_fixture("LABEL-1", *changed, add=add, gone=gone) if "temporal-claim" in item.record]


def label_day(source, outcome=None):
    """What LABEL-1 says about a monthly context whose label day has this source, for which LOC-1 gave this outcome."""
    context = edited(BRIDGECREST, {"/label_observation/time/source": source})
    looked_up = [] if outcome is None else [
        semantics.Finding(BRIDGECREST, f"{AT_LABEL_DAY}.repository", "LOC-1", outcome, "Invented reason.")]
    return [item for item in found("LABEL-1", context, integrity=looked_up) if item.record == BRIDGECREST]


def cited(pointer):
    """The source of the label day of a monthly context, with another JSON Pointer, or with lines instead."""
    location = RECORDS[BRIDGECREST]["label_observation"]["time"]["source"]["repository"]
    where = {"lines": {"start": 1, "end": 1}} if pointer is None else {"json_pointer": pointer}
    return {"repository": without(location, "json_pointer") | where}


def test_label_1_leaves_evidence_about_the_label_to_a_person():
    [item] = label_claims()
    assert item[:6] == (LABEL_SEEN["record_id"], AT_LABEL, "LABEL-1", "human_check", STATES_EVENT, LABEL_CHECK["record_id"])


@pytest.mark.parametrize("claims", [
    {}, about(RECORDS[CLAIM]), {"about_claims": [ref(LABEL_SEEN, record_version=2)]}], ids=["none", "another", "version"])
def test_label_1_refuses_evidence_that_does_not_name_the_claim(claims):
    [item] = label_claims(without(LABEL_CHECK, "about_claims") | claims)
    assert item[:6] == (LABEL_SEEN["record_id"], AT_LABEL, "LABEL-1", "not_established", NOT_THIS_LABEL,
                        LABEL_CHECK["record_id"])


def test_label_1_accepts_evidence_that_names_other_claims_too():
    assert reasons(label_claims(LABEL_CHECK | about(RECORDS[CLAIM], LABEL_SEEN))) == [STATES_EVENT]


@pytest.mark.parametrize("add, gone", [([], [LABEL_CHECK["record_id"]]), ([heir(LABEL_CHECK)], [])],
                         ids=["missing", "replaced"])
def test_label_1_refuses_evidence_that_is_missing_or_replaced(add, gone):
    [item] = label_claims(add=add, gone=gone)
    assert item[3:6] == ("not_established", NOT_THIS_LABEL, LABEL_CHECK["record_id"])


def test_label_1_does_not_judge_a_label_claim_without_a_value_or_a_replaced_one():
    assert label_claims(without(LABEL_SEEN, "label_event") | {"statement": OPEN}) == []
    later = heir(LABEL_SEEN)
    assert [item.record for item in label_claims(add=[later])] == [later["record_id"]]


@needs_history
def test_label_1_accepts_the_label_days_that_the_cited_reports_hold(integrity):
    assert len(MONTHLY) == 6
    assert {item.record for item in found("LABEL-1", integrity=integrity)} == {CONTEXT}


def test_label_1_leaves_evidence_for_a_label_day_to_a_person(integrity):
    [item] = found("LABEL-1", integrity=integrity)
    assert item[:6] == (CONTEXT, AT_LABEL_DAY, "LABEL-1", "human_check", STATES_EVENT, PROTOCOL)


GONE_EVIDENCE = "ftc:evidence-record:example.gone"


@pytest.mark.parametrize("evidence, add", [(PROTOCOL, [heir(RECORDS[PROTOCOL])]), (GONE_EVIDENCE, [])],
                         ids=["replaced", "missing"])
def test_label_1_refuses_evidence_for_a_label_day_that_is_missing_or_replaced(evidence, add):
    source = {"evidence": {"record_id": evidence, "record_version": 1}}
    context = edited(CONTEXT, {"/label_observation/time/source": source})
    [item] = found("LABEL-1", context, add=add, integrity=[])
    assert item[:6] == (CONTEXT, AT_LABEL_DAY, "LABEL-1", "not_established", NOT_THIS_LABEL, evidence)


@pytest.mark.parametrize("source, outcome, expected", [
    (cited(None), "human_check", ("human_check", STATES_EVENT)),
    (cited("/evaluations/0/outcome"), None, ("not_established", OTHER_EVENT)),
    (cited("/labels_filed/0"), None, ("not_established", OTHER_EVENT)),
    (cited("/old_labels_filed"), None, ("not_established", OTHER_EVENT)),
    (cited("/evaluations/0/labels_filed"), "error", ("error", OTHER_DAY)),
    (cited("/evaluations/0/labels_filed"), "not_checked", ("not_checked", DAY_NOT_READ)),
    (cited("/evaluations/0/labels_filed"), "human_check", ("human_check", STATES_EVENT))],
    ids=["lines", "other key", "below the key", "longer key", "other day", "not read", "not comparable"])
def test_label_1_judges_the_place_that_a_label_day_cites(source, outcome, expected):
    [item] = label_day(source, outcome)
    assert item[:6] == (BRIDGECREST, AT_LABEL_DAY, "LABEL-1", *expected, "")


def test_label_1_accepts_a_label_day_that_loc_1_compared():
    assert label_day(cited("/evaluations/0/labels_filed")) == []


def test_label_1_does_not_pass_a_label_day_when_phase_2a_was_not_run():
    items = [item for item in found("LABEL-1") if item.record != CONTEXT]
    assert [item[:6] for item in items] == [
        (name, AT_LABEL_DAY, "LABEL-1", "not_checked", DAY_NOT_READ, "") for name in MONTHLY]


def test_label_1_does_not_judge_a_context_without_a_label_day_or_a_replaced_one():
    context = edited(CONTEXT)
    context["label_observation"] = without(context["label_observation"], "event") | {"time": OPEN}
    assert found("LABEL-1", context | {"completeness": "incomplete"}, integrity=[]) == []
    later = edited(CONTEXT, record_version=2, supersedes=supersedes(RECORDS[CONTEXT]))
    assert [item.version for item in found("LABEL-1", add=[later], integrity=[])] == [2]


# All rules together

def test_the_example_leaves_only_what_a_person_has_to_decide(integrity):
    assert [(item.rule, item.outcome) for item in availability.judge(list(RECORDS.values()), integrity)] == [
        ("LABEL-1", "human_check"), ("DA-3", "human_check"), ("DA-7", "human_check")]


def test_a_missing_evidence_record_is_reported_once_and_does_not_stop_the_rules(integrity):
    records = [record for record in RECORDS.values() if record["record_id"] != ACCESS]
    assert reasons(availability.judge(records, integrity)) == [STATES_EVENT, "the evidence is not in the catalog"]


def test_findings_do_not_depend_on_the_order_of_the_records():
    records = [OTHER_PARTY if record["record_id"] == ACCESS else record for record in RECORDS.values()]
    assert availability.judge(records) == availability.judge(records[::-1])


def test_view_names_replaced_records_and_keeps_the_places_that_were_looked_up():
    old = RECORDS[CLAIM]
    later = renamed(CLAIM, "example.heir", supersedes=supersedes(old, "replacement"))
    lines = semantics.Finding(CLAIM, "$.evidence", "LOC-1", "not_checked", "Invented reason.", version=1)
    other = semantics.Finding(CLAIM, "$.scope", "REF-1", "error", "Invented reason.")
    assert availability.view([old, later]).places is None
    seen = availability.view([old, later], [lines, other])
    assert seen.replaced == {(CLAIM, 1)} and seen.places == {(CLAIM, 1, "$.evidence"): "not_checked"}


def test_exactly_the_approved_rules_exist():
    names = [rule.__name__.upper().replace("_", "-") for rule in availability.RULES]
    assert sorted(names) == ["CON-1", *(f"DA-{number}" for number in range(1, 9)), "DER-2", "LABEL-1", "PUB-1", "VER-1"]


# Both phases together

NEW = ROOT / "catalog/feature-timing/fixtures/synthetic/phase-2b-availability.json"
NOT_RUN = "The Phase 2A rules did not pass, so the availability rules were not run."
NO_STATEMENT = "This is no statement about leakage, performance, model validity or human review."


def denied_access():
    return observed({"access_result": "access_denied"})


def test_check_gives_the_findings_of_both_phases():
    records = list(RECORDS.values())
    integrity = semantics.check(records, ROOT)
    result = availability.check(records, ROOT)
    assert result == (sorted(integrity + availability.judge(records, integrity)), True)
    assert {"LOC-1", "LABEL-1", "DA-3", "DA-7"} == {item.rule for item in result.findings}


def test_check_does_not_judge_after_an_error_of_phase_2a():
    records = [edited(CLAIM), denied_access()]  # what the claim refers to is missing
    result = availability.check(records)
    assert result == (semantics.check(records), False) and "REF-1" in {item.rule for item in result.findings}


def test_check_does_not_judge_without_time_zone_data(monkeypatch):
    monkeypatch.setattr(semantics, "zone_names", lambda: None)
    result = availability.check(list(RECORDS.values()), ROOT)
    assert not result.judged and {item.rule for item in result.findings} == {"LOC-1", "TIME-1"}
    assert {item.outcome for item in result.findings if item.rule == "TIME-1"} == {"not_checked"}


def test_check_still_judges_when_a_cited_file_cannot_be_read(tmp_path):
    result = availability.check(list(RECORDS.values()), tmp_path)
    assert result.judged and {(item.rule, item.outcome) for item in result.findings if item.outcome != "human_check"} == {
        ("LOC-1", "not_checked"), ("LABEL-1", "not_checked")}


def test_check_still_judges_when_an_order_in_time_is_uncertain():
    period = between(day("2030-04-01", UNKNOWN), day("2030-04-02", UNKNOWN))
    context = edited(CONTEXT, {"/outcome_window/value": period})
    records = [context if record["record_id"] == CONTEXT else record for record in RECORDS.values()]
    result = availability.check(records, ROOT)
    assert result.judged and ("TIME-1", "indeterminate") in {(item.rule, item.outcome) for item in result.findings}


def run(*files, repository=ROOT):
    command = [sys.executable, "-B", str(ROOT / "benchmarks/feature_timing_availability.py"), "--repository", str(repository)]
    return subprocess.run([*command, *map(str, files)], capture_output=True, text=True, encoding="utf-8")


@needs_history
def test_the_command_succeeds_for_the_approved_catalog():
    result = run(*VALID, LINKS, NEW)
    *lines, last = result.stdout.splitlines()
    assert result.returncode == 0 and result.stderr == "" and all(": human_check: " in line for line in lines)
    assert last == (f"{len(RECORDS) + len(PHASE_2B)} records: the Phase 2A and Phase 2B rules refused no record. "
                    f"10 positive results were judged. {len(lines)} places need a person. "
                    f"0 replaced assessments were not judged. {NO_STATEMENT}")


def test_the_command_says_when_there_was_no_positive_result(tmp_path):
    result = run(written(tmp_path, RECORDS["ftc:data-source:uci-350"]), repository=tmp_path)
    assert result.returncode == 0 and result.stdout == (
        "1 record: the Phase 2A and Phase 2B rules refused no record. 0 positive results were judged. "
        f"0 places need a person. 0 replaced assessments were not judged. {NO_STATEMENT}\n")


def test_the_summary_counts_one_of_each_and_no_replaced_record_as_judged():
    old = RECORDS[ASSESSMENT]
    later = without(heir(old, "replacement"), "support") | {"outcome": "not_established", "unmet_conditions": ["Invented one."]}
    assert all(catalog.structural_issues(SCHEMAS, record) == [] for record in (old, later))
    [place] = found("DA-7")
    assert availability._summary([RECORDS[CLAIM], old, later], [place]) == (
        "3 records: the Phase 2A and Phase 2B rules refused no record. 1 positive result was judged. "
        f"1 place needs a person. 1 replaced assessment was not judged. {NO_STATEMENT}")


def test_the_summary_counts_a_replaced_claim_neither_as_judged_nor_as_a_replaced_assessment():
    claim, old = RECORDS[CLAIM], RECORDS[ASSESSMENT]
    records = [claim, heir(claim), old, heir(old, "replacement")]
    assert all(catalog.structural_issues(SCHEMAS, record) == [] for record in records)
    assert availability._summary(records, []) == (
        "4 records: the Phase 2A and Phase 2B rules refused no record. 2 positive results were judged. "
        f"0 places need a person. 1 replaced assessment was not judged. {NO_STATEMENT}")


def test_the_command_reports_both_phases_together(tmp_path):
    records = [denied_access() if record["record_id"] == ACCESS else record for record in RECORDS.values()]
    result = run(written(tmp_path, *records), repository=tmp_path)
    assert result.returncode == 1 and "LOC-1: not_checked" in result.stderr and NOT_RUN not in result.stderr
    assert f"{CLAIM} version 1: {AT_EVIDENCE}: DA-1: not_established: access was denied ({ACCESS})" in result.stderr
    assert "human_check" in result.stdout and "human_check" not in result.stderr and "refused no record" not in result.stdout


def test_the_command_stops_after_an_error_of_phase_2a_and_says_so(tmp_path):
    result = run(written(tmp_path, RECORDS[CLAIM], denied_access()), repository=tmp_path)
    assert result.returncode == 1 and "REF-1: error" in result.stderr and "DA-1" not in result.stderr
    assert result.stderr.splitlines()[-1] == NOT_RUN and "refused no record" not in result.stdout


def test_the_command_stops_at_the_structure(tmp_path):
    result = run(written(tmp_path, edited(CLAIM, scope=5), denied_access()))
    assert result.returncode == 1 and "$.scope: type" in result.stderr and "REF-1" not in result.stderr
    assert result.stderr.splitlines()[-1] == "The structure is wrong, so the semantic rules were not run."
    assert result.stdout == "" and run(tmp_path / "missing.json").returncode == 1


def test_the_command_does_not_depend_on_the_order_of_the_files():
    files = [*VALID, LINKS, NEW]
    first, second = run(*files), run(*files[::-1])
    assert first.stdout and (first.returncode, first.stdout, first.stderr) == (second.returncode, second.stdout, second.stderr)


def test_messages_hold_no_values(tmp_path):
    secret = "do-not-print"
    party = {"/access/accessing_party/value/party_class": secret, "/access/access_channel/value/channel_id": secret}
    changed = {CLAIM: edited(CLAIM, party, notes=secret, scope=secret), ACCESS: denied_access() | {"observation": secret},
               CONTEXT: edited(CONTEXT, question=secret)}
    result = run(written(tmp_path, *[changed.get(name, record) for name, record in RECORDS.items()]))
    assert result.returncode == 1 and all(f"{rule}: not_established" in result.stderr for rule in ("DA-1", "DA-3", "DA-4"))
    assert not any(value in result.stdout + result.stderr for value in (secret, "example-analyst", "example-portal", "2030-"))


@pytest.mark.parametrize("outcome, passes", [
    ("error", False), ("not_established", False), ("indeterminate", False), ("not_checked", False), ("human_check", True)])
def test_every_outcome_but_human_check_fails_the_command(outcome, passes, monkeypatch, capsys, tmp_path):
    finding = semantics.Finding(CLAIM, "$", "DA-1", outcome, "Invented.")
    monkeypatch.setattr(availability, "check", lambda records, repository: availability.Result([finding], True))
    line = f"{CLAIM} version 1: $: DA-1: {outcome}: Invented."
    answer = availability.main([str(written(tmp_path, RECORDS[CLAIM]))])
    printed = capsys.readouterr().out
    assert (answer == 0 and printed.startswith(f"{line}\n1 record: ")) if passes else (answer, printed) == (line, "")


def test_the_command_stops_when_the_schema_set_is_broken(monkeypatch, capsys, tmp_path):
    def broken():
        raise catalog.SchemaSetError("Invented problem.")

    monkeypatch.setattr(catalog, "load_schemas", broken)
    monkeypatch.setattr(sys, "argv", ["availability", str(tmp_path / "records.json")])
    with pytest.raises(SystemExit) as stop:
        runpy.run_path(str(ROOT / "benchmarks/feature_timing_availability.py"), run_name="__main__")
    assert stop.value.code == "schema set: Invented problem."  # a message as exit code is exit status 1
    assert capsys.readouterr().out == ""


# The approved cases that Phase 1 left open, and five real fields

LEFT_OPEN = [case for case in CASES if case.get("open_semantic_rule", "").startswith(("DA-", "LABEL-"))]


def failing(*changed, add=()):
    """The rule, record, outcome and reason of every failing finding about the catalog, with the cited files looked up."""
    replaced = {record["record_id"]: record for record in changed}
    records = [replaced.get(record["record_id"], record) for record in RECORDS.values()] + list(add)
    items = judged(*changed, add=add, integrity=looked_up(records))
    return [(item.rule, item.record, item.outcome, item.reason) for item in items if item.outcome != "human_check"]


@pytest.mark.parametrize("case", LEFT_OPEN, ids=lambda case: case["name"])
def test_an_open_case_is_now_refused_by_the_rule_it_names(case):
    if SHALLOW and case["base"] in MONTHLY:
        pytest.skip("this copy of the repository lacks the report whose label day the case contradicts")
    assert case["open_semantic_rule"] in {rule for rule, *_ in failing(changed(case))}


def test_all_open_cases_of_this_phase_are_covered():
    assert sorted(case["open_semantic_rule"] for case in LEFT_OPEN) == [
        *["DA-1"] * 4, "DA-2", *["DA-3"] * 2, "DA-4", "DA-5", *["LABEL-1"] * 2]


def test_the_unchanged_catalog_has_no_failing_finding():
    assert failing() == failing(add=PHASE_2B.values()) == []


# Each test below lets a real record say more than its evidence shows. The approved records themselves say no such thing.

SBA, AUTO = "ftc:decision-context:sba.first-disbursement", BRIDGECREST


def supported(assessment_id, context_id, claim, **fields):
    """An approved assessment of availability that says "supported" in this context because of one claim."""
    like = {name: RECORDS[ASSESSMENT][name] for name in ("outcome", "evidence_coverage", "rationale", "scope")}
    record = without(RECORDS[assessment_id], "authoritative_source", "unmet_conditions")
    return record | like | {"authority": "native", "decision_context": ref(RECORDS[context_id]),
                            "support": {"availability_claims": [ref(claim)], "ordering_basis": DAYS}} | fields


def positive(claim_id, limit, basis):
    """An approved claim about a time of availability that now gives a latest time and rests on this basis."""
    example = RECORDS[CLAIM]
    value = one_sided("not_after", limit)
    return stated(RECORDS[claim_id], value) | {"access": example["access"]} | basis


def test_sba_term_has_no_time_and_no_complete_context():
    claim = RECORDS["ftc:temporal-claim:sba-7a.terminmonths.availability"]
    name = "ftc:assessment:sba.term.availability"
    assert failing(supported(name, SBA, claim, evidence=claim["evidence"])) == [
        ("DA-8", name, "not_established", INCOMPLETE), ("DA-1", name, "not_established", NO_TIME)]


def test_uci_limit_has_no_time_and_no_complete_context():
    claim = RECORDS["ftc:temporal-claim:uci-350.limit-bal.observation"]
    name = "ftc:assessment:uci.limit-bal.availability"
    assert failing(supported(name, "ftc:decision-context:uci.september-close", claim)) == [
        ("DA-8", name, "not_established", INCOMPLETE), ("DA-1", name, "not_established", NO_TIME)]


def test_auto_delinquency_rests_on_a_publication_that_is_not_verified():
    release = ref(RECORDS["ftc:source-release:bridgecrest-2024-1.2026-06"])
    claim_id = "ftc:temporal-claim:bridgecrest.delinquency.availability"
    check = ref(RECORDS["ftc:evidence-record:auto.edgar-check"])
    claim = positive(claim_id, day("2026-07-20", UNKNOWN), {
        "availability_basis": "verified_publication", "access": RECORDS[claim_id]["access"], "publication_support": {
            "source_release": release, "publication_claim": ref(RECORDS[PUBLICATION]), "publication_verification": check,
            "field_presence": ref(RECORDS["ftc:evidence-record:auto.delinquency-rule"])}})
    name = "ftc:assessment:auto.zero-filled.availability"
    assessment = supported(name, AUTO, claim, subject=claim["subject"])
    assert failing(claim, assessment) == [
        ("DA-8", name, "not_established", INCOMPLETE),
        *(("PUB-1", claim_id, "not_established", reason) for reason in (
            ABOUT_ANOTHER, NO_FIELD, UNVERIFIED_FIELD, UNVERIFIED))]


def test_sba_chargeoff_date_is_no_evidence_for_the_day_of_a_label():
    evidence = ref(RECORDS["ftc:evidence-record:sba.chargeoff-revisions"])
    claim = stated(edited(LABEL, subject=ref(RECORDS["ftc:source-field:sba-7a.chargeoffdate"])),
                   on(day("2026-09-30", UNKNOWN))) | {"label_event": {"kind": "label_published", "evidence": evidence}}
    assert failing(claim) == [("LABEL-1", LABEL, "not_established", NOT_THIS_LABEL)]


def test_sba_first_disbursement_as_decision_time_follows_a_rule_so_the_order_stays_open():
    claim_id = "ftc:temporal-claim:sba-7a.firstdisbursementdate.availability"
    claim = positive(claim_id, day("2010-01-04", UNKNOWN), {
        "availability_basis": "direct_access_evidence", "direct_access_support": {"evidence": ref(RECORDS[ACCESS])}})
    name = "ftc:assessment:sba.first-disbursement.availability"
    items = failing(claim, supported(name, SBA, claim))
    assert [item for item in items if item[0] == "DA-6"] == [("DA-6", name, "indeterminate", NOT_CERTAIN)]
