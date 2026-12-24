"""Attempt records and retries for the SBA term availability audit, as locked in the plan.

Every attempt at a comparison leaves a start record and an end record. Both are new files, and nothing here
opens an existing record for writing, replaces it or deletes it. Files alone cannot show that something was
deleted, so git is the anchor: a record in any commit of this repository, on whatever branch, must be in the
one folder of the plan with the same bytes. Git cannot show what this repository does not hold, such as attempts
in another clone.
"""
import hashlib
import json
import os
import platform
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import sba_term_availability as audit

FIRST_SECONDS, TIMEOUT_RETRY_SECONDS, MAXIMUM = 600, 3600, 3
MODULES = ("sba_term_attempts.py", "sba_term_availability.py", "sba_term_disclosure.py")
FOLDER = Path(__file__).resolve().parent
LEDGER = "benchmarks/sba_term_attempt_records"  # from the root of the repository
RECORD = re.compile(r"P[12]-[1-3]\.(start|end)\.json")


# What ran

def git(folder, *arguments):
    """The output of a git command that only reads, or None when it fails.

    Neither the environment nor replacement objects can point it at another history.
    """
    environment = {name: value for name, value in os.environ.items() if not name.upper().startswith("GIT_")}
    try:
        done = subprocess.run(["git", "--no-replace-objects", *arguments], cwd=folder, env=environment,
                              capture_output=True)
    except OSError:  # no git, or no such folder
        return None
    return None if done.returncode else done.stdout


def committed_bytes(name):
    """A module as the current commit holds it, or None."""
    return git(FOLDER, "cat-file", "blob", f"HEAD:./{name}")


def code_identity():
    """The modules, the last commit that changed one of them and whether the current commit holds these bytes."""
    commit = git(FOLDER, "log", "-1", "--format=%H", "--", *MODULES)
    present = {name: (FOLDER / name).read_bytes() for name in MODULES}
    return {"commit": (commit or b"").decode().strip() or None,
            "modules": {name: hashlib.sha256(raw).hexdigest() for name, raw in present.items()},
            "committed": all(committed_bytes(name) == raw for name, raw in present.items())}


def runtime():
    return {"python": platform.python_version(), "platform": platform.platform()}


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Records

def write_record(path, record):
    """Create a record and wait until it is on the disk. An existing file is never touched."""
    with path.open("xb") as stream:
        stream.write(audit.serialize(record))
        stream.flush()
        os.fsync(stream.fileno())


def repository(folder):
    """The root of the repository of the audit, once the folder is its ledger and its history is complete."""
    top = git(FOLDER, "rev-parse", "--show-toplevel")
    if top is None:
        raise ValueError("the audit must lie in a git repository that can be read")
    root = Path(os.fsdecode(top).rstrip("\r\n")).resolve()
    if Path(folder).resolve() != root / LEDGER:  # a resolved path holds no link, so the ledger is no link either
        raise ValueError(f"attempt records belong in {LEDGER} of this repository and nowhere else")
    if git(root, "rev-parse", "--is-shallow-repository") != b"false\n":
        raise ValueError("the repository is shallow and may lack earlier attempts: fetch the whole history")
    for remote in read(root, "remote").decode().splitlines():
        if not read(root, "for-each-ref", "--count=1", f"refs/remotes/{remote}/"):
            raise ValueError(f"the remote {remote} was never fetched and may hold earlier attempts")
    return root


def read(root, *arguments):
    """The output of a git command whose failure must stop the run."""
    found = git(root, *arguments)
    if found is None:
        raise ValueError("the history of the attempt records cannot be read")
    return found


def committed_records(folder):
    """Digest of every record in any commit that a ref of this repository reaches.

    ``--full-history`` keeps the side of a merge that dropped the records.
    """
    root, blobs = repository(folder), {}
    for commit in read(root, "rev-list", "--all", "--full-history", "--", LEDGER).decode().split():
        for entry in read(root, "ls-tree", "-r", "-z", commit, "--", LEDGER).split(b"\0")[:-1]:
            about, path = entry.split(b"\t", 1)
            mode, _, blob = about.decode().split()
            name = os.fsdecode(path)[len(LEDGER) + 1:]
            if name and not name.lower().endswith(".json"):
                continue  # a note beside the records
            if not RECORD.fullmatch(name) or mode == "120000":  # without a name the folder itself is a file or link
                raise ValueError(f"{name or LEDGER} in commit {commit[:12]} is no attempt record of the plan")
            if blobs.setdefault(name, blob) != blob:
                raise ValueError(f"{name} has two versions in the history of this repository")
    return {name: hashlib.sha256(read(root, "cat-file", "blob", blob)).hexdigest() for name, blob in blobs.items()}


def check_anchor(folder, anchored):
    for name, digest in anchored.items():
        path = folder / name
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} was changed or deleted after it was committed, or is committed on another "
                             f"branch only: bring every committed record back into {LEDGER}")


def read_record(path):
    """A record, or None when it is missing or was never completely written."""
    try:
        record = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def consistent(start, end):
    """Whether an end record repeats its start record and holds the publication it names."""
    publication = end.get("publication")
    digest = None if publication is None else hashlib.sha256(audit.serialize(publication)).hexdigest()
    return (all(end.get(name) == value for name, value in start.items())
            and end.get("publication_sha256") == digest
            and (end.get("publication_status") == "published") == (publication is not None))


def history(folder, comparison):
    """The attempts at one comparison in order, checked against each other.

    One without a complete pair of records was interrupted.
    """
    found, previous, files = [], None, {path.name for path in folder.glob(f"{comparison}-*")}
    while True:
        attempt = f"{comparison}-{len(found) + 1}"
        names = [f"{attempt}.{part}.json" for part in ("start", "end")]
        if not files.intersection(names):
            break
        if names[0] not in files:
            raise ValueError(f"the start record of {attempt} was changed or deleted")
        files.difference_update(names)
        start, end = (read_record(folder / name) for name in names)
        for record in (start, end):
            if record is not None and (record.get("attempt"), record.get("comparison"), record.get("previous")) != (
                    attempt, comparison, previous):
                raise ValueError(f"a record up to {attempt} was changed")
        if start and end and not consistent(start, end):
            raise ValueError(f"a record of {attempt} was changed")
        last = folder / names[1] if (folder / names[1]).exists() else folder / names[0]
        digest = hashlib.sha256(last.read_bytes()).hexdigest()
        unknown = {"attempt": attempt, "comparison": comparison, "previous": previous, "kind": None,
                   "code": {"commit": None, "modules": None}}
        found.append({**(end if start and end else {**unknown, **(start or {}), "outcome": "interrupted"}),
                      "record_sha256": digest})
        previous = {"attempt": attempt, "record_sha256": digest}
    if files:
        raise ValueError(f"the records of {comparison} have a gap: one was changed or deleted")
    return found


# The retry policy

def permitted(earlier, attempt):
    """The kind and time limit of a retry, or a refusal."""
    if not earlier:
        raise ValueError("there is no earlier attempt to repeat")
    last = earlier[-1]
    if last["outcome"] == "interrupted":
        raise ValueError(f"{last['attempt']} was interrupted and may not be repeated without an amendment")
    if last["publication_status"] == "published":
        raise ValueError(f"{last['attempt']} was published and is never repeated")
    if len(earlier) >= MAXIMUM:
        raise ValueError("a comparison has at most three attempts")
    if any(attempt[name] != last[name] for name in ("plan_sha256", "sources")):
        raise ValueError("a retry needs the same plan and sources")
    if last["publication_reason"] != "time_limit_reached":
        if attempt["code"]["commit"] == last["code"]["commit"]:
            raise ValueError("a retry after a software error needs a new commit with the correction")
        if any(attempt["code"]["modules"] == record["code"]["modules"] for record in earlier):
            raise ValueError("a retry after a software error needs modules that no earlier attempt used")
        return "software_retry", FIRST_SECONDS
    if any(record["kind"] == "timeout_retry" for record in earlier):
        raise ValueError("a comparison has one retry after a time limit")
    if attempt["code"] != last["code"]:
        raise ValueError("a retry after a time limit needs the same commit and modules")
    if attempt["runtime"]["python"] != last["runtime"]["python"]:
        raise ValueError("a retry after a time limit needs the same Python version")
    if audit.analysis_parameters() != {k: v for k, v in last["parameters"].items() if k != "seconds"}:
        raise ValueError("a retry after a time limit needs the same parameters")
    return "timeout_retry", TIMEOUT_RETRY_SECONDS


# Running

def execute(data_dir, folder, plan_path=None, sources_path=None, retry=None):
    """Run every comparison without an attempt, or retry one, and report the latest state of all."""
    folder = Path(folder).resolve()
    plan, plan_digest = audit.load_plan(plan_path)
    audit.pinned_sources(plan, sources_path)
    code = code_identity()
    if not code["committed"]:
        raise ValueError("the audit code is not committed, so an attempt could not name it")
    anchored = committed_records(folder)
    check_anchor(folder, anchored)
    past = {comparison["id"]: history(folder, comparison["id"]) for comparison in plan["comparisons"]}
    chosen = [comparison for comparison in plan["comparisons"]
              if (comparison["id"] == retry if retry else not past[comparison["id"]])]
    if not chosen:
        raise ValueError(f"unknown comparison {retry}" if retry else "every comparison already has an attempt")
    planned = []
    for comparison in chosen:
        earlier = past[comparison["id"]]
        attempt = {
            "attempt": f"{comparison['id']}-{len(earlier) + 1}", "comparison": comparison["id"], "code": code,
            "previous": {name: earlier[-1][name] for name in ("attempt", "record_sha256")} if earlier else None,
            "plan_sha256": plan_digest, "runtime": runtime(),
            "sources": {comparison[side]["file"]: comparison[side]["sha256"] for side in ("earlier", "later")}}
        kind, seconds = permitted(earlier, attempt) if retry else ("first", FIRST_SECONDS)
        for record in earlier:
            if not {f"{record['attempt']}.{part}.json" for part in ("start", "end")} <= anchored.keys():
                raise ValueError(f"commit the records of {record['attempt']} before a retry")
        planned.append((comparison, {**attempt, "kind": kind, "parameters": {
            "seconds": seconds, **audit.analysis_parameters()}}))
    checked = [audit.check_digests(comparison, data_dir) for comparison, _ in planned]
    folder.mkdir(exist_ok=True)
    for (comparison, attempt), pair in zip(planned, checked):
        perform(comparison, attempt, pair, data_dir, folder, plan)
    return assemble(plan, plan_digest, folder)


def perform(comparison, attempt, pair, data_dir, folder, plan):
    """One attempt between its two records. An interruption is recorded and passed on."""
    attempt = {**attempt, "started": now()}
    write_record(folder / f"{attempt['attempt']}.start.json", attempt)
    result, error, outcome = None, None, "interrupted"
    try:
        result, error = audit.attempt(comparison, data_dir, plan, pair, attempt["parameters"]["seconds"])
        outcome = "finished"
    finally:
        published = result is not None and result["publication_status"] == "published"
        write_record(folder / f"{attempt['attempt']}.end.json", {
            **attempt, "ended": now(), "outcome": outcome, "error": error,
            "publication_status": result and result["publication_status"],
            "publication_reason": result and result["publication_reason"],
            "publication_sha256": hashlib.sha256(audit.serialize(result)).hexdigest() if published else None,
            "publication": result if published else None, "withheld": None if published else result})


def assemble(plan, plan_digest, folder):
    """The report: the latest publication of every comparison, and every attempt that led to it."""
    comparisons, lineage = [], []
    for comparison in plan["comparisons"]:
        records = history(folder, comparison["id"])
        if records:
            comparisons.append(records[-1].get("publication") or records[-1].get("withheld") or {
                "id": comparison["id"], "classification": None, "reason": None,
                "publication_status": "withheld", "publication_reason": "interrupted"})
        lineage += [{
            "attempt": record["attempt"], "kind": record["kind"], "previous": record["previous"],
            "code_commit": record["code"]["commit"], "modules": record["code"]["modules"],
            "outcome": record["outcome"], "publication_status": record.get("publication_status"),
            "publication_reason": record.get("publication_reason"),
            "publication_sha256": record.get("publication_sha256"), "record_sha256": record["record_sha256"],
        } for record in records]
    return {"schema_version": 1, "study": plan["study"], "plan_sha256": plan_digest,
            "comparisons": comparisons, "attempts": lineage}
