"""Check that Feature Timing Catalog records agree with each other, with the calendar and with local Git.

All files are read as one catalog. The structural check (feature_timing_catalog.py) runs first and stops everything else.
Rules: ID-1, REF-1, REF-2, SRC-1, SRC-2, SUP-1, DER-1, TIME-1, CTX-1, CTX-2 and LOC-1. Each finding has one outcome:

error            records contradict each other, the calendar or the cited file
not_established  the evidence does not support a positive result (no rule of this phase gives it)
indeterminate    the order of two times is not certain
not_checked      something needed for the check is missing here, such as a commit or the time zone package
human_check      the place exists, but only a person can say whether it supports the record

Everything but human_check makes the command fail. human_check does not, because no program can settle it, but every such
place is listed. Success means that these rules found no contradiction. It is no statement about leakage, availability,
model validity or human review.

Nothing is written and nothing is fetched. Cited files are read from local Git objects, never from the working copy.
Messages name records and places, not values.

python benchmarks/feature_timing_semantics.py RECORDS.json [MORE.json ...]
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime, timedelta
from fractions import Fraction
from functools import lru_cache
from importlib.resources import files
from pathlib import Path
from typing import NamedTuple
from zoneinfo import ZoneInfo

import feature_timing_catalog as catalog

ZONE_PACKAGE = "tzdata"  # pinned in the dev group, so that every computer knows the same zones
AUTO_SOURCE = "ftc:data-source:sec-abs-ee-autoloan"  # monthly auto loan files; CTX-2 is about what is computed from them
DAY = 86400
ROOT = Path(__file__).resolve().parents[1]
COMMIT = re.compile(r"[0-9a-f]{40}")
FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_.-]+)*")
PROTECTED = re.compile(r"(artifacts|data/(raw|processed))(/.*)?", re.IGNORECASE)


class Finding(NamedTuple):
    record: str
    path: str
    rule: str
    outcome: str
    reason: str
    related: str = ""  # the id of the other record, if there is one
    version: int = 1


def _finding(record, path, rule, outcome, reason, related=""):
    return Finding(record["record_id"], path, rule, outcome, reason, related, record["record_version"])


# The catalog as one whole

def nodes(value, path="$"):
    """Yield every object inside value with its place."""
    if isinstance(value, dict):
        yield path, value
        for key, item in value.items():
            yield from nodes(item, f"{path}.{key}")
    elif isinstance(value, list):
        for position, item in enumerate(value):
            yield from nodes(item, f"{path}[{position}]")


def key(reference):
    """The identity of a record, or of the record that a reference names."""
    return reference["record_id"], reference["record_version"]


def references(record):
    return ((path, node) for path, node in nodes(record) if path != "$" and "record_id" in node and "record_version" in node)


def index(records):
    """Map each identity to its record. A duplicate is reported by ID-1; the other rules read the first one."""
    found = {}
    for record in records:
        found.setdefault(key(record), record)
    return found


# Identity and references

def id_1(records):
    seen = set()
    for record in records:
        if key(record) in seen:
            yield _finding(record, "$", "ID-1", "error", "this id and version occur more than once")
        seen.add(key(record))


def ref_1(records):
    known = index(records)
    for record in records:
        for path, reference in references(record):
            target = known.get(key(reference))
            if target is None:
                reason = "no record has this id and version"
            elif target["record_type"] != reference["record_id"].split(":")[1]:
                reason = "the record found is of another type"
            else:
                continue
            yield _finding(record, path, "REF-1", "error", reason, reference["record_id"])


def ref_2(records):
    hashes = {identity: hashlib.sha256(catalog.canonical_bytes(record)).hexdigest()
              for identity, record in index(records).items()}
    for record in records:
        for path, reference in references(record):
            given = reference.get("record_sha256")
            if given is not None and given != hashes.get(key(reference), given):
                yield _finding(record, path, "REF-2", "error", "the hash is not that of the record", reference["record_id"])


# Fields and releases. Sources and releases are compared by id, because a later version still describes the same one.

def src_1(records):
    known = index(records)
    for record in records:
        for position, reference in enumerate(record.get("observed_in", [])):
            release = known.get(key(reference))
            if release and release["data_source"]["record_id"] != record["data_source"]["record_id"]:
                yield _finding(record, f"$.observed_in[{position}]", "SRC-1", "error",
                               "the release belongs to another data source than the field", reference["record_id"])


def upstream(known, reference, fitted=False):
    """Yield the named record and every record it is computed from: derivations, features and fields.

    A learned step leads to what it was fitted on when it is the named record itself. The learned step that a derivation
    uses is followed only with fitted=True, because its training data is not what the value of the feature is computed from.
    """
    waiting, seen = [reference], set()
    while waiting:
        identity = key(waiting.pop())
        record = known.get(identity)
        if record is None or identity in seen:
            continue
        seen.add(identity)
        yield record
        if record["record_type"] == "derived-feature":
            waiting.append(record["derivation"])
        elif record["record_type"] == "derivation":
            waiting += [item["input"] for item in record["inputs"]]
            if fitted and "learned_transformation" in record:
                waiting.append(record["learned_transformation"])
        elif record["record_type"] == "learned-transformation":
            waiting += record["inputs"]


def src_2(records):
    """A claim about a computed feature needs a release that holds at least one of the fields it is computed from."""
    known = index(records)
    for record in records:
        if record["record_type"] != "temporal-claim" or "source_release" not in record:
            continue
        fields = [item for item in upstream(known, record["subject"]) if item["record_type"] == "source-field"]
        releases = {release["record_id"] for field in fields for release in field.get("observed_in", [])}
        if fields and record["source_release"]["record_id"] not in releases:
            yield _finding(record, "$.source_release", "SRC-2", "error", "the field was not seen in this release",
                           record["source_release"]["record_id"])


# Chains

def _on_cycle(start, links):
    """Say whether following links from start leads back to start."""
    waiting, seen = list(links.get(start, ())), set()
    while waiting:
        node = waiting.pop()
        if node == start:
            return True
        if node not in seen:
            seen.add(node)
            waiting += links.get(node, ())
    return False


def _follows(record, old):
    """A later version replaces the version before it. A first version can only replace a record with another id."""
    if record["record_version"] > 1:
        return key(old) == (record["record_id"], record["record_version"] - 1)
    return old["record_id"] != record["record_id"] and record["supersedes"]["relation"] != "new_version"


def sup_1(records):
    newer = [record for record in index(records).values() if "supersedes" in record]
    links = {key(record): [key(record["supersedes"]["record"])] for record in newer}
    successors = defaultdict(int)
    for [old] in links.values():
        successors[old] += 1
    for record in newer:
        old = record["supersedes"]["record"]
        if _on_cycle(key(record), links):
            reason = "the chain of replaced records leads back to this record"
        elif successors[key(old)] > 1:
            reason = "more than one record replaces the same record"
        elif not _follows(record, old):
            reason = "the record does not follow directly from the one it replaces"
        else:
            continue
        yield _finding(record, "$.supersedes.record", "SUP-1", "error", reason, old["record_id"])


def der_1(records):
    """No derivation may need its own output, neither as an input nor for fitting the learned step that it uses."""
    known = index(records)
    rules = [record for record in known.values() if record["record_type"] == "derivation"]

    def source(reference):
        """The derivation behind an input. A source field has none."""
        feature = known.get(key(reference))
        return key(feature["derivation"]) if feature and "derivation" in feature else None

    def needs(rule):
        """Yield the place, the reference, the derivations behind it and the reason for everything that a derivation needs."""
        for position, item in enumerate(rule["inputs"]):
            yield (f"$.inputs[{position}].input", item["input"], [source(item["input"])],
                   "the input is computed from the output of this derivation")
        if "learned_transformation" in rule:
            step = known.get(key(rule["learned_transformation"]), {})
            yield ("$.learned_transformation", rule["learned_transformation"], [source(item) for item in step.get("inputs", [])],
                   "the learned step is fitted on the output of this derivation")

    links = {key(rule): [node for _, _, behind, _ in needs(rule) for node in behind] for rule in rules}
    for rule in rules:
        for path, reference, behind, reason in needs(rule):
            if _on_cycle(key(rule), {**links, key(rule): behind}):  # follow this one only
                yield _finding(rule, path, "DER-1", "error", reason, reference["record_id"])


# Time. A point is known only to its precision, so it is a stretch of time: from its first second up to, but not including, its
# end. A moment is cut to its stated precision. Seconds are counted from the start of the calendar in UTC, as fractions, so
# nothing is lost to floating point or runs out of range.

class Unusable(Exception):
    """A point or zone that has no place in time. The field, the outcome and the reason say why."""


class Stretch(NamedTuple):
    start: Fraction | int
    end: Fraction | int
    first_day: int
    last_day: int
    zone_known: bool


@lru_cache
def zone_names():
    """The IANA names of the pinned package, or None when it is not installed. The computer's own zone data is never read."""
    try:
        return frozenset(files(ZONE_PACKAGE).joinpath("zones").read_text(encoding="utf-8").split())
    except (ImportError, OSError):
        return None


@lru_cache
def iana_zone(name):
    with files(ZONE_PACKAGE).joinpath("zoneinfo", *name.split("/")).open("rb") as data:
        return ZoneInfo.from_file(data, key=name)


def check_zone(zone, field="zone"):
    if zone["kind"] == "iana":
        if zone_names() is None:
            raise Unusable(field, "not_checked", "the pinned time zone data is not installed")
        if zone["name"] not in zone_names():
            raise Unusable(field, "error", "this is not the name of an IANA time zone")
    elif zone["kind"] == "utc_offset" and not timedelta(hours=-12) <= _offset(zone) <= timedelta(hours=14):
        raise Unusable(field, "error", "the UTC offset is not between -12:00 and +14:00")


def _offset(zone):
    hours, minutes = zone["offset"][1:].split(":")
    size = timedelta(hours=int(hours), minutes=int(minutes))
    return -size if zone["offset"][0] == "-" else size


def _midnight(day, zone):
    """The moment at which a day starts in a known zone. When the clock skips midnight, that is the moment of the change."""
    if zone["kind"] == "utc_offset":
        return day * DAY - int(_offset(zone).total_seconds())
    local = datetime.fromordinal(day) if day <= date.max.toordinal() else datetime.max
    return day * DAY - int(iana_zone(zone["name"]).utcoffset(local).total_seconds())


def _day(text):
    if not catalog.FORMATS.conforms(text, "date"):
        raise Unusable("value", "error", "this day is not on the calendar")
    return date.fromisoformat(text).toordinal()


def _month(text):
    """The first and the last day of a month."""
    first = _day(f"{text}-01")
    return first, first + monthrange(int(text[:4]), int(text[5:]))[1] - 1


def _instant(point):
    text = point["value"]
    if not catalog.FORMATS.conforms(text, "date-time"):
        raise Unusable("value", "error", "this moment is not on the calendar and clock")
    whole, digits = re.fullmatch(r"([^.]*?)(?:\.([0-9]+))?(?:Z|[+-][0-9:]+)", text).groups(default="")
    moment = datetime.fromisoformat(whole)
    seconds = moment.toordinal() * DAY + moment.hour * 3600 + moment.minute * 60 + moment.second
    seconds += Fraction(int(digits or 0), 10 ** len(digits)) - int(datetime.fromisoformat(text).utcoffset().total_seconds())
    width = {"minute": 60, "second": 1, "subsecond": Fraction(1, 10 ** len(digits))}[point["precision"]]
    seconds -= seconds % width  # digits below the stated precision say nothing
    return Stretch(seconds, seconds + width, seconds // DAY, seconds // DAY, True)


def stretch(point):
    """Place an instant, a day or a month in time, or raise Unusable."""
    if point["granularity"] == "instant":
        check_zone(point["original_zone"], "original_zone")
        return _instant(point)
    check_zone(point["zone"])
    first, last = (_day(point["value"]),) * 2 if point["granularity"] == "day" else _month(point["value"])
    if point["zone"]["kind"] == "unknown":
        return Stretch(first * DAY, (last + 1) * DAY, first, last, False)
    start, end = _midnight(first, point["zone"]), _midnight(last + 1, point["zone"])
    if start >= end:
        raise Unusable("value", "error", "this day does not exist in its time zone")
    return Stretch(start, end, first, last, True)


def _before(a, b):
    """Say whether a is certainly over before b starts.

    With an unknown zone the days have to be at least three calendar days apart. This is a cautious bound for comparing. It
    does not say when anything happened and is no evidence that anything was available.
    """
    if a.zone_known and b.zone_known:
        return a.end <= b.start
    return b.first_day - a.last_day >= 3


def order(a, b):
    """Return before, after or same for two points, or None when their order is not certain.

    Same means the same stated unit, such as one day or one minute, and not necessarily the same moment.
    """
    if "rule" in (a["granularity"], b["granularity"]):
        return _order_of_rules(a, b) if a["granularity"] == b["granularity"] else None
    first, second = stretch(a), stretch(b)
    if _before(first, second):
        return "before"
    if _before(second, first):
        return "after"
    return "same" if first == second and first.zone_known else None


def _order_of_rules(a, b):
    """Compare two calendar rules that start from the same field. The date itself differs from row to row and is not known."""
    if any(a[name] != b[name] for name in ("base_field", "result_granularity")) or a["zone"] != b["zone"]:
        return None
    difference = b["shift"]["amount"] - a["shift"]["amount"]
    moving = [rule["shift"] for rule in (a, b) if rule["shift"]["amount"]]  # a shift of nothing has no unit
    units = {shift["unit"] for shift in moving}
    if len(units) > 1 or units == {"calendar_month"} and len({shift["month_end_rule"] for shift in moving}) > 1:
        return None
    if difference == 0:
        return "same"
    monthly, unknown = a["result_granularity"] == "month", a["zone"]["kind"] == "unknown"
    if units == {"calendar_day"} and (monthly or unknown and abs(difference) < 3):
        return None
    if monthly and unknown and abs(difference) < 2:  # as for two months next to each other
        return None
    return "before" if difference > 0 else "after"


def time_1(records):
    for record in records:
        unusable = []
        for path, node in nodes(record):
            for field, outcome, reason in _wrong_points(node):
                unusable.append(f"{path}.{field}")
                yield _finding(record, unusable[-1], "TIME-1", outcome, reason)
        for path, node in nodes(record):
            ends = _ends(node)
            if ends is None or any(place.startswith(f"{path}.") for place in unusable):
                continue
            position = order(*ends)
            if position == "after":
                yield _finding(record, path, "TIME-1", "error", "the start is after the end")
            elif node["form"] == "interval" and _is_empty(node["start"], node["end"], position):
                yield _finding(record, path, "TIME-1", "error", "the interval is empty")
            elif position is None:
                yield _finding(record, path, "TIME-1", "indeterminate", "it is not certain that the start is not after the end")


def _is_empty(start, end, position):
    """Say whether an interval that does not run backwards certainly holds nothing.

    Equal points count as one whole unit, so an exclusive end leaves out the whole day, month, minute or second. Two days or
    months that touch have nothing between them. Calendar rules one day or month apart, and pairs that touch and involve a
    moment, are not examined for this.
    """
    if position == "same":
        return not (start["inclusive"] and end["inclusive"])
    limits = start["limit"], end["limit"]
    if start["inclusive"] or end["inclusive"] or not {limit["granularity"] for limit in limits} <= {"day", "month"}:
        return False
    first, second = map(stretch, limits)
    return first.zone_known and second.zone_known and first.end == second.start


def _wrong_points(node):
    """Yield the field, outcome and reason for a wrong point in time and for wrong months of a monthly context."""
    try:
        if node.get("granularity") == "rule":
            check_zone(node["zone"])
        elif "granularity" in node:
            stretch(node)
    except Unusable as problem:
        yield problem.args
    for field in ("input_month", "result_month"):
        if field in node and not catalog.FORMATS.conforms(f"{node[field]}-01", "date"):
            yield field, "error", "this month is not on the calendar"


def _ends(node):
    if node.get("form") == "interval":
        return node["start"]["limit"], node["end"]["limit"]
    if node.get("form") == "reporting_period":
        return node["first_day"], node["last_day"]
    return None


# Decision contexts

def ctx_1(records):
    known = index(records)
    replaced = {key(record["supersedes"]["record"]) for record in known.values() if "supersedes" in record}
    groups = defaultdict(list)
    for record in known.values():
        if "monthly_period" not in record:
            continue
        period = record["monthly_period"]
        window = record["outcome_window"].get("value", {}).get("in", {}).get("value")
        if window != period["result_month"]:
            yield _finding(record, "$.monthly_period.result_month", "CTX-1", "error",
                           "the result month is not the month of the outcome window")
        if key(record) not in replaced:
            groups[(record["question"], _named(record["accessing_party"], "party_class"),
                    _named(record["access_channel"], "channel_id"), period["scored_after_filing_day"], period["input_month"],
                    period["result_month"])].append(record)
    for group in groups.values():
        for record in group if len(group) > 1 else ():
            other = next(item for item in group if item is not record)
            yield _finding(record, "$.monthly_period", "CTX-1", "error",
                           "another context has the same question, party, channel, filing day and months", other["record_id"])


def _named(field, name):
    """The id of a party or channel, or the state of a field that does not give one."""
    return field["value"][name] if field["state"] == "present" else field["state"]


def ctx_2(records):
    """Whatever is computed from the monthly auto files, or uses a learned step fitted on them, needs a monthly period."""
    known = index(records)
    for record in records:
        if record["record_type"] not in ("feature-usage", "assessment"):
            continue
        subject = known.get(key(record["subject"]))
        feature = subject["subject"] if subject and subject["record_type"] == "feature-usage" else record["subject"]
        if not any(item["record_type"] == "source-field" and item["data_source"]["record_id"] == AUTO_SOURCE
                   for item in upstream(known, feature, fitted=True)):
            continue
        # An assessment without a context of its own is about the one of the usage that it assesses.
        reference = record.get("decision_context") or (subject or {}).get("decision_context")
        context = known.get(key(reference)) if reference else None
        if reference is None or (context and "monthly_period" not in context):
            yield _finding(record, "$.decision_context" if "decision_context" in record else "$", "CTX-2", "error",
                           "an auto record needs a context with a monthly period", reference["record_id"] if reference else "")


# Cited files

def git_objects(repository, names):
    """Read objects such as COMMIT or COMMIT:PATH from local Git as {name: (type, bytes)}. What is not there is left out.

    Without Git, a repository or a complete answer the result is empty. Nothing is fetched, also not in a partial clone.
    """
    if repository is None or not names:
        return {}
    environment = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    environment |= {"GIT_NO_LAZY_FETCH": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
                    "GIT_CEILING_DIRECTORIES": str(Path(repository).resolve().parent)}
    # Older versions of Git ignore GIT_NO_LAZY_FETCH. Without any allowed protocol they cannot fetch either.
    command = ["git", "--no-replace-objects", "-c", "protocol.allow=never", "-C", str(repository), "cat-file", "--batch"]
    try:
        answer = subprocess.run(command, input="".join(f"{name}\n" for name in names).encode(), env=environment,
                                capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return _parsed(answer.stdout, names) if answer.returncode == 0 else {}


def _parsed(output, names):
    """Split the answer of cat-file --batch: a line with hash, type and size, then the bytes and a line end."""
    found, position = {}, 0
    for name in names:
        end = output.index(b"\n", position)
        header = output[position:end].split()
        position = end + 1
        if header[-1] == b"missing":
            continue
        size = int(header[2])
        found[name] = header[1].decode(), output[position:position + size]
        position += size + 1
    return found


class Missing(Exception):
    """A JSON Pointer that leads nowhere."""


def resolve(document, pointer):
    """Follow an RFC 6901 pointer."""
    for part in pointer.split("/")[1:]:
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(document, dict) and part in document:
            document = document[part]
        elif isinstance(document, list) and re.fullmatch(r"0|[1-9][0-9]{0,9}", part) and int(part) < len(document):
            document = document[int(part)]
        else:
            raise Missing
    return document


def loc_1(records, repository):
    cited = [(record, path, node) for record in records for path, node in nodes(record) if "file_sha256" in node]
    readable = [node for _, _, node in cited if _may_be_read(node)]
    objects = git_objects(repository, sorted({name for node in readable for name in (node["commit"], _name(node))}))
    for record, path, node in cited:
        outcome, reason = _look_up(record, path, node, objects)
        if outcome:
            yield _finding(record, path, "LOC-1", outcome, reason)


def _name(location):
    return f"{location['commit']}:{location['path']}"


def _may_be_read(location):
    return bool(COMMIT.fullmatch(location["commit"]) and FILE.fullmatch(location["path"])
                and not {".", ".."} & set(location["path"].split("/")) and not PROTECTED.fullmatch(location["path"]))


def _look_up(record, path, location, objects):
    """Return the outcome and reason for one location, or two times None when the cited value was compared and fits."""
    if not _may_be_read(location):
        return "error", "the commit or path is malformed or protected"
    if location["commit"] not in objects:
        return "not_checked", "the commit is not in this copy of the repository"
    if objects[location["commit"]][0] != "commit":
        return "error", "the hash names something else than a commit"
    if _name(location) not in objects:
        return "not_checked", "the path cannot be read at this commit"
    kind, data = objects[_name(location)]
    if kind != "blob":
        return "error", "the path is not a file"
    if hashlib.sha256(data).hexdigest() != location["file_sha256"]:
        return "error", "the file at this commit has another hash"
    if "lines" in location:
        start, end = location["lines"]["start"], location["lines"]["end"]
        if start > end or end > data.count(b"\n") + (not data.endswith(b"\n") and data != b""):
            return "error", "the file does not have these lines, or they are reversed"
    if "json_pointer" not in location:
        found = None
    else:
        try:
            found = resolve(json.loads(data), location["json_pointer"])
        except (Missing, ValueError, RecursionError):
            return "error", "the JSON Pointer does not lead to anything in this file"
    fits = _fits(record, path, location, found)
    if fits is None:
        return "human_check", "the place exists; whether it supports the record needs a person"
    return (None, None) if fits else ("error", "the cited place holds another value than the record")


def _fits(record, path, location, found):
    """Compare what the record says with what was found, or return None when that is not a plain comparison."""
    if path == "$.monthly_period.established_at":
        period = record["monthly_period"]
        said = {"scored_after": period["scored_after_filing_day"], "anchor": period["input_month"],
                "outcome": period["result_month"]}
        return all(found[name] == value for name, value in said.items()) if _has(found, *said) else None
    if path.startswith("$.pinned_at[") and record["record_type"] == "source-release":
        entry = found["sha256"] if _has(found, "sha256") else found
        return entry == record["sha256"] if _kind(entry) == "sha256" else None
    if not path.endswith(".source.repository"):
        return None
    said = _plain(resolve(record, _pointer(path.removesuffix(".source.repository"))).get("value"))
    if _kind(said) is None:
        return None
    if said == location["file_sha256"]:
        return True
    return said == found if _kind(found) == _kind(said) else None


def _has(found, *names):
    return isinstance(found, dict) and all(name in found for name in names)


def _pointer(path):
    return path.removeprefix("$").replace("[", ".").replace("]", "").replace(".", "/")


def _plain(value):
    """The text of a value; for a day or a month, the text of that."""
    if isinstance(value, dict):
        return value.get("on", value.get("in", {})).get("value")
    return value


def _kind(value):
    """Name the kinds of text that can be compared without understanding them."""
    kinds = {"day": r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "month": r"[0-9]{4}-[0-9]{2}", "sha256": r"[0-9a-f]{64}",
             "url": r"https://\S+"}
    return next((name for name, form in kinds.items() if isinstance(value, str) and re.fullmatch(form, value)), None)


# The whole catalog

RULES = (id_1, ref_1, ref_2, src_1, src_2, sup_1, der_1, time_1, ctx_1, ctx_2)


def check(records, repository=None):
    """Return every finding for all records read as one catalog, in a fixed order. Structure has to be checked before.

    repository is the local Git copy to look up cited files in. Without it they are not_checked.
    """
    records = sorted(records, key=catalog.canonical_bytes)  # so that the order of the files never matters
    return sorted({found for rule in RULES for found in rule(records)} | set(loc_1(records, repository)))


def is_consistent(findings):
    return all(finding.outcome == "human_check" for finding in findings)


def _read(schemas, paths):
    """Return the records of all files and the structural problems."""
    records, problems = [], []
    for path in paths:
        try:
            document = catalog.parse_json(path.read_bytes())
        except OSError:
            problems.append(f"{path.name}: the file cannot be read")
        except catalog.CatalogError as error:
            problems.append(f"{path.name}: {error}")
        else:
            problems += [f"{path.name}: {issue.record}: {issue.path}: {issue.rule}"
                         for issue in catalog.structural_issues(schemas, document)]
            records += document["records"] if isinstance(document, dict) and "records" in document else [document]
    return records, problems


def _line(finding):
    related = f" ({finding.related})" if finding.related else ""
    return (f"{finding.record} version {finding.version}: {finding.path}: {finding.rule}: {finding.outcome}: "
            f"{finding.reason}{related}")


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Check that Feature Timing Catalog records agree with each other.")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--repository", type=Path, default=ROOT, help="local Git copy that holds the cited files")
    options = parser.parse_args(arguments)
    try:
        records, problems = _read(catalog.load_schemas(), options.files)
    except catalog.SchemaSetError as error:
        return f"schema set: {error}"
    if problems:
        return "\n".join([*problems, "The structure is wrong, so the semantic rules were not run."])
    findings = check(records, options.repository)
    for_people = [finding for finding in findings if finding.outcome == "human_check"]
    for finding in for_people:
        print(_line(finding))
    if not is_consistent(findings):
        return "\n".join(_line(finding) for finding in findings if finding.outcome != "human_check")
    print(f"{len(records)} record{'s' * (len(records) != 1)}: the Phase 2A rules found no contradiction. "
          f"{len(for_people)} place{'s need' if len(for_people) != 1 else ' needs'} a person. "
          "This is no statement about leakage, availability, model validity or human review.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
