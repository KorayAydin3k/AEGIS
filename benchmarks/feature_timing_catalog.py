"""Check the structure of Feature Timing Catalog records in catalog/feature-timing.

A record passes when it is strict JSON and fits its schema. That does not make it true, consistent with other records or
reviewed: the semantic rules (independent reviewers, references, cycles, order of dates, conflicts) are not implemented.

Known limit: a label time that is declared as a calendar rule is refused, but a computed date typed as a plain day and paired
with a label event passes. Only a check of the cited evidence can catch it. A calendar rule under the dimension effective or
observation is accepted and is not a label time.

Schemas come only from the local set in manifest.json, never from the network. Messages name records and places, not values.

python benchmarks/feature_timing_catalog.py RECORDS.json [MORE.json ...]
"""
import argparse
import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import rfc8785
from jsonschema import Draft202012Validator, FormatChecker
from jsonschema.exceptions import SchemaError
from referencing import Registry, Resource
from referencing.exceptions import Unresolvable
from referencing.jsonschema import DRAFT202012

VERSION = "0.1.1"
SCHEMAS = Path(__file__).resolve().parents[1] / "catalog/feature-timing/schemas" / VERSION
BASE = f"https://aegis.invalid/ftc/{VERSION}/"  # a name, not an address: .invalid never resolves
# The approved manifest, which in turn holds the hash of every schema. A change to any schema has to change this line too.
MANIFEST_SHA256 = "68aa57241184eac7d15824f8c2f800f1c7a74d55f221f04ce56f1fb63c8da745"
RECORD_TYPES = (
    "assessment", "canonical-concept", "data-source", "decision-context", "derivation", "derived-feature", "evidence-record",
    "feature-usage", "learned-transformation", "reassessment-trigger", "review-record", "semantic-claim", "source-field",
    "source-release", "temporal-claim")
SCHEMA_FILES = {f"{name}.schema.json" for name in ("common", "time", "record", "record-set", *RECORD_TYPES)}
RECORD_ID = re.compile(rf"ftc:({'|'.join(RECORD_TYPES)}):[a-z0-9][a-z0-9._-]{{0,120}}")
MAX_INTEGER = 2**53 - 1  # RFC 8785 numbers are doubles, which hold every integer up to here exactly


class CatalogError(Exception):
    """Unusable input. The message never repeats a key or value from it."""


class SchemaSetError(CatalogError):
    """The schemas themselves cannot be trusted, which says nothing about any record."""


# Strict JSON and record hashes

def _object(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise CatalogError("an object repeats a key")
    return fields


def _integer(token):
    # int() refuses very long tokens with an error of its own. Any 18 characters are out of range anyway.
    return int(token) if len(token) <= 17 else MAX_INTEGER + 1


def _decimal(token):
    raise CatalogError("a number is written in decimal or exponent form")


def _constant(token):
    raise CatalogError("NaN or Infinity is not JSON")


def _check(value):
    """Raise CatalogError unless value is catalog JSON: no decimals, unsafe integers or unpaired surrogates."""
    if isinstance(value, str):
        if any("\ud800" <= character <= "\udfff" for character in value):
            raise CatalogError("a string holds an unpaired surrogate")
    elif isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CatalogError("an object key is not a string")
            _check(key)
            _check(item)
    elif isinstance(value, list):
        for item in value:
            _check(item)
    elif isinstance(value, int):
        if abs(value) > MAX_INTEGER:
            raise CatalogError("a number is outside the safe integer range")
    elif value is not None:
        raise CatalogError("a value is not a string, integer, boolean, null, list or object")


def parse_json(data):
    """Read UTF-8 bytes as catalog JSON. What json.loads would accept or drop silently raises CatalogError."""
    if data.startswith(b"\xef\xbb\xbf"):
        raise CatalogError("the file starts with a byte order mark")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_object, parse_int=_integer,
                           parse_float=_decimal, parse_constant=_constant)
        _check(value)
    except UnicodeDecodeError:
        raise CatalogError("the file is not UTF-8") from None
    except json.JSONDecodeError as error:
        raise CatalogError(f"not JSON at line {error.lineno} column {error.colno}") from None
    except RecursionError:
        raise CatalogError("the JSON is nested too deeply") from None
    return value


def canonical_bytes(value):
    """Return the RFC 8785 form of catalog JSON."""
    _check(value)
    return rfc8785.dumps(value)


def record_sha256(schemas, record):
    """Hash one whole record, envelope included. Only for records: a source file is hashed by its own bytes."""
    if _is_set(record):
        raise CatalogError("a record set is not a single record: use record_set_sha256")
    return _sha256(schemas, record)


def record_set_sha256(schemas, document):
    """Hash a whole set {"records": [...]}. This is never the hash of a record, not even for a set of one."""
    if not _is_set(document):
        raise CatalogError("a single record is not a record set: use record_sha256")
    return _sha256(schemas, document)


def _sha256(schemas, document):
    canonical = canonical_bytes(document)
    if structural_issues(schemas, document):
        raise CatalogError("content that does not fit its schema gets no hash")
    return hashlib.sha256(canonical).hexdigest()


def _is_set(document):
    return isinstance(document, dict) and "records" in document


# Formats. The checkers that come with jsonschema skip date-time without a word when an extra package is missing.

FORMATS = FormatChecker(formats=())


@FORMATS.checks("date", raises=ValueError)
def _is_date(value):
    return not isinstance(value, str) or (
        re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is not None and bool(date.fromisoformat(value)))


@FORMATS.checks("date-time", raises=ValueError)
def _is_instant(value):
    if not isinstance(value, str):
        return True
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T([01][0-9]|2[0-3])(:[0-5][0-9]){2}(\.[0-9]+)?"
                        r"(Z|[+-][0-9]{2}:[0-5][0-9])", value):
        return False
    offset = datetime.fromisoformat(value).utcoffset()
    return offset is not None and timedelta(hours=-12) <= offset <= timedelta(hours=14)


@FORMATS.checks("uri")
def _is_https_address(value):
    """RFC 3986 characters, a possible host and port, at most one fragment, and no user name or password."""
    if not isinstance(value, str):
        return True
    character = r"(?:[A-Za-z0-9._~:/?@!$&'()*+,;=-]|%[0-9A-Fa-f]{2})*"
    parts = re.fullmatch(rf"https://([A-Za-z0-9.-]+)(?::([1-9][0-9]{{0,4}}))?(?:[/?]{character})?(?:#{character})?", value)
    return parts is not None and _is_host(parts[1]) and int(parts[2] or 443) <= 65535


def _is_host(host):
    labels = host.split(".")
    if labels[-1].isdigit():  # then it can only be an IPv4 address
        return len(labels) == 4 and all(re.fullmatch(r"0|[1-9][0-9]{0,2}", label) and int(label) <= 255 for label in labels)
    return len(host) <= 253 and all(re.fullmatch(r"(?!-)[A-Za-z0-9-]{1,63}(?<!-)", label) for label in labels)


# Schemas

class Schemas(NamedTuple):
    record: Draft202012Validator
    record_set: Draft202012Validator
    references: int  # how many $ref were resolved before any record was read


def _load_manifest(directory):
    manifest, sha256 = _load(directory, "manifest.json")
    try:
        files = {entry["file"]: entry for entry in manifest["schemas"]}
        listed_twice = len(files) != len(manifest["schemas"])
        known = manifest["schema_version"] == VERSION and all(
            isinstance(entry[key], str) for entry in files.values() for key in ("file", "id", "sha256"))
    except (KeyError, TypeError):
        known = False
    if not known:
        raise SchemaSetError("manifest.json is malformed or of another version")
    if set(manifest) != {"schema_version", "schemas"} or any(set(entry) != {"file", "id", "sha256"} for entry in files.values()):
        raise SchemaSetError("manifest.json has an unknown field")
    if listed_twice:
        raise SchemaSetError("manifest.json has a schema listed twice")
    if set(files) != SCHEMA_FILES:
        raise SchemaSetError(f"manifest.json does not list the {len(SCHEMA_FILES)} schemas of version {VERSION}")
    return files, sha256


def _load(directory, name):
    """Return the parsed file and the SHA-256 of the same bytes."""
    try:
        data = (directory / name).read_bytes()
    except OSError:
        raise SchemaSetError(f"{name} is missing or cannot be read") from None
    try:
        return parse_json(data), hashlib.sha256(data).hexdigest()
    except CatalogError as error:
        raise SchemaSetError(f"{name}: {error}") from None


def _subschemas(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _subschemas(value)
    elif isinstance(node, list):
        for item in node:
            yield from _subschemas(item)


def _check_schema(name, schema, entry):
    if not isinstance(schema, dict) or not schema.get("$id") == entry["id"] == BASE + name:
        raise SchemaSetError(f"{name} has the wrong id")
    if schema.get("$schema") != Draft202012Validator.META_SCHEMA["$schema"]:
        raise SchemaSetError(f"{name} is not marked as JSON Schema Draft 2020-12")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError:
        raise SchemaSetError(f"{name} is not a valid schema") from None
    for node in _subschemas(schema):
        # A nested $id moves the base of references and the others resolve while validating.
        # Neither could be checked up front.
        if {"$dynamicRef", "$dynamicAnchor", "$anchor"} & set(node) or ("$id" in node and node is not schema):
            raise SchemaSetError(f"{name} uses an unsupported keyword")
        if isinstance(node.get("format"), str) and node["format"] not in FORMATS.checkers:
            raise SchemaSetError(f"{name} uses a format without a checker")


def _with_placed_errors(node):
    """Write a field schema of false as {"not": {}}, which means the same.

    For false, jsonschema does not say which field was forbidden.
    """
    if isinstance(node, list):
        return [_with_placed_errors(item) for item in node]
    if not isinstance(node, dict):
        return node
    copy = {key: _with_placed_errors(value) for key, value in node.items()}
    if isinstance(copy.get("properties"), dict):
        copy["properties"] = {name: {"not": {}} if value is False else value for name, value in copy["properties"].items()}
    return copy


def load_schemas(directory=SCHEMAS):
    """Load the schema set of one version, or raise SchemaSetError before any record is read."""
    manifest, manifest_sha256 = _load_manifest(directory)
    if {path.name for path in directory.iterdir()} - {"manifest.json", *manifest}:
        raise SchemaSetError("the schema folder holds a file the manifest does not list")
    loaded = {}
    for name, entry in manifest.items():
        loaded[name], sha256 = _load(directory, name)
        if sha256 != entry["sha256"]:
            raise SchemaSetError(f"{name} does not match its SHA-256 in manifest.json")
    for name, schema in loaded.items():
        _check_schema(name, schema, manifest[name])
    # A Registry without a retrieve function knows these schemas and nothing else.
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(_with_placed_errors(schema), default_specification=DRAFT202012))
        for schema in loaded.values())
    references = 0
    for name, schema in loaded.items():
        resolver = registry.resolver(schema["$id"])
        for node in _subschemas(schema):
            if "$ref" in node:
                try:
                    resolver.lookup(node["$ref"])
                except Unresolvable:
                    raise SchemaSetError(f"{name} has a reference that does not resolve") from None
                references += 1
    if manifest_sha256 != MANIFEST_SHA256:
        raise SchemaSetError("manifest.json is not the approved one")

    def validator(name):
        return Draft202012Validator({"$ref": BASE + name}, registry=registry, format_checker=FORMATS)

    return Schemas(validator("record.schema.json"), validator("record-set.schema.json"), references)


# Structure

class Issue(NamedTuple):
    record: str
    path: str
    rule: str


def _innermost(error):
    """Follow oneOf and anyOf into the one alternative that was meant, so that the issue names the exact place."""
    alternatives: dict = {}
    for inner in error.context:
        alternatives.setdefault(inner.schema_path[0], []).append(inner)
    # In the alternative that was meant, the object itself fits and only something inside a field is wrong.
    # A tag field such as state or form fails its const or enum in every other alternative.
    meant = [errors for errors in alternatives.values()
             if all(inner.path and inner.validator not in ("const", "enum") for inner in errors)]
    if len(meant) != 1:
        return [error]
    return [found for inner in meant[0] for found in _innermost(inner)]


def _rule(error):
    if error.validator == "not" and error.validator_value == {}:
        return "not allowed here"
    if error.validator == "required":  # these names come from the schema
        return "required: " + ", ".join(sorted(set(error.validator_value) - set(error.instance)))
    return error.validator


def _name(record):
    record_id = record.get("record_id") if isinstance(record, dict) else None
    return record_id if isinstance(record_id, str) and RECORD_ID.fullmatch(record_id) else "record without a valid id"


def structural_issues(schemas, document):
    """Return every structural issue of a record, or of a set {"records": [...]}, once and in a fixed order."""
    is_set = _is_set(document)
    found = set()
    for error in (schemas.record_set if is_set else schemas.record).iter_errors(document):
        for inner in _innermost(error):
            place = list(inner.absolute_path)
            position, record = -1, document
            if is_set and len(place) > 1:
                position, record = place[1], document["records"][place[1]]
                place = place[2:]
            name = "record set" if is_set and position < 0 else _name(record)
            path = "$" + "".join(f"[{key}]" if isinstance(key, int) else f".{key}" for key in place)
            order = [(isinstance(key, str), key) for key in place]
            found.add((position, tuple(order), _rule(inner), Issue(name, path, _rule(inner))))
    return [issue for *_, issue in sorted(found)]


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Check the structure of Feature Timing Catalog records.")
    parser.add_argument("files", nargs="+", type=Path)
    files = parser.parse_args(arguments).files
    try:
        schemas = load_schemas()
    except SchemaSetError as error:
        return f"schema set: {error}"
    records, problems = 0, []
    for path in files:
        try:
            document = parse_json(path.read_bytes())
        except OSError:
            problems.append(f"{path.name}: the file cannot be read")
        except CatalogError as error:
            problems.append(f"{path.name}: {error}")
        else:
            issues = structural_issues(schemas, document)
            problems += [f"{path.name}: {issue.record}: {issue.path}: {issue.rule}" for issue in issues]
            records += len(document["records"]) if not issues and "records" in document else 1
    if problems:
        return "\n".join(problems)
    print(f"{records} records in {len(files)} files are well-formed. Semantic rules and human review were not checked.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
