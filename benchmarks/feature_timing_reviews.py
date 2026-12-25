"""Check that the review records of the Feature Timing Catalog support what they say about reviews and approvals.

Phase 2C of the Feature Timing Catalog, on top of feature_timing_availability.py. All files are read as one catalog. The
structural check runs first, then Phase 2A, Phase 2B and this phase. A structural problem or a stop of Phase 2A stops the rest.
What Phase 2B refuses does not stop this phase, because whether a review is eligible is another question. Every line names its
phase.
Rules: REV-1 to REV-8, VER-2 and VER-3. Each finding has one outcome:

error            records contradict each other, the calendar or the trusted roles
not_established  the records do not show the review or approval that they state
indeterminate    the order of two times is not certain
not_checked      something needed for the check is missing here, such as the trusted roles
human_check      only a person can say whether the record holds

Everything but human_check makes the command fail. human_check is no completed review and no approval: a review that still needs
a person is not counted. This program compares ids and stated times. It cannot know whether two ids are two people, whether
they are independent or when something really happened, so it never confirms a review. Success means that no rule refused a
record.

Who owns the project comes only from a file of trusted roles, never from an id or from what a record says about its own actor.
The file maps the ids of people, without names, to lists of preparer, independent_reviewer and project_owner:
{"project-owner-001": ["project_owner"], "independent-reviewer-001": ["independent_reviewer"]}
Whoever runs the command answers for that file. It is no part of the catalog.

Nothing is written and nothing is fetched. Findings name records, places and fixed reasons, never values or people.

python benchmarks/feature_timing_reviews.py --roles ROLES.json RECORDS.json [MORE.json ...]
"""
import argparse
import hashlib
import re
import sys
from pathlib import Path
from typing import NamedTuple

import feature_timing_availability as availability
import feature_timing_catalog as catalog
import feature_timing_semantics as semantics

FINISHED = "independently_reviewed"
OBJECTIONS = ("changes_requested", "reviewed_with_unresolved_disagreement")
TWO_PEOPLE = "two_person_consistency"
REVIEWER, OWNER = "independent_reviewer", "project_owner"
EXTERNAL = "$.approval.external_review"
NO_ROLES = "no trusted roles were given, so nobody is known as a project owner or as someone else"


class Case(NamedTuple):
    view: availability.View
    roles: dict | None  # actor id -> trusted roles, or None when no trusted roles were given


def _standing(case, *statuses):
    """The review records that no other record replaces, with one of these statuses or with any."""
    return [record for record in availability._standing(case.view)
            if record["record_type"] == "review-record" and (not statuses or record["status"] in statuses)]


def _reviews(case):
    """Every review record of an independent reviewer that is not replaced, also when it is an objection."""
    return [record for record in _standing(case) if record.get("actor_role") == REVIEWER]


def _target(case, review):
    """The record that a review record is about, or None when it is not in the catalog. REF-1 reports that."""
    return case.view.known.get(semantics.key(review["reviewed_record"]))


# REV-4: conflicts of interest

NO_SUPPORT = ("conflicting_evidence", "conflicts_with", "about_claims", "supersedes")  # what speaks against or is only named


def _makers(case, record):
    """The people who made a record, as far as the records say so, and whether an organization is named as its preparer."""
    people = {review["actor"]["actor_id"] for review in case.view.known.values()
              if review["record_type"] == "review-record" and review["status"] == "prepared"  # also when it was replaced
              and semantics.key(review["reviewed_record"]) == semantics.key(record)}
    named = record["prepared_by"]
    if named["actor_type"] == "organization":
        return people, True
    return people | {named["actor_id"]}, False


def _verifier(record):
    """The id of the one who made the check of an evidence record, or None."""
    return record.get("verification", {}).get("verifier", {}).get("value", {}).get("actor_id")


def _predecessors(case, record):
    """Yield the known records that this one replaces, the latest first."""
    seen = {semantics.key(record)}
    while record and "supersedes" in record:
        record = case.view.known.get(semantics.key(record["supersedes"]["record"]))
        if record is None or semantics.key(record) in seen:
            return
        seen.add(semantics.key(record))
        yield record


def _support(case, record):
    """The claims and evidence that a record rests on: what it cites itself, and what stands behind these claims.

    That includes the evidence that a claim lists for itself or for its label event, which Phase 2B rightly does not follow.
    Evidence that only documents a party, a place or a verifier further down is no part of it, and neither are fields, releases
    and contexts. A positive assessment rests on the claims of its support; the others that it lists are only named.
    """
    left_out = (*NO_SUPPORT, "temporal_claims") if "support" in record else NO_SUPPORT
    cited = [reference for field, value in record.items() if field not in left_out
             for _, reference in semantics.nodes(value) if "record_id" in reference and "record_version" in reference]
    chain = {semantics.key(item): item for item in availability._chain(case.view, cited)}
    for claim in [record, *chain.values()]:
        listed = [claim.get("evidence", []), claim.get("label_event", {}).get("evidence", [])]
        chain |= {semantics.key(item): item for _, reference in semantics.nodes(listed) if "record_id" in reference
                  for item in [case.view.known.get(semantics.key(reference))] if item}
    chain.pop(semantics.key(record), None)
    return [item for item in chain.values() if item["record_type"] in ("temporal-claim", "evidence-record")]


def _independence(case, review):
    """What REV-4 finds about one review by an independent reviewer."""
    record, reviewer = _target(case, review), review["actor"]["actor_id"]
    if record is None:
        return
    finished = review["status"] == FINISHED
    people, organization = _makers(case, record)
    if reviewer in people:
        yield semantics._finding(review, "$.actor", "REV-4", "error", "the reviewer prepared the record", record["record_id"])
    if organization and finished:
        yield semantics._finding(review, "$.independence", "REV-4", "not_established",
                                 "an organization prepared the record, so independence is not shown", record["record_id"])
    if not organization and record["prepared_by"]["actor_id"] != review["independence"]["preparer_id"]:
        yield semantics._finding(review, "$.independence.preparer_id", "REV-4", "error",
                                 "the review names another preparer than the record", record["record_id"])
    support = _support(case, record)
    behind = [*support, *(old for item in (record, *support) for old in _predecessors(case, item))]
    makers = [_makers(case, item) for item in behind]
    others = {_verifier(item) for item in (record, *behind)}.union(*(who for who, _ in makers))
    if reviewer not in people and reviewer in others:
        yield semantics._finding(review, "$.actor", "REV-4", "not_established",
                                 "the reviewer made part of what the record relies on", record["record_id"])
    claims = [case.view.known.get(semantics.key(reference)) for reference in record.get("about_claims", [])]
    if any(reviewer in _makers(case, claim)[0] for claim in claims if claim):
        yield semantics._finding(review, "$.actor", "REV-4", "human_check",
                                 "the reviewer made a claim that this evidence is about", record["record_id"])
    if finished and not organization and any(unnamed for _, unnamed in makers[:len(support)]):
        yield semantics._finding(review, "$.independence", "REV-4", "human_check",
                                 "an organization prepared part of what the record relies on, so a person has to say who "
                                 "made it",
                                 record["record_id"])


def rev_4(case):
    """Is the reviewer someone else than those who made the record and what it rests on?"""
    for review in _reviews(case):
        yield from _independence(case, review)
    for approval in _standing(case, "project_approved"):
        record = _target(case, approval)
        if record is None:
            continue
        people, organization = _makers(case, record)
        if approval["actor"]["actor_id"] in people:
            yield semantics._finding(approval, "$.actor", "REV-4", "human_check",
                                     "the owner approved a record of their own; that is no independent review",
                                     record["record_id"])
        if organization:
            yield semantics._finding(approval, "$.reviewed_record", "REV-4", "human_check",
                                     "an organization prepared the approved record; whether a person answers for it needs a "
                                     "person", record["record_id"])
    yield from _completion(case, "REV-4")


# REV-5: the project owner

def _is_owner(case, person):
    """Whether the trusted roles name someone as project owner, or None when they do not know this person."""
    return OWNER in case.roles[person] if person in (case.roles or {}) else None


def _ownership(case, record):
    """What REV-5 finds about the actor of one review record. Reviewers must not own the project; whoever approves must."""
    role, person = record.get("actor_role"), record.get("actor", {}).get("actor_id")
    owner = _is_owner(case, person)
    if role not in (REVIEWER, OWNER) or owner is (role == OWNER) and role in case.roles[person]:
        return
    if case.roles is None:
        answer = "not_checked", NO_ROLES
    elif owner is None:
        answer = "human_check", "the trusted roles do not know this person"
    elif owner:
        answer = "error", "the reviewer is a project owner"
    elif role == REVIEWER:
        answer = "human_check", "the trusted roles do not name this person as an independent reviewer"
    else:
        answer = "error", "the trusted roles do not name this person as a project owner"
    yield semantics._finding(record, "$.actor", "REV-5", *answer)


def rev_5(case):
    """Do the trusted roles, and not the record itself, say who owns the project?"""
    for record in _standing(case):
        yield from _ownership(case, record)


# REV-6: the writer

def _writing(review):
    """What REV-6 finds about one review by an independent reviewer."""
    if review["prepared_by"] != review["actor"]:
        yield semantics._finding(review, "$.prepared_by", "REV-6", "not_established", "someone else wrote the review")


def rev_6(case):
    """Did the one who reviewed or approved also write the record?"""
    for review in _reviews(case):
        yield from _writing(review)
    for approval in _standing(case, "project_approved"):
        if approval["prepared_by"] != approval["actor"]:
            yield semantics._finding(approval, "$.prepared_by", "REV-6", "human_check",
                                     "someone else wrote the approval; whether the owner gave it needs a person")


# REV-1: the cited reviews

def _hash(record):
    return hashlib.sha256(catalog.canonical_bytes(record)).hexdigest()


def _citations(case):
    """Yield every approval with the place, the reference and the review, or None, of everything that it cites."""
    for approval in _standing(case, "project_approved"):
        for path, reference, review in _cited(case, approval):
            yield approval, path, reference, review


def _cited(case, approval):
    """The same for one approval. A record with another hash is not the one that was cited."""
    for position, reference in enumerate(approval["approval"]["external_review"].get("independent_reviews", [])):
        review = case.view.known.get(semantics.key(reference))
        same = review is not None and _hash(review) == reference["record_sha256"]
        yield f"{EXTERNAL}.independent_reviews[{position}]", reference, review if same else None


def rev_1(case):
    """Is every review that an approval cites in the catalog? Phase 2A reports that too, but does not judge the approval."""
    for approval, path, reference, review in _citations(case):
        if review is None:
            yield semantics._finding(approval, path, "REV-1", "not_established",
                                     "the cited review is not in the catalog as cited", reference["record_id"])
    yield from _completion(case, "REV-1")


# REV-2: the same version and process

def _fit(approval, path, reference, review):
    """What REV-2 finds about one cited review."""
    process = approval["approval"]["external_review"]["process"]
    if review["reviewed_record"] != approval["reviewed_record"]:
        yield semantics._finding(approval, path, "REV-2", "not_established", "the review is about another record or version",
                                 reference["record_id"])
    if review.get("review_process", process) == process:  # REV-7 reports a cited record that is no review and has no process
        return
    if process["kind"] == TWO_PEOPLE:
        answer = "not_established", "the review belongs to another process"
    else:
        answer = "human_check", "the review was made for another process, so it does not count before a person has judged it"
    yield semantics._finding(approval, path, "REV-2", *answer, reference["record_id"])


def rev_2(case):
    """Are the cited reviews about exactly the approved version, in the process that the approval names?"""
    for approval, path, reference, review in _citations(case):
        if review is not None:
            yield from _fit(approval, path, reference, review)
    for approval in _standing(case, "project_approved"):
        if semantics.key(approval["reviewed_record"]) in case.view.replaced:
            yield semantics._finding(approval, "$.reviewed_record", "REV-2", "human_check",
                                     "the approved record was replaced; the approval does not cover the newer one",
                                     approval["reviewed_record"]["record_id"])


# REV-7: the order in time, which is only as good as the stated times

def _after_its_record(case, record):
    """What REV-7 finds about one review record and the record that it is about."""
    about = _target(case, record)
    if about is None:
        return
    written, made = availability._moment(record), availability._moment(about)
    if written < made:
        answer = "error", "the record is older than the one that it is about"
    elif written == made and record["status"] == FINISHED:
        answer = "indeterminate", "it is not certain that the review came after the record"
    else:
        return
    yield semantics._finding(record, "$.created_at", "REV-7", *answer, about["record_id"])


def _before_the_approval(case, approval, path, reference, review):
    """What REV-7 finds about one cited review."""
    answers = []
    if review["status"] != FINISHED:
        answers.append(("not_established", "the cited record is no finished review"))
    if semantics.key(review) in case.view.replaced:
        answers.append(("not_established", "the review has been replaced"))
    written, approved = availability._moment(review), availability._moment(approval)
    if written > approved:
        answers.append(("error", "the review is later than the approval"))
    if written == approved:
        answers.append(("indeterminate", "it is not certain that the review came first"))
    for answer in answers:
        yield semantics._finding(approval, path, "REV-7", *answer, reference["record_id"])


def rev_7(case):
    """Was each review finished and current, and is it stated to be later than its record and earlier than the approval?"""
    for record in _standing(case):
        yield from _after_its_record(case, record)
    in_order, out_of_order = {}, set()
    for approval, path, reference, review in _citations(case):
        if review is not None:
            problems = list(_before_the_approval(case, approval, path, reference, review))
            yield from problems
            in_order[semantics.key(approval)] = approval
            if problems or list(_after_its_record(case, review)):
                out_of_order.add(semantics.key(approval))
    for identity, approval in in_order.items():
        if identity not in out_of_order:
            yield semantics._finding(approval, "$.created_at", "REV-7", "human_check",
                                     "the stated times are in order; whether they are true needs a person")


# REV-3: how many different people are left

REFUSED, FOR_A_PERSON, ELIGIBLE = "refused", "for a person", "eligible"


def _standing_of(findings):
    """Whether a review can count. One that needs a person does not count, and neither does one that was not checked."""
    outcomes = {finding.outcome for finding in findings}
    if outcomes - {"human_check", "not_checked"}:
        return REFUSED
    return FOR_A_PERSON if outcomes else ELIGIBLE


def _own(case, review):
    """Everything that the rules find about a review by itself, whoever cites it."""
    return [*_independence(case, review), *_ownership(case, review), *_writing(review), *_after_its_record(case, review)]


def _reviewers(case, approval):
    """The ids behind the reviews that an approval cites, by the standing of the review."""
    people = {REFUSED: set(), FOR_A_PERSON: set(), ELIGIBLE: set()}
    for path, reference, review in _cited(case, approval):
        if review is None or review["status"] != FINISHED or _target(case, review) is None:
            continue
        findings = [*_own(case, review), *_fit(approval, path, reference, review),
                    *_before_the_approval(case, approval, path, reference, review)]
        people[_standing_of(findings)].add(review["actor"]["actor_id"])
    return people


def _needed(approval):
    """How many different people have to stand behind the external review."""
    return 2 if approval["approval"]["external_review"]["process"]["kind"] == TWO_PEOPLE else 1


def _completion(case, rule):
    """What one rule finds about the approvals that call their external review completed.

    A process of two people is a matter of REV-3. For one person, REV-1 reports that no review is left, and REV-4 the rest.
    """
    for approval in _standing(case, "project_approved"):
        external = approval["approval"]["external_review"]
        if external["state"] != "completed":
            continue
        people, needed = _reviewers(case, approval), _needed(approval)
        two = needed == 2
        if len(people[ELIGIBLE]) >= needed:
            answer = ("REV-3" if two else "REV-4", "human_check",
                      "the ids differ; whether they are two independent people needs a person" if two
                      else "whether the reviewer is an independent person needs a person")
        elif len(people[ELIGIBLE] | people[FOR_A_PERSON]) >= needed:
            answer = ("REV-3" if two else "REV-4", "human_check",
                      "too few reviews count before a person has judged the others, so the process is still pending")
        else:
            answer = ("REV-3" if two else "REV-1", "not_established",
                      "fewer than two different reviewers are left, so the process is still pending" if two
                      else "no review is left, so the process is still pending")
        if answer[0] == rule:
            yield semantics._finding(approval, EXTERNAL, *answer)


def rev_3(case):
    """Are at least two different people left behind a completed process of two people?"""
    yield from _completion(case, "REV-3")


# REV-8: open objections

OPEN, UNCERTAIN, CLOSED = "open", "uncertain", "closed"


def _successors(case):
    """Map the key of every replaced record to the record in its place. SUP-1 reports a second one."""
    return {semantics.key(record["supersedes"]["record"]): record
            for record in case.view.known.values() if "supersedes" in record}


def _later_versions(case, reference):
    """The key of a record and those of everything that replaces it, one after the other."""
    successors, line, identity = _successors(case), [], semantics.key(reference)
    while identity not in line:
        line.append(identity)
        if identity in successors:
            identity = semantics.key(successors[identity])
    return line


def _fate(case, objection, about=None, approval=None):
    """Whether an objection is open, closed or in need of a person, and None when a newer one by the same person carries it.

    Only the one who objected can close it, with a later and finished review in the same process of the same record or of one
    that follows from it. Every link on the way has to be theirs. When it matters for a record, that review has to be about this
    record or one before it. An objection from before an approval has to be closed before the approval too, and what follows
    later does not change that.
    """
    now = _fate_at(case, objection, about)
    if approval is None or availability._moment(objection) > availability._moment(approval):
        return now
    then = _fate_at(case, objection, about, availability._moment(approval))
    return next((fate for fate in (OPEN, UNCERTAIN, None) if fate in (then, now)), CLOSED)


def _fate_at(case, objection, about, end=None):
    """What has become of an objection, or what had become of it before a point in time."""
    successors, versions = _successors(case), _later_versions(case, objection["reviewed_record"])
    if about:
        before = [semantics.key(item) for item in (about, *_predecessors(case, about))]
        versions = [identity for identity in versions if identity in before] if versions[0] in before else versions
    fate, last, seen = OPEN, objection, set()
    while semantics.key(last) in successors and semantics.key(last) not in seen:
        seen.add(semantics.key(last))
        following = successors[semantics.key(last)]
        if end and availability._moment(following) >= end:
            break
        if following.get("actor") != objection["actor"]:
            return OPEN
        fits = (following.get("review_process") == objection.get("review_process")
                and semantics.key(following["reviewed_record"]) in versions
                and availability._moment(following) > availability._moment(last))
        if fits and following["status"] in OBJECTIONS:
            return None
        standing = _standing_of(_own(case, following)) if fits and following["status"] == FINISHED else REFUSED
        fate = {ELIGIBLE: CLOSED, FOR_A_PERSON: UNCERTAIN, REFUSED: OPEN}[standing]
        last = following
    return fate


def _process_id(record):
    return record.get("review_process", {}).get("process_id")


def _objections(case):
    return [record for record in case.view.known.values()
            if record["record_type"] == "review-record" and record["status"] in OBJECTIONS]


def _against(case, record, approval=None):
    """Yield every objection to a record or another version of it that is not closed, with its fate."""
    if record is None:
        return
    for objection in _objections(case):
        line = _later_versions(case, objection["reviewed_record"])
        earlier = semantics.key(record) in line  # the objection is to this version or to one before it
        if earlier or semantics.key(objection["reviewed_record"]) in _later_versions(case, record):
            fate = _fate(case, objection, record, approval)
            if fate in (OPEN, UNCERTAIN):
                yield objection, fate, earlier


def rev_8(case):
    """Does an objection still stand against the approved record or another version of it?"""
    for objection in _objections(case):
        fate = _fate(case, objection)
        if fate in (OPEN, UNCERTAIN):
            yield semantics._finding(objection, "$.status", "REV-8", "human_check", "the objection is open" if fate == OPEN
                                     else "whether the objection was closed needs a person")
        following = _successors(case).get(semantics.key(objection))
        if following and following.get("actor") != objection["actor"]:
            yield semantics._finding(following, "$.supersedes.record", "REV-8", "error",
                                     "only the one who objected can replace an objection", objection["record_id"])
    for approval in _standing(case, "project_approved"):
        external = approval["approval"]["external_review"]
        processes = [external["process"]["process_id"], *(_process_id(review) for *_, review in _cited(case, approval)
                                                          if review and "review_process" in review)]
        for objection, fate, earlier in _against(case, _target(case, approval), approval):
            if fate == UNCERTAIN:
                answer = "human_check", "whether the objection was closed needs a person"
            elif earlier and external["state"] == "completed" and _process_id(objection) in processes:
                answer = "not_established", "an open objection stands in this process"
            else:
                answer = "human_check", "an open objection stands against this record or another version of it"
            yield semantics._finding(approval, EXTERNAL, "REV-8", *answer, objection["record_id"])


# VER-2: evidence that points to its reviews. Evidence is older than any review of it, so the review names the evidence.

def _promising(case):
    """The evidence that says that there are review records about it."""
    return [record for record in availability._standing(case.view)
            if record.get("verification", {}).get("independent_review") == "see_review_records"]


def _about(case, record, *statuses):
    """The review records with one of these statuses that are about exactly this record, content included."""
    whole = {"record_id": record["record_id"], "record_version": record["record_version"], "record_sha256": _hash(record)}
    return [review for review in _standing(case, *statuses) if review["reviewed_record"] == whole]


def _finished(reviews):
    """Whether these reviews complete a process of one person, or bring two ids together in one process of two people."""
    people = {}
    for review in reviews:
        process = review["review_process"]
        people.setdefault((process["process_id"], process["kind"]), set()).add(review["actor"]["actor_id"])
    return any(len(ids) >= (2 if kind == TWO_PEOPLE else 1) for (_, kind), ids in people.items())


def ver_2(case):
    """Does evidence that points to review records have a review that counts, and no open objection?"""
    for evidence in _promising(case):
        reviews = {standing: [] for standing in (REFUSED, FOR_A_PERSON, ELIGIBLE)}
        for review in _about(case, evidence, FINISHED):
            reviews[_standing_of(_own(case, review))].append(review)
        counted = reviews[ELIGIBLE] or reviews[FOR_A_PERSON]
        processes = [_process_id(review) for review in counted]
        answers = {("not_established" if fate == OPEN and _process_id(objection) in processes
                    else "human_check", "an open objection stands against this evidence or another version of it"
                    if fate == OPEN else "whether an objection to this evidence was closed needs a person")
                   for objection, fate, _ in _against(case, evidence)}
        if not counted:
            answers = {("not_established", "no review of exactly this evidence counts")}
        elif not reviews[ELIGIBLE]:
            answers.add(("human_check", "no review of this evidence counts before a person has judged it"))
        elif "not_established" in {outcome for outcome, _ in answers}:
            pass
        elif not _finished(reviews[ELIGIBLE]):
            answers.add(("human_check", "only one person has reviewed this evidence in a process of two people, so the process "
                                        "is still pending"))
        else:
            answers.add(("human_check", "whether the reviewer is an independent person, and whether the stated times are true, "
                                        "needs a person"))
        for answer in answers:
            yield semantics._finding(evidence, "$.verification.independent_review", "VER-2", *answer)


# VER-3: an approval is no verification

def ver_3(case):
    """Is an approval, or a check by the project owner, taken for an independent verification?"""
    for evidence in _promising(case):
        if _about(case, evidence, "project_approved") and not _about(case, evidence, FINISHED):
            yield semantics._finding(evidence, "$.verification.independent_review", "VER-3", "not_established",
                                     "an approval is no independent review")
    for evidence in availability._standing(case.view):
        owner = _is_owner(case, _verifier(evidence))
        if evidence.get("basis") not in availability.INDEPENDENT or owner is False:
            continue
        if case.roles is None:
            answer = "not_checked", NO_ROLES
        elif owner is None:
            answer = "human_check", "the trusted roles do not know the verifier"
        else:
            answer = "human_check", "the verifier is a project owner; whether the check was independent needs a person"
        yield semantics._finding(evidence, "$.verification.verifier", "VER-3", *answer)


# The whole catalog

RULES = (rev_1, rev_2, rev_3, rev_4, rev_5, rev_6, rev_7, rev_8, ver_2, ver_3)


def judge(records, roles=None):
    """The findings of the Phase 2C rules alone, without the phases before."""
    case = Case(availability.view(records), roles)
    return sorted({found for rule in RULES for found in rule(case)})


class Result(NamedTuple):
    before: list  # the findings of Phase 2A and, when it did not stop, of Phase 2B
    reviews: list  # the findings of this phase
    judged: bool  # False when Phase 2A stopped the phases after it


def check(records, repository=None, roles=None):
    """Run Phase 2A and 2B and then the rules of this phase. Only a stop of Phase 2A stops them."""
    before, judged = availability.check(records, repository)
    return Result(before, judge(records, roles) if judged else [], judged)


# The command

PERSON = re.compile(r"(project-owner|contributor|independent-reviewer|external-verifier)-[0-9]{3}")  # as in the schema
ROLES = {"preparer", "independent_reviewer", OWNER}
OF_PHASE_2B = {rule.__name__.upper().replace("_", "-") for rule in availability.RULES}


class NoRoles(Exception):
    """The file of trusted roles cannot be used."""


def read_roles(path):
    """Read the trusted roles strictly. A message never repeats what is in the file, which might hold a name."""
    try:
        roles = catalog.parse_json(path.read_bytes())
    except (OSError, catalog.CatalogError):
        raise NoRoles from None
    if not isinstance(roles, dict) or not roles or not all(
            PERSON.fullmatch(person) and isinstance(names, list)
            and all(isinstance(name, str) and name in ROLES for name in names) for person, names in roles.items()):
        raise NoRoles
    return roles


def _lines(result, for_people):
    """The findings that need a person, or all others, each with its phase."""
    named = [("Phase 2B" if item.rule in OF_PHASE_2B else "Phase 2A", item) for item in result.before]
    named += [("Phase 2C", item) for item in result.reviews]
    return [f"{phase}: {semantics._line(item)}" for phase, item in sorted(named)
            if (item.outcome == "human_check") == for_people]


def _summary(records, places, roles):
    """Say what the records state, and that this confirms nothing."""
    case, total = Case(availability.view(records), roles), len(records)
    approvals = _standing(case, "project_approved")
    completed = [approval for approval in approvals if approval["approval"]["external_review"]["state"] == "completed"]
    short = sum(len(_reviewers(case, approval)[ELIGIBLE]) < _needed(approval) for approval in completed)
    waiting = len(approvals) - len(completed) + len(_standing(case, "external_review_deferred"))
    unanswered = sum(record["prepared_by"]["actor_type"] == "organization" for record in records)
    still = sum(_fate(case, objection) in (OPEN, UNCERTAIN) for objection in _objections(case))
    return (f"{total} record{'s' * (total != 1)}: no rule of Phase 2A, 2B or 2C refused a record. "
            f"{places} place{'s need' if places != 1 else ' needs'} a person. "
            f"External reviews: {len(completed)} stated as completed, of which {short} "
            f"{'do' if short != 1 else 'does'} not count yet, {waiting} pending or deferred. "
            f"{still} objection{'s are' if still != 1 else ' is'} open. "
            f"{unanswered} record{'s were' if unanswered != 1 else ' was'} prepared by an organization, so no person is known "
            "to answer for them. This program confirms no review and no approval. This is no statement about leakage, "
            "performance, model validity or the independence of real people.")


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Check that review records support what they say about reviews and approvals.")
    parser.add_argument("files", nargs="+", type=Path)
    parser.add_argument("--repository", type=Path, default=semantics.ROOT, help="local Git copy that holds the cited files")
    parser.add_argument("--roles", type=Path, help="JSON file that maps the ids of people to their trusted roles")
    options = parser.parse_args(arguments)
    try:
        roles = read_roles(options.roles) if options.roles else None
        records, problems = semantics._read(catalog.load_schemas(), options.files)
    except NoRoles:
        return ("The file of trusted roles is no map of ids like contributor-001 to lists of preparer, independent_reviewer "
                "and project_owner, so nothing was checked.")
    except catalog.SchemaSetError as error:
        return f"schema set: {error}"
    if problems:
        return "\n".join([*problems, "The structure is wrong, so the semantic rules were not run."])
    result = check(records, options.repository, roles)
    for_people, others = _lines(result, True), _lines(result, False)
    for line in for_people:
        print(line)
    if others:
        return "\n".join(others + ["Phase 2A did not pass, so Phase 2B and Phase 2C were not run."] * (not result.judged))
    print(_summary(records, len(for_people), roles))
    return 0


if __name__ == "__main__":
    sys.exit(main())
