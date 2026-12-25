"""Phase 2A of the Feature Timing Catalog: the integrity rules that need more than one record, a calendar or local Git."""
import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "catalog/feature-timing/fixtures"
sys.path.insert(0, str(ROOT / "benchmarks"))
import feature_timing_catalog as catalog  # noqa: E402
import feature_timing_semantics as semantics  # noqa: E402


def load(name):
    return json.loads((FIXTURES / name).read_bytes())


APPROVED = [record for path in sorted((FIXTURES / "valid").glob("*.json")) for record in load(path)["records"]]
SYNTHETIC = load("synthetic/phase-2a-link-targets.json")["records"]
RECORDS = {record["record_id"]: record for record in APPROVED + SYNTHETIC}
CASES = load("invalid/structural-cases.json")["cases"] + load("invalid/conditional-cases.json")["cases"]
SCHEMAS = catalog.load_schemas()
CLAIM = "ftc:temporal-claim:example.balance.available"
FIELD = "ftc:source-field:example.balance"
BRIDGECREST = "ftc:decision-context:auto.scored-after-2026-07-15.outcome-2026-08"
SOURCE = "ftc:data-source:uci-350"


def ref(record, **fields):
    return {"record_id": record["record_id"], "record_version": record["record_version"]} | fields


def edited(source_id, changes=(), **fields):
    """A copy of a fixture. changes maps a JSON Pointer to a new value; fields replace top-level fields."""
    record = copy.deepcopy(RECORDS[source_id]) | copy.deepcopy(fields)
    for pointer, value in dict(changes).items():
        *parents, last = [int(key) if key.isdigit() else key for key in pointer.split("/")[1:]]
        node = record
        for key in parents:
            node = node[key]
        node[last] = copy.deepcopy(value)
    return record


def renamed(record_id, name, version=1, **fields):
    kind = record_id.split(":")[1]
    return edited(record_id, record_id=f"ftc:{kind}:{name}", record_version=version, **fields)


def found(rule, *changed, add=(), repository=None):
    """Findings of one rule for the whole catalog, with some records replaced or added. Each of them fits its schema."""
    for record in (*changed, *add):
        assert catalog.structural_issues(SCHEMAS, record) == []
    replaced = {record["record_id"]: record for record in changed}
    records = [replaced.get(record["record_id"], record) for record in RECORDS.values()] + list(add)
    return [item for item in semantics.check(records, repository) if item.rule == rule]


def places(findings):
    return [(item.record, item.path, item.outcome) for item in findings]


# ID-1

def test_id_1_accepts_two_versions_of_one_id():
    first = RECORDS[SOURCE]
    second = edited(SOURCE, record_version=2, supersedes=supersedes(first))
    assert found("ID-1", add=[second]) == []


@pytest.mark.parametrize("fields", [{}, {"notes": "Another content."}], ids=["exact copy", "other content"])
def test_id_1_refuses_a_second_record_with_the_same_id_and_version(fields):
    assert places(found("ID-1", add=[edited(SOURCE, **fields)])) == [(SOURCE, "$", "error")]


# REF-1

def test_ref_1_accepts_the_approved_records_with_the_synthetic_link_targets():
    assert found("REF-1") == []


def test_ref_1_counts_the_links_that_the_approved_records_leave_open():
    open_links = [item for item in semantics.check(APPROVED) if item.rule == "REF-1"]
    assert len(open_links) == 18 and {item.related for item in open_links} == {record["record_id"] for record in SYNTHETIC}


@pytest.mark.parametrize("target", [
    {"record_id": "ftc:source-release:example.release-1", "record_version": 2},
    {"record_id": "ftc:source-release:does-not-exist", "record_version": 1}], ids=["other version", "no such record"])
def test_ref_1_refuses_a_reference_without_its_exact_target(target):
    [item] = found("REF-1", edited(CLAIM, {"/source_release": target}))
    assert item[:4] == (CLAIM, "$.source_release", "REF-1", "error") and item.related == target["record_id"]


def test_ref_1_refuses_a_target_of_another_type():
    # Phase 1 already ties the type to the id, so this record can only reach the rule when Phase 1 was skipped.
    odd = edited("ftc:source-release:example.release-1", record_type="source-field")
    assert catalog.structural_issues(SCHEMAS, odd)
    records = [odd if record["record_id"] == odd["record_id"] else record for record in RECORDS.values()]
    issues = [item for item in semantics.check(records) if item.rule == "REF-1"]
    assert (CLAIM, "$.source_release", "error") in places(issues) and {item.related for item in issues} == {odd["record_id"]}


def test_ref_1_relies_on_phase_1_for_the_type_that_a_field_expects():
    record = edited(CLAIM, source_release=ref(RECORDS[FIELD]))
    assert [issue.path for issue in catalog.structural_issues(SCHEMAS, record)] == ["$.source_release.record_id"]


# REF-2

def supersedes(record, relation="new_version", sha256=None):
    return {"record": ref(record, record_sha256=sha256 or catalog.record_sha256(SCHEMAS, record)), "relation": relation,
            "reason": "Invented reason."}


REVIEW = "ftc:review-record:example.review-1"


def test_ref_2_accepts_a_recalculated_hash():
    assert RECORDS[REVIEW]["reviewed_record"]["record_sha256"] and found("REF-2") == []


def test_ref_2_refuses_a_hash_that_no_longer_fits_the_record():
    reviewed = RECORDS[REVIEW]["reviewed_record"]["record_id"]
    issues = found("REF-2", edited(reviewed, notes="Changed after the review."))
    assert (REVIEW, "$.reviewed_record", "error") in places(issues) and {item.related for item in issues} == {reviewed}


def test_ref_2_leaves_a_missing_target_to_ref_1():
    gone = RECORDS[REVIEW]["reviewed_record"] | {"record_version": 9}
    assert REVIEW not in {item.record for item in found("REF-2", edited(REVIEW, reviewed_record=gone))}


# SRC-1 and SRC-2

UCI_FIELD = "ftc:source-field:uci-350.limit-bal"


def test_src_1_accepts_fields_seen_in_releases_of_their_own_source():
    assert found("SRC-1") == []


def test_src_1_refuses_a_release_of_another_source():
    other = ref(RECORDS["ftc:source-release:bridgecrest-2024-1.2026-06"])
    record = edited(UCI_FIELD, observed_in=[*RECORDS[UCI_FIELD]["observed_in"], other])
    assert places(found("SRC-1", record)) == [(UCI_FIELD, "$.observed_in[1]", "error")]


LABEL_CLAIM = "ftc:temporal-claim:sba-7a.target.label-observation"
LATER_SBA = "ftc:source-release:sba-7a.fy2020-present-2026-09-30"


def test_src_2_accepts_claims_about_releases_that_hold_the_field():
    assert found("SRC-2") == []


@pytest.mark.parametrize("claim", [CLAIM, LABEL_CLAIM], ids=["about a field", "about a derived feature"])
def test_src_2_refuses_a_claim_about_a_release_without_the_field(claim):
    record = edited(claim, source_release=ref(RECORDS["ftc:source-release:bridgecrest-2024-1.2026-06"]))
    assert places(found("SRC-2", record)) == [(claim, "$.source_release", "error")]


def test_src_2_needs_only_one_input_field_of_a_derived_feature_in_the_release():
    # The label is built from two fields; the later release holds one of them.
    assert found("SRC-2", edited(LABEL_CLAIM, source_release=ref(RECORDS[LATER_SBA]))) == []


def test_src_2_checks_a_claim_about_a_learned_step_against_what_it_was_fitted_on():
    step = "ftc:learned-transformation:uci.baseline.scaler"
    claim = "ftc:temporal-claim:uci-350.limit-bal.observation"
    assert found("SRC-2", edited(claim, subject=ref(RECORDS[step]))) == []
    record = edited(claim, subject=ref(RECORDS[step]), source_release=ref(RECORDS[LATER_SBA]))
    assert places(found("SRC-2", record)) == [(claim, "$.source_release", "error")]


def test_src_2_does_not_count_what_only_a_learned_step_was_fitted_on():
    # The release holds the field that the scaler was fitted on, but not the field that the feature is computed from.
    auto = "ftc:source-field:bridgecrest.currentdelinquencystatus"
    scaler = edited("ftc:learned-transformation:uci.baseline.scaler", inputs=[ref(RECORDS[auto])])
    claim = edited(LABEL_CLAIM, subject=ref(RECORDS["ftc:derived-feature:uci.limit-bal-standardized"]),
                   source_release=ref(RECORDS["ftc:source-release:bridgecrest-2024-1.2026-06"]))
    assert places(found("SRC-2", scaler, claim)) == [(LABEL_CLAIM, "$.source_release", "error")]


def test_src_1_and_src_2_accept_a_later_version_of_the_same_source_and_release():
    source = edited(SOURCE, record_version=2, supersedes=supersedes(RECORDS[SOURCE]))
    old = RECORDS["ftc:source-release:example.release-1"]
    release = edited(old["record_id"], record_version=2, supersedes=supersedes(old), data_source=ref(source))
    claim = edited(CLAIM, source_release=ref(release))
    field = edited(FIELD, observed_in=[ref(release)])
    assert found("SRC-1", field, add=[source, release]) == [] and found("SRC-2", claim, add=[source, release]) == []


# SUP-1

def chain(*links):
    """Versions 1 to n of one data source. links holds the version that each later version replaces."""
    records = [renamed(SOURCE, "example.chain")]
    for version, old in enumerate(links, 2):
        records.append(renamed(SOURCE, "example.chain", version, supersedes=supersedes(records[old - 1])))
    return records


def test_sup_1_accepts_a_single_chain_and_a_replacement_by_a_new_id():
    records = chain(1, 2)
    heir = renamed(SOURCE, "example.heir", supersedes=supersedes(records[-1], "replacement"))
    assert found("SUP-1", add=[*records, heir]) == []


def test_sup_1_refuses_a_record_that_replaces_itself():
    record = renamed(SOURCE, "example.self", 2)
    record["supersedes"] = supersedes(record, sha256="ab" * 32)
    issues = found("SUP-1", add=[record])
    assert places(issues) == [("ftc:data-source:example.self", "$.supersedes.record", "error")]


def test_sup_1_and_ref_2_both_report_a_cycle():
    a, b = renamed(SOURCE, "example.a"), renamed(SOURCE, "example.b")
    a["supersedes"], b["supersedes"] = supersedes(b, "replacement", "ab" * 32), supersedes(a, "replacement", "ab" * 32)
    expected = [(f"ftc:data-source:example.{name}", "$.supersedes.record", "error") for name in "ab"]
    assert places(found("SUP-1", add=[a, b])) == places(found("REF-2", add=[a, b])) == expected


def test_sup_1_refuses_two_successors_of_one_record():
    old = renamed(SOURCE, "example.old")
    heirs = [renamed(SOURCE, f"example.heir-{n}", supersedes=supersedes(old, "replacement")) for n in "ab"]
    assert places(found("SUP-1", add=[old, *heirs])) == [
        (heir["record_id"], "$.supersedes.record", "error") for heir in heirs]


def test_sup_1_refuses_a_skipped_version():
    records = chain(1, 1)
    del records[1]  # version 3 replaces version 1 and nothing else does
    assert places(found("SUP-1", add=records)) == [("ftc:data-source:example.chain", "$.supersedes.record", "error")]


@pytest.mark.parametrize("version, relation", [(1, "new_version"), (2, "replacement")])
def test_sup_1_refuses_a_version_that_does_not_follow_from_its_own_id(version, relation):
    record = renamed(SOURCE, "example.other", version, supersedes=supersedes(RECORDS[SOURCE], relation))
    assert places(found("SUP-1", add=[record])) == [("ftc:data-source:example.other", "$.supersedes.record", "error")]


def test_sup_1_refuses_a_first_version_that_replaces_another_version_of_its_own_id():
    later = renamed(SOURCE, "example.own", 2, supersedes=supersedes(RECORDS[SOURCE], "replacement"))
    first = renamed(SOURCE, "example.own", supersedes=supersedes(later, "replacement"))
    [item] = [item for item in found("SUP-1", add=[first, later]) if item.version == 1]
    assert item.reason == "the record does not follow directly from the one it replaces"


# DER-1

FEATURE, DERIVATION = "ftc:derived-feature:sba-7a.term-years", "ftc:derivation:sba-7a.term-years"


def derived(name, *inputs):
    """A derived feature with its derivation, reading the named features."""
    reads = [{"input": {"record_id": f"ftc:derived-feature:{i}", "record_version": 1}, "requirement": "required"} for i in inputs]
    rule = renamed(DERIVATION, name, inputs=reads)
    return [rule, renamed(FEATURE, name, derivation=ref(rule))]


def test_der_1_accepts_features_built_on_features_and_a_shared_input():
    assert found("DER-1", add=[*derived("x.a", "sba-7a.term-years"), *derived("x.b", "sba-7a.term-years"),
                               *derived("x.c", "x.a", "x.b")]) == []


def test_der_1_refuses_a_derivation_that_reads_its_own_output():
    rule = edited(DERIVATION, {"/inputs/0/input": ref(RECORDS[FEATURE])})
    assert places(found("DER-1", rule)) == [(DERIVATION, "$.inputs[0].input", "error")]


def test_der_1_names_every_derivation_of_a_long_cycle_and_no_other():
    records = [*derived("x.a", "x.c"), *derived("x.b", "x.a"), *derived("x.c", "x.b"), *derived("x.d", "x.c"),
               *derived("x.e", "x.a", "x.e2"), *derived("x.e2", "x.e")]
    assert places(found("DER-1", add=records)) == [
        ("ftc:derivation:x.a", "$.inputs[0].input", "error"), ("ftc:derivation:x.b", "$.inputs[0].input", "error"),
        ("ftc:derivation:x.c", "$.inputs[0].input", "error"), ("ftc:derivation:x.e", "$.inputs[1].input", "error"),
        ("ftc:derivation:x.e2", "$.inputs[0].input", "error")]


SCALER, STANDARDIZED = "ftc:learned-transformation:uci.baseline.scaler", "ftc:derivation:uci.limit-bal-standardized"


def test_der_1_follows_a_learned_step_to_what_it_was_fitted_on():
    # The scaler would be fitted on the very feature that is computed with it.
    scaler = edited(SCALER, inputs=[ref(RECORDS["ftc:derived-feature:uci.limit-bal-standardized"])])
    [item] = found("DER-1", scaler)
    assert item[:4] == (STANDARDIZED, "$.learned_transformation", "DER-1", "error") and item.related == SCALER
    assert item.reason == "the learned step is fitted on the output of this derivation"


def test_der_1_reads_every_input_of_a_learned_step():
    scaler = edited(SCALER, inputs=[ref(RECORDS[FIELD]), ref(RECORDS["ftc:derived-feature:uci.limit-bal-standardized"])])
    assert places(found("DER-1", scaler)) == [(STANDARDIZED, "$.learned_transformation", "error")]


def test_der_1_leaves_a_missing_learned_step_to_ref_1():
    issues = semantics.check([record for record in RECORDS.values() if record["record_id"] != SCALER])
    assert (STANDARDIZED, "$.learned_transformation", "error") in places([item for item in issues if item.rule == "REF-1"])
    assert [item for item in issues if item.rule == "DER-1"] == []


def test_der_1_finds_a_cycle_through_a_learned_step_and_another_derivation():
    scaler = edited(SCALER, inputs=[{"record_id": "ftc:derived-feature:x.a", "record_version": 1}])
    assert places(found("DER-1", scaler, add=derived("x.a", "uci.limit-bal-standardized"))) == [
        (STANDARDIZED, "$.learned_transformation", "error"), ("ftc:derivation:x.a", "$.inputs[0].input", "error")]


# TIME-1

UTC = {"kind": "iana", "name": "UTC"}
NOWHERE = {"kind": "unknown", "detail": {"state": "not_investigated", "open_question": "Which zone?"}}


def zone(text):
    """UTC and place names are IANA zones, +HH:MM is an offset and ? is an unknown zone."""
    if text == "?":
        return NOWHERE
    return {"kind": "utc_offset", "offset": text} if text[0] in "+-" else {"kind": "iana", "name": text}


def point(text, where="UTC", precision="second"):
    if "T" in text:
        return {"granularity": "instant", "value": text, "precision": precision, "original_zone": zone(where)}
    return {"granularity": "day" if text.count("-") == 2 else "month", "value": text, "zone": zone(where)}


def limit(at):
    return {"limit": at, "inclusive": True}


def time_findings(value):
    """TIME-1 findings for one record that holds this time, which first has to fit its schema."""
    context = edited("ftc:decision-context:example.decision", {"/decision_time/value": value})
    return found("TIME-1", context)


def between(start, end):
    return {"form": "interval", "start": limit(start), "end": limit(end)}


def test_time_1_accepts_every_time_of_the_fixtures():
    assert found("TIME-1") == []


@pytest.mark.parametrize("day, real", [
    ("2028-02-29", True), ("2000-02-29", True), ("2027-02-29", False), ("1900-02-29", False), ("2030-04-31", False),
    ("0000-01-01", False)])
def test_time_1_knows_the_calendar(day, real):
    context = edited("ftc:decision-context:example.decision", {"/decision_time/value": {"form": "date_only", "on": point(day)}})
    issues = [item for item in semantics.check([context]) if item.rule == "TIME-1"]
    assert [item.outcome for item in issues] == ([] if real else ["error"])
    assert (catalog.structural_issues(SCHEMAS, context) == []) is real  # Phase 1 agrees


def test_time_1_refuses_the_month_that_phase_1_lets_through():
    [item] = time_findings({"form": "month", "in": point("0000-05")})
    assert item[1:4] == ("$.decision_time.value.in.value", "TIME-1", "error")


def test_time_1_refuses_an_impossible_month_of_a_monthly_context():
    period = RECORDS[BRIDGECREST]["monthly_period"]
    assert places(found("TIME-1", edited(BRIDGECREST, monthly_period=period | {"input_month": "0000-06"}))) == [
        (BRIDGECREST, "$.monthly_period.input_month", "error")]


@pytest.mark.parametrize("value", ["2030-02-30T10:00:00Z", "2030-02-03T24:00:00Z", "2030-02-03T10:60:00Z", "2030-02-03T10:00:00"])
def test_time_1_refuses_an_impossible_moment(value):
    context = edited("ftc:decision-context:example.decision", {"/decision_time/value/at/value": value})
    assert ("$.decision_time.value.at.value", "TIME-1", "error") in [item[1:4] for item in semantics.check([context])]


@pytest.mark.parametrize("where, valid", [
    ("UTC", True), ("Europe/Istanbul", True), ("America/Argentina/Buenos_Aires", True), ("Mars/Olympus", False),
    ("europe/istanbul", False), ("Europe/", None), ("+14:00", True), ("-12:00", True), ("+14:01", False), ("-12:01", False),
    ("+23:59", False), ("?", True)])
def test_time_1_checks_the_zone(where, valid):
    context = edited("ftc:decision-context:example.decision", {
        "/decision_time/value": {"form": "date_only", "on": point("2030-03-10", where)}})
    issues = [item for item in semantics.check([context]) if item.rule == "TIME-1"]
    assert [item[1:4] for item in issues] == ([] if valid else [("$.decision_time.value.on.zone", "TIME-1", "error")])
    assert (catalog.structural_issues(SCHEMAS, context) == []) is (valid is not None)


@pytest.mark.parametrize("day, outcomes", [("2011-12-29", []), ("2011-12-30", ["error"]), ("2011-12-31", [])])
def test_time_1_refuses_a_day_that_its_zone_skipped(day, outcomes):  # Samoa crossed the date line that night
    issues = time_findings({"form": "date_only", "on": point(day, "Pacific/Apia")})
    assert [item.outcome for item in issues] == outcomes


def test_time_1_does_not_use_the_zone_data_of_the_operating_system(monkeypatch):
    # Without the pinned package the answer is unknown, not whatever this computer happens to have.
    monkeypatch.setattr(semantics, "ZONE_PACKAGE", "no_such_package")
    semantics.zone_names.cache_clear()
    semantics.iana_zone.cache_clear()
    try:
        issues = time_findings({"form": "date_only", "on": point("2030-03-10", "Europe/Istanbul")})
    finally:
        monkeypatch.undo()
        semantics.zone_names.cache_clear()
        semantics.iana_zone.cache_clear()
    assert "$.decision_time.value.on.zone" in {item.path for item in issues}
    assert {item.outcome for item in issues} == {"not_checked"}


@pytest.mark.parametrize("first, second, expected", [
    # Moments
    (("2030-03-10T09:00:00Z",), ("2030-03-10T09:00:01Z",), "before"),
    (("2030-03-10T12:00:00+03:00",), ("2030-03-10T09:00:00Z",), "same"),
    (("2030-03-10T00:30:00+14:00",), ("2030-03-09T23:00:00-12:00",), "before"),
    (("2030-03-10T09:00:00.1234567Z", "UTC", "subsecond"), ("2030-03-10T09:00:00.1234568Z", "UTC", "subsecond"), "before"),
    (("2030-03-10T12:00:00.50+03:00", "UTC", "subsecond"), ("2030-03-10T09:00:00.50Z", "UTC", "subsecond"), "same"),
    (("2030-03-10T09:00:00Z", "UTC", "minute"), ("2030-03-10T09:00:30Z",), None),  # somewhere within that minute
    (("2030-03-10T09:00:30Z", "UTC", "minute"), ("2030-03-10T09:00:10Z",), None),  # digits below the precision say nothing
    (("2030-03-10T09:00:30Z",), ("2030-03-10T09:00:59Z", "UTC", "minute"), None),
    (("2030-03-10T09:00:00.9Z",), ("2030-03-10T09:00:00.5Z", "UTC", "subsecond"), None),
    # Days in known zones
    (("2030-03-10",), ("2030-03-10",), "same"),
    (("2030-03-10",), ("2030-03-11",), "before"),
    (("2030-03-10", "+14:00"), ("2030-03-10", "-12:00"), "before"),  # 26 hours apart: the days do not even touch
    (("2030-03-10", "-12:00"), ("2030-03-11", "+14:00"), None),
    (("2030-03-10", "-12:00"), ("2030-03-12", "+14:00"), None),
    (("2030-03-10", "-12:00"), ("2030-03-13", "+14:00"), "before"),
    (("2030-03-10", "Europe/Berlin"), ("2030-03-10",), None),
    # Days against moments
    (("2030-03-10",), ("2030-03-10T09:00:00Z",), None),
    (("2030-03-10",), ("2030-03-10T00:00:00Z",), None),
    (("2030-03-10",), ("2030-03-11T00:00:00Z",), "before"),
    (("2030-03-10",), ("2030-03-09T23:59:59Z",), "after"),
    # Clock changes: New York starts daylight time on 2030-03-10 and leaves it on 2030-11-03
    (("2030-03-10", "America/New_York"), ("2030-03-11T03:59:59Z",), None),
    (("2030-03-10", "America/New_York"), ("2030-03-11T04:00:00Z",), "before"),
    (("2030-11-03", "America/New_York"), ("2030-11-04T04:59:59Z",), None),
    (("2030-11-03", "America/New_York"), ("2030-11-04T05:00:00Z",), "before"),
    # Unknown zone: three calendar days, whatever is on the other side
    (("2030-03-10", "?"), ("2030-03-10", "?"), None),
    (("2030-03-10", "?"), ("2030-03-12", "?"), None),
    (("2030-03-10", "?"), ("2030-03-13", "?"), "before"),
    (("2030-03-10", "?"), ("2030-03-12",), None),
    (("2030-03-10", "?"), ("2030-03-13",), "before"),
    (("2030-03-10", "?"), ("2030-03-12T23:59:59Z",), None),
    (("2030-03-10", "?"), ("2030-03-13T00:00:00Z",), "before"),
    (("2030-02-26", "?"), ("2030-03-01", "?"), "before"),
    (("2028-02-26", "?"), ("2028-02-28", "?"), None),
    # Months
    (("2030-03",), ("2030-04",), "before"),
    (("2030-03",), ("2030-03-31",), None),
    (("2030-03", "?"), ("2030-04", "?"), None),
    (("2030-03", "?"), ("2030-05", "?"), "before"),
    # The ends of the calendar
    (("0001-01-01", "+14:00"), ("9999-12-31", "-12:00"), "before"),
])
def test_times_are_ordered_only_when_that_is_certain(first, second, expected):
    a, b = point(*first), point(*second)
    assert semantics.order(a, b) == expected
    assert semantics.order(b, a) == {"before": "after", "after": "before"}.get(expected, expected)


@pytest.mark.parametrize("start, end, outcomes", [
    ("2030-04-01", "2030-04-30", []), ("2030-04-01", "2030-04-01", []), ("2030-04-02", "2030-04-01", ["error"]),
    ("2030-04-01", "2030-04-01T09:00:00Z", ["indeterminate"])])
def test_time_1_orders_the_ends_of_an_interval(start, end, outcomes):
    issues = time_findings(between(point(start), point(end)))
    assert [(item.path, item.outcome) for item in issues] == [("$.decision_time.value", outcome) for outcome in outcomes]


@pytest.mark.parametrize("start, end", [
    (("2030-04-01T09:00:10Z",), ("2030-04-01T09:00:30Z", "UTC", "minute")),  # must not pass
    (("2030-04-01T09:00:30Z", "UTC", "minute"), ("2030-04-01T09:00:10Z",))], ids=["not a pass", "not an error"])
def test_time_1_does_not_trust_digits_below_the_stated_precision(start, end):
    issues = time_findings(between(point(*start), point(*end)))
    assert places(issues) == [(NOT_MONTHLY, "$.decision_time.value", "indeterminate")]


@pytest.mark.parametrize("start, end, inclusive, outcomes", [
    ("2030-04-01", "2030-04-01", (True, True), []), ("2030-04-01", "2030-04-01", (True, False), ["error"]),
    ("2030-04-01", "2030-04-01", (False, True), ["error"]), ("2030-04-01", "2030-04-01", (False, False), ["error"]),
    ("2030-04-01T09:00:00Z", "2030-04-01T09:00:00Z", (True, False), ["error"]),
    # Two days or months that touch have nothing between them.
    ("2030-04-01", "2030-04-02", (False, False), ["error"]), ("2030-03", "2030-04-01", (False, False), ["error"]),
    ("2030-04-01", "2030-04-02", (True, False), []), ("2030-04-01", "2030-04-02", (False, True), []),
    ("2030-04-01", "2030-04-03", (False, False), []),
    ("2030-04-01T09:00:00Z", "2030-04-01T09:00:01Z", (False, False), [])])
def test_time_1_refuses_an_empty_interval(start, end, inclusive, outcomes):
    value = {"form": "interval", "start": {"limit": point(start), "inclusive": inclusive[0]},
             "end": {"limit": point(end), "inclusive": inclusive[1]}}
    issues = time_findings(value)
    assert [(item.path, item.outcome, item.reason) for item in issues] == [
        ("$.decision_time.value", outcome, "the interval is empty") for outcome in outcomes]


@pytest.mark.parametrize("zones", [("?", "?"), ("?", "UTC"), ("UTC", "?")], ids=["both", "start", "end"])
def test_time_1_does_not_call_touching_days_empty_when_a_zone_is_unknown(zones):
    value = {"form": "interval", "start": {"limit": point("2030-04-01", zones[0]), "inclusive": False},
             "end": {"limit": point("2030-04-02", zones[1]), "inclusive": False}}
    assert [item.outcome for item in time_findings(value)] == ["indeterminate"]


def test_time_1_refuses_an_empty_interval_between_two_identical_rules():
    value = {"form": "interval", "start": limit(rule_point(36)), "end": {"limit": rule_point(36), "inclusive": False}}
    assert [item.outcome for item in time_findings(value)] == ["error"]


def test_time_1_accepts_a_reporting_period_of_one_day():
    period = {"form": "reporting_period", "first_day": point("2030-04-01"), "last_day": point("2030-04-01")}
    record = edited(CLAIM, {"/statement/value": period, "/dimension": "observation"})
    record.pop("direct_access_support", None)
    assert [item for item in semantics.check([record]) if item.rule == "TIME-1"] == []


@pytest.mark.parametrize("last, outcome", [
    ("2030-04-04", None), ("2030-04-03", "indeterminate"), ("2030-04-01", "indeterminate"), ("2030-03-30", "indeterminate"),
    ("2030-03-29", "error")])
def test_time_1_orders_a_reporting_period_with_an_unknown_zone(last, outcome):
    period = {"form": "reporting_period", "first_day": point("2030-04-01", "?"), "last_day": point(last, "?")}
    record = edited(CLAIM, {"/statement/value": period, "/dimension": "observation"})
    record.pop("direct_access_support", None)
    issues = [item for item in semantics.check([record]) if item.rule == "TIME-1"]
    assert places(issues) == ([(CLAIM, "$.statement.value", outcome)] if outcome else [])


def rule_point(amount, unit="calendar_month", field=FIELD, where="?"):
    location = RECORDS[BRIDGECREST]["monthly_period"]["established_at"]
    return {"granularity": "rule", "base_field": ref(RECORDS[field]), "result_granularity": "day", "zone": zone(where),
            "shift": {"amount": amount, "unit": unit, "month_end_rule": "last_valid_day"}, "rule": "Invented.",
            "established_at": location}


@pytest.mark.parametrize("start, end, expected", [
    ((0,), (36,), "before"), ((36,), (0,), "after"), ((3,), (3,), "same"), ((0, "calendar_day"), (1,), "before"),
    ((0, "calendar_day"), (2, "calendar_day"), None), ((0, "calendar_day"), (3, "calendar_day"), "before"),
    ((0, "calendar_day", FIELD, "UTC"), (1, "calendar_day", FIELD, "UTC"), "before"),
    ((30, "calendar_day"), (1,), None), ((0,), (36, "calendar_month", "ftc:source-field:uci-350.limit-bal"), None)])
def test_two_calendar_rules_are_ordered_only_from_the_same_field(start, end, expected):
    assert semantics.order(rule_point(*start), rule_point(*end)) == expected


@pytest.mark.parametrize("amounts, where, expected", [
    ((0, 1), "?", None), ((0, 2), "?", "before"), ((36, 0), "?", "after"), ((0, 1), "UTC", "before")])
def test_rules_that_give_months_in_an_unknown_zone_are_ordered_like_such_months(amounts, where, expected):
    first, second = (rule_point(amount, where=where) | {"result_granularity": "month"} for amount in amounts)
    assert semantics.order(first, second) == expected


@pytest.mark.parametrize("amounts, expected", [((1, 2), None), ((1, 1), None), ((0, 1), "before")])
def test_month_shifts_with_another_month_end_rule_have_no_order(amounts, expected):
    first, second = map(rule_point, amounts)
    first["shift"]["month_end_rule"] = "not_used"  # matters only when the shift really moves the date
    assert semantics.order(first, second) == expected


def test_day_shifts_do_not_depend_on_the_month_end_rule():
    first, second = rule_point(1, "calendar_day"), rule_point(5, "calendar_day")
    first["shift"]["month_end_rule"] = "not_used"
    assert semantics.order(first, second) == "before"


def test_calendar_rules_with_another_zone_or_another_kind_of_result_have_no_order():
    assert semantics.order(rule_point(0, where="UTC"), rule_point(36, where="Europe/Berlin")) is None
    assert semantics.order(rule_point(0), rule_point(36) | {"result_granularity": "month"}) is None


def test_days_say_nothing_certain_about_the_month_that_a_rule_gives():
    first, second = (rule_point(days, "calendar_day", where="UTC") | {"result_granularity": "month"} for days in (0, 60))
    assert semantics.order(first, second) is None


def test_time_1_checks_the_zone_of_a_calendar_rule():
    issues = time_findings(between(rule_point(0, where="Mars/Olympus"), rule_point(36, where="Mars/Olympus")))
    assert [(item.path, item.outcome) for item in issues] == [
        (f"$.decision_time.value.{end}.limit.zone", "error") for end in ("end", "start")]


def test_a_calendar_rule_has_no_order_with_a_date():
    assert semantics.order(rule_point(0), point("2030-04-01")) is None


# CTX-1 and CTX-2

MONTHLY = [record["record_id"] for record in APPROVED if "monthly_period" in record]


def test_ctx_1_accepts_the_six_approved_monthly_contexts():
    assert len(MONTHLY) == 6 and found("CTX-1") == []


def test_ctx_1_refuses_a_second_context_for_the_same_question_party_channel_and_months():
    copied = renamed(BRIDGECREST, "auto.copy")
    assert places(found("CTX-1", add=[copied])) == [
        (record_id, "$.monthly_period", "error") for record_id in ("ftc:decision-context:auto.copy", BRIDGECREST)]


@pytest.mark.parametrize("changes", [
    {"/monthly_period/scored_after_filing_day": "2026-07-16"}, {"/monthly_period/input_month": "2026-05"},
    {"/question": "Another question?"}, {"/accessing_party/value/party_class": "another-party"},
    {"/access_channel/value/channel_id": "another-channel"},
    {"/monthly_period/result_month": "2026-09", "/outcome_window/value/in/value": "2026-09"}],
    ids=["day", "input month", "question", "party", "channel", "result month"])
def test_ctx_1_accepts_contexts_that_differ(changes):
    copied = edited(BRIDGECREST, changes, record_id="ftc:decision-context:auto.copy")
    assert found("CTX-1", add=[copied]) == []


def test_ctx_1_accepts_a_later_version_of_a_monthly_context():
    later = edited(BRIDGECREST, record_version=2, supersedes=supersedes(RECORDS[BRIDGECREST]))
    assert found("CTX-1", add=[later]) == []


def test_ctx_1_refuses_a_result_month_outside_the_window():
    record = edited(BRIDGECREST, {"/monthly_period/result_month": "2026-09"})
    assert places(found("CTX-1", record)) == [(BRIDGECREST, "$.monthly_period.result_month", "error")]


AUTO_USAGE = "ftc:feature-usage:auto-transfer.logistic.zero-filled"
AUTO_ASSESSMENT = "ftc:assessment:auto.zero-filled.availability"
NOT_MONTHLY = "ftc:decision-context:example.decision"


def test_ctx_2_accepts_the_approved_auto_usages_and_assessments():
    assert found("CTX-2") == []


@pytest.mark.parametrize("record_id", [AUTO_USAGE, AUTO_ASSESSMENT])
def test_ctx_2_refuses_an_auto_record_with_another_kind_of_context(record_id):
    record = edited(record_id, decision_context=ref(RECORDS[NOT_MONTHLY]))
    assert (record_id, "$.decision_context", "error") in places(found("CTX-2", record))


def test_ctx_2_refuses_an_auto_usage_without_a_context():
    record = edited(AUTO_USAGE)
    del record["decision_context"]
    assert (AUTO_USAGE, "$", "error") in places(found("CTX-2", record))


def test_ctx_2_reaches_an_assessment_through_its_usage():
    leakage = "ftc:assessment:auto.zero-filled.leakage"
    assert "decision_context" not in RECORDS[leakage]
    usage = edited(AUTO_USAGE, decision_context=ref(RECORDS[NOT_MONTHLY]))
    assert places(found("CTX-2", usage)) == [(leakage, "$", "error"), (AUTO_USAGE, "$.decision_context", "error")]


def test_ctx_2_reaches_auto_data_through_a_learned_step():
    usage = "ftc:feature-usage:uci.baseline.limit-bal-standardized"
    scaler = edited(SCALER, inputs=[ref(RECORDS["ftc:source-field:bridgecrest.currentdelinquencystatus"])])
    assert (usage, "$.decision_context", "error") in places(found("CTX-2", scaler))


def test_ctx_2_leaves_usages_of_other_data_alone():
    others = [r for r in APPROVED if r["record_type"] == "feature-usage" and "auto" not in r["record_id"]]
    assert len(others) == 8 and not {item.record for item in found("CTX-2")} & {r["record_id"] for r in others}


# LOC-1

FILES = {
    "docs/notes.txt": b"one\ntwo\nthree", "docs/windows.txt": b"one\r\ntwo\r\n", "docs/empty.txt": b"",
    "reports/broken.json": b"{", "reports/data.json": json.dumps({
        "a/b": [{"x": 1.5}], "m~n": 5, "": 7, "~1": 3, "day": "2026-08-01", "filed": "2026-09-15",
        "runs": [{"anchor": "2026-06", "scored_after": "2026-07-15", "outcome": "2026-08", "labels_filed": "2026-09-15"},
                 {"anchor": "2026-07", "scored_after": "2026-08-17", "outcome": "2026-09", "labels_filed": "2026-10-15"}],
        "file": {"sha256": "ab" * 32}, "other": {"sha256": "cd" * 32}, "secret": "do-not-print"}).encode()}


def git(folder, *arguments):
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    environment |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
    for role in ("AUTHOR", "COMMITTER"):
        environment |= {f"GIT_{role}_NAME": "Test", f"GIT_{role}_EMAIL": "test@example.invalid"}
    return subprocess.run(["git", "-C", str(folder), "-c", "core.autocrlf=false", *arguments], env=environment, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    folder = tmp_path_factory.mktemp("repo")
    git(folder, "init", "-q")
    for name, data in FILES.items():
        (folder / name).parent.mkdir(exist_ok=True)
        (folder / name).write_bytes(data)
    git(folder, "add", ".")
    git(folder, "commit", "-q", "-m", "first")
    return folder


def location(repo, path="docs/notes.txt", **fields):
    data = FILES.get(path, b"")
    where = {"commit": git(repo, "rev-parse", "HEAD"), "path": path, "file_sha256": hashlib.sha256(data).hexdigest()} | fields
    return where if {"lines", "json_pointer"} & set(where) else where | {"lines": {"start": 1, "end": 1}}


def outcomes(repo, *locations, structure=True):
    """What LOC-1 says about each location of one derivation."""
    record = edited(DERIVATION, established_at=list(locations))
    assert (catalog.structural_issues(SCHEMAS, record) == []) is structure
    issues = [item for item in semantics.check([record], repo) if item.rule == "LOC-1" and "established_at" in item.path]
    assert [item.path for item in issues] == [f"$.established_at[{n}]" for n in range(len(locations))]
    return [item.outcome for item in issues]


@pytest.mark.parametrize("path, start, end, outcome", [
    ("docs/notes.txt", 1, 3, "human_check"), ("docs/notes.txt", 3, 3, "human_check"), ("docs/notes.txt", 1, 4, "error"),
    ("docs/notes.txt", 3, 2, "error"), ("docs/windows.txt", 2, 2, "human_check"), ("docs/windows.txt", 3, 3, "error"),
    ("docs/empty.txt", 1, 1, "error")])
def test_loc_1_checks_the_lines(repo, path, start, end, outcome):
    # Existing lines are never a pass on their own: only a person can say whether they support the record.
    assert outcomes(repo, location(repo, path, lines={"start": start, "end": end})) == [outcome]


@pytest.mark.parametrize("pointer, outcome", [
    ("/a~1b/0/x", "human_check"), ("/m~0n", "human_check"), ("/", "human_check"), ("/~01", "human_check"),
    ("/a~1b/1", "error"), ("/a~1b/00", "error"), ("/a~1b/-", "error"), ("/a~1b/x", "error"),
    ("/missing", "error"), ("/m~0n/0", "error")])
def test_loc_1_follows_the_json_pointer(repo, pointer, outcome):
    assert outcomes(repo, location(repo, "reports/data.json", json_pointer=pointer)) == [outcome]


def test_loc_1_refuses_a_pointer_into_a_file_that_is_not_json(repo):
    assert outcomes(repo, location(repo, "reports/broken.json", json_pointer="/a"), location(repo, json_pointer="/a")) == [
        "error", "error"]


def test_loc_1_checks_lines_and_pointer_together(repo):
    both = location(repo, "reports/data.json", json_pointer="/day", lines={"start": 2, "end": 1})
    assert outcomes(repo, both) == ["error"]


def test_loc_1_refuses_another_file_hash(repo):
    assert outcomes(repo, location(repo, file_sha256="ab" * 32)) == ["error"]


def test_loc_1_hashes_the_committed_bytes_and_not_the_working_copy(repo):
    where = location(repo)
    (repo / "docs/notes.txt").write_bytes(b"changed and not committed")
    try:
        assert outcomes(repo, where) == ["human_check"]
        assert outcomes(repo, where | {"file_sha256": hashlib.sha256(b"changed and not committed").hexdigest()}) == ["error"]
    finally:
        (repo / "docs/notes.txt").write_bytes(FILES["docs/notes.txt"])


def test_loc_1_does_not_check_what_this_copy_lacks(repo):
    assert outcomes(repo, location(repo, commit="ab" * 20), location(repo, "docs/missing.txt")) == ["not_checked"] * 2


def test_loc_1_refuses_a_folder_and_an_object_that_is_no_commit(repo):
    folder = location(repo, "docs")
    tree, blob = (location(repo, commit=git(repo, "rev-parse", name)) for name in ("HEAD^{tree}", "HEAD:docs/notes.txt"))
    assert outcomes(repo, folder, tree, blob) == ["error"] * 3


@pytest.mark.parametrize("fields", [
    {"commit": "HEAD"}, {"commit": "ab" * 20 + "\n"}, {"commit": "--help"}, {"commit": ""}, {"path": "../outside"},
    {"path": "docs/notes.txt\nHEAD"}, {"path": "/etc/passwd"}, {"path": ""}])
def test_loc_1_refuses_a_malformed_reference_without_an_exception(repo, fields):
    assert outcomes(repo, location(repo) | fields, structure=False) == ["error"]


@pytest.mark.parametrize("path", ["artifacts/detail.json", "Data/Raw/loans.csv", "data/processed/x.json"])
def test_loc_1_never_reads_a_protected_path(repo, path, monkeypatch):
    asked = []
    monkeypatch.setattr(semantics, "git_objects", lambda repository, names: asked.extend(names) or {})
    assert outcomes(repo, location(repo, path), structure=False) == ["error"]
    assert not any(path in name for name in asked)


@pytest.mark.parametrize("broken", ["no repository given", "not a repository", "no git"])
def test_loc_1_without_usable_git_is_not_checked(repo, broken, tmp_path, monkeypatch):
    where = location(repo)
    if broken == "no git":
        monkeypatch.setenv("PATH", str(tmp_path))
    assert outcomes({"no repository given": None, "not a repository": tmp_path, "no git": repo}[broken], where) == ["not_checked"]


def test_loc_1_asks_the_given_repository_whatever_the_environment_says(repo, tmp_path, monkeypatch):
    git(tmp_path, "init", "-q")
    where = location(repo)
    monkeypatch.setenv("GIT_DIR", str(tmp_path / ".git"))
    assert outcomes(repo, where) == ["human_check"]


def test_loc_1_does_not_ask_a_repository_around_the_given_folder(repo):
    assert outcomes(repo / "docs", location(repo)) == ["not_checked"]


def test_loc_1_ignores_replacement_objects(tmp_path):
    git(tmp_path, "init", "-q")
    (tmp_path / "a.txt").write_bytes(b"real\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "first")
    real = git(tmp_path, "rev-parse", "HEAD:a.txt")
    (tmp_path / "b.txt").write_bytes(b"fake\n")
    git(tmp_path, "replace", real, git(tmp_path, "hash-object", "-w", "b.txt"))
    where = location(tmp_path, "a.txt", file_sha256=hashlib.sha256(b"real\n").hexdigest())
    assert outcomes(tmp_path, where) == ["human_check"]


def test_loc_1_does_not_fetch_a_missing_object(repo, tmp_path):
    git(repo, "config", "uploadpack.allowFilter", "true")
    git(tmp_path, "clone", "-q", "--no-checkout", "--filter=blob:none", repo.as_uri(), "partial")
    partial = tmp_path / "partial"
    before = git(partial, "count-objects", "-v")
    assert outcomes(partial, location(repo)) == ["not_checked"]
    assert git(partial, "count-objects", "-v") == before


def test_loc_1_leaves_the_repository_as_it_was(repo):
    def state():
        return {path: (path.stat().st_mtime_ns, path.read_bytes()) for path in repo.rglob("*") if path.is_file()}
    before = state()
    outcomes(repo, location(repo))
    assert state() == before


def cited(repo, record_id, pointer, value_at, value, json_pointer):
    """LOC-1 outcomes at one place of a record whose source is a pointer into data.json."""
    where = location(repo, "reports/data.json", json_pointer=json_pointer)
    record = edited(record_id, {value_at: value} | ({pointer: where} if pointer else {}))
    assert catalog.structural_issues(SCHEMAS, record) == []
    place = "$" + "".join(f"[{key}]" if key.isdigit() else f".{key}" for key in pointer.split("/")[1:])
    return [item.outcome for item in semantics.check([record], repo) if item.rule == "LOC-1" and item.path == place]


@pytest.mark.parametrize("value, json_pointer, expected", [
    ("2026-08", "/runs/0/outcome", []), ("2026-08", "/runs/1/outcome", ["error"]), ("2026-08", "/runs/0", ["human_check"]),
    ("2026-10", "/runs/0", ["human_check"]), ("2026-08", "/secret", ["human_check"]), ("2026-08", "/day", ["human_check"])])
def test_loc_1_compares_a_month_with_the_one_at_the_pointer(repo, value, json_pointer, expected):
    assert cited(repo, BRIDGECREST, "/outcome_window/source/repository", "/outcome_window/value/in/value", value,
                 json_pointer) == expected


def test_loc_1_does_not_take_a_value_from_any_key_of_an_object(repo):
    # 2026-07-15 is the day of scored_after there, not the day on which the labels were filed.
    assert cited(repo, BRIDGECREST, "/label_observation/time/source/repository", "/label_observation/time/value/on/value",
                 "2026-07-15", "/runs/0") == ["human_check"]


def test_loc_1_compares_the_day_and_months_of_a_monthly_context(repo):
    def outcome(day, json_pointer):
        return cited(repo, BRIDGECREST, "/monthly_period/established_at", "/monthly_period/scored_after_filing_day", day,
                     json_pointer)
    assert outcome("2026-07-15", "/runs/0") == []
    assert outcome("2026-07-16", "/runs/0") == ["error"]
    assert outcome("2026-07-15", "/runs/1") == ["error"]
    assert outcome("2026-07-15", "/file") == ["human_check"]


def test_loc_1_compares_the_hash_of_a_release_with_its_pinned_entry(repo):
    def outcome(sha256, json_pointer):
        return cited(repo, "ftc:source-release:bridgecrest-2024-1.2026-06", "/pinned_at/0", "/sha256", sha256, json_pointer)
    assert outcome("ab" * 32, "/file") == [] and outcome("ab" * 32, "/file/sha256") == []
    assert outcome("ab" * 32, "/other") == ["error"] and outcome("ab" * 32, "/other/sha256") == ["error"]
    assert outcome("ab" * 32, "/day") == ["human_check"]


def test_loc_1_accepts_the_hash_of_the_cited_file_itself(repo):
    def outcome(sha256):
        return cited(repo, "ftc:evidence-record:auto.declared-filing", "/content_sha256/source/repository",
                     "/content_sha256/value", sha256, "/secret")
    assert outcome(hashlib.sha256(FILES["reports/data.json"]).hexdigest()) == [] and outcome("ab" * 32) == ["human_check"]


COMMITS = {node["commit"] for record in RECORDS.values() for _, node in semantics.nodes(record) if "commit" in node}


def test_loc_1_finds_every_location_of_the_fixtures():
    missing = [sha for sha in sorted(COMMITS) if subprocess.run(
        ["git", "-C", str(ROOT), "cat-file", "-e", sha], capture_output=True).returncode]
    if missing:
        pytest.skip("this copy of the repository lacks a commit that the fixtures cite, so LOC-1 cannot be checked here")
    assert {item.outcome for item in found("LOC-1", repository=ROOT)} == {"human_check"}


# The approved cases and the command line

def changed(case):
    record = edited(case["base"])
    for change in case["changes"]:
        *parents, last = [int(name) if name.isdigit() else name for name in change["path"].split("/")[1:]]
        node = record
        for name in parents:
            node = node[name]
        if change["op"] == "remove":
            del node[last]
        else:
            node[last] = copy.deepcopy(change["value"])
    return record


OPEN = [case for case in CASES if case.get("open_semantic_rule") in ("CTX-1", "SRC-1")]


@pytest.mark.parametrize("case", OPEN, ids=lambda case: case["name"])
def test_an_open_case_is_now_refused_by_the_rule_it_names(case):
    assert {(item.record, item.outcome) for item in found(case["open_semantic_rule"], changed(case))} == {(case["base"], "error")}


def test_both_open_cases_of_this_phase_are_covered():
    assert sorted(case["open_semantic_rule"] for case in OPEN) == ["CTX-1", "SRC-1"]


def test_only_the_approved_rules_exist():
    names = {rule.__name__.upper().replace("_", "-") for rule in semantics.RULES} | {"LOC-1"}
    assert names == {"ID-1", "REF-1", "REF-2", "SRC-1", "SRC-2", "SUP-1", "DER-1", "TIME-1", "CTX-1", "CTX-2", "LOC-1"}


def test_findings_do_not_depend_on_the_order_of_the_records():
    copies = [edited(BRIDGECREST, record_id=f"ftc:decision-context:auto.{name}") for name in "abc"]
    records = [*APPROVED, *copies, edited(UCI_FIELD, data_source=ref(RECORDS["ftc:data-source:sba-7a"])), edited(SOURCE)]
    issues = semantics.check(records)
    assert issues == semantics.check(records[::-1]) and len(issues) > 18


@pytest.mark.parametrize("outcome, passes", [
    ("error", False), ("not_established", False), ("indeterminate", False), ("not_checked", False), ("human_check", True)])
def test_every_outcome_but_human_check_fails_the_catalog(outcome, passes):
    finding = semantics.Finding(SOURCE, "$", "ID-1", outcome, "Invented.")
    assert semantics.is_consistent([finding]) is passes and semantics.is_consistent([])


def run(*files, repository=ROOT):
    command = [sys.executable, "-B", str(ROOT / "benchmarks/feature_timing_semantics.py"), "--repository", str(repository)]
    return subprocess.run([*command, *map(str, files)], capture_output=True, text=True, encoding="utf-8")


VALID = sorted((FIXTURES / "valid").glob("*.json"))
LINKS = FIXTURES / "synthetic/phase-2a-link-targets.json"


def written(tmp_path, *records):
    path = tmp_path / "records.json"
    path.write_text(json.dumps({"records": records}), encoding="utf-8")
    return path


def test_the_command_reads_all_files_as_one_catalog(tmp_path):
    alone = run(*VALID, repository=tmp_path)
    assert alone.returncode == 1 and alone.stderr.count(": REF-1: error: ") == 18
    assert run(*VALID, LINKS, repository=tmp_path).stderr.count("REF-1") == 0
    assert "ID-1: error" in run(LINKS, LINKS, repository=tmp_path).stderr


def test_the_command_does_not_succeed_when_a_location_was_not_checked(tmp_path):
    result = run(*VALID, LINKS, repository=tmp_path)
    assert result.returncode == 1 and "LOC-1: not_checked" in result.stderr and "consistent" not in result.stdout


def test_the_command_succeeds_without_calling_open_questions_a_pass(tmp_path):
    result = run(written(tmp_path, RECORDS[SOURCE]), repository=tmp_path)
    assert result.returncode == 0 and "1 record" in result.stdout
    assert "no statement about leakage, availability, model validity or human review" in result.stdout


def test_the_command_lists_what_a_person_has_to_check(repo, tmp_path):
    record = edited("ftc:source-release:example.release-1", pinned_at=[location(repo)])
    data = edited(SOURCE)
    result = run(written(tmp_path, record, data), repository=repo)
    assert result.returncode == 0 and "LOC-1: human_check" in result.stdout and "1 place needs a person" in result.stdout


def test_the_command_stops_at_the_structure(tmp_path):
    result = run(written(tmp_path, edited(SOURCE, publisher=5), edited(SOURCE)))
    assert result.returncode == 1 and "$.publisher: type" in result.stderr and "ID-1" not in result.stderr
    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    assert run(broken).returncode == 1 and run(tmp_path / "missing.json").returncode == 1


def test_messages_hold_no_values(repo, tmp_path):
    secret = "do-not-print"
    where = location(repo, "reports/data.json", json_pointer="/secret/x")
    record = edited(CLAIM, notes=secret, scope=secret)
    rule = edited(DERIVATION, rule=secret, established_at=[where])
    result = run(written(tmp_path, record, record, rule), repository=repo)
    assert result.returncode == 1 and secret not in result.stdout + result.stderr
