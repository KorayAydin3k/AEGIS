"""The SBA term assessment: counts on synthetic snapshots, and the full check of the sidecar on invented counts."""
import csv
import hashlib
import json
import os
import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "benchmarks"))
import sba_term_filter_effect as effect  # noqa: E402

FIELDS = ["ApprovalDate", "FirstDisbursementDate", "ChargeOffDate", "AsOfDate", "LoanStatus", "GrossApproval", "TermInMonths"]
SEPTEMBER = "2026-09-30"


def loan(disbursed="2022-05-10", term="120", **changes):
    return dict(ApprovalDate="2016-01-04", FirstDisbursementDate=disbursed, ChargeOffDate="", AsOfDate=SEPTEMBER,
                LoanStatus="EXEMPT", GrossApproval="50000", TermInMonths=term) | changes


def write(path, rows):
    header = [*effect.audit.REQUIRED, "NaicsCode", "ProcessingMethod", "ProjectState"]
    with path.open("w", encoding="utf-8", newline="") as stream:
        out = csv.DictWriter(stream, header, restval="x")
        out.writeheader()
        out.writerows(rows)
    return path


def tally(tmp_path, *rows, as_of=SEPTEMBER):
    return effect.tally(write(tmp_path / "s.csv", [r | {"AsOfDate": as_of} for r in rows]), as_of)


# Labels

@pytest.mark.parametrize("count,label", [(0, "<10"), (9, "<10"), (10, ">=10"), (10**6, ">=10")])
def test_only_two_count_bands_exist(count, label):
    assert effect.count_band(count) == label


@pytest.mark.parametrize("most,loans,label", [(9, 10_000, "<0.1%"), (9, 8_000, "<1%"), (688, 436_404, "<1%"), (600, 10_000, None),
                                              (None, 10_000, None)])
def test_a_rate_label_is_the_upper_limit_that_published_values_imply(most, loans, label):
    assert effect.rate_label(most, loans) == label


# Counting rules, each against prepare() in aegis_sba_batch.py

def test_only_a_positive_term_is_kept(tmp_path):
    found = tally(tmp_path, *[loan(term=t) for t in ("1", "0", "", "-12")])["test-2022"]
    assert (found["kept"], found["excluded"]) == (1, 3)


@pytest.mark.parametrize("changes", [
    {"FirstDisbursementDate": ""}, {"ApprovalDate": ""}, {"ApprovalDate": "2022-05-11"}, {"GrossApproval": "0"}, {"GrossApproval": ""},
    {"ChargeOffDate": "2022-05-09"}, {"ChargeOffDate": "2026-10-01"}, {"LoanStatus": "CHGOFF"}])
def test_other_exclusions_are_not_blamed_on_the_filter(tmp_path, changes):
    found = tally(tmp_path, loan(term="0") | changes)
    assert not any(sum(counts.values()) for counts in found.values())


def test_the_outcome_window_must_have_closed_by_the_snapshot_date(tmp_path):
    rows = [loan("2023-06-30"), loan("2023-07-01")]
    assert tally(tmp_path, *rows, as_of="2026-06-30")["test-2023-jan-sep"]["kept"] == 1


@pytest.mark.parametrize("disbursed,cohorts", [
    ("2018-12-31", {"training-closed-before-2022"}), ("2019-01-01", {"calibration-2019"}), ("2019-12-31", {"calibration-2019"}),
    ("2020-01-01", set()), ("2021-12-31", set()), ("2022-01-01", {"test-2022"}), ("2022-12-31", {"test-2022"}),
    ("2023-01-01", {"test-2023-jan-jun", "test-2023-jan-sep"}), ("2023-07-01", {"test-2023-jan-sep"})])
def test_cohort_boundaries(tmp_path, disbursed, cohorts):
    found = tally(tmp_path, loan(disbursed))
    assert {name for name, counts in found.items() if counts["kept"]} == cohorts


def test_a_charge_off_counts_through_the_last_day_of_the_window(tmp_path):
    rows = [loan(ChargeOffDate=day, LoanStatus="CHGOFF") for day in ("2025-05-10", "2025-05-11")]
    assert tally(tmp_path, *rows)["test-2022"]["kept_events"] == 1


def test_a_window_from_a_leap_day_ends_on_28_february(tmp_path):
    rows = [loan("2016-02-29", ChargeOffDate=day) for day in ("2019-02-28", "2019-03-01")]
    assert tally(tmp_path, *rows)["training-closed-before-2022"]["kept_events"] == 1


@pytest.mark.parametrize("field,text", [("TermInMonths", "SECRET"), ("GrossApproval", "SECRET"), ("ChargeOffDate", "SECRET")])
def test_unreadable_values_stop_the_count_without_being_quoted(tmp_path, field, text):
    with pytest.raises(ValueError, match=field) as caught:
        tally(tmp_path, loan(**{field: text}))
    assert "SECRET" not in str(caught.value)


# A second implementation: every rule in SQL, no code shared with the script

def reference(path):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE loans(a, d, e, s, st, amount REAL, term REAL)")
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader)
        at = [header.index(name) for name in FIELDS]
        db.executemany("INSERT INTO loans VALUES(?,?,?,?,?,?,?)", ([row[i].strip() or None for i in at] for row in reader))
    db.execute("""CREATE TABLE ripe AS SELECT d, w, coalesce(term, 0) > 0 AS ok, coalesce(e <= w, 0) AS event FROM (
        SELECT *, CASE substr(d, 6) WHEN '02-29' THEN (substr(d, 1, 4) + 3) || '-02-28' ELSE date(d, '+36 months') END AS w
        FROM loans WHERE d IS NOT NULL)
        WHERE a <= d AND amount > 0 AND w <= s AND (e IS NULL OR e BETWEEN d AND s) AND NOT (e IS NULL AND st IS 'CHGOFF')""")
    where = {"training-closed-before-2022": "w < '2022-01-01'", "calibration-2019": "d LIKE '2019%' AND w < '2023-01-01'",
             "test-2022": "d LIKE '2022%'", "test-2023-jan-jun": "d >= '2023-01-01' AND d < '2023-07-01'",
             "test-2023-jan-sep": "d >= '2023-01-01' AND d < '2023-10-01'"}
    names = ("kept", "excluded", "kept_events", "excluded_events")
    return {cohort: dict(zip(names, db.execute(
        "SELECT total(ok), total(NOT ok), total(ok AND event), total(NOT ok AND event) FROM ripe WHERE " + rule).fetchone()))
        for cohort, rule in where.items()}


def plain(found):
    return {cohort: {name: counts[name] for name in ("kept", "excluded", "kept_events", "excluded_events")}
            for cohort, counts in found.items()}


def random_loans(seed, as_of=SEPTEMBER):
    rng, rows = random.Random(seed), []
    edges = [date(2016, 2, 29), date(2018, 12, 31), date(2019, 1, 1), date(2019, 12, 31), date(2022, 1, 1), date(2022, 12, 31),
             date(2023, 1, 1), date(2023, 6, 30), date(2023, 7, 1), date(2023, 9, 30), date(2023, 10, 1)]
    for _ in range(3000):
        day = rng.choice(edges) + timedelta(rng.choice([0, 0, 1, -1, rng.randrange(-900, 900)]))
        off = day + timedelta(rng.choice([-1, 0, 1094, 1095, 1096, rng.randrange(2500)]))
        rows.append(loan(rng.choice([str(day)] * 9 + [""]), rng.choice(["120", "84", "1", "0", "", "-1"]), AsOfDate=as_of,
                         ApprovalDate=str(day - timedelta(rng.choice([-1, 0, 30]))), ChargeOffDate=rng.choice(["", str(off)]),
                         LoanStatus=rng.choice(["CHGOFF", "P I F", "EXEMPT", ""]), GrossApproval=rng.choice(["5000", "0.5", "0", ""])))
    return rows


@pytest.mark.parametrize("seed", range(5))
def test_both_implementations_agree_on_random_loans(tmp_path, seed):
    path = write(tmp_path / "s.csv", random_loans(seed))
    found, expected = plain(effect.tally(path, SEPTEMBER)), reference(path)
    assert found == expected
    assert all(counts["kept"] and counts["excluded"] and counts["excluded_events"] for counts in found.values())


# What may be published

OLD, JUNE, NEW = "fy2010-2019-2026-09-30", "fy2020-present-2026-06-30", "fy2020-present-2026-09-30"


def counted(kept=20_000, excluded=3, kept_events=400, excluded_events=2):
    return dict(kept=kept, excluded=excluded, kept_events=kept_events, excluded_events=excluded_events)


PUBLISHED = {
    "cohorts": {"training-closed-before-2022": (20_000, None), "calibration-2019": (40_000, 800),
                "test-2022": (40_000, 800), "test-2023-jan-sep": (40_000, 800)},
    "exclusion_limit": 100, "capture_lead": 27, "log_loss_rise": 0.0005, "log_odds_offset": -0.03}


def tallies(training=50, **changes):
    """20,000 loans with a term in every cohort of each snapshot. Only the old file reaches the training cohort."""
    found = {snapshot: {cohort: counted(**changes) for cohort in effect.COHORTS} for snapshot in (OLD, JUNE, NEW)}
    found[OLD]["training-closed-before-2022"] = counted(excluded=training)
    for snapshot in (JUNE, NEW):
        found[snapshot]["training-closed-before-2022"] = counted(0, 0, 0, 0)
    return found


def test_output_is_the_same_for_every_count_a_band_allows():
    """No label, and no missing label, may tell a reader more than the bands and the published totals do."""
    small = {json.dumps(effect.measure(tallies(excluded=k, excluded_events=e), PUBLISHED)) for k in range(10) for e in range(k + 1)}
    large = {json.dumps(effect.measure(tallies(training=k), PUBLISHED)) for k in range(10, 101)}
    assert len(small) == len(large) == 1


def test_mixed_small_counts_give_the_same_output():
    rng, texts = random.Random(3), set()
    for _ in range(300):
        found = tallies()
        for snapshot in found:
            for name in set(effect.COHORTS) - {"training-closed-before-2022"}:
                k = rng.randrange(10)
                found[snapshot][name] = counted(excluded=k, excluded_events=rng.randrange(k + 1))
        texts.add(json.dumps(effect.measure(found, PUBLISHED)))
    assert len(texts) == 1


def test_no_exact_count_is_published():
    text = json.dumps(effect.measure(tallies(training=97, excluded=7331, excluded_events=4177), PUBLISHED))
    assert not any(number in text for number in ("7331", "4177", "97"))


def test_a_file_with_few_loans_reports_no_rate():
    data = tallies()
    data[OLD]["test-2022"] = counted(kept=9_999, kept_events=1)
    published = PUBLISHED | {"cohorts": PUBLISHED["cohorts"] | {"test-2022": (29_999, 401)}}
    cohort = effect.measure(data, published)["cohorts"]["test-2022"]
    old, june, new = cohort["excluded_only_by_filter"]
    assert (old["positive_term_loans"], old["filter_exclusion_rate"]) == ("<10000", None)
    assert (new["positive_term_loans"], new["filter_exclusion_rate"]) == (">=10000", "<0.1%")
    assert cohort["filter_exclusion_rate"] == "<0.1%"  # 18 of 30,017 at most


def test_the_change_between_snapshots_needs_two_reported_rates():
    name = "june_to_september_filter_exclusion_rate_change"
    assert effect.measure(tallies(), PUBLISHED)["cohorts"]["test-2022"][name] == "<0.1 pp"
    data = tallies()
    data[JUNE]["test-2022"] = counted(kept=9_999)
    assert effect.measure(data, PUBLISHED)["cohorts"]["test-2022"][name] is None


@pytest.mark.parametrize("changes", [{"kept": 20_001}, {"kept_events": 401}])
def test_counts_that_miss_the_published_ones_stop_the_run_without_numbers(changes):
    data = tallies()
    data[NEW]["test-2022"] = counted(**changes)
    with pytest.raises(ValueError, match="test-2022") as caught:
        effect.measure(data, PUBLISHED)
    assert not any(str(number) in str(caught.value) for number in (20_001, 401, 40_001, 801))


@pytest.mark.parametrize("snapshot,row", [(OLD, counted(excluded=101)), (NEW, counted(0, 1, 0, 0))])
def test_training_exclusions_beyond_the_published_total_stop_the_run(snapshot, row):
    data = tallies()
    data[snapshot]["training-closed-before-2022"] = row
    with pytest.raises(ValueError, match="training-closed-before-2022"):
        effect.measure(data, PUBLISHED)


# How much restored loans could matter

def lead(loans, first, second):
    slots = (len(loans) + 9) // 10
    caught = [sum(event for event, *_ in sorted(loans, key=lambda x: -x[at])[:slots]) for at in (first, second)]
    return caught[1] - caught[0]


def test_restored_loans_never_lower_the_lead_below_its_floor():
    rng, tight = random.Random(7), 0
    for _ in range(4000):
        loans = [(rng.random() < 0.4, rng.random(), rng.random()) for _ in range(rng.randrange(20, 60))]
        extra = [(rng.random() < 0.5, rng.random() * 2, rng.random() * 2) for _ in range(rng.randrange(1, 12))]
        floor = effect.lead_floor(lead(loans, 1, 2), len(loans), len(extra))
        after = lead(loans + extra, 1, 2)
        assert after >= floor
        tight += after == floor
    assert tight  # the floor is reached, so it is not needlessly loose


def test_nothing_is_claimed_about_robustness_without_an_upper_limit():
    found = effect.measure(tallies(excluded=10), PUBLISHED)["robustness"]
    assert found == {"restored_test_loans_at_most": {"test-2022": None, "test-2023-jan-sep": None},
                     "capture_lead_2022_keeps_its_sign": False, "log_loss_rise_2023_keeps_its_sign": False}


@pytest.mark.parametrize("rise,holds", [(0.000013, False), (0.000014, True)])
def test_the_log_loss_rise_must_exceed_what_eighteen_loans_can_undo(rise, holds):
    """18 * 0.03 / 40,000 = 0.0000135"""
    assert effect.measure(tallies(), PUBLISHED | {"log_loss_rise": rise})["robustness"]["log_loss_rise_2023_keeps_its_sign"] is holds


@pytest.mark.parametrize("published_lead,holds", [(20, False), (21, True)])
def test_the_lead_survives_only_above_eighteen_loans_and_two_slots(published_lead, holds):
    """Two files with at most 9 loans each. 40,018 loans need two review slots more than 40,000."""
    found = effect.measure(tallies(), PUBLISHED | {"capture_lead": published_lead})["robustness"]
    assert found["restored_test_loans_at_most"] == {"test-2022": 18, "test-2023-jan-sep": 18}
    assert found["capture_lead_2022_keeps_its_sign"] is holds


def run(capfd, *arguments):
    code = 0
    try:
        effect.main([str(a) for a in arguments])
    except SystemExit as stop:
        code = stop.code or 0
        print(stop.code if isinstance(stop.code, str) else "", file=sys.stderr)
    out, err = capfd.readouterr()
    return code, out, err


# The whole check, on the committed repository files and invented counts

P1_JUNE = "fy2010-2019-2026-06-30"
SIDECAR = ROOT / "reports/sba-term-assessment.json"
FILES = {P1_JUNE: "FOIA_7a_FY2010_FY2019_asof_260630.csv", OLD: "FOIA_7a_FY2010_FY2019_asof_260930.csv",
         JUNE: "FOIA_7a_FY2020_Present_asof_260630.csv", NEW: "FOIA_7a_FY2020_Present_asof_260930.csv"}


def invented():
    """Counts that fit the published totals and bands. The splits and the numbers 5 and 250 are made up, not measured."""
    def split(loans, events, old, new, june=20_000):
        return {OLD: counted(old, 5, events if old > new else 0, 0), JUNE: counted(june, 5, 0, 0),
                NEW: counted(new, 5, events if new > old else 0, 0)}
    cohorts = {"training-closed-before-2022": {OLD: counted(436404, 250, 7000, 20), JUNE: counted(0, 0, 0, 0), NEW: counted(0, 0, 0, 0)},
               "calibration-2019": split(46512, 751, 46412, 100, 100), "test-2022": split(45285, 992, 100, 45185),
               "test-2023-jan-jun": split(20_100, 0, 100, 20_000), "test-2023-jan-sep": split(36655, 1125, 100, 36555)}
    return {FILES[snapshot]: {name: rows[snapshot] for name, rows in cohorts.items()} for snapshot in (OLD, JUNE, NEW)}


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """A data folder with four stand-ins. A stand-in has the pinned digest until its bytes change."""
    pinned = json.loads((ROOT / "benchmarks/sba_term_availability_sources.json").read_bytes()) | {
        source["file"]: source["sha256"] for pair in json.loads((ROOT / "benchmarks/sba_term_availability_plan.json").read_bytes())["comparisons"]
        for source in (pair["earlier"], pair["later"]) if source["sha256"]}
    for name in FILES.values():
        (tmp_path / name).write_text("genuine")
    digest, counts = effect.audit.file_digest, invented()
    monkeypatch.setattr(effect.audit, "file_digest", lambda path: pinned[path.name] if (
        path.name in pinned and path.read_bytes() == b"genuine") else digest(path))
    monkeypatch.setattr(effect, "tally", lambda path, as_of: counts[path.name])
    if hasattr(effect, "committed") and effect.attempts.git(ROOT, "cat-file", "-e", effect.BASE + "^{commit}") is None:
        monkeypatch.setattr(effect, "committed", lambda path: (ROOT / path).read_bytes())  # a shallow clone, as in CI
    return tmp_path


def test_four_correct_files_and_the_sidecar_pass(repository, capfd):
    before = SIDECAR.read_bytes(), SIDECAR.stat().st_mtime_ns
    first, second = (run(capfd, "--data-dir", repository, "--check", SIDECAR) for _ in range(2))
    assert first[0] == 0 and first == second
    assert (SIDECAR.read_bytes(), SIDECAR.stat().st_mtime_ns) == before


@pytest.mark.parametrize("snapshot", FILES)
def test_a_missing_source_file_fails(repository, capfd, snapshot):
    (repository / FILES[snapshot]).unlink()
    code, out, err = run(capfd, "--data-dir", repository, "--check", SIDECAR)
    assert code and not out and FILES[snapshot] in err


@pytest.mark.parametrize("snapshot", FILES)
def test_a_modified_source_file_fails(repository, capfd, snapshot):
    (repository / FILES[snapshot]).write_text("genuine ")
    code, out, err = run(capfd, "--data-dir", repository, "--check", SIDECAR)
    assert code and not out and f"{FILES[snapshot]}: sha256 mismatch" in err


def corruptions(node, path=()):
    """Every value changed, every field and list item removed, and a field or item added everywhere."""
    if isinstance(node, (dict, list)):
        for key in list(node) if isinstance(node, dict) else range(len(node)):
            yield "remove", (*path, key)
            yield from corruptions(node[key], (*path, key))
        yield "add", path
    else:
        yield "change", path


def corrupt(raw, kind, path):
    document = json.loads(raw)
    parent = document
    for key in path[:-1]:
        parent = parent[key]
    if kind == "remove":
        del parent[path[-1]]
    elif kind == "add":
        node = parent[path[-1]] if path else document
        node.append("LEAK 7331") if isinstance(node, list) else node.update({"LEAK 7331": 7331})
    else:
        old = parent[path[-1]]
        parent[path[-1]] = not old if isinstance(old, bool) else old + 1 if isinstance(old, int) else f"{old or ''}LEAK 7331"
    return document


def test_every_single_corruption_of_the_sidecar_fails(repository, capfd, monkeypatch):
    rebuilt, raw = effect.assess(repository), SIDECAR.read_bytes()
    monkeypatch.setattr(effect, "assess", lambda folder: rebuilt)
    target, accepted, total = repository / "sidecar.json", [], 0
    for kind, path in corruptions(json.loads(raw)):
        target.write_bytes((json.dumps(corrupt(raw, kind, path), indent=2, ensure_ascii=False) + "\n").encode())
        code, out, err = run(capfd, "--data-dir", repository, "--check", target)
        assert "7331" not in out + err
        total += 1
        if not code:
            accepted.append(f"{kind} /{'/'.join(map(str, path))}")
    assert total > 1000
    assert not accepted, f"{len(accepted)} of {total} accepted, for example {accepted[:3]}"


NAMED = {
    "P1 June digest": f"provenance/source_snapshots/{P1_JUNE}/sha256", "P1 September digest": f"provenance/source_snapshots/{OLD}/sha256",
    "P2 June digest": f"provenance/source_snapshots/{JUNE}/sha256", "P2 September digest": f"provenance/source_snapshots/{NEW}/sha256",
    "manifest digest": "provenance/source_pins/sha256", "protocol digest": "provenance/protocol/sha256", "plan digest": "provenance/plan/sha256",
    "script version": "sample_selection_dependencies/measurements/script_version",
    "script digest": "sample_selection_dependencies/evidence/code/0/sha256",
    "historical report digest": "provenance/historical_reports/0/sha256", "historical report path": "provenance/historical_reports/8/path",
    "model code digest": "provenance/model_code/0/sha256", "audit code commit": "provenance/audit_code_commit",
    "P1 attempt": "audit_finding/comparisons/0/attempt_id", "P2 attempt": "audit_finding/comparisons/1/attempt_id",
    "record digest": "audit_finding/comparisons/1/end_record/sha256", "model identity": "direct_feature_dependencies/0/model_key",
    "input status": "sample_selection_dependencies/models/0/model_input_status",
    "mutability": "audit_finding/post_origination_mutability", "availability": "audit_finding/point_in_time_availability",
    "leakage status": "direct_feature_dependencies/3/leakage_status", "reassessment status": "pending_quantification/0/reassessment_status",
    "parent report": "derived_results/0/parent_report_id",
    "count band": "sample_selection_dependencies/measurements/cohorts/test-2022/excluded_only_by_filter/1/excluded_loans",
    "denominator": "sample_selection_dependencies/measurements/definitions/filter_exclusion_rate/denominator",
    "decomposition": "claim_corrections/0/decomposition/already_present_without_term"}


@pytest.mark.parametrize("field", NAMED)
def test_a_corrupted_field_is_named_without_its_value(repository, capfd, field):
    raw, pointer = SIDECAR.read_bytes(), NAMED[field]
    document = corrupt(raw, "change", tuple(int(key) if key.isdigit() else key for key in pointer.split("/")))
    target = repository / "sidecar.json"
    target.write_bytes((json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode())
    code, out, err = run(capfd, "--data-dir", repository, "--check", target)
    assert code and not out
    assert err.strip() == f"Assessment stopped: the sidecar differs at /{pointer}"


def test_the_command_prints_the_measurements(repository, capfd):
    code, out, err = run(capfd, "--data-dir", repository)
    assert code == 0 and not err.strip()
    assert json.loads(out) == SELECTION["measurements"]


@pytest.mark.parametrize("status,accepted", [("draft_for_review", True), ("final", True), ("approved", False)])
def test_the_status_is_reported_and_never_changed(repository, capfd, status, accepted):
    target = repository / "sidecar.json"
    raw = (json.dumps(REPORT | {"document_status": status}, indent=2, ensure_ascii=False) + "\n").encode()
    target.write_bytes(raw)
    code, out, err = run(capfd, "--data-dir", repository, "--check", target)
    assert (not code) == accepted == (status in out) and status not in err
    assert target.read_bytes() == raw


@pytest.mark.parametrize("old,new", [(b"\n", b"\r\n"), (b'  "schema_version"', b'  "schema_version": 9,\n  "schema_version"'), (b"{", b"[")])
def test_a_sidecar_with_other_bytes_for_the_same_data_fails(repository, capfd, old, new):
    target = repository / "sidecar.json"
    target.write_bytes(SIDECAR.read_bytes().replace(old, new, 1))
    code, out, _ = run(capfd, "--data-dir", repository, "--check", target)
    assert code and not out


def test_expected_values_never_come_from_the_sidecar(repository, monkeypatch):
    read = Path.read_bytes

    def guarded(path):
        assert path.name != SIDECAR.name
        return read(path)
    monkeypatch.setattr(Path, "read_bytes", guarded)
    assert effect.assess(repository)["assessment_id"] == "sba-term-assessment"


@pytest.mark.parametrize("path", ["reports/sba7a-36m.json", "benchmarks/sba_challengers.py", "docs/sba-term-availability.md",
                                  "benchmarks/sba_term_attempt_records/P1-1.end.json"])
def test_an_edited_repository_file_fails_even_if_the_sidecar_follows(repository, capfd, monkeypatch, path):
    """The committed bytes decide, so editing a file and its digest in the sidecar together does not help."""
    committed = effect.committed
    monkeypatch.setattr(effect, "committed", lambda name: committed(name) + (b" " if name == path else b""))
    code, out, err = run(capfd, "--data-dir", repository, "--check", SIDECAR)
    assert code and not out and path in err


def test_an_unexpected_error_names_its_type_only(repository, capfd, monkeypatch):
    def broken(path, as_of):
        raise RuntimeError("BORROWER 7331")
    monkeypatch.setattr(effect, "tally", broken)
    code, out, err = run(capfd, "--data-dir", repository)
    assert code and "RuntimeError" in err and "BORROWER" not in out + err


# Statements of the sidecar, each against a value read by hand

REPORT = json.loads(SIDECAR.read_bytes())
SELECTION = REPORT["sample_selection_dependencies"]


def test_models_have_the_reviewed_status():
    direct, measured, pending = REPORT["direct_feature_dependencies"], SELECTION["models"], REPORT["pending_quantification"]
    assert {(m["id"], m["model_input_status"], m["leakage_status"], m["reassessment_status"]) for m in direct} == {
        (name, "direct_model_input", "potential_not_proven", "required")
        for name in ("sba7a-36m/origination", "sba-challengers/logistic", "sba-challengers/spline_logistic", "sba-challengers/hist_boost")}
    assert {(m["id"], m["model_input_status"], m["reassessment_status"]) for m in measured} == {
        (name, "not_a_model_input", "not_required") for name in (
            "sba-holdout-2022/logistic_without_term", "sba-holdout-2022/hist_boost_without_term", "sba-calibration-2023/hist_boost_without_term")}
    assert {(m["id"], m["model_input_status"], m["reassessment_status"]) for m in pending} == {
        (name, "not_a_model_input", "pending_quantification") for name in (
            "sba7a-36m/amount_only", "sba-challengers/logistic_without_term", "sba-challengers/hist_boost_without_term")}


def test_inputs_are_the_published_counts(repository):
    pins, published = effect.sources()[0], effect.published_counts()
    assert {snapshot: pin["file"] for snapshot, pin in pins.items()} == FILES
    assert published["cohorts"] == {"training-closed-before-2022": (436404, None), "calibration-2019": (46512, 751),
                                    "test-2022": (45285, 992), "test-2023-jan-sep": (36655, 1125)}
    assert (published["capture_lead"], published["exclusion_limit"]) == (27, 688)


def test_challenger_cohorts_lie_inside_the_counted_ones():
    """Every day on which a challenger loan can be disbursed falls into the counted cohort that bounds it."""
    periods = json.loads((ROOT / "reports/sba-challengers.json").read_bytes())["periods"]
    training, calibration = (effect.COHORTS[name] for name in ("training-closed-before-2022", "calibration-2019"))
    days = [date(2009, 1, 1) + timedelta(n) for n in range(365 * 12)]
    for period in periods:
        start, stop = (date.fromisoformat(period[key]) for key in ("start", "stop_exclusive"))
        bound = calibration if start.year == 2019 else training
        assert all(bound(day, effect.window_end(day)) for day in days if start <= day < stop)
        assert all(training(day, effect.window_end(day)) for day in days if effect.window_end(day) < start)


def test_additional_captures_are_the_sums_of_published_counts():
    claim = REPORT["claim_corrections"][0]
    assert claim["captured"] == {"amount_only": 384, "four_fields_without_term": 451, "five_fields_with_term": 579}
    assert claim["decomposition"] == {"already_present_without_term": 67, "additional_when_term_is_added": 128}
    assert (claim["published_total"], claim["causal_estimate"]) == (195, False)


# The production function, on synthetic loans only

@pytest.mark.parametrize("as_of", ["2026-06-30", SEPTEMBER])
@pytest.mark.parametrize("seed", range(5))
def test_prepare_keeps_the_same_synthetic_loans(tmp_path, seed, as_of):
    """prepare() has never been run on the SBA files for this assessment. Here it reads invented loans."""
    pd = pytest.importorskip("pandas")
    pytest.importorskip("sklearn")
    import aegis_sba_batch as sba
    rows = random_loans(seed, as_of)
    found = plain(effect.tally(write(tmp_path / "s.csv", rows), as_of))
    frames = [sba.prepare(tmp_path / "s.csv")[0]]
    write(tmp_path / "filled.csv", [row | {"TermInMonths": "120"} for row in rows])
    frames.append(sba.prepare(tmp_path / "filled.csv")[0])
    totals = []
    for frame in frames:
        day, end = frame.FirstDisbursementDate, frame.end
        rules = {"training-closed-before-2022": end < pd.Timestamp("2022-01-01"),
                 "calibration-2019": (day.dt.year == 2019) & (end < pd.Timestamp("2023-01-01")), "test-2022": day.dt.year == 2022,
                 "test-2023-jan-jun": (day >= "2023-01-01") & (day < "2023-07-01"),
                 "test-2023-jan-sep": (day >= "2023-01-01") & (day < "2023-10-01")}
        totals.append({name: (int(rule.sum()), int(frame.target[rule].sum())) for name, rule in rules.items()})
    kept, everything = totals
    assert kept == {name: (row["kept"], row["kept_events"]) for name, row in found.items()}
    assert everything == {name: (row["kept"] + row["excluded"], row["kept_events"] + row["excluded_events"]) for name, row in found.items()}


@pytest.mark.skipif("AEGIS_SBA_DATA" not in os.environ, reason="needs the pinned SBA files, folder in AEGIS_SBA_DATA")
def test_real_snapshots_agree_with_the_second_implementation():
    for snapshot, pin in effect.sources()[0].items():
        if snapshot == P1_JUNE:  # hashed by the check, not counted
            continue
        path = Path(os.environ["AEGIS_SBA_DATA"]) / pin["file"]
        same = plain(effect.tally(path, pin["as_of"])) == reference(path)
        assert same, snapshot  # a boolean, so that a failure prints no count
