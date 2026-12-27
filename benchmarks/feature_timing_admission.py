"""Check everything that has to hold before a record may be put forward for the Feature Timing Catalog.

The last gate before a person decides, on top of feature_timing_reviews.py. All files are read as one catalog. The structural
check runs first, then Phase 2A, Phase 2B and Phase 2C as they are, then the rules of this file:

TEXT-1   a free text that says nothing, such as TBD, or a character that nobody sees
REF-3    a reference to a type of record that does not belong there
MARK-1   a date that the source gives for itself and that is no day of the calendar
VER-4    a check that is said to show more than its steps, its exceptions or its result allow
ROLE-1   a stated role, or an independent check, that the trusted roles do not confirm for this person
PREP-1   a new record for which no person answers

The outcomes are those of the phases before. error, not_established and not_checked make the command fail. indeterminate does
when it affects a definite conclusion, or when that is not known; otherwise it is shown as not resolved, with the reason. That
something was not available is as definite a conclusion as that it was. An assessment that came to no conclusion is listed as
undecided. human_check is listed and confirms nothing. The rules of this file look at each record even when an earlier phase
stopped.

Success means that no rule refused a record. It admits no record, approves nothing and is no proof of an independent human
review, of the absence of leakage or of model validity. Whether a record is taken in is decided by the project owner.

The trusted roles are a JSON file outside the repository. Whoever runs the command answers for it:
{"version": 1, "actors": {"project-owner-001": ["project_owner"], "independent-reviewer-001": ["independent_reviewer"]}}
It names one project owner. The report names its version and SHA-256, never what it says. Two ids in it do not prove two people.

The 81 records in fixtures/valid/aegis-examples.json were prepared by an organization. They stay as they are, are counted apart
and count as examples, not as records put forward. When that file does not hold exactly these, nothing is checked.

Nothing is written and nothing is fetched. Findings name records, places and fixed reasons, never values or people.

python benchmarks/feature_timing_admission.py --roles ROLES.json RECORDS.json [MORE.json ...]
"""
import argparse
import hashlib
import os
import re
import sys
import unicodedata
from calendar import monthrange
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

import feature_timing_availability as availability
import feature_timing_catalog as catalog
import feature_timing_reviews as reviews
import feature_timing_semantics as semantics

# TEXT-1: free text

TEXT_FIELDS = {  # every field that the schemas give a free text, a list of them or a text with its source
    "approved_use", "assumption", "basis", "collection_method", "comparison_scope", "dataset_name", "decision_unit",
    "definition", "description", "disagreement", "exceptions", "exclusions", "existing_id", "existing_release_id",
    "explanation", "fallback", "feature_name", "file_name", "limitations", "limits", "mapping_note", "meaning", "method",
    "missing_value_behavior", "name", "notes", "observation", "open_items", "open_question", "original_name",
    "parameter_kinds", "pipeline", "provider", "publisher", "question", "rationale", "reason", "reassess_when",
    "requested_changes", "rule", "scope", "searched", "statement", "step", "steps", "system", "temporal_effect",
    "terms_of_use", "unit", "unmet_conditions", "value", "version", "visible_notice"}
PLACEHOLDERS = {"unknown", "none", "tbd", "t b d", "to be determined", "not known", "n a", "na", "null"}
HIDDEN = {  # Unicode categories whose characters are not seen: controls, formats, surrogates, private use, line separators
    "Cc", "Cf", "Cs", "Co", "Zl", "Zp"}
BLANK = [  # characters of other categories that are drawn as nothing, as a blank or only change the one before
    (0x034F, 0x034F), (0x115F, 0x1160), (0x17B4, 0x17B5), (0x180B, 0x180F), (0x2065, 0x2065), (0x2800, 0x2800),
    (0x3164, 0x3164), (0xFE00, 0xFE0F), (0xFFA0, 0xFFA0), (0xFFF0, 0xFFF8), (0x1D159, 0x1D159), (0xE0000, 0xE0FFF)]
FILLERS = re.compile(r"[\s._?!*/\\|~\u00b7\u2010-\u2015\u2022-]*")  # dots, dashes and the like, which say nothing alone


def _is_hidden(character):
    """The plain space is the only space that is allowed, so that two texts that look the same are the same."""
    category = unicodedata.category(character)
    return (category in HIDDEN or category == "Zs" and character != " " or ord(character) & 0xFFFE == 0xFFFE
            or any(first <= ord(character) <= last for first, last in BLANK))


def _says_nothing(text):
    """Is this whole text a placeholder, whatever its case, width, spacing or punctuation? Used to compare, never to change."""
    plain = unicodedata.normalize("NFKC", text).casefold()
    words = " ".join("".join(part if part.isalnum() else " " for part in plain).split())
    return words in PLACEHOLDERS or FILLERS.fullmatch(plain) is not None


def _strings(value, path="$", field=""):
    """Yield every string in a record with its place and the name of the field that holds it."""
    if isinstance(value, dict):
        for name, item in value.items():
            yield from _strings(item, f"{path}.{name}", name)
    elif isinstance(value, list):
        for position, item in enumerate(value):
            yield from _strings(item, f"{path}[{position}]", field)
    elif isinstance(value, str):
        yield path, field, value


def text_1(records):
    """Does every free text say something, and does no string hide a character?"""
    for record in records:
        for path, field, text in _strings(record):
            if any(map(_is_hidden, text)):
                yield semantics._finding(record, path, "TEXT-1", "error", "the text holds a character that is not seen")
            elif field in TEXT_FIELDS and _says_nothing(text):
                yield semantics._finding(record, path, "TEXT-1", "error", "the text is only a placeholder")


# REF-3: typed references. The schemas leave these places open; all others already name the types that they take.

ALLOWED = {  # what stands at such a place: the types it may lead to
    "reviewed": frozenset(catalog.RECORD_TYPES) - {"review-record"},
    "reassessed": frozenset({"assessment"}),
    "end": frozenset({"source-field", "derived-feature", "learned-transformation"})}


def _open_references(record):
    """Yield the place, the kind of the place and the reference of everything that REF-3 is about."""
    if record["record_type"] == "review-record":
        yield "$.reviewed_record", "reviewed", record["reviewed_record"]
    elif record["record_type"] == "reassessment-trigger":
        for position, reference in enumerate(record.get("affected", [])):
            yield f"$.affected[{position}]", "reassessed", reference
        for position, item in enumerate(record.get("excluded", [])):
            yield f"$.excluded[{position}].record", "reassessed", item["record"]
    elif record["record_type"] == "feature-usage":
        for position, dependency in enumerate(record.get("dependencies", [])):
            for end in ("source", "target"):
                if "record" in dependency[end]:  # the other possibility is a model, cohort or report outside the catalog
                    yield f"$.dependencies[{position}].{end}.record", "end", dependency[end]["record"]


def ref_3(records):
    """Does every such reference lead to a type of record that belongs there? REF-1 reports a record that is not there."""
    for record in records:
        for path, place, reference in _open_references(record):
            if availability._type(reference) not in ALLOWED[place]:
                yield semantics._finding(record, path, "REF-3", "error", "this type of record does not belong here",
                                         reference["record_id"])


# MARK-1: the date that a source gives for itself

DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
# Year first, as in ISO, down to the month or the day, and with a day also with more behind it.
LIKE_A_DATE = re.compile(r"([0-9]{4})(?:-([0-9]{1,2})(?:-([0-9]{1,2})(?:[^0-9].*)?)?|([0-9]{2})([0-9]{2}))")


def _is_two_years(match):
    """Is this a fiscal year such as 2023-24, and not a month?"""
    return match[3] is None and len(match[2] or "") == 2 and int(match[2]) == (int(match[1]) + 1) % 100


def _on_calendar(match):
    """Whether what is written like a date, or like a month, can be one."""
    year, month, day = int(match[1]), int(match[2] or match[4]), int(match[3] or match[5] or 1)
    return 1 <= month <= 12 and year >= 1 and 1 <= day <= monthrange(year, month)[1]


def _marked(kind, text):
    """The outcome and the reason for a date that a source gives, or None when it is a day of the calendar."""
    match = LIKE_A_DATE.fullmatch(text)
    if match and not _on_calendar(match) and not _is_two_years(match):
        return "error", "there is no such day in the calendar"
    if DAY.fullmatch(text):
        return None
    if kind == "snapshot_date":
        return "error", "a snapshot date has to be one day, written as year, month and day"
    return "human_check", "the end of the period is not given as one day, so a person has to read it"


def mark_1(records):
    """Is a snapshot date, or the end of a reporting period, a day of the calendar? A version may be any text."""
    for record in records:
        marker = record.get("declared_marker", {})
        if marker.get("state") == "present" and marker["kind"] in ("snapshot_date", "reporting_period_end"):
            answer = _marked(marker["kind"], marker["value"])
            if answer:
                yield semantics._finding(record, "$.declared_marker.value", "MARK-1", *answer)


# VER-4: what a check really shows. VER-1 says who made it, and Phase 2B whether it is about the right thing.

DESCRIBED = ("steps", "stored_response_sha256", "exceptions")  # VER-1 looks at who checked and when
UNDECIDED = (  # what an assessment says that came to no result
    "indeterminate", "not_established", "conflicting", "not_assessed", "not_determinable", "not_applicable", None)


def _contradiction(check):
    """The reason why a person has to look at what a check says about its exceptions, or None."""
    described, material = check["exceptions"]["state"] == "present", check.get("material_exceptions")
    if material == "none" and (described or check["result"] == "differences_found"):
        return "an exception or a difference stands next to the statement that none matters"
    if material == "resolved":
        return "whether the exceptions were resolved needs a person"
    if material == "unresolved" and not described:
        return "an open exception is stated but not described"
    return None


def _doubt(evidence):
    """The first reason why a check does not show that what it compared is right, or None."""
    check, independent = evidence["verification"], evidence["basis"] in availability.INDEPENDENT
    if check["result"] != "all_compared_items_match":
        return "the check found a difference" if check["result"] == "differences_found" else "the check is inconclusive"
    if check.get("material_exceptions") == "unresolved":
        return "an exception of the check is open"
    if independent and check.get("material_exceptions") not in ("none", "resolved"):
        return "nobody has said whether the exceptions matter"
    return PARTIAL if independent and evidence["coverage"] != "full_for_stated_scope" else None


PARTIAL = "the check did not cover its whole scope"  # it still shows something, so another record may keep to that


def _states_something(record):
    """Does a record say something that evidence can back? A claim without a time and an undecided assessment do not."""
    if record["record_type"] == "temporal-claim":
        return record["statement"]["state"] == "present"
    if record["record_type"] == "assessment":
        return record.get("outcome") not in UNDECIDED
    return record["record_type"] not in ("review-record", "reassessment-trigger")  # these are about the evidence itself


def _names(evidence, record):
    """Is a check about this very record?"""
    return semantics.key(record) in map(semantics.key, evidence.get("about_claims", []))


def _cites(record, evidence):
    """Does a record cite this evidence for itself, and not as something that speaks against it?"""
    return any(semantics.key(reference) == semantics.key(evidence) for field, value in record.items()
               if field not in reviews.NO_SUPPORT for _, reference in semantics.references({"": value}))


def _needs_a_match(record, evidence):
    """Does a record hold only when the check behind it matched, so that not even a confirmed difference can back it?"""
    return (semantics.key(evidence) in availability._relied_evidence(record) or _names(evidence, record)
            or record.get("outcome") in (availability.POSITIVE, "supported"))  # "supported" is about a learned step


def _resting_on(record, evidence):
    """The outcome and the reason for a record that cites, or is contradicted by, a doubtful check, or None."""
    doubt = _doubt(evidence)
    if doubt and _cites(record, evidence):
        limited = doubt == PARTIAL or "confirmed_discrepancy" in evidence
        if limited and not _needs_a_match(record, evidence):
            return "human_check", "whether the record says no more than this check shows needs a person"
        return "not_established", doubt
    if evidence["verification"]["result"] == "differences_found" and _names(evidence, record):
        return "human_check", "a check found a difference in what this record says"
    return None


def ver_4(records):
    """Does a check show what it is said to show, and does nothing rest on a doubtful one?"""
    view = availability.view(records)
    checks = [record for record in view.known.values() if "verification" in record]
    for evidence in checks:
        if semantics.key(evidence) not in view.replaced:
            yield from _own_problems(evidence)
        for record in filter(_states_something, availability._standing(view)):  # also when the check itself was replaced
            answer = _resting_on(record, evidence)
            if answer:
                yield semantics._finding(evidence, "$.verification", "VER-4", *answer, record["record_id"])


def _own_problems(evidence):
    """What a check says about itself that it cannot say, whoever cites it."""
    for field in DESCRIBED:
        if availability._is_assumed(evidence["verification"][field]):
            yield semantics._finding(evidence, f"$.verification.{field}", "VER-4", "not_established",
                                     "this part of the check is only assumed")
    contradiction = _contradiction(evidence["verification"])
    if contradiction:
        yield semantics._finding(evidence, "$.verification.material_exceptions", "VER-4", "human_check", contradiction)


# The trusted roles. Phase 2C reads a bare map; here the file also has a version, and what contradicts itself is refused.

WRONG_FORM = "the file of trusted roles does not have the expected form"
IN_CONFLICT = "the trusted roles contradict each other"


class RolesError(Exception):
    """The file of trusted roles cannot be used. The message never repeats what is in it, which might be a name."""


class Roles(NamedTuple):
    version: int
    sha256: str
    actors: dict  # actor id -> list of trusted roles


def read_roles(path, repository=semantics.ROOT):
    """Read the trusted roles strictly. They are private, so they may not lie in a repository, not even as a link."""
    try:
        places = {Path(os.path.abspath(path)), path.resolve()}
        roots = {semantics.ROOT, Path(os.path.abspath(repository)), repository.resolve()}
        if any(place.is_relative_to(root) for place in places for root in roots):
            raise RolesError("the file of trusted roles has to be kept outside the repository")
        data = path.read_bytes()
    except (OSError, RuntimeError):  # Python 3.12 reports a link that leads to itself as a RuntimeError
        raise RolesError("the file of trusted roles cannot be read") from None
    try:
        content = catalog.parse_json(data)
    except catalog.CatalogError as error:
        raise RolesError(IN_CONFLICT if str(error) == "an object repeats a key" else WRONG_FORM) from None
    if not (isinstance(content, dict) and set(content) == {"version", "actors"} and type(content["version"]) is int
            and content["version"] > 0 and isinstance(content["actors"], dict)
            and all(reviews.PERSON.fullmatch(person) and isinstance(names, list)
                    and all(isinstance(name, str) and name in reviews.ROLES for name in names)
                    for person, names in content["actors"].items())):
        raise RolesError(WRONG_FORM)
    if any(len(set(names)) != len(names) or {reviews.OWNER, reviews.REVIEWER} <= set(names)
           for names in content["actors"].values()):
        raise RolesError(IN_CONFLICT)
    if len(_owners(content["actors"])) > 1:  # the approved design knows one owner; whether there may be more is not settled
        raise RolesError("the trusted roles name more than one project owner")
    return Roles(content["version"], hashlib.sha256(data).hexdigest(), content["actors"])


def _owners(actors):
    return [person for person, names in actors.items() if reviews.OWNER in names]


def _needed_role(record):
    """The place, the person and the role that a record needs of this person, or None when nothing in it depends on a role."""
    if "actor_role" in record:
        return "$.actor", record["actor"]["actor_id"], record["actor_role"]  # the roles never know an organization
    if record.get("basis") in availability.INDEPENDENT:
        return "$.verification.verifier", reviews._verifier(record), reviews.REVIEWER
    return None


def _role_problem(actors, person, role):
    """The outcome and the reason when the trusted roles do not give a person the role that is needed, or None."""
    names = actors.get(person)
    if not names:
        return "not_checked", "the trusted roles name no role for this person"
    if role == reviews.REVIEWER and reviews.OWNER in names:
        return "error", "a project owner is no independent reviewer or verifier"
    if role not in names:
        return "error", "the trusted roles do not give this person the role that is needed here"
    if role in (reviews.REVIEWER, reviews.OWNER) and len(_owners(actors)) != 1:
        return "not_checked", "the trusted roles do not name exactly one project owner, so nobody is known to be someone else"
    return None


def _in_force(records):
    """The records that no other one replaces, and the replaced ones that such a record still rests on, reviews or approves."""
    view = availability.view(records)
    citing = _citing(view.known)
    for identity, record in view.known.items():
        if record["record_type"] == "review-record" and _conclusion(record) == "positive":
            citing.setdefault(semantics.key(record["reviewed_record"]), set()).add(identity)
    return [record for identity, record in view.known.items() if _reached(citing, identity) - view.replaced]


def role_1(records, actors):
    """Do the trusted roles give everyone the role that a record states, and every independent verifier that of a reviewer?"""
    for record in _in_force(records):
        needed = _needed_role(record)
        problem = needed and _role_problem(actors or {}, *needed[1:])
        if problem:
            yield semantics._finding(record, needed[0], "ROLE-1", *problem)


# PREP-1: who answers for a record

EXAMPLES = semantics.ROOT / "catalog/feature-timing/fixtures/valid/aegis-examples.json"
EXAMPLES_SHA256 = "66a0d950b8c37f07cb107b9ec682cd4d35d6058e388027ec5afda0e0a9a503b5"  # of the sorted record hashes


class ExamplesError(Exception):
    """The approved examples cannot be told apart from new records. The message never repeats what is in the file."""


@lru_cache
def _historical():
    """The hashes of the 81 approved examples that an organization prepared. Anything but exactly these raises ExamplesError."""
    try:
        content = catalog.parse_json(EXAMPLES.read_bytes())
    except OSError:
        raise ExamplesError("cannot be read") from None
    except catalog.CatalogError:
        raise ExamplesError("is no valid JSON") from None
    if not (isinstance(content, dict) and isinstance(content.get("records"), list)):
        raise ExamplesError("holds no list of records")
    try:
        if not all(isinstance(record, dict) for record in content["records"]):
            raise ValueError
        hashes = sorted(map(reviews._hash, content["records"]))
    except (catalog.CatalogError, ValueError):  # rfc8785 raises a ValueError
        raise ExamplesError("holds something that is no record") from None
    if hashlib.sha256("\n".join(hashes).encode()).hexdigest() != EXAMPLES_SHA256:
        raise ExamplesError("does not hold the approved records")
    return frozenset(hashes)


def is_historical(record):
    """Is this exactly one of the 81 examples? They are kept as they are and are no records put forward."""
    return reviews._hash(record) in _historical()


def prep_1(records):
    """Does a person answer for every record but the 81 examples? Whether that person did the work cannot be seen here."""
    for record in records:
        if record["prepared_by"]["actor_type"] == "organization" and not is_historical(record):
            yield semantics._finding(record, "$.prepared_by", "PREP-1", "not_established",
                                     "only an organization is named, so no person answers for the record")


# Findings that are not certain. Whether one is refused depends on what rests on the record that it is about, never on its rule.

# What an assessment comes to, by its outcome. A missing proof is no proof of the opposite, so it is no negative conclusion.
POSITIVE = {
    availability.POSITIVE, "supported", "observed", "confirmed", "demonstrated_in_scope", "uses_post_decision_information"}
NEGATIVE = {  # as definite as a positive one, so it needs evidence as well
    availability.NEGATIVE, "not_ready", "not_observed_in_window", "excluded", "no_material_effect_in_stated_test",
    "no_such_use_found"}
NO_CONCLUSION = {*filter(None, UNDECIDED), "potential_not_proven", "not_demonstrated"}
NOT_RESTED_ON = (  # a review or a trigger is about these records and does not repeat what they say
    *reviews.NO_SUPPORT, "reviewed_record", "affected", "excluded")


class Bearing(NamedTuple):
    supports: bool | None  # whether what a finding is about affects a definite conclusion, or None when that is not known
    record: str  # such a claim, assessment or review, the one with the finding before all others
    conclusion: str  # "positive" or "negative", or nothing when there is none


def _conclusion(record):
    """What a record comes to: "positive", "negative" or "undecided".

    None when it concludes nothing by itself, or when nobody has said what its outcome means. A stated time and a finished
    review or an approval are positive.
    """
    if record["record_type"] == "temporal-claim":
        return "positive" if record["statement"]["state"] == "present" else "undecided"
    if record["record_type"] == "review-record":
        return "positive" if record["status"] in (reviews.FINISHED, "project_approved") else "undecided"
    if record["record_type"] == "assessment":
        outcome = record.get("outcome")  # an assessment that belongs to another source has none here
        return next((name for name, outcomes in (("positive", POSITIVE), ("negative", NEGATIVE), ("undecided", NO_CONCLUSION))
                     if outcome in outcomes), None)
    return None


def _citing(known):
    """Map the key of each record to the keys of the records that cite it for themselves."""
    citing = {identity: set() for identity in known}
    for identity, record in known.items():
        for field, value in record.items():
            for _, reference in semantics.references({"": value}) if field not in NOT_RESTED_ON else ():
                citing.setdefault(semantics.key(reference), set()).add(identity)
    return citing


def _older(known, identity):
    """The keys of the versions that a record replaces, also over others."""
    seen, record = {identity}, known[identity]
    while record and "supersedes" in record and semantics.key(record["supersedes"]["record"]) not in seen:
        seen.add(semantics.key(record["supersedes"]["record"]))
        record = known.get(semantics.key(record["supersedes"]["record"]))
    return seen - {identity}


def _dependents(known):
    """The same, and what may rest on a record without citing it: what evidence is about, and what cites a replaced version."""
    citing = _citing(known)
    return {identity: citing[identity].union(map(semantics.key, record.get("about_claims", [])),
                                             *(citing.get(old, ()) for old in _older(known, identity)))
            for identity, record in known.items()}


def _against(known):
    """Map the key of each record to those of the records that it, or a version that it replaces, may speak against.

    conflicts_with goes both ways. conflicting_evidence speaks against the record that names it. A review and a trigger may
    speak against the records that they are about.
    """
    against = {identity: set() for identity in known}
    for identity, record in known.items():
        reviewed = [record["reviewed_record"]] if "reviewed_record" in record else []
        against[identity].update(map(semantics.key, record.get("affected", []) + reviewed))
        for reference in record.get("conflicts_with", []):
            against[identity].add(semantics.key(reference))
        for reference in record.get("conflicts_with", []) + record.get("conflicting_evidence", []):
            against.setdefault(semantics.key(reference), set()).add(identity)
    return {identity: against[identity].union(*(against.get(old, ()) for old in _older(known, identity))) for identity in known}


def _question(known, record):
    """The field, the party and the channel that a claim, an access or an assessment of availability is about, or nothing.

    A claim about a publication is about a file and a channel.
    """
    if record.get("dimension") == "publication":
        return {"source-release": record["subject"]["record_id"], "channel": record["publication_channel"]["channel_id"]}
    if record["record_type"] != "assessment":
        other_time = record["record_type"] == "temporal-claim" and record["dimension"] != "actual_availability"
        return {} if other_time else availability._who(record)
    if record.get("family") != "point_in_time_availability":
        return {}
    context = known.get(semantics.key(record["decision_context"]), {}) if "decision_context" in record else {}
    asked = {name: context.get(field, {}).get("value", {}).get(kind)
             for name, (field, kind) in zip(("party", "channel"), availability.ACCESS_IDS)}
    return {availability._type(record["subject"]): record["subject"]["record_id"]} | {
        name: value for name, value in asked.items() if value}


def _same_question(first, second):
    """Phase 2B weighs these against each other whether one cites the other or not. What is left open may be the same."""
    fields = [asked.keys() - {"party", "channel"} for asked in (first, second)]
    return bool(fields[0]) and fields[0] == fields[1] and all(second.get(name, value) == value for name, value in first.items())


def _reached(dependents, *starts):
    """Some records and everything that rests on them, also over others."""
    reached, waiting = set(), list(starts)
    while waiting:
        identity = waiting.pop()
        if identity not in reached:
            reached.add(identity)
            waiting += dependents.get(identity, ())
    return reached


def _about_the_same(known, affected):
    """The claims and assessments about a question that one of these records is about, but no undecided or replaced ones."""
    asked = [_question(known, known[identity]) for identity in affected if identity in known]
    replaced = {semantics.key(record["supersedes"]["record"]) for record in known.values() if "supersedes" in record}
    return {identity for identity, record in known.items()
            if record["record_type"] in ("temporal-claim", "assessment") and _conclusion(record) != "undecided"
            and identity not in replaced and any(_same_question(question, _question(known, record)) for question in asked)}


def bearing(records, finding):
    """Is a definite conclusion affected by the record that a finding is about, or by the one that it names, or is one such?

    It is when it rests on the record, when the record may speak against it or against what it rests on, and when one of the
    records that are affected is about the same field, party and channel as the conclusion. No is only the answer when, besides,
    something that is known to be undecided rests on the record and on everything else that it affects. Records that were
    replaced count when others are tied to them, so the correction of an uncertain time does not clear the finding on the old
    record.
    """
    known = semantics.index(records)
    dependents, start = _dependents(known), (finding.record, finding.version)
    named = {identity for identity in known if identity[0] == finding.related}
    against = _against(known)
    affected = _reached({identity: dependents[identity] | against[identity] for identity in known}, start, *named)
    if start not in known or known[start]["record_type"] != "decision-context":  # that is only about the results that use it
        affected |= _about_the_same(known, affected)
    conclusions = {identity: _conclusion(known[identity]) if identity in known else None for identity in affected}
    definite = sorted((identity != start, identity) for identity, answer in conclusions.items()
                      if answer in ("positive", "negative"))
    if definite:
        first = definite[0][1]
        return Bearing(True, first[0], conclusions[first])
    unknown = finding.related and not named or any(
        identity not in known or conclusions[identity] is None and known[identity]["record_type"] == "assessment"
        or not any(conclusions[later] == "undecided" for later in _reached(dependents, identity)) for identity in affected)
    return Bearing(None if unknown else False, "", "")


def _with_bearing(line, answer):
    """The line of a finding that is not certain, with the reason why it is refused or left open."""
    if answer.supports:
        return f"{line} [a definite {answer.conclusion} conclusion is affected by it, so it is refused: {answer.record}]"
    return f"{line} [no definite conclusion is affected by it, so it stays open]" if answer.supports is False else (
        f"{line} [whether a definite conclusion is affected by it is not known, so it is refused]")


# The whole gate

RULES = {"TEXT-1": text_1, "REF-3": ref_3, "MARK-1": mark_1, "VER-4": ver_4}


def check(records, repository=None, actors=None):
    """Return the findings of every stage by its name, in the order of the stages, or None for a phase that was not run.

    Phase 2A, 2B and 2C are asked as they are. A stop of Phase 2A stops 2B and 2C, but no rule of this file.
    """
    phases = reviews.check(records, repository, actors or None)
    of_2b = [item for item in phases.before if item.rule in reviews.OF_PHASE_2B]
    own = {name: rule(records) for name, rule in RULES.items()}
    own |= {"ROLE-1": role_1(records, actors), "PREP-1": prep_1(records)}
    return {"Phase 2A": [item for item in phases.before if item.rule not in reviews.OF_PHASE_2B],
            "Phase 2B": of_2b if phases.judged else None, "Phase 2C": phases.reviews if phases.judged else None,
            **{name: sorted(set(found)) for name, found in own.items()}}


def _lines(stages, records):
    """The findings, each with its stage: those that need a person, those that stay open and those that are refused."""
    for_people, still_open, refused = [], [], []
    for name, item in ((name, item) for name, found in stages.items() for item in found or []):
        line = f"{name}: {semantics._line(item)}"
        if item.outcome == "human_check":
            for_people.append(line)
        elif item.outcome == "indeterminate":
            answer = bearing(records, item)
            (still_open if answer.supports is False else refused).append(_with_bearing(line, answer))
        else:
            refused.append(line)
    return for_people, still_open, refused


def _undecided(records):
    """The assessments that came to no conclusion, without those that a newer one replaced."""
    view = availability.view(records)
    return [f"Undecided: {record['record_id']} version {record['record_version']}: $.outcome: {record['outcome']}: "
            "it states no conclusion and is not resolved" for identity, record in sorted(view.known.items())
            if record["record_type"] == "assessment" and _conclusion(record) == "undecided" and identity not in view.replaced]


def _state(found):
    """What a stage came to. Nothing here says that a stage confirmed anything."""
    if found is None:
        return "not run, because Phase 2A did not pass"
    counts = Counter(item.outcome for item in found)
    people = counts.pop("human_check", 0)
    others = ", ".join(f"{count} {outcome}" for outcome, count in sorted(counts.items())) or "no refusal"
    return f"{others}, {people} for a person"


def _counted(records):
    """Keep the historical examples apart from the records that somebody puts forward."""
    old, total = sum(map(is_historical, records)), len(records)
    new = total - old
    return (f"{total} record{'s' * (total != 1)}: {new} looked at as {'records' if new != 1 else 'a record'} put forward, "
            f"{old} historical example{'s' * (old != 1)} of an organization counted apart.")


def _summary(places, still_open):
    one = still_open == 1
    left = (f"{still_open} finding{' is' if one else 's are'} indeterminate. No definite conclusion is affected by "
            f"{'it' if one else 'them'}, but {'it is' if one else 'they are'} not resolved. ") if still_open else ""
    return (f"No rule refused a record. {left}{places} place{'s need' if places != 1 else ' needs'} a person and "
            f"{'are' if places != 1 else 'is'} not confirmed. No record is admitted or approved by this. It is no proof of an "
            "independent human review, of the absence of leakage or of model validity.")


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Check records before a person decides whether the catalog takes them in.")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--repository", type=Path, default=semantics.ROOT, help="local Git copy that holds the cited files")
    parser.add_argument("--roles", type=Path, help="JSON file outside the repository with the trusted roles of actor ids")
    options = parser.parse_args(arguments)
    try:
        roles = read_roles(options.roles, options.repository) if options.roles else None
        _historical()
        records, problems = semantics._read(catalog.load_schemas(), options.files)
    except RolesError as error:
        return f"{error}, so nothing was checked."
    except ExamplesError as error:
        return f"the file of the 81 approved examples {error}, so nothing was checked."
    except catalog.SchemaSetError as error:
        return f"schema set: {error}"
    if problems:
        return "\n".join([*problems, "The structure is wrong, so no other rule was run."])
    stages = check(records, options.repository, roles.actors if roles else None)
    for_people, still_open, refused = _lines(stages, records)
    undecided = _undecided(records)
    for line in for_people + still_open + undecided:
        print(line)
    print(_counted(records))
    if undecided:
        some = f"{len(undecided)} assessments" if len(undecided) > 1 else "1 assessment"
        print(f"{some} came to no conclusion and {'are' if len(undecided) > 1 else 'is'} not resolved.")
    print(f"Trusted roles: version {roles.version}, SHA-256 {roles.sha256}" if roles else "Trusted roles: none were given")
    for name, found in stages.items():
        print(f"Stage {name}: {_state(found)}")
    if refused:
        return "\n".join(refused)
    print(_summary(len(for_people), len(still_open)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
