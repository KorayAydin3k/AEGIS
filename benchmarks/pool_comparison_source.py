"""Read and reconcile the servicer certificates of three public auto pools. No rate is computed and no pool is compared."""
import argparse
import hashlib
import json
import re
from collections import Counter
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from html.parser import HTMLParser
from pathlib import Path, PureWindowsPath
from typing import NamedTuple


class Refusal(ValueError):
    """The only error whose text is printed. It holds fixed words and names from this file, never a value, text or path from a source."""


class Pool(NamedTuple):
    name: str
    trust: str
    cik: str
    cutoff: date
    first: str
    last: str
    original_balance: Decimal
    original_receivable_count: int


# Cutoff date, balance and number of receivables as of that date: final prospectus (Rule 424(b)) of each trust on SEC EDGAR.
POOLS = (
    Pool("2024-1", "Bridgecrest Lending Auto Securitization Trust 2024-1", "2006743", date(2023, 12, 31), "2024-01", "2026-11", Decimal("700000143.00"), 30070),
    Pool("2024-3", "Bridgecrest Lending Auto Securitization Trust 2024-3", "2029465", date(2024, 6, 30), "2024-07", "2026-11", Decimal("800000007.22"), 39836),
    Pool("2025-1", "Bridgecrest Lending Auto Securitization Trust 2025-1", "2050168", date(2024, 12, 31), "2025-01", "2026-11", Decimal("725000004.24"), 34784))
DEPOSITOR = "1974820"  # Bridgecrest Auto Funding LLC, joint filer. The 2026 documents stand under its number on SEC EDGAR.
ARCHIVES = "https://www.sec.gov/Archives/edgar/data"
MANIFEST = "source-manifest.json"


class Printed(NamedTuple):
    """A value with the text it was read from."""
    text: str
    value: object
    zero: str | None = None  # "number" or "dash" if zero was printed. A value that is not printed is an error, never zero.


LINES = {
    1: ("Beginning Pool Balance of the Collection Period", "opening_balance", "opening_receivable_count"),
    2: ("Collateral Pledged (Subsequent Receivables Acquired in Collection Period)", "pledged_amount", "pledged_receivable_count"),
    3: ("Collateral Takeout & Unwinds", "takeout_amount", "takeout_receivable_count"),
    5: ("Total collections allocable to principal & Units Paid in Full", "principal_collections_amount", "paid_in_full_receivable_count"),
    6: ("Purchased Receivables & receivables purchased pursuant to Receivables Contribution Agreement", "purchased_amount", "purchased_receivable_count"),
    8: ("Charged-off Losses (system current period)", "reported_chargeoff_amount", "reported_chargeoff_receivable_count"),
    9: ("Ending Pool Balance of the Collection Period {(1) + (2) minus sum of [(3), (5), (6), (8)]}", "closing_balance", "closing_receivable_count"),
    14: ("Original Pool Balance as of Cutoff Date", "original_balance", None),
    15: ("The Pool Factor as of the close of business on the last day set forth above {(9) / (14)}", "pool_factor", None),
    51: ("31-60", "delinquent_31_60_amount", "delinquent_31_60_receivable_count"),
    52: ("61-90", "delinquent_61_90_amount", "delinquent_61_90_receivable_count"),
    53: ("91-120", "delinquent_91_120_amount", "delinquent_91_120_receivable_count"),
    54: ("Total Delinquencies", "delinquent_total_amount", "delinquent_total_receivable_count")}
# Where the dollar sign stands on the roll-forward lines, line 14, the bucket lines and line 54, and whether the repeated
# line number of lines 1 to 15 fills one cell. A certificate has to fit one of these layouts as a whole.
LAYOUTS = {
    ("separate", "separate", "separate", "separate", False): "separate dollar",
    ("separate", "separate", "separate", "separate", True): "separate dollar, whole line number",
    ("attached", "attached", "attached", "attached", False): "attached dollar",
    ("none", "attached", "none", "attached", False): "no dollar"}  # the first and last line of a column still show it
WHOLE = r"(?:[1-9]\d{0,2}(?:,\d{3})*|0)"
AMOUNT, COUNT, FACTOR = WHOLE + r"\.\d\d", WHOLE, r"(?:[1-9]\d{0,2}|0)\.\d\d"
# Every line prints plain numbers and its label says which way it moves the pool: (9) = (1) + (2) minus sum of [(3), (5), (6), (8)].
# flow() is the only place that applies a direction. A printed minus or bracket would contradict this table and stops the run.
DIRECTION = {2: 1, 3: -1, 5: -1, 6: -1, 8: -1}
UNITS = ("amount", "count")
CHECKS = ("amount roll-forward", "count roll-forward", "amount continuity", "count continuity", "amount buckets", "count buckets",
          "original balance", "pool factor")
BLOCKS = {"p", "div", "br", "table", "tr", "td", "th", "title", "text", "document", "body", "html"}


class Document(HTMLParser):
    """Filled cells of every row as (text, closed), and the text of every block. A tag inside a word or number does not split it."""

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.rows, self.blocks, self.cell, self.tables, self.struck = [], [("", False)], None, 0, 0
        self.feed(text)
        self.close()
        self.finish(False)

    def finish(self, closed):
        if self.cell is not None:
            words = " ".join(self.cell.split())
            if words:
                self.rows[-1].append((words, closed))
            self.cell = None

    def block(self, tag):
        if tag in BLOCKS:
            self.blocks.append(("", self.tables > 0))
            if self.cell is not None:
                self.cell += " "

    def handle_starttag(self, tag, attributes):
        if tag == "table":
            self.tables += 1
            if self.tables > 1:
                raise Refusal("nested table")
        if tag in ("tr", "td", "th"):
            self.finish(False)  # HTML closes an open cell here
        if tag == "tr" or tag in ("td", "th") and not self.rows:
            self.rows.append([])
        if tag in ("td", "th"):
            self.cell = ""
        self.struck += tag in ("strike", "s", "del")
        self.block(tag)

    def handle_endtag(self, tag):
        if tag in ("tr", "td", "th"):
            self.finish(tag != "tr")
        if tag == "table":
            self.tables -= 1
        self.struck -= tag in ("strike", "s", "del")
        self.block(tag)

    def handle_data(self, data):
        if self.struck and data.strip():
            raise Refusal("struck text")
        text, inside = self.blocks[-1]
        self.blocks[-1] = (text + data, inside)
        if self.cell is not None:
            self.cell += data


def day(text):
    if not re.fullmatch(r"[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}", text):
        raise Refusal("date malformed")
    month, number, year = map(int, text.split("/"))
    try:
        return Printed(text, date(year, month, number))
    except ValueError:
        raise Refusal("date malformed") from None


def number(cells, pattern, make, dash=False):
    """Read one number from the front of cells. A closing bracket may have a cell of its own. The sign stays as printed."""
    unit = "count" if make is int else "amount"
    if not cells:
        raise Refusal(f"{unit} missing")
    first = cells.pop(0)
    if dash and first == "\u2014":
        return Printed(first, make(0), "dash")
    text = first
    if first.startswith("(") and not first.endswith(")") and cells[:1] == [")"]:
        text += " " + cells.pop(0)
    match = re.fullmatch(rf"(?:(\()\$?|(-))?\$?({pattern})(?: ?(\)))?", text, re.ASCII)
    if not match or bool(match[1]) != bool(match[4]) or text.count("$") > 1 or "-$" in text:
        raise Refusal(f"{unit} malformed")
    try:
        value = make(match[3].replace(",", ""))
    except ValueError:  # more digits than int() accepts
        raise Refusal(f"{unit} malformed") from None
    return Printed(text, -value if match[1] or match[2] else value, None if value else "number")


def money(cells):
    """An amount and the place of its dollar sign."""
    if cells[:1] == ["$"]:
        del cells[0]
        if cells and "$" in cells[0]:
            raise Refusal("second dollar sign")
        printed = number(cells, AMOUNT, Decimal)
        return printed._replace(text="$ " + printed.text), "separate"
    printed = number(cells, AMOUNT, Decimal, dash=True)
    return printed, "attached" if "$" in printed.text else "none"


def line_row(rows, line):
    """The one row with this line number and this label. Neither is accepted without the other, and place does not count."""
    label = LINES[line][0]
    numbered = [row for row in rows if row and row[0][0] == f"({line})"]
    if len(numbered) != 1:
        raise Refusal("line number repeated" if numbered else "line number missing")
    labelled = [row for row in rows if label in [text for text, _ in row]]
    if len(labelled) != 1 or labelled[0] is not numbered[0]:
        raise Refusal("label does not belong to this line number alone")
    row = numbered[0]
    # One known fault: the label cell of line 1 is not closed before the next cell.
    left_open = [text for text, closed in row if not closed]
    if left_open and (line, left_open) != (1, [label]):
        raise Refusal("cell left open")
    return [text for text, _ in row], bool(left_open)


def read_line(rows, line, record):
    """Put the values of one line into the record. Returns dollar place, whole line number and open label cell."""
    label, amount, count = LINES[line]
    cells, left_open = line_row(rows, line)
    del cells[0]
    late = line > 50  # lines 51 to 54 repeat the line number before the label, the others after it
    if not late and cells.pop(0) != label:
        raise Refusal("label out of place")
    whole = cells[:1] == [f"({line})"]
    if not whole and cells[:2] != [f"({line}", ")"]:
        raise Refusal("repeated line number missing")
    del cells[:1 if whole else 2]
    if late and (whole or cells.pop(0) != label):
        raise Refusal("label out of place")
    if count:
        record[count] = number(cells, COUNT, int)
        if "$" in record[count].text:
            raise Refusal("dollar sign on a count")
    if line == 15:
        record[amount], dollar = number(cells, FACTOR, Decimal), None
        if cells != ["%"] or "$" in record[amount].text:
            raise Refusal("percent sign")
        cells = []
    else:
        record[amount], dollar = money(cells)
    if cells:
        raise Refusal("extra value")
    return dollar, whole, left_open


def one_row(rows, start, shapes):
    """The one header row that starts with these words. Each shape is a pattern for every cell of the row."""
    found = [[text for text, _ in row] for row in rows if row and row[0][0].startswith(start)]
    if len(found) != 1:
        raise Refusal(f"{start} {'repeated' if found else 'missing'}")
    for shape in shapes:
        if len(shape) == len(found[0]) and all(re.fullmatch(p, c, re.ASCII) for p, c in zip(shape, found[0])):
            return found[0]
    raise Refusal(f"{start} in an unknown form")


def parse(text, pools):
    """One certificate as named values with their original text. Stops at anything that is not a known layout.

    Known variants besides LAYOUTS: the title stands in a paragraph or in a table, the period number has a cell of its own or
    stands in the cell of its label, and the label cell of line 1 may be left open. Every record names the variant it has."""
    document = Document(text)
    rows, record = document.rows, {}
    blocks = [(" ".join(block.split()), inside) for block, inside in document.blocks]
    titles = [(name, inside) for name, inside in blocks if name in {p.trust for p in pools}]
    if len(titles) != 1:
        raise Refusal(f"title of a known trust {'repeated' if titles else 'missing'}")
    trust, inside = titles[0]
    if any(p.trust != trust and p.trust in name for p in pools for name, _ in blocks):
        raise Refusal("title and text name different trusts")
    record["trust"] = Printed(trust, trust)
    slash = r"\S+"
    paid = one_row(rows, "Distribution Date:", [("Distribution Date:", slash)])
    period = one_row(rows, "Collection Period:", [("Collection Period:", slash, "Through", slash)])
    age = one_row(rows, "Current Collection Period", [("Current Collection Period", r"[1-9]\d*"), (r"Current Collection Period [1-9]\d*",)])
    for name, start, printed in (("period_start", "Collection Period:", period[1]), ("period_end", "Collection Period:", period[3]),
                                 ("distribution_date", "Distribution Date:", paid[1])):
        try:
            record[name] = day(printed)
        except Refusal as error:
            raise Refusal(f"{start} {error}") from None
    printed = age[-1].split()[-1]
    try:
        record["period_number"] = Printed(printed, int(printed))
    except ValueError:  # more digits than int() accepts
        raise Refusal("Current Collection Period: period number malformed") from None
    dollar, whole, left_open = {}, {}, False
    for line in LINES:
        try:
            dollar[line], whole[line], fault = read_line(rows, line, record)
        except Refusal as error:
            raise Refusal(f"line {line}: {error}") from None
        left_open |= fault
    groups = [{dollar[n] for n in group} for group in ((1, 2, 3, 5, 6, 8, 9), (14,), (51, 52, 53), (54,))]
    groups.append({whole[n] for n in LINES if n <= 15})
    layout = LAYOUTS.get(tuple(g.pop() for g in groups)) if all(len(g) == 1 for g in groups) else None
    if layout is None:
        raise Refusal("unknown layout of dollar signs or line numbers")
    record["layout"] = (layout, "title in table" if inside else "title in paragraph",
                        "period number in own cell" if len(age) == 2 else "period number in label cell",
                        "label cell of line 1 left open" if left_open else "label cell closed")
    return record


def printed(record, line, unit):
    """The value of a line as printed. unit 0 is the amount, 1 the receivable count."""
    return record[LINES[line][1 + unit]].value


def signs(record):
    for line, (_, *fields) in LINES.items():
        for unit, field in zip(UNITS, fields):
            if field and re.search(r"[(-]", record[field].text):
                raise Refusal(f"line {line} {unit}: unexpected sign")


def flow(record, line, unit):
    """What a line adds to the pool, positive or negative."""
    return DIRECTION[line] * printed(record, line, unit)


def identify(record, row, pool):
    """The certificate has to be the one its manifest entry describes, for one whole month, at the right pool age."""
    if not record["trust"].value == row["trust"] == pool.trust:
        raise Refusal("trust differs from the manifest")
    for field, name in (("period_start", "collection_period_start"), ("period_end", "collection_period_end"), ("distribution_date", "distribution_date")):
        if str(record[field].value) != row[name]:
            raise Refusal(f"{field.replace('_', ' ')} differs from the manifest")
    start, end = record["period_start"].value, record["period_end"].value
    if start.day != 1 or (end + timedelta(1)).day != 1 or (start.year, start.month) != (end.year, end.month):
        raise Refusal("collection period is not one whole month")
    if record["period_number"].value != (end.year - pool.cutoff.year) * 12 + end.month - pool.cutoff.month:
        raise Refusal("period number differs from the months since the cutoff date")


def reconcile(pool, records):
    """(month, check, difference) for every month that was read. Exact, so every difference but zero is a failure.
    None means that the month before was not read. Amounts and counts never share a check."""
    results, before, first = [], None, True
    for month, record in records.items():
        if record is None:
            before, first = None, False
            continue
        values = []
        for unit in (0, 1):
            values.append(printed(record, 9, unit) - printed(record, 1, unit) - sum(flow(record, line, unit) for line in DIRECTION))
        for unit in (0, 1):
            closing = (pool.original_balance, pool.original_receivable_count)[unit] if first else before and printed(before, 9, unit)
            values.append(None if closing is None else printed(record, 1, unit) - closing)
        for unit in (0, 1):
            values.append(printed(record, 54, unit) - sum(printed(record, line, unit) for line in (51, 52, 53)))
        original = printed(record, 14, 0)
        values.append(original - pool.original_balance)
        factor = (printed(record, 9, 0) / original * 100).quantize(Decimal("0.01"), ROUND_HALF_UP) if original else None
        values.append(None if factor is None else printed(record, 15, 0) - factor)
        results += [(month, check, value) for check, value in zip(CHECKS, values)]
        before, first = record, False
    return results


def expected(pool):
    """Every month from the first to the last expected collection period."""
    year, month = map(int, pool.first.split("-"))
    months = [pool.first]
    while months[-1] < pool.last:
        year, month = year + month // 12, month % 12 + 1
        months.append(f"{year}-{month:02}")
    return months


def locate(archive, file):
    """The path of a listed file. It has to stay inside the archive, links included. Windows rules cover both systems."""
    listed = PureWindowsPath(file)
    path = archive.joinpath(*listed.parts)
    if listed.drive or listed.root or ".." in listed.parts or not path.resolve().is_relative_to(archive.resolve()):
        raise Refusal("file lies outside the archive")
    return path


def subject(row, pools):
    """The pool and month an entry stands for, taken from the constants. Text of the entry itself is never printed."""
    if not isinstance(row, dict):
        return "manifest entry"
    pool = next((p for p in pools if p.name == row.get("pool")), None)
    month = next((m for m in expected(pool) if m == str(row.get("collection_period_end"))[:7]), None) if pool else None
    return " ".join(filter(None, (pool and pool.name, month))) or "manifest entry"


def check_entry(archive, row, pools, paths, found):
    """Check one entry against its file. Adds the path to paths and a certificate to found."""
    path = locate(archive, row["file"])
    if path in paths:
        raise Refusal("file is listed twice")
    paths.add(path)
    try:
        content = path.read_bytes()
    except OSError:
        raise Refusal("file not found") from None
    if hashlib.sha256(content).hexdigest() != row["sha256"] or len(content) != row["bytes"]:
        raise Refusal("file differs from its SHA-256 or size in the manifest")
    if row["document_type"] != "servicer certificate":
        return
    pool = next((p for p in pools if p.name == row["pool"]), None)
    if pool is None:
        raise Refusal("unknown pool")
    if row["trust"] != pool.trust or row["sec_cik"] != pool.cik:
        raise Refusal("trust or CIK is not that of the pool")
    accession = row["accession_number"]
    addresses = [f"{ARCHIVES}/{cik}/{accession.replace('-', '')}/{path.name}" for cik in (pool.cik, DEPOSITOR)]
    if PureWindowsPath(row["file"]).parts[:-1] != ("documents", pool.name, accession) or row["sec_url"] not in addresses:
        raise Refusal("accession number does not fit its folder and address")
    if (row["form_type"], row["exhibit"], row["amendment_correction_duplicate"]) != ("10-D", "EX-99.1", "none"):
        raise Refusal("not the certificate of an original 10-D")
    month = row["collection_period_end"][:7]
    if month not in expected(pool):
        raise Refusal("reporting month outside the expected periods")
    if (pool, month) in found:
        raise Refusal("two certificates")
    found[pool, month] = row, content


def sources(archive, pools):
    """Check the whole manifest against the files, then return (pool, month) -> (entry, content) of the certificates."""
    try:
        rows = json.loads((archive / MANIFEST).read_bytes())["documents"]
    except (OSError, ValueError, KeyError, TypeError):
        raise Refusal("source manifest cannot be read") from None
    paths, found = set(), {}
    for row in rows:
        try:
            check_entry(archive, row, pools, paths, found)
        except Refusal as error:
            raise Refusal(f"{subject(row, pools)}: {error}") from None
        except (KeyError, TypeError, AttributeError, ValueError, OSError):
            raise Refusal(f"{subject(row, pools)}: entry lacks a field or is malformed") from None
    for path in sorted((archive / "documents").rglob("*")):
        if path.is_file() and path not in paths:
            pool = next((p.name for p in pools if p.name in path.relative_to(archive).parts), "archive")
            raise Refusal(f"{pool}: a file in the archive is not in the manifest")
    for pool in pools:
        for month in expected(pool):
            if (pool, month) not in found:
                raise Refusal(f"{pool.name} {month}: no certificate")
    return found


def read_pool(pool, found, pools):
    """Month -> record, or None where the certificate was stopped, and month -> reason."""
    records, stopped = {}, {}
    for month in expected(pool):
        row, content = found[pool, month]
        try:
            if not content.isascii():
                raise Refusal("file is not plain ASCII")
            record = parse(content.decode("ascii"), pools)
            identify(record, row, pool)
            signs(record)
        except Refusal as error:
            record, stopped[month] = None, str(error)
        except Exception:  # the HTML parser quotes the source in its own errors
            record, stopped[month] = None, "certificate cannot be read"
        records[month] = record
    return records, stopped


def report(archive):
    """Print a result for every pool and month. True if every certificate passes."""
    found = sources(archive, POOLS)
    passed, complete, layouts = 0, 0, Counter()
    for pool in POOLS:
        records, stopped = read_pool(pool, found, POOLS)
        failures = {}
        for month, check, difference in reconcile(pool, records):
            if difference != 0:
                reason = "previous month not read" if difference is None else "does not reconcile"
                failures.setdefault(month, []).append(f"{check}: {reason}")
        for month, record in records.items():
            if record:
                layouts[record["layout"]] += 1
            if month in stopped:
                print(f"{pool.name} {month} STOP {stopped[month]}")
            elif month in failures:
                print(f"{pool.name} {month} FAIL {'; '.join(failures[month])}")
            else:
                print(f"{pool.name} {month} amounts pass, counts pass, original balance and factor pass")
        good = len(records) - len(stopped) - len(failures)
        passed, complete = passed + good, complete + (good == len(records))
    for layout, number in sorted(layouts.items()):
        print(f"{number} files: {', '.join(layout)}")
    print(f"{passed} of {len(found)} certificates pass, {complete} of {len(POOLS)} pools complete")
    return passed == len(found)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        """The usual message repeats the arguments, and these can be a local path."""
        self.exit(2, "Wrong command line. Use --archive FOLDER and nothing else.\n")


def main(arguments=None):
    """Printed are only pools, months, names of lines and checks, fixed categories, layouts and numbers of files."""
    parser = Parser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True, metavar="FOLDER", help="Folder that holds " + MANIFEST)
    archive = parser.parse_args(arguments).archive
    try:
        passed = report(archive)
    except Refusal as error:
        print(f"STOP {error}")
        passed = False
    except Exception:  # a traceback would show local paths
        print("STOP unexpected error")
        passed = False
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
