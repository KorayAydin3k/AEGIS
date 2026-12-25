"""Structure of the Feature Timing Catalog: strict JSON, record hashes, offline schemas and the approved fixtures.

Meaning is out of scope. Reviewer independence, dates in order, references between records and the other semantic rules
are not implemented, so a record that passes here is well-formed and nothing more.
"""
import copy
import hashlib
import json
import shutil
import socket
import struct
import subprocess
import sys
import urllib.request
from collections import Counter
from pathlib import Path

import pytest
import rfc8785
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "catalog/feature-timing/fixtures"
sys.path.insert(0, str(ROOT / "benchmarks"))
import feature_timing_catalog as catalog  # noqa: E402

# Strict JSON


def test_parsing_keeps_array_order_and_unicode_as_written():
    text = ('{"list": [3, 1, 2], "composed": "\u00f6", "decomposed": "o\u0308", '
            '"ad": "\u0130\u0131\u015f\u011f", "x": [null, true, false]}')
    parsed = catalog.parse_json(text.encode())
    assert parsed == {"list": [3, 1, 2], "composed": "\u00f6", "decomposed": "o\u0308", "ad": "\u0130\u0131\u015f\u011f",
                      "x": [None, True, False]}


@pytest.mark.parametrize("number", [0, 1, -1, 2**53 - 1, 1 - 2**53])
def test_parsing_accepts_safe_integers(number):
    assert catalog.parse_json(b"[%d]" % number) == [number]


@pytest.mark.parametrize("data, reason", [
    (b'\xef\xbb\xbf{"a": 1}', "byte order mark"),
    (b'{"a": "PRIVATE\xff"}', "UTF-8"),
    (b'{"a": "\xed\xa0\x80"}', "UTF-8"),  # a surrogate written as raw bytes
    (b'{"PRIVATE": 1, "PRIVATE": 2}', "repeats a key"),
    (b'{"a": [{"PRIVATE": 1, "PRIVATE": 1}]}', "repeats a key"),
    (b'{"a": 1, "\\u0061": 2}', "repeats a key"),
    (b"[NaN]", "NaN or Infinity"),
    (b"[Infinity]", "NaN or Infinity"),
    (b"[-Infinity]", "NaN or Infinity"),
    (b'["\\ud800"]', "surrogate"),
    (b'["\\udc00\\ud800"]', "surrogate"),
    (b'{"\\ud800": 1}', "surrogate"),
    (b"[1.0]", "decimal or exponent"),
    (b"[1e0]", "decimal or exponent"),
    (b"[1E400]", "decimal or exponent"),
    (b"[9007199254740992]", "safe integer"),
    (b"[-9007199254740992]", "safe integer"),
    (b"[" + b"9" * 5000 + b"]", "safe integer"),
    (b'{"a": PRIVATE}', "line 1 column 7"),
    (b'{"a": 1} PRIVATE', "line 1 column 10"),
    (b'["\\PRIVATE"]', "line 1 column 3"),
    (b"", "line 1 column 1"),
    (b"[" * 200_000, "nested too deeply"),
], ids=lambda value: repr(value)[:30])
def test_parsing_rejects_unsafe_json_without_showing_it(data, reason):
    with pytest.raises(catalog.CatalogError, match=reason) as caught:
        catalog.parse_json(data)
    assert "PRIVATE" not in str(caught.value) and "9007199254740992" not in str(caught.value)
    assert caught.value.__context__ is None or caught.value.__suppress_context__  # a traceback must not carry the text either


def test_parsing_accepts_a_surrogate_pair():
    assert catalog.parse_json(b'["\\ud83d\\ude00"]') == ["\U0001f600"]


# Canonical JSON

def jcs(name):
    return json.loads((FIXTURES / "jcs" / name).read_bytes())


def digest(data):
    return hashlib.sha256(data).hexdigest()


@pytest.mark.parametrize("vector", jcs("rfc8785-vectors.json")["documents"] + jcs("project-vectors.json")["vectors"],
                         ids=lambda vector: vector["id"])
def test_rfc8785_package_matches_the_published_and_approved_documents(vector):
    canonical = rfc8785.dumps(json.loads(vector["input"]))
    assert canonical == vector["canonical"].encode() and digest(canonical) == vector["sha256"]


@pytest.mark.parametrize("number", jcs("rfc8785-vectors.json")["numbers"], ids=lambda number: number["ieee754"])
def test_rfc8785_package_matches_the_published_numbers(number):
    [value] = struct.unpack(">d", bytes.fromhex(number["ieee754"]))
    assert rfc8785.dumps(value) == number["canonical"].encode()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf"), 2**53, -(2**53)])
def test_rfc8785_package_refuses_numbers_without_a_canonical_form(value):
    with pytest.raises(rfc8785.CanonicalizationError):
        rfc8785.dumps(value)


@pytest.mark.parametrize("vector", [v for v in jcs("project-vectors.json")["vectors"] if v["id"] != "rfc-numbers"],
                         ids=lambda vector: vector["id"])
def test_canonical_bytes_match_the_approved_vectors(vector):
    canonical = catalog.canonical_bytes(catalog.parse_json(vector["input"].encode()))
    assert canonical == vector["canonical"].encode() and digest(canonical) == vector["sha256"]


def test_canonical_bytes_ignore_property_order_and_keep_array_order():
    assert catalog.canonical_bytes({"b": {"d": 1, "c": 2}, "a": 3}) == catalog.canonical_bytes({"a": 3, "b": {"c": 2, "d": 1}})
    assert catalog.canonical_bytes([1, 2]) != catalog.canonical_bytes([2, 1])


@pytest.mark.parametrize("value", [1.0, 0.5, float("nan"), 2**53, "\ud800", {"\ud800": 1}, {1: "a"}, ("a",), {"a": [{"b": 1.0}]}],
                         ids=ascii)
def test_canonical_bytes_refuse_what_the_parser_refuses(value):
    with pytest.raises(catalog.CatalogError) as caught:
        catalog.canonical_bytes(value)
    assert "9007199254740992" not in str(caught.value)


# Schema loading

SCHEMAS = ROOT / "catalog/feature-timing/schemas/0.1.1"
BASE = "https://aegis.invalid/ftc/0.1.1/"
RECORD_TYPES = {"data-source", "source-release", "source-field", "semantic-claim", "canonical-concept", "derivation",
                "derived-feature", "feature-usage", "decision-context", "temporal-claim", "evidence-record", "assessment",
                "reassessment-trigger", "learned-transformation", "review-record"}


@pytest.fixture(autouse=True)
def network(monkeypatch):
    """Refuse and record every attempt to resolve a host or open a connection."""
    attempts = []

    def refuse(*args, **kwargs):
        attempts.append(args)
        raise OSError("network access in a catalog test")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    yield attempts
    assert not attempts


def test_the_network_guard_sees_a_download(network):
    with pytest.raises(OSError):
        urllib.request.urlopen("https://aegis.invalid/ftc/0.1.1/record.schema.json", timeout=1)
    assert network
    network.clear()


@pytest.fixture(scope="module")
def schemas():
    return catalog.load_schemas()


def references(node):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from [value] if key == "$ref" else references(value)
    elif isinstance(node, list):
        for item in node:
            yield from references(item)


def test_the_manifest_lists_the_nineteen_schemas_with_their_hashes():
    manifest = json.loads((SCHEMAS / "manifest.json").read_bytes())
    names = {f"{name}.schema.json" for name in RECORD_TYPES | {"common", "time", "record", "record-set"}}
    assert manifest["schema_version"] == "0.1.1" and len(manifest["schemas"]) == len(names) == 19
    assert {entry["file"] for entry in manifest["schemas"]} == names
    assert {path.name for path in SCHEMAS.iterdir()} == names | {"manifest.json"}
    for entry in manifest["schemas"]:
        data = (SCHEMAS / entry["file"]).read_bytes()
        assert entry["sha256"] == digest(data) and entry["id"] == BASE + entry["file"] == json.loads(data)["$id"]


def test_every_reference_resolves_to_a_local_schema():
    schemas = catalog.load_schemas()  # under the network guard, which the shared fixture is not
    found = [ref for path in SCHEMAS.glob("*.schema.json") for ref in references(json.loads(path.read_bytes()))]
    assert schemas.references == len(found) == 357


def rewrite(directory, name, change, restamp=True):
    """Change one schema of a copied set and, unless told otherwise, give the manifest its new hash."""
    path = directory / name
    schema = json.loads(path.read_bytes())
    change(schema)
    path.write_bytes(json.dumps(schema).encode())
    if restamp:
        rewrite_manifest(directory, lambda entry: entry.update(sha256=digest(path.read_bytes())), name)


def rewrite_manifest(directory, change, name="time.schema.json"):
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    change(next(entry for entry in manifest["schemas"] if entry["file"] == name))
    path.write_bytes(json.dumps(manifest).encode())


def drop_from_manifest(directory, name):
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["schemas"] = [entry for entry in manifest["schemas"] if entry["file"] != name]
    path.write_bytes(json.dumps(manifest).encode())


def list_twice(directory):
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["schemas"].append(manifest["schemas"][0])
    path.write_bytes(json.dumps(manifest).encode())


def drop_schema(directory, name):
    drop_from_manifest(directory, name)
    (directory / name).unlink()


def move_to_older_version(directory, name):
    """Give a schema an id of version 0.1.0, consistently in the file and in the manifest."""
    old = BASE.replace("0.1.1", "0.1.0") + name
    rewrite(directory, name, lambda schema: schema.update({"$id": old}))
    rewrite_manifest(directory, lambda entry: entry.update(id=old), name)


def reference(target):
    # A branch no record reaches, so only resolving every reference up front can notice it.
    return lambda schema: schema.update({"if": False, "then": {"$ref": target}})


TIME = "time.schema.json"


@pytest.mark.parametrize("damage, reason", [
    (lambda d: (d / "manifest.json").unlink(), "manifest.json is missing"),
    (lambda d: (d / "manifest.json").write_bytes(b"{"), "manifest.json: not JSON"),
    (lambda d: (d / "manifest.json").write_bytes(b"{}"), "manifest.json is malformed"),
    (lambda d: (d / "manifest.json").write_bytes(b'{"schema_version": "0.1.0", "schemas": []}'), "manifest.json is malformed"),
    (lambda d: (d / "manifest.json").write_bytes(b'{"schema_version": "0.1.1", "schemas": [{"file": 1}]}'),
     "manifest.json is malformed"),
    (list_twice, "listed twice"),
    (lambda d: (d / TIME).unlink(), "time.schema.json is missing"),
    (lambda d: (d / "extra.schema.json").write_bytes(b"{}"), "a file the manifest does not list"),
    (lambda d: (d / "0.1.0").mkdir(), "a file the manifest does not list"),
    (lambda d: drop_from_manifest(d, TIME), "does not list the 19 schemas"),
    (lambda d: drop_schema(d, "record-set.schema.json"), "does not list the 19 schemas"),
    (lambda d: rewrite(d, TIME, lambda s: s.update(title="x"), restamp=False), "time.schema.json does not match its SHA-256"),
    (lambda d: (d / TIME).write_bytes((d / TIME).read_bytes() + b"\n"), "time.schema.json does not match its SHA-256"),
    (lambda d: rewrite_manifest(d, lambda e: e.update(id=BASE + "common.schema.json")), "time.schema.json has the wrong id"),
    (lambda d: rewrite(d, TIME, lambda s: s.update({"$id": BASE + "common.schema.json"})), "time.schema.json has the wrong id"),
    (lambda d: rewrite(d, TIME, lambda s: s.update({"$id": BASE.replace("0.1.1", "0.1.0") + TIME})), "has the wrong id"),
    (lambda d: rewrite(d, TIME, lambda s: s.pop("$id")), "has the wrong id"),
    (lambda d: move_to_older_version(d, "record.schema.json"), "record.schema.json has the wrong id"),
    (lambda d: rewrite(d, TIME, lambda s: s.update({"$schema": "http://json-schema.org/draft-07/schema#"})), "Draft 2020-12"),
    (lambda d: rewrite(d, TIME, lambda s: s.update(type="PRIVATE")), "time.schema.json is not a valid schema"),
    (lambda d: rewrite(d, TIME, lambda s: s.update(properties={"a": {"$id": "other"}})), "an unsupported keyword"),
    (lambda d: rewrite(d, TIME, lambda s: s.update({"$dynamicRef": "#meta"})), "an unsupported keyword"),
    (lambda d: rewrite(d, TIME, lambda s: s.update(properties={"a": {"format": "email"}})), "a format without a checker"),
    (lambda d: rewrite(d, TIME, reference("missing.schema.json")), "a reference that does not resolve"),
    (lambda d: rewrite(d, TIME, reference("common.schema.json#/$defs/missing_definition")), "a reference that does not resolve"),
    (lambda d: rewrite(d, TIME, reference("../0.1.0/common.schema.json")), "a reference that does not resolve"),
    (lambda d: rewrite(d, TIME, reference("https://json-schema.org/draft/2020-12/schema")), "a reference that does not resolve"),
    (lambda d: rewrite(d, TIME, reference("https://example.invalid/other.json")), "a reference that does not resolve"),
])
def test_a_damaged_schema_set_does_not_load(tmp_path, damage, reason):
    directory = tmp_path / "0.1.1"
    shutil.copytree(SCHEMAS, directory)
    damage(directory)
    with pytest.raises(catalog.SchemaSetError, match=reason) as caught:
        catalog.load_schemas(directory)
    assert "PRIVATE" not in str(caught.value)


# Structure of records

VALID = {path.stem: json.loads(path.read_bytes())["records"] for path in sorted((FIXTURES / "valid").glob("*.json"))}
RECORDS = {record["record_id"]: record for records in VALID.values() for record in records}
CASES = json.loads((FIXTURES / "invalid/structural-cases.json").read_bytes())["cases"]


def apply(case):
    record = copy.deepcopy(RECORDS[case["base"]])
    for change in case["changes"]:
        *parents, last = [int(key) if key.isdigit() else key for key in change["path"].split("/")[1:]]
        node = record
        for key in parents:
            node = node[key]
        if change["op"] == "remove":
            del node[last]
        else:
            node[last] = copy.deepcopy(change["value"])
    return record


def test_the_fixtures_hold_the_approved_number_of_records():
    assert {name: len(records) for name, records in VALID.items()} == {"aegis-examples": 81, "synthetic-access-and-review": 8}
    assert len(RECORDS) == 89 and {record["record_type"] for record in RECORDS.values()} <= RECORD_TYPES
    assert Counter(case["structure"] for case in CASES) == {"rejected": 52, "accepted": 18}
    assert len({case["name"] for case in CASES}) == 70


def test_each_auto_scoring_period_has_its_own_decision_context():
    contexts = [record for record in RECORDS.values() if "monthly_period" in record]
    assert {tuple(context["monthly_period"][key] for key in ("scored_after_filing_day", "input_month", "result_month"))
            for context in contexts} == {
        ("2026-07-15", "2026-06", "2026-08"), ("2026-08-17", "2026-07", "2026-09"), ("2026-09-15", "2026-08", "2026-10"),
        ("2026-07-30", "2026-06", "2026-08"), ("2026-08-31", "2026-07", "2026-09"), ("2026-09-29", "2026-08", "2026-10")}
    assert len(contexts) == 6 and {context["score_time"]["state"] for context in contexts} == {"not_defined_by_study"}


@pytest.mark.parametrize("record", RECORDS.values(), ids=RECORDS)
def test_a_valid_fixture_has_no_structural_issue(schemas, record):
    assert catalog.structural_issues(schemas, record) == []


@pytest.mark.parametrize("records", VALID.values(), ids=VALID)
def test_a_valid_record_set_has_no_structural_issue(schemas, records):
    assert catalog.structural_issues(schemas, {"records": records}) == []


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["name"])
def test_a_structural_case_gives_its_approved_result(schemas, case):
    issues = catalog.structural_issues(schemas, apply(case))
    if case["structure"] == "accepted":
        assert issues == []
    else:
        assert case["issue_at"] in {issue.path for issue in issues}
        assert {issue.record for issue in issues} == {case["base"]}


CLAIM = "ftc:temporal-claim:example.balance.available"
EVIDENCE = "ftc:evidence-record:example.access-1"


def claim_at(value):
    return apply({"base": CLAIM, "changes": [{"op": "set", "path": "/statement/value/boundary/limit/value", "value": value}]})


@pytest.mark.parametrize("value, valid", [
    ("2030-03-04T14:05:00+14:00", True), ("2030-03-04T14:05:00-12:00", True), ("2030-03-04T14:05:00.123456Z", True),
    ("2030-03-04T14:05:00+14:01", False), ("2030-03-04T14:05:00-12:01", False), ("2030-03-04T14:05:00+23:59", False),
    ("2030-03-04T14:05:60Z", False), ("2030-03-04 14:05:00Z", False), ("2030-03-04t14:05:00z", False),
    ("2030-02-29T23:59:59+03:00", False), ("0000-01-01T00:00:00Z", False), ("2030-03-04T14:05:00Z\n", False),
])
def test_instants_need_a_real_calendar_day_and_an_allowed_utc_offset(schemas, value, valid):
    assert (catalog.structural_issues(schemas, claim_at(value)) == []) is valid


@pytest.mark.parametrize("value, valid", [
    ("https://example.invalid", True), ("https://example.invalid:8443/a%20b?c=d#e", True), ("https:///path", False),
    ("https://example.invalid/%zz", False), ("https://example.invalid/<a>", False), ("https://example.invalid/\u00f6", False),
    ("https://example.invalid:port/", False), ("https://user:PRIVATE@example.invalid/", False),
    ("http://example.invalid/", False), ("https://example.invalid/a b", False),
])
def test_addresses_are_well_formed_https_without_credentials(schemas, value, valid):
    record = apply({"base": EVIDENCE, "changes": [{"op": "set", "path": "/verification/external_sources/0", "value": value}]})
    issues = catalog.structural_issues(schemas, record)
    assert (issues == []) is valid
    assert valid or {issue.path for issue in issues} == {"$.verification.external_sources[0]"}


def test_all_issues_are_reported_once_in_a_fixed_order(schemas):
    record = RECORDS["ftc:data-source:uci-350"] | {"created_at": "2030-02-30T00:00:00Z", "schema_version": "0.1.0"}
    del record["publisher"], record["dataset_name"]
    issues = catalog.structural_issues(schemas, record)
    assert [(issue.path, issue.rule) for issue in issues] == [
        ("$", "required: dataset_name, publisher"),
        ("$", "unevaluatedProperties"),  # fields of an envelope that fails do not count as known, by the JSON Schema rules
        ("$.created_at", "format"), ("$.schema_version", "const")]
    assert catalog.structural_issues(schemas, dict(reversed(record.items()))) == issues


def test_array_positions_are_ordered_as_numbers(schemas):
    record = copy.deepcopy(RECORDS[EVIDENCE])
    record["limitations"] = [f"Limitation {n}." if n not in (2, 10) else f" {n}" for n in range(11)]
    assert [issue.path for issue in catalog.structural_issues(schemas, record)] == ["$.limitations[2]", "$.limitations[10]"]


def test_issues_name_places_and_never_values(schemas):
    record = copy.deepcopy(RECORDS[CLAIM])
    record |= {"PRIVATE field": "PRIVATE", "record_id": "PRIVATE", "scope": ["PRIVATE"], "prepared_by": "PRIVATE"}
    issues = catalog.structural_issues(schemas, record)
    assert {"$", "$.record_id", "$.scope", "$.prepared_by"} <= {issue.path for issue in issues}
    assert "PRIVATE" not in str(issues) and {issue.record for issue in issues} == {"record without a valid id"}


@pytest.mark.parametrize("document", [
    None, 1, "PRIVATE", [], {}, {"record_type": "PRIVATE"}, {"records": []}, {"records": "PRIVATE"}, {"records": ["PRIVATE"]},
    {"records": [], "PRIVATE": 1}])
def test_other_documents_are_rejected(schemas, document):
    issues = catalog.structural_issues(schemas, document)
    assert issues and "PRIVATE" not in str(issues)


def test_a_set_names_the_record_that_has_the_issue(schemas):
    records = [RECORDS[EVIDENCE], claim_at("2030-02-30T00:00:00Z")]
    assert {(issue.record, issue.path) for issue in catalog.structural_issues(schemas, {"records": records})} == {
        (CLAIM, "$.statement.value.boundary.limit.value")}


def test_a_set_refuses_an_exact_copy_but_cannot_see_a_reused_id(schemas):
    record = RECORDS[EVIDENCE]
    assert catalog.structural_issues(schemas, {"records": [record, record]}) == [("record set", "$.records", "uniqueItems")]
    # Unique ids are a semantic rule (ID-1) of a later phase.
    assert catalog.structural_issues(schemas, {"records": [record, record | {"scope": "Another scope."}]}) == []


# Record hashes

def test_a_record_hash_covers_every_field_and_only_the_content(schemas):
    record = RECORDS[EVIDENCE]
    expected = digest(rfc8785.dumps(record))
    assert catalog.record_sha256(schemas, record) == expected
    assert catalog.record_sha256(schemas, dict(reversed(record.items()))) == expected
    assert catalog.record_sha256(schemas, catalog.parse_json(json.dumps(record, indent=4).encode() + b"\n")) == expected
    for field, value in {"notes": "A note.", "created_at": "2030-04-01T08:00:01Z", "ai_contribution":
                         {"level": "assisted", "system": "Example", "description": "Example."}}.items():
        assert catalog.record_sha256(schemas, record | {field: value}) != expected


def test_the_hashes_stored_in_the_fixtures_are_those_of_their_records(schemas):
    pins = [pin for record in RECORDS.values() for pin in stored_pins(record)]
    assert pins
    for pin in pins:
        assert pin["record_sha256"] == catalog.record_sha256(schemas, RECORDS[pin["record_id"]])


def stored_pins(node):
    if isinstance(node, dict):
        if "record_sha256" in node:
            yield node
        node = list(node.values())
    if isinstance(node, list):
        for item in node:
            yield from stored_pins(item)


@pytest.mark.parametrize("change", [{"record_sha256": "ab" * 32}, {"record_version": 1.0}, {"record_version": 0}, {"scope": ""}])
def test_an_unusable_record_gets_no_hash(schemas, change):
    with pytest.raises(catalog.CatalogError):
        catalog.record_sha256(schemas, RECORDS[EVIDENCE] | change)


# Review findings: hardening of the loader, hashes, paths and addresses

def restamp(directory, name, change):
    rewrite(directory, name, change)
    return directory


@pytest.mark.parametrize("damage, reason", [
    (lambda d: restamp(d, "review-record.schema.json", lambda s: s["allOf"].pop()), "manifest.json is not the approved one"),
    (lambda d: (d / "manifest.json").write_bytes((d / "manifest.json").read_bytes() + b"\n"), "manifest.json is not the approved one"),
    (lambda d: change_manifest(d, lambda m: m.update(note="x")), "manifest.json has an unknown field"),
    (lambda d: rewrite_manifest(d, lambda e: e.update(status="revoked")), "manifest.json has an unknown field"),
], ids=["weakened schema with a new hash", "changed manifest bytes", "unknown field", "unknown field of an entry"])
def test_a_manifest_that_was_not_approved_does_not_load(tmp_path, damage, reason):
    directory = tmp_path / "0.1.1"
    shutil.copytree(SCHEMAS, directory)
    damage(directory)
    with pytest.raises(catalog.SchemaSetError, match=reason):
        catalog.load_schemas(directory)


def change_manifest(directory, change):
    path = directory / "manifest.json"
    manifest = json.loads(path.read_bytes())
    change(manifest)
    path.write_bytes(json.dumps(manifest).encode())


def test_a_record_and_a_record_set_have_separate_hashes(schemas):
    record = RECORDS[EVIDENCE]
    document = {"records": [record]}
    assert catalog.record_set_sha256(schemas, document) == digest(rfc8785.dumps(document))
    with pytest.raises(catalog.CatalogError, match="not a single record"):
        catalog.record_sha256(schemas, document)
    with pytest.raises(catalog.CatalogError, match="not a record set"):
        catalog.record_set_sha256(schemas, record)
    with pytest.raises(catalog.CatalogError, match="does not fit"):
        catalog.record_set_sha256(schemas, {"records": [record, record]})


@pytest.mark.parametrize("path, valid", [
    ("docs/auto-exeter.md", True), (".github/workflows/checks.yml", False), ("docs/.hidden/a..b.md", True), ("Makefile", True),
    ("data/reference/fsc45209.csv.gz", True), ("benchmarks/artifacts/x.json", True), ("artifacts-notes/x.md", True),
    ("artifacts/x.json", False), ("Artifacts/x.json", False), ("ARTIFACTS/x.json", False), ("artifacts", False),
    ("artifacts./x.json", False), ("data/raw/x.csv", False), ("data/Raw/x.csv", False), ("DATA/RAW/x.csv", False),
    ("data//raw/x.csv", False), ("data/./raw/x.csv", False), ("data/raw", False), ("data/raw./x.csv", False),
    ("data./raw/x.csv", False), ("data/processed/x.csv", False), ("data/Processed/x.csv", False), ("docs/../artifacts/x.json", False),
    ("docs/..", False), ("docs//x.md", False), ("docs/x.md/", False), ("docs/./x.md", False), ("/docs/x.md", False),
    ("C:/x.md", False), ("docs\\x.md", False), ("docs/x.md\n", False),
])
def test_a_repository_path_has_one_spelling_and_avoids_protected_folders(schemas, path, valid):
    record = apply({"base": "ftc:evidence-record:sba.term-rule",
                    "changes": [{"op": "set", "path": "/sources/0/repository/path", "value": path}]})
    issues = catalog.structural_issues(schemas, record)
    assert (issues == []) is valid
    assert valid or {issue.path for issue in issues} == {"$.sources[0].repository.path"}


@pytest.mark.parametrize("value, valid", [
    ("https://example.org:1/", True), ("https://example.org:65535/a", True), ("https://example.org/a?b=1#c", True),
    ("https://a-b.example.org", True), ("https://192.0.2.1/", True), ("https://example.org#c", True),
    ("https://example.org:0/", False), ("https://example.org:65536/", False), ("https://example.org:99999/", False),
    ("https://example.org:0443/", False), ("https://example.org:/", False), ("https://example.org/a#b#c", False),
    ("https://example.org/#[a]", False), ("https://example.org/[a]", False), ("https://.../", False), ("https://-/", False), ("https://-a.example.org/", False),
    ("https://a-.example.org/", False), ("https://a..example.org/", False), ("https://example.org./", False),
    ("https://.example.org/", False), ("https://" + "a" * 64 + ".org/", False), ("https://" + "a." * 127 + "org/", False),
    ("https://999.0.2.1/", False), ("https://192.0.2/", False),
])
def test_an_address_has_a_possible_host_and_port_and_one_fragment(value, valid):
    assert catalog.FORMATS.conforms(value, "uri") is valid


# Review findings: a computed time is not an observed one

SBA_CONTEXT = "ftc:decision-context:sba.first-disbursement"
AUTO_CONTEXT = "ftc:decision-context:auto.scored-after-2026-07-15.outcome-2026-08"
RULE_POINT = RECORDS[SBA_CONTEXT]["decision_time"]["value"]["at"]
INSTANT = RECORDS[CLAIM]["statement"]["value"]["boundary"]["limit"]
UNKNOWN_ZONE = RECORDS[AUTO_CONTEXT]["label_observation"]["time"]["value"]["on"]["zone"]
DAY = {"granularity": "day", "value": "2030-03-04", "zone": UNKNOWN_ZONE}
MONTH = {"granularity": "month", "value": "2030-03", "zone": UNKNOWN_ZONE}


def limit(point):
    return {"limit": point, "inclusive": True}


OBSERVED_TIMES = {
    "exact": {"form": "exact", "at": INSTANT}, "date_only": {"form": "date_only", "on": DAY}, "month": {"form": "month", "in": MONTH},
    "reporting_period": {"form": "reporting_period", "first_day": DAY, "last_day": DAY},
    "not_before a day": {"form": "not_before", "boundary": limit(DAY)}, "not_after an instant": {"form": "not_after", "boundary": limit(INSTANT)},
    "not_after a month": {"form": "not_after", "boundary": limit(MONTH)},
    "interval of days": {"form": "interval", "start": limit(DAY), "end": limit(DAY)}}
COMPUTED_TIMES = {
    "rule_derived": {"form": "rule_derived", "at": RULE_POINT},
    "not_before a rule": {"form": "not_before", "boundary": limit(RULE_POINT)},
    "not_after a rule": {"form": "not_after", "boundary": limit(RULE_POINT)},
    "interval from a rule": {"form": "interval", "start": limit(RULE_POINT), "end": limit(DAY)},
    "interval to a rule": {"form": "interval", "start": limit(DAY), "end": limit(RULE_POINT)}}
every_time = pytest.mark.parametrize("value, computed", [
    *((value, False) for value in OBSERVED_TIMES.values()), *((value, True) for value in COMPUTED_TIMES.values())],
    ids=[*OBSERVED_TIMES, *COMPUTED_TIMES])
SEEN_IN_A_FILING = {"kind": "label_published", "evidence": {"record_id": EVIDENCE, "record_version": 1}}


def claim(base, value, **fields):
    return copy.deepcopy(RECORDS[base]) | {"statement": {"state": "present", "value": value}} | fields


def label_claim(value, **fields):
    evidence = [{"record_id": EVIDENCE, "record_version": 1}]
    return claim("ftc:temporal-claim:sba-7a.target.label-observation", value, evidence=evidence, **fields)


@every_time
def test_a_label_claim_takes_no_computed_time(schemas, value, computed):
    issues = catalog.structural_issues(schemas, label_claim(value, label_event=SEEN_IN_A_FILING))
    assert bool(issues) is computed
    assert all(issue.path.startswith("$.statement.value") for issue in issues)


@every_time
def test_a_context_takes_no_computed_label_time(schemas, value, computed):
    context = copy.deepcopy(RECORDS[AUTO_CONTEXT])
    context["label_observation"]["time"]["value"] = value
    issues = catalog.structural_issues(schemas, context)
    assert bool(issues) is computed
    assert all(issue.path.startswith("$.label_observation.time") for issue in issues)


@every_time
def test_a_publication_claim_takes_no_computed_time(schemas, value, computed):
    issues = catalog.structural_issues(schemas, claim("ftc:temporal-claim:bridgecrest-2024-1.2026-06.publication", value))
    assert bool(issues) is computed


@every_time
def test_an_availability_claim_takes_no_computed_time(schemas, value, computed):
    record = claim(CLAIM, value, availability_basis="latest_required_input", input_claims=[{"record_id": CLAIM, "record_version": 1}],
                   subject={"record_id": "ftc:derived-feature:auto.zero-filled", "record_version": 1})
    del record["direct_access_support"]
    assert bool(catalog.structural_issues(schemas, record)) is computed


@pytest.mark.parametrize("dimension", ["observation", "effective"])
@every_time
def test_observation_and_effective_time_may_follow_a_calendar_rule(schemas, value, computed, dimension):
    record = claim("ftc:temporal-claim:bridgecrest.delinquency.observation", value, dimension=dimension)
    if dimension == "effective":
        del record["observation_event"]
    assert catalog.structural_issues(schemas, record) == []


@pytest.mark.parametrize("point, valid", [(INSTANT, True), (DAY, True), (MONTH, False), (RULE_POINT, False)],
                         ids=["instant", "day", "month", "rule"])
def test_a_direct_access_boundary_is_the_time_of_an_access(schemas, point, valid):
    record = claim(CLAIM, {"form": "not_after", "boundary": limit(point)})
    assert (catalog.structural_issues(schemas, record) == []) is valid


@pytest.mark.parametrize("event, valid", [
    (SEEN_IN_A_FILING, True), (SEEN_IN_A_FILING | {"kind": "label_observed"}, True), (None, False),
    (SEEN_IN_A_FILING | {"kind": "outcome_window_closed"}, False), (SEEN_IN_A_FILING | {"kind": "reporting_lag"}, False),
    ({"kind": "label_published"}, False),
    (SEEN_IN_A_FILING | {"evidence": {"record_id": SBA_CONTEXT, "record_version": 1}}, False),
], ids=["published", "observed", "no event", "window closed", "reporting lag", "no evidence", "a context is not evidence"])
def test_a_label_time_names_the_event_and_its_evidence(schemas, event, valid):
    record = label_claim(OBSERVED_TIMES["date_only"], **({"label_event": event} if event else {}))
    assert (catalog.structural_issues(schemas, record) == []) is valid


def test_a_label_event_belongs_to_a_known_label_time_only(schemas):
    unknown = RECORDS["ftc:temporal-claim:sba-7a.target.label-observation"] | {"label_event": SEEN_IN_A_FILING}
    other = RECORDS["ftc:temporal-claim:bridgecrest.delinquency.observation"] | {"label_event": SEEN_IN_A_FILING}
    for record in (unknown, other):
        assert [issue.path for issue in catalog.structural_issues(schemas, record)] == ["$.label_event"]


@pytest.mark.parametrize("event, valid", [
    ("label_published", True), ("label_observed", True), (None, False), ("outcome_window_closed", False), ("reporting_lag", False)])
def test_a_context_label_time_names_its_event(schemas, event, valid):
    context = copy.deepcopy(RECORDS[AUTO_CONTEXT])
    context["label_observation"].pop("event", None)
    if event:
        context["label_observation"]["event"] = event
    assert (catalog.structural_issues(schemas, context) == []) is valid


def test_a_context_without_a_label_time_names_no_event(schemas):
    context = copy.deepcopy(RECORDS[SBA_CONTEXT])
    context["label_observation"]["event"] = "label_observed"
    assert [issue.path for issue in catalog.structural_issues(schemas, context)] == ["$.label_observation.event"]


def test_a_context_label_time_does_not_rest_on_an_assumption(schemas):
    context = copy.deepcopy(RECORDS[AUTO_CONTEXT])
    context["label_observation"]["time"]["source"] = {"assumption": "The study waits two months after the window."}
    assert catalog.structural_issues(schemas, context)


def test_decision_times_and_outcome_windows_may_follow_a_calendar_rule(schemas):
    context = copy.deepcopy(RECORDS[SBA_CONTEXT])
    assert context["decision_time"]["value"]["form"] == "rule_derived"
    window = context["outcome_window"]["value"]
    assert window["end"]["limit"]["granularity"] == "rule"
    context["decision_time"]["value"] = COMPUTED_TIMES["not_after a rule"]
    context["score_time"] = copy.deepcopy(context["decision_time"])
    assert catalog.structural_issues(schemas, context) == []


# Review findings: evidence results and coverage

COVERAGE = ("full_for_stated_scope", "partial", "unknown")
RESULTS = ("all_compared_items_match", "differences_found", "inconclusive")
SOME_TEXT = {"state": "present", "value": "One item was compared again.", "source": {"assumption": "Invented example."}}


@pytest.mark.parametrize("coverage", COVERAGE)
@pytest.mark.parametrize("result", RESULTS)
@pytest.mark.parametrize("basis", ["independently_verified", "independently_checked", "reported_external_check"])
def test_only_a_complete_matching_check_counts_as_verified(schemas, basis, result, coverage):
    record = copy.deepcopy(RECORDS[EVIDENCE]) | {"basis": basis, "coverage": coverage}
    record["verification"]["result"] = result
    supports = result == "all_compared_items_match" and coverage == "full_for_stated_scope"
    assert (catalog.structural_issues(schemas, record) == []) is (basis != "independently_verified" or supports)


@pytest.mark.parametrize("basis", ["independently_verified", "independently_checked"])
@pytest.mark.parametrize("status, positive", [
    (None, False), ("none", True), ("resolved", True), ("unresolved", False), ("not_determined", False)])
def test_open_material_exceptions_prevent_verification(schemas, basis, status, positive):
    record = copy.deepcopy(RECORDS[EVIDENCE]) | {"basis": basis}
    record["verification"]["exceptions"] = SOME_TEXT
    record["verification"].pop("material_exceptions")
    if status:
        record["verification"]["material_exceptions"] = status
    assert (catalog.structural_issues(schemas, record) == []) is (positive or basis == "independently_checked")


@pytest.mark.parametrize("consistency", ["single_source", "consistent", "conflicting"])
@pytest.mark.parametrize("basis", ["independently_verified", "independently_checked"])
def test_conflicting_evidence_is_not_verified(schemas, basis, consistency):
    record = RECORDS[EVIDENCE] | {"basis": basis, "consistency": consistency}
    if consistency == "conflicting":
        record["conflicts_with"] = [{"record_id": "ftc:evidence-record:example.other", "record_version": 1}]
    valid = basis == "independently_checked" or consistency != "conflicting"
    assert (catalog.structural_issues(schemas, record) == []) is valid


@pytest.mark.parametrize("result", RESULTS)
@pytest.mark.parametrize("basis", ["independently_verified", "independently_checked", "reported_external_check"])
def test_a_confirmed_discrepancy_is_a_separate_narrow_statement(schemas, basis, result):
    record = copy.deepcopy(RECORDS[EVIDENCE]) | {"basis": basis}
    record["verification"]["result"] = result
    record["confirmed_discrepancy"] = {"statement": "One invented access time differs.", "scope": "One access log entry."}
    valid = basis == "independently_checked" and result == "differences_found"
    assert (catalog.structural_issues(schemas, record) == []) is valid


def test_verified_evidence_names_no_conflict(schemas):
    other = [{"record_id": "ftc:evidence-record:example.other", "record_version": 1}]
    assert catalog.structural_issues(schemas, RECORDS[EVIDENCE] | {"conflicts_with": other})


@pytest.mark.parametrize("field, value", [
    ("verifier", {"state": "not_investigated", "open_question": "Who checked it?"}),
    ("verified_at", {"state": "not_investigated", "open_question": "When?"}),
    ("steps", {"state": "not_investigated", "open_question": "How?"}),
    ("stored_response_sha256", {"state": "not_investigated", "open_question": "Which response?"}),
])
@pytest.mark.parametrize("basis", ["independently_verified", "independently_checked", "reported_external_check"])
def test_an_independent_check_documents_who_when_and_how(schemas, basis, field, value):
    record = copy.deepcopy(RECORDS[EVIDENCE]) | {"basis": basis}
    record["verification"][field] = value
    assert (catalog.structural_issues(schemas, record) == []) is (basis == "reported_external_check")


@pytest.mark.parametrize("basis, valid", [("independently_verified", False), ("independently_checked", False),
                                          ("repository_reproducible", False), ("declared", True), ("reported_external_check", True)])
def test_a_direct_access_without_corroboration_is_only_declared_or_reported(schemas, basis, valid):
    record = copy.deepcopy(RECORDS[EVIDENCE]) | {"basis": basis}
    record["access_observation"]["corroboration"] = {"kind": "none"}
    if basis in ("declared", "repository_reproducible"):
        del record["verification"]
    issues = catalog.structural_issues(schemas, record)
    assert [issue.path for issue in issues] == ([] if valid else ["$.access_observation.corroboration.kind"])


ASSESSMENT = "ftc:assessment:example.balance.availability"


@pytest.mark.parametrize("coverage", [*COVERAGE, "none", "held_by_authoritative_source"])
@pytest.mark.parametrize("outcome", ["supported_in_scope", "indeterminate", "not_available_through_release_and_channel",
                                     "not_established", "conflicting"])
def test_availability_is_supported_only_with_full_coverage(schemas, outcome, coverage):
    record = RECORDS[ASSESSMENT] | {"outcome": outcome, "evidence_coverage": coverage}
    if outcome != "supported_in_scope":
        del record["support"]
        record["unmet_conditions"] = ["An invented condition."]
    if outcome == "conflicting":
        record["conflicting_evidence"] = [{"record_id": f"ftc:evidence-record:example.{n}", "record_version": 1} for n in "ab"]
    allowed = COVERAGE[:1] if outcome == "supported_in_scope" else COVERAGE
    assert (catalog.structural_issues(schemas, record) == []) is (coverage in allowed)


def test_supported_availability_has_no_conflicting_evidence(schemas):
    refs = [{"record_id": f"ftc:evidence-record:example.{n}", "record_version": 1} for n in "ab"]
    issues = catalog.structural_issues(schemas, RECORDS[ASSESSMENT] | {"conflicting_evidence": refs})
    assert [issue.path for issue in issues] == ["$.conflicting_evidence"]


@pytest.mark.parametrize("coverage", COVERAGE)
@pytest.mark.parametrize("outcome", ["supported", "not_ready", "indeterminate"])
def test_readiness_is_supported_only_with_full_coverage(schemas, outcome, coverage):
    record = next(r for r in RECORDS.values() if r.get("outcome") == "not_ready")
    record = record | {"outcome": outcome, "evidence_coverage": coverage}
    assert (catalog.structural_issues(schemas, record) == []) is (outcome != "supported" or coverage == COVERAGE[0])


def coverage_example(outcome):
    """A valid record with this outcome: a fixture, or the valid counterpart among the conditional cases."""
    cases = json.loads((FIXTURES / "invalid/conditional-cases.json").read_bytes())["cases"]
    for record in [*RECORDS.values(), *(apply(case) for case in cases if case["structure"] == "accepted")]:
        if record.get("outcome") == outcome and record["record_type"] == "assessment":
            return record
    # The other outcomes need no field of their own beyond those of an assessed record.
    family, base = {"not_demonstrated": ("model_performance_impact", "demonstrated_in_scope"),
                    "no_such_use_found": ("post_decision_selection", "uses_post_decision_information"),
                    "indeterminate": ("post_decision_selection", "uses_post_decision_information"),
                    "not_observed_in_window": ("post_origination_mutability", "observed")}[outcome]
    record = coverage_example(base) | {"outcome": outcome}
    assert record["family"] == family
    record.pop("performance_test", None)
    return record


FULL, AT_LEAST_PARTIAL = COVERAGE[:1], COVERAGE[:2]


@pytest.mark.parametrize("coverage", [*COVERAGE, "none", "held_by_authoritative_source"])
@pytest.mark.parametrize("outcome, allowed", [
    ("confirmed", FULL), ("excluded", FULL), ("potential_not_proven", COVERAGE),
    ("demonstrated_in_scope", FULL), ("no_material_effect_in_stated_test", FULL), ("not_demonstrated", COVERAGE),
    ("uses_post_decision_information", AT_LEAST_PARTIAL), ("no_such_use_found", COVERAGE),
    ("observed", AT_LEAST_PARTIAL), ("not_observed_in_window", COVERAGE), ("not_determinable", COVERAGE)])
def test_each_outcome_needs_its_own_evidence_coverage(schemas, outcome, allowed, coverage):
    issues = catalog.structural_issues(schemas, coverage_example(outcome) | {"evidence_coverage": coverage})
    assert {issue.path for issue in issues} == (set() if coverage in allowed else {"$.evidence_coverage"})


# Review findings: evidence that cannot support availability. The schemas see one record at a time, so DA-1 stays open.

def access_evidence(result, **fields):
    record = copy.deepcopy(RECORDS[EVIDENCE]) | fields
    record["access_observation"]["access_result"] = result
    return record


def discrepancy_evidence(result):
    record = access_evidence(result, basis="independently_checked", confirmed_discrepancy={
        "statement": "The log shows a refusal where the study states a retrieval.", "scope": "One access log entry."})
    record["verification"]["result"] = "differences_found"
    return record


UNFIT_EVIDENCE = {
    "access denied": access_evidence("access_denied"), "only asserted": access_evidence("asserted_only"),
    "only stored": access_evidence("stored_only"), "a discrepancy": discrepancy_evidence("value_retrieved")}


@pytest.mark.parametrize("evidence", UNFIT_EVIDENCE.values(), ids=UNFIT_EVIDENCE)
def test_the_schemas_cannot_see_unfit_evidence_behind_a_supported_availability(schemas, evidence):
    """Not wanted, only recorded: rule DA-1 has to refuse this set. Change this test when that rule exists."""
    reference = {"record_id": EVIDENCE, "record_version": 1}
    assert RECORDS[CLAIM]["direct_access_support"]["evidence"] == reference
    assert RECORDS[ASSESSMENT]["outcome"] == "supported_in_scope" and RECORDS[ASSESSMENT]["evidence"] == [reference]
    records = [evidence, RECORDS[CLAIM], RECORDS[ASSESSMENT]]
    assert catalog.structural_issues(schemas, {"records": records}) == []


@pytest.mark.parametrize("evidence", [access_evidence("access_denied"), discrepancy_evidence("access_denied")],
                         ids=["verified denial", "confirmed discrepancy"])
def test_a_denied_access_may_support_a_negative_finding(schemas, evidence):
    finding = RECORDS[ASSESSMENT] | {"outcome": "not_available_through_release_and_channel",
                                     "unmet_conditions": ["The stated party was refused access."]}
    del finding["support"]
    assert catalog.structural_issues(schemas, {"records": [evidence, finding]}) == []


# Review findings: where the six auto contexts come from

BRIDGECREST = ("reports/auto-transfer.json", "docs/auto-transfer.md", "benchmarks/auto_transfer_sources.json", "/2024-1", "2006743",
               "2024-1")
EXETER = ("reports/auto-exeter.json", "docs/auto-exeter.md", "benchmarks/auto_exeter_sources.json", "", "2005087",
          "Exeter Automobile Receivables Trust 2024-1")
# scored after, study, evaluation, then input and result month with the filing of each: day, accession, manifest position
PERIODS = [
    ("2026-07-15", BRIDGECREST, 0, ("2026-06", "2026-07-15", "0001104659-26-083778", 5), ("2026-08", "2026-09-15", "0001104659-26-107767", 7)),
    ("2026-08-17", BRIDGECREST, 1, ("2026-07", "2026-08-17", "0001104659-26-097636", 6), ("2026-09", "2026-10-15", "0001104659-26-116045", 8)),
    ("2026-09-15", BRIDGECREST, 2, ("2026-08", "2026-09-15", "0001104659-26-107767", 7), ("2026-10", "2026-11-16", "0001104659-26-127784", 9)),
    ("2026-07-30", EXETER, 0, ("2026-06", "2026-07-30", "0000929638-26-002760", 0), ("2026-08", "2026-09-29", "0000929638-26-003662", 2)),
    ("2026-08-31", EXETER, 2, ("2026-07", "2026-08-31", "0000929638-26-003306", 1), ("2026-09", "2026-10-29", "0000929638-26-004085", 3)),
    ("2026-09-29", EXETER, 4, ("2026-08", "2026-09-29", "0000929638-26-003662", 2), ("2026-10", "2026-12-01", "0000929638-26-004470", 4)),
]
auto_periods = pytest.mark.parametrize("day, study, evaluation, given, result", PERIODS, ids=[period[0] for period in PERIODS])


def auto_context(day, result):
    return RECORDS[f"ftc:decision-context:auto.scored-after-{day}.outcome-{result[0]}"]


def pinned(location):
    """The text or JSON value a repository reference points to, after checking the hash of the file."""
    data = (ROOT / location["path"]).read_bytes()
    assert digest(data) == location["file_sha256"]
    if "lines" in location:
        return "\n".join(data.decode().splitlines()[location["lines"]["start"] - 1:location["lines"]["end"]])
    value = json.loads(data)
    for key in location["json_pointer"].split("/")[1:]:
        value = value[int(key)] if isinstance(value, list) else value[key]
    return value


@auto_periods
def test_auto_context_agrees_with_its_study_and_source_manifest(day, study, evaluation, given, result):
    report, _, manifest, pool, cik, trust = study
    context = auto_context(day, result)
    period = context["monthly_period"]
    assert (period["scored_after_filing_day"], period["input_month"], period["result_month"]) == (day, given[0], result[0])
    assert (period["established_at"]["path"], period["established_at"]["json_pointer"]) == (report, f"/evaluations/{evaluation}")
    row = pinned(period["established_at"])
    assert (row["anchor"], row["scored_after"], row["outcome"], row["labels_filed"]) == (given[0], day, result[0], result[1])
    published = json.loads((ROOT / report).read_bytes())
    assert row.get("pool", published.get("pool")) == trust
    assert published["manifest_sha256"] == digest((ROOT / manifest).read_bytes())
    for month, filed, accession, position in (given, result):
        source = {"path": manifest, "file_sha256": published["manifest_sha256"], "json_pointer": f"{pool}/{position}"}
        entry = pinned(source)
        assert (entry["month"], entry["filed"], entry["accession"]) == (month, filed, accession)
        assert entry["url"].startswith(f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/")
    assert pinned(context["outcome_window"]["source"]["repository"]) == context["outcome_window"]["value"]["in"]["value"] == result[0]
    label_time = context["label_observation"]["time"]
    assert pinned(label_time["source"]["repository"]) == label_time["value"]["on"]["value"] == result[1]


@auto_periods
def test_auto_context_cites_its_own_study_for_channel_and_label(day, study, evaluation, given, result):
    _, document, manifest, _, cik, _ = study
    context = auto_context(day, result)
    channel = context["access_channel"]["source"]["repository"]
    method = context["label_observation"]["method"]["source"]["repository"]
    stated = context["label_observation"]["method"]["value"]
    accession = given[2].replace("-", "")
    if study is BRIDGECREST:  # documents the channel for the trust and names no single filing
        assert (channel["path"], channel["lines"]) == (document, {"start": 7, "end": 7})
        assert f"data.sec.gov/submissions/CIK{int(cik):010}.json" in pinned(channel) and accession not in pinned(channel)
        assert (method["path"], method["lines"]) == (document, {"start": 17, "end": 17})
        assert stated == ("Observed positive chargedoffPrincipalAmount during the first complete calendar month after the "
                          "anchor filing.")
    else:  # names the filing of the input month
        assert accession in pinned(channel)
        if day == "2026-07-30":
            assert (channel["path"], channel["lines"]) == (document, {"start": 19, "end": 19})
        else:  # line 19 of the document links the June filing only
            assert (channel["path"], channel["json_pointer"]) == (manifest, f"/{given[3]}/url")
        assert (method["path"], method["lines"]) == (document, {"start": 21, "end": 21})
        assert stated == "Positive reported principal charged off during the first full calendar month after the anchor filing."
    # The cited line defines the target. It says nothing about where or when the label was published.
    assert stated[1:].rstrip(".") in pinned(method)


@auto_periods
def test_auto_context_claims_no_score_time_and_only_a_filing_day(day, study, evaluation, given, result):
    context = auto_context(day, result)
    assert context["score_time"]["state"] == context["decision_time"]["state"] == "not_defined_by_study"
    assert context["completeness"] == "incomplete"
    label = context["label_observation"]["time"]["value"]
    assert label["form"] == "date_only" and label["on"]["granularity"] == "day" and label["on"]["zone"]["kind"] == "unknown"


def test_no_auto_fixture_claims_a_first_public_availability_time():
    claims = [r for r in RECORDS.values() if r["record_type"] == "temporal-claim" and "bridgecrest" in r["record_id"]]
    assert {r["statement"]["state"] for r in claims if r["dimension"] == "actual_availability"} == {"investigated_unknown"}
    [published] = [r for r in claims if r["dimension"] == "publication"]
    assert published["statement"]["value"]["form"] == "date_only"  # a filing day, not a first public time


# Conditional rules. Every case names the schema rule it protects, and removing that rule has to let the case through.

CONDITIONAL = json.loads((FIXTURES / "invalid/conditional-cases.json").read_bytes())["cases"]
PROTECTING = [case for case in CONDITIONAL if case["structure"] == "rejected" and "rule" in case]
SOURCES = {path.name: json.loads(path.read_bytes()) for path in SCHEMAS.glob("*.schema.json")}


def branches(node, place=""):
    """Every then and else in a schema, as a JSON Pointer."""
    if isinstance(node, dict):
        yield from (f"{place}/{key}" for key in ("then", "else") if "if" in node and key in node)
        node = node.items()
    elif isinstance(node, list):
        node = enumerate(node)
    else:
        return
    for key, value in node:
        yield from branches(value, f"{place}/{key}")


def resource(schema):
    return schema["$id"], Resource.from_contents(schema, default_specification=DRAFT202012)


REGISTRY = Registry().with_resources(map(resource, SOURCES.values())).crawl()
ACCEPTED = [*RECORDS.values(), *(apply(case) for case in CASES + CONDITIONAL if case["structure"] == "accepted")]
BRANCHES = [f"{name}#{place}" for name, schema in sorted(SOURCES.items()) for place in branches(schema)]


def record_validator(rules, forbid=False):
    """Validate against the schemas without the given rules, or with a rule that refuses whatever reaches it."""
    changed = {}
    for rule in rules:
        name, pointer = rule.split("#")
        changed.setdefault(name, copy.deepcopy(SOURCES[name]))
        *parents, last = [int(key) if key.isdigit() else key for key in pointer.split("/")[1:]]
        node = changed[name]
        for key in parents:
            node = node[key]
        if forbid or parents[-1:] == ["properties"]:
            node[last] = not forbid
        else:
            del node[last]
    registry = REGISTRY.with_resources(map(resource, changed.values()))
    return Draft202012Validator({"$ref": BASE + "record.schema.json"}, registry=registry, format_checker=catalog.FORMATS)


@pytest.mark.parametrize("case", CONDITIONAL, ids=lambda case: case["name"])
def test_a_conditional_case_gives_its_expected_result(schemas, case):
    assert (catalog.structural_issues(schemas, apply(case)) == []) is (case["structure"] == "accepted")


@pytest.mark.parametrize("case", PROTECTING, ids=lambda case: case["name"])
def test_a_conditional_case_protects_the_rule_it_names(case):
    assert record_validator(case["rule"]).is_valid(apply(case))


@pytest.mark.parametrize("branch", BRANCHES)
def test_every_conditional_branch_has_a_valid_and_an_invalid_example(branch):
    types = {RECORDS[case["base"]]["record_type"] for case in PROTECTING if any(rule.startswith(branch) for rule in case["rule"])}
    assert types
    forbidden = record_validator([branch], forbid=True)
    likely_first = sorted(ACCEPTED, key=lambda record: record["record_type"] not in types)
    assert any(not forbidden.is_valid(record) for record in likely_first)


# Command line

def run(*paths):
    return subprocess.run([sys.executable, str(ROOT / "benchmarks/feature_timing_catalog.py"), *map(str, paths)],
                          capture_output=True, text=True, encoding="utf-8")


def test_the_command_checks_files_and_says_what_it_did_not_check(tmp_path):
    good = run(*sorted((FIXTURES / "valid").glob("*.json")))
    assert (good.returncode, good.stderr) == (0, "")
    assert good.stdout == "89 records in 2 files are well-formed. Semantic rules and human review were not checked.\n"
    bad = tmp_path / "bad.json"
    bad.write_bytes(json.dumps(claim_at("2030-02-30T00:00:00Z")).encode())
    broken = tmp_path / "broken.json"
    broken.write_bytes(b'{"a": "PRIVATE", "a": 1}')
    result = run(bad, broken)
    assert result.returncode == 1 and result.stdout == ""
    assert result.stderr.splitlines() == [
        f"bad.json: {CLAIM}: $.statement.value.boundary.limit.value: format", "broken.json: an object repeats a key"]


def test_the_command_reports_a_missing_file(tmp_path):
    result = run(tmp_path / "none.json")
    assert result.returncode == 1 and result.stderr == "none.json: the file cannot be read\n"
