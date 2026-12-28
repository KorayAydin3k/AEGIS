"""The recorded study around the early warning rules, on invented exhibits in temporary folders only."""
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path("benchmarks").resolve()))
import early_warning_run as run  # noqa: E402
import early_warning_sources as sources  # noqa: E402
import early_warning_stamp as stamping  # noqa: E402

OPENSSL = shutil.which("openssl") or run.OPENSSL
needs_openssl = pytest.mark.skipif(not shutil.which(OPENSSL), reason="openssl is not installed")
NOW = datetime(2027, 1, 8, 9, 30, tzinfo=timezone.utc)
LATE, CURRENT = "invented-late", "invented-current"
# Loan LATE is always 75 days late and loan CURRENT never. June, July and August are the known periods for October,
# with rates of 3.25%, 5% and 8.25%. In October both loans have the same balance.
LOSSES = {"05": (0, 0), "06": (0, 0), "07": (0, 0), "08": (10, 3), "09": (20, 0), "10": (30, 3), "11": (0, 0), "12": (40, 0)}


def assets(month, rows):
    end = f"{month[5:]}-{run.month_end(month)[8:]}-{month[:4]}"
    fields = ("reportingPeriodActualEndBalanceAmount", "currentDelinquencyStatus", "chargedoffPrincipalAmount")
    text = "".join(f"<assets><assetNumber>{key}</assetNumber><reportingPeriodEndingDate>{end}</reportingPeriodEndingDate>"
                   + "".join(f"<{name}>{value}</{name}>" for name, value in zip(fields, values, strict=True) if value is not None)
                   + "</assets>" for key, values in rows)
    return f'<root xmlns="{run.portfolio.NS[1:-1]}">{text}</root>'.encode()


def rows(month):
    late, current = LOSSES[month[5:]]
    balances = (200, 200) if month == "2026-10" else (100, 300)
    return [(LATE, (balances[0], 75, late)), (CURRENT, (balances[1], 0, current))]


NAME = "Bridgecrest Invented Trust 2024-1"  # invented, the real page may word it differently
CIK = "0002006743"


def number(month):
    return f"0001104659-{month[2:4]}-0000{month[5:]}"


def new_york(instant):
    return datetime.fromisoformat(instant).astimezone(ZoneInfo("America/New_York"))


def filing(month, **changes):
    accepted = f"{run.rules.shift(month, 1)}-15T21:05:00.000Z"
    row = dict(form="ABS-EE", reportDate=run.month_end(month), acceptanceDateTime=accepted, accessionNumber=number(month),
               filingDate=new_york(accepted).date().isoformat())
    return row | changes


def listing(*entries, cik=CIK, name=NAME, files=()):
    recent = {key: [entry[key] for entry in entries] for key in filing("2026-06")}
    return json.dumps(dict(cik=cik, name=name, filings=dict(recent=recent, files=list(files)))).encode()


def document(name, kind, folder, cik="2006743"):
    return f"""<tr><td scope="row">2</td><td scope="row">Exhibit</td>
        <td scope="row"><a href="/Archives/edgar/data/{cik}/{folder}/{name}">{name}</a></td>
        <td scope="row">{kind}</td><td scope="row">1234</td></tr>"""


def page(month, form="ABS-EE", period=None, filed=None, accepted=None, accession=None, name=NAME, cik=CIK, documents=None):
    entry = filing(month)
    folder = number(month).replace("-", "")
    accepted = accepted or new_york(entry["acceptanceDateTime"]).strftime("%Y-%m-%d %H:%M:%S")
    documents = documents or [document("main.htm", form, folder), document("exh_102.xml", "EX-102", folder),
                              document("exh_103.xml", "EX-103", folder)]
    return f"""<html><div id="formName"><strong>Form {form}</strong> - Asset-backed</div>
        <div id="secNum"><strong>SEC Accession <acronym title="Number">No.</acronym></strong> {accession or number(month)}</div>
        <div class="infoHead">Filing Date</div><div class="info">{filed or entry["filingDate"]}</div>
        <div class="infoHead">Accepted</div><div class="info">{accepted}</div>
        <div class="infoHead">Period of Report</div><div class="info">{period or entry["reportDate"]}</div>
        <table class="tableFile"><tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th><th>Size</th></tr>
        {"".join(documents)}</table>
        <span class="companyName">Invented Depositor LLC (Filer) <acronym>CIK</acronym>: <a>0001999999 (see all)</a></span>
        <span class="companyName">{name} (Filer) <acronym>CIK</acronym>: <a>{cik} (see all company filings)</a></span>
        </html>""".encode()


def prove(month, submissions=None, index=None):
    """The two SEC pages of one month, as invented ones."""
    folder = run.ROOT / run.EVIDENCE / month
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "submissions.json").write_bytes(submissions or listing(filing(month)))
    (folder / "index.html").write_bytes(index or page(month))


def store(month, content=None):
    """A later report with its official pages."""
    folder = run.DATA / "early-warning"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{month}.xml").write_bytes(assets(month, rows(month)) if content is None else content)
    prove(month)


@pytest.fixture
def study(tmp_path, monkeypatch):
    """Ten pinned months replaced by six invented ones, a lock over copies and a clock instead of an authority."""
    data, root = tmp_path / "raw", tmp_path / "root"
    pinned, folder = {}, data / "auto-transfer/2006743"
    folder.mkdir(parents=True)
    for count in range(5, 11):
        month = f"2026-{count:02}"
        content = assets(month, rows(month))
        (folder / f"{month}.xml").write_bytes(content)
        pinned[month] = dict(month=month, end=run.month_end(month), accession=number(month),
                             filed=filing(month)["filingDate"], sha256=hashlib.sha256(content).hexdigest(),
                             url=f"https://www.sec.gov/Archives/edgar/data/2006743/{number(month).replace('-', '')}/exh_102.xml")
    for name in run.LOCKED:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(Path(name).read_bytes().replace(run.DRAFT.encode(), b"**Locked.**"))
    monkeypatch.setattr(run, "DATA", data)
    monkeypatch.setattr(run, "ROOT", root)
    monkeypatch.setattr(run, "PINNED", pinned)
    for month in pinned:
        prove(month)
    moments = {}

    def moment(path, program):
        if path.name not in moments:
            raise ValueError("No timestamp")
        return moments[path.name]
    monkeypatch.setattr(stamping, "moment", moment)
    run.lock()
    moments[run.LOCK.rsplit("/", 1)[1]] = NOW - timedelta(days=1)
    return moments


def recorded(study, month="2026-12", at=NOW):
    path = run.record_forecast(month, max(at, NOW))
    study[path.name] = at
    return path


# Lock

def test_nothing_runs_before_the_lock(study):
    (run.ROOT / run.LOCK).unlink()
    for action in (lambda: run.record_forecast("2026-12", NOW), lambda: run.record_outcome("2026-12"), run.evaluate,
                   lambda: run.rehearse("2026-10")):
        with pytest.raises(ValueError, match="not locked"):
            action()


def test_the_lock_needs_its_timestamp(study):
    study.clear()
    with pytest.raises(ValueError, match="No timestamp"):
        run.record_forecast("2026-12", NOW)


@pytest.mark.parametrize("name", run.LOCKED)
def test_a_changed_locked_file_stops_every_action(study, name):
    path = run.ROOT / name
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="changed"):
        run.record_forecast("2026-12", NOW)


def test_the_lock_cannot_be_written_twice_or_over_a_draft(study):
    with pytest.raises(ValueError, match="already"):
        run.lock()
    (run.ROOT / run.LOCK).unlink()
    text = run.ROOT / "docs/early-warning.md"
    text.write_text(run.DRAFT + " Text", encoding="utf-8")
    with pytest.raises(ValueError, match="draft"):
        run.lock()


def test_the_lock_covers_everything_that_decides_a_number(study):
    assert set(run.LOCKED) == {
        "benchmarks/early_warning.py", "benchmarks/early_warning_plan.json", "benchmarks/early_warning_plan.sha256",
        "benchmarks/early_warning_run.py", "benchmarks/early_warning_sources.py",
        "benchmarks/early_warning_stamp.py", "benchmarks/portfolio_auto.py", "benchmarks/auto_panel.py",
        "benchmarks/auto_transfer_sources.json", "docs/early-warning.md", "reports/early-warning/.gitattributes",
        "tests/test_early_warning.py", "tests/test_early_warning_run.py"}
    lock = json.loads((run.ROOT / run.LOCK).read_bytes())
    assert lock["files"] == {name: hashlib.sha256((run.ROOT / name).read_bytes()).hexdigest() for name in run.LOCKED}


def test_the_ten_known_months_are_the_pinned_ones():
    assert sorted(run.PINNED) == [f"2026-{number:02}" for number in range(1, 11)]


# Forecast

def test_forecast_from_exhibits_to_the_public_record(study):
    record = json.loads(recorded(study).read_bytes())
    assert {key: record[key] for key in ("anchor_month", "outcome_month", "A", "B", "C", "warning")} == dict(
        anchor_month="2026-10", outcome_month="2026-12", A="8.250000", B="5.500000", C="10.333333", warning=True)
    assert record["recorded_utc"] == "2027-01-08T09:30:00Z"
    assert record["lock_sha256"] == hashlib.sha256((run.ROOT / run.LOCK).read_bytes()).hexdigest()
    assert [source["month"] for source in record["sources"]] == [f"2026-{number:02}" for number in range(6, 11)]
    assert record["history_amounts_not_reported"] == {"2026-08": "none", "2026-09": "none", "2026-10": "none"}


def test_a_record_names_no_loan(study):
    text = recorded(study).read_text()
    assert LATE not in text and CURRENT not in text


def test_the_same_input_gives_the_same_bytes(study):
    path = recorded(study)
    first = path.read_bytes()
    path.unlink()
    assert recorded(study).read_bytes() == first and first.endswith(b"}\n") and b"\r" not in first


def test_a_forecast_is_recorded_once(study):
    first = recorded(study).read_bytes()
    with pytest.raises(ValueError, match="already"):
        run.record_forecast("2026-12", NOW + timedelta(days=1))
    assert (run.ROOT / run.RECORDS / "2026-12-forecast.json").read_bytes() == first


@pytest.mark.parametrize("month", ["2026-11", "2027-06", "2026-10"])
def test_only_planned_months_can_be_forecast(study, month):
    with pytest.raises(ValueError, match="planned"):
        run.record_forecast(month, NOW)


@pytest.mark.parametrize("name", [
    "early-warning/2026-12.xml", "early-warning/2027-01.json", "early-warning/new/2026-12.xml",
    "auto-transfer/2006743/2026-12.xml", "auto-transfer/2006743/new/2027-02.xml"])
def test_no_forecast_once_the_outcome_report_is_on_this_computer(study, name):
    path = run.DATA / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"content is never opened")
    with pytest.raises(ValueError, match="on this computer"):
        run.record_forecast("2026-12", NOW)


# Exhibits

@pytest.mark.parametrize("field, value, message", [
    (0, "", "Invalid"), (1, "", "Invalid"), (2, "", "Invalid"), (2, "NaN", "Invalid"), (0, "text", "Invalid"),
    (1, "-1", "delinquency"), (1, "1.5", "delinquency")])
def test_an_unusable_field_stops_without_naming_the_loan(study, field, value, message):
    entries = rows("2026-10")
    values = list(entries[0][1])
    values[field] = value
    entries[0] = (LATE, tuple(values))
    replace("2026-10", assets("2026-10", entries))
    with pytest.raises(ValueError, match=message) as caught:
        run.record_forecast("2026-12", NOW)
    assert LATE not in str(caught.value)
    assert not list((run.ROOT / run.RECORDS).glob("*.json"))


def replace(month, content):
    (run.DATA / f"auto-transfer/2006743/{month}.xml").write_bytes(content)
    run.PINNED[month]["sha256"] = hashlib.sha256(content).hexdigest()


def test_an_absent_field_is_unreported_and_disclosed(study):
    entries = [(LATE, (200, None, None)), (CURRENT, (200, 0, 3))]
    replace("2026-10", assets("2026-10", entries))
    record = json.loads(recorded(study).read_bytes())
    assert record["groups_without_history"] == ["not_reported"]
    assert record["history_amounts_not_reported"]["2026-10"] == "below 50 loans"


@pytest.mark.parametrize("change", [
    lambda: assets("2026-10", rows("2026-10")[:1]),                                     # a loan left the list
    lambda: assets("2026-10", rows("2026-10") + [("invented-new", (1, 0, 0))]),         # a loan joined
    lambda: assets("2026-10", rows("2026-10") * 2),                                     # a loan twice
    lambda: assets("2026-09", rows("2026-10"))])                                        # another reporting date
def test_a_changed_loan_list_or_date_stops(study, change):
    replace("2026-10", change())
    with pytest.raises(ValueError):
        run.record_forecast("2026-12", NOW)


def test_a_changed_or_missing_exhibit_stops(study):
    path = run.DATA / "auto-transfer/2006743/2026-10.xml"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="fingerprint"):
        run.record_forecast("2026-12", NOW)
    path.unlink()
    with pytest.raises((ValueError, FileNotFoundError)):
        run.record_forecast("2026-12", NOW)


# Official pages

FOLDER = number("2026-10").replace("-", "")


def refused(message=None):
    """The forecast stops, and nothing is recorded."""
    with pytest.raises(ValueError, match=message):
        run.record_forecast("2026-12", NOW)
    assert not list((run.ROOT / run.RECORDS).glob("*.json"))


def test_a_genuine_filing_is_described_from_the_official_pages(study):
    record = json.loads(recorded(study).read_bytes())
    last = record["sources"][-1]
    folder = run.ROOT / run.EVIDENCE / "2026-10"
    assert last == dict(
        month="2026-10", form="ABS-EE", document_type="EX-102", cik="2006743", pool=NAME, period="2026-10-31",
        accession=number("2026-10"), filed="2026-11-15", accepted_utc="2026-11-15T21:05:00Z",
        url=run.PINNED["2026-10"]["url"], sha256=run.PINNED["2026-10"]["sha256"],
        index_url=f"https://www.sec.gov/Archives/edgar/data/2006743/{FOLDER}/{number('2026-10')}-index.html",
        index_sha256=hashlib.sha256((folder / "index.html").read_bytes()).hexdigest(),
        submissions_sha256=hashlib.sha256((folder / "submissions.json").read_bytes()).hexdigest(), not_used=[])


@pytest.mark.parametrize("name", ["submissions.json", "index.html"])
@pytest.mark.parametrize("month", ["2026-06", "2026-08", "2026-10"])
def test_a_pinned_month_without_official_pages_stops(study, month, name):
    (run.ROOT / run.EVIDENCE / month / name).unlink()
    refused("No official")


@pytest.mark.parametrize("documents, message", [
    ([document("exh_102.xml", "EX-103", FOLDER)], "EX-102"),                                     # right name, wrong type
    ([document("exh_102.xml", "EX-102/A", FOLDER)], "EX-102"),
    ([document("exh_102.xml", "", FOLDER)], "EX-102"),
    ([document("exh_102.xml", "EX-102", FOLDER), document("more.xml", "EX-102", FOLDER)], "EX-102"),
    ([document("exh_102.htm", "EX-102", FOLDER)], "EX-102"),
    ([document("exh_102.xml", "EX-102", "000110465926999999")], "EX-102"),                       # another filing
    ([document("exh_102.xml", "EX-102", FOLDER, "1111111")], "EX-102"),                          # another company
    ([document("other.xml", "EX-102", FOLDER), document("exh_102.xml", "EX-103", FOLDER)], "pinned")])
def test_only_the_document_typed_ex_102_is_accepted(study, documents, message):
    prove("2026-10", index=page("2026-10", documents=documents))
    refused(message)


def test_the_exhibit_may_lie_in_the_folder_of_the_other_filer(study):
    """One filing has two filers. The real pages of February to October 2026 link through the depositor's folder."""
    prove("2026-10", index=page("2026-10", documents=[document("exh_102.xml", "EX-102", FOLDER, "1999999")]))
    last = json.loads(recorded(study).read_bytes())["sources"][-1]
    assert last["url"] == f"https://www.sec.gov/Archives/edgar/data/1999999/{FOLDER}/exh_102.xml"
    assert last["cik"] == "2006743"


@pytest.mark.parametrize("changes", [
    dict(form="ABS-EE/A"), dict(form="10-D"), dict(period="2026-09-30"), dict(filed="2026-11-16"),
    dict(accession="0001104659-26-000099"), dict(cik="0002004812"), dict(name="Bridgecrest Invented Trust 2024-2"),
    dict(accepted="2026-11-15 16:05:01"), dict(accepted="2026-11-15 21:05:00"), dict(accepted="2026-11-15"),
    dict(accepted="2026-11-15 16:05:00 UTC"), dict(accepted="2026-11-31 16:05:00")])
def test_an_index_page_that_disagrees_is_refused(study, changes):
    prove("2026-10", index=page("2026-10", **changes))
    refused()


@pytest.mark.parametrize("entries, options", [
    ([filing("2026-10", form="ABS-EE/A")], {}), ([filing("2026-10", form="10-D")], {}), ([], {}),
    ([filing("2026-10", reportDate="2026-09-30")], {}),
    ([filing("2026-10", accessionNumber="0001104659-26-000099")], {}),
    ([filing("2026-10", filingDate="2026-11-16")], {}),
    ([filing("2026-10"), filing("2026-10", accessionNumber="0001104659-26-000099")], {}),        # same instant twice
    ([filing("2026-10")], dict(cik="0002004812")), ([filing("2026-10")], dict(name="Bridgecrest Invented Trust 2024-2")),
    ([filing("2026-10")], dict(name="Another Invented Trust 2024-1")),
    ([filing("2026-10")], dict(files=[dict(name="older.json")]))])
def test_a_submissions_list_that_disagrees_is_refused(study, entries, options):
    prove("2026-10", submissions=listing(*entries, **options))
    refused()


@pytest.mark.parametrize("accepted", [
    None, "", "2026-11-15", "2026-11-15T21:05:00", "2026-11-15T21:05:00+00:00", "2026-11-31T21:05:00.000Z",
    "2026-10-15T21:05:00.000Z"])
def test_an_unusable_acceptance_time_is_refused(study, accepted):
    prove("2026-10", submissions=listing(filing("2026-10", acceptanceDateTime=accepted)))
    refused()


@pytest.mark.parametrize("content", [b"", b"{}", b"[]", b"not json", b'{"cik": "2006743", "filings": {}}'])
def test_a_damaged_submissions_list_is_refused(study, content):
    (run.ROOT / run.EVIDENCE / "2026-10/submissions.json").write_bytes(content)
    refused()


def test_the_filing_date_of_a_pinned_month_must_match(study):
    run.PINNED["2026-10"]["filed"] = "2026-11-14"
    refused("pinned")


def test_amendments_and_later_originals_are_named_and_not_used(study):
    amendment = filing("2026-10", form="ABS-EE/A", accessionNumber="0001104659-26-000098",
                       acceptanceDateTime="2026-11-14T21:05:00.000Z")
    second = filing("2026-10", accessionNumber="0001104659-26-000099", acceptanceDateTime="2026-11-20T21:05:00.000Z")
    prove("2026-10", submissions=listing(second, amendment, filing("2026-10")))
    last = json.loads(recorded(study).read_bytes())["sources"][-1]
    assert last["accession"] == number("2026-10")
    assert last["not_used"] == [
        dict(form="ABS-EE/A", accession="0001104659-26-000098", accepted_utc="2026-11-14T21:05:00Z"),
        dict(form="ABS-EE", accession="0001104659-26-000099", accepted_utc="2026-11-20T21:05:00Z")]


def test_a_later_original_cannot_stand_in_for_the_first(study):
    earlier = filing("2026-10", accessionNumber="0001104659-26-000097", acceptanceDateTime="2026-11-13T21:05:00.000Z")
    prove("2026-10", submissions=listing(filing("2026-10"), earlier))
    refused()


@pytest.mark.parametrize("shown, listed", [
    ("2027-01-15 16:05:00", "2027-01-15T21:05:00.000Z"), ("2027-04-15 16:05:00", "2027-04-15T20:05:00Z"),
    ("2026-12-14 19:30:00", "2026-12-15T00:30:00.000Z")])
def test_new_york_and_utc_times_are_compared_as_instants(shown, listed):
    assert sources.shown_instant(shown) == sources.listed_instant(listed)


@pytest.mark.parametrize("shown", ["2026-11-01 01:30:00", "2027-03-14 02:30:00"])
def test_an_hour_that_comes_twice_or_never_is_refused(shown):
    with pytest.raises(ValueError):
        sources.shown_instant(shown)


def test_no_forecast_if_the_list_already_names_the_outcome_report(study):
    prove("2026-10", submissions=listing(filing("2026-10"), filing("2026-12")))
    refused("already names")


def test_a_later_report_needs_the_loans_of_the_pinned_pool(study, later_losses):
    for month in ("2026-11", "2026-12", "2027-01", "2027-02", "2027-03"):
        store(month, other_loans(month))
    with pytest.raises(ValueError, match="pool"):
        run.record_forecast("2027-05", NOW + timedelta(days=100))


def other_loans(month):
    return assets(month, [(f"other-{i}", (100, 0, 0)) for i in range(2)])


@pytest.mark.parametrize("change", [
    lambda month: other_loans(month),
    lambda month: assets(month, rows(month)[:1]),                                       # a loan left the list
    lambda month: assets(month, rows(month) + [("invented-new", (1, 0, 0))])])          # a loan joined
@pytest.mark.parametrize("months", [
    ["2026-10", "2026-11"], ["2026-11", "2026-10"], ["2026-09", "2026-11"],
    ["2026-10", "2026-12", "2026-11"], ["2026-11", "2026-12"], ["2026-11"]])
def test_every_later_report_is_checked_also_beside_pinned_months(study, months, change):
    for month in ("2026-11", "2026-12"):
        store(month)
    store("2026-11", change("2026-11"))
    with pytest.raises(ValueError, match="pool"):
        run.load(months)


def test_the_reference_is_the_report_for_october(study):
    """Earlier pinned months with other loans are no reference for a later report."""
    store("2026-11", other_loans("2026-11"))
    for count in range(5, 10):
        replace(f"2026-{count:02}", other_loans(f"2026-{count:02}"))
    with pytest.raises(ValueError, match="pool"):
        run.load(["2026-09", "2026-11"])


def test_pinned_and_later_reports_with_the_same_loans_load_together(study):
    for month in ("2026-11", "2026-12"):
        store(month)
    months = ["2026-09", "2026-10", "2026-11", "2026-12"]
    loaded = run.load(months)
    assert list(loaded) == months and all(set(loans) == {LATE, CURRENT} for loans in loaded.values())


@pytest.mark.parametrize("action", [
    lambda: run.record_outcome("2026-12"), lambda: run.record_forecast("2027-01", NOW + timedelta(days=30))])
def test_no_record_from_pinned_months_beside_a_report_of_other_loans(study, action):
    recorded(study)
    store("2026-11", other_loans("2026-11"))
    store("2026-12", other_loans("2026-12"))
    before = sorted((run.ROOT / run.RECORDS).glob("*.json"))
    with pytest.raises(ValueError, match="pool"):
        action()
    assert sorted((run.ROOT / run.RECORDS).glob("*.json")) == before


# Order of report, timestamp and outcome

@pytest.mark.parametrize("month", ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10"])
@pytest.mark.parametrize("seconds, valid", [(-1, True), (0, False), (1, False)])
def test_every_input_report_must_precede_the_timestamp(study, month, seconds, valid):
    accepted = NOW + timedelta(seconds=seconds)
    listed = accepted.strftime("%Y-%m-%dT%H:%M:%S.000Z")
    entry = filing(month, acceptanceDateTime=listed, filingDate="2027-01-08")
    prove(month, listing(entry), page(month, filed="2027-01-08", accepted=new_york(listed).strftime("%Y-%m-%d %H:%M:%S")))
    run.PINNED[month]["filed"] = "2027-01-08"
    path = run.record_forecast("2026-12", NOW + timedelta(days=1))  # the time of the record is no proof
    study[path.name] = NOW
    store("2026-12")
    if valid:
        assert run.record_outcome("2026-12").exists()
        return
    for action in (lambda: run.record_outcome("2026-12"), lambda: run.rehearse("2026-10")):
        with pytest.raises(ValueError, match="accepted before the timestamp"):
            action()


def test_no_forecast_from_a_report_accepted_in_the_future(study):
    with pytest.raises(ValueError, match="not accepted yet"):
        run.record_forecast("2026-12", datetime(2026, 11, 15, 21, 5, tzinfo=timezone.utc))


@pytest.mark.parametrize("name", ["submissions.json", "index.html"])
@pytest.mark.parametrize("month", ["2026-06", "2026-10", "2026-12"])
def test_pages_changed_after_the_record_are_found(study, month, name):
    recorded(study)
    store("2026-12")
    run.record_outcome("2026-12")
    assert run.evaluate()["verdict"] == "incomplete"
    path = run.ROOT / run.EVIDENCE / month / name
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="rebuil"):
        run.evaluate()


def test_the_order_is_checked_again_at_the_evaluation(study):
    path = recorded(study)
    store("2026-12")
    run.record_outcome("2026-12")
    study[path.name] = datetime(2026, 11, 15, 21, 5, tzinfo=timezone.utc)
    study[run.LOCK.rsplit("/", 1)[1]] = datetime(2026, 11, 1, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="accepted before the timestamp"):
        run.evaluate()


def test_a_stamp_is_only_asked_for_a_valid_forecast(study, monkeypatch):
    asked = []
    monkeypatch.setattr(stamping, "stamp", lambda path, *rest: asked.append(path.name) or study.update({path.name: NOW}))
    with pytest.raises(ValueError, match="No forecast"):
        run.stamp_forecast("2026-12", None, NOW)
    path = run.record_forecast("2026-12", NOW)
    original = path.read_bytes()
    path.write_bytes(original.replace(b'"C": "1', b'"C": "2'))
    with pytest.raises(ValueError, match="rebuil"):
        run.stamp_forecast("2026-12", None, NOW)
    assert asked == []
    path.write_bytes(original)
    assert run.stamp_forecast("2026-12", None, NOW) == NOW and asked == [path.name]


# Outcome

def test_outcome_after_a_valid_forecast(study):
    recorded(study)
    store("2026-12")
    outcome = json.loads(run.record_outcome("2026-12").read_bytes())
    assert (outcome["actual"], outcome["amount_not_reported"], outcome["high_loss"]) == ("10.000000", "none", True)
    assert outcome["forecast_stamped_utc"] == "2027-01-08T09:30:00Z"
    assert outcome["outcome_accepted_utc"] == "2027-01-15T21:05:00Z"
    assert outcome["forecast_before_outcome_month"] is False
    with pytest.raises(ValueError, match="already"):
        run.record_outcome("2026-12")


@pytest.mark.parametrize("at", [datetime(2027, 1, 15, 21, 5, tzinfo=timezone.utc), NOW - timedelta(days=2)])
def test_a_forecast_stamped_too_late_or_before_the_lock_is_no_forecast(study, at):
    recorded(study, at=at)
    store("2026-12")
    with pytest.raises(ValueError, match="between"):
        run.record_outcome("2026-12")
    assert run.evaluate()["missing_months"][0] == "2026-12"


def test_no_outcome_without_a_stamped_forecast(study):
    store("2026-12")
    with pytest.raises(ValueError, match="No forecast"):
        run.record_outcome("2026-12")
    shutil.rmtree(run.DATA / "early-warning")
    shutil.rmtree(run.ROOT / run.EVIDENCE / "2026-12")
    run.record_forecast("2026-12", NOW)
    store("2026-12")
    with pytest.raises(ValueError, match="No timestamp"):
        run.record_outcome("2026-12")


@pytest.mark.parametrize("key, value", [("C", "10.000000"), ("warning", False), ("lock_sha256", "0" * 64), ("note", "x")])
def test_an_edited_forecast_is_found(study, key, value):
    path = recorded(study)
    path.write_text(json.dumps(json.loads(path.read_bytes()) | {key: value}))
    store("2026-12")
    with pytest.raises(ValueError, match="rebuil"):
        run.record_outcome("2026-12")


def test_the_outcome_names_the_official_pages_of_its_report(study):
    recorded(study)
    store("2026-12")
    (source,) = json.loads(run.record_outcome("2026-12").read_bytes())["sources"]
    assert (source["form"], source["document_type"], source["accepted_utc"]) == ("ABS-EE", "EX-102", "2027-01-15T21:05:00Z")
    assert source["sha256"] == hashlib.sha256((run.DATA / "early-warning/2026-12.xml").read_bytes()).hexdigest()


@pytest.mark.parametrize("at, early", [(datetime(2027, 1, 31, 23, 59, 59, tzinfo=timezone.utc), True),
                                       (datetime(2027, 2, 1, tzinfo=timezone.utc), False)])
def test_an_early_forecast_exists_before_the_outcome_month_begins(study, later_losses, at, early):
    store("2026-11")
    store("2026-12")
    recorded(study, "2027-02", at)
    store("2027-02")
    assert json.loads(run.record_outcome("2027-02").read_bytes())["forecast_before_outcome_month"] is early


def test_a_record_file_is_never_replaced(tmp_path):
    path = run.write_new(tmp_path / "record.json", {"first": True})
    with pytest.raises(FileExistsError):
        run.write_new(path, {"first": False})
    assert json.loads(path.read_bytes()) == {"first": True}


# Evaluation

def full_study(study):
    for month in run.rules.OUTCOME_MONTHS:
        anchor = run.rules.shift(month, -2)
        if anchor not in run.PINNED and not (run.DATA / f"early-warning/{anchor}.xml").exists():
            store(anchor)
        recorded(study, month, max(NOW, datetime.fromisoformat(f"{run.rules.shift(anchor, 1)}-28T00:00:00+00:00")))
        if month != "2026-12":
            store(run.rules.shift(month, -1))
            run.record_outcome(run.rules.shift(month, -1))
    store("2027-05")
    run.record_outcome("2027-05")


@pytest.fixture
def later_losses(monkeypatch):
    for month in ("01", "02", "03", "04", "05"):
        monkeypatch.setitem(LOSSES, month, (int(month), 0))


def test_the_whole_round_ends_in_one_evaluation(study, later_losses):
    assert run.evaluate()["verdict"] == "incomplete"
    full_study(study)
    result = run.evaluate()
    assert result["verdict"] in ("success", "no_success") and result["missing_months"] == []
    assert [row["outcome_month"] for row in result["months"]] == list(run.rules.OUTCOME_MONTHS)
    assert [row["forecast_before_outcome_month"] for row in result["months"]] == [False, False, True, True, True, True]
    path = run.ROOT / run.RECORDS / "2027-03-outcome.json"
    original = path.read_bytes()
    path.write_bytes(original.replace(b'"actual": "', b'"actual": "1'))
    with pytest.raises(ValueError, match="rebuil"):
        run.evaluate()
    path.unlink()
    assert run.evaluate()["verdict"] == "incomplete"


# Rehearsal

def test_a_rehearsal_comes_after_the_first_forecast_and_is_no_record(study):
    with pytest.raises(ValueError, match="first forecast"):
        run.rehearse("2026-10")
    path = run.record_forecast("2026-12", NOW)
    with pytest.raises(ValueError, match="No timestamp"):
        run.rehearse("2026-10")
    study[path.name] = NOW
    before = sorted((run.ROOT / run.RECORDS).glob("*"))
    with pytest.raises(ValueError, match="No official"):
        run.rehearse("2026-11")  # the November report is not here
    store("2026-11")
    result = run.rehearse("2026-11")
    assert result["kind"] == "rehearsal, not part of the test" and result["outcome_month"] == "2026-11"
    assert sorted((run.ROOT / run.RECORDS).iterdir()) == before


@pytest.mark.parametrize("month", ["2026-12", "2027-05", "2026-06"])
def test_a_planned_month_cannot_be_rehearsed(study, month):
    recorded(study)
    with pytest.raises(ValueError, match="rehearsed"):
        run.rehearse(month)


# Timestamps

class Authority:
    """A local RFC 3161 authority. It signs with the real clock."""
    def __init__(self, home):
        self.home, self.queries = home, []
        (home / "ts.cnf").write_text("""[req]
distinguished_name=dn
prompt=no
[dn]
CN=test
[ca]
basicConstraints=critical,CA:true
keyUsage=critical,keyCertSign
[leaf]
extendedKeyUsage=critical,timeStamping
[tsa]
serial=serial
default_policy=1.2.3.4
digests=sha256
accuracy=secs:1
signer_digest=sha256
ess_cert_id_alg=sha256
""")
        (home / "serial").write_text("01\n")
        self.run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-config", "ts.cnf", "-extensions", "ca", "-subj",
                 "/CN=root", "-keyout", "ca.key", "-out", "ca.pem", "-days", "2")
        self.run("req", "-newkey", "rsa:2048", "-nodes", "-config", "ts.cnf", "-subj", "/CN=tsa", "-keyout", "tsa.key",
                 "-out", "tsa.csr")
        self.run("x509", "-req", "-in", "tsa.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-set_serial", "2", "-extfile",
                 "ts.cnf", "-extensions", "leaf", "-out", "tsa.pem", "-days", "2")
        self.bundle = home / "ca.pem"
        self.root = stamping.fingerprint(self.bundle.read_text())

    def run(self, *words):
        subprocess.run([OPENSSL, *words], cwd=self.home, check=True, capture_output=True)

    def __call__(self, url, query):
        self.queries.append(query)
        (self.home / "q").write_bytes(query)
        self.run("ts", "-reply", "-config", "ts.cnf", "-section", "tsa", "-queryfile", "q", "-signer", "tsa.pem",
                 "-inkey", "tsa.key", "-out", "r")
        return (self.home / "r").read_bytes()


@pytest.fixture
def authority(tmp_path, monkeypatch):
    home = tmp_path / "authority"
    home.mkdir()
    result = Authority(home)
    monkeypatch.setattr(stamping, "ROOT_SHA256", result.root)
    return result


@pytest.fixture
def file(tmp_path):
    path = tmp_path / "record.json"
    path.write_bytes(b'{"invented": true}\n')
    return path


@needs_openssl
def test_a_timestamp_sends_only_the_digest_and_can_be_checked_offline(file, authority):
    stamping.stamp(file, authority.bundle, OPENSSL, authority)
    (query,) = authority.queries
    assert hashlib.sha256(file.read_bytes()).digest() in query and len(query) < 100
    assert abs(stamping.moment(file, OPENSSL) - datetime.now(timezone.utc)) < timedelta(minutes=5)
    with pytest.raises(ValueError, match="already"):
        stamping.stamp(file, authority.bundle, OPENSSL, authority)
    assert len(authority.queries) == 1


@needs_openssl
def test_a_changed_file_or_proof_fails(file, authority):
    stamping.stamp(file, authority.bundle, OPENSSL, authority)
    folder = file.with_suffix(".stamp")
    for path in (file, folder / "request.tsq", folder / "response.tsr"):
        original = path.read_bytes()
        path.write_bytes(original[:-10] + bytes([original[-10] ^ 1]) + original[-9:])
        with pytest.raises(ValueError):
            stamping.moment(file, OPENSSL)
        path.write_bytes(original)
    assert stamping.moment(file, OPENSSL)


@needs_openssl
def test_another_root_is_refused_before_anything_is_sent(file, authority, monkeypatch):
    monkeypatch.setattr(stamping, "ROOT_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="root"):
        stamping.stamp(file, authority.bundle, OPENSSL, authority)
    assert authority.queries == [] and not file.with_suffix(".stamp").exists()


@needs_openssl
def test_an_answer_to_another_request_leaves_nothing_behind(file, authority):
    subprocess.run([OPENSSL, "ts", "-query", "-digest", hashlib.sha256(file.read_bytes()).hexdigest(), "-sha256", "-cert",
                    "-out", "other"], cwd=authority.home, check=True, capture_output=True)
    other = (authority.home / "other").read_bytes()
    with pytest.raises(ValueError, match="openssl"):
        stamping.stamp(file, authority.bundle, OPENSSL, lambda url, query: authority(url, other))
    assert not file.with_suffix(".stamp").exists()


def test_a_file_without_a_timestamp(file):
    with pytest.raises(ValueError, match="No timestamp"):
        stamping.moment(file, "openssl")


# State of the repository

def test_the_repository_is_unlocked_or_its_lock_is_intact():
    """Holds before and after the lock, and never starts an action of the locked study."""
    if (run.ROOT / run.LOCK).exists():
        assert json.loads((run.ROOT / run.LOCK).read_bytes())["files"] == run.digests()
        return
    result = subprocess.run([sys.executable, "benchmarks/early_warning_run.py", "forecast", "--month", "2026-12"],
                            capture_output=True, text=True)
    assert result.returncode != 0 and "not locked" in result.stderr
    assert not list((run.ROOT / run.RECORDS).glob("*.json"))


def test_git_keeps_the_official_pages_byte_for_byte():
    """The digests in the records would not survive a change of line ends."""
    result = subprocess.run(["git", "check-attr", "text", f"{run.EVIDENCE}/2026-10/index.html"], capture_output=True, text=True,
                            check=True)
    assert result.stdout.strip().endswith("text: unset")
