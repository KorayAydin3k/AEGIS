"""Rebuild and check reports/sba-term-assessment.json, the methodology assessment of the SBA term results.

It counts how many loans TermInMonths > 0 alone removes from the 2022 and 2023 cohorts and prints limits, never the counts.
--check rebuilds the expected document from the four pinned SBA files, the committed plan, protocol, attempt records,
reports and code, and compares every field. It never writes, matches no loans and runs no term availability audit.
Errors name a file, field or place in the document, never a value.

python benchmarks/sba_term_filter_effect.py --data-dir data/raw/sba7a [--check reports/sba-term-assessment.json]
"""
import argparse
import ast
import hashlib
import json
import sys
from collections import Counter
from datetime import date
from functools import cache
from pathlib import Path

import sba_term_attempts as attempts
import sba_term_availability as audit

VERSION = "2.0.0"
ROOT = Path(__file__).resolve().parents[1]
# The reviewed commit that holds the attempt records and every file the assessment refers to.
BASE = "15a9da94ffbece408cef3a6e61a0fd8d911fdeb0"
# SHA-256 of the free text in the sidecar, in document order. New wording needs a reviewed change here.
REVIEWED_TEXT = "d71213c3eb7ec7a75dfce10442377bea7b205ec0563779d7aa8d76879538050a"
TEXT = ...  # stands for free text in the expected document

P1_JUNE, OLD = "fy2010-2019-2026-06-30", "fy2010-2019-2026-09-30"
JUNE, NEW = "fy2020-present-2026-06-30", "fy2020-present-2026-09-30"
MODELS = (OLD, NEW)  # the snapshots behind the published results. June is a comparison only.
TRAINING = "training-closed-before-2022"

# Rules on the disbursement date and the last day of the 36-month window, as in the study named beside them.
COHORTS = {
    "training-closed-before-2022": lambda start, end: end < date(2022, 1, 1),  # sba_holdout_2022, sba_calibration_2023
    "calibration-2019": lambda start, end: start.year == 2019 and end < date(2023, 1, 1),  # sba_calibration_2023
    "test-2022": lambda start, end: start.year == 2022,  # sba_holdout_2022
    "test-2023-jan-jun": lambda start, end: date(2023, 1, 1) <= start < date(2023, 7, 1),  # mature in both files
    "test-2023-jan-sep": lambda start, end: date(2023, 1, 1) <= start < date(2023, 10, 1),  # sba_calibration_2023
}
# A window that closed before 2022 began before 2019. Loans of the FY2020+ files were approved later.
SNAPSHOTS = {TRAINING: (OLD,), "test-2023-jan-jun": (JUNE, NEW), "test-2023-jan-sep": MODELS}

DEFINITIONS = {
    "eligible_loans": "Loans of one cohort in one snapshot that pass every rule of prepare() except TermInMonths > 0",
    "positive_term_loans": "Eligible loans with TermInMonths > 0, the loans the studies used",
    "excluded_loans": "Eligible loans whose term is missing, zero or negative, removed by the filter alone",
    "filter_exclusion_rate": {
        "numerator": "excluded_loans", "denominator": "positive_term_loans + excluded_loans",
        "scope": "Per snapshot and cohort. The rate of a whole cohort pools the 2026-09-30 snapshots.",
        "label": "Upper limit that follows from the published values alone. It is the same for every count they allow."},
    "june_to_september_filter_exclusion_rate_change": "Size of the difference between the filter exclusion rates of one "
        "cohort in the 2026-06-30 and 2026-09-30 snapshots, in percentage points"}


# Disclosure. Every label is a function of published values, so it cannot narrow a count.

def count_band(count):
    return "<10" if count < 10 else ">=10"


def rate_label(most, loans):
    """The limit on an exclusion rate when at most this many loans join at least this many with a term."""
    share = 1 if most is None else most / (loans + most)
    return next((label for limit, label in ((0.001, "<0.1%"), (0.01, "<1%")) if share < limit), None)


# Counting

def window_end(start):
    """36 calendar months later. 29 February ends on the 28th, as with pandas.DateOffset."""
    leap = (start.month, start.day) == (2, 29)
    return start.replace(year=start.year + 3, day=28 if leap else start.day)


def value(row, field, parse, name, line):
    """A parsed field, or None when it is empty. Other text stops the count and is never quoted."""
    found = parse(row[field])
    if found == "invalid":
        raise audit.SourceError(f"{name}: unreadable {field} at line {line}")
    return None if found == "missing" else found


def tally(path, as_of):
    """Loans that pass every other rule of aegis_sba_batch.prepare(), split by the term filter. Exact, so internal."""
    cutoff, found = date.fromisoformat(as_of), {name: Counter() for name in COHORTS}
    for line, row in audit.read_rows(path):
        approved, start, off = (value(row, field, audit.parse_day, path.name, line)
                                for field in ("ApprovalDate", "FirstDisbursementDate", "ChargeOffDate"))
        amount, term = (value(row, field, audit.parse_number, path.name, line)
                        for field in ("GrossApproval", "TermInMonths"))
        if row["AsOfDate"].strip() != as_of:
            raise audit.SourceError(f"{path.name}: as_of mismatch at line {line}")
        if start is None or approved is None or approved > start or amount is None or amount <= 0:
            continue
        end = window_end(start)
        if end > cutoff or (off is None and row["LoanStatus"] == "CHGOFF") or (off and not start <= off <= cutoff):
            continue
        side = "kept" if term is not None and term > 0 else "excluded"
        for name, rule in COHORTS.items():
            if rule(start, end):
                found[name].update({side: 1, side + "_events": int(off is not None and off <= end)})
    return found


# Publishing

def lead_floor(lead, loans, added):
    """The least a lead in captures can become when loans return to a cohort whose scores stay fixed.

    A loan with a charge-off can enter the trailing queue only, one without can displace a capture from the leading
    queue only. Either costs one. So does each further review slot of the 10% budget.
    """
    return lead - added - ((loans + added + 9) // 10 - (loans + 9) // 10)


def describe(name, found, published):
    """One cohort in limits."""
    if name == TRAINING and (any(found[NEW][name].values()) or found[OLD][name]["excluded"] > published["exclusion_limit"]):
        raise ValueError(f"{name}: the counts contradict the published report")
    rows, entry, most = [], {"published_loans": None, "filter_exclusion_rate": None}, {}
    for snapshot in SNAPSHOTS.get(name, (OLD, JUNE, NEW)):
        row = found[snapshot][name]
        band, many = count_band(row["excluded"]), row["kept"] >= 10_000
        most[snapshot] = 9 if band == "<10" else published["exclusion_limit"] if name == TRAINING else None
        loans = published["cohorts"][name][0] if name == TRAINING else 10_000
        rows.append({"snapshot_id": snapshot, "excluded_loans": band, "positive_term_loans": ">=10000" if many else "<10000",
                     "filter_exclusion_rate": rate_label(most[snapshot], loans) if many else None})
    if name in published["cohorts"]:
        loans, events = published["cohorts"][name]
        used = [snapshot for snapshot in MODELS if snapshot in most]
        if sum(found[s][name]["kept"] for s in used) != loans or (
                events is not None and sum(found[s][name]["kept_events"] for s in used) != events):
            raise ValueError(f"{name}: the counts differ from the published report")
        limits = [most[s] for s in used]
        entry = {"published_loans": loans, "filter_exclusion_rate": rate_label(None if None in limits else sum(limits), loans)}
    if JUNE in most:
        rates = {row["filter_exclusion_rate"] for row in rows if row["snapshot_id"] != OLD}
        entry["june_to_september_filter_exclusion_rate_change"] = "<0.1 pp" if rates == {"<0.1%"} else None
    return entry | {"excluded_only_by_filter": rows}


def measure(found, published):
    """Everything that may be published about exact counts."""
    cohorts = {name: describe(name, found, published) for name in COHORTS}

    def at_most(name):
        bands = [row["excluded_loans"] for row in cohorts[name]["excluded_only_by_filter"] if row["snapshot_id"] in MODELS]
        return 9 * len(bands) if set(bands) == {"<10"} else None

    lead, loss = at_most("test-2022"), at_most("test-2023-jan-sep")
    # An offset moves the log loss of one loan by its own size at most.
    rise = published["log_loss_rise"] * published["cohorts"]["test-2023-jan-sep"][0]
    return {"script_version": VERSION, "definitions": DEFINITIONS, "cohorts": cohorts, "robustness": {
        "restored_test_loans_at_most": {"test-2022": lead, "test-2023-jan-sep": loss},
        "capture_lead_2022_keeps_its_sign": lead is not None and lead_floor(
            published["capture_lead"], published["cohorts"]["test-2022"][0], lead) > 0,
        "log_loss_rise_2023_keeps_its_sign": loss is not None and rise > loss * abs(published["log_odds_offset"])}}


# Committed evidence

@cache
def committed(path):
    """A file as the reviewed commit holds it."""
    raw = attempts.git(ROOT, "cat-file", "blob", f"{BASE}:{path}")
    if raw is None:
        raise ValueError(f"{path}: the reviewed commit is not available")
    return raw


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pin(path):
    """Path and digest of a file that must still equal the reviewed commit."""
    raw = committed(path)
    if (ROOT / path).read_bytes() != raw:
        raise ValueError(f"{path}: differs from the reviewed commit")
    return {"path": path, "sha256": sha(raw)}


def line(path, text):
    """path:line of the only line holding this text in the reviewed commit."""
    found = [number for number, row in enumerate(committed(path).decode().splitlines(), 1) if text in row]
    if len(found) != 1:
        raise ValueError(f"{path}: a quoted line is missing or repeated")
    return f"{path}:{found[0]}"


PLAN, MANIFEST = "benchmarks/sba_term_availability_plan.json", "benchmarks/sba_term_availability_sources.json"
PROTOCOL, BATCH, CHALLENGERS = "docs/sba-term-availability.md", "benchmarks/aegis_sba_batch.py", "benchmarks/sba_challengers.py"
HOLDOUT, CALIBRATION = "benchmarks/sba_holdout_2022.py", "benchmarks/sba_calibration_2023.py"
REPORTS = ("sba7a-36m", "sba-challengers", "sba-temporal-sensitivity", "sba-holdout-2022", "sba-calibration-2023",
           "sba-capacity-2022", "sba-intervention-2022", "sba-snapshot-queues", "sba-snapshot-revisions")
CODE = (BATCH, CHALLENGERS, "benchmarks/sba_temporal_sensitivity.py", HOLDOUT, CALIBRATION, "benchmarks/sba_capacity_2022.py",
        "benchmarks/sba_snapshot_queues.py", "benchmarks/sba_snapshot_revisions.py", "src/aegis/intervention.py")
# The report whose reassessment status a derived report follows. A digest or the same models and training loans must confirm it.
PARENTS = {"sba-temporal-sensitivity": "sba-challengers", "sba-capacity-2022": "sba-holdout-2022",
           "sba-intervention-2022": "sba-capacity-2022", "sba-snapshot-queues": "sba-holdout-2022", "sba-snapshot-revisions": None}
# The cohorts each study uses, with the line that selects them, and the finding that must hold with every loan restored.
STUDIES = {"sba-holdout-2022": (HOLDOUT, {TRAINING: "train = data[", "test-2022": "test = data["}, "capture_lead_2022_keeps_its_sign"),
           "sba-calibration-2023": (CALIBRATION, {TRAINING: "train = data[", "calibration-2019": "calibration = data[",
                                                  "test-2023-jan-sep": "test = data["}, "log_loss_rise_2023_keeps_its_sign")}


def report(name):
    return json.loads(committed(f"reports/{name}.json"))


def sources():
    """The four pinned snapshots, the plan and its digest. The manifest supplies the digest the plan leaves open."""
    plan, digest = audit.load_plan()
    unpinned = {pair[side]["file"] for pair in plan["comparisons"] for side in ("earlier", "later") if not pair[side]["sha256"]}
    audit.pinned_sources(plan, ROOT / MANIFEST)
    pins = {}
    for pair, names in zip(plan["comparisons"], ((P1_JUNE, OLD), (JUNE, NEW)), strict=True):
        for side, name in zip(("earlier", "later"), names):
            if not name.endswith(pair[side]["as_of"]):
                raise ValueError("the plan names other snapshots")
            pins[name] = pair[side] | {"pinned_by": MANIFEST if pair[side]["file"] in unpinned else PLAN}
    return pins, plan, digest


def published_counts():
    base, holdout, calibration = (report(name) for name in ("sba7a-36m", "sba-holdout-2022", "sba-calibration-2023"))
    if holdout["train"] != calibration["train"]:
        raise ValueError("the two reports name different training cohorts")
    year, later = holdout["periods"]["year"], calibration["periods"]["all"]
    return {
        "cohorts": {TRAINING: (holdout["train"], None),
                    "calibration-2019": (calibration["calibration_loans"], calibration["calibration_events"]),
                    "test-2022": (year["loans"], year["events"]), "test-2023-jan-sep": (later["loans"], later["events"])},
        # Every loan of the old file left out after disbursement, for any reason.
        "exclusion_limit": base["counts"]["other_exclusions_after_disbursement"],
        "capture_lead": year["models"]["hist_boost_without_term"]["caught"] - year["models"]["logistic_without_term"]["caught"],
        "log_loss_rise": later["calibrated"]["log_loss"] - later["raw"]["log_loss"],
        "log_odds_offset": calibration["log_odds_offset"]}


def model_inputs(path):
    """Numeric inputs and line of every model a study defines, read from the code without running it."""
    numbers = next(ast.literal_eval(node.value) for node in ast.parse(committed(BATCH)).body
                   if isinstance(node, ast.Assign) and node.targets[0].id == "NUM")
    found = {}
    for node in ast.walk(ast.parse(committed(path))):
        if isinstance(node, ast.Tuple) and len(node.elts) > 1 and isinstance(node.elts[0], ast.Constant):
            name, inputs = node.elts[0].value, node.elts[1]
            if isinstance(inputs, ast.List):
                found[name] = ast.literal_eval(inputs), f"{path}:{node.lineno}"
            elif "NUM" in (getattr(inputs, "id", None), getattr(inputs, "attr", None)):
                found[name] = numbers, f"{path}:{node.lineno}"
    return found


def results(document):
    """Where a report holds the results of each model."""
    found = {}

    def walk(node, path):
        for key, child in node.items() if isinstance(node, dict) else enumerate(node):
            if isinstance(child, dict) and "caught" in child:
                found.setdefault(document["model"] if key in ("raw", "calibrated") else key, []).append(f"{path}/{key}")
            elif isinstance(child, (dict, list)):
                walk(child, f"{path}/{key}")
    walk(document, "")
    return found


# The expected document

def audit_finding(plan, digest):
    """What the committed attempt records establish, and the commit of the code that wrote them."""
    comparisons, commits = [], set()
    for pair, snapshots in zip(plan["comparisons"], ([P1_JUNE, OLD], [JUNE, NEW]), strict=True):
        record = attempts.history(ROOT / attempts.LEDGER, pair["id"])[-1]
        publication, files = record["publication"], [pair[side] for side in ("earlier", "later")]
        if record["plan_sha256"] != digest or record["sources"] != {source["file"]: source["sha256"] for source in files}:
            raise ValueError(f"{pair['id']}: the attempt record names another plan or other sources")
        commits.add(record["code"]["commit"])
        comparisons.append({
            "comparison_id": pair["id"], "attempt_id": record["attempt"], "classification": publication["classification"],
            "classification_reason": publication["reason"], "publication_status": record["publication_status"],
            "publication_sha256": record["publication_sha256"], "source_snapshot_ids": snapshots,
            **{f"{part}_record": pin(f"{Path(attempts.LEDGER).as_posix()}/{record['attempt']}.{part}.json") for part in ("start", "end")}})
    protocol = committed(PROTOCOL).decode()
    if (len(commits) != 1 or "evidence_of_post_origination_change" not in {c["classification"] for c in comparisons}
            or "It does not show that model performance was inflated." not in protocol
            or "Snapshot terms at origination are unverified." not in report("sba-challengers")["note"]):
        raise ValueError("the committed evidence no longer supports the finding")
    first = plan["comparisons"][0]
    return {
        "field": "TermInMonths", "post_origination_mutability": "observed", "point_in_time_availability": "unverified",
        "leakage_status": "potential_not_proven", "leakage_status_scope": TEXT,
        "observation_window": {"from": first["earlier"]["as_of"], "to": first["later"]["as_of"]},
        "comparisons": comparisons, "counts": TEXT,
        "combined_report": {"sha256": sha(audit.serialize(attempts.assemble(plan, digest, ROOT / attempts.LEDGER))),
                            "in_repository": False, "note": TEXT}}, commits.pop()


def classify(measured):
    """Every published model by whether the code gives it the term, and what follows for its results."""
    direct, settled, pending = [], [], []
    for name, path in (("sba7a-36m", BATCH), ("sba-challengers", CHALLENGERS), ("sba-holdout-2022", CHALLENGERS),
                       ("sba-calibration-2023", CHALLENGERS)):
        document, inputs = report(name), model_inputs(path)
        for model, pointers in results(document).items():
            numbers, place = inputs[model]
            entry = {"id": f"{name}/{model}", "report_id": name, "model_key": model}
            if "term_years" in numbers:
                entry |= {"specification": place, "estimator": TEXT, "model_input_status": "direct_model_input",
                          "input_feature": "term_years", "source_field": "TermInMonths",
                          "derivation": line(BATCH, 'frame["term_years"]'), "also_sample_filtered": True, "result_pointers": pointers,
                          "temporal_availability_concern": TEXT, "leakage_status": "potential_not_proven",
                          "reassessment_status": "required", "why_not_proof_of_inflation": TEXT}
                if name == "sba-challengers":
                    twin = f"{model}_without_term"
                    entry["term_free_counterpart"] = f"{name}/{twin}" if twin in inputs else None
                    same = [str(year["year"]) for year, period in zip(report("sba7a-36m")["annual"], document["periods"])
                            if year["origination"] == period["models"][model]]
                    if same:
                        entry["same_published_results_as"] = {"id": "sba7a-36m/origination", "periods": same}
                direct.append(entry)
                continue
            entry |= {"model_input_status": "not_a_model_input", "filter_id": "positive-term"}
            if name in STUDIES:
                _, cohorts, finding = STUDIES[name]
                holds = measured["robustness"][finding] and all(measured["cohorts"][c]["filter_exclusion_rate"] for c in cohorts)
                settled.append(entry | {"cohort_ids": list(cohorts), "result_pointers": pointers,
                                        "reassessment_status": "not_required" if holds else "required"})
            else:
                pending.append(entry | {"reassessment_status": "pending_quantification", "result_pointers": pointers, "reason": TEXT})
    return direct, settled, pending


def derived_results(pins):
    entries = []
    for name, parent in PARENTS.items():
        document = report(name)
        if parent and pins[parent] not in map(str, document.values()):
            other = report(parent)
            if document["training_loans"] != other["train"] or set(document["models"]) != set(other["periods"]["year"]["models"]):
                raise ValueError(f"reports/{name}.json: does not follow its parent")
        entries.append({"report_id": name, "parent_report_id": parent,
                        "reassessment_status": "follows_parent" if parent else None, "note": TEXT})
    return entries


def claim_correction():
    years, periods = report("sba7a-36m")["annual"], report("sba-challengers")["periods"][:2]
    amount, full = (sum(year[model]["caught"] for year in years) for model in ("amount_only", "origination"))
    without = sum(period["models"]["logistic_without_term"]["caught"] for period in periods)
    return {
        "claim_id": "sba-2017-2018-additional-captures", "periods": [str(year["year"]) for year in years], "published_claim": TEXT,
        "published_total": full - amount,
        "decomposition": {"already_present_without_term": without - amount, "additional_when_term_is_added": full - without},
        "captured": {"amount_only": amount, "four_fields_without_term": without, "five_fields_with_term": full},
        "method": TEXT, "causal_estimate": False, "interpretation": TEXT,
        "sources": [
            {"report_id": "sba7a-36m",
             "pointers": [f"/annual/{n}/{model}/caught" for n in (0, 1) for model in ("amount_only", "origination")]},
            {"report_id": "sba-challengers", "pointers": [f"/periods/{n}/models/logistic_without_term/caught" for n in (0, 1)]}],
        "historical_report_changed": False,
        "claim_locations": [line("README.md", "195 additional cases"),
                            line("RESEARCH.md", "Caught using five origination fields"),
                            line("RESEARCH.md", "195 additional cases"),
                            line("docs/research-platform-review.md", "195 additional captures")]}


def expected(measured, pins, plan, digest):
    """The whole sidecar as the evidence gives it, with TEXT where a person wrote the wording."""
    finding, audit_commit = audit_finding(plan, digest)
    direct, settled, pending = classify(measured)
    history = [{"report_id": name, **pin(f"reports/{name}.json")} for name in REPORTS]
    places = {cohort: [line(path, uses[cohort]) for path, uses, _ in STUDIES.values() if cohort in uses] for cohort in COHORTS}
    calibration = next(row["excluded_loans"] for row in measured["cohorts"]["calibration-2019"]["excluded_only_by_filter"]
                       if row["snapshot_id"] == OLD)
    here = Path(__file__).name
    return {
        "schema_version": 1, "assessment_id": "sba-term-assessment", "assessment_date": TEXT, "document_status": TEXT, "purpose": TEXT,
        "vocabulary": {
            "post_origination_mutability": ["observed", "not_observed_in_window", "not_determinable"],
            "point_in_time_availability": ["verified", "unverified"],
            "leakage_status": ["potential_not_proven", "confirmed", "excluded"],
            "model_input_status": ["direct_model_input", "not_a_model_input"],
            "reassessment_status": ["required", "not_required", "pending_quantification", "follows_parent"]},
        "provenance": {
            "repository_commit": BASE, "audit_code_commit": audit_commit, "attempt_records_commit": BASE,
            "protocol": pin(PROTOCOL), "plan": pin(PLAN) | {"sha256": digest}, "source_pins": pin(MANIFEST),
            "source_snapshots": {name: {"file": source["file"], "sha256": source["sha256"], "pinned_by": source["pinned_by"],
                                        "use": "hash_verified_only" if name == P1_JUNE else "hash_verified_and_counted"}
                                 for name, source in pins.items()},
            "historical_reports": history, "model_code": [pin(path) for path in CODE]},
        "audit_finding": finding,
        "direct_feature_dependencies": direct,
        "sample_selection_dependencies": {
            "filters": [{"filter_id": "positive-term", "rule": "TermInMonths > 0", "location": line(BATCH, "data.TermInMonths > 0"),
                         "applied_by": "prepare()", "scope": TEXT}],
            "disclosure": {"form": "limits_from_published_values", "note": TEXT},
            "cohorts": [{"cohort_id": name, "definition": TEXT, "defined_at": found,
                         "shared_by_reports": [study for study, (_, uses, _) in STUDIES.items() if name in uses]}
                        for name, found in places.items() if found],
            "snapshot_use": TEXT, "measurements": measured,
            "upper_bounds": {"basis": TEXT, "cohorts": [
                {"cohorts": ["2017 evaluation", "2018 evaluation", "training for 2017", "training for 2018",
                             "training for January to September 2019"], "report_ids": ["sba7a-36m", "sba-challengers"],
                 "contained_in": TRAINING, "excluded_loans_at_most": report("sba7a-36m")["counts"]["other_exclusions_after_disbursement"],
                 "limit_source": {"report_id": "sba7a-36m", "pointer": "/counts/other_exclusions_after_disbursement"}, "note": TEXT},
                {"cohorts": ["January to September 2019 evaluation"], "report_ids": ["sba-challengers"],
                 "contained_in": "calibration-2019", "excluded_loans": calibration}]},
            "models": settled,
            "conclusion": {"statement": TEXT, "robustness": TEXT, "not_established": [TEXT, TEXT], "interval_pointer": {
                "report_id": "sba-holdout-2022", "pointer": "/annual_extra_caught_paired_loan_bootstrap_95"}},
            "evidence": {
                "method": TEXT,
                "command": f"python benchmarks/{here} --data-dir data/raw/sba7a --check reports/sba-term-assessment.json",
                "code": [{"path": path, "sha256": audit.file_digest(ROOT / path)} for path in (f"benchmarks/{here}", f"tests/test_{here}")]
                        + [pin(f"benchmarks/{name}") for name in sorted(attempts.MODULES)],
                "code_note": TEXT, "independent_check": TEXT, "production_function": TEXT, "requirements": TEXT}},
        "derived_results": derived_results({entry["report_id"]: entry["sha256"] for entry in history}),
        "pending_quantification": pending,
        "claim_corrections": [claim_correction()],
        "unresolved_questions": [{"id": name, "question": TEXT, "status": status} for name, status in (
            ("approval-time-availability", "unverified"), ("nature-of-changes", "unresolved"),
            ("performance-inflation", "not_demonstrated"),
            ("cohorts-2017-2018", "bounded_not_quantified"), ("cohort-2019-jan-sep", "bounded_not_quantified"))],
        "limitations": [TEXT] * 6}


# Running

def assess(data_dir):
    """The expected document. All four files are hashed before one is parsed."""
    pins, plan, digest = sources()
    for source in pins.values():
        if audit.file_digest(data_dir / source["file"]) != source["sha256"]:
            raise audit.SourceError(f"{source['file']}: sha256 mismatch")
    found = {name: tally(data_dir / source["file"], source["as_of"]) for name, source in pins.items() if name != P1_JUNE}
    return expected(measure(found, published_counts()), pins, plan, digest)


def compare(wanted, given, place, texts):
    """Places where the sidecar differs. Unknown fields are reported at their parent, so no foreign text is printed."""
    if wanted is TEXT:
        texts.append(given)
        return [] if isinstance(given, str) else [place]
    if type(wanted) is not type(given):
        return [place]
    if isinstance(wanted, dict):
        wrong = [f"{place}/{key}" for key in wanted if key not in given] + [place or "/"] * (not given.keys() <= wanted.keys())
        return wrong + [spot for key in given if key in wanted for spot in compare(wanted[key], given[key], f"{place}/{key}", texts)]
    if isinstance(wanted, list):
        if len(wanted) != len(given):
            return [place]
        return [spot for n, pair in enumerate(zip(wanted, given)) for spot in compare(*pair, f"{place}/{n}", texts)]
    return [] if wanted == given else [place]


def check(raw, wanted):
    """The document status of a sidecar whose every field is as expected."""
    try:
        given = json.loads(raw)
        plain = (json.dumps(given, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode()
    except ValueError:
        raise ValueError("the sidecar is not readable JSON") from None
    if plain != raw:
        raise ValueError("the sidecar is not in its canonical form")
    texts = []
    wrong = compare(wanted, given, "", texts)
    if wrong:
        raise ValueError(f"the sidecar differs at {wrong[0]}" + (f" and {len(wrong) - 1} more" if wrong[1:] else ""))
    status = given["document_status"]
    if status not in ("draft_for_review", "final"):
        raise ValueError("the sidecar differs at /document_status")
    texts.remove(status)
    if sha(json.dumps(texts).encode()) != REVIEWED_TEXT:
        raise ValueError("the free text of the sidecar differs from the reviewed text")
    return status


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", type=Path, required=True, help="Folder holding the four pinned SBA files")
    parser.add_argument("--check", type=Path, metavar="SIDECAR", help="Check this file instead of printing the measurements")
    args = parser.parse_args(argv)
    try:
        wanted = assess(args.data_dir)
        status = check(args.check.read_bytes(), wanted) if args.check else None
    except OSError as error:
        raise SystemExit(f"Assessment stopped: cannot read {Path(error.filename or 'input').name}") from None
    except (audit.SourceError, ValueError) as error:
        raise SystemExit(f"Assessment stopped: {error}") from None
    except Exception as error:  # its message could quote data
        raise SystemExit(f"Assessment stopped: {type(error).__name__}") from None
    if args.check:
        print("Verified: four source files, committed evidence, every classification, the measurements and the reviewed text.")
        print(f"Document status: {status}")
    else:
        sys.stdout.buffer.write(audit.serialize(wanted["sample_selection_dependencies"]["measurements"]))


if __name__ == "__main__":
    main()
