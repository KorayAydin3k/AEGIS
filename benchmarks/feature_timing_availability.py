"""Check that every record saying a value was, or was not, available at decision time is backed by its evidence.

Phase 2B of the Feature Timing Catalog, on top of feature_timing_semantics.py. All files are read as one catalog. The
structural check and then the Phase 2A rules run first. A structural problem, an error of Phase 2A or missing time zone data
stops the rest.
Rules: DA-1 to DA-8, DER-2, CON-1, VER-1, PUB-1 and LABEL-1. Each finding has one outcome:

error            records contradict each other, the calendar or the cited file
not_established  the evidence does not support the result; this does not show that the value was available or unavailable
indeterminate    the order of two times is not certain
not_checked      something needed for the check is missing here, such as a commit or the time zone package
human_check      only a person can say whether the evidence supports the record, also when an open conflict speaks against it

Everything but human_check makes the command fail. human_check does not, because no program can settle it, but every such
place is listed. Success means that no rule refused a record. Open conflicts of positive claims and of their evidence are
listed; conflicts between other records may not be. Success is no statement about leakage, performance, model validity or
human review. Records that a newer one replaces are not judged.

Nothing is written and nothing is fetched. These rules read no file and nothing from Git; only the Phase 2A rules look up cited
files. Findings name records, places and fixed reasons, never values.

python benchmarks/feature_timing_availability.py RECORDS.json [MORE.json ...]
"""
import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

import feature_timing_catalog as catalog
import feature_timing_semantics as semantics

POSITIVE = "supported_in_scope"
NEGATIVE = "not_available_through_release_and_channel"
ASSESSED = (POSITIVE, NEGATIVE, "indeterminate", "not_established", "conflicting")  # every outcome but not_assessed
INDEPENDENT = ("independently_checked", "independently_verified")
ACCESS_IDS = (("accessing_party", "party_class"), ("access_channel", "channel_id"))
NOT_OBTAINED = {"access_denied": "access was denied", "stored_only": "storage is not access",
                "asserted_only": "an assertion is not access"}  # the other results of an access gave the value


class View(NamedTuple):
    known: dict  # semantics.index of the records
    replaced: frozenset  # the keys that the supersedes of any known record names
    places: dict | None  # (record id, version, path) -> LOC-1 outcome, or None when Phase 2A was not run


def view(records, integrity=None):
    """Read the catalog once for all rules. integrity holds the findings of semantics.check."""
    known = semantics.index(sorted(records, key=catalog.canonical_bytes))  # so that the order of the records never matters
    replaced = frozenset(semantics.key(record["supersedes"]["record"]) for record in known.values() if "supersedes" in record)
    places = None if integrity is None else {(item.record, item.version, item.path): item.outcome
                                             for item in integrity if item.rule == "LOC-1"}
    return View(known, replaced, places)


# Time. The calendar work is done by semantics.stretch and semantics.order. None always means that the answer is not certain.

def _placed(*points):
    """The stretches of points, or None when one is missing, follows a calendar rule or has no place in time (see TIME-1)."""
    if any(point is None or point["granularity"] == "rule" for point in points):
        return None
    try:
        return [semantics.stretch(point) for point in points]
    except semantics.Unusable:
        return None


def _order(first, second):
    """semantics.order for points that have a place in time, and None for all others."""
    return semantics.order(first, second) if _placed(first, second) else None


def _bound(boundary, stretch):
    """The moment at which a latest limit ends. An exclusive limit leaves out its whole day, minute or other unit."""
    return stretch.end if boundary["inclusive"] else stretch.start


def _by_days(limit, point):
    """Does a limit reach a point when a zone is unknown? Only whole days that lie far enough apart can tell."""
    return {"before": True, "after": False}.get(semantics.order(point, limit))


def covers(boundary, point):
    """Does a latest limit reach a point?"""
    placed = _placed(boundary["limit"], point)
    if placed is None:
        return None
    limit, reached = placed
    if not (limit.zone_known and reached.zone_known):
        return boundary == {"limit": point, "inclusive": True} or _by_days(boundary["limit"], point)
    if reached.end <= _bound(boundary, limit):
        return True
    return False if reached.start >= _bound(boundary, limit) else None


def reaches(boundary, other):
    """Does a latest limit reach another latest limit?"""
    placed = _placed(boundary["limit"], other["limit"])
    if placed is None:
        return None
    if not all(stretch.zone_known for stretch in placed):
        return boundary == other or _by_days(boundary["limit"], other["limit"])
    return _bound(boundary, placed[0]) >= _bound(other, placed[1])


FIRST = {"exact": "at", "date_only": "on", "month": "in", "reporting_period": "first_day", "interval": "start",
         "not_before": "boundary"}  # where a temporal value of each form holds its first and its last point
LAST = {"exact": "at", "date_only": "on", "month": "in", "reporting_period": "last_day", "interval": "end",
        "not_after": "boundary"}


def _limit(value, fields):
    """The first or last point of a temporal value as a limit, or None when it is open or follows a calendar rule."""
    point = value.get(fields.get(value["form"]))
    if point is None:
        return None
    limit = point if "limit" in point else {"limit": point, "inclusive": True}
    return None if limit["limit"]["granularity"] == "rule" else limit


def earliest(value):
    """The earliest point at which something can have happened, or None when that is open or follows a calendar rule."""
    first = _limit(value, FIRST)
    return first and first["limit"]


def latest(value):
    """The latest point at which something can have happened, or None when that is open or follows a calendar rule."""
    last = _limit(value, LAST)
    return last and last["limit"]


def _over_before(last, first):
    """Is what ends with one limit certainly over before what starts with another? Either may leave out its whole unit."""
    placed = _placed(last and last["limit"], first and first["limit"])
    if placed is None:
        return False
    end, start = placed
    if not (end.zone_known and start.zone_known):
        return semantics.order(last["limit"], first["limit"]) == "before"
    return _bound(last, end) <= (start.start if first["inclusive"] else start.end)


def _surely_before(value, other):
    """Is what happened at one temporal value certainly over before the other can start?"""
    return _over_before(_limit(value, LAST), _limit(other, FIRST))


def follows(boundary, value):
    """Does a latest limit reach the latest point at which something can have happened?"""
    if latest(value) is None:
        return None
    closing = {"not_after": "boundary", "interval": "end"}.get(value["form"])  # these two may leave out their last unit
    return reaches(boundary, value[closing]) if closing else covers(boundary, latest(value))


def bases(limit, point):
    """Name every reason that really shows a limit to be before a point."""
    if _order(limit, point) != "before":
        return set()
    earlier, later = _placed(limit, point)
    instants = limit["granularity"] == point["granularity"] == "instant"
    zones = [item.get("zone", item.get("original_zone")) for item in (limit, point)]
    holds = {"reliable_instants": instants,
             "different_days_same_known_zone": not instants and zones[0] == zones[1] and zones[0]["kind"] != "unknown",
             "three_calendar_day_gap_zone_uncertain": later.first_day - earlier.last_day >= 3}
    return {name for name, held in holds.items() if held}


# The records that claim a value was available

def _gives_time(claim):
    """Say whether a record is a claim that states when a value was actually available."""
    return (claim["record_type"] == "temporal-claim" and claim["dimension"] == "actual_availability"
            and claim["statement"]["state"] == "present")


def _standing(view):
    """The records that no other record replaces. Only these are judged."""
    return (record for identity, record in view.known.items() if identity not in view.replaced)


def _based_on(view, basis):
    """The positive claims with this basis."""
    return (record for record in _standing(view) if _gives_time(record) and record["availability_basis"] == basis)


def _assessed(view, *outcomes):
    """The assessments of availability at decision time that have one of these outcomes."""
    return (record for record in _standing(view) if record["record_type"] == "assessment"
            and record["family"] == "point_in_time_availability" and record.get("outcome") in outcomes)


def _listed(view, assessment):
    """Yield the place, the reference and the claim, or None, for every claim that a positive assessment lists."""
    for position, reference in enumerate(assessment["support"]["availability_claims"]):
        yield f"$.support.availability_claims[{position}]", reference, view.known.get(semantics.key(reference))


def _relied_on(view):
    """Yield what positive assessments rely on: each assessment, place, reference and claim, or None."""
    for assessment in _assessed(view, POSITIVE):
        for path, reference, claim in _listed(view, assessment):
            yield assessment, path, reference, claim


def _context(view, assessment):
    """The decision context of an assessment of availability, or None when it is not in the catalog. The schema requires one."""
    return view.known.get(semantics.key(assessment["decision_context"]))


def _is_assumed(field):
    """Does a field have a value whose source is only an assumption? That is no evidence for the value."""
    return "assumption" in field.get("source", {})


def _times(view, assessment):
    """The times of the decision and the score, as far as the context of an assessment gives them."""
    context = _context(view, assessment) or {}
    return {what: context[f"{what}_time"]["value"] for what in ("decision", "score")
            if "value" in context.get(f"{what}_time", {})}


def support(view, assessment):
    """The claims that a positive assessment rests on, also through other claims, and the evidence that these rely on."""
    return _chain(view, assessment["support"]["availability_claims"])


def _chain(view, references):
    """Every known record that these references to claims lead to. Contexts, fields and releases are no part of it."""
    waiting, chain = list(references), {}
    while waiting:
        identity = semantics.key(waiting.pop())
        record = view.known.get(identity)
        if record is None or identity in chain:
            continue
        chain[identity] = record
        waiting += record.get("input_claims", []) + _evidence_behind(record)
        if "publication_support" in record:
            waiting.append(record["publication_support"]["publication_claim"])
    return list(chain.values())


def _evidence_behind(claim):
    """The references to the evidence of an availability. What a claim only lists under evidence is no part of it."""
    published = claim.get("publication_support", {})
    behind = [published[name] for name in ("publication_verification", "field_presence") if name in published]
    return behind + ([claim["direct_access_support"]["evidence"]] if "direct_access_support" in claim else [])


# Direct access evidence

def _by_access(view):
    """Yield every positive claim by direct access, the reference to its evidence and that evidence, or None."""
    for claim in _based_on(view, "direct_access_evidence"):
        reference = claim["direct_access_support"]["evidence"]
        yield claim, reference, view.known.get(semantics.key(reference))


def _on_evidence(claim, reference, rule, reason, outcome="not_established"):
    """A finding about the evidence of a claim stands on the claim and names the evidence."""
    return semantics._finding(claim, "$.direct_access_support.evidence", rule, outcome, reason, reference["record_id"])


def _observations(view):
    """Yield the claims whose evidence is an observed access, with what was observed. DA-1 reports all other claims."""
    for claim, reference, evidence in _by_access(view):
        if evidence and evidence["evidence_type"] == "direct_access_observation":
            yield claim, reference, evidence["access_observation"]


def da_1(view):
    """Was the value really obtained?"""
    for claim, reference, evidence in _by_access(view):
        if evidence is None:
            yield _on_evidence(claim, reference, "DA-1", "the evidence is not in the catalog")
        elif evidence["evidence_type"] != "direct_access_observation":
            yield _on_evidence(claim, reference, "DA-1", "the evidence is not an observed access")
        else:
            for reason in _not_obtained(evidence):
                yield _on_evidence(claim, reference, "DA-1", reason)
    for assessment, path, reference, claim in _relied_on(view):
        if claim is None or not _gives_time(claim):
            yield semantics._finding(assessment, path, "DA-1", "not_established", "the claim gives no time of availability",
                                     reference["record_id"])


def _not_obtained(evidence):
    """Yield every reason why an observed access does not show that the value was obtained."""
    result = evidence["access_observation"]["access_result"]
    if result in NOT_OBTAINED:
        yield NOT_OBTAINED[result]
    yield from _access_not_verified(evidence)


def _access_not_verified(evidence):
    """Yield every reason why an observed access is not shown to have happened, whatever its result."""
    if evidence["basis"] == "repository_reproducible":
        corroboration = evidence["access_observation"]["corroboration"]
        if not any("repository" in source for source in corroboration.get("sources", [])):
            yield "nothing in the repository reproduces the access"
        if evidence["coverage"] != "full_for_stated_scope":
            yield "the evidence does not cover its whole scope"
    elif evidence["basis"] != "independently_verified" or _surely_before(  # the schema requires this time for such a basis
            evidence["verification"]["verified_at"]["value"], evidence["access_observation"]["accessed_at"]):
        yield "the access is not verified"


def da_2(view):
    """Is the evidence about the same field and the same release?"""
    for claim, reference, observation in _observations(view):
        if observation["source_field"]["record_id"] != claim["subject"]["record_id"]:
            yield _on_evidence(claim, reference, "DA-2", "the evidence is about another field")
        if "source_release" not in claim:
            yield _on_evidence(claim, reference, "DA-2", "the claim names no release")
        seen = observation["observed_object"]
        if "system_extract" in seen:
            yield _on_evidence(claim, reference, "DA-2", "a claim cannot name a system extract")
        elif "source_release" in claim and not _same_release(view, claim["source_release"], seen["release"]):
            yield _on_evidence(claim, reference, "DA-2", "the evidence is about another release")
    for assessment, path, reference, claim in _relied_on(view):
        if claim and _gives_time(claim) and not _same_subject(view, claim["subject"], assessment["subject"]):
            yield semantics._finding(assessment, path, "DA-2", "not_established", "the claim is about another field",
                                     reference["record_id"])


def _same_subject(view, first, second):
    """Say whether two references name one field or feature. A version that is computed in another way is another feature."""
    if first["record_id"] != second["record_id"]:
        return False
    if first["record_version"] == second["record_version"] or _type(first) != "derived-feature":
        return True
    versions = [view.known.get(semantics.key(reference)) for reference in (first, second)]
    return all(versions) and semantics.key(versions[0]["derivation"]) == semantics.key(versions[1]["derivation"])


def _type(reference):
    """The type of the record that a reference names, which its id holds also when the record is not in the catalog."""
    return reference["record_id"].split(":")[1]


def _same_release(view, first, second):
    """Say whether two references name one release: by id, and by version or by the bytes of both release records."""
    if first["record_id"] != second["record_id"]:
        return False
    if first["record_version"] == second["record_version"]:
        return True
    records = [view.known.get(semantics.key(reference)) for reference in (first, second)]
    return all(records) and records[0]["sha256"] == records[1]["sha256"]


def _saw_release(view, observation, release):
    """Did an access reach this release? A system extract is none."""
    seen = observation["observed_object"]
    return "release" in seen and _same_release(view, release, seen["release"])


def da_3(view):
    """Was it the same party, and all of it? Does the claim name the party of the decision context?"""
    for claim, reference, observation in _observations(view):
        same_party = observation["accessing_party"]["party_class"] == _claimed(claim, "accessing_party", "party_class")
        whole = observation["party_coverage"]["extent"] == "whole_class"
        if not same_party:
            yield _on_evidence(claim, reference, "DA-3", "the party differs")
        if not whole:
            yield _on_evidence(claim, reference, "DA-3", "access was seen for part of the party only")
        if same_party and whole and _same_channel(claim, observation):
            yield _on_evidence(claim, reference, "DA-3", "the ids of party and channel agree; whether they mean the same "
                                                          "people and route needs a person", "human_check")
    yield from _unlike_context(view, "DA-3", "accessing_party", "party_class", "the party differs")


def _unlike_context(view, rule, field, name, reason):
    """Yield a finding wherever a claim names another party or channel than the decision context, if that names one."""
    for assessment, path, reference, claim in _relied_on(view):
        context = _context(view, assessment)
        if (context and claim and _gives_time(claim) and "value" in context[field]
                and context[field]["value"][name] != _claimed(claim, field, name)):
            yield semantics._finding(assessment, path, rule, "not_established", reason, reference["record_id"])


def _claimed(claim, field, name):
    """The id of the party or channel that a positive claim names; its schema requires both."""
    return claim["access"][field]["value"][name]


def _same_channel(claim, observation):
    """The channel of the access itself, not the one through which the evidence was collected."""
    return observation["access_channel"]["channel_id"] == _claimed(claim, "access_channel", "channel_id")


def da_4(view):
    """Was it the same channel? Does the claim name the one of the decision context?"""
    for claim, reference, observation in _observations(view):
        if not _same_channel(claim, observation):
            yield _on_evidence(claim, reference, "DA-4", "the channel differs")
    yield from _unlike_context(view, "DA-4", "access_channel", "channel_id", "the channel differs")


def da_5(view):
    """Does the latest time that is claimed allow for the access?"""
    for claim, reference, observation in _observations(view):
        allowed = covers(claim["statement"]["value"]["boundary"], latest(observation["accessed_at"]))
        if allowed is None:
            yield _on_evidence(claim, reference, "DA-5", "it is not certain that the claim allows for the access",
                               "indeterminate")
        elif not allowed:
            yield _on_evidence(claim, reference, "DA-5", "the claim says earlier than the access shows", "error")


def da_6(view):
    """Was the value surely there before the decision and the score, and for the reason that is given?"""
    for assessment in _assessed(view, POSITIVE):
        times, claims = _times(view, assessment), list(_listed(view, assessment))
        limits = [(claim, claim["statement"]["value"]["boundary"]["limit"]) for _, _, claim in claims
                  if claim and _gives_time(claim) and claim["statement"]["value"]["form"] == "not_after"]
        problems = [(claim, problem) for claim, limit in limits for problem in _not_before(limit, times)]
        for claim, (outcome, reason) in problems:
            yield semantics._finding(assessment, "$.support.ordering_basis", "DA-6", outcome, reason, claim["record_id"])
        # The basis is only wrong for sure when nothing is missing and every order is certain.
        held = {basis for _, limit in limits for time in times.values() for basis in bases(limit, earliest(time))}
        if (not problems and len(times) == 2 and len(limits) == len(claims)
                and assessment["support"]["ordering_basis"] not in held):
            yield semantics._finding(assessment, "$.support.ordering_basis", "DA-6", "error",
                                     "the stated basis for the order does not hold")


def _not_before(limit, times):
    """Return an outcome and a reason for each time that a limit is after, or one of each when an order is not certain."""
    late = [what for what, time in times.items() if _order(limit, latest(time)) == "after"]
    if late:
        return [("not_established", f"the time is not before the {what}; this does not show that the value was unavailable")
                for what in late]
    if all(_order(limit, earliest(time)) == "before" for time in times.values()):
        return []
    return [("indeterminate", "it is not certain that the time is before the decision and the score")]


def da_7(view):
    """Was the value seen, or only the field?"""
    for claim, reference, observation in _observations(view):
        if observation["value_coverage"] == "field_present_only":
            yield _on_evidence(claim, reference, "DA-7", "only the presence of the field was seen")
        else:
            yield _on_evidence(claim, reference, "DA-7", "whether the scope of the evidence covers the claim needs a person",
                               "human_check")


REPLACED = ("not_established", "the support has been replaced")
DISPUTED = "an open conflict affects the support"


def da_8(view):
    """Is the context complete, and does the support still stand? Each question yields a record, a place and a problem there."""
    for question in (_unfit_contexts, _weak_claims, _lost_support, _later_denials, _disputed_negatives):
        for record, path, *problem in question(view):
            yield semantics._finding(record, path, "DA-8", *problem)


def _unfit_contexts(view):
    """Is the decision context complete, without assumptions, and was it not corrected?"""
    for assessment in _assessed(view, POSITIVE, NEGATIVE):
        reference, context = assessment["decision_context"], _context(view, assessment)
        needed = ("accessing_party", "access_channel", "decision_time", "score_time")
        if context is None or context["completeness"] == "incomplete" or any(_is_assumed(context[name]) for name in needed):
            yield assessment, "$.decision_context", "not_established", "the context is incomplete", reference["record_id"]
        for newer in _corrections(view, [semantics.key(reference)]):
            yield assessment, "$.decision_context", "human_check", "the context was corrected later", newer["record_id"]


def _weak_claims(view):
    """Does the evidence of every claim still stand, also when no assessment lists the claim?

    An open conflict does not refuse a claim, because a catalog must be able to hold one. _lost_support refuses an
    assessment that rests on it.
    """
    for claim in filter(_gives_time, _standing(view)):
        place = "$.direct_access_support.evidence" if "direct_access_support" in claim else "$.publication_support"
        for path, record in [("$.conflicts_with", claim), *((place, reference) for reference in _evidence_behind(claim))]:
            if semantics.key(record) in view.replaced:  # never the claim itself, which stands
                yield claim, path, *REPLACED, record["record_id"]
            for conflict in _open_conflicts(view, record):
                yield claim, path, "human_check", DISPUTED, conflict.other[0]


def _lost_support(view):
    """Does everything that a positive assessment rests on still stand, without an open conflict?"""
    for assessment, path, reference, _ in _relied_on(view):
        for record in _chain(view, [reference]):
            if semantics.key(record) in view.replaced:
                yield assessment, path, *REPLACED, record["record_id"]
            for conflict in _open_conflicts(view, record):
                reason = DISPUTED if conflict.since <= _moment(assessment) else "a conflict was recorded after this assessment"
                yield assessment, path, "not_established", reason, conflict.other[0]


def _later_denials(view):
    """Was access denied after the time of a claim behind a positive assessment, and perhaps before the decision?"""
    for assessment, path, reference, _ in _relied_on(view):
        decision = _times(view, assessment).get("decision")
        for claim in filter(_gives_time, _chain(view, [reference])):
            for denial in _denials(view, claim):
                accessed = latest(denial["access_observation"]["accessed_at"])
                allowed = covers(claim["statement"]["value"]["boundary"], accessed)  # a source field's claim has this form
                if allowed or decision and _order(accessed, latest(decision)) == "after":
                    continue
                outcome, reason = (("not_established", "access was denied after the claimed time") if allowed is False else
                                   ("indeterminate", "it is not certain whether access was denied after the claimed time"))
                yield assessment, path, outcome, reason, denial["record_id"]


def _denials(view, claim):
    """The current records that show the very access of a claim refused, whenever that was."""
    return (record for record in _standing(view) if "source_release" in claim and "access_observation" in record
            and record["access_observation"]["access_result"] == "access_denied" and _who(record) == _who(claim)
            and _saw_release(view, record["access_observation"], claim["source_release"]))


def _disputed_negatives(view):
    """Did a claim that a definite negative lists have an open conflict by then? CON-1 speaks about a later one."""
    for assessment in _assessed(view, NEGATIVE):
        for conflict in (found for claim in assessment["temporal_claims"] for found in _open_conflicts(view, claim)):
            if conflict.since <= _moment(assessment):
                yield assessment, "$.temporal_claims", "not_established", DISPUTED, conflict.other[0]


# Derived features

NOT_KNOWN = {"required": "the time of an input is unknown",
             "optional_with_fallback": "the fallback text does not show that the input was not needed"}


def der_2(view):
    """Is a computed value said to be available only once everything that it is computed from was there?

    An input that is computed itself is judged through its own claim.
    """
    for claim in _based_on(view, "latest_required_input"):
        problems = []
        if claim["statement"]["value"]["form"] != "not_after":
            problems.append(("not_established", "only a latest time can be derived", ""))
        if "source_release" not in claim:
            problems.append(("not_established", "the claim names no release", ""))
        feature = _uncorrected(view, claim["subject"])
        derivation = feature and _uncorrected(view, feature["derivation"])
        if derivation:
            problems += [*_by_inputs(view, claim, derivation), *_by_learned_step(view, claim, derivation)]
        else:
            missing = feature["derivation"] if feature else claim["subject"]
            problems.append(("not_established", NOT_KNOWN["required"], missing["record_id"]))
        for problem in problems:
            yield semantics._finding(claim, "$.input_claims", "DER-2", *problem)


def _uncorrected(view, reference):
    """The record that a reference names, or None when it is not in the catalog or has been corrected."""
    identity = semantics.key(reference)
    return None if any(_corrections(view, [identity])) else view.known.get(identity)


def _by_inputs(view, claim, derivation):
    """Yield an outcome, a reason and an id for every input, or claim about one, that does not back a derived claim."""
    given = {semantics.key(reference): view.known.get(semantics.key(reference)) for reference in claim["input_claims"]}
    about = {item["input"]["record_id"]: [] for item in derivation["inputs"]}
    for record in filter(None, given.values()):
        if record["subject"]["record_id"] in about:
            about[record["subject"]["record_id"]].append(record)
        else:
            yield "error", "this is not an input of the feature", record["record_id"]
    if all(about.values()):  # otherwise an input without a claim is reported below
        yield from (("not_established", NOT_KNOWN["required"], name) for (name, _), record in given.items() if not record)
    for item in derivation["inputs"]:
        claims = about[item["input"]["record_id"]]
        usable = [record for record in claims if _gives_time(record) and semantics.key(record) not in view.replaced
                  and _same_subject(view, record["subject"], item["input"])]
        if not claims or usable != claims:
            yield "not_established", NOT_KNOWN[item["requirement"]], item["input"]["record_id"]
        for record in claims:
            if claim in _chain(view, [record]):  # it rests on the very claim that it should back
                yield "not_established", NOT_KNOWN["required"], record["record_id"]
            elif record in usable:
                for outcome, reason in _not_backing(view, claim, item["input"], record):
                    yield outcome, reason, record["record_id"]


def _by_learned_step(view, claim, derivation):
    """Yield an outcome, a reason and an id when the learned step of a derivation was not surely ready by the claimed time."""
    if derivation["kind"] != "learned":
        return
    step = derivation["learned_transformation"]
    ready = (_uncorrected(view, step) or {}).get("parameters_ready", {})
    if "value" not in ready or _is_assumed(ready):
        yield "not_established", "it is not known when the learned step was ready", step["record_id"]
    else:
        for outcome, reason in _too_early(claim, ready["value"], "the feature is said to be available before its learned step"):
            yield outcome, reason, step["record_id"]


def _not_backing(view, claim, source, given):
    """Yield an outcome and a reason for every doubt that a claim about an input backs a derived claim."""
    if any(_claimed(claim, *names) != _claimed(given, *names) for names in ACCESS_IDS):
        yield "not_established", "an input was available to another party or channel"
    if "source_release" in claim:
        same = "source_release" in given and _same_release(view, claim["source_release"], given["source_release"])
        is_field = _type(source) == "source-field"  # only a field is seen in a release
        if _names_release(view, _ever_seen_in(view, source), claim["source_release"]):
            if not same:
                yield "not_established", "the input claim is about another release"
        elif is_field or not same:
            yield "human_check", "whether this release belongs to the feature needs a person"
    yield from _too_early(claim, given["statement"]["value"], "the feature is said to be available before its input")


def _too_early(claim, value, reason):
    """Yield an outcome and a reason unless the latest time that is claimed certainly reaches this time."""
    if claim["statement"]["value"]["form"] != "not_after":
        return  # der_2 refuses it
    reached = follows(claim["statement"]["value"]["boundary"], value)
    if reached is None:
        yield "indeterminate", "it is not certain that the feature follows its inputs"
    elif not reached:
        yield "error", reason


# The verifier

def ver_1(view):
    """Is the verifier someone else than the one who prepared the claim, and did the check confirm it?"""
    for evidence in _standing(view):
        if evidence["record_type"] != "evidence-record" or evidence["basis"] not in INDEPENDENT:
            continue
        check, itself = evidence["verification"], semantics.key(evidence)
        verifier = check["verifier"]["value"]["actor_id"]  # the schema requires it for an independent check
        relying = {semantics.key(record): record for record in _standing(view) if itself in _relied_evidence(record)}
        named = {identity: view.known.get(identity) for identity in map(semantics.key, evidence.get("about_claims", []))}
        problems = [("error", "the verifier prepared the claim", claim) for claim in (named | relying).values()
                    if claim and claim["prepared_by"]["actor_id"] == verifier]
        for claim in relying.values():
            if claim["prepared_by"]["actor_type"] == "organization":
                problems.append(("not_established", "an organization prepared the claim, so independence is not shown", claim))
            if check["result"] != "all_compared_items_match":
                problems.append(("not_established", "the check did not confirm the claim", claim))
        if evidence["evidence_type"] == "direct_access_observation" and evidence["prepared_by"]["actor_id"] == verifier:
            problems.append(("not_established", "the verifier recorded the access", None))
        if _is_assumed(check["verifier"]) or _is_assumed(check["verified_at"]):
            problems.append(("not_established", "who checked and when is only assumed", None))
        for outcome, reason, claim in problems:
            yield semantics._finding(evidence, "$.verification.verifier", "VER-1", outcome, reason,
                                     claim["record_id"] if claim else "")


def _relied_evidence(claim):
    """The keys of all evidence that a claim relies on, also that of a label, which shows no availability."""
    label = [claim["label_event"]["evidence"]] if "label_event" in claim else []
    return set(map(semantics.key, _evidence_behind(claim) + label))


# Conflicts between records

class Conflict(NamedTuple):
    other: tuple  # semantics.key of the record on the other side, which may be missing from the catalog
    since: datetime  # when the first link between the two was recorded
    closed: bool  # whether a later correction of either side has settled it
    other_scope: bool  # whether both sides say, in ids, that they are about different things


def _moment(record):
    """When a record was created."""
    return datetime.fromisoformat(record["created_at"])


def conflicts(view, record):
    """Every direct conflict of a claim or evidence record, whichever side carries the link. A reference to it is enough."""
    own, links = semantics.key(record), {}
    for identity, carrier in view.known.items():
        contradicted = _contradicted(carrier)
        for other in contradicted if identity == own else [identity] if own in contradicted else []:
            links.setdefault(other, []).append(_moment(carrier))
    return [Conflict(other, min(moments), _is_closed(view, (own, other), max(moments)), _other_scope(view, own, other))
            for other, moments in sorted(links.items())]


def _open_conflicts(view, record):
    """The conflicts that still speak against a record itself."""
    return [conflict for conflict in conflicts(view, record) if not conflict.closed and not conflict.other_scope]


def _contradicted(record):
    """The keys of the records that this one names as contradicting it. A check that found differences names its claims."""
    differs = record.get("verification", {}).get("result") == "differences_found"
    return {semantics.key(reference)
            for reference in record.get("conflicts_with", []) + (record.get("about_claims", []) if differs else [])}


def _corrections(view, identities):
    """The records that correct one of these. A replacement does not say that the old record was wrong."""
    return (record for record in view.known.values() if "supersedes" in record
            and record["supersedes"]["relation"] == "correction"
            and semantics.key(record["supersedes"]["record"]) in identities)


def _is_closed(view, sides, last_link):
    """Only a correction of one side that is newer than every link can have answered them."""
    return any(_moment(record) > last_link for record in _corrections(view, sides))


def _other_scope(view, first, second):
    """Do both records name a subject of one type, a release, party or channel, and not the same? One alone cannot tell."""
    one, two = (_scope(view.known.get(identity, {})) for identity in (first, second))
    return any(not _same_release(view, one[name], two[name]) if name == "release" else one[name] != two[name]
               for name in one.keys() & two.keys())


def _scope(record):
    """The ids of field, party and channel and the reference to the release, as far as a record gives them.

    The id of the field stands under its record type: a computed value and one of its source fields are not two scopes.
    """
    if "access_observation" in record:
        seen = record["access_observation"]
        field, release = seen["source_field"], seen["observed_object"].get("release")
        party, channel = seen["accessing_party"], seen["access_channel"]
    elif record.get("record_type") == "temporal-claim":
        published, access = record["dimension"] == "publication", record.get("access", {})
        field, release = (None, record["subject"]) if published else (record["subject"], record.get("source_release"))
        party = access.get("accessing_party", {}).get("value")
        channel = record["publication_channel"] if published else access.get("access_channel", {}).get("value")
    else:
        return {}
    given = {"release": release, "party": party and party["party_class"], "channel": channel and channel["channel_id"]}
    if field:
        given[_type(field)] = field["record_id"]
    return {name: value for name, value in given.items() if value}


def _who(record):
    """Which field, party and channel a claim or an observed access is about, whatever the release."""
    return {name: value for name, value in _scope(record).items() if name != "release"}


def con_1(view):
    """Does an assessment name every open conflict that its records had when it was made?"""
    for assessment in _assessed(view, *ASSESSED):
        listed = {name: assessment.get(name, []) for name in ("temporal_claims", "evidence")}
        positive = assessment["outcome"] == POSITIVE
        own = {"support": support(view, assessment)} if positive else listed
        named = {semantics.key(item) for items in (*own.values(), *listed.values(), assessment.get("conflicting_evidence", []))
                 for item in items}
        for place, records in own.items():
            for conflict in (found for record in records for found in conflicts(view, record)):
                if conflict.other_scope:
                    outcome, reason = "human_check", "a conflict has another scope"
                elif conflict.closed:
                    outcome, reason = "human_check", "the conflict was closed by a correction"
                elif conflict.since > _moment(assessment):
                    if positive:
                        continue  # DA-8 refuses it
                    outcome, reason = "human_check", "a later conflict calls for a new assessment"
                elif conflict.other not in named:
                    outcome, reason = "error", "a conflict that existed was not named"
                else:
                    continue
                yield semantics._finding(assessment, f"$.{place}", "CON-1", outcome, reason, conflict.other[0])


# Publication

def pub_1(view):
    """Does a verified publication back the claim, or a definite negative?

    It can show by when one file was open through one channel. It does not show when the information arose, who knew it when,
    when the file was first opened or when a score was made.
    """
    for claim in _based_on(view, "verified_publication"):
        cited = claim["publication_support"]
        problems = [*_not_published(view, claim, cited), *_field_not_shown(view, claim, cited)]
        if not problems:
            reason = ("whether the evidence shows the values of this field in the file, and whether the party could use the "
                      "channel, needs a person")
            problems = [("field_presence", "human_check", reason)]
        for name, outcome, reason in problems:
            yield semantics._finding(claim, "$.publication_support", "PUB-1", outcome, reason, cited[name]["record_id"])
    for assessment in _assessed(view, NEGATIVE):
        for problem in _about_negative(view, assessment):
            yield semantics._finding(assessment, "$.temporal_claims", "PUB-1", *problem)


def _states_publication(view, record):
    """Say whether a record, or None, is a current claim that gives the time of the publication of one release."""
    return bool(record and record.get("dimension") == "publication" and record["statement"]["state"] == "present"
                and semantics.key(record) not in view.replaced
                and _same_release(view, record["subject"], record.get("source_release", record["subject"])))


def _not_published(view, claim, cited):
    """Yield what is cited, an outcome and a reason for every doubt that this release was published by the claimed time."""
    check, publication = (view.known.get(semantics.key(cited[name])) for name in ("publication_verification",
                                                                                  "publication_claim"))
    if publication and publication["dimension"] != "publication":
        publication = None  # a claim about another kind of time says nothing about the publication
    if check is None or not _verifies(view, check, publication):
        yield "publication_verification", "not_established", "the publication is not verified"
    if check and not _names(check, cited["publication_claim"]):
        yield "publication_verification", "not_established", "the check is about another claim"
    if publication and not _through(publication, claim["access"]["access_channel"]["value"]):
        yield "publication_claim", "not_established", "the channel differs"
    if not (_states_publication(view, publication) and "source_release" in claim
            and all(_same_release(view, publication["subject"], item["source_release"]) for item in (cited, claim))):
        yield "publication_claim", "not_established", "the publication of this release is not shown"
        return  # so its time says nothing about the claim
    allowed = follows(claim["statement"]["value"]["boundary"], publication["statement"]["value"])
    if allowed is None:
        yield "publication_claim", "indeterminate", "it is not certain that the claim allows for the publication"
    elif not allowed:
        yield "publication_claim", "error", "the claim says earlier than the publication shows"


def _names(check, claim):
    """Say whether a check is about this claim or the one that this reference names."""
    return semantics.key(claim) in map(semantics.key, check.get("about_claims", []))


def _through(publication, channel):
    """Say whether a file was published through this channel. An open one is empty and never the same."""
    return publication["publication_channel"]["channel_id"] == channel.get("channel_id")


def _verifies(view, check, publication):
    """Does a check verify a publication claim, or None?

    An access does so only when it surely got this file through this channel. Neither a check nor its access can come before the
    publication.
    """
    if check["basis"] != "independently_verified":
        return False
    seen = check.get("access_observation")
    if seen and (publication is None or any(_not_obtained(check)) or not _saw_release(view, seen, publication["subject"])
                 or not _through(publication, seen["access_channel"])):
        return False
    if publication is None or "value" not in publication["statement"]:
        return True  # it has no time to compare; that the publication is not shown is reported on its own
    made = [check["verification"]["verified_at"]["value"]]  # the schema requires it for an independent check
    if seen:
        made.append(seen["accessed_at"])
    return not any(_surely_before(moment, publication["statement"]["value"]) for moment in made)


def _field_not_shown(view, claim, cited):
    """Yield what is cited, an outcome and a reason for every doubt that the release holds the field."""
    evidence = view.known.get(semantics.key(cited["field_presence"]))
    if not (evidence and _names_release(view, _seen_in(view, claim["subject"]), cited["source_release"])
            and _shows_field(view, evidence, claim["subject"], cited["source_release"])):
        yield "field_presence", "not_established", "the field is not shown in this release"
    if evidence and (evidence["basis"] not in ("independently_verified", "repository_reproducible")
                     or "access_observation" in evidence and any(_access_not_verified(evidence))):
        yield "field_presence", "not_established", "the presence of the field is not verified"


def _shows_field(view, evidence, field, release):
    """Is evidence about a field in this release? What an access saw counts then, and not what the evidence has as sources."""
    seen = evidence.get("access_observation")
    if seen:
        return (seen["source_field"]["record_id"] == field["record_id"] and seen["access_result"] not in NOT_OBTAINED
                and _saw_release(view, seen, release))
    return _names_release(view, [source["release"] for source in evidence["sources"] if "release" in source], release)


def _names_release(view, references, release):
    """Does any of these references name this release?"""
    return any(_same_release(view, reference, release) for reference in references)


def _seen_in(view, subject):
    """The references to the releases in which a source field was seen. Nothing else has any."""
    return view.known.get(semantics.key(subject), {}).get("observed_in", [])


def _ever_seen_in(view, subject):
    """The references to the releases in which any version of a source field was seen."""
    return [release for (name, _), record in view.known.items() if name == subject["record_id"]
            for release in record.get("observed_in", [])]


# Publication: a definite negative

def _about_negative(view, assessment):
    """Yield an outcome, a reason and an id for all that the catalog says about a definite negative.

    It speaks about the releases whose publication it lists. An earlier time of another release does not contradict it.
    """
    times = _times(view, assessment)
    listed = filter(None, (view.known.get(semantics.key(reference)) for reference in assessment["temporal_claims"]))
    releases = [claim["subject"] for claim in listed if claim["dimension"] == "publication"]

    def meant(release):
        """A record that names no release may be about any of them. Without a listed publication nothing is left out."""
        return not releases or release is None or _names_release(view, releases, release)

    published = [(claim, _compared(claim["statement"]["value"], times)) for claim in _usable_publications(view, assessment)]
    earlier = list(_earlier(view, assessment, times))
    refused = [("not_established", reason, record["record_id"]) for record, release, reason in earlier if meant(release)]
    yield from refused or [_by_publications(view, assessment, [item for item in published if meant(item[0]["subject"])])]
    early = [(claim, claim["subject"], None) for claim, place in published if place == "early"]
    for record, release, _ in earlier + early:
        if not meant(release):
            yield "human_check", "an earlier time is known for another release", record["record_id"]


def _earlier(view, assessment, times):
    """Yield every claim or access by which the same party had the field earlier through the same channel.

    With each comes the reference to its release, or None, and a reason. An access counts whether a claim cites it or not.
    """
    context, subject = _context(view, assessment) or {}, assessment["subject"]
    party, channel = (context.get(field, {}).get("value", {}).get(name) for field, name in ACCESS_IDS)
    for record in _standing(view):
        if _gives_time(record):
            time, reason = record["statement"]["value"], "another claim gives an earlier time"
        elif "access_observation" in record and not any(_not_obtained(record)):
            time, reason = record["access_observation"]["accessed_at"], "an access shows an earlier time"
        else:
            continue
        if (_who(record) == {_type(subject): subject["record_id"], "party": party, "channel": channel}
                and _before_any(_limit(time, LAST), times)):
            yield record, _scope(record).get("release"), reason


def _before_any(limit, times):
    """Is what ends with this limit certainly over before the decision or the score?"""
    return any(_over_before(limit, _limit(time, FIRST)) for time in times.values())


def _by_publications(view, assessment, published):
    """The outcome and the reason that the publications of the releases that it speaks about give a definite negative."""
    places = {place for claim, place in published if place != "later" or _supports_negative(view, assessment, claim)}
    if "early" not in places and "uncertain" in places:
        return "indeterminate", "it is not certain that the publication came after the decision and the score"
    if "early" not in places and "later" in places:
        return "human_check", "whether an earlier publication existed needs a person"
    return "not_established", "unknown or late access does not show that the value was unavailable"


def _supports_negative(view, assessment, publication):
    """Is a later publication listed, with a release that holds the assessed version and a check without an open conflict?"""
    return (semantics.key(publication) in map(semantics.key, assessment["temporal_claims"])
            and _names_release(view, _seen_in(view, assessment["subject"]), publication["subject"])
            and any(not _open_conflicts(view, check) for check in _checks(view, publication)))


def _usable_publications(view, assessment):
    """Yield every verified publication of any version of the field through the channel of the context, listed or not."""
    channel = (_context(view, assessment) or {}).get("access_channel", {}).get("value", {})
    seen_in = _ever_seen_in(view, assessment["subject"])
    for record in view.known.values():
        if (_states_publication(view, record) and _through(record, channel)
                and _names_release(view, seen_in, record["subject"]) and any(_checks(view, record))):
            yield record


def _checks(view, publication):
    """The current checks that name a publication claim and verify it."""
    return (record for record in _standing(view) if record["record_type"] == "evidence-record"
            and _names(record, publication) and _verifies(view, record, publication))


def _compared(value, times):
    """Name the place of a publication: early (before a time), later (after both), uncertain, or None if nothing tells."""
    first = earliest(value)
    if _before_any({"limit": first, "inclusive": True} if first else _limit(value, LAST), times):
        return "early"
    if first is None:
        return None
    after_both = len(times) == 2 and all(_order(latest(time), first) == "before" for time in times.values())
    return "later" if after_both else "uncertain"


# Labels

FILED = "labels_filed"  # the key under which the reports of this repository hold the day on which labels were published
STATES_EVENT = ("human_check", "whether the evidence states the label event needs a person")
NOT_THIS_LABEL = ("not_established", "the evidence is not about this label")


def label_1(view):
    """Does the label event have its own evidence?

    Seeing a label, the end of the outcome window and the publication of a file are different events.
    """
    for record in _standing(view):
        if "label_event" in record:  # only a claim about a label that has a value names one
            reference = record["label_event"]["evidence"]
            identity = semantics.key(reference)
            names_it = identity not in view.replaced and _names(view.known.get(identity, {}), record)
            outcome, reason = STATES_EVENT if names_it else NOT_THIS_LABEL
            yield semantics._finding(record, "$.label_event.evidence", "LABEL-1", outcome, reason, reference["record_id"])
        elif record["record_type"] == "decision-context" and "value" in record["label_observation"]["time"]:
            source = record["label_observation"]["time"]["source"]
            problem = _label_day(view, record, source)
            if problem:
                yield semantics._finding(record, "$.label_observation.time.source", "LABEL-1", *problem,
                                         source.get("evidence", {}).get("record_id", ""))


def _label_day(view, context, source):
    """The outcome and the reason for the source of a label day, or None when LOC-1 compared the day and it fits."""
    if "evidence" in source:
        identity = semantics.key(source["evidence"])
        if identity in view.replaced or identity not in view.known:
            return NOT_THIS_LABEL
    if "json_pointer" not in source.get("repository", {}):
        return STATES_EVENT
    if source["repository"]["json_pointer"].split("/")[-1] != FILED:
        return "not_established", "the cited value is another event"
    place = (*semantics.key(context), "$.label_observation.time.source.repository")
    outcome = "not_checked" if view.places is None else view.places.get(place)
    return {"error": ("error", "the cited label day is another day"),
            "not_checked": ("not_checked", "the cited label day cannot be read here"),
            "human_check": STATES_EVENT}.get(outcome)


RULES = (da_1, da_2, da_3, da_4, da_5, da_6, da_7, da_8, der_2, con_1, ver_1, pub_1, label_1)


def judge(records, integrity=None):
    """The findings of the Phase 2B rules alone, without the Phase 2A gate."""
    catalogued = view(records, integrity)
    return sorted({found for rule in RULES for found in rule(catalogued)})


class Result(NamedTuple):
    findings: list  # those of Phase 2A and, when it did not stop, those of Phase 2B
    judged: bool  # False when Phase 2A stopped Phase 2B


def check(records, repository=None):
    """Run Phase 2A and then, unless it found an error or had no time zone data, the rules of this phase.

    Records that contradict each other or cannot be placed in time are no ground to judge availability on.
    """
    integrity = semantics.check(records, repository)
    if any(item.outcome == "error" or (item.rule, item.outcome) == ("TIME-1", "not_checked") for item in integrity):
        return Result(integrity, False)
    return Result(sorted(integrity + judge(records, integrity)), True)


def _summary(records, for_people):
    """Say what was judged, also when that was nothing, and what a success does not mean."""
    catalogued, total, places = view(records), len(records), len(for_people)
    positive = sum(_gives_time(record) for record in _standing(catalogued)) + len(list(_assessed(catalogued, POSITIVE)))
    old = sum(catalogued.known[identity]["record_type"] == "assessment"
              for identity in catalogued.replaced & catalogued.known.keys())
    return (f"{total} record{'s' * (total != 1)}: the Phase 2A and Phase 2B rules refused no record. "
            f"{positive} positive result{'s were' if positive != 1 else ' was'} judged. "
            f"{places} place{'s need' if places != 1 else ' needs'} a person. "
            f"{old} replaced assessment{'s were' if old != 1 else ' was'} not judged. "
            "This is no statement about leakage, performance, model validity or human review.")


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Check that claims of availability are backed by the evidence that they cite.")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--repository", type=Path, default=semantics.ROOT, help="local Git copy that holds the cited files")
    options = parser.parse_args(arguments)
    try:
        records, problems = semantics._read(catalog.load_schemas(), options.files)
    except catalog.SchemaSetError as error:
        return f"schema set: {error}"
    if problems:
        return "\n".join([*problems, "The structure is wrong, so the semantic rules were not run."])
    findings, judged = check(records, options.repository)
    for_people = [finding for finding in findings if finding.outcome == "human_check"]
    for finding in for_people:
        print(semantics._line(finding))
    if not semantics.is_consistent(findings):
        lines = [semantics._line(finding) for finding in findings if finding.outcome != "human_check"]
        if not judged:
            lines.append("The Phase 2A rules did not pass, so the availability rules were not run.")
        return "\n".join(lines)
    print(_summary(records, for_people))
    return 0


if __name__ == "__main__":
    sys.exit(main())
