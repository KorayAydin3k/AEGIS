"""SBA loan-term availability audit, exercised on synthetic snapshots only."""
import contextlib
import csv
import hashlib
import hmac
import importlib.util
import io
import itertools
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import traceback
import unittest
from collections import Counter
from datetime import date
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PLAN = json.loads((ROOT / "benchmarks/sba_term_availability_plan.json").read_bytes())
sys.path.insert(0, str(ROOT / "benchmarks"))  # the audit imports its sibling module, as when it is run
import sba_term_disclosure as sdc  # noqa: E402

spec = importlib.util.spec_from_file_location("sba_term_availability",
                                              ROOT / "benchmarks/sba_term_availability.py")
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)
sys.modules["sba_term_availability"] = audit  # so that every module of the audit shares this one
import sba_term_attempts as attempts  # noqa: E402


class NumberTest(unittest.TestCase):
    def test_equivalent_text_is_equal(self):
        self.assertEqual((audit.parse_number("6.5"), audit.parse_number(" 6.50 ")), (Decimal("6.5"),) * 2)
        self.assertEqual((audit.parse_number("100000"), audit.parse_number("100000.00")), (Decimal(100000),) * 2)

    def test_values_are_exact_decimals(self):
        value = audit.parse_number("0.1000000000000000000001")
        self.assertIs(type(value), Decimal)
        self.assertNotEqual(value, audit.parse_number("0.1"))

    def test_scientific_notation_is_accepted(self):
        self.assertEqual(audit.parse_number("1E+5"), Decimal("100000"))
        self.assertEqual(audit.parse_number("1.5e-1"), Decimal("0.15"))

    def test_empty_text_is_missing(self):
        for text in ("", "   ", None):
            self.assertEqual(audit.parse_number(text), "missing", repr(text))

    def test_other_text_is_invalid(self):
        for text in ("$5", "1,000", "1_000", "6,5", "NaN", "nan", "Infinity", "-inf", "abc", "5 %", "\u0661"):
            self.assertEqual(audit.parse_number(text), "invalid", repr(text))


class TermStateTest(unittest.TestCase):
    def test_positive_whole_months_are_informative(self):
        self.assertEqual(audit.term_state("120"), ("informative", Decimal(120)))
        self.assertEqual(audit.term_state("120"), audit.term_state("120.0"))

    def test_zero_and_missing_terms_stay_observable(self):
        self.assertEqual(audit.term_state("0"), ("zero", None))
        self.assertEqual(audit.term_state("0.0"), ("zero", None))
        self.assertEqual(audit.term_state(""), ("missing", None))

    def test_negative_fractional_and_text_terms_are_invalid(self):
        for text in ("-12", "12.5", "ten", "NaN"):
            self.assertEqual(audit.term_state(text), ("invalid", text), text)


class CompletedMonthsTest(unittest.TestCase):
    def test_approved_examples(self):
        for start, end, months in (("2026-01-15", "2026-02-14", 0), ("2026-01-15", "2026-02-15", 1),
                                   ("2026-02-14", "2026-01-15", 0), ("2026-02-15", "2026-01-15", -1),
                                   ("2026-01-31", "2026-02-28", 0), ("2026-01-31", "2026-03-01", 1)):
            self.assertEqual(audit.completed_months(date.fromisoformat(start), date.fromisoformat(end)),
                             months, (start, end))


COLUMNS = ["AsOfDate", "LocationID", "BorrName", "BorrStreet", "BorrZip", "ApprovalDate",
           "FirstDisbursementDate", "GrossApproval", "InitialInterestRate", "TermInMonths", "LoanStatus",
           "ChargeOffDate", "PaidInFullDate", "RevolverStatus"]
JUNE, SEPTEMBER = "2026-06-30", "2026-09-30"
APPROVED = "291dd6c1d0cdaf5234919d102752fdfdd78be877bada75933627edde56c294fc"
AMENDMENT_2 = "bf26eb79ea754fc25f3a034b66ba452504bc4bcd50a93f49ad30f1824a2067b3"
AMENDMENT_1 = "69f7adeb7b060f16c7695120ae4cdabed2a9f6ca89ef14ff03718c1f88a312cc"
SUPERSEDED = "d825eb48558ea3d0ae81443bf3008e61c7fc8648932f79aecf2fbade025f6fb3"


def amendment_2_plan():
    """The bytes of the plan that Amendment 3 replaced, rebuilt from the approved one."""
    text = (ROOT / "benchmarks/sba_term_availability_plan.json").read_text(encoding="utf-8")
    for pattern in (r',\n    \{\n      "id": 3,.*?\n    \}', r'    "source_labels": \{\n.*?\n    \},\n'):
        text = re.sub(pattern, "", text, flags=re.S)
    return text.encode()


def amendment_1_plan():
    """The bytes of the plan that Amendment 2 replaced, rebuilt from the approved one."""
    text = amendment_2_plan().decode()
    for pattern, replacement in (
            (r',\n    \{\n      "id": 2,.*?\n    \}', ""),
            (r"An omitted block is never restored\. .*?step 10\.", "An omitted block is final and is not searched again."),
            (r', unless step 11 changes it\."(,\n        "1[0-3]\. [^\n]*?")+', '."'),
            (r'      "(final_check|star_rule|attempts|publication)": \{\n.*?\n      \},\n', ""),
            (r" Step 10 may search further, as defined under final_check\.", ""),
            (r'      "published_relations": "[^"]*",\n', ""),
            (r'"when": "Exhausted search limit,', '"when": "Timeout, exhausted search limit,'),
            (r'        "The cells of one exit table total at most the file rows",\n', ""),
            (r'"budget": \{.*?\},\n        "limits": "[^"]*"', '"limits": "Count search limits in candidate tables, '
             'fix them before the first run and report them. A wall-clock timeout is reported as such."'),
            (r'        "Keep the four counts.*?(?=        "A stopped search)', ""),
            (r"does not protect against outside data\. [^\"]*", "does not protect against outside data or against "
             "inference from the published algorithm itself.")):
        text = re.sub(pattern, replacement, text, flags=re.S)
    return text.encode()


def superseded_plan():
    """The bytes of the plan that Amendment 1 replaced, rebuilt from the approved one."""
    text = amendment_2_plan().decode()
    text = re.sub(r'  "amendments": \[.*?\n  \],\n', "", text, flags=re.S)
    return re.sub(r'"disclosure_control": \{.*?\n    \}\n  \},', '"suppress_breakdown_cells_below": 10\n  },',
                  text, flags=re.S).encode()


def loan(number=1, **changes):
    """One synthetic loan. No value refers to a real borrower or lender."""
    row = dict(LocationID="900", BorrName=f"Synthetic Borrower {number}", BorrStreet=f"{number} Test Way",
               BorrZip="00000", ApprovalDate="2020-01-10", FirstDisbursementDate="2020-02-10",
               GrossApproval="100000", InitialInterestRate="6.5", TermInMonths="120", LoanStatus="EXEMPT",
               ChargeOffDate="", PaidInFullDate="", RevolverStatus="0")
    row.update(changes)
    return row


class SnapshotCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.dir = Path(directory.name)

    def write(self, name, rows, as_of, columns=COLUMNS):
        path = self.dir / name
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows({"AsOfDate": as_of, **row} for row in rows)
        return {"file": name, "as_of": as_of, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    def compare(self, earlier, later):
        return audit._compare({"id": "P1", "earlier": self.write("june.csv", earlier, JUNE),
                              "later": self.write("september.csv", later, SEPTEMBER)}, self.dir, PLAN)

    def pair(self, earlier=(), later=None):
        """Compare one loan with per-snapshot overrides."""
        earlier = dict(earlier)
        return self.compare([loan(**earlier)], [loan(**(earlier if later is None else dict(later)))])

    def assert_excluded(self, result, reason, at_risk):
        counted = {k: v for k, v in result["earlier_rows"]["exclusions"].items() if v}
        self.assertEqual((counted, result["earlier_rows"]["qualifying"], result["at_risk"]),
                         ({reason: 1}, 0, at_risk))

    def assert_changes(self, result, clean, ambiguous):
        self.assertEqual((result["earlier_rows"]["qualifying"], result["changes"]["clean"]["count"],
                          result["changes"]["ambiguous"]), (1, clean, ambiguous))


class OriginationTest(SnapshotCase):
    def test_changed_positive_term_is_a_clean_change(self):
        self.assert_changes(self.pair(later={"TermInMonths": "84"}), 1, 0)

    def test_unchanged_term_is_not_a_change(self):
        result = self.pair()
        self.assert_changes(result, 0, 0)
        self.assertEqual(result["at_risk"], 1)

    def test_loan_disbursed_between_snapshots_is_not_at_risk(self):
        later = {"FirstDisbursementDate": "2026-07-15", "ApprovalDate": "2026-06-01", "TermInMonths": "84"}
        self.assert_excluded(self.pair(later, later), "disbursed_after_snapshot", 0)

    def test_disbursement_on_the_cutoff_is_at_risk(self):
        self.assertEqual(self.pair({"FirstDisbursementDate": JUNE})["at_risk"], 1)

    def test_approval_after_the_cutoff_is_not_at_risk(self):
        self.assert_excluded(self.pair({"ApprovalDate": "2026-07-01", "FirstDisbursementDate": "2026-07-02"}),
                             "disbursed_after_snapshot", 0)

    def test_missing_and_invalid_dates_are_counted(self):
        for changes, reason in (({"ApprovalDate": ""}, "approval_date_missing"),
                                ({"ApprovalDate": "01/10/2020"}, "approval_date_invalid"),
                                ({"FirstDisbursementDate": ""}, "disbursement_date_missing"),
                                ({"FirstDisbursementDate": "2020-02-30"}, "disbursement_date_invalid"),
                                ({"FirstDisbursementDate": "20200210"}, "disbursement_date_invalid")):
            with self.subTest(changes):
                self.assert_excluded(self.pair(changes), reason, 0)

    def test_disbursement_before_approval_is_excluded(self):
        self.assert_excluded(self.pair({"FirstDisbursementDate": "2020-01-09"}), "disbursed_before_approval", 0)


class AmountAndRateTest(SnapshotCase):
    def test_equivalent_amount_and_rate_text_qualifies(self):
        result = self.pair(later={"GrossApproval": "1E+5", "InitialInterestRate": "6.50", "TermInMonths": "84"})
        self.assert_changes(result, 1, 0)

    def test_unequal_amount_disqualifies(self):
        self.assert_excluded(self.pair(later={"GrossApproval": "100000.01"}), "amount_unequal", 1)

    def test_missing_or_invalid_amount_disqualifies_even_when_both_match(self):
        for text in ("", "$100000", "100,000", "NaN", "Infinity"):
            with self.subTest(text):
                self.assert_excluded(self.pair({"GrossApproval": text}), "amount_missing_or_invalid", 1)

    def test_unusable_or_unequal_rate_makes_a_change_ambiguous(self):
        for before, after in (("", ""), ("abc", "abc"), ("6.5", "7.0"), ("6.5", "")):
            with self.subTest((before, after)):
                result = self.pair({"InitialInterestRate": before},
                                   {"InitialInterestRate": after, "TermInMonths": "84"})
                self.assert_changes(result, 0, 1)

    def test_rate_change_without_term_change_is_not_a_change(self):
        self.assert_changes(self.pair(later={"InitialInterestRate": "7"}), 0, 0)

    def test_missing_and_invalid_values_are_counted_per_field_and_file(self):
        result = self.compare([loan(1, GrossApproval=""), loan(2, GrossApproval="x", InitialInterestRate="")],
                              [loan(1, InitialInterestRate="y")])
        self.assertEqual(result["numeric_values"], {
            "earlier": {"GrossApproval": {"missing": 1, "invalid": 1},
                        "InitialInterestRate": {"missing": 1, "invalid": 0}},
            "later": {"GrossApproval": {"missing": 0, "invalid": 0},
                      "InitialInterestRate": {"missing": 0, "invalid": 1}}})


class TermChangeTest(SnapshotCase):
    def test_moves_to_or_from_an_uninformative_term_are_ambiguous(self):
        for before, after in (("120", "0"), ("120", ""), ("120", "-12"), ("120", "12.5"), ("0", "120"),
                              ("", "0"), ("-5", "-7")):
            with self.subTest((before, after)):
                self.assert_changes(self.pair({"TermInMonths": before}, {"TermInMonths": after}), 0, 1)

    def test_equivalent_or_identically_unusable_terms_are_not_changes(self):
        for before, after in (("120", "120.0"), ("0", "0.0"), ("", ""), ("ten", "ten")):
            with self.subTest((before, after)):
                self.assert_changes(self.pair({"TermInMonths": before}, {"TermInMonths": after}), 0, 0)

    def test_term_and_rate_changing_together_is_ambiguous(self):
        self.assert_changes(self.pair(later={"TermInMonths": "84", "InitialInterestRate": "8"}), 0, 1)


class MatchingTest(SnapshotCase):
    def test_every_key_part_is_required(self):
        for part in ("BorrName", "BorrStreet", "BorrZip", "LocationID"):
            with self.subTest(part):
                self.assert_excluded(self.pair({part: "  "}), "key_incomplete", 1)

    def test_surrounding_whitespace_does_not_break_a_match(self):
        self.assert_changes(self.pair(later={"BorrName": "  Synthetic Borrower 1 "}), 0, 0)

    def test_lender_id_alone_never_matches(self):
        result = self.compare([loan(1)], [loan(2, TermInMonths="84")])
        self.assert_excluded(result, "unmatched_earlier_only", 1)

    def test_every_copy_of_an_earlier_duplicate_is_dropped(self):
        result = self.compare([loan(TermInMonths="120"), loan(TermInMonths="84")], [loan()])
        self.assertEqual((result["earlier_rows"]["exclusions"]["key_duplicated_earlier"],
                          result["earlier_rows"]["qualifying"], result["changes"]["clean"]["count"]), (2, 0, 0))

    def test_a_later_duplicate_is_never_resolved_by_taking_the_first(self):
        result = self.compare([loan()], [loan(TermInMonths="84"), loan(TermInMonths="120")])
        self.assert_excluded(result, "key_duplicated_later", 1)
        self.assertEqual(result["later_rows"]["key_duplicated"], 2)

    def test_uniqueness_is_checked_across_the_whole_file(self):
        result = self.compare([loan(), loan(FirstDisbursementDate="")], [loan()])
        self.assertEqual(result["earlier_rows"]["exclusions"]["key_duplicated_earlier"], 1)

    def test_conflicting_amount_and_disbursement_date_disqualify(self):
        self.assert_excluded(self.pair(later={"GrossApproval": "90000"}), "amount_unequal", 1)
        self.assert_excluded(self.pair(later={"FirstDisbursementDate": "2020-02-11"}),
                             "disbursement_date_mismatch", 1)

    def test_conflicting_approval_date_is_a_different_key(self):
        result = self.pair(later={"ApprovalDate": "2020-01-11"})
        self.assert_excluded(result, "unmatched_earlier_only", 1)
        self.assertEqual(result["later_rows"]["unmatched_later_only"], 1)

    def test_unmatched_loans_are_counted_on_both_sides(self):
        result = self.compare([loan(1), loan(2)], [loan(1), loan(3), loan(4, BorrZip="")])
        self.assertEqual(result["earlier_rows"]["exclusions"]["unmatched_earlier_only"], 1)
        self.assertEqual(result["later_rows"], {"total": 3, "key_incomplete": 1, "key_duplicated": 0,
                                                "matched_to_earlier": 1, "unmatched_later_only": 1})

    def test_every_earlier_row_has_exactly_one_outcome(self):
        rows = [loan(1), loan(2, ApprovalDate=""), loan(3, BorrName=""), loan(4)]
        result = self.compare(rows, [loan(1)])["earlier_rows"]
        self.assertEqual((result["total"], result["qualifying"] + sum(result["exclusions"].values())), (4, 4))


def cohort(total, unmatched=0, start=1, **changes):
    """Matching snapshots of distinct loans, the last ``unmatched`` of which leave the later file."""
    rows = [loan(start + i, **changes) for i in range(total)]
    return rows, rows[:total - unmatched]


class ClassificationTest(SnapshotCase):
    def classified(self, earlier, later):
        result = self.compare(earlier, later)
        return result["classification"], result["reason"]

    def test_no_qualifying_loan_is_not_determinable(self):
        self.assertEqual(self.classified([loan(1)], [loan(2)]), ("not_determinable", "no_qualifying_rows"))

    def test_one_clean_change_is_evidence(self):
        self.assertEqual(self.classified([loan()], [loan(TermInMonths="84")]),
                         ("evidence_of_post_origination_change", "clean_change"))

    def test_only_ambiguous_changes_are_not_determinable(self):
        self.assertEqual(self.classified([loan()], [loan(TermInMonths="0")]),
                         ("not_determinable", "ambiguous_change"))

    def test_full_coverage_without_change(self):
        self.assertEqual(self.classified([loan()], [loan()]),
                         ("no_change_observed_in_available_window", "no_change"))

    def test_overall_coverage_exactly_at_the_minimum_passes(self):
        result = self.compare(*cohort(5, unmatched=1))
        self.assertEqual(result["coverage"]["overall"],
                         {"numerator": 4, "denominator": 5, "share": "0.80000000"})
        self.assertEqual(result["classification"], "no_change_observed_in_available_window")

    def test_overall_coverage_just_below_the_minimum(self):
        self.assertEqual(self.classified(*cohort(99, unmatched=20)),
                         ("not_determinable", "coverage_below_minimum"))

    def charged_off(self, unmatched):
        bad_early, bad_late = cohort(50, start=1000, unmatched=unmatched, LoanStatus="CHGOFF")
        good_early, good_late = cohort(40, start=100)
        return self.compare(bad_early + good_early, bad_late + good_late)

    def test_charged_off_coverage_exactly_at_the_minimum_passes(self):
        result = self.charged_off(unmatched=10)
        self.assertEqual(result["coverage"]["charged_off"],
                         {"numerator": 40, "denominator": 50, "share": "0.80000000", "indicator": "meets"})
        self.assertEqual(result["classification"], "no_change_observed_in_available_window")

    def test_charged_off_coverage_below_the_minimum(self):
        result = self.charged_off(unmatched=11)
        self.assertEqual((result["coverage"]["charged_off"]["numerator"], result["coverage"]["charged_off"]["indicator"],
                          result["classification"], result["reason"]),
                         (39, "below", "not_determinable", "coverage_below_minimum"))

    def test_charged_off_rule_is_skipped_without_june_charge_offs(self):
        earlier, _ = cohort(12)
        result = self.compare(earlier, [dict(row, LoanStatus="CHGOFF") for row in earlier])
        self.assertEqual(result["coverage"]["charged_off"],
                         {"numerator": 0, "denominator": 0, "share": None, "indicator": "skipped"})
        self.assertEqual(result["classification"], "no_change_observed_in_available_window")

    def test_a_clean_change_outranks_low_coverage(self):
        earlier, _ = cohort(5)
        self.assertEqual(self.classified(earlier, [loan(1, TermInMonths="84")])[0],
                         "evidence_of_post_origination_change")

    def test_an_ambiguous_change_is_reported_before_low_coverage(self):
        earlier, _ = cohort(5)
        self.assertEqual(self.classified(earlier, [loan(1, TermInMonths="")]),
                         ("not_determinable", "ambiguous_change"))

    def test_unusual_terms_alone_do_not_change_the_class(self):
        row = [loan(TermInMonths="7", ChargeOffDate="2020-03-10", LoanStatus="EXEMPT")]
        self.assertEqual(self.classified(row, row)[0], "no_change_observed_in_available_window")


class SourceCheckTest(SnapshotCase):
    def failed(self, earlier=None, later=None):
        comparison = {"id": "P1", "earlier": earlier or self.write("june.csv", [loan()], JUNE),
                      "later": later or self.write("september.csv", [loan(TermInMonths="84")], SEPTEMBER)}
        result = audit._compare(comparison, self.dir, PLAN)
        self.assertEqual((result["classification"], result["reason"]),
                         ("not_determinable", "input_check_failed"))
        self.assertNotIn("changes", result)
        return result["failed_checks"]

    def rewrite(self, name, as_of, transform):
        source = self.write(name, [loan()], as_of)
        path = self.dir / name
        path.write_bytes(transform(path.read_bytes()))
        return dict(source, sha256=hashlib.sha256(path.read_bytes()).hexdigest())

    def test_digest_mismatch(self):
        source = self.write("june.csv", [loan()], JUNE)
        self.assertEqual(self.failed(earlier=dict(source, sha256="0" * 64)), ["june.csv: sha256 mismatch"])

    def test_missing_digest_is_never_accepted(self):
        source = self.write("june.csv", [loan()], JUNE)
        self.assertEqual(self.failed(earlier=dict(source, sha256=None)), ["june.csv: sha256 mismatch"])

    def test_missing_column(self):
        source = self.write("june.csv", [loan()], JUNE, [c for c in COLUMNS if c != "TermInMonths"])
        self.assertEqual(self.failed(earlier=source), ["june.csv: missing column TermInMonths"])

    def test_wrong_snapshot_date(self):
        source = self.write("september.csv", [dict(loan(), AsOfDate="2026-09-29")], SEPTEMBER)
        self.assertEqual(self.failed(later=source), ["september.csv: as_of mismatch at line 2"])

    def test_mixed_snapshot_dates(self):
        source = self.write("june.csv", [loan(1), dict(loan(2), AsOfDate=SEPTEMBER)], JUNE)
        self.assertEqual(self.failed(earlier=source), ["june.csv: as_of mismatch at line 3"])

    def test_short_row(self):
        source = self.rewrite("june.csv", JUNE, lambda data: data + b"only,two\r\n")
        self.assertEqual(self.failed(earlier=source), ["june.csv: malformed row at line 3"])

    def test_undecodable_text(self):
        source = self.rewrite("june.csv", JUNE, lambda data: data.replace(b"Test Way", b"Test \xff"))
        self.assertEqual(self.failed(earlier=source), ["june.csv: unreadable text after line 1"])

    def test_empty_file(self):
        source = self.rewrite("june.csv", JUNE, lambda data: b"")
        self.assertEqual(self.failed(earlier=source), ["june.csv: missing header"])

    def test_sources_report_actual_and_expected_digests(self):
        result = self.compare([loan()], [loan()])
        for side, name in (("earlier", "june.csv"), ("later", "september.csv")):
            digest = hashlib.sha256((self.dir / name).read_bytes()).hexdigest()
            self.assertEqual(result[side], {"file": name, "as_of": result[side].get("as_of"), "rows": 1,
                                            "sha256": digest, "expected_sha256": digest})


class IntervalTest(unittest.TestCase):
    def assert_interval(self, k, n, low, high):
        got = audit.clopper_pearson(k, n)
        self.assertIsNotNone(got)
        self.assertAlmostEqual(got[0], low, places=6)
        self.assertAlmostEqual(got[1], high, places=6)

    def test_known_exact_intervals(self):
        self.assert_interval(0, 10, 0.0, 0.308497)
        self.assert_interval(10, 10, 0.691503, 1.0)
        self.assert_interval(1, 10, 0.002529, 0.445016)
        self.assert_interval(5, 10, 0.187086, 0.812914)

    def test_large_samples(self):
        self.assert_interval(0, 400000, 0.0, 1 - 0.025 ** (1 / 400000))
        self.assert_interval(200000, 400000, 0.498449, 0.501551)

    def test_no_denominator_has_no_interval(self):
        self.assertEqual(audit.clopper_pearson(0, 0), "undefined")


class ContrastTest(SnapshotCase):
    def test_reports_both_sides_when_every_cell_is_large(self):
        stay_early, _ = cohort(20)
        move_early, _ = cohort(20, start=100)
        later = ([dict(row, TermInMonths="84") for row in stay_early[:10]] + stay_early[10:]
                 + [dict(row, LoanStatus="CHGOFF", TermInMonths="84") for row in move_early[:12]]
                 + [dict(row, LoanStatus="CHGOFF") for row in move_early[12:]])
        contrast = self.compare(stay_early + move_early, later)["contrast"]
        self.assertEqual({k: (v["qualifying"], v["clean"], v["share"]) for k, v in contrast.items()},
                         {"moved_to_charge_off": (20, 12, "0.60000000"), "all_other": (20, 10, "0.50000000")})
        self.assertLess(Decimal(contrast["all_other"]["interval_95"][0]), Decimal("0.5"))

    def test_a_small_cell_hides_both_sides(self):
        earlier, _ = cohort(30)
        later = [dict(earlier[0], LoanStatus="CHGOFF", TermInMonths="84")] + earlier[1:]
        result = self.compare(earlier, later)
        hidden = {"qualifying": "suppressed", "clean": "suppressed", "share": None, "interval_95": None}
        self.assertEqual(result["contrast"], {"moved_to_charge_off": hidden, "all_other": hidden})
        self.assertEqual(result["changes"]["clean"]["count"], 1)


class TierTwoTest(SnapshotCase):
    def tier_two(self, rows):
        return self.compare(rows, rows)["tier_2"]["earlier"]

    def test_gap_bins(self):
        for gap, label in ((-200, "<=-13"), (-13, "<=-13"), (-12, "-12..-2"), (-2, "-12..-2"), (-1, "-1..1"),
                           (1, "-1..1"), (2, "2..12"), (12, "2..12"), (13, ">=13")):
            self.assertEqual(audit.gap_bin(gap), label, gap)

    def test_term_shares_by_status(self):
        rows = (cohort(20, TermInMonths="100", LoanStatus="PIF")[0]
                + cohort(20, start=100, TermInMonths="0")[0])
        groups = self.tier_two(rows)["term_shares"]["LoanStatus"]
        self.assertEqual(groups["PIF"]["rows"], 20)
        self.assertEqual(groups["PIF"]["not a multiple of 12"], {"count": 20, "share": "1.00000000"})
        self.assertEqual(groups["EXEMPT"]["zero"], {"count": 20, "share": "1.00000000"})

    def test_small_groups_are_suppressed_together_with_companions(self):
        rows = (cohort(30, TermInMonths="100", LoanStatus="PIF")[0]
                + cohort(20, start=100)[0] + cohort(3, start=200, LoanStatus="CHGOFF")[0])
        groups = self.tier_two(rows)["term_shares"]["LoanStatus"]
        hidden = [name for name, cell in groups.items() if cell["rows"] == "suppressed"]
        self.assertIn("CHGOFF", hidden)
        self.assertGreater(len(hidden), 1)
        self.assertGreaterEqual(len(rows) - sum(groups[name]["rows"] for name in groups if name not in hidden), 10)
        self.assertEqual(groups["CHGOFF"]["zero"], {"count": "suppressed", "share": None})

    def test_exactly_one_suppressed_group_takes_the_next_smallest_with_it(self):
        rows = []
        for index, status in enumerate(("CANCLD", "CHGOFF", "COMMIT", "EXEMPT", "PIF")):
            rows += cohort(20 + index, start=100 * index, LoanStatus=status)[0]
        rows += cohort(20, start=900, LoanStatus="")[0] + cohort(2, start=950, LoanStatus="??")[0]
        groups = self.tier_two(rows)["term_shares"]["LoanStatus"]
        self.assertEqual(sum(cell["rows"] == "suppressed" for cell in groups.values()), 2)

    def test_unrecognised_status_text_never_becomes_a_label(self):
        rows = cohort(12, LoanStatus="ZZCANARY STATUS", RevolverStatus="ZZCANARY FLAG")[0]
        result = self.tier_two(rows)
        self.assertEqual(list(result["term_shares"]["LoanStatus"]),
                         ["CANCLD", "CHGOFF", "COMMIT", "EXEMPT", "PIF", "missing", "other"])
        self.assertEqual(list(result["term_shares"]["RevolverStatus"]), ["0", "1", "missing", "other"])
        self.assertNotIn("ZZCANARY", json.dumps(result))

    def test_exit_gap_uses_completed_months(self):
        rows = (cohort(12, TermInMonths="12", ChargeOffDate="2021-02-09")[0]
                + cohort(12, start=100, TermInMonths="12", ChargeOffDate="2021-02-10")[0]
                + cohort(12, start=200, TermInMonths="0", ChargeOffDate="2021-02-10")[0])
        gaps = self.tier_two(rows)["exit_gap"]["ChargeOffDate"]
        self.assertEqual((gaps["bins"]["-1..1"], gaps["not_computable"]), (24, 12))


CANARY = dict(BorrName="ZZCANARY HOLDINGS", BorrStreet="742 ZZCANARY ROAD", BorrZip="ZZ999",
              LocationID="ZZLENDER")


class RobustnessTest(SnapshotCase):
    def test_an_absurdly_large_term_is_counted_not_crashed_on(self):
        self.assertEqual(audit.term_state("1e40"), ("informative", Decimal("1e40")))
        row = [loan(TermInMonths="1e40", ChargeOffDate="2021-01-01")]
        self.assertEqual(self.compare(row, row)["classification"], "no_change_observed_in_available_window")

    def test_a_repeated_column_name_is_refused(self):
        source = self.write("june.csv", [loan()], JUNE, COLUMNS + ["TermInMonths"])
        result = audit._compare({"id": "P1", "earlier": source,
                                "later": self.write("september.csv", [loan()], SEPTEMBER)}, self.dir, PLAN)
        self.assertEqual(result["failed_checks"], ["june.csv: repeated column name"])


class RunCase(SnapshotCase):
    FILES = [(cid, side, comparison[side]["file"], comparison[side]["as_of"])
             for cid, comparison in ((c["id"], c) for c in PLAN["comparisons"])
             for side in ("earlier", "later")]

    def locked_plan(self, rows=None, unpinned=()):
        """Write the four synthetic snapshots and a copy of the plan that pins their digests."""
        plan = json.loads(json.dumps(PLAN))
        rows = rows if rows is not None else [loan(1), loan(2)]
        self.digests = {}
        for comparison in plan["comparisons"]:
            for side in ("earlier", "later"):
                name = comparison[side]["file"]
                source = self.write(name, rows, comparison[side]["as_of"])
                self.digests[name] = source["sha256"]
                comparison[side]["sha256"] = None if name in unpinned else source["sha256"]
        path = self.dir / "plan.json"
        path.write_bytes(json.dumps(plan).encode())
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        path.with_suffix(".sha256").write_text(digest + "\n")
        approved = mock.patch.object(audit, "LOCK", digest, create=True)
        approved.start()
        self.addCleanup(approved.stop)
        return path

    def sources(self, mapping):
        path = self.dir / "sources.json"
        path.write_text(json.dumps(mapping))
        return path


class SourceLabelTest(SnapshotCase):
    """The files spell some labels differently from the data dictionary (Amendment 3)."""

    def counted(self, field, *texts):
        """Loans per group when the field holds each text once."""
        groups = {name: {label: Counter() for label in (*known, "missing", "other")}
                  for name, known in audit.GROUPS.items()}
        for text in texts:
            audit.describe_terms(loan(**{field: text}), groups, {name: Counter() for name in audit.EXIT_DATES})
        return {label: cell["rows"] for label, cell in groups[field].items() if cell["rows"]}

    def test_paid_in_full_as_the_files_write_it(self):
        self.assertEqual(self.counted("LoanStatus", "P I F"), {"PIF": 1})

    def test_dictionary_status_labels_keep_their_meaning(self):
        for label in ("CANCLD", "CHGOFF", "COMMIT", "EXEMPT", "PIF"):
            self.assertEqual(self.counted("LoanStatus", label), {label: 1})

    def test_other_status_spellings_are_not_guessed(self):
        for text in ("p i f", "P  I  F", "PI F", "P\u00a0I\u00a0F", "P\tI\tF", "P.I.F", "P-I-F", "P I F.", "PIFF",
                     "\uff30 \uff29 \uff26", "\u0420 I F", "P I F\u200b", "\ufeffP I F", "C H G O F F", "chgoff",
                     "CHARGEOFF", "0", "missing", "other"):
            self.assertEqual(self.counted("LoanStatus", text), {"other": 1}, ascii(text))

    def test_revolver_flags_as_the_files_write_them(self):
        self.assertEqual(self.counted("RevolverStatus", "N"), {"0": 1})
        self.assertEqual(self.counted("RevolverStatus", "Y"), {"1": 1})

    def test_dictionary_revolver_codes_keep_their_meaning(self):
        self.assertEqual(self.counted("RevolverStatus", "0"), {"0": 1})
        self.assertEqual(self.counted("RevolverStatus", "1"), {"1": 1})

    def test_both_revolver_spellings_share_a_group(self):
        self.assertEqual(self.counted("RevolverStatus", "N", "0", "N", "Y", "1"), {"0": 3, "1": 2})

    def test_other_revolver_texts_are_not_guessed(self):
        for text in ("n", "y", "NO", "YES", "N/A", "NY", "N Y", "0.0", "1.0", "01", "2", "-1", "True", "T", "R",
                     "\uff2e", "\u0661", "N\u200b"):
            self.assertEqual(self.counted("RevolverStatus", text), {"other": 1}, ascii(text))

    def test_empty_labels_are_missing(self):
        for field in audit.GROUPS:
            for text in ("", "   ", "\t", "\u00a0"):
                self.assertEqual(self.counted(field, text), {"missing": 1}, (field, ascii(text)))

    def test_only_outer_whitespace_is_ignored(self):
        for text in (" P I F", "P I F  ", "\tP I F\r\n", "\u00a0P I F"):
            self.assertEqual(self.counted("LoanStatus", text), {"PIF": 1}, ascii(text))
        self.assertEqual(self.counted("RevolverStatus", " Y ", "N\t"), {"0": 1, "1": 1})

    def test_a_spelling_counts_in_its_own_field_only(self):
        self.assertEqual(self.counted("LoanStatus", "N", "Y"), {"other": 2})
        self.assertEqual(self.counted("RevolverStatus", "P I F", "PIF"), {"other": 2})

    def test_the_plan_lists_the_spellings_that_are_applied(self):
        spellings = PLAN["tier_2"].get("source_labels", {}).get("map")
        self.assertEqual(spellings, {"LoanStatus": {"P I F": "PIF"}, "RevolverStatus": {"N": "0", "Y": "1"}})
        for field, known in spellings.items():
            for text, label in known.items():
                self.assertEqual(self.counted(field, text), {label: 1})

    def tier_two(self, rows):
        return self.compare(rows, rows)["tier_2"]["earlier"]

    def report(self, paid, term, revolver, change=False):
        """A comparison without its file digests. Three paid loans with a zero term need suppression."""
        june = (cohort(100, RevolverStatus=term)[0]
                + cohort(40, start=150, LoanStatus=paid, RevolverStatus=revolver, PaidInFullDate="2030-02-10")[0]
                + cohort(3, start=300, LoanStatus=paid, RevolverStatus=term, TermInMonths="0",
                         PaidInFullDate="2030-02-10")[0])
        later = [{**june[0], "TermInMonths": "84"}, *june[1:]] if change else june
        result = self.compare(june, later)
        for side in ("earlier", "later"):
            del result[side]["sha256"], result[side]["expected_sha256"]
        return result

    def test_both_spellings_give_the_same_report(self):
        as_written = self.report("P I F", "N", "Y")
        self.assertEqual(json.dumps(as_written), json.dumps(self.report("PIF", "0", "1")))
        shares = as_written["tier_2"]["earlier"]["term_shares"]
        self.assertEqual((shares["LoanStatus"]["PIF"]["rows"], shares["LoanStatus"]["PIF"]["zero"]),
                         (43, {"count": "suppressed", "share": None}))
        self.assertEqual((shares["RevolverStatus"]["0"]["rows"], shares["RevolverStatus"]["1"]["rows"]), (103, 40))
        self.assertNotIn("P I F", json.dumps(as_written))

    def test_both_spellings_give_the_same_class_and_fallback(self):
        as_written = self.report("P I F", "N", "Y", change=True)
        self.assertEqual(json.dumps(as_written), json.dumps(self.report("PIF", "0", "1", change=True)))
        self.assertEqual(as_written["classification"], "evidence_of_post_origination_change")

    def test_paid_in_full_exits_are_tied_to_their_status_group(self):
        rows = cohort(40)[0] + cohort(20, start=100, LoanStatus="P I F", PaidInFullDate="2030-02-10")[0]
        result = self.tier_two(rows)["relations"]["PaidInFullDate"]
        self.assertEqual(result, {"exits_equal_status_rows": True, "not_computable_equals_unusable_terms": True})

    def test_spelling_never_reaches_the_direct_evidence(self):
        """Tier 1 reads CHGOFF exactly, before and after the amendment."""
        for text, charged_off in ((" CHGOFF ", 12), ("C H G O F F", 0), ("P I F", 0)):
            rows = cohort(12, LoanStatus=text)[0]
            result = self.compare(rows, rows)
            self.assertEqual((result["classification"], result["at_risk"]),
                             ("no_change_observed_in_available_window", 12))
            coverage = json.dumps(result["coverage"]["charged_off"])
            self.assertEqual('"denominator": 12' in coverage, charged_off == 12, (text, coverage))


class RunTest(RunCase):
    JUNE_P1 = "FOIA_7a_FY2010_FY2019_asof_260630.csv"

    def test_locked_plan_loads_with_its_digest(self):
        loaded = audit.load_plan()
        self.assertIsNotNone(loaded)
        self.assertEqual((loaded[0], loaded[1]),
                         (PLAN, APPROVED))

    def test_an_edited_plan_is_refused(self):
        path = self.locked_plan()
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "plan sha256 mismatch"):
            audit.load_plan(path)

    def test_comparisons_stay_separate_and_nothing_is_pooled(self):
        report = audit.run(self.dir, self.locked_plan())
        self.assertIsNotNone(report)
        self.assertEqual(sorted(report), ["comparisons", "plan_sha256", "schema_version", "study"])
        self.assertEqual([c["id"] for c in report["comparisons"]], ["P1", "P2"])
        self.assertEqual([c["at_risk"] for c in report["comparisons"]], [2, 2])

    def test_a_missing_digest_stops_the_run_before_any_data_is_read(self):
        path = self.locked_plan(unpinned=[self.JUNE_P1])
        with mock.patch.object(audit, "_compare") as compare:
            with self.assertRaisesRegex(ValueError, f"no pinned sha256 for {self.JUNE_P1}"):
                audit.run(self.dir, path)
        compare.assert_not_called()

    def test_a_supplementary_digest_fills_only_the_gap(self):
        path = self.locked_plan(unpinned=[self.JUNE_P1])
        report = audit.run(self.dir, path, self.sources({self.JUNE_P1: self.digests[self.JUNE_P1]}))
        self.assertIsNotNone(report)
        self.assertEqual(report["comparisons"][0]["failed_checks"], [])

    def test_a_supplementary_digest_cannot_override_or_invent(self):
        path = self.locked_plan()
        for mapping in ({self.JUNE_P1: "0" * 64}, {"other.csv": "0" * 64}):
            with self.subTest(mapping):
                with self.assertRaisesRegex(ValueError, "not an unpinned source"):
                    audit.run(self.dir, path, self.sources(mapping))
        unpinned = self.locked_plan(unpinned=[self.JUNE_P1])
        with self.assertRaisesRegex(ValueError, "64 lowercase hex"):
            audit.run(self.dir, unpinned, self.sources({self.JUNE_P1: "abc"}))


class OutputTest(RunCase):
    def rows(self):
        rows = [loan(i, TermInMonths="84" if i % 3 else "100", LoanStatus=("PIF", "CHGOFF", "EXEMPT")[i % 3],
                     PaidInFullDate="2024-01-01") for i in range(1, 60)]
        return rows + [loan(1), loan(200, ApprovalDate="")]

    def test_serialization_is_canonical_utf8_with_lf(self):
        data = audit.serialize({"b": 1, "a": {"d": "\u00e9", "c": None}})
        self.assertEqual(data, b'{\n  "a": {\n    "c": null,\n    "d": "\xc3\xa9"\n  },\n  "b": 1\n}\n')

    def test_row_order_changes_nothing_but_the_file_digests(self):
        outputs = []
        for seed in (1, 2):
            rows = self.rows()
            random.Random(seed).shuffle(rows)
            report = audit.run(self.dir, self.locked_plan(rows))
            self.assertIsNotNone(report)
            text = audit.serialize(report).decode()
            for digest in (*self.digests.values(), report["plan_sha256"]):
                text = text.replace(digest, "<digest>")
            outputs.append(text)
        self.assertEqual(outputs[0], outputs[1])
        self.assertIn('"ambiguous"', outputs[0])

    def test_no_borrower_text_salt_or_key_digest_leaves_the_audit(self):
        rows = [loan(i, **{**CANARY, "BorrName": f"ZZCANARY {i}"}) for i in range(1, 30)]
        salts = []
        real = audit.secrets.token_bytes
        with mock.patch.object(audit.secrets, "token_bytes", lambda n: salts.append(real(n)) or salts[-1]):
            report = audit.run(self.dir, self.locked_plan(rows))
        text = audit.serialize(report).decode()
        self.assertEqual((len(salts), len(set(salts)), {len(s) for s in salts}), (2, 2, {32}))
        for forbidden in ("ZZCANARY", "ZZLENDER", "ZZ999", "742 ", *[s.hex() for s in salts]):
            self.assertNotIn(forbidden, text)
        allowed = {*self.digests.values(), report["plan_sha256"]}
        self.assertEqual(set(re.findall(r"[0-9a-f]{64}", text)) - allowed, set())

    def test_failure_messages_name_only_the_file_and_line(self):
        canary = loan(**CANARY)
        for name, corrupt in (("short row", lambda data: data + b"ZZCANARY,only\r\n"),
                              ("bad bytes", lambda data: data.replace(b"ZZCANARY HOLD", b"ZZCANARY \xff")),
                              ("open quote", lambda data: data + b'"ZZCANARY')):
            with self.subTest(name):
                source = self.write("june.csv", [canary], JUNE)
                path = self.dir / "june.csv"
                path.write_bytes(corrupt(path.read_bytes()))
                source["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                result = audit._compare({"id": "P1", "earlier": source,
                                        "later": self.write("september.csv", [canary], SEPTEMBER)},
                                       self.dir, PLAN)
                self.assertRegex(result["failed_checks"][0], r"^june\.csv: [a-z ]+ (at|after) line \d+$")
                self.assertNotIn("ZZCANARY", json.dumps(result))

    def test_nothing_is_written_beside_the_inputs(self):
        path = self.locked_plan()
        before = sorted(p.name for p in self.dir.iterdir())
        self.assertIsNotNone(audit.run(self.dir, path))
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), before)


class ScriptTest(unittest.TestCase):
    def test_the_script_runs_on_its_own_and_imports_its_sibling(self):
        with tempfile.TemporaryDirectory() as empty:
            done = subprocess.run([sys.executable, "-B", str(ROOT / "benchmarks/sba_term_availability.py"),
                                   "--data-dir", empty, "--attempts", empty], capture_output=True, text=True, cwd=empty)
        self.assertEqual((done.returncode, done.stdout), (1, ""))
        self.assertRegex(done.stderr, "^Audit stopped: no pinned sha256 for ")


class CommandTest(RunCase):
    def command(self, plan, *arguments):
        raw, code = io.BytesIO(), {"commit": "a" * 40, "modules": {}, "committed": True}
        self.records = tempfile.mkdtemp(dir=self.dir)
        with mock.patch.object(audit, "PLAN_PATH", plan), \
                mock.patch.object(attempts, "code_identity", lambda: code), \
                mock.patch.object(attempts, "committed_records", lambda folder: {}, create=True), \
                mock.patch.object(sys, "stdout", io.TextIOWrapper(raw, encoding="utf-8", newline="\r\n")):
            audit.main(["--data-dir", str(self.dir), "--attempts", self.records, *arguments])
            sys.stdout.flush()
            return raw.getvalue()

    def test_prints_the_canonical_bytes_even_on_a_crlf_console(self):
        plan = self.locked_plan()
        output = self.command(plan)
        printed = json.loads(output)
        self.assertEqual(output, audit.serialize(printed))
        self.assertEqual({name: value for name, value in printed.items() if name != "attempts"},
                         json.loads(audit.serialize(audit.run(self.dir, plan))))
        self.assertTrue(output.endswith(b"}\n"))
        self.assertNotIn(b"\r", output)

    def test_refusals_exit_with_a_short_message(self):
        unpinned = self.locked_plan(unpinned=[RunTest.JUNE_P1])
        with self.assertRaisesRegex(SystemExit, "no pinned sha256"):
            self.command(unpinned)
        with self.assertRaisesRegex(SystemExit, "^Audit stopped: missing file absent.json$"):
            self.command(self.locked_plan(), "--sources", str(self.dir / "absent.json"))

    def test_no_failure_path_prints_borrower_text(self):
        header = ",".join(COLUMNS)
        good = ",".join({"AsOfDate": JUNE, **loan(**CANARY)}[c] for c in COLUMNS)
        cases = {"headerless": good, "missing column": header.replace("BorrZip", "ZZCANARY") + "\n" + good,
                 "repeated column": header + ",BorrZip\n" + good + ",ZZCANARY",
                 "bad date": header + "\n" + good.replace(JUNE, "ZZCANARY"),
                 "short row": header + "\nZZCANARY,x", "open quote": header + '\n"ZZCANARY',
                 "long term": header + "\n" + good.replace(",120,", "," + "1" * 5000 + ",")}
        for name, text in cases.items():
            with self.subTest(name):
                plan = json.loads(self.locked_plan().read_bytes())
                (self.dir / RunTest.JUNE_P1).write_text(text + "\n", encoding="utf-8")
                plan["comparisons"][0]["earlier"]["sha256"] = audit.file_digest(self.dir / RunTest.JUNE_P1)
                path = self.dir / "plan.json"
                path.write_bytes(json.dumps(plan).encode())
                digest = audit.file_digest(path)
                path.with_suffix(".sha256").write_text(digest)
                with mock.patch.object(audit, "LOCK", digest):
                    try:
                        output = self.command(path).decode()
                    except SystemExit as error:
                        self.fail(f"run stopped: {str(error)[:60]}")
                self.assertNotIn("ZZ", output)


class PlanLockTest(RunCase):
    def approved_copy(self, raw, name="plan.json"):
        path = self.dir / name
        path.write_bytes(raw)
        path.with_suffix(".sha256").write_text(hashlib.sha256(raw).hexdigest() + "\n")
        return path

    def test_the_superseded_plan_is_refused(self):
        raw = superseded_plan()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), SUPERSEDED)
        with self.assertRaisesRegex(ValueError, "not the approved plan"):
            audit.load_plan(self.approved_copy(raw))

    def test_the_amendment_2_plan_is_refused(self):
        raw = amendment_2_plan()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), AMENDMENT_2)
        with self.assertRaisesRegex(ValueError, "not the approved plan"):
            audit.load_plan(self.approved_copy(raw))

    def test_the_amendment_1_plan_is_refused(self):
        self.assertNotIn(audit.LOCK, (AMENDMENT_2, AMENDMENT_1, SUPERSEDED))
        raw = amendment_1_plan()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), AMENDMENT_1)
        with self.assertRaisesRegex(ValueError, "not the approved plan"):
            audit.load_plan(self.approved_copy(raw))

    def test_an_edit_beside_the_approved_digest_is_refused(self):
        raw = (ROOT / "benchmarks/sba_term_availability_plan.json").read_bytes()
        path = self.approved_copy(raw)
        path.write_bytes(raw.replace(b'"minimum": 0.8', b'"minimum": 0.1'))
        with self.assertRaisesRegex(ValueError, "plan sha256 mismatch"):
            audit.load_plan(path)

    def test_the_markdown_cannot_stand_in_for_the_plan(self):
        raw = (ROOT / "docs/sba-term-availability.md").read_bytes()
        with self.assertRaisesRegex(ValueError, "not the approved plan"):
            audit.load_plan(self.approved_copy(raw, "protocol.md"))

    def test_a_run_never_opens_a_markdown_file(self):
        plan, opened, real = self.locked_plan(), [], io.open
        with mock.patch("io.open", lambda file, *a, **k: opened.append(str(file)) or real(file, *a, **k)):
            audit.run(self.dir, plan)
        self.assertTrue(any(name.endswith("plan.json") for name in opened))
        self.assertEqual([name for name in opened if name.endswith(".md")], [])


class ReviewFindingsTest(RunCase):
    def test_only_the_approved_plan_runs_even_with_a_matching_digest_file(self):
        path = self.locked_plan()
        path.write_bytes(path.read_bytes().replace(b'"minimum": 0.8', b'"minimum": 0.1'))
        path.with_suffix(".sha256").write_text(hashlib.sha256(path.read_bytes()).hexdigest() + "\n")
        with self.assertRaisesRegex(ValueError, "not the approved plan"):
            audit.load_plan(path)

    def test_a_term_beyond_decimal_arithmetic_still_has_a_gap_bin(self):
        rows = [loan(i, TermInMonths="1E+1000000", ChargeOffDate="2021-01-01") for i in range(1, 13)]
        result = self.compare(rows, rows)
        self.assertEqual(result["tier_2"]["earlier"]["exit_gap"]["ChargeOffDate"]["bins"]["<=-13"], 12)

    def test_a_number_no_decimal_can_hold_is_invalid(self):
        self.assertEqual(audit.parse_number("1e999999999999999999999"), "invalid")

    def test_hidden_rows_cannot_be_recovered_as_a_small_total(self):
        rows = (cohort(30, LoanStatus="PIF")[0] + cohort(20, start=100)[0]
                + cohort(1, start=200, LoanStatus="CHGOFF")[0])
        groups = self.compare(rows, rows)["tier_2"]["earlier"]["term_shares"]["LoanStatus"]
        visible = sum(cell["rows"] for cell in groups.values() if cell["rows"] != "suppressed")
        self.assertNotIn(len(rows) - visible, range(1, 10))

    def test_contrast_hides_small_counts_but_keeps_large_denominators(self):
        stay, move = cohort(20)[0], cohort(20, start=100)[0]
        later = ([dict(stay[0], TermInMonths="84")] + stay[1:]
                 + [dict(row, LoanStatus="CHGOFF", TermInMonths="84") for row in move[:2]]
                 + [dict(row, LoanStatus="CHGOFF") for row in move[2:]])
        hidden = {"qualifying": 20, "clean": "suppressed", "share": None, "interval_95": None}
        self.assertEqual(self.compare(stay + move, later)["contrast"],
                         {"moved_to_charge_off": hidden, "all_other": hidden})

    def test_ambiguous_changes_report_their_share_too(self):
        result = self.compare([loan(1), loan(2)], [loan(1, TermInMonths="0"), loan(2)])
        self.assertEqual((result["changes"]["ambiguous"], result["changes"].get("ambiguous_share")),
                         (1, "0.50000000"))

    def test_a_snapshot_edited_during_the_audit_is_refused(self):
        real = audit.match

        def edit_then_match(path, *arguments):
            outcome = real(path, *arguments)
            path.write_bytes(path.read_bytes() + b"\r\n")
            return outcome

        with mock.patch.object(audit, "match", edit_then_match):
            result = self.pair()
        self.assertEqual((result["classification"], result["reason"], result["failed_checks"]),
                         ("not_determinable", "input_check_failed", ["june.csv: changed during the audit"]))
        self.assertNotIn("changes", result)

    def test_an_unreadable_file_is_named_without_its_folder(self):
        plan = self.locked_plan()
        real = audit.file_digest

        def denied(path):
            if path.name == RunTest.JUNE_P1:
                raise PermissionError(13, "denied", str(path))
            return real(path)

        with mock.patch.object(audit, "file_digest", denied):
            try:
                failed = audit.run(self.dir, plan)["comparisons"][0]["failed_checks"]
            except PermissionError:
                failed = "crashed"
        self.assertEqual(failed, [f"{RunTest.JUNE_P1}: cannot read file"])


class SecondReviewTest(RunCase):
    """Defects and test gaps found by the second review."""

    def test_a_missing_file_fails_its_own_comparison_and_keeps_the_other(self):
        plan = self.locked_plan()
        (self.dir / "FOIA_7a_FY2020_Present_asof_260630.csv").unlink()
        try:
            first, second = audit.run(self.dir, plan)["comparisons"]
        except FileNotFoundError:
            self.fail("the whole run was lost")
        self.assertEqual(first["classification"], "no_change_observed_in_available_window")
        self.assertEqual((second["classification"], second["failed_checks"]),
                         ("not_determinable", ["FOIA_7a_FY2020_Present_asof_260630.csv: missing file"]))

    def test_a_file_lost_after_hashing_fails_only_its_own_comparison(self):
        plan, name = self.locked_plan(), "FOIA_7a_FY2020_Present_asof_260930.csv"
        for stage in ("check_content", "match"):
            real = getattr(audit, stage)

            def lost(path, *arguments, real=real):
                if "FY2020" in path.name and (stage == "match" or path.name == name):
                    raise PermissionError(13, "denied", str(self.dir / name))
                return real(path, *arguments)

            with self.subTest(stage), mock.patch.object(audit, stage, lost):
                try:
                    first, second = audit.run(self.dir, plan)["comparisons"]
                except PermissionError:
                    self.fail("the whole run was lost")
                self.assertEqual((first["failed_checks"], second["failed_checks"]),
                                 ([], [f"{name}: cannot read file"]))

    def test_every_digest_is_checked_before_any_csv_is_parsed(self):
        plan, events = self.locked_plan(), []
        digest, rows = audit.file_digest, audit.read_rows
        with mock.patch.object(audit, "file_digest", lambda p: events.append(("hash", p.name)) or digest(p)), \
                mock.patch.object(audit, "read_rows", lambda p: events.append(("parse", p.name)) or rows(p)):
            audit.run(self.dir, plan)
        first_parse = [kind for kind, _ in events].index("parse")
        self.assertEqual({name for _, name in events[:first_parse]}, {name for _, _, name, _ in self.FILES})

    def test_a_term_with_thousands_of_digits_does_not_stop_the_run(self):
        for text, multiple in (("1" * 5000, False), ("12" + "0" * 5000, True), ("24.00", True), ("2.5E+1", False)):
            try:
                self.assertEqual(audit.multiple_of_twelve(Decimal(text)), multiple, text[:10])
            except ValueError:
                self.fail("integer conversion limit reached")

    def test_the_report_states_its_rules_and_what_suppression_does_not_cover(self):
        result = self.pair()
        control = PLAN["privacy"]["disclosure_control"]
        rules = result["rules"]["disclosure_control"]
        self.assertEqual(result["rules"]["coverage_minimum"], "0.8")
        for name in ("protected_blocks", "mandatory_exact_exceptions", "published_totals", "guarantee_scope",
                     "labels", "not_claimed"):
            self.assertEqual(rules[name], control[name], name)
        self.assertEqual((rules["proves"], rules["does_not_prove"]),
                         (control["witnesses"]["proves"], control["witnesses"]["does_not_prove"]))
        self.assertEqual(rules["withheld_positive_counts_below"], 10)
        self.assertEqual(rules["search_limits"], {"candidates_per_count": 2000,
                                                  "candidate": control["search_outcomes"]["budget"]["candidate"],
                                                  "budget_scope": control["search_outcomes"]["budget"]["scope"]})
        self.assertIn("checked against the finished report", rules["omitted_breakdowns"])
        self.assertIn("unprotected", rules["omitted_breakdowns"])
        self.assertIn("reason says why a breakdown was removed", rules["omitted_breakdowns"])
        self.assertFalse(hasattr(audit, "compare"))

    def test_a_clean_change_outranks_an_ambiguous_one(self):
        result = self.compare([loan(1), loan(2)], [loan(1, TermInMonths="84"), loan(2, TermInMonths="0")])
        self.assertEqual((result["changes"]["clean"]["count"], result["changes"]["ambiguous"],
                          result["classification"]), (1, 1, "evidence_of_post_origination_change"))

    def test_a_loan_already_charged_off_in_june_did_not_move(self):
        stay, move = cohort(20, LoanStatus="CHGOFF")[0], cohort(15, start=100)[0]
        later = stay + [dict(row, LoanStatus="CHGOFF") for row in move]
        contrast = self.compare(stay + move, later)["contrast"]
        self.assertEqual({k: v["qualifying"] for k, v in contrast.items()},
                         {"moved_to_charge_off": 15, "all_other": 20})

    def test_each_exit_date_has_its_own_table_for_the_earlier_snapshot(self):
        june = cohort(12, TermInMonths="12", ChargeOffDate="2021-02-10", PaidInFullDate="2025-02-10")[0]
        september = [dict(row, TermInMonths="120") for row in june]
        tables = self.compare(june, september)["tier_2"]
        shown = {side: {field: [label for label, count in gap["bins"].items() if count == 12]
                        for field, gap in tables[side]["exit_gap"].items()} for side in tables}
        # Only the earlier file is described, so no difference between snapshots is available.
        self.assertEqual(shown, {"earlier": {"ChargeOffDate": ["-1..1"], "PaidInFullDate": [">=13"]}})

    def test_a_small_not_computable_count_is_suppressed(self):
        rows = cohort(3, TermInMonths="0", ChargeOffDate="2021-02-10")[0]
        with mock.patch.object(sdc.Star, "accepted", lambda star: (None, ())):  # steps 1 to 11 alone
            gap = self.compare(rows, rows)["tier_2"]["earlier"]["exit_gap"]["ChargeOffDate"]
        self.assertEqual(gap["not_computable"], "suppressed")

    def test_keys_are_hmacs_under_the_fresh_salt(self):
        row, seen, salts = loan(), [], []
        parts = [row[name] for name in PLAN["key"]]
        self.assertEqual(audit.key_digest(row, b"salt"),
                         hmac.new(b"salt", json.dumps(parts).encode(), "sha256").digest())
        digest, token = audit.key_digest, audit.secrets.token_bytes
        with mock.patch.object(audit, "key_digest", lambda r, salt: seen.append(salt) or digest(r, salt)), \
                mock.patch.object(audit.secrets, "token_bytes", lambda n: salts.append(token(n)) or salts[-1]):
            self.pair()
        self.assertEqual(set(seen), set(salts))

    def test_a_decoding_error_does_not_carry_the_original_bytes(self):
        path = self.dir / "june.csv"
        self.write("june.csv", [loan(**CANARY)], JUNE)
        path.write_bytes(path.read_bytes().replace(b"HOLDINGS", b"\xff"))
        with self.assertRaises(audit.SourceError) as caught:
            list(audit.read_rows(path))
        self.assertNotIn("CANARY", "".join(traceback.format_exception(caught.exception)))
        self.assertTrue(caught.exception.__suppress_context__)


class ReportDisclosureTest(RunCase):
    def small_exceptions(self):
        """Every exact exception between one and nine, beside small subgroups that are not exceptions."""
        stable = cohort(40)[0]
        changed = [loan(100), loan(101)]
        ambiguous = [loan(200)]
        excluded = [loan(300, ApprovalDate=""), loan(301, FirstDisbursementDate="soon")]
        unreadable = [loan(400, GrossApproval=""), loan(401, InitialInterestRate="x")]
        small = cohort(3, start=500, LoanStatus="PIF", TermInMonths="0")[0]
        moved = cohort(20, start=600)[0]  # without them the contrast would follow from the clean total
        june = stable + changed + ambiguous + excluded + unreadable + small + moved
        september = (stable + [dict(changed[0], TermInMonths="84"),
                               dict(changed[1], TermInMonths="84", LoanStatus="CHGOFF")]
                     + [dict(row, LoanStatus="CHGOFF") for row in moved]
                     + [dict(row, TermInMonths="") for row in ambiguous] + excluded + unreadable + small)
        return self.compare(june, september)

    def test_exact_exceptions_and_denominators_are_published_beside_suppressed_subgroups(self):
        result = self.small_exceptions()
        self.assertEqual((result["changes"]["clean"]["count"], result["changes"]["ambiguous"]), (2, 1))
        self.assertEqual({k: v for k, v in result["earlier_rows"]["exclusions"].items() if v},
                         {"approval_date_missing": 1, "disbursement_date_invalid": 1, "amount_missing_or_invalid": 1})
        self.assertEqual(result["numeric_values"]["earlier"]["GrossApproval"], {"missing": 1, "invalid": 0})
        self.assertEqual(result["numeric_values"]["earlier"]["InitialInterestRate"], {"missing": 0, "invalid": 1})
        self.assertEqual((result["earlier_rows"]["total"], result["at_risk"]), (70, 68))
        pif = result["tier_2"]["earlier"]["term_shares"]["LoanStatus"]["PIF"]
        self.assertEqual((pif["rows"], pif["zero"]["count"]), ("suppressed", "suppressed"))

    def test_disclosure_control_changes_neither_the_counts_nor_the_outcome(self):
        controlled = self.small_exceptions()
        with mock.patch.object(sdc, "protect", lambda *a: sdc.Decisions(frozenset(), {}, {})):
            with self.assertRaises(sdc.PublicationError):  # the final gate refuses an uncontrolled report
                self.small_exceptions()
            with mock.patch.object(sdc, "read_publication", lambda *a: (sdc.IMPLICIT, {})):
                exact = self.small_exceptions()
        self.assertNotEqual(controlled["tier_2"], exact["tier_2"])
        same = ("classification", "reason", "at_risk", "earlier_rows", "later_rows", "changes", "numeric_values")
        self.assertEqual([controlled[name] for name in same], [exact[name] for name in same])
        self.assertEqual(controlled["coverage"]["overall"], exact["coverage"]["overall"])
        self.assertEqual(controlled["coverage"]["charged_off"]["indicator"],
                         exact["coverage"]["charged_off"]["indicator"])

    def test_a_stopped_search_is_published_as_omitted_and_says_nothing_else(self):
        def solver(*arguments):
            raise RuntimeError("SECRET 31337")

        output = io.StringIO()
        with mock.patch.object(sdc, "validate_witness", solver), contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(output):
            result = self.small_exceptions()
        omitted = {"status": "omitted", "reason": "search_incomplete"}
        self.assertEqual(result["tier_2"]["earlier"]["term_shares"]["LoanStatus"], omitted)
        control = result["disclosure_control"]
        self.assertEqual(sorted(control), ["unprotected"])
        self.assertLessEqual(set(control["unprotected"].values()), {"search_incomplete"})
        text = json.dumps(result)
        for forbidden in ("SECRET", "31337", "not_protectable", "witness"):
            self.assertNotIn(forbidden, text.replace(json.dumps(result["rules"]), ""))
        self.assertEqual(output.getvalue(), "")

    def test_no_second_table_is_ever_published(self):
        found, real = [], sdc.search

        def remember(*arguments, **keywords):
            outcome = real(*arguments, **keywords)
            found.append(outcome)
            return outcome

        with mock.patch.object(sdc, "search", remember):
            result = self.small_exceptions()
        self.assertTrue(any(witness for _, witness in found))
        self.assertEqual(sorted(result), [
            "at_risk", "changes", "classification", "contrast", "coverage", "disclosure_control", "earlier",
            "earlier_rows", "failed_checks", "id", "later", "later_rows", "numeric_values", "reason", "rules",
            "tier_2"])
        self.assertNotIn("witness", json.dumps({k: v for k, v in result.items() if k != "rules"}))


class RunReportTest(RunCase):
    def failed(self, part, value):
        """Both comparisons when something breaks while P1 is published."""
        plan, real, calls = self.locked_plan(), getattr(audit if hasattr(audit, part) else sdc, part), []

        def broken(*arguments, **keywords):
            calls.append(1)
            return value(real(*arguments, **keywords)) if len(calls) == 1 else real(*arguments, **keywords)

        with mock.patch.object(audit if hasattr(audit, part) else sdc, part, broken):
            try:
                return audit.run(self.dir, plan)["comparisons"]
            except sdc.PublicationError:
                self.fail("the whole run was lost")

    def test_a_failed_publication_check_costs_only_its_own_comparison(self):
        def unreadable(outcome):
            raise sdc.PublicationError("a published breakdown differs from the exact analysis")

        first, second = self.failed("read_publication", unreadable)
        # A software fault is not a finding about the data, so it leaves no class behind.
        self.assertEqual((first["classification"], first["reason"]), (None, None))
        self.assertEqual((first["publication_status"], first["publication_reason"], first["failed_checks"]),
                         ("withheld", "publication_check_failed",
                          ["a published breakdown differs from the exact analysis"]))
        self.assertEqual(sorted(first), ["classification", "earlier", "failed_checks", "id", "later",
                                         "publication_reason", "publication_status", "reason"])
        self.assertEqual((second["publication_status"], second["publication_reason"]), ("published", None))
        self.assertEqual((first["earlier"]["rows"], first["later"]["rows"]), (None, None))
        self.assertEqual((second["reason"], second["failed_checks"]), ("no_change", []))

    def test_a_comparison_published_under_another_id_is_refused(self):
        self.locked_plan()
        comparison = {"id": "P1", "earlier": self.write("june.csv", [loan()], JUNE),
                      "later": self.write("september.csv", [loan()], SEPTEMBER)}
        report = audit._compare(comparison, self.dir, PLAN)
        audit.check_sources(report, comparison)
        with self.assertRaises(sdc.PublicationError):
            audit.check_sources(dict(report, id="P2"), comparison)

    def test_the_source_entries_are_checked_against_the_plan_and_the_analysis(self):
        for change in ({"rows": 3}, {"file": "other.csv"}, {"as_of": "2026-07-01"}):
            with self.subTest(change):
                plan = self.locked_plan()

                def analyse(paths, entries, locked, real=audit.analyse, change=change):
                    result = real(paths, entries, locked)
                    if "FY2010" in paths[0].name:
                        entries[0].update(change)
                    return result

                with mock.patch.object(audit, "analyse", analyse):
                    first, second = audit.run(self.dir, plan)["comparisons"]
                self.assertEqual((first["publication_reason"], second["reason"]),
                                 ("publication_check_failed", "no_change"))

    def test_a_failed_input_check_still_has_its_locked_class_and_is_published(self):
        plan = self.locked_plan()
        (self.dir / RunTest.JUNE_P1).write_bytes(b"changed")
        first = audit.run(self.dir, plan)["comparisons"][0]
        self.assertEqual((first["classification"], first["reason"], first.get("publication_status")),
                         ("not_determinable", "input_check_failed", "published"))


class PlanAgreementTest(unittest.TestCase):
    """The code repeats the plan's vocabulary; this fails if the two drift apart."""

    def test_rule_constants_match_the_locked_plan(self):
        tier_2 = PLAN["tier_2"]
        self.assertEqual(
            (list(audit.KEY), list(audit.AMOUNTS), f"^{audit.NUMBER.pattern}$", list(audit.GROUPS),
             list(audit.TERM_CATEGORIES), list(audit.EXIT_DATES), list(audit.GAP_BINS)),
            (PLAN["key"], PLAN["numeric_equality"]["fields"], PLAN["numeric_equality"]["accepted_text"],
             tier_2["term_share_groups"], tier_2["term_shares"], tier_2["exit_dates"], tier_2["exit_gap_bins"]))
        control = PLAN["privacy"]["disclosure_control"]
        self.assertEqual(
            (list(sdc.TABLES) + list(sdc.EXITS) + [sdc.CONTRAST, sdc.COVERAGE], list(sdc.SIDES),
             [sdc.FOUND, sdc.UNIQUE, sdc.INCOMPLETE], sorted(sdc.REASONS.values()), audit.HIDDEN),
            (control["protected_blocks"], ["moved_to_charge_off", "all_other"],
             [key for key in control["search_outcomes"] if key not in ("fail_closed", "budget", "limits")],
             sorted(control["labels"]["omission_reasons"]), control["labels"]["withheld"]))
        self.assertIn(f"from 1 through {sdc.MINIMUM - 1}.", control["algorithm"][0])
        self.assertEqual(sdc.SEARCH_BUDGET, control["search_outcomes"]["budget"]["candidates"])
        self.assertEqual((sdc.FIRST_MOVES, sdc.SPREAD_MOVES),
                         (control["star_rule"]["moves"]["first"], control["star_rule"]["moves"]["spread"]))
        self.assertEqual(getattr(audit, "LOCK", None),
                         hashlib.sha256((ROOT / "benchmarks/sba_term_availability_plan.json").read_bytes()).hexdigest())


# Disclosure control. These helpers tally synthetic loans themselves, apart from the audit's code.

LS, RS = "term_shares.LoanStatus", "term_shares.RevolverStatus"
CO, PAID = "exit_gap.ChargeOffDate", "exit_gap.PaidInFullDate"
CONTRAST, COVER = "primary_contrast", "charged_off_coverage"
STATUSES = ("CANCLD", "CHGOFF", "COMMIT", "EXEMPT", "PIF", "missing", "other")
REVOLVERS = ("0", "1", "missing", "other")
COLUMNS_OF_TERM = ("missing", "zero", "invalid", "not a multiple of 12", "multiple of 12")
UNUSABLE = COLUMNS_OF_TERM[:3]
BINS = ("<=-13", "-12..-2", "-1..1", "2..12", ">=13", "not_computable")
SIDES = ("moved_to_charge_off", "all_other")
RULES = sdc.Rules(Fraction(4, 5), audit.classify, audit.share, audit.proportion)


def every_cell():
    """The protected cells in the plan's canonical order."""
    terms = [(table, label, column) for table, labels in ((LS, STATUSES), (RS, REVOLVERS))
             for label in labels for column in ("rows", *COLUMNS_OF_TERM)]
    exits = [(table, label, None) for table in (CO, PAID) for label in BINS]
    contrast = [(CONTRAST, side, column) for column in ("qualifying", "clean") for side in SIDES]
    return terms + exits + contrast + [(COVER, "denominator", None), (COVER, "numerator", None)]


def group(count, status="EXEMPT", revolver="0", term="multiple of 12", gap="-1..1", at_risk=True,
          qualifies=True, moved=False, clean=False, stray=None):
    """``count`` identical loans. ``stray`` is a charge-off date on loans that are not charged off."""
    return dict(count=count, status=status, revolver=revolver, term=term, gap=gap,
                at_risk=at_risk, qualifies=at_risk and qualifies, moved=moved, clean=clean, stray=stray)


def tally(*groups):
    totals = dict(file_rows=0, at_risk=0, qualifying=0, clean=0, ambiguous=0)
    cells = dict.fromkeys(every_cell(), 0)
    for loans in groups:
        n, status, term = loans["count"], loans["status"], loans["term"]
        totals["file_rows"] += n
        totals["at_risk"] += n * loans["at_risk"]
        totals["qualifying"] += n * loans["qualifies"]
        for table, label in ((LS, status), (RS, loans["revolver"])):
            cells[table, label, "rows"] += n
            cells[table, label, term] += n
        for table, exits_as in ((CO, "CHGOFF"), (PAID, "PIF")):
            if status == exits_as:
                cells[table, "not_computable" if term in UNUSABLE else loans["gap"], None] += n
        if loans["stray"]:
            cells[CO, loans["stray"], None] += n
        if loans["qualifies"]:
            side = SIDES[0] if loans["moved"] else SIDES[1]
            cells[CONTRAST, side, "qualifying"] += n
            cells[CONTRAST, side, "clean"] += n * loans["clean"]
            totals["clean"] += n * loans["clean"]
        if status == "CHGOFF":
            cells[COVER, "denominator", None] += n * loans["at_risk"]
            cells[COVER, "numerator", None] += n * loans["qualifies"]
    return totals, cells


def modelled(*groups):
    return sdc.model(*tally(*groups), RULES)


def suppressed(*groups):
    """The model and the cells withheld by steps 1 to 5."""
    report = modelled(*groups)
    return report, sdc.complement(report, sdc.primary(report))


class PrimarySuppressionTest(unittest.TestCase):
    def test_the_cells_follow_the_canonical_order_of_the_plan(self):
        order = PLAN["privacy"]["disclosure_control"]["order"]
        self.assertEqual((list(STATUSES), list(REVOLVERS), ["rows", *COLUMNS_OF_TERM], list(BINS)),
                         (order["LoanStatus"], order["RevolverStatus"], order["term"], order["exit_gap"]))
        self.assertEqual(list(sdc.CELLS), every_cell())

    def test_exactly_the_counts_from_one_through_nine_are_withheld_first(self):
        for value in (0, 1, 9, 10, 11):
            report = modelled(group(100), group(value, status="PIF"))
            hidden = sdc.primary(report)
            for key in ((LS, "PIF", "rows"), (LS, "PIF", "multiple of 12"), (PAID, "-1..1", None)):
                with self.subTest(value=value, key=key):
                    self.assertEqual(key in hidden, 0 < value < 10)
            self.assertNotIn((LS, "EXEMPT", "rows"), hidden)


class ComplementaryTest(unittest.TestCase):
    def assert_withheld(self, withheld, *keys):
        for key in keys:
            self.assertIn(key, withheld)

    def companions(self, withheld, keys, target):
        return [key for key in keys if key != target and key in withheld]

    def test_a_count_cannot_be_taken_from_its_row_total(self):
        _, withheld = suppressed(group(100), group(40, status="PIF"), group(3, status="PIF", term="zero"))
        target, row = (LS, "PIF", "zero"), [(LS, "PIF", c) for c in COLUMNS_OF_TERM]
        self.assert_withheld(withheld, target)
        self.assertTrue(self.companions(withheld, row, target))

    def test_a_column_with_too_few_loans_is_withheld_completely(self):
        _, withheld = suppressed(group(100), group(40, status="PIF"), group(3, status="PIF", term="zero"))
        self.assert_withheld(withheld, *[(table, label, "zero") for table, labels in ((LS, STATUSES),
                             (RS, REVOLVERS)) for label in labels])

    def test_a_count_cannot_be_taken_from_its_column_total(self):
        report, withheld = suppressed(group(100), group(40, status="PIF"), group(20, status="COMMIT", term="zero"),
                                      group(3, status="PIF", term="zero"))
        target, column = (LS, "PIF", "zero"), [(LS, label, "zero") for label in STATUSES]
        self.assertTrue(self.companions(withheld, column, target))
        self.assertGreaterEqual(sum(report.cells[key] for key in column if key in withheld), 10)

    def test_an_overlapping_table_cannot_supply_a_column_total(self):
        _, withheld = suppressed(group(100), group(40, status="PIF"), group(30, revolver="1"),
                                 group(3, status="PIF", revolver="1", term="zero"))
        for table, labels, target in ((LS, STATUSES, (LS, "PIF", "zero")),
                                      (RS, REVOLVERS, (RS, "1", "zero"))):
            self.assert_withheld(withheld, target)
            self.assertTrue(self.companions(withheld, [(table, label, "zero") for label in labels], target))

    def test_hidden_charged_off_rows_also_hide_the_coverage_counts(self):
        report, withheld = suppressed(group(100), group(3, status="CANCLD"), group(12, status="CHGOFF"),
                                      group(20, status="COMMIT"), group(20, status="PIF"),
                                      group(20, status="missing"), group(20, status="other"))
        self.assert_withheld(withheld, (LS, "CHGOFF", "rows"), (COVER, "denominator", None),
                             (COVER, "numerator", None))
        self.assertEqual(report.cells[COVER, "denominator", None], 12)

    def test_an_exit_cell_that_repeats_hidden_terms_is_hidden_with_them(self):
        _, withheld = suppressed(group(100), group(40, status="CHGOFF"),
                                 group(3, status="CHGOFF", term="zero"))
        self.assert_withheld(withheld, (CO, "not_computable", None), (LS, "CHGOFF", "zero"))
        self.assertTrue(self.companions(withheld, [(CO, label, None) for label in BINS],
                                        (CO, "not_computable", None)))

    def test_counts_that_sum_to_an_exact_exception_are_withheld_together(self):
        report, withheld = suppressed(group(19), group(1, clean=True), group(20, moved=True),
                                      group(2, moved=True, clean=True))
        self.assertEqual(report.totals["clean"], 3)  # published exactly
        self.assert_withheld(withheld, (CONTRAST, SIDES[0], "clean"), (CONTRAST, SIDES[1], "clean"))
        self.assertNotIn((CONTRAST, SIDES[0], "qualifying"), withheld)

    def test_a_small_contrast_side_withholds_the_whole_contrast(self):
        _, withheld = suppressed(group(40), group(3, moved=True))
        self.assert_withheld(withheld, *[(CONTRAST, s, c) for s in SIDES for c in ("qualifying", "clean")])

    def test_a_withheld_group_takes_its_term_counts_including_zeros(self):
        _, withheld = suppressed(group(100), group(3, status="PIF"))
        self.assert_withheld(withheld, *[(LS, "PIF", c) for c in ("rows", *COLUMNS_OF_TERM)])

    def test_the_counts_themselves_are_never_altered(self):
        report = modelled(group(100), group(3, status="PIF", term="zero", clean=False))
        before = dict(report.cells), dict(report.totals)
        sdc.complement(report, sdc.primary(report))
        self.assertEqual((report.cells, report.totals), before)


def shifted(report, *changes):
    """The exact cells with some counts moved, as a candidate second table."""
    cells = dict(report.cells)
    for key, delta in changes:
        cells[key] += delta
    return cells


class PublicationTest(unittest.TestCase):
    def test_withheld_counts_and_everything_derived_from_them_read_suppressed(self):
        report, withheld = suppressed(group(100), group(40, status="PIF"), group(3, status="PIF", term="zero"))
        view = sdc.publish(report, report.cells, withheld, {})
        pif = view["term_shares"]["LoanStatus"]["PIF"]
        self.assertEqual((pif["rows"], pif["zero"]), (43, {"count": "suppressed", "share": None}))
        self.assertEqual(view["term_shares"]["LoanStatus"]["EXEMPT"]["rows"], 100)
        self.assertNotIn("multiple of 12", pif)

    def test_an_omitted_block_carries_only_its_reason(self):
        report = modelled(group(100), group(30, status="CHGOFF"))
        view = sdc.publish(report, report.cells, set(),
                           {LS: "search_incomplete", CO: "not_protectable", COVER: "search_incomplete"})
        self.assertEqual(view["term_shares"]["LoanStatus"], {"status": "omitted", "reason": "search_incomplete"})
        self.assertEqual(view["exit_gap"]["ChargeOffDate"], {"status": "omitted", "reason": "not_protectable"})
        self.assertEqual(view["charged_off"], {"status": "omitted", "reason": "search_incomplete"})

    def test_the_coverage_indicator_is_published_with_the_counts(self):
        for kept, expected in ((24, "meets"), (23, "below"), (0, "below")):
            report = modelled(group(100), group(kept, status="CHGOFF"),
                              group(30 - kept, status="CHGOFF", qualifies=False))
            self.assertEqual(sdc.publish(report, report.cells, set(), {})["charged_off"]["indicator"], expected)
        report = modelled(group(100))
        self.assertEqual(sdc.publish(report, report.cells, set(), {})["charged_off"]["indicator"], "skipped")


def unprotected(totals, cells, withheld):
    """Broken suppression rules in a set of withheld cells, listed here without the audit's lines or equations."""
    hidden, broken = set(withheld), []
    lines, equations = [], []
    for table, labels in ((LS, STATUSES), (RS, REVOLVERS)):
        rows = [(table, label, "rows") for label in labels]
        lines.append(rows)
        equations.append(rows)
        lines += [[(table, label, column) for label in labels] for column in COLUMNS_OF_TERM]
        for label in labels:
            terms = [(table, label, column) for column in COLUMNS_OF_TERM]
            lines.append(terms)
            equations.append([*terms, (table, label, "rows")])
            if (table, label, "rows") in hidden and not set(terms) <= hidden:
                broken.append(("terms of a withheld group", table, label))
    equations += [[(LS, a, c) for a in STATUSES] + [(RS, b, c) for b in REVOLVERS] for c in COLUMNS_OF_TERM]
    for table, status in ((CO, "CHGOFF"), (PAID, "PIF")):
        bins = [(table, label, None) for label in BINS]
        lines.append(bins)
        for exits, group_cells in ((bins, [(LS, status, "rows")]), (bins[-1:], [(LS, status, c) for c in UNUSABLE])):
            if sum(cells[k] for k in exits) == sum(cells[k] for k in group_cells):
                equations.append(exits + group_cells)
    for column in ("qualifying", "clean"):
        lines.append([(CONTRAST, side, column) for side in SIDES])
        equations.append(lines[-1])
    for line in lines:
        inside = [k for k in line if k in hidden]
        if (any(cells[k] for k in inside) and len(inside) < len(line)
                and (len(inside) < 2 or sum(cells[k] for k in inside) < 10)):
            broken.append(("line", line[0], line[-1]))
    broken += [("equation", e[0], e[-1]) for e in equations if len(e) > 1 and len(hidden & set(e)) == 1]
    return broken


class SuppressionRulesTest(unittest.TestCase):
    def test_random_reports_break_no_line_link_or_dependency_rule(self):
        chance = random.Random(31)
        for case in range(600):
            totals, cells = tally(*random_loans(chance, small=case % 2 == 0))
            report = sdc.model(totals, cells, RULES)
            with self.subTest(case=case):
                self.assertEqual(unprotected(totals, cells, sdc.complement(report, sdc.primary(report))), [])

    def test_one_large_withheld_count_is_not_enough_for_a_line(self):
        totals, cells = tally(group(20, term="zero"), group(30, status="PIF", term="zero"), group(100))
        report = sdc.model(totals, cells, RULES)
        start = {(LS, "EXEMPT", "zero"), (RS, "0", "zero")}
        withheld = sdc.complement(report, start)
        column = [(LS, label, "zero") for label in STATUSES]
        self.assertGreater(len(withheld.intersection(column)), 1)
        self.assertEqual(unprotected(totals, cells, withheld), [])

    def test_a_withheld_group_takes_every_term_count_with_it(self):
        withheld = {(LS, "PIF", "rows")}
        sdc.dependents(withheld)
        self.assertEqual(withheld, {(LS, "PIF", column) for column in ("rows", *COLUMNS_OF_TERM)})

    def test_companions_are_chosen_smallest_first_with_row_totals_last(self):
        report = modelled(group(50, term="zero"), group(30, status="PIF"), group(50, status="COMMIT", term="zero"))
        order = sdc.smallest(report)
        self.assertEqual(min([(LS, "PIF", "rows"), (LS, "EXEMPT", "zero")], key=order), (LS, "EXEMPT", "zero"))
        self.assertEqual(min([(LS, "EXEMPT", "zero"), (LS, "COMMIT", "zero")], key=order), (LS, "COMMIT", "zero"))
        self.assertEqual(min([(LS, "EXEMPT", "zero"), (LS, "PIF", "zero")], key=order), (LS, "PIF", "zero"))

    def test_a_share_is_withheld_when_either_of_its_counts_is(self):
        report = modelled(group(100), group(30, status="CHGOFF", term="zero"))
        rows_only = {(LS, "CHGOFF", "rows"), (COVER, "denominator", None)}
        view = sdc.publish(report, report.cells, rows_only, {})
        self.assertIsNone(view["term_shares"]["LoanStatus"]["CHGOFF"]["zero"]["share"])
        self.assertIsNone(view["charged_off"]["share"])


class CanonicalOrderTest(unittest.TestCase):
    """Ties and companions depend on the order lines and equations are visited in."""

    def setUp(self):
        self.report = modelled(group(100), group(30, status="CHGOFF"), group(30, status="PIF"))

    def test_lines_are_visited_block_by_block(self):
        term_columns = self.report.lines[2:12]  # after the two lines of group rows
        self.assertEqual([(line[0][0], line[0][2]) for line in term_columns],
                         [(table, column) for table in (LS, RS) for column in COLUMNS_OF_TERM])

    def test_equations_follow_the_order_the_plan_lists_them_in(self):
        def kind(members):
            tables, columns = {key[0] for key in members}, {key[2] for key in members}
            if tables == {CONTRAST}:
                return "contrast"
            if tables & {CO, PAID}:
                return "exit"
            if tables == {LS, RS}:
                return "both tables"
            return "group rows" if columns == {"rows"} else "terms of a group"

        kinds = [kind(members) for members, _ in self.report.equations]
        self.assertEqual([name for name, _ in itertools.groupby(kinds)],
                         ["group rows", "terms of a group", "both tables", "exit", "contrast"])


class SecondTableRulesTest(unittest.TestCase):
    """With every cell withheld, only the equations themselves can reject a second table."""

    def setUp(self):
        self.report = modelled(group(100), group(30, status="PIF", term="zero"), group(20, revolver="1"))

    def accepted(self, *changes):
        return sdc.validate_witness(self.report, set(sdc.CELLS), {}, shifted(self.report, *changes),
                                    changes[0][0])

    def test_group_rows_still_total_the_file(self):
        self.assertFalse(self.accepted(*[((table, label, column), 1) for table, label in ((LS, "EXEMPT"), (RS, "0"))
                                         for column in ("rows", "multiple of 12")]))

    def test_the_two_term_tables_still_agree(self):
        self.assertFalse(self.accepted(((LS, "EXEMPT", "zero"), 1), ((LS, "EXEMPT", "multiple of 12"), -1)))

    def test_term_counts_still_total_their_group(self):
        self.assertFalse(self.accepted(((LS, "EXEMPT", "zero"), 1), ((LS, "PIF", "zero"), -1),
                                       ((LS, "EXEMPT", "not a multiple of 12"), 0)))


    def test_an_exit_table_never_holds_more_loans_than_the_file(self):
        self.report = modelled(group(12, stray="-1..1"), group(5, stray="2..12"))
        for extra, expected in ((0, True), (1, False)):  # all 17 loans already have a charge-off date
            self.assertEqual(self.accepted(((CO, ">=13", None), 5), ((CO, "-1..1", None), extra - 5)), expected)


class LockedExchangesTest(unittest.TestCase):
    def offered(self, move):
        report = modelled(group(100), group(30, status="CHGOFF"), group(30, status="PIF"))
        target = next(iter(move))
        self.assertIn(move, list(sdc.exchanges(set(sdc.CELLS), target)))

    def test_one_loan_of_the_same_term_type_between_two_groups(self):
        self.offered({(LS, "COMMIT", "rows"): -1, (LS, "COMMIT", "zero"): -1,
                      (LS, "EXEMPT", "rows"): 1, (LS, "EXEMPT", "zero"): 1})

    def test_two_groups_trade_one_loan_between_two_term_types(self):
        self.offered({(LS, "EXEMPT", "zero"): -1, (LS, "EXEMPT", "missing"): 1,
                      (LS, "COMMIT", "missing"): -1, (LS, "COMMIT", "zero"): 1})

    def test_one_loan_changes_term_type_in_both_tables(self):
        self.offered({(LS, "EXEMPT", "zero"): -1, (LS, "EXEMPT", "multiple of 12"): 1,
                      (RS, "0", "zero"): -1, (RS, "0", "multiple of 12"): 1})

    def test_one_loan_moves_between_two_exit_cells(self):
        self.offered({(CO, "-1..1", None): -1, (CO, "2..12", None): 1})

    def test_numerator_denominator_or_both_change_by_one(self):
        for d, n in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1)):
            move = {key: change for key, change in (((COVER, "denominator", None), d),
                                                    ((COVER, "numerator", None), n)) if change}
            self.offered(move)

    def test_a_qualifying_loan_a_clean_change_or_both_change_sides(self):
        for columns in (("qualifying",), ("clean",), ("qualifying", "clean")):
            for giver, taker in (SIDES, SIDES[::-1]):
                self.offered({(CONTRAST, side, column): change for column in columns
                              for side, change in ((giver, -1), (taker, 1))})

    def test_charged_off_rows_take_their_exit_and_coverage_cells_along(self):
        self.offered({(LS, "CHGOFF", "rows"): -1, (LS, "CHGOFF", "multiple of 12"): -1,
                      (LS, "EXEMPT", "rows"): 1, (LS, "EXEMPT", "multiple of 12"): 1,
                      (CO, "-1..1", None): -1, (COVER, "denominator", None): -1, (COVER, "numerator", None): -1})

    def test_a_change_of_usability_moves_the_not_computable_count(self):
        self.offered({(LS, "CHGOFF", "zero"): -1, (LS, "CHGOFF", "multiple of 12"): 1,
                      (LS, "EXEMPT", "multiple of 12"): -1, (LS, "EXEMPT", "zero"): 1,
                      (CO, "not_computable", None): -1, (CO, "-1..1", None): 1})


class WitnessValidationTest(unittest.TestCase):
    MOVED, OTHER = (CONTRAST, SIDES[0], "clean"), (CONTRAST, SIDES[1], "clean")

    def setUp(self):
        self.report, self.withheld = suppressed(group(19), group(1, clean=True), group(20, moved=True),
                                                group(2, moved=True, clean=True))
        self.witness = shifted(self.report, (self.OTHER, 1), (self.MOVED, -1))

    def valid(self, witness, target=None, report=None, withheld=None):
        return sdc.validate_witness(report or self.report, withheld or self.withheld, {}, witness,
                                    target or self.OTHER)

    def test_a_feasible_second_table_is_accepted(self):
        self.assertTrue(self.valid(self.witness))
        self.assertEqual(sdc.publish(self.report, self.witness, self.withheld, {}),
                         sdc.publish(self.report, self.report.cells, self.withheld, {}))

    def test_a_table_that_does_not_differ_at_the_target_is_rejected(self):
        self.assertFalse(self.valid(dict(self.report.cells)))
        self.assertFalse(self.valid(self.witness, target=(LS, "EXEMPT", "rows")))

    def test_an_exact_exception_or_published_total_cannot_change(self):
        self.assertFalse(self.valid(shifted(self.report, (self.OTHER, 1))))  # one more clean change in all
        qualifying = (CONTRAST, SIDES[1], "qualifying")
        self.assertFalse(self.valid(shifted(self.report, (qualifying, 1)), target=qualifying,
                                    withheld=self.withheld | {qualifying}))

    def test_printed_cells_and_whole_non_negative_counts_are_required(self):
        printed = (CONTRAST, SIDES[0], "qualifying")
        self.assertFalse(self.valid(shifted(self.report, (self.OTHER, 1), (self.MOVED, -1),
                                            (printed, 1), ((CONTRAST, SIDES[1], "qualifying"), -1))))
        self.assertFalse(self.valid(shifted(self.report, (self.OTHER, 3), (self.MOVED, -3))))  # below zero
        self.assertFalse(self.valid(shifted(self.report, (self.OTHER, 0.5), (self.MOVED, -0.5))))
        partial = dict(self.witness)
        del partial[printed]
        self.assertFalse(self.valid(partial))

    def coverage_case(self, rules=RULES):
        """Five charged-off loans, four of them qualifying: exactly the minimum coverage."""
        report = sdc.model(*tally(group(100), group(20, qualifies=False), group(4, status="CHGOFF"),
                                  group(1, status="CHGOFF", qualifies=False)), rules)
        return report, sdc.complement(report, sdc.primary(report))

    def test_a_table_that_changes_the_published_indicator_is_rejected(self):
        report, withheld = self.coverage_case()
        numerator = (COVER, "numerator", None)
        self.assertFalse(self.valid(shifted(report, (numerator, -1)), numerator, report, withheld))
        self.assertTrue(self.valid(shifted(report, (numerator, 1)), numerator, report, withheld))

    def test_a_table_that_changes_the_class_or_reason_is_rejected(self):
        rules = RULES._replace(classify=lambda found, minimum: ("x", str(found["qualifying_charged_off"])))
        report, withheld = self.coverage_case(rules)
        numerator = (COVER, "numerator", None)
        self.assertFalse(self.valid(shifted(report, (numerator, 1)), numerator, report, withheld))

    def test_the_exact_counts_always_satisfy_the_model(self):
        report, withheld = self.coverage_case()
        self.assertTrue(sdc.feasible(report, report.cells, {}))


def rechecked(totals, exact, witness, withheld, target, omitted=()):
    """Reasons a second table is not a witness, worked out here without the audit's own constraint code."""
    wrong = []
    need = lambda truth, reason: truth or wrong.append(reason)
    need(witness[target] != exact[target], "target unchanged")
    need(all(isinstance(n, int) and n >= 0 for n in witness.values()), "not whole counts")
    need(all(witness[k] == n for k, n in exact.items() if k not in withheld and k[2] != "multiple of 12"),
         "printed cell changed")
    for table, labels in ((LS, STATUSES), (RS, REVOLVERS)):
        need(sum(witness[table, label, "rows"] for label in labels) == totals["file_rows"], "file rows")
        for label in labels:
            need(sum(witness[table, label, c] for c in COLUMNS_OF_TERM) == witness[table, label, "rows"], "row")
    for column in COLUMNS_OF_TERM:
        need(sum(witness[LS, label, column] for label in STATUSES)
             == sum(witness[RS, label, column] for label in REVOLVERS), "tables disagree")
    for table, status in ((CO, "CHGOFF"), (PAID, "PIF")):
        for relation in (lambda c: sum(c[table, label, None] for label in BINS) == c[LS, status, "rows"],
                         lambda c: c[table, "not_computable", None] == sum(c[LS, status, x] for x in UNUSABLE)):
            need(relation(witness) == relation(exact), "published relation")
        need(sum(witness[table, label, None] for label in BINS) <= totals["file_rows"], "more exits than loans")
    for column, total in (("qualifying", "qualifying"), ("clean", "clean")):
        need(sum(witness[CONTRAST, side, column] for side in SIDES) == totals[total], "contrast total")
    for side in SIDES:
        need(witness[CONTRAST, side, "clean"] <= witness[CONTRAST, side, "qualifying"], "clean over loans")
    den, num = witness[COVER, "denominator", None], witness[COVER, "numerator", None]
    rows = witness[LS, "CHGOFF", "rows"]
    need(num <= den <= rows, "coverage order")
    need(rows - den <= totals["file_rows"] - totals["at_risk"], "not at risk")
    need(den - num <= totals["at_risk"] - totals["qualifying"], "excluded")
    need(witness[CONTRAST, SIDES[0], "qualifying"] + num <= totals["qualifying"], "moved")
    need(totals["clean"] <= sum(witness[LS, label, c] for label in STATUSES
                                for c in COLUMNS_OF_TERM if c not in UNUSABLE), "usable terms")

    def answer(cells):
        d, n = cells[COVER, "denominator", None], cells[COVER, "numerator", None]
        found = dict(totals, qualifying_charged_off=n, at_risk_charged_off=d)
        indicator = None if COVER in omitted else "skipped" if not d else 5 * n < 4 * d  # omitted: not published
        return audit.classify(found, Fraction(4, 5)), indicator

    need(answer(witness) == answer(exact), "class or indicator")
    return wrong


# Synthetic reports in which every withheld count has a second table one exchange away.
EXCHANGEABLE = {
    "small group": [group(100), group(3, status="PIF")],
    "charged-off unusable terms": [group(100), group(40, status="CHGOFF"), group(3, status="CHGOFF", term="zero")],
    "both exit tables": [group(100), group(12, status="CHGOFF", gap="<=-13"), group(3, status="CHGOFF", gap="2..12"),
                         group(30, status="PIF", gap=">=13"), group(2, status="PIF", gap="-1..1")],
    "coverage": [group(100), group(20, qualifies=False), group(4, status="CHGOFF"),
                 group(1, status="CHGOFF", qualifies=False)],
    "contrast": [group(19), group(1, clean=True), group(20, moved=True), group(2, moved=True, clean=True)],
    "mixed": [group(200), group(30, revolver="1", term="not a multiple of 12"), group(7, status="PIF", revolver="1"),
              group(2, status="CANCLD", term="missing"), group(25, status="COMMIT", term="invalid"),
              group(4, status="other", revolver="other"), group(15, status="CHGOFF", revolver="missing")],
}


class ExchangeSearchTest(unittest.TestCase):
    def positive(self, report, withheld):
        return [key for key in sdc.CELLS if key in withheld and report.cells[key]]

    def test_every_withheld_count_has_a_second_table_that_an_independent_check_accepts(self):
        for name, groups in EXCHANGEABLE.items():
            report, withheld = suppressed(*groups)
            self.assertTrue(self.positive(report, withheld), name)
            for target in self.positive(report, withheld):
                with self.subTest(name, target=target):
                    outcome, witness = sdc.search(report, withheld, {}, target, sdc.Budget())
                    self.assertEqual(outcome, "witness_found")
                    self.assertEqual(rechecked(*tally(*groups), witness, withheld, target), [])

    def test_the_same_counts_give_the_same_candidates_in_the_same_order(self):
        runs = []
        for groups in (EXCHANGEABLE["mixed"], EXCHANGEABLE["mixed"][::-1]):
            report, withheld = suppressed(*groups)
            target = self.positive(report, withheld)[0]
            runs.append((list(sdc.exchanges(withheld, target)),
                         sdc.search(report, withheld, {}, target, sdc.Budget())))
        self.assertTrue(runs[0][0])
        self.assertEqual(runs[0], runs[1])

    def test_an_exchange_only_moves_cells_that_are_not_printed(self):
        report, withheld = suppressed(*EXCHANGEABLE["both exit tables"])
        target = self.positive(report, withheld)[0]
        candidates = list(sdc.exchanges(withheld, target))
        self.assertTrue(candidates)
        for delta in candidates:
            self.assertIn(target, delta)
            self.assertTrue(all(delta.values()))
            self.assertLessEqual(set(delta), withheld | {k for k in sdc.CELLS if k[2] == "multiple of 12"})


class ExhaustiveProofTest(unittest.TestCase):
    TRIANGLE = [({"x": 1, "y": 1}, 2), ({"x": 1, "z": 1}, 2), ({"y": 1, "z": 1}, 2)]
    ANY = dict.fromkeys("xyz", (0, 5))

    def test_coinciding_bounds_prove_a_count(self):
        self.assertTrue(sdc.proven_unique([({"x": 1, "y": 1}, 5)], [({"x": 1}, 0)], dict.fromkeys("xy", (0, 9)),
                                          "y", 5, sdc.Budget()))

    def test_complete_enumeration_proves_what_bounds_cannot(self):
        with mock.patch.object(sdc, "SEARCH_BUDGET", 100):
            self.assertTrue(sdc.proven_unique(self.TRIANGLE, [], self.ANY, "x", 1, sdc.Budget()))

    def test_a_domain_over_the_limit_proves_nothing(self):
        with mock.patch.object(sdc, "SEARCH_BUDGET", 26):  # the bounds leave 3 * 3 * 3 tables
            self.assertFalse(sdc.proven_unique(self.TRIANGLE, [], self.ANY, "x", 1, sdc.Budget()))
        with mock.patch.object(sdc, "SEARCH_BUDGET", 27):
            self.assertTrue(sdc.proven_unique(self.TRIANGLE, [], self.ANY, "x", 1, sdc.Budget()))

    def test_a_proof_agrees_with_brute_force_on_random_small_systems(self):
        chance, outcomes = random.Random(7), set()
        for case in range(600):
            names = "abcd"[:chance.randint(2, 4)]
            truth = {name: chance.randint(0, 4) for name in names}

            def constraint():
                members = {name: chance.choice((1, 1, -1)) for name in chance.sample(names, chance.randint(1, len(names)))}
                return members, sum(factor * truth[name] for name, factor in members.items())

            equations = [constraint() for _ in range(chance.randint(0, 3))]
            limits = [(m, v + chance.randint(0, 2)) for m, v in (constraint() for _ in range(chance.randint(0, 3)))]
            total = lambda table, members: sum(factor * table[name] for name, factor in members.items())
            feasible = [table for table in (dict(zip(names, values)) for values in
                                            itertools.product(range(7), repeat=len(names)))
                        if all(total(table, m) == v for m, v in equations)
                        and all(total(table, m) <= v for m, v in limits)]
            target = names[0]
            expected = {table[target] for table in feasible} == {truth[target]}
            # Completeness is the subject here, so the budget must cover all 7 ** 4 tables.
            with self.subTest(case=case), mock.patch.object(sdc, "SEARCH_BUDGET", 7 ** 4):
                self.assertEqual(sdc.proven_unique(equations, limits, dict.fromkeys(names, (0, 6)), target,
                                                   truth[target], sdc.Budget()), expected)
            outcomes.add(expected)
        self.assertEqual(outcomes, {True, False})

    def test_a_count_fixed_by_the_published_values_is_reported_as_such(self):
        # No loan moved to charge-off, so all five clean changes are on the other side.
        report, withheld = suppressed(group(30), group(5, clean=True))
        target = (CONTRAST, SIDES[1], "clean")
        self.assertIn(target, withheld)
        self.assertEqual(sdc.search(report, withheld, {}, target, sdc.Budget()), ("exhaustive_no_witness", None))

    def test_the_published_indicator_can_fix_a_count(self):
        # One qualifying loan, charged off: coverage of the charged-off loans reads "meets".
        report, withheld = suppressed(group(1, status="CHGOFF"), group(30, qualifies=False))
        target = (CONTRAST, SIDES[1], "qualifying")
        self.assertEqual(sdc.search(report, withheld, {}, target, sdc.Budget())[0], "exhaustive_no_witness")
        self.assertNotEqual(sdc.search(report, withheld, {COVER: "search_incomplete"}, target, sdc.Budget())[0],
                            "exhaustive_no_witness")


class IncompleteSearchTest(unittest.TestCase):
    """Anything short of a witness or a proof is unknown, never proof of uniqueness."""

    INCOMPLETE = ("search_incomplete", None)

    def setUp(self):
        self.report, self.withheld = suppressed(group(100), group(3, status="PIF"))
        self.target = (LS, "PIF", "rows")

    def search(self, **arguments):
        try:
            return sdc.search(self.report, self.withheld, {}, self.target, sdc.Budget(), **arguments)
        except Exception as error:
            self.fail(f"the search did not fail closed: {type(error).__name__}")

    def first_valid(self):
        for number, delta in enumerate(sdc.exchanges(self.withheld, self.target), 1):
            witness = shifted(self.report, *delta.items())
            if sdc.validate_witness(self.report, self.withheld, {}, witness, self.target):
                return number

    def test_the_budget_counts_candidate_tables(self):
        needed = self.first_valid()
        self.assertGreater(needed, 1)
        with mock.patch.object(sdc, "SEARCH_BUDGET", needed):
            self.assertEqual(self.search()[0], "witness_found")
        with mock.patch.object(sdc, "SEARCH_BUDGET", needed - 1):
            self.assertEqual(self.search(), self.INCOMPLETE)

    def test_an_exhausted_budget_is_never_followed_by_a_proof(self):
        report, withheld = suppressed(group(30), group(5, clean=True))
        target = (CONTRAST, SIDES[1], "clean")
        with mock.patch.object(sdc, "SEARCH_BUDGET", 0):
            self.assertEqual(sdc.search(report, withheld, {}, target, sdc.Budget()), self.INCOMPLETE)

    def test_a_passed_time_limit_is_never_a_search_outcome(self):
        with self.assertRaises(sdc.TimeLimitReached), sdc.time_limit(-1):
            sdc.search(self.report, self.withheld, {}, self.target, sdc.Budget())
        with sdc.time_limit(60):
            self.assertEqual(self.search()[0], "witness_found")

    def test_a_failure_anywhere_in_the_solver_fails_closed(self):
        for part in ("exchanges", "validate_witness", "proven_unique"):
            broken = mock.Mock(side_effect=RuntimeError("secret count 3"))
            nothing = mock.patch.object(sdc, "exchanges", lambda *a: iter(())) if part == "proven_unique" \
                else contextlib.nullcontext()  # the proof is only reached once no exchange is left
            with self.subTest(part), nothing, mock.patch.object(sdc, part, broken):
                self.assertEqual(self.search(), self.INCOMPLETE)

    def test_invalid_candidates_do_not_become_a_witness(self):
        cases = {"unknown cell": [{("nowhere", "x", None): 1}], "below zero": [{self.target: -4}],
                 "breaks a row": [{self.target: 1}], "no change": [{}]}
        for name, candidates in cases.items():
            with self.subTest(name), mock.patch.object(sdc, "exchanges", lambda *a, c=candidates: iter(c)):
                self.assertEqual(self.search(), self.INCOMPLETE)

    def test_no_witness_without_a_proof_is_incomplete(self):
        with mock.patch.object(sdc, "exchanges", lambda *a: iter(())):
            self.assertEqual(self.search(), self.INCOMPLETE)
        with mock.patch.object(sdc, "validate_witness", lambda *a: False):
            self.assertEqual(self.search(), self.INCOMPLETE)


def random_loans(chance, small):
    """Synthetic loans with every label, unusable terms, stray exit dates and single loans."""
    groups = []
    for _ in range(chance.randint(1, 6) if small else chance.randint(4, 16)):
        status, term = chance.choice(STATUSES), chance.choice((*COLUMNS_OF_TERM, *["multiple of 12"] * 3))
        qualifies = chance.random() < 0.85
        groups.append(group(
            chance.choice((1, 1, 2, 3, 5, 9, 10, 11) if small else (1, 4, 9, 10, 25, 80, 300)),
            status=status, revolver=chance.choice(REVOLVERS), term=term, gap=chance.choice(BINS),
            at_risk=chance.random() < 0.85, qualifies=qualifies,
            moved=status != "CHGOFF" and chance.random() < 0.15, clean=term not in UNUSABLE and chance.random() < 0.2,
            stray=chance.choice(BINS) if chance.random() < 0.05 else None))
    for loans in groups:
        loans["moved"] &= loans["qualifies"]
        loans["clean"] &= loans["qualifies"]
    return groups


class ProtectTest(unittest.TestCase):
    CHGOFF_ROWS, TARGET = (LS, "CHGOFF", "rows"), (LS, "PIF", "rows")
    FILLED = [group(100), group(50, status="COMMIT"), group(40, status="CANCLD"), group(12, status="CHGOFF"),
              group(3, status="PIF"), group(11, status="other"), group(13, status="missing")]

    def assert_protected(self, groups, decisions):
        """Every withheld positive count outside an omitted block has an independently accepted second table."""
        totals, cells = tally(*groups)
        report = sdc.model(totals, cells, RULES)
        for target in every_cell():
            if target in decisions.withheld and cells[target] and target[0] not in decisions.omitted:
                outcome, witness = sdc.search(report, decisions.withheld, decisions.omitted, target, sdc.Budget())
                self.assertEqual(outcome, "witness_found", target)
                self.assertEqual(rechecked(totals, cells, witness, decisions.withheld, target, decisions.omitted),
                                 [], target)

    def test_small_counts_end_up_withheld_with_a_second_table_each(self):
        for name, groups in EXCHANGEABLE.items():
            with self.subTest(name):
                report = modelled(*groups)
                decisions = sdc.protect(report)
                self.assertLessEqual({k for k in every_cell() if 0 < report.cells[k] < 10}, decisions.withheld)
                self.assertEqual(decisions.omitted, {})
                self.assert_protected(groups, decisions)

    def failing(self, until, searched=None):
        """A search that cannot pass TARGET until ``until`` is withheld."""
        def search(report, withheld, omitted, target, budget):
            if searched is not None:
                searched.append((target, frozenset(withheld), dict(omitted)))
                if len(searched) > 500:
                    raise AssertionError("the protection loop is not making progress")
            if target == self.TARGET and until not in withheld:
                return "search_incomplete", None
            return "witness_found", {}
        return mock.patch.object(sdc, "search", search)

    def test_a_count_that_does_not_pass_takes_the_smallest_printed_neighbour(self):
        searched = []
        with self.failing(self.CHGOFF_ROWS, searched):
            decisions = sdc.protect(modelled(*self.FILLED))
        self.assertNotIn(self.CHGOFF_ROWS, searched[0][1])
        self.assertIn(self.CHGOFF_ROWS, decisions.withheld)
        self.assertNotIn((LS, "CANCLD", "rows"), decisions.withheld)  # 40 loans, not the smallest
        self.assertEqual(decisions.omitted, {})

    def test_a_block_with_no_cell_left_is_omitted_and_not_searched_again(self):
        searched = []
        with self.failing(("never",), searched):
            decisions = sdc.protect(modelled(*self.FILLED))
        self.assertEqual(decisions.omitted, {LS: "search_incomplete"})
        self.assertLessEqual({k for k in every_cell() if k[0] == LS}, decisions.withheld)
        self.assertEqual([t for t, _, omitted in searched if omitted and t[0] == LS], [])

    def test_a_count_fixed_by_the_published_values_omits_its_block_as_not_protectable(self):
        decisions = sdc.protect(modelled(group(30), group(5, clean=True)))
        self.assertEqual(decisions.omitted, {CONTRAST: "not_protectable"})

    def test_each_way_of_stopping_a_search_omits_and_never_claims_uniqueness(self):
        def solver(*arguments):
            raise RuntimeError("solver")

        ways = {"budget": ("SEARCH_BUDGET", 0), "solver failure": ("exchanges", solver),
                "rejected witness": ("validate_witness", lambda *a: False)}
        for name, (part, value) in ways.items():
            with self.subTest(name), mock.patch.object(sdc, part, value, create=True):
                report = modelled(*self.FILLED)
                decisions = sdc.protect(report)
                self.assertTrue(decisions.omitted, name)
                self.assertEqual(set(decisions.omitted.values()), {"search_incomplete"})
                view = sdc.publish(report, report.cells, decisions.withheld, decisions.omitted)
                self.assertEqual(view["term_shares"]["LoanStatus"],
                                 {"status": "omitted", "reason": "search_incomplete"})
                self.assertEqual(view["charged_off"].get("numerator", "suppressed"), "suppressed")

    def test_without_steps_three_to_nine_the_proof_fails(self):
        report = modelled(*self.FILLED)
        withheld = sdc.primary(report)
        sdc.dependents(withheld)
        unproven = [key for key in every_cell() if key in withheld and report.cells[key]
                    and sdc.search(report, withheld, {}, key, sdc.Budget())[0] != "witness_found"]
        self.assertIn(self.TARGET, unproven)

    def test_a_thousand_random_reports(self):
        chance, seen, labels = random.Random(20260701), set(), set()
        for case in range(1000):
            groups = random_loans(chance, small=case % 2 == 0)
            report = modelled(*groups)
            before = dict(report.cells), dict(report.totals), sdc.classification(report, report.cells)
            decisions = sdc.protect(report)
            with self.subTest(case=case):
                self.assertEqual((report.cells, report.totals, sdc.classification(report, report.cells)), before)
                self.assertLessEqual({k for k in every_cell() if 0 < report.cells[k] < 10}, decisions.withheld)
                self.assert_protected(groups, decisions)
            seen.update(decisions.omitted.values())
            labels.update(loans["status"] for loans in groups)
        self.assertEqual(labels, set(STATUSES))
        self.assertLessEqual(seen, {"not_protectable", "search_incomplete"})

    def test_the_decisions_do_not_depend_on_input_order_or_hash_seed(self):
        totals, cells = tally(*EXCHANGEABLE["mixed"])
        first = sdc.protect(sdc.model(totals, cells, RULES))
        again = sdc.protect(sdc.model(totals, dict(reversed(list(cells.items()))), RULES))
        self.assertEqual(first, again)
        script = ("import json, sys, unittest.mock; sys.path.insert(0, sys.argv[1]); "
                  "import test_sba_term_availability as t; "
                  "d = t.sdc.protect(t.modelled(*t.EXCHANGEABLE['mixed'])); "
                  "print(json.dumps([sorted(map(str, d.withheld)), d.omitted]))")
        outputs = {subprocess.run([sys.executable, "-B", "-c", script, str(ROOT / "tests")], capture_output=True,
                                  check=True, text=True, env={**os.environ, "PYTHONHASHSEED": seed}).stdout
                   for seed in ("1", "2", "3")}
        self.assertEqual(len(outputs), 1)
        self.assertTrue(first.withheld)


def hidden_in(view):
    """Protected cells a reader cannot see, taken from the published sections alone."""
    printed = set()

    def see(key, value):
        if value != "suppressed":
            printed.add(key)

    for block, table in ((view["term_shares"][name.split(".")[1]], name) for name in (LS, RS)):
        if "status" not in block:
            for label, cells in block.items():
                see((table, label, "rows"), cells["rows"])
                for column in COLUMNS_OF_TERM[:-1]:
                    see((table, label, column), cells[column]["count"])
    for block, table in ((view["exit_gap"][name.split(".")[1]], name) for name in (CO, PAID)):
        if "status" not in block:
            for label, value in {**block["bins"], "not_computable": block["not_computable"]}.items():
                see((table, label, None), value)
    if "status" not in view["contrast"]:
        for side in SIDES:
            for column in ("qualifying", "clean"):
                see((CONTRAST, side, column), view["contrast"][side][column])
    if "status" not in view["charged_off"]:
        for name in ("denominator", "numerator"):
            see((COVER, name, None), view["charged_off"][name])
    return set(every_cell()) - printed


# Two reports, two counts each: (loans, target, count). Every loan is charged off and at risk.
RESIDUAL = {
    "A contrast": ([group(9, status="CHGOFF"), group(3, status="CHGOFF", qualifies=False)],
                   (CONTRAST, SIDES[1], "qualifying"), 9),
    "A numerator": ([group(9, status="CHGOFF"), group(3, status="CHGOFF", qualifies=False)],
                    (COVER, "numerator", None), 9),
    "B contrast": ([group(5, status="CHGOFF"), group(5, status="CHGOFF", qualifies=False)],
                   (CONTRAST, SIDES[1], "qualifying"), 5),
    "B numerator": ([group(5, status="CHGOFF"), group(5, status="CHGOFF", qualifies=False)],
                    (COVER, "numerator", None), 5),
}
# The same two reports as the random search first produced them.
RESIDUAL_AS_FOUND = [
    [group(9, status="CHGOFF", revolver="1", gap="<=-13"),
     group(5, status="CHGOFF", revolver="other", gap="-12..-2", qualifies=False)],
    [group(5, status="CHGOFF", term="missing"),
     group(11, status="CHGOFF", revolver="missing", gap="not_computable", qualifies=False)],
]


class FinalReportTest(unittest.TestCase):
    """Every protected positive count is checked against what the finished report prints."""

    # Some small reports use up the one budget a count has. That is honest and tested on its own. Where the subject
    # is whether the method leaves a count reconstructible, the budget is large enough to always finish.
    ENOUGH = 40_000

    def test_a_used_up_budget_is_named_and_never_called_a_proof(self):
        chance, seen = random.Random(99), 0
        for case in range(60):
            report = modelled(*random_loans(chance, small=case % 2 == 0))
            decisions = sdc.protect(report)
            if decisions.unprotected:
                seen += 1
                self.assertEqual(set(decisions.unprotected.values()), {"search_incomplete"})
                with mock.patch.object(sdc, "SEARCH_BUDGET", self.ENOUGH):
                    self.assertEqual(sdc.protect(report).unprotected, {})
        self.assertGreater(seen, 0)

    def finished(self, groups):
        totals, cells = tally(*groups)
        report = sdc.model(totals, cells, RULES)
        decisions = sdc.protect(report)
        view = sdc.publish(report, cells, decisions.withheld, decisions.omitted)
        return totals, cells, report, decisions, view

    def assert_final(self, groups):
        """A second table for each hidden positive count, rechecked against the printed output only."""
        totals, cells, report, decisions, view = self.finished(groups)
        hidden = hidden_in(view)
        self.assertLessEqual({k for k in every_cell() if 0 < cells[k] < 10}, hidden)
        for target in every_cell():
            if target in decisions.withheld and cells[target] and target[0] not in decisions.unprotected:
                outcome, witness = sdc.alternative(report, decisions.withheld, decisions.omitted, target, sdc.Budget())
                self.assertEqual(outcome, "witness_found", target)
                self.assertEqual(rechecked(totals, cells, witness, hidden, target, decisions.omitted), [], target)
                self.assertEqual(sdc.publish(report, witness, decisions.withheld, decisions.omitted), view)
        return decisions

    def test_the_four_counts_followed_from_the_report_that_steps_one_to_nine_left(self):
        for name, (groups, target, count) in RESIDUAL.items():
            with self.subTest(name):
                totals, cells = tally(*groups)
                report = sdc.model(totals, cells, RULES)
                omitted = {CONTRAST: "not_protectable", COVER: "not_protectable"}
                before = {key for key in every_cell() if key[0] in omitted}
                view = sdc.publish(report, cells, before, omitted)
                # Arithmetic a reader can do with printed values only.
                rows = view["term_shares"]["LoanStatus"]["CHGOFF"]["rows"]
                file_rows, at_risk, qualifying = (totals[n] for n in ("file_rows", "at_risk", "qualifying"))
                least_denominator = rows - (file_rows - at_risk)
                least_numerator = least_denominator - (at_risk - qualifying)
                self.assertEqual((least_numerator, qualifying), (count, count))  # lower bound meets upper bound
                most_moved = qualifying - least_numerator
                self.assertEqual(most_moved, 0)  # so the other side holds every qualifying loan
                self.assertEqual(cells[target], count)
                self.assertEqual(sdc.alternative(report, before, omitted, target, sdc.Budget()), ("exhaustive_no_witness", None))

    def test_the_four_counts_no_longer_follow_from_the_finished_report(self):
        for name, (groups, target, _) in RESIDUAL.items():
            with self.subTest(name):
                decisions = self.assert_final(groups)
                self.assertIn((LS, "CHGOFF", "rows"), decisions.withheld)
                self.assertEqual(decisions.unprotected, {})
        for groups in RESIDUAL_AS_FOUND:
            self.assertEqual(self.assert_final(groups).unprotected, {})

    def test_a_removed_breakdown_does_not_follow_from_the_rest(self):
        real = sdc.search
        reports = {**EXCHANGEABLE, "all charged off": RESIDUAL["A contrast"][0],
                   "indicator": [group(1, status="CHGOFF"), group(30, qualifies=False)],
                   "exits and margins": [group(40, status="CHGOFF"), group(12, status="CHGOFF", term="zero"),
                                         group(4, status="PIF", revolver="1"), group(90)]}
        for block in (LS, RS, CO, PAID, CONTRAST, COVER):
            def failing(report, withheld, omitted, target, budget):
                if target[0] == block:
                    return "search_incomplete", None
                return real(report, withheld, omitted, target, budget)

            for name, groups in reports.items():
                with self.subTest(removed=block, report=name), mock.patch.object(sdc, "search", failing), \
                        mock.patch.object(sdc, "SEARCH_BUDGET", self.ENOUGH):
                    self.assertEqual(self.assert_final(groups).unprotected, {})

    def test_random_finished_reports_leave_no_count_reconstructible(self):
        chance, omitted = random.Random(99), 0
        for case in range(150):
            groups = random_loans(chance, small=case % 2 == 0)
            with self.subTest(case=case), mock.patch.object(sdc, "SEARCH_BUDGET", self.ENOUGH):
                decisions = self.assert_final(groups)
                self.assertEqual(decisions.unprotected, {})
                omitted += bool(decisions.omitted)
        self.assertGreater(omitted, 5)

    def test_the_final_check_settles_hard_random_counts_within_the_budget(self):
        # Without this, two of 4,000 random reports ran for minutes and hid more than they had to.
        chance = random.Random(99)
        cases = [random_loans(chance, small=case % 2 == 0) for case in range(1345)]
        for case in (457, 1344):
            report = modelled(*cases[case])
            hidden = set(sdc.CELLS)
            for target in every_cell():
                if report.cells[target]:
                    with self.subTest(case=case, target=target):
                        self.assertEqual(sdc.alternative(report, hidden, {}, target, sdc.Budget())[0], "witness_found")

    def test_a_count_that_stays_fixed_is_named_not_protectable(self):
        for outcome, reason in (("exhaustive_no_witness", "not_protectable"),
                                ("search_incomplete", "search_incomplete")):
            with mock.patch.object(sdc, "alternative", lambda *a, o=outcome: (o, None)):
                decisions = sdc.protect(modelled(*RESIDUAL["A contrast"][0]))
            self.assertEqual(decisions.unprotected.get(CONTRAST), reason)

    def test_a_final_check_that_fails_or_runs_out_is_incomplete(self):
        groups, target, _ = RESIDUAL["A contrast"]
        report, everything = modelled(*groups), set(sdc.CELLS)
        self.assertEqual(sdc.alternative(report, everything, {}, target, sdc.Budget())[0], "witness_found")
        broken = mock.Mock(side_effect=RuntimeError("secret"))
        for part, value in (("SEARCH_BUDGET", 0), ("narrowed", broken), ("validate_witness", lambda *a: False)):
            with self.subTest(part), mock.patch.object(sdc, part, value):
                self.assertEqual(sdc.alternative(report, everything, {}, target, sdc.Budget()), ("search_incomplete", None))
        with self.assertRaises(sdc.TimeLimitReached), sdc.time_limit(-1):
            sdc.alternative(report, everything, {}, target, sdc.Budget())

    def test_the_published_reason_counts_as_published_information(self):
        # Coverage is omitted, but "no_change" still says that charged-off coverage met the minimum.
        report = modelled(group(100), group(12, status="CHGOFF"), group(3, qualifies=False))
        limits = sdc.inequalities(report, {COVER: "search_incomplete"})
        self.assertIn(({(COVER, "denominator", None): 4, (COVER, "numerator", None): -5}, 0), limits)

    def test_low_charged_off_coverage_stays_a_constraint_shown_or_implied(self):
        below = ({(COVER, "numerator", None): 5, (COVER, "denominator", None): -4}, -1)
        report = modelled(group(100), group(5, status="CHGOFF"), group(6, status="CHGOFF", qualifies=False))
        self.assertEqual(sdc.classification(report, report.cells)[1], "coverage_below_minimum")
        self.assertIn(below, sdc.inequalities(report, {}))  # printed indicator
        self.assertIn(below, sdc.inequalities(report, {COVER: "search_incomplete"}))  # published reason

    def test_the_solver_tries_both_sides_of_a_cell_before_it_claims_a_proof(self):
        # a = 3 (c - b), all zero now: only raising b or c helps, which no bound shows on its own.
        members = {"c": 3, "a": -1, "b": -3}
        limits = [(members, 0), ({key: -factor for key, factor in members.items()}, 0)]
        outcome, found = sdc.solve(limits, dict.fromkeys("abc", 0), dict.fromkeys("abc", 6),
                                   dict.fromkeys("abc", 0), "a", lambda table: True, sdc.Budget())
        self.assertEqual((outcome, found["a"]), ("witness_found", 3 * (found["c"] - found["b"])))

    def test_only_the_search_of_the_whole_domain_can_prove_a_count(self):
        groups, target, _ = RESIDUAL["A contrast"]
        answers = [("exhaustive_no_witness", None), ("search_incomplete", None)]
        with mock.patch.object(sdc, "exchanges", lambda *a: iter(())), \
                mock.patch.object(sdc, "solve", lambda *a: answers.pop(0)):
            self.assertEqual(sdc.alternative(modelled(*groups), set(sdc.CELLS), {}, target, sdc.Budget()),
                             ("search_incomplete", None))

    def test_the_solver_agrees_with_brute_force(self):
        chance, seen = random.Random(3), set()
        for case in range(300):
            names = "abcd"[:chance.randint(2, 4)]
            truth = {name: chance.randint(0, 4) for name in names}
            limits = []
            for _ in range(chance.randint(1, 5)):
                members = {name: chance.choice((1, 1, -1)) for name in chance.sample(names, chance.randint(1, len(names)))}
                total = sum(factor * truth[name] for name, factor in members.items())
                limits.append((members, total + chance.randint(0, 1)))
                if chance.random() < 0.5:
                    limits.append(({name: -factor for name, factor in members.items()}, -total))
            fits = lambda table: all(sum(f * table[n] for n, f in m.items()) <= v for m, v in limits)
            values = {table["a"] for table in (dict(zip(names, v)) for v in
                                               itertools.product(range(7), repeat=len(names))) if fits(table)}
            outcome, found = sdc.solve(limits, dict.fromkeys(names, 0), dict.fromkeys(names, 6), truth, "a", fits, sdc.Budget())
            with self.subTest(case=case):
                self.assertEqual(outcome, "exhaustive_no_witness" if values == {truth["a"]} else "witness_found")
                if found:
                    self.assertTrue(fits(found) and found["a"] != truth["a"])
            seen.add(outcome)
        self.assertEqual(seen, {"exhaustive_no_witness", "witness_found"})


class SearchBudgetTest(unittest.TestCase):
    """One search for one count has one budget, whatever method it uses."""

    def setUp(self):
        self.groups, self.target, _ = RESIDUAL["A contrast"]
        self.report = modelled(*self.groups)

    def look(self, budget, candidates=None):
        """The final search with a given budget and, if given, exchanges that are all rejected."""
        useless = mock.patch.object(sdc, "exchanges", lambda *a: iter([{self.target: 0}] * (candidates or 0)))
        with mock.patch.object(sdc, "SEARCH_BUDGET", budget), useless if candidates is not None else contextlib.nullcontext():
            return sdc.alternative(self.report, set(sdc.CELLS), {}, self.target, sdc.Budget())[0]

    def test_exchanges_leave_half_of_the_budget_to_branch_and_bound(self):
        alone = next(budget for budget in range(1, 200) if self.look(budget, 0) == "witness_found")
        self.assertGreater(alone, 1)
        self.assertEqual(self.look(2 * alone, 10_000), "witness_found")
        self.assertEqual(self.look(2 * alone - 2, 10_000), "search_incomplete")  # one budget for both

    def test_no_search_tries_more_than_two_thousand_candidates(self):
        checked, split = [], []
        with mock.patch.object(sdc, "exchanges", lambda *a: iter([{self.target: 0}] * 5000)), \
                mock.patch.object(sdc, "validate_witness", lambda *a: checked.append(1) and False):
            self.assertEqual(sdc.search(self.report, set(sdc.CELLS), {}, self.target, sdc.Budget()), ("search_incomplete", None))
            self.assertEqual(len(checked), 2000)
            checked.clear()
            with mock.patch.object(sdc, "solve", lambda *a: split.append(a[-1].left) or ("search_incomplete", None)):
                sdc.alternative(self.report, set(sdc.CELLS), {}, self.target, sdc.Budget())
        self.assertEqual((len(checked), split[0]), (1000, 1000))

    def test_a_proof_completed_within_the_budget_stands_and_one_cut_short_does_not(self):
        withheld = {key for key in sdc.CELLS if key[0] in (CONTRAST, COVER)}
        omitted = {CONTRAST: "not_protectable", COVER: "not_protectable"}
        self.assertEqual(sdc.alternative(self.report, withheld, omitted, self.target, sdc.Budget()),
                         ("exhaustive_no_witness", None))
        with mock.patch.object(sdc, "SEARCH_BUDGET", 3):
            self.assertEqual(sdc.alternative(self.report, withheld, omitted, self.target, sdc.Budget()),
                             ("search_incomplete", None))


class MixedOutcomeTest(unittest.TestCase):
    PROVEN, OPEN = "exhaustive_no_witness", "search_incomplete"

    def decided(self, outcomes):
        """Decisions when the final check answers by column of the contrast, and everything else passes."""
        def answer(report, withheld, omitted, target, budget):
            return (outcomes.get(target[2], "witness_found") if target[0] == CONTRAST else "witness_found"), None

        groups = [group(30), group(5, clean=True)]  # step 7 omits the contrast as not_protectable
        with mock.patch.object(sdc, "alternative", answer):
            return sdc.protect(modelled(*groups))

    def test_an_incomplete_search_is_never_hidden_by_a_proof(self):
        for outcomes in ({"qualifying": self.PROVEN, "clean": self.OPEN},
                         {"qualifying": self.OPEN, "clean": self.PROVEN}):
            decisions = self.decided(outcomes)
            self.assertEqual(decisions.unprotected[CONTRAST], "search_incomplete")
            self.assertEqual(decisions.omitted[CONTRAST], "search_incomplete")

    def test_a_block_omitted_by_an_incomplete_search_keeps_that_status(self):
        real = sdc.search

        def stopped(report, withheld, omitted, target, budget):
            return ("search_incomplete", None) if target[0] == CONTRAST else real(report, withheld, omitted, target, budget)

        with mock.patch.object(sdc, "search", stopped):
            decisions = self.decided({"clean": self.PROVEN})
        self.assertEqual((decisions.unprotected[CONTRAST], decisions.omitted[CONTRAST]), ("search_incomplete",) * 2)

    def test_an_incomplete_search_that_later_passes_still_decides_the_label(self):
        real, calls = sdc.alternative, []

        def first_stopped(*arguments):
            calls.append(arguments[3][0])
            return ("search_incomplete", None) if len(calls) == 1 else real(*arguments)

        with mock.patch.object(sdc, "alternative", first_stopped):
            decisions = sdc.protect(modelled(*RESIDUAL["A contrast"][0]))
        self.assertEqual(calls[0], CONTRAST)
        self.assertEqual(decisions.omitted, {CONTRAST: "search_incomplete", COVER: "not_protectable"})
        self.assertEqual(decisions.unprotected, {})

    def test_an_incomplete_search_before_the_omission_decides_the_label(self):
        target, neighbour = ProtectTest.TARGET, ProtectTest.CHGOFF_ROWS

        def search(report, withheld, omitted, key, budget):
            """One count is first left open and then proven fixed. Every other count passes."""
            if key != target:
                return "witness_found", None
            return ("exhaustive_no_witness" if neighbour in withheld else "search_incomplete"), None

        with mock.patch.object(sdc, "search", search), \
                mock.patch.object(sdc, "alternative", lambda *a: ("witness_found", None)):  # only step 6 has a say
            decisions = sdc.protect(modelled(*ProtectTest.FILLED))
        self.assertEqual(decisions.omitted[LS], "search_incomplete")

    def test_completed_searches_with_one_fixed_count_read_not_protectable(self):
        decisions = self.decided({"clean": self.PROVEN})
        self.assertEqual((decisions.unprotected[CONTRAST], decisions.omitted[CONTRAST]), ("not_protectable",) * 2)


# The report in which only one split of the two withheld groups reproduced the text.
PATTERN = [group(9, status="CANCLD"), group(10, status="COMMIT"), group(10), group(40, status="CHGOFF"),
           group(50, status="PIF"), group(60, status="missing"), group(70, status="other")]
BLOCKS = (LS, RS, CO, PAID, CONTRAST, COVER)


class RelationTest(unittest.TestCase):
    """Whether a conditional equation holds is published, so that no rule needs to know it from inside."""

    def relations(self, *groups):
        report = modelled(*groups)
        return sdc.publish(report, report.cells, set(), {})["relations"]

    def test_the_report_says_which_conditional_equations_hold(self):
        both = {"exits_equal_status_rows": True, "not_computable_equals_unusable_terms": True}
        self.assertEqual(self.relations(group(20, status="CHGOFF")), {"ChargeOffDate": both, "PaidInFullDate": both})
        stray = self.relations(group(20, stray="-1..1"), group(12, status="PIF", gap="not_computable"))
        self.assertEqual(stray, {"ChargeOffDate": {**both, "exits_equal_status_rows": False},
                                 "PaidInFullDate": {**both, "not_computable_equals_unusable_terms": False}})

    def test_a_report_without_any_breakdown_does_not_publish_them(self):
        report = modelled(group(20))
        every = dict.fromkeys(BLOCKS, "search_incomplete")
        self.assertEqual(sdc.publish(report, report.cells, set(sdc.CELLS), every)["relations"],
                         {"status": "omitted", "reason": "search_incomplete"})

    def test_a_second_table_with_another_relation_is_no_witness(self):
        # One paid loan without a computable gap. If one term became zero, that relation would start to hold.
        report = modelled(group(2, status="PIF"), group(1, status="PIF", gap="not_computable"))
        target = (LS, "PIF", "multiple of 12")
        changed = shifted(report, *[((table, label, column), change) for table, label in ((LS, "PIF"), (RS, "0"))
                                    for column, change in (("zero", 1), ("multiple of 12", -1))])
        self.assertTrue(sdc.feasible(report, changed, {}))
        self.assertFalse(sdc.feasible(sdc.model(report.totals, changed, RULES), report.cells, {}))  # no way back
        self.assertFalse(sdc.validate_witness(report, set(sdc.CELLS), {}, changed, target))


class NothingLeftTest(unittest.TestCase):
    """Without any breakdown the relations are not in the text, so the Star Rule has nothing to stand on."""

    GROUPS = [group(5, status="PIF", revolver="other", term="missing", stray="-1..1"),
              group(5, status="CHGOFF", revolver="missing", term="missing", stray="-1..1")]

    def test_a_report_that_steps_one_to_eleven_emptied_falls_back_without_the_star_rule(self):
        report = modelled(*self.GROUPS)
        self.assertEqual(set(sdc.evaluate(report).decisions.omitted), set(BLOCKS))
        everything = dict.fromkeys(BLOCKS, "search_incomplete")
        with mock.patch.object(sdc.Star, "accepted", mock.Mock(side_effect=AssertionError("asked"))):
            decisions = sdc.decide(report)
        self.assertEqual((set(decisions.withheld), decisions.omitted, decisions.unprotected),
                         (set(sdc.CELLS), everything, everything))

    def test_every_text_that_reaches_the_star_rule_holds_the_relations(self):
        chance = random.Random(6)
        for _ in range(40):
            evaluation = sdc.evaluate(modelled(*random_loans(chance, small=True)))
            told = json.loads(evaluation.text)["tier_2"]["earlier"]["relations"]
            self.assertEqual("status" in told, set(evaluation.decisions.omitted) == set(BLOCKS))


class StateSpaceTest(unittest.TestCase):
    def test_a_table_outside_the_state_space_is_never_evaluated(self):
        report = modelled(*EXCHANGEABLE["contrast"])
        star = sdc.Star(sdc.evaluate(report))
        zero = next(cell for cell in sdc.CELLS if cell in star.hidden and not report.cells[cell])
        positive = next(cell for cell in sdc.need(report.cells, star.hidden))
        with mock.patch.object(sdc, "evaluate", mock.Mock(side_effect=AssertionError("evaluated"))) as evaluate:
            for changes in ([(zero, -1)], [(positive, 1)]):  # below zero, and a broken total
                self.assertFalse(star.same_text(shifted(report, *changes)))
        evaluate.assert_not_called()


class LedgerTest(unittest.TestCase):
    """One withheld count has one budget in one evaluation, however often and wherever it is searched."""

    def spending(self, groups):
        spent, real = {}, sdc.Budget.spend

        def spend(budget, candidates=1):
            affordable = real(budget, candidates)
            spent[budget] = spent.get(budget, 0) + (candidates if affordable else 0)
            return affordable

        searched, search, alternative = {}, sdc.search, sdc.alternative

        def watch(look):
            def watched(report, withheld, omitted, target, budget):
                searched.setdefault(target, []).append(budget)
                return look(report, withheld, omitted, target, budget)
            return watched

        with mock.patch.object(sdc.Budget, "spend", spend), mock.patch.object(sdc, "search", watch(search)), \
                mock.patch.object(sdc, "alternative", watch(alternative)):
            sdc.protect(modelled(*groups))
        totals = {target: sum(spent.get(budget, 0) for budget in set(budgets))
                  for target, budgets in searched.items()}
        return totals, searched

    def test_every_search_for_a_count_draws_on_the_same_budget(self):
        spent, searched = self.spending(RESIDUAL["A contrast"][0])
        self.assertGreater(max(map(len, searched.values())), 2)  # several rounds and both steps
        for target, budgets in searched.items():
            self.assertEqual(len(set(map(id, budgets))), 1, target)
        self.assertEqual(len({id(budgets[0]) for budgets in searched.values()}), len(searched))
        self.assertTrue(all(0 < total <= sdc.SEARCH_BUDGET for total in spent.values()))

    def test_no_count_exceeds_its_budget_in_reports_that_used_to(self):
        chance = random.Random(88)
        for _ in range(12):
            spent, _ = self.spending(random_loans(chance, small=True))
            self.assertLessEqual(max(spent.values(), default=0), 2000)

    def test_another_evaluation_starts_with_full_budgets(self):
        first, _ = self.spending(EXCHANGEABLE["mixed"])
        second, _ = self.spending(EXCHANGEABLE["mixed"])
        self.assertEqual(first, second)

    def test_a_search_cannot_create_its_own_budget(self):
        report = modelled(group(20))
        for look in (sdc.search, sdc.alternative):
            with self.assertRaises(TypeError):
                look(report, set(), {}, (LS, "PIF", "rows"))
        with self.assertRaises(TypeError):
            sdc.solve([], {}, {}, {}, "x", bool)
        with self.assertRaises(TypeError):
            sdc.proven_unique([], [], {}, "x", 0)

    def test_the_last_candidate_is_paid_for_before_it_is_tried(self):
        with mock.patch.object(sdc, "SEARCH_BUDGET", 3):
            budget = sdc.Budget()
            self.assertEqual([budget.spend(), budget.spend(3), budget.spend(2), budget.spend()],
                             [True, False, True, False])


class ClockTest(unittest.TestCase):
    """The clock decides whether there is a text and never what it says."""

    class Clock:
        def __init__(self):
            self.now = 0

        def monotonic(self):
            self.now += 1
            return self.now

    def test_a_limit_at_any_moment_stops_and_never_changes_the_decisions(self):
        for groups in (EXCHANGEABLE["small group"], [group(1), group(1, clean=True)]):
            free, clock = sdc.decide(modelled(*groups)), self.Clock()
            with mock.patch.object(sdc, "time", clock), sdc.time_limit(10 ** 12):
                self.assertEqual(sdc.decide(modelled(*groups)), free)
            readings = clock.now
            self.assertGreater(readings, 50)
            for part in (0, 1, 2, 3, 5, 8, 9):
                clock = self.Clock()
                with self.subTest(part=part), mock.patch.object(sdc, "time", clock), \
                        self.assertRaises(sdc.TimeLimitReached), sdc.time_limit(readings * part // 10):
                    sdc.decide(modelled(*groups))

    def test_long_work_reads_the_clock_itself(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "june.csv"
            path.write_text(",".join(COLUMNS) + "\n" + "," * (len(COLUMNS) - 1) + "\n", encoding="utf-8")
            with self.assertRaises(sdc.TimeLimitReached), sdc.time_limit(-1):
                list(audit.read_rows(path))
        with self.assertRaises(sdc.TimeLimitReached), sdc.time_limit(-1):
            sdc.narrowed([({"x": 1}, 3)], {"x": 0}, {"x": 9})

    def test_no_broad_handler_can_swallow_the_limit(self):
        self.assertFalse(issubclass(sdc.TimeLimitReached, Exception))

    def test_a_limit_ends_with_its_block(self):
        with self.assertRaises(sdc.TimeLimitReached), sdc.time_limit(-1):
            sdc.checkpoint()
        sdc.checkpoint()


class StarRuleTest(unittest.TestCase):
    """The text is published only when other tables get the same bytes from the complete algorithm."""

    EVERYTHING = dict.fromkeys(BLOCKS, "search_incomplete")

    def bytes_for(self, report):
        """The complete algorithm from nothing: decisions and text."""
        decisions = sdc.decide(report)
        view = sdc.publish(report, report.cells, decisions.withheld, decisions.omitted)
        return sdc.bare_publication(report, view, decisions.unprotected)

    @classmethod
    def setUpClass(cls):
        """Reports the rule keeps, with the centre and the tables it used."""
        cls.cases, seeds = [], (2, 8, 13, 14, 15, 18, 28, 4, 47)
        kept = [groups for name, groups in EXCHANGEABLE.items() if name != "both exit tables"]  # that one falls back
        for groups in [*kept, *(random_loans(random.Random(seed), small=seed % 2 == 0) for seed in seeds)]:
            report = modelled(*groups)
            star = sdc.Star(sdc.evaluate(report))
            cls.cases.append((report, star, *star.accepted()))

    def kept(self):
        return iter(self.cases)

    def test_a_table_that_is_no_good_centre_is_kept_through_its_neighbour(self):
        through = [(report, star, centre) for report, star, centre, _ in self.kept() if centre != report.cells]
        self.assertGreaterEqual(len(through), 2)
        for report, star, centre in through:
            self.assertIsNone(star.good(report.cells))
            self.assertIsNotNone(star.good(centre))
            self.assertIn(report.cells, list(star.adjacent(centre)))
            self.assertNotEqual(sdc.decide(report).omitted, self.EVERYTHING)

    def test_the_moves_follow_from_the_unprinted_cells_alone(self):
        hidden = sorted(modelled(*EXCHANGEABLE["mixed"]).cells, key=str)[::2] + [(COVER, "numerator", None)]
        moves = sdc.moves(frozenset(hidden))
        self.assertEqual(moves, sdc.moves(frozenset(reversed(hidden))))
        self.assertTrue(moves)
        self.assertLessEqual(len(moves), 36 * len(set(hidden)))
        self.assertTrue(all(set(move) <= set(hidden) | sdc.IMPLICIT for move in moves))
        for move in moves:
            self.assertIn({cell: -change for cell, change in move.items()}, moves)

    def test_every_table_of_a_used_star_gets_the_same_bytes_from_the_complete_algorithm(self):
        checked = 0
        for report, star, centre, members in self.kept():
            text = self.bytes_for(report)
            self.assertEqual(text, star.evaluation.text)
            for table in (centre, *members):
                checked += 1
                self.assertEqual(self.bytes_for(sdc.model(report.totals, table, RULES)), text)
        self.assertGreater(checked, 30)

    def test_every_withheld_count_takes_another_value_somewhere_in_the_star(self):
        for report, star, centre, members in self.kept():
            for cell in sdc.need(report.cells, star.hidden):
                self.assertGreater(len({table[cell] for table in (report.cells, centre, *members)}), 1, cell)

    def test_different_counts_may_need_different_tables(self):
        def one_table_changes_all(report, star, centre, members):
            return any(all(table[c] != report.cells[c] for c in sdc.need(report.cells, star.hidden))
                       for table in (centre, *members))

        self.assertFalse(all(one_table_changes_all(*case) for case in self.kept()))

    def test_neighbourhoods_differ_although_the_bytes_agree(self):
        report, star, centre, members = next(self.kept())
        around = lambda table: {tuple(cell for cell in other if other[cell] != table[cell])
                                for other in star.adjacent(table)}
        self.assertNotEqual(around(centre), around(members[0]))
        self.assertIn(centre, list(star.adjacent(members[0])))  # but the way back exists

    def test_a_never_printed_cell_counts_only_while_it_is_small(self):
        cells = dict.fromkeys(sdc.CELLS, 0)
        small, large, printed = (LS, "PIF", "multiple of 12"), (LS, "EXEMPT", "multiple of 12"), (LS, "PIF", "rows")
        cells.update({small: 9, large: 10, printed: 40, (LS, "CANCLD", "rows"): 7})
        self.assertEqual(sdc.need(cells, frozenset({small, large, printed, (LS, "PIF", "zero")})), [printed, small])

    def test_the_text_that_gave_a_count_away_is_no_longer_published(self):
        def split(first):
            return modelled(group(first, status="CANCLD"), group(19 - first, status="COMMIT"), *PATTERN[2:])

        texts = {first: sdc.evaluate(split(first)).text for first in range(7, 13)}
        self.assertEqual([first for first in texts if texts[first] == texts[9]], [9])
        decisions = sdc.decide(split(9))
        self.assertEqual((set(decisions.withheld), decisions.omitted, decisions.unprotected),
                         (set(sdc.CELLS), self.EVERYTHING, self.EVERYTHING))
        self.assertEqual(self.bytes_for(split(9)), self.bytes_for(split(8)))

    def test_a_table_whose_evaluation_fails_is_not_a_second_table(self):
        report = modelled(*EXCHANGEABLE["contrast"])
        real = sdc.protect
        self.assertNotEqual(sdc.decide(report).omitted, self.EVERYTHING)

        def broken(other, *arguments):
            if other.cells != report.cells:
                raise RuntimeError("SECRET")
            return real(other, *arguments)

        with mock.patch.object(sdc, "protect", broken):
            decisions = sdc.decide(report)
        self.assertEqual((decisions.omitted, decisions.unprotected), (self.EVERYTHING,) * 2)

    def test_the_number_of_centres_follows_from_the_moves(self):
        report, tried, real = modelled(*PATTERN), [], sdc.Star.good
        with mock.patch.object(sdc.Star, "good", lambda star, table, *a: tried.append(table) or real(star, table, *a)):
            sdc.decide(report)
        star = sdc.Star(sdc.evaluate(report))
        self.assertLessEqual(len(tried), 1 + len(star.moves))
        self.assertEqual(tried[0], report.cells)
        self.assertEqual(tried[1:], list(star.adjacent(report.cells)))

    def test_every_table_is_evaluated_with_its_own_budgets(self):
        ledgers, real = [], sdc.Ledger

        class Watched(real):
            def __init__(self):
                super().__init__()
                ledgers.append(self)

        report = modelled(*EXCHANGEABLE["contrast"])
        with mock.patch.object(sdc, "Ledger", Watched):
            alone = sdc.evaluate(report)
            star = sdc.Star(alone)
            star.accepted()
        self.assertEqual(len(ledgers), 1 + len(star.known))

    def test_the_audit_uses_the_star_rule(self):
        with mock.patch.object(sdc.Star, "accepted", lambda star: None):
            case = SnapshotCase()
            case.setUp()
            self.addCleanup(case.doCleanups)
            result = case.compare(cohort(40)[0], cohort(40)[0])
        self.assertEqual(result["contrast"], {"status": "omitted", "reason": "search_incomplete"})
        self.assertEqual(result["disclosure_control"], {"unprotected": self.EVERYTHING})
        self.assertEqual(result["tier_2"]["earlier"]["relations"], result["contrast"])
        self.assertEqual(result["classification"], "no_change_observed_in_available_window")


class SerializedReportTest(SnapshotCase):
    """The final check reads the serialized report, not the engine's own bookkeeping."""

    def rows(self):
        return (cohort(9, LoanStatus="CHGOFF", ChargeOffDate="2021-02-10")[0]
                + [loan(100 + i, LoanStatus="CHGOFF", ChargeOffDate="2021-02-10", GrossApproval="") for i in range(3)])

    def published(self):
        """A comparison finished by steps 1 to 11 with its exact model. The rerun check would omit every block."""
        kept, real = [], sdc.protect

        def protect(report, *arguments):
            kept.append(report)
            return real(report, *arguments)

        with mock.patch.object(sdc, "protect", protect), \
                mock.patch.object(sdc.Star, "accepted", lambda star: (None, ())):
            result = self.compare(self.rows(), self.rows())
        return {k: v for k, v in result.items() if k not in ("id", "earlier", "later", "failed_checks")}, kept[0]

    def test_a_known_case_is_closed_from_snapshot_files_to_serialized_text(self):
        section, report = self.published()
        self.assertEqual((report.totals["file_rows"], report.totals["qualifying"]), (12, 9))
        text = audit.serialize(section)
        self.assertNotEqual(section["tier_2"]["earlier"]["term_shares"]["LoanStatus"]
                            .get("CHGOFF", {}).get("rows"), 12)
        view = json.loads(text)
        hidden = hidden_in({"charged_off": view["coverage"]["charged_off"], "contrast": view["contrast"],
                            **view["tier_2"]["earlier"]})
        seen, omitted = sdc.read_publication(text, report)
        self.assertEqual(seen | {k for k in every_cell() if k[2] == "multiple of 12"}, hidden)
        for target in (RESIDUAL["A contrast"][1], RESIDUAL["A numerator"][1]):
            self.assertEqual(report.cells[target], 9)
            self.assertEqual(sdc.alternative(report, seen, omitted, target, sdc.Budget())[0], "witness_found")

    def test_every_withheld_count_is_rechecked_against_the_text(self):
        read, checked, real = [], [], sdc.read_publication

        def reading(text, report):
            self.assertIsInstance(text, bytes)
            read.append(real(text, report))
            checked.clear()
            return read[-1]

        look = sdc.alternative

        def looking(report, withheld, omitted, target, budget):
            self.assertEqual((set(withheld), dict(omitted)), (set(read[-1][0]), dict(read[-1][1])))
            checked.append(target)
            return look(report, withheld, omitted, target, budget)

        report = modelled(*EXCHANGEABLE["mixed"])
        with mock.patch.object(sdc, "read_publication", reading), mock.patch.object(sdc, "alternative", looking):
            decisions = sdc.protect(report)
        self.assertTrue(read)
        self.assertEqual(checked, [k for k in every_cell() if k in decisions.withheld and report.cells[k]])

    def test_the_audit_stops_when_the_text_differs_from_what_was_decided(self):
        section, report = self.published()

        def changed(edit):
            view = json.loads(audit.serialize(section))
            edit(view)
            return audit.serialize(view)

        shares = lambda view: view["tier_2"]["earlier"]["term_shares"]
        edits = {
            "small count printed": lambda v: v["coverage"].update(charged_off={
                "numerator": 9, "denominator": 12, "share": "0.75000000", "indicator": "below"}),
            "later tier 2": lambda v: v["tier_2"].update(later=v["tier_2"]["earlier"]),
            "unknown section": lambda v: v.update(debug={"note": 1}),
            "unknown cell": lambda v: shares(v)["RevolverStatus"]["0"].update({"multiple of 12": 12}),
            "count hidden inside a known section": lambda v: v["earlier_rows"].update(charged_off=9),
            "count beside the exclusions": lambda v: v["earlier_rows"]["exclusions"].update(charged_off=9),
            "count beside the changes": lambda v: v["changes"]["clean"].update(moved=9),
            "count in the metadata": lambda v: v["disclosure_control"]["unprotected"].update({"x": 9}),
            "cell named in the metadata": lambda v: v["disclosure_control"].update(unprotected={
                "charged_off_coverage.numerator": "not_protectable"}),
            "status of a block that is still published": lambda v: v["disclosure_control"].update(unprotected={
                RS: "not_protectable"}),
            "count beside the coverage": lambda v: v["coverage"]["overall"].update(charged_off=9),
            "count beside the numbers": lambda v: v["numeric_values"]["later"].update(TermInMonths={"missing": 9}),
            "count beside the later rows": lambda v: v["later_rows"].update(charged_off=9),
            "exclusion under another reason": lambda v: v["earlier_rows"]["exclusions"].update(
                amount_missing_or_invalid=0, amount_unequal=3),
            "later total": lambda v: v["later_rows"].update(total=999),
            "matched later rows": lambda v: v["later_rows"].update(matched_to_earlier=7),
            "missing amounts": lambda v: v["numeric_values"]["earlier"]["GrossApproval"].update(missing=8),
            "overall coverage": lambda v: v["coverage"].update(overall={
                "numerator": 1, "denominator": 1, "share": "1.00000000"}),
            "clean share": lambda v: v["changes"]["clean"].update(share="0.99000000"),
            "clean denominator": lambda v: v["changes"]["clean"].update(denominator=5),
            "clean interval": lambda v: v["changes"]["clean"].update(interval_95=["0", "1"]),
            "ambiguous share": lambda v: v["changes"].update(ambiguous_share="0.9"),
            "rules": lambda v: v["rules"].update(coverage_minimum="0.1"),
            "count in the rules": lambda v: v["rules"].update(pif_zero=3),
            "relation turned round": lambda v: v["tier_2"]["earlier"]["relations"]["ChargeOffDate"].update(
                exits_equal_status_rows=False),
            "relations left out": lambda v: v["tier_2"]["earlier"].pop("relations"),
            "count as a float": lambda v: v["earlier_rows"].update(total=12.0),
            "exclusions left out": lambda v: v["earlier_rows"].pop("exclusions"),
            "quality counts left out": lambda v: v.pop("numeric_values"),
            "wrong total": lambda v: v["earlier_rows"].update(total=13),
            "wrong reason": lambda v: v.update(reason="no_change"),
            "wrong count": lambda v: shares(v)["RevolverStatus"]["0"].update(rows=13),
        }
        for name, edit in edits.items():
            with self.subTest(name), self.assertRaises(sdc.PublicationError) as caught:
                sdc.read_publication(changed(edit), report)
            self.assertNotRegex(str(caught.exception), r"\d|CHGOFF|RevolverStatus|numerator")

    def test_a_text_that_hides_other_cells_than_decided_stops_the_audit(self):
        report = modelled(group(100), group(40, status="PIF"))

        def render(view):
            view["term_shares"]["LoanStatus"]["PIF"]["zero"] = {"count": "suppressed", "share": None}
            return sdc.bare_publication(report, view, {})

        with self.assertRaisesRegex(sdc.PublicationError, "does not follow the disclosure decisions"):
            sdc.protect(report, render)

    def test_a_returned_text_that_reads_differently_stops_the_audit(self):
        real = sdc.protect

        def protect(*arguments):
            decisions = real(*arguments)
            patch = mock.patch.object(sdc, "read_publication", lambda *a: (set(sdc.CELLS), decisions.omitted))
            patch.start()
            self.addCleanup(patch.stop)
            return decisions

        with mock.patch.object(sdc, "protect", protect), \
                self.assertRaisesRegex(sdc.PublicationError, "does not follow the disclosure decisions"):
            self.compare(cohort(40)[0], cohort(40)[0])

    def test_changed_or_missing_disclosure_metadata_is_refused(self):
        decisions = sdc.decide(modelled(*PATTERN))
        report = modelled(*PATTERN)
        self.assertTrue(decisions.unprotected)

        def text(**changes):
            view = sdc.publish(report, report.cells, decisions.withheld, decisions.omitted)
            section = json.loads(sdc.bare_publication(report, view, {}))
            return json.dumps(dict(section, disclosure_control={"unprotected": decisions.unprotected, **changes}))

        sdc.verify_publication(text(), report, decisions)
        fewer = dict(list(decisions.unprotected.items())[1:])
        for changes in ({"unprotected": {}}, {"unprotected": fewer}, {"note": 1}):
            with self.subTest(changes), self.assertRaises(sdc.PublicationError):
                sdc.verify_publication(text(**changes), report, decisions)
        section = json.loads(text())
        del section["disclosure_control"]
        with self.assertRaises(sdc.PublicationError):
            sdc.verify_publication(json.dumps(section), report, decisions)

    def test_a_report_that_loses_its_unprotected_list_is_withheld(self):
        real = audit.serialize

        def losing(report):
            control = report.get("disclosure_control") if isinstance(report, dict) else None
            return real(dict(report, disclosure_control={**control, "unprotected": {}}) if control else report)

        everything = dict.fromkeys(BLOCKS, "search_incomplete")
        fallback = sdc.Decisions(frozenset(sdc.CELLS), everything, everything)
        with mock.patch.object(sdc, "decide", lambda *a: fallback), mock.patch.object(audit, "serialize", losing), \
                self.assertRaises(sdc.PublicationError):
            self.compare(cohort(40)[0], cohort(40)[0])

    def test_the_audit_checks_the_text_it_returns(self):
        texts, real = [], sdc.read_publication
        with mock.patch.object(sdc, "read_publication", lambda text, r: texts.append(text) or real(text, r)):
            result = self.compare(self.rows(), self.rows())
        final = {k: v for k, v in result.items() if k not in ("id", "earlier", "later", "failed_checks")}
        self.assertEqual(texts[-1], audit.serialize(final))

    def test_public_metadata_names_blocks_and_generic_statuses_only(self):
        with mock.patch.object(sdc, "alternative", lambda *a: ("exhaustive_no_witness", None)):
            section, _ = self.published()
        control = section["disclosure_control"]
        self.assertEqual(sorted(control), ["unprotected"])
        self.assertTrue(control["unprotected"])
        self.assertLessEqual(set(control["unprotected"]), set(PLAN["privacy"]["disclosure_control"]["protected_blocks"]))
        self.assertLessEqual(set(control["unprotected"].values()), {"not_protectable", "search_incomplete"})
        self.assertEqual(section["contrast"], {"status": "omitted", "reason": control["unprotected"][CONTRAST]})


if __name__ == "__main__":
    unittest.main()
