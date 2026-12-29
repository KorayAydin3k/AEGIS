"""Invented certificates only. The one test on the real archive runs only if AEGIS_POOL_ARCHIVE names its folder."""
import hashlib
import json
import os
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

sys.path.insert(0, str(Path("benchmarks").resolve()))
import pool_comparison_source as source

ONE = source.Pool("2030-1", "Example Lending Trust 2030-1", "9000001", date(2029, 12, 31), "2030-01", "2030-03", Decimal("10000.00"), 100)
TWO = source.Pool("2030-2", "Example Lending Trust 2030-2", "9000002", date(2030, 3, 31), "2030-04", "2030-05", Decimal("5000.00"), 40)
POOLS = (ONE, TWO)
LABELS = {
    1: "Beginning Pool Balance of the Collection Period",
    2: "Collateral Pledged (Subsequent Receivables Acquired in Collection Period)",
    3: "Collateral Takeout & Unwinds",
    5: "Total collections allocable to principal & Units Paid in Full",
    6: "Purchased Receivables & receivables purchased pursuant to Receivables Contribution Agreement",
    8: "Charged-off Losses (system current period)",
    9: "Ending Pool Balance of the Collection Period {(1) + (2) minus sum of [(3), (5), (6), (8)]}",
    14: "Original Pool Balance as of Cutoff Date",
    15: "The Pool Factor as of the close of business on the last day set forth above {(9) / (14)}",
    51: "31-60", 52: "61-90", 53: "91-120", 54: "Total Delinquencies"}
FLOWS = (2, 3, 5, 6, 8)
PAIRS = (1, 2, 3, 5, 6, 8, 9, 51, 52, 53, 54)  # lines with a count and an amount
# How the dollar sign is printed on: roll-forward lines, line 14, bucket lines, line 54; and whether "(1)" is repeated in one cell.
LAYOUTS = {"separate dollar": ("separate",) * 4 + (False,), "separate dollar, whole line number": ("separate",) * 4 + (True,),
           "attached dollar": ("attached",) * 4 + (False,), "no dollar": ("none", "attached", "none", "attached", False)}
# (amount, count) of the flows on lines 2, 3, 5, 6, 8 and of the three buckets
MONTHS = {
    "2030-01": (("0.00", 0), ("100.00", 1), ("1,000.00", 5), ("50.00", 1), ("150.00", 2), ("300.00", 3), ("200.00", 2), ("0.00", 0)),
    "2030-02": (("0.00", 0), ("0.00", 0), ("700.00", 4), ("0.00", 0), ("333.33", 3), ("310.00", 3), ("210.00", 2), ("90.00", 1)),
    "2030-03": (("0.00", 0), ("0.00", 0), ("600.00", 4), ("25.10", 1), ("401.57", 4), ("320.00", 3), ("220.00", 2), ("110.00", 1)),
    "2030-04": (("0.00", 0), ("10.00", 1), ("300.00", 2), ("0.00", 0), ("40.00", 1), ("60.00", 1), ("0.00", 0), ("0.00", 0)),
    "2030-05": (("0.00", 0), ("0.00", 0), ("310.00", 2), ("0.00", 0), ("55.55", 1), ("70.00", 1), ("35.00", 1), ("0.00", 0))}


def amount(text):
    return Decimal(text.replace(",", ""))


def series(pool):
    """Printed values of every month of one invented pool: line number -> (amount, count)."""
    balance, count, months = pool.original_balance, pool.original_receivable_count, {}
    for month in (m for m in MONTHS if pool.first <= m <= pool.last):
        flows, buckets = MONTHS[month][:5], MONTHS[month][5:]
        lines = {1: (f"{balance:,.2f}", f"{count:,}")} | {n: (a, str(c)) for n, (a, c) in zip(FLOWS, flows)}
        balance += amount(flows[0][0]) - sum(amount(a) for a, _ in flows[1:])
        count += flows[0][1] - sum(c for _, c in flows[1:])
        lines |= {9: (f"{balance:,.2f}", f"{count:,}"), 14: (f"{pool.original_balance:,.2f}", None),
                  15: (f"{balance / pool.original_balance * 100:.2f}", None)}
        lines |= {n: (a, str(c)) for n, (a, c) in zip((51, 52, 53), buckets)}
        lines[54] = (f"{sum(amount(a) for a, _ in buckets):,.2f}", str(sum(c for _, c in buckets)))
        months[month] = lines
    return months


def cells(line, printed, layout):
    """The filled cells of one line. A negative number is given as "(5.00" and its closing bracket gets a cell of its own."""
    rollforward, original, bucket, total, whole = LAYOUTS[layout]
    value, count = printed
    late = line > 50
    echo = [f"({line})"] if whole and not late else [f"({line}", ")"]
    row = [f"({line})", *echo, LABELS[line]] if late else [f"({line})", LABELS[line], *echo]
    row += [part for part in (count, ")" if count and count.startswith("(") else None) if part is not None]
    if line == 15:
        return row + [value] + [")"] * value.startswith("(") + ["%"]
    dollar = {14: original, 54: total}.get(line, bucket if late else rollforward)
    if dollar == "separate":
        row.append("$")
    elif dollar == "attached":
        value = "($" + value[1:] if value.startswith("(") else "$" + value
    return row + [value] + [")"] * value.startswith("(")


def certificate(pool=ONE, month="2030-01", layout="separate dollar", title="paragraph", number="two cells", open_label=False,
                values=None, edit=None, header=None, extra=""):
    """One invented certificate. values replaces printed values, edit changes the list of rows, header replaces dates."""
    year, m = map(int, month.split("-"))
    end = date(year + m // 12, m % 12 + 1, 1).toordinal() - 1
    last, paid = date.fromordinal(end), date.fromordinal(end + 15)
    head = {"distribution": f"{paid.month}/{paid.day}/{paid.year}", "start": f"{m}/1/{year}", "end": f"{m}/{last.day}/{year}",
            "number": str((year - pool.cutoff.year) * 12 + m - pool.cutoff.month)} | (header or {})
    lines = series(pool)[month] | (values or {})
    rows = [["Distribution Date:", head["distribution"]], ["Collection Period:", head["start"], "Through", head["end"]],
            *(cells(n, lines[n], layout) for n in LABELS), ["Net Losses in Current Collection Period", "$", "1.00"],
            ["Current Collection Period", head["number"]] if number == "two cells" else [f"Current Collection Period {head['number']}"]]
    rows = edit(rows) if edit else rows
    html = ""
    for row in rows:
        body = "".join(f"<TD><FONT>{c.replace('&', '&amp;').replace(' Delinq', '<BR>Delinq')}</FONT></TD><TD>&nbsp;</TD>" for c in row)
        if open_label and row[0] == "(1)":  # known fault: the label cell is not closed
            body = body.replace(LABELS[1] + "</FONT></TD>", LABELS[1])
        html += f"<TR>{body}</TR>\n"
    name = f"<P><B>{pool.trust}</B></P>" if title == "paragraph" else f"<TABLE><TR><TD>{pool.trust}</TD></TR></TABLE>"
    return f"<DOCUMENT><TEXT><HTML><BODY>{name}{extra}<TABLE>{html}</TABLE></BODY></HTML></TEXT></DOCUMENT>"


def read(**options):
    return source.parse(certificate(**options), POOLS)


def test_a_certificate_is_read_with_original_text_beside_each_value():
    record = read()
    assert record["trust"].value == ONE.trust
    assert (record["period_start"].text, record["period_start"].value) == ("1/1/2030", date(2030, 1, 1))
    assert (record["period_end"].value, record["distribution_date"].value) == (date(2030, 1, 31), date(2030, 2, 15))
    assert (record["period_number"].text, record["period_number"].value) == ("1", 1)
    assert (record["opening_balance"].text, record["opening_balance"].value) == ("$ 10,000.00", Decimal("10000.00"))
    assert (record["opening_receivable_count"].text, record["opening_receivable_count"].value) == ("100", 100)
    assert (record["reported_chargeoff_amount"].value, record["reported_chargeoff_receivable_count"].value) == (Decimal("150.00"), 2)
    assert (record["closing_balance"].value, record["closing_receivable_count"].value) == (Decimal("8700.00"), 91)
    assert (record["original_balance"].value, record["pool_factor"].value) == (Decimal("10000.00"), Decimal("87.00"))
    assert (record["delinquent_total_amount"].value, record["delinquent_total_receivable_count"].value) == (Decimal("500.00"), 5)


def test_fields_name_receivables_and_leave_out_what_is_not_compared():
    names = set(read())
    assert names == {
        "trust", "period_start", "period_end", "distribution_date", "period_number", "layout", "original_balance", "pool_factor",
        "opening_balance", "opening_receivable_count", "closing_balance", "closing_receivable_count",
        "pledged_amount", "pledged_receivable_count", "takeout_amount", "takeout_receivable_count",
        "principal_collections_amount", "paid_in_full_receivable_count", "purchased_amount", "purchased_receivable_count",
        "reported_chargeoff_amount", "reported_chargeoff_receivable_count",
        "delinquent_31_60_amount", "delinquent_31_60_receivable_count", "delinquent_61_90_amount", "delinquent_61_90_receivable_count",
        "delinquent_91_120_amount", "delinquent_91_120_receivable_count", "delinquent_total_amount", "delinquent_total_receivable_count"}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_every_known_dollar_layout_gives_the_same_values(layout):
    record, plain = read(layout=layout), read()
    assert {k: v.value for k, v in record.items() if k != "layout"} == {k: v.value for k, v in plain.items() if k != "layout"}
    assert record["layout"] == (layout, "title in paragraph", "period number in own cell", "label cell closed")


@pytest.mark.parametrize("option, name", [({"title": "cell"}, "title in table"), ({"number": "one cell"}, "period number in label cell"),
                                          ({"open_label": True}, "label cell of line 1 left open")])
def test_other_known_variants_are_named(option, name):
    record = read(**option)
    assert name in record["layout"]
    assert record["opening_balance"].value == Decimal("10000.00") and record["period_number"].value == 1


def test_a_date_split_by_a_font_tag_is_one_date():
    text = certificate().replace(">1/31/2030<", ">1</FONT><FONT>/31/2030<")
    assert source.parse(text, POOLS)["period_end"].value == date(2030, 1, 31)


def clean(message):
    """A message may hold digits only in the name of a pool, month, line, bucket, form or hash, and never a path or file name."""
    names = "|".join(re.escape(f"{p.name}") for p in POOLS)
    rest = re.sub(rf"\b(?:{names})(?: 2030-0[1-5])?(?= |:)|\bline \d{{1,2}}\b|\bSHA-256\b|\b10-D\b", "", message)
    assert not re.search(r"\d|[$%\\/]|\.htm|\.json", rest), message
    return message


def refuse(words, text=None, **options):
    with pytest.raises(ValueError, match=re.escape(words)) as stop:
        source.parse(text or certificate(**options), POOLS)
    clean(str(stop.value))


def on(line, change):
    """An edit that replaces one line by the list of rows that change returns."""
    return lambda rows: [new for row in rows for new in (change(row) if row[0] == f"({line})" else [row])]


@pytest.mark.parametrize("line", LABELS)
def test_a_changed_label_is_refused(line):
    refuse(f"line {line}", edit=on(line, lambda row: [[c + " net" if c == LABELS[line] else c for c in row]]))


@pytest.mark.parametrize("line", LABELS)
def test_a_missing_line_is_refused(line):
    refuse(f"line {line}", edit=on(line, lambda row: []))


@pytest.mark.parametrize("line", LABELS)
def test_a_repeated_line_is_refused(line):
    refuse(f"line {line}", edit=on(line, lambda row: [row, row]))


def test_a_label_under_another_number_is_refused():
    refuse("line 8", edit=lambda rows: rows + [["(77)", LABELS[8], "(77", ")", "2", "$", "150.00"]])
    refuse("line 3", edit=on(5, lambda row: [["(5)", LABELS[3], *row[2:]]]))


def test_two_lines_that_change_places_are_still_read_by_number_and_label():
    record = read(edit=lambda rows: rows[::-1])
    assert record["reported_chargeoff_amount"].value == Decimal("150.00") and record["takeout_amount"].value == Decimal("100.00")


@pytest.mark.parametrize("line", LABELS)
def test_an_extra_value_is_refused(line):
    refuse(f"line {line}", edit=on(line, lambda row: [row + ["7"]]))


@pytest.mark.parametrize("line", LABELS)
def test_a_missing_value_is_refused_and_is_not_zero(line):
    refuse(f"line {line}", edit=on(line, lambda row: [[c for c in row if not re.search(r"\.\d\d$", c)]]))


@pytest.mark.parametrize("line", PAIRS)
def test_a_missing_count_is_refused(line):
    def drop(row):
        place = next(i for i in range(len(row) - 1, 0, -1) if re.fullmatch(r"[\d,]+", row[i]))
        return [row[:place] + row[place + 1:]]
    refuse(f"line {line}", edit=on(line, drop))


@pytest.mark.parametrize("line", LABELS)
def test_a_row_split_in_two_is_refused(line):
    refuse(f"line {line}", edit=on(line, lambda row: [row[:4], row[4:]]))


def test_a_line_number_with_a_space_or_split_over_the_first_cells_is_refused():
    refuse("line 8", edit=on(8, lambda row: [["(8 )", *row[1:]]]))
    refuse("line 8", edit=on(8, lambda row: [["(8", ")", *row[1:]]]))
    refuse("line 8", edit=on(8, lambda row: [[c.replace("(8", "(9") if c == "(8" else c for c in row]]))


@pytest.mark.parametrize("text", ["1 50.00", "150 .00", "15,0.00", "1,50.00", "1500.00", "150.0", "150", "150.000", "150,00", "1.50.00",
                                  "USD 150.00", "n/a", "--150.00", "(-150.00)", "150.00)",
                                  "150.00-", "+150.00", "0,150.00", "050.00", "\u0661\u0665\u0660.00", "-", "$"])
def test_an_amount_outside_the_number_pattern_is_refused(text):
    refuse("line 8", values={8: (text, "2")})


@pytest.mark.parametrize("text", ["1 2", "1,23", "2.0", "1234", "", "\u2014", "2)", "two", "\u0662", "0,002"])
def test_a_count_outside_the_number_pattern_is_refused(text):
    refuse("line 8", values={8: ("150.00", text)})


def test_the_percent_sign_must_be_there():
    refuse("line 15", edit=on(15, lambda row: [row[:-1]]))
    refuse("line 15", edit=on(15, lambda row: [row[:-2] + ["87.0", "%"]]))
    refuse("line 15", edit=on(15, lambda row: [row[:-2] + ["087.00", "%"]]))


def test_printed_zero_and_dash_are_zero_and_the_kind_is_kept():
    record = read(layout="no dollar", month="2030-01", values={53: ("\u2014", "0"), 2: ("0.00", "0")})
    assert (record["delinquent_91_120_amount"].value, record["delinquent_91_120_amount"].zero) == (Decimal(0), "dash")
    assert (record["pledged_amount"].value, record["pledged_amount"].zero) == (Decimal(0), "number")
    assert (record["pledged_receivable_count"].value, record["pledged_receivable_count"].zero) == (0, "number")
    assert record["takeout_amount"].zero is None
    refuse("line 53", values={53: ("\u2013", "0")}, layout="no dollar")


@pytest.mark.parametrize("line", LABELS)
@pytest.mark.parametrize("layout", LAYOUTS)
def test_a_negative_number_keeps_its_sign(line, layout):
    count = "(5" if line in PAIRS else None
    record = read(layout=layout, values={line: ("(12.34", count)})
    fields = source.LINES[line]
    assert record[fields[1]].value == Decimal("-12.34") and record[fields[1]].text.endswith("(12.34 )".removeprefix("("))
    assert count is None or (record[fields[2]].value, record[fields[2]].text) == (-5, "(5 )")


@pytest.mark.parametrize("value, count", [("(12.34)", "(2)"), ("-12.34", "-2")])
def test_a_negative_number_in_one_cell_keeps_its_sign(value, count):
    record = read(edit=on(8, lambda row: [[{"150.00": value, "2": count}.get(c, c) for c in row]]))
    assert (record["reported_chargeoff_amount"].value, record["reported_chargeoff_receivable_count"].value) == (Decimal("-12.34"), -2)


def test_an_unknown_or_mixed_dollar_layout_is_refused():
    other = cells(8, ("150.00", "2"), "attached dollar")
    refuse("layout", edit=on(8, lambda row: [other]))
    refuse("layout", edit=on(8, lambda row: [cells(8, ("150.00", "2"), "separate dollar, whole line number")]))
    refuse("line 8", edit=on(8, lambda row: [["(8)", "(8", ")", LABELS[8], "2", "$", "150.00"]]))


def test_title_must_be_there_once_and_name_one_known_trust():
    refuse("title", text=certificate().replace(ONE.trust, "Another Trust 2030-1"))
    refuse("title", extra=f"<TABLE><TR><TD>{ONE.trust}</TD></TR></TABLE>")
    refuse("title", extra=f"<P>Prepared for {TWO.trust} as well</P>")


@pytest.mark.parametrize("start", ["Distribution Date:", "Collection Period:", "Current Collection Period"])
def test_header_rows_must_be_there_once_in_a_known_form(start):
    refuse(start, edit=lambda rows: [r for r in rows if not r[0].startswith(start)])
    refuse(start, edit=lambda rows: rows + [r for r in rows if r[0].startswith(start)])
    refuse(start, edit=lambda rows: [r + ["9"] if r[0].startswith(start) else r for r in rows])


def test_both_forms_of_the_period_number_at_once_are_refused():
    refuse("Current Collection Period", edit=lambda rows: rows + [["Current Collection Period 1"]])


@pytest.mark.parametrize("name, text", [("end", "2/30/2030"), ("end", "1 /31/2030"), ("end", "1/31/30"), ("start", "January 1, 2030"),
                                        ("distribution", "2030-02-15"), ("number", "1st"), ("number", "01"), ("number", "0")])
def test_a_malformed_date_or_period_number_is_refused(name, text):
    refuse("Period" if name != "distribution" else "Distribution Date:", header={name: text})


def test_unknown_markup_is_refused():
    text = certificate()
    refuse("nested", text=text.replace("<TABLE><TR>", "<TABLE><TR><TD><TABLE></TABLE></TD></TR><TR>", 1))
    refuse("struck", text=text.replace("150.00", "<STRIKE>150.00</STRIKE>"))
    refuse("line 8", text=text.replace(f"{LABELS[8]}</FONT></TD>", LABELS[8]))
    refuse("line 1", text=text.replace("<FONT>100</FONT></TD>", "<FONT>100</FONT>"))
    assert source.parse(text.replace("150.00", "150.00<STRIKE></STRIKE>"), POOLS)["reported_chargeoff_amount"].value == 150


def test_an_unrelated_open_cell_does_not_matter():
    text = certificate().replace("<FONT>1.00</FONT></TD>", "<FONT>1.00</FONT>")
    assert source.parse(text, POOLS)["layout"][3] == "label cell closed"


def records(pool=ONE, **changes):
    """Month -> record of one invented pool. changes replaces printed values of single months, as {"2030-02": {8: (...)}}."""
    return {month: source.parse(certificate(pool, month, values=changes.get("changes", {}).get(month)), POOLS) for month in series(pool)}


def failed(pool=ONE, **changes):
    return {(month, check): difference for month, check, difference in source.reconcile(pool, records(pool, **changes)) if difference != 0}


@pytest.mark.parametrize("unit", [0, 1])
@pytest.mark.parametrize("line, direction", [(2, 1), (3, -1), (5, -1), (6, -1), (8, -1)])
def test_each_flow_gets_its_direction_once(line, direction, unit):
    record = read(values={line: ("7.00", "7")})
    assert source.flow(record, line, unit) == direction * 7
    assert record[source.LINES[line][1 + unit]].value == 7  # the record itself keeps the printed sign
    assert source.flow(read(values={line: ("0.00", "0")}), line, unit) == 0


@pytest.mark.parametrize("line", LABELS)
@pytest.mark.parametrize("value", ["(7.00", "(0.00"])
def test_a_sign_against_the_documented_direction_stops(line, value):
    source.signs(read())
    with pytest.raises(ValueError, match=f"line {line} amount: unexpected sign") as stop:
        source.signs(read(values={line: (value, "7" if line in PAIRS else None)}))
    clean(str(stop.value))
    if line in PAIRS:
        with pytest.raises(ValueError, match=f"line {line} count: unexpected sign") as stop:
            source.signs(read(values={line: ("7.00", value[:2])}))
        clean(str(stop.value))


def test_an_undisturbed_pool_reconciles_in_every_check():
    results = source.reconcile(ONE, records())
    assert {check for _, check, _ in results} == set(source.CHECKS) and len(results) == 3 * len(source.CHECKS)
    assert not failed() and not failed(TWO)


def test_a_flow_is_not_subtracted_twice():
    """100.00 taken out of 1,000.00 leaves 900.00. Neither 1,100.00 nor 800.00 passes."""
    pool = ONE._replace(original_balance=Decimal("1000.00"), original_receivable_count=10)
    for closing, difference in (("900.00", 0), ("800.00", -100), ("1,100.00", 200)):
        values = {1: ("1,000.00", "10"), 3: ("100.00", "1")} | {n: ("0.00", "0") for n in (2, 5, 6, 8)}
        values |= {9: (closing, "9"), 14: ("1,000.00", None)}
        results = source.reconcile(pool, {"2030-01": read(values=values)})
        assert dict((check, d) for _, check, d in results)["amount roll-forward"] == difference


@pytest.mark.parametrize("line", FLOWS)
def test_amount_and_count_are_reconciled_apart(line):
    value, count = series(ONE)["2030-02"][line]
    sign = 1 if line == 2 else -1
    more = f"{amount(value) + Decimal('0.01'):,.2f}"
    assert failed(changes={"2030-02": {line: (more, count)}}) == {("2030-02", "amount roll-forward"): sign * Decimal("-0.01")}
    assert failed(changes={"2030-02": {line: (value, str(int(count) + 1))}}) == {("2030-02", "count roll-forward"): -sign}


def test_opening_must_equal_the_previous_closing():
    assert failed(changes={"2030-02": {1: ("8,700.01", "91")}})["2030-02", "amount continuity"] == Decimal("0.01")
    assert failed(changes={"2030-02": {1: ("8,700.00", "92")}})["2030-02", "count continuity"] == 1


def test_first_opening_must_equal_the_prospectus():
    pool = ONE._replace(original_balance=Decimal("9999.99"), original_receivable_count=99)
    results = {(m, c): d for m, c, d in source.reconcile(pool, records()) if d}
    assert (results["2030-01", "amount continuity"], results["2030-01", "count continuity"]) == (Decimal("0.01"), 1)
    assert [m for m, c in results if c == "original balance"] == ["2030-01", "2030-02", "2030-03"]


def test_buckets_original_balance_and_pool_factor():
    value, count = series(ONE)["2030-02"][54]
    assert failed(changes={"2030-02": {54: (value, "7")}}) == {("2030-02", "count buckets"): 1}
    assert failed(changes={"2030-02": {54: ("610.01", count)}}) == {("2030-02", "amount buckets"): Decimal("0.01")}
    assert set(failed(changes={"2030-02": {14: ("10,000.01", None)}})) == {("2030-02", "original balance")}
    assert failed(changes={"2030-02": {15: ("76.66", None)}}) == {("2030-02", "pool factor"): Decimal("-0.01")}


def test_a_gap_breaks_continuity_and_is_not_bridged():
    gap = records() | {"2030-02": None}
    results = {(m, c): d for m, c, d in source.reconcile(ONE, gap) if d != 0}
    assert results == {("2030-03", "amount continuity"): None, ("2030-03", "count continuity"): None}


def entry(pool=ONE, month="2030-01", **changes):
    """The manifest entry of one invented certificate, without its hash."""
    record = source.parse(certificate(pool, month), POOLS)
    accession = f"0009{pool.name[-1]}00000-30-{int(month[-2:]):06}"
    return {"pool": pool.name, "trust": pool.trust, "document_type": "servicer certificate", "sec_cik": pool.cik, "form_type": "10-D",
            "exhibit": "EX-99.1", "accession_number": accession, "distribution_date": str(record["distribution_date"].value),
            "collection_period_start": str(record["period_start"].value), "collection_period_end": str(record["period_end"].value),
            "sec_url": f"https://www.sec.gov/Archives/edgar/data/{pool.cik}/{accession.replace('-', '')}/c{month}.htm",
            "file": f"documents/{pool.name}/{accession}/c{month}.htm", "amendment_correction_duplicate": "none"} | changes


def test_a_certificate_must_match_its_manifest_entry():
    source.identify(read(), entry(), ONE)
    for name, value, words in (("collection_period_start", "2030-01-02", "period start"), ("collection_period_end", "2030-02-28", "period end"),
                               ("distribution_date", "2030-02-16", "distribution date")):
        with pytest.raises(ValueError, match=words):
            source.identify(read(), entry(**{name: value}), ONE)
    with pytest.raises(ValueError, match="trust"):
        source.identify(read(pool=TWO, month="2030-04"), entry(), ONE)


@pytest.mark.parametrize("header, words", [({"start": "1/2/2030"}, "whole month"), ({"end": "1/30/2030"}, "whole month"),
                                           ({"start": "12/1/2029"}, "whole month"), ({"number": "2"}, "period number")])
def test_the_period_is_one_whole_month_and_its_number_is_the_pool_age(header, words):
    record = read(header=header)
    row = entry(collection_period_start=str(record["period_start"].value), collection_period_end=str(record["period_end"].value))
    with pytest.raises(ValueError, match=words):
        source.identify(record, row, ONE)


def test_pool_age_counts_months_from_the_cutoff_across_a_year():
    old = TWO._replace(cutoff=date(2029, 6, 30))
    record = read(pool=old, month="2030-04")
    assert record["period_number"].value == 10
    source.identify(record, entry(TWO, "2030-04"), old)


def build(folder, change=None, texts=None):
    """An archive with both invented pools. change edits the list of manifest entries, texts replaces single certificates."""
    rows = [entry(pool, month) for pool in POOLS for month in series(pool)]
    for row in rows:
        month = row["collection_period_end"][:7]
        content = (texts or {}).get(month, certificate(ONE if row["pool"] == ONE.name else TWO, month)).encode()
        path = folder / row["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        row |= {"sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)}
    rows = change(rows) if change else rows
    (folder / "source-manifest.json").write_text(json.dumps({"documents": rows}))
    return folder


def run(folder, monkeypatch, capsys, ok):
    monkeypatch.setattr(source, "POOLS", POOLS)
    if ok:
        source.main(["--archive", str(folder)])
    else:
        with pytest.raises(SystemExit) as stop:
            source.main(["--archive", str(folder)])
        assert stop.value.code == 1
    output = capsys.readouterr()
    assert not output.err and str(folder) not in output.out and folder.as_posix() not in output.out and folder.name not in output.out
    for line in output.out.splitlines():
        if not re.fullmatch(r"\d files: [a-z1, ]+|\d of 5 certificates pass, \d of 2 pools complete", line):
            clean(line)
    return output.out


def test_a_sound_archive_passes_for_every_pool_and_month(tmp_path, monkeypatch, capsys):
    output = run(build(tmp_path), monkeypatch, capsys, True)
    for pool in POOLS:
        for month in series(pool):
            assert f"{pool.name} {month} amounts pass, counts pass, original balance and factor pass" in output
    assert "5 of 5 certificates pass, 2 of 2 pools complete" in output and "5 files: separate dollar, title in paragraph" in output
    assert "8,700.00" not in output and "8700" not in output  # results, never values


def test_the_archive_has_to_be_named(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("AEGIS_POOL_ARCHIVE", str(build(tmp_path)))
    with pytest.raises(SystemExit) as stop:
        source.main([])
    assert stop.value.code == 2 and "--archive" in capsys.readouterr().err


def replace(index, **changes):
    return lambda rows: [row | changes if i == index else row for i, row in enumerate(rows)]


@pytest.mark.parametrize("change, words", [
    (lambda rows: rows[:1] + rows[2:], "not in the manifest"),
    (lambda rows: rows + [rows[1]], "listed twice"),
    (replace(1, sha256="0" * 64), "SHA-256"),
    (replace(1, bytes=1), "SHA-256"),
    (replace(1, pool="2030-9"), "unknown pool"),
    (replace(1, trust=TWO.trust), "trust"),
    (replace(1, sec_cik=TWO.cik), "CIK"),
    (replace(1, accession_number="0009100000-30-000009"), "accession"),
    (replace(1, sec_url="https://www.sec.gov/Archives/edgar/data/9000002/000910000030000002/c2030-02.htm"), "accession"),
    (replace(1, file="documents/2030-1/c2030-02.htm"), "not found"),
    (lambda rows: [rows[0] | {k: rows[1][k] for k in ("file", "sha256", "bytes")}] + rows[2:], "accession"),
    (replace(1, form_type="10-D/A"), "original 10-D"),
    (replace(1, exhibit="EX-99.2"), "original 10-D"),
    (replace(1, amendment_correction_duplicate="corrects an earlier report"), "original 10-D"),
    (replace(1, collection_period_end="2030-01-31"), "two certificates"),
    (replace(2, collection_period_end="2030-04-30"), "outside"),
    (replace(1, file="../c2030-02.htm"), "outside the archive"),
    (replace(1, file="documents/../../c2030-02.htm"), "outside the archive"),
    (replace(1, file="C:/c2030-02.htm"), "outside the archive"),
    (replace(1, file="/c2030-02.htm"), "outside the archive"),
    (replace(1, file="documents\\..\\..\\c2030-02.htm"), "outside the archive"),
    (lambda rows: [{k: v for k, v in rows[0].items() if k != "sha256"}] + rows[1:], "lacks"),
])
def test_a_faulty_manifest_stops_before_any_certificate_is_read(change, words, tmp_path, monkeypatch, capsys):
    output = run(build(tmp_path, change), monkeypatch, capsys, False)
    assert words in output and "pass" not in output


def test_an_address_under_the_depositor_is_known_and_any_other_is_not(tmp_path, monkeypatch, capsys):
    address = entry(month="2030-02")["sec_url"]
    build(tmp_path, replace(1, sec_url=address.replace(ONE.cik, source.DEPOSITOR)))
    assert "5 of 5 certificates pass" in run(tmp_path, monkeypatch, capsys, True)
    build(tmp_path, replace(1, sec_url=address.replace(ONE.cik, "9000003")))
    assert "accession" in run(tmp_path, monkeypatch, capsys, False)


@pytest.mark.parametrize("start", ["https://example.com/Archives/edgar/data/", "http://www.sec.gov/Archives/edgar/data/",
                                   "https://www.sec.gov/other/data/", "https://www.sec.gov.example.com/Archives/edgar/data/"])
def test_an_address_outside_the_sec_archive_is_refused(start, tmp_path, monkeypatch, capsys):
    address = entry(month="2030-02")["sec_url"].replace("https://www.sec.gov/Archives/edgar/data/", start)
    build(tmp_path, replace(1, sec_url=address))
    assert "accession number does not fit its folder and address" in run(tmp_path, monkeypatch, capsys, False)


def test_a_missing_report_is_named(tmp_path, monkeypatch, capsys):
    build(tmp_path, lambda rows: rows[:1] + rows[2:])
    (tmp_path / entry(month="2030-02")["file"]).unlink()
    assert "2030-1 2030-02: no certificate" in run(tmp_path, monkeypatch, capsys, False)


def test_missing_or_unlisted_files_stop(tmp_path, monkeypatch, capsys):
    build(tmp_path)
    extra = tmp_path / "documents/2030-1/extra.htm"
    extra.write_text("x")
    assert "STOP 2030-1: a file in the archive is not in the manifest" in run(tmp_path, monkeypatch, capsys, False)
    extra.unlink()
    (tmp_path / entry()["file"]).unlink()
    assert "STOP 2030-1 2030-01: file not found" in run(tmp_path, monkeypatch, capsys, False)
    (tmp_path / "source-manifest.json").write_text("{")
    assert "STOP source manifest cannot be read" in run(tmp_path, monkeypatch, capsys, False)
    (tmp_path / "source-manifest.json").unlink()
    assert "STOP source manifest cannot be read" in run(tmp_path, monkeypatch, capsys, False)


def test_a_link_out_of_the_archive_is_refused(tmp_path, monkeypatch, capsys):
    inside, outside = tmp_path / "in", tmp_path / "out"
    build(inside)
    (inside / "documents/2030-1").rename(outside)
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(outside), str(inside / "documents/2030-1"))
    else:
        (inside / "documents/2030-1").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(source, "POOLS", POOLS)
    with pytest.raises(SystemExit):
        source.main(["--archive", str(inside)])
    output = capsys.readouterr().out
    assert "outside the archive" in output and str(tmp_path) not in output


def test_one_bad_certificate_is_named_and_the_others_still_get_a_result(tmp_path, monkeypatch, capsys):
    bad = certificate(month="2030-02", edit=on(8, lambda row: []))
    output = run(build(tmp_path, texts={"2030-02": bad}), monkeypatch, capsys, False)
    assert "2030-1 2030-02 STOP line 8: line number missing" in output
    assert "2030-1 2030-01 amounts pass" in output and "2030-2 2030-05 amounts pass" in output
    assert "2030-1 2030-03 FAIL amount continuity: previous month not read" in output
    assert "3 of 5 certificates pass" in output and "1 of 2 pools complete" in output


@pytest.mark.parametrize("line, value, check", [
    (8, ("333.34", "3"), "amount roll-forward"), (8, ("333.33", "4"), "count roll-forward"),
    (54, ("610.01", "6"), "amount buckets"), (54, ("610.00", "7"), "count buckets"),
    (14, ("10,000.01", None), "original balance"), (15, ("76.66", None), "pool factor")])
def test_a_difference_is_named_with_pool_period_and_check_but_never_its_size(line, value, check, tmp_path, monkeypatch, capsys):
    bad = certificate(month="2030-02", values={line: value})
    output = run(build(tmp_path, texts={"2030-02": bad}), monkeypatch, capsys, False)
    assert f"2030-1 2030-02 FAIL {check}: does not reconcile\n" in output and "4 of 5 certificates pass" in output


def test_every_failed_check_of_a_month_is_named(tmp_path, monkeypatch, capsys):
    bad = certificate(month="2030-02", values={1: ("8,700.01", "92")})
    output = run(build(tmp_path, texts={"2030-02": bad}), monkeypatch, capsys, False)
    checks = ("amount roll-forward", "count roll-forward", "amount continuity", "count continuity")
    assert "2030-1 2030-02 FAIL " + "; ".join(f"{check}: does not reconcile" for check in checks) + "\n" in output


@pytest.mark.parametrize("values, words", [
    ({8: ("987,65.43", "3")}, "line 8: amount malformed"), ({8: ("333.33", "9 87")}, "line 8: count malformed"),
    ({8: ("(987.65", "3")}, "line 8 amount: unexpected sign"), ({8: ("333.33", "(987")}, "line 8 count: unexpected sign"),
    ({8: ("private words", "3")}, "line 8: amount malformed"), ({15: ("9876.5", None)}, "line 15: amount malformed")])
def test_a_bad_value_is_refused_without_being_repeated(values, words, tmp_path, monkeypatch, capsys):
    bad = certificate(month="2030-02", values=values)
    output = run(build(tmp_path, texts={"2030-02": bad}), monkeypatch, capsys, False)
    assert f"2030-1 2030-02 STOP {words}\n" in output and "987" not in output and "private" not in output


@pytest.mark.parametrize("header, words", [({"end": "2/30/2030"}, "Collection Period: date malformed"),
                                           ({"distribution": "private-987"}, "Distribution Date: date malformed"),
                                           ({"number": "9" * 5000}, "Current Collection Period: period number malformed")])
def test_a_bad_header_is_refused_without_being_repeated(header, words, tmp_path, monkeypatch, capsys):
    output = run(build(tmp_path, texts={"2030-02": certificate(month="2030-02", header=header)}), monkeypatch, capsys, False)
    assert f"2030-1 2030-02 STOP {words}\n" in output and "private" not in output


def test_an_error_of_the_html_parser_is_not_repeated(tmp_path, monkeypatch, capsys):
    def fail(self, data):
        raise AssertionError("private 987.65 at C:/private/file.htm")
    build(tmp_path)
    monkeypatch.setattr(source.Document, "handle_data", fail)
    output = run(tmp_path, monkeypatch, capsys, False)
    assert "2030-1 2030-01 STOP certificate cannot be read\n" in output and "private" not in output


@pytest.mark.parametrize("error", [OSError(5, "private", "C:/private/file.htm"), RuntimeError("C:/private/file.htm 987.65")])
def test_an_unexpected_error_stops_without_its_text_or_a_traceback(error, tmp_path, monkeypatch, capsys):
    def fail(*_):
        raise error
    build(tmp_path)
    monkeypatch.setattr(source, "reconcile", fail)
    assert run(tmp_path, monkeypatch, capsys, False) == "STOP unexpected error\n"


@pytest.mark.parametrize("change, words", [
    (replace(1, file="documents/2030-1/private-987.htm"), "2030-1 2030-02: file not found"),
    (replace(1, file="C:/private/987.htm"), "2030-1 2030-02: file lies outside the archive"),
    (replace(1, sha256="0" * 64), "2030-1 2030-02: file differs from its SHA-256 or size in the manifest"),
    (replace(1, pool="private-987"), "manifest entry: unknown pool"),
    (replace(1, collection_period_end="private-987"), "2030-1: reporting month outside the expected periods"),
    (replace(1, file="documents/private\x00987.htm"), "2030-1 2030-02: entry lacks a field or is malformed"),
    (lambda rows: rows + ["private-987"], "manifest entry: entry lacks a field or is malformed")])
def test_a_manifest_error_names_pool_and_period_but_no_path_or_entry_text(change, words, tmp_path, monkeypatch, capsys):
    output = run(build(tmp_path, change), monkeypatch, capsys, False)
    assert output.startswith("STOP ") and words in output and "private" not in output and "987" not in output


def test_a_wrong_command_line_does_not_repeat_its_arguments(capsys):
    for arguments in (["--archive", "C:/private", "folder/987.65"], ["C:/private/987.65"], ["--archive"]):
        with pytest.raises(SystemExit) as stop:
            source.main(arguments)
        output = capsys.readouterr()
        assert stop.value.code == 2 and "--archive FOLDER" in output.err
        assert not output.out and "private" not in output.err and "987" not in output.err


def test_a_swapped_certificate_a_negative_and_a_non_ascii_byte_stop(tmp_path, monkeypatch, capsys):
    texts = {"2030-01": certificate(TWO, "2030-04"), "2030-02": certificate(month="2030-02", values={8: ("(333.33", "3")}),
             "2030-03": certificate(month="2030-03") + "\u2014"}
    output = run(build(tmp_path, texts=texts), monkeypatch, capsys, False)
    assert "2030-1 2030-01 STOP trust differs from the manifest" in output
    assert "2030-1 2030-02 STOP line 8 amount: unexpected sign" in output
    assert "2030-1 2030-03 STOP file is not plain ASCII" in output


def test_the_three_pools_are_the_agreed_ones():
    assert [(p.name, p.cik, p.first, p.last) for p in source.POOLS] == [
        ("2024-1", "2006743", "2024-01", "2026-11"), ("2024-3", "2029465", "2024-07", "2026-11"), ("2025-1", "2050168", "2025-01", "2026-11")]
    assert [len(source.expected(p)) for p in source.POOLS] == [35, 29, 23]


def test_the_module_names_no_local_path_and_no_loan_count():
    text = Path(source.__file__).read_text(encoding="utf-8")
    assert "loan_count" not in text and "environ" not in text and not re.search(r"\b[A-Za-z]:[\\/]|/Users/|/home/", text)


@pytest.mark.skipif(not os.environ.get("AEGIS_POOL_ARCHIVE"), reason="NOT RUN: AEGIS_POOL_ARCHIVE does not name the private SEC archive")
def test_the_real_archive_passes(capsys):
    source.main(["--archive", os.environ["AEGIS_POOL_ARCHIVE"]])
    output = capsys.readouterr().out
    assert "87 of 87 certificates pass" in output and "3 of 3 pools complete" in output
