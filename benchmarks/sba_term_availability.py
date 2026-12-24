"""Audit whether published SBA 7(a) loan terms change between two snapshots. Aggregates only.

The rules are fixed by sba_term_availability_plan.json. Borrower fields are turned into a keyed
digest under a salt that exists only for one comparison, and nothing about one loan is returned.
"""
import argparse
import csv
import hashlib
import hmac
import json
import math
import re
import secrets
import sys
import traceback
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from functools import lru_cache
from pathlib import Path

import sba_term_disclosure as disclosure
from sba_term_disclosure import EXIT_DATES, GAP_BINS, GROUPS, HIDDEN, TERM_CATEGORIES

KEY = ("BorrName", "BorrStreet", "BorrZip", "LocationID", "ApprovalDate")
AMOUNTS = ("GrossApproval", "InitialInterestRate")
REQUIRED = ("AsOfDate", *KEY, "FirstDisbursementDate", *AMOUNTS, "TermInMonths", "LoanStatus",
            "ChargeOffDate", "PaidInFullDate", "RevolverStatus")
EXCLUSIONS = ("approval_date_missing", "approval_date_invalid", "disbursement_date_missing",
              "disbursement_date_invalid", "disbursed_before_approval", "disbursed_after_snapshot",
              "key_incomplete", "key_duplicated_earlier", "key_duplicated_later", "unmatched_earlier_only",
              "disbursement_date_mismatch", "amount_missing_or_invalid", "amount_unequal")
# The group labels in sba_term_disclosure are the only texts that may become a label here:
# anything else could carry borrower text into the report.
PLAN_PATH = Path(__file__).with_name("sba_term_availability_plan.json")
# The approved protocol. A different plan needs a reviewed change here, not only a new digest file.
LOCK = "291dd6c1d0cdaf5234919d102752fdfdd78be877bada75933627edde56c294fc"
# How the files write labels that the data dictionary spells differently (Amendment 3).
SOURCE_LABELS = {"LoanStatus": {"P I F": "PIF"}, "RevolverStatus": {"N": "0", "Y": "1"}}
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
NUMBER = re.compile(r"[+-]?([0-9]+(\.[0-9]*)?|\.[0-9]+)([Ee][+-]?[0-9]+)?")


class SourceError(ValueError):
    """A snapshot that cannot be analysed. The message holds a file name and a line number at most."""


# Field rules

def parse_number(text):
    """An exact Decimal, or the string "missing" or "invalid". Binary floats are never involved."""
    text = (text or "").strip()
    if not text:
        return "missing"
    if not NUMBER.fullmatch(text):
        return "invalid"
    try:
        return Decimal(text)
    except InvalidOperation:  # an exponent no Decimal can hold
        return "invalid"


def term_state(text):
    """Classify a term. Invalid values keep their text so that a change between them stays visible."""
    number = parse_number(text)
    if number == "missing":
        return "missing", None
    if number == "invalid" or number < 0 or number != number.to_integral_value():
        return "invalid", text.strip()
    return ("informative", number) if number else ("zero", None)


def parse_day(text):
    """A date from YYYY-MM-DD text, or the string "missing" or "invalid"."""
    text = text.strip()
    if not text:
        return "missing"
    if DATE.fullmatch(text):
        try:
            return date.fromisoformat(text)
        except ValueError:
            pass
    return "invalid"


def completed_months(start, end):
    """Signed count of completed calendar months, with no month-end adjustment."""
    if start > end:
        return -completed_months(end, start)
    return 12 * (end.year - start.year) + end.month - start.month - (end.day < start.day)


def multiple_of_twelve(months):
    """Exact for any whole Decimal, including values wider than the arithmetic context."""
    _, digits, exponent = months.as_tuple()
    remainder = 0
    for digit in digits[:exponent] if exponent < 0 else digits:
        remainder = (remainder * 10 + digit) % 12
    return not remainder * pow(10, max(exponent, 0), 12) % 12


def gap_bin(gap):
    return GAP_BINS[(gap > -13) + (gap > -2) + (gap > 1) + (gap > 12)]


# Exact binomial interval

def incomplete_beta(x, a, b):
    """Regularized incomplete beta by Lentz's continued fraction."""
    if x <= 0 or x >= 1:
        return float(x >= 1)
    if x > (a + 1) / (a + b + 2):
        return 1.0 - incomplete_beta(1.0 - x, b, a)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log1p(-x)) / a
    tiny = 1e-300
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    value = d
    for m in range(1, 100_000):
        for term in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                     -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d, c = 1.0 + term * d, 1.0 + term / c
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = c if abs(c) > tiny else tiny
            value *= d * c
        if abs(d * c - 1.0) < 1e-15:
            return front * value
    raise ArithmeticError("Incomplete beta did not converge")


def beta_quantile(p, a, b):
    low, high = 0.0, 1.0
    for _ in range(100):
        middle = (low + high) / 2
        low, high = (middle, high) if incomplete_beta(middle, a, b) < p else (low, middle)
    return (low + high) / 2


@lru_cache(maxsize=None)  # pure, and the witness validator asks for the same printed counts again and again
def clopper_pearson(k, n):
    """Two-sided 95% interval for k successes in n trials."""
    if not n:
        return "undefined"
    return [beta_quantile(0.025, k, n - k + 1) if k else 0.0,
            beta_quantile(0.975, k + 1, n - k) if k < n else 1.0]


# Reading snapshots

def read_rows(path):
    """Stream (line number, row) pairs. Each line is decoded on its own so errors can be located."""
    with path.open("rb") as stream:
        lines = (raw.decode("utf-8-sig" if number == 0 else "utf-8") for number, raw in enumerate(stream))
        reader = csv.reader(lines, strict=True)
        try:
            header = next(reader, None)
            if header is None:
                raise SourceError(f"{path.name}: missing header")
            if len(set(header)) != len(header):
                raise SourceError(f"{path.name}: repeated column name")
            absent = [name for name in REQUIRED if name not in header]
            if absent:
                raise SourceError(f"{path.name}: missing column {absent[0]}")
            for values in reader:
                disclosure.checkpoint()
                if not values:
                    continue
                if len(values) != len(header):
                    raise SourceError(f"{path.name}: malformed row at line {reader.line_num}")
                yield reader.line_num, dict(zip(header, values))
        except (UnicodeDecodeError, csv.Error):
            # The original error quotes file bytes, so it is not chained.
            raise SourceError(f"{path.name}: unreadable text after line {reader.line_num}") from None


def file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_digest(path, source):
    """The report entry for a source and its first failure, without parsing anything."""
    entry = {"file": source["file"], "as_of": source["as_of"], "rows": None,
             "sha256": None, "expected_sha256": source["sha256"]}
    try:
        entry["sha256"] = file_digest(path)
    except FileNotFoundError:
        return entry, f"{path.name}: missing file"
    except OSError:
        return entry, f"{path.name}: cannot read file"
    return entry, None if entry["sha256"] == source["sha256"] else f"{path.name}: sha256 mismatch"


def check_content(path, as_of):
    """Row count of a snapshot with a valid schema and one snapshot date."""
    rows = 0
    for line, row in read_rows(path):
        if row["AsOfDate"].strip() != as_of:
            raise SourceError(f"{path.name}: as_of mismatch at line {line}")
        rows += 1
    return rows


def key_digest(row, salt):
    """Keyed digest of the five-part key, held in memory only. None when a part is missing."""
    parts = [row[name].strip() for name in KEY]
    return hmac.digest(salt, json.dumps(parts).encode(), "sha256") if all(parts) else None


def group_label(field, text):
    """The Tier 2 group of a status text. Spellings outside the plan are never guessed."""
    text = text.strip()
    label = SOURCE_LABELS[field].get(text, text)
    return label if label in GROUPS[field] else "other" if text else "missing"


def describe_terms(row, groups, gaps):
    """Tier 2 tallies for one row."""
    state, months = term_state(row["TermInMonths"])
    for field in GROUPS:
        cell = groups[field][group_label(field, row[field])]
        cell["rows"] += 1
        if state != "informative":
            cell[state] += 1
        elif not multiple_of_twelve(months):
            cell["not a multiple of 12"] += 1
    start = parse_day(row["FirstDisbursementDate"])
    for field in EXIT_DATES:
        end = parse_day(row[field])
        if end == "missing":
            continue
        if isinstance(start, str) or isinstance(end, str) or state != "informative":
            gaps[field]["not_computable"] += 1
        else:
            # Any term this long lands in the lowest bin, so clamping it changes no count.
            gaps[field][gap_bin(completed_months(start, end) - min(months, Decimal(10 ** 9)))] += 1


def scan(path, salt, keep):
    """One pass over a snapshot: key counts, numeric quality, term tallies and, if asked, matched values."""
    keys, records, incomplete = Counter(), {}, 0
    numbers = {field: {"missing": 0, "invalid": 0} for field in AMOUNTS}
    groups = {field: {label: Counter() for label in (*known, "missing", "other")}
              for field, known in GROUPS.items()}
    gaps = {field: Counter() for field in EXIT_DATES}
    for _, row in read_rows(path):
        for field in AMOUNTS:
            value = parse_number(row[field])
            if isinstance(value, str):
                numbers[field][value] += 1
        describe_terms(row, groups, gaps)
        key = key_digest(row, salt)
        if key is None:
            incomplete += 1
            continue
        keys[key] += 1
        if keep and keys[key] == 1:
            records[key] = (parse_day(row["FirstDisbursementDate"]), parse_number(row["GrossApproval"]),
                            parse_number(row["InitialInterestRate"]), term_state(row["TermInMonths"]),
                            row["LoanStatus"].strip() == "CHGOFF")
    return dict(keys=keys, records=records, incomplete=incomplete, numbers=numbers, groups=groups, gaps=gaps)


# Matching

def date_exclusion(approved, disbursed, cutoff):
    """Why a row was not at risk at the earlier snapshot, or None."""
    for label, value in (("approval", approved), ("disbursement", disbursed)):
        if isinstance(value, str):
            return f"{label}_date_{value}"
    if disbursed < approved:
        return "disbursed_before_approval"
    return "disbursed_after_snapshot" if disbursed > cutoff else None


def match_exclusion(row, disbursed, key, earlier, later):
    """Why an at-risk row does not qualify, or None."""
    if key is None:
        return "key_incomplete"
    if earlier["keys"][key] > 1:
        return "key_duplicated_earlier"
    if later["keys"][key] > 1:
        return "key_duplicated_later"
    if key not in later["records"]:
        return "unmatched_earlier_only"
    later_disbursed, later_amount = later["records"][key][:2]
    if later_disbursed != disbursed:
        return "disbursement_date_mismatch"
    amount = parse_number(row["GrossApproval"])
    if isinstance(amount, str) or isinstance(later_amount, str):
        return "amount_missing_or_invalid"
    return None if amount == later_amount else "amount_unequal"


def match(path, salt, cutoff, earlier, later):
    """Give every earlier row exactly one outcome and count the term differences."""
    found = Counter()
    exclusions = dict.fromkeys(EXCLUSIONS, 0)
    for _, row in read_rows(path):
        charged_off = row["LoanStatus"].strip() == "CHGOFF"
        approved, disbursed = parse_day(row["ApprovalDate"]), parse_day(row["FirstDisbursementDate"])
        reason = date_exclusion(approved, disbursed, cutoff)
        if reason is None:
            found["at_risk"] += 1
            found["at_risk_charged_off"] += charged_off
            key = key_digest(row, salt)
            reason = match_exclusion(row, disbursed, key, earlier, later)
        if reason:
            exclusions[reason] += 1
            continue
        found["qualifying"] += 1
        found["qualifying_charged_off"] += charged_off
        _, _, later_rate, later_term, later_charged_off = later["records"][key]
        moved = later_charged_off and not charged_off
        found["moved", moved] += 1
        term, rate = term_state(row["TermInMonths"]), parse_number(row["InitialInterestRate"])
        if term == later_term:
            continue
        clean = (term[0] == later_term[0] == "informative"
                 and isinstance(rate, Decimal) and rate == later_rate)
        found["clean" if clean else "ambiguous"] += 1
        found["moved_clean", moved] += clean
    return found, exclusions


def later_summary(earlier, later, total):
    unique = {key for key, count in later["keys"].items() if count == 1}
    matched = sum(key in earlier["keys"] for key in unique)
    return {"total": total, "key_incomplete": later["incomplete"],
            "key_duplicated": sum(count for count in later["keys"].values() if count > 1),
            "matched_to_earlier": matched, "unmatched_later_only": len(unique) - matched}


# Reporting

def share(numerator, denominator):
    """Eight-decimal text, computed without binary floats. None without a denominator."""
    if not denominator:
        return None
    return str((Decimal(numerator) / Decimal(denominator)).quantize(Decimal("0.00000001")))


def proportion(numerator, denominator):
    interval = clopper_pearson(numerator, denominator)
    if interval != "undefined":
        interval = [f"{bound:.8f}" for bound in interval]
    return {"share": share(numerator, denominator), "interval_95": interval}


def exact_counts(found, earlier):
    """Layer 1: the exact totals and protected cells of one comparison. Never altered by disclosure control."""
    totals = {"file_rows": sum(cell["rows"] for cell in earlier["groups"]["LoanStatus"].values()),
              "at_risk": found["at_risk"], "qualifying": found["qualifying"],
              "clean": found["clean"], "ambiguous": found["ambiguous"]}
    cells = {}
    for field, groups in earlier["groups"].items():
        for label, cell in groups.items():
            table = f"term_shares.{field}"
            for column in ("rows", *TERM_CATEGORIES):
                cells[table, label, column] = cell[column]
            cells[table, label, "multiple of 12"] = cell["rows"] - sum(cell[column] for column in TERM_CATEGORIES)
    for field, counts in earlier["gaps"].items():
        for label in disclosure.EXIT_BINS:
            cells[f"exit_gap.{field}", label, None] = counts[label]
    for side, moved in zip(disclosure.SIDES, (True, False)):
        cells[disclosure.CONTRAST, side, "qualifying"] = found["moved", moved]
        cells[disclosure.CONTRAST, side, "clean"] = found["moved_clean", moved]
    cells[disclosure.DENOMINATOR] = found["at_risk_charged_off"]
    cells[disclosure.NUMERATOR] = found["qualifying_charged_off"]
    return totals, cells


def published_rules(plan):
    """What the report says about its own suppression, its limits and what it does not protect."""
    control = plan["privacy"]["disclosure_control"]
    kept = ("labels", "protected_blocks", "mandatory_exact_exceptions", "published_totals", "guarantee_scope",
            "not_claimed")
    return {
        "coverage_minimum": str(plan["coverage"]["minimum"]),
        "disclosure_control": {
            **{name: control[name] for name in kept},
            "withheld_positive_counts_below": disclosure.MINIMUM,
            "proves": control["witnesses"]["proves"],
            "does_not_prove": control["witnesses"]["does_not_prove"],
            "search_limits": {"candidates_per_count": disclosure.SEARCH_BUDGET,
                              "candidate": control["search_outcomes"]["budget"]["candidate"],
                              "budget_scope": control["search_outcomes"]["budget"]["scope"]},
            "omitted_breakdowns": "The reason says why a breakdown was removed, or that a search for it was "
                                  "incomplete. Its counts are checked against "
                                  "the finished report. Where one has no second table, the breakdown is listed "
                                  "under unprotected and no claim is made for it."}}


def classify(found, minimum):
    """The locked precedence, applied after the source checks."""
    if not found["qualifying"]:
        return "not_determinable", "no_qualifying_rows"
    if found["clean"]:
        return "evidence_of_post_origination_change", "clean_change"
    if found["ambiguous"]:
        return "not_determinable", "ambiguous_change"
    for suffix in ("", "_charged_off"):
        if found["qualifying" + suffix] < minimum * found["at_risk" + suffix]:
            return "not_determinable", "coverage_below_minimum"
    return "no_change_observed_in_available_window", "no_change"


def failure_text(error):
    """A file name and reason. System errors carry the full path, so only its last part is kept."""
    return str(error) if isinstance(error, ValueError) else f"{Path(error.filename or 'input').name}: cannot read file"


def _compare(comparison, data_dir, plan, checked=None):
    """Aggregates for one pair of snapshots. Internal: only run() proves that the plan is approved."""
    sources = [comparison[side] for side in ("earlier", "later")]
    paths = [Path(data_dir) / source["file"] for source in sources]
    checked = checked or [check_digest(path, source) for path, source in zip(paths, sources)]
    entries = [entry for entry, _ in checked]
    failures = [failure for _, failure in checked]
    analysis = None
    for index, (path, entry) in enumerate(zip(paths, entries)):
        if not failures[index]:
            try:
                entry["rows"] = check_content(path, entry["as_of"])
            except (SourceError, OSError) as error:
                failures[index] = failure_text(error)
    if not any(failures):
        try:
            analysis = analyse(paths, entries, plan)
        except (SourceError, OSError) as error:
            failures.append(failure_text(error))
    report = {"id": comparison["id"], "earlier": entries[0], "later": entries[1],
              "failed_checks": [failure for failure in failures if failure]}
    return dict(report, **(analysis or {"classification": "not_determinable", "reason": "input_check_failed"}))


def attempt(comparison, data_dir, plan, checked, seconds):
    """One comparison within a time limit: its report and, after an unexpected error, where that happened.

    Whatever goes wrong here stays here. A withheld comparison has no class: it says nothing about the data.
    """
    failed, location = [], None
    try:
        with disclosure.time_limit(seconds):
            report = dict(_compare(comparison, data_dir, plan, checked),
                          publication_status="published", publication_reason=None)
            if not report["failed_checks"]:
                check_sources(report, comparison)
            disclosure.checkpoint()
        return report, None
    except disclosure.TimeLimitReached:
        reason = "time_limit_reached"
    except disclosure.PublicationError as error:
        reason, failed = "publication_check_failed", [failure_text(error)]
    except Exception as error:  # its message could quote data, so only its type and place are kept
        reason, frame = "internal_error", traceback.extract_tb(error.__traceback__)[-1]
        location = f"{type(error).__name__} at {Path(frame.filename).name}:{frame.lineno}"
    sources = {side: {**comparison[side], "expected_sha256": comparison[side]["sha256"], "rows": None}
               for side in ("earlier", "later")}
    return {"id": comparison["id"], **sources, "failed_checks": failed, "classification": None, "reason": None,
            "publication_status": "withheld", "publication_reason": reason}, location


def check_sources(report, comparison):
    """Read the serialized source entries back and hold them against the plan and the analysis."""
    printed = json.loads(serialize(report))
    expected = {side: {**comparison[side], "expected_sha256": comparison[side]["sha256"],
                       "rows": printed[f"{side}_rows"]["total"]} for side in ("earlier", "later")}
    if printed["id"] != comparison["id"] or any(printed[side] != entry for side, entry in expected.items()):
        raise disclosure.PublicationError("a published source entry differs from the plan or the analysis")


def analyse(paths, entries, plan):
    """Match two verified snapshots and describe the outcome."""
    before, after = entries
    salt = secrets.token_bytes(32)
    earlier, later = scan(paths[0], salt, keep=False), scan(paths[1], salt, keep=True)
    found, exclusions = match(paths[0], salt, date.fromisoformat(before["as_of"]), earlier, later)
    for path, entry in zip(paths, entries):
        if file_digest(path) != entry["sha256"]:
            raise SourceError(f"{path.name}: changed during the audit")
    minimum = Fraction(str(plan["coverage"]["minimum"]))
    label, reason = classify(found, minimum)  # exact counts; disclosure control cannot change it
    # Layer 2 decides what to withhold, layer 3 renders what may be published.
    report = disclosure.model(*exact_counts(found, earlier),
                              disclosure.Rules(minimum, classify, share, proportion))
    fixed = dict(
        classification=label, reason=reason, at_risk=found["at_risk"], rules=published_rules(plan),
        earlier_rows={"total": before["rows"], "qualifying": found["qualifying"], "exclusions": exclusions},
        later_rows=later_summary(earlier, later, after["rows"]),
        changes={"clean": {"count": found["clean"], "denominator": found["qualifying"],
                           **proportion(found["clean"], found["qualifying"])},
                 "ambiguous": found["ambiguous"],
                 "ambiguous_share": share(found["ambiguous"], found["qualifying"])},
        numeric_values={"earlier": earlier["numbers"], "later": later["numbers"]})
    overall = {"numerator": found["qualifying"], "denominator": found["at_risk"],
               "share": share(found["qualifying"], found["at_risk"])}

    def section(view, unprotected=()):
        return dict(fixed, contrast=view["contrast"],
                    disclosure_control={"unprotected": dict(unprotected)},
                    coverage={"overall": overall, "charged_off": view["charged_off"]},
                    tier_2={"earlier": disclosure.tier_2(view)})

    # A copy, so that nothing done while rendering can change what the text is held against.
    report = report._replace(fixed=json.loads(serialize(dict(fixed, coverage={"overall": overall}))))
    decisions = disclosure.decide(report, lambda view: serialize(section(view)))
    final = section(disclosure.publish(report, report.cells, decisions.withheld, decisions.omitted),
                    decisions.unprotected)
    # The text that is returned, with its final statuses, must still read as what was checked.
    disclosure.verify_publication(serialize(final), report, decisions)
    return final


# Running the locked plan

def load_plan(path=None):
    """The plan and its digest, refused unless the bytes match the digest file beside them."""
    path = Path(path or PLAN_PATH)
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != path.with_suffix(".sha256").read_text(encoding="ascii").strip():
        raise ValueError("Audit plan sha256 mismatch")
    if digest != LOCK:
        raise ValueError("Audit plan is not the approved plan")
    return json.loads(raw), digest


def pinned_sources(plan, sources_path):
    """Fill digests the plan leaves open from the supplementary file. Never replace a pinned one."""
    supplement = json.loads(Path(sources_path).read_bytes()) if sources_path else {}
    sources = [comparison[side] for comparison in plan["comparisons"] for side in ("earlier", "later")]
    open_names = {source["file"] for source in sources if source["sha256"] is None}
    for name, digest in supplement.items():
        if name not in open_names:
            raise ValueError(f"{name} is not an unpinned source")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"{name}: expected 64 lowercase hex characters")
    for source in sources:
        source["sha256"] = source["sha256"] or supplement.get(source["file"])
        if not source["sha256"]:
            raise ValueError(f"no pinned sha256 for {source['file']}")


def check_digests(comparison, data_dir):
    return [check_digest(Path(data_dir) / comparison[side]["file"], comparison[side]) for side in ("earlier", "later")]


def analysis_parameters():
    """The fixed limits and thresholds an attempt record names beside its time limit."""
    return {"candidates_per_count": disclosure.SEARCH_BUDGET, "first_moves": disclosure.FIRST_MOVES,
            "spread_moves": disclosure.SPREAD_MOVES, "withheld_below": disclosure.MINIMUM}


def run(data_dir, plan_path=None, sources_path=None, seconds=600):
    """Every comparison in the plan, each reported on its own, without attempt records.

    Nothing is read until every digest is pinned, and nothing is parsed until every file is hashed.
    """
    plan, digest = load_plan(plan_path)
    pinned_sources(plan, sources_path)
    checked = [check_digests(comparison, data_dir) for comparison in plan["comparisons"]]
    return {"schema_version": 1, "study": plan["study"], "plan_sha256": digest,
            "comparisons": [attempt(comparison, data_dir, plan, pair, seconds)[0]
                            for comparison, pair in zip(plan["comparisons"], checked)]}


def serialize(report):
    """Canonical UTF-8 bytes with LF endings."""
    return (json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True, help="Folder holding the four snapshot files")
    parser.add_argument("--attempts", type=Path, required=True, help="Existing folder for the attempt records")
    parser.add_argument("--retry", metavar="ID", help="Repeat one withheld comparison, as far as the plan allows")
    parser.add_argument("--sources", type=Path, help="Committed JSON of digests the plan leaves open")
    args = parser.parse_args(argv)
    import sba_term_attempts as attempts  # it builds on this module
    try:
        report = attempts.execute(args.data_dir, args.attempts, PLAN_PATH, args.sources, args.retry)
    except FileNotFoundError as error:
        raise SystemExit(f"Audit stopped: missing file {Path(error.filename).name}") from None
    except OSError as error:
        raise SystemExit(f"Audit stopped: cannot read {Path(error.filename or 'input').name}") from None
    except ValueError as error:
        raise SystemExit(f"Audit stopped: {error}") from None
    # Bytes, so that a Windows console cannot turn LF into CRLF.
    sys.stdout.buffer.write(serialize(report))


if __name__ == "__main__":
    main()
