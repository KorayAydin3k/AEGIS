"""The evidence tool around the locked forward study, on a synthetic month and with a throwaway timestamp authority."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess

import pytest

from test_santander_forward import SyntheticModel, study  # noqa: F401  (study is a fixture)

NS = "http://www.sec.gov/edgar/document/absee/autoloan/assetdata"
GIT = Path(os.environ.get("ProgramFiles", "")) / "Git/usr/bin/openssl.exe"
OPENSSL = shutil.which("openssl") or (str(GIT) if GIT.is_file() else None)
needs_openssl = pytest.mark.skipif(not OPENSSL, reason="openssl is not installed")
ACCESSION = "0001193125-27-000001"
MODEL = "a" * 64
NOW = datetime(2027, 1, 16, 9, 30, tzinfo=timezone.utc)
URL = f"https://www.sec.gov/Archives/edgar/data/2024522/{ACCESSION.replace('-', '')}/sdart243ex102.xml"


@pytest.fixture
def tool(study):  # noqa: F811
    import santander_forward_evidence
    return santander_forward_evidence


def row(form="ABS-EE", period="2026-12-31", filed="2027-01-15", accepted="2027-01-15T21:05:00.000Z", number=ACCESSION):
    return dict(form=form, reportDate=period, filingDate=filed, acceptanceDateTime=accepted, accessionNumber=number)


def submissions(*rows, cik="0002024522"):
    return json.dumps(dict(cik=cik, filings=dict(recent={k: [r[k] for r in rows] for k in row()}))).encode()


def page(form="ABS-EE", filed="2027-01-15", period="2026-12-31", link=None, number=ACCESSION, accepted=None):
    link = link or URL.removeprefix("https://www.sec.gov")
    return f"""<html><div id="formName"><strong>Form {form}</strong> - Asset-backed</div>
    <div>SEC Accession <acronym title="Number">No.</acronym> {number}</div>
    <div class="infoHead">Filing Date</div><div class="info">{filed}</div>
    <div class="infoHead">Accepted</div><div class="info">{f"{filed} 16:05:00" if accepted is None else accepted}</div>
    <div class="infoHead">Period of Report</div><div class="info">{period}</div>
    <a href="{link}">sdart243ex102.xml</a><a href="/Archives/x/other.htm">other.htm</a></html>""".encode()


def exhibit(end="12-31-2026"):
    rows = "".join(f"""<assets><assetNumber>test-{i}</assetNumber><reportingPeriodEndingDate>{end}</reportingPeriodEndingDate>
    <reportingPeriodActualEndBalanceAmount>100</reportingPeriodActualEndBalanceAmount>
    <currentDelinquencyStatus>{i}</currentDelinquencyStatus></assets>""" for i in range(3))
    return f'<root xmlns="{NS}">{rows}</root>'.encode()


class Edgar:
    """Answers the three requests in order and remembers the addresses."""
    def __init__(self, listing=None, index=None, xml=None):
        self.answers = [listing or submissions(row()), index or page(), xml or exhibit()]
        self.asked = []

    def __call__(self, url):
        self.asked.append(url)
        return self.answers[len(self.asked) - 1]


def score(study, tool, folder, now=NOW):  # noqa: F811
    """What the locked score command does, with a synthetic model in place of the reference."""
    tool.reference(folder, MODEL, now, first=True)
    plan = study.protocol()
    window = tool.current_window(plan, now)
    receipt, _, _ = study.receipt(plan, window, folder, SyntheticModel(), now.date(), now.date())
    path = folder / (window["outcome"] + ".receipt.json")
    path.write_text(json.dumps(receipt, indent=2) + "\n")
    return plan


def test_collect_keeps_the_exhibit_and_the_official_evidence(tool, tmp_path):
    edgar = Edgar()
    record = tool.collect(tmp_path, "2026-12", NOW, edgar)
    assert edgar.asked == [tool.SUBMISSIONS, URL.rsplit("/", 1)[0] + f"/{ACCESSION}-index.html", URL]
    assert json.loads((tmp_path / "2026-12.json").read_bytes()) == dict(
        filed="2027-01-15", cik="2024522", accession=ACCESSION, sha256=tool.sha(exhibit()), url=URL)
    assert record["accepted_on_index_page"] == "2027-01-15 16:05:00" and record["retrieved_utc"] == "2027-01-16T09:30:00Z"
    assert sorted(p.name for p in (tmp_path / "evidence/filing-2026-12").iterdir()) == [
        "filing.json", "index.html", "submissions.json"]
    with pytest.raises(ValueError, match="already stored"):
        tool.collect(tmp_path, "2026-12", NOW, Edgar())


def test_an_amendment_or_a_later_original_never_replaces_the_first(tool):
    first = row()
    second = row(accepted="2027-01-20T12:00:00.000Z", number="0001193125-27-000009")
    change = row("ABS-EE/A", accepted="2027-01-14T12:00:00.000Z", number="0001193125-27-000008")
    report = row("10-D", accepted="2027-01-13T12:00:00.000Z", number="0001193125-27-000007")
    assert tool.find_filing(submissions(second, report, change, first), "2026-12") == (first, [change, second])


@pytest.mark.parametrize("edgar,message", [
    (Edgar(submissions(row(period="2026-11-30"))), "No original ABS-EE"),
    (Edgar(submissions(row("ABS-EE/A"))), "No original ABS-EE"),
    (Edgar(submissions(row(), cik="0002004812")), "another registrant"),
    (Edgar(submissions(row(), row(number="0001193125-27-000009"))), "share one acceptance time"),
    (Edgar(index=page("ABS-EE/A")), "disagrees"),
    (Edgar(index=page(filed="2027-01-19")), "disagrees"),
    (Edgar(index=page(period="2026-11-30")), "disagrees"),
    (Edgar(index=page(number="0001193125-27-000002")), "disagrees"),
    (Edgar(index=page(link="/Archives/edgar/data/2004812/000119312527000001/sdart243ex102.xml")), "expected exhibit"),
    (Edgar(xml=exhibit("11-30-2026")), "incorrect reporting date")])
def test_a_filing_that_cannot_be_confirmed_leaves_nothing_behind(tool, tmp_path, edgar, message):
    edgar.asked.clear()
    with pytest.raises(ValueError, match=message):
        tool.collect(tmp_path, "2026-12", NOW, edgar)
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


@pytest.mark.parametrize("displayed,listed", [
    ("2027-01-15 16:05:00", "2027-01-15T21:05:00.000Z"),   # winter time, five hours
    ("2027-01-14 19:30:00", "2027-01-15T00:30:00.000Z"),   # another calendar day in UTC
    ("2026-12-14 18:59:12", "2026-12-14T23:59:12.000Z"),   # as EDGAR shows the public November 2026 filing
    ("2027-03-12 16:05:00", "2027-03-12T21:05:00.000Z"),   # the last working day of winter time
    ("2027-03-15 16:05:00", "2027-03-15T20:05:00.000Z"),   # summer time, four hours
    ("2027-01-15 16:05:00", "2027-01-15T21:05:00Z")])      # without milliseconds
def test_the_two_acceptance_times_may_be_one_instant(tool, displayed, listed):
    assert tool.check_index(page(accepted=displayed), row(accepted=listed)) == (URL, displayed)


@pytest.mark.parametrize("displayed,listed", [
    ("2027-01-15 16:05:01", "2027-01-15T21:05:00.000Z"),   # one second apart
    ("2027-01-15 16:05:00", "2027-01-15T21:05:00.001Z"),   # a part of a second apart
    ("2027-01-15 16:05:00", "2027-01-15T16:05:00.000Z"),   # the same digits, but New York time called UTC
    ("2027-03-15 16:05:00", "2027-03-15T21:05:00.000Z"),   # winter offset in summer time
    ("2027-01-14 16:05:00", "2027-01-15T21:05:00.000Z")])  # another day
def test_two_different_acceptance_instants_are_refused(tool, displayed, listed):
    with pytest.raises(ValueError, match="Acceptance times differ"):
        tool.check_index(page(accepted=displayed), row(accepted=listed))


@pytest.mark.parametrize("listed", [
    None, "", 0, "2027-01-15", "2027-01-15T21:05:00.000", "2027-01-15 21:05:00Z", "2027-01-15T21:05:00.000+00:00",
    "2027-01-15T16:05:00.000-05:00", "2027-01-15T21:05Z", "2027-02-30T21:05:00.000Z", "2027-01-15T25:05:00.000Z",
    "2027-01-15T21:05:00.000z", "2027-01-15T21:05:00.000Z+00:00", "2027-01-15T21:05:60.000Z", "2027-01-15T21:05:00.000000Z",
    "2027-01-15T21:05:00.000Z\n", "\u0662\u0660\u0662\u0667-01-15T21:05:00.000Z"])
def test_a_listed_acceptance_time_without_a_clear_utc_form_is_refused(tool, listed):
    with pytest.raises(ValueError, match="acceptanceDateTime"):
        tool.check_index(page(), row(accepted=listed))


@pytest.mark.parametrize("displayed", [
    "", "2027-01-15", "2027-01-15 16:05", "2027-01-15T16:05:00", "01/15/2027 16:05:00", "2027-01-15 16:05:00 UTC",
    "2027-01-15 16:05:00 EST", "2027-01-15 16:05:00Z", "2027-01-15 16:05:00-05:00", "2027-01-15 16:05:00.5",
    "2027-01-15 16:05:00 (UTC)", "2027-01-15 16:05:00 utc", "2027-01-15 16:05:00, UTC", "2027-01-15 16:05:00 Pacific Time",
    "2027-01-15 16:05:00 +03:00", "2027-01-15 16:05:00 + 03:00", "2027-01-15 16:05:00 ", "\uff12\uff10\uff12\uff17-01-15 16:05:00",
    "2027-01-15 16:05:001", "2027-02-30 16:05:00", "2027-01-15 25:05:00"])
def test_a_displayed_acceptance_time_that_is_missing_or_malformed_is_refused(tool, displayed):
    with pytest.raises(ValueError, match="Accepted"):
        tool.check_index(page(accepted=displayed), row())


@pytest.mark.parametrize("second", ["2027-01-15 16:06:00", "2027-01-15 16:05:00 UTC", "unknown"])
def test_two_displayed_acceptance_times_are_refused(tool, second):
    two = page() + f'<div class="infoHead">Accepted</div><div class="info">{second}</div>'.encode()
    with pytest.raises(ValueError, match="Accepted"):
        tool.check_index(two, row())


@pytest.mark.parametrize("label", ["ACCEPTED", "accepted", " Accepted: "])
def test_a_second_label_in_another_form_is_refused(tool, label):
    with pytest.raises(ValueError, match="Accepted"):
        tool.check_index(page() + f"<div>{label}</div><div>2027-01-15 17:00:00</div>".encode(), row())


def test_an_acceptance_time_outside_its_usual_place_is_refused(tool):
    moved = page().replace(b'Accepted</div><div class="info">', b'Accepted</div><div class="other">')
    with pytest.raises(ValueError, match="no single value for Accepted"):
        tool.check_index(moved, row())


def test_the_word_in_ordinary_text_does_not_stop(tool):
    text = b"<p>Accepted filings are listed here. Not every form is accepted.</p>"
    assert tool.check_index(page() + text, row()) == (URL, "2027-01-15 16:05:00")


@pytest.mark.parametrize("displayed,listed", [
    ("2026-11-01 01:30:00", "2026-11-01T05:30:00.000Z"),   # happens twice, first in summer time
    ("2026-11-01 01:30:00", "2026-11-01T06:30:00.000Z"),   # and again in winter time
    ("2027-03-14 02:30:00", "2027-03-14T07:30:00.000Z")])  # never happens
def test_an_hour_that_the_clock_change_makes_unclear_is_refused(tool, displayed, listed):
    with pytest.raises(ValueError, match="clock change"):
        tool.check_index(page(accepted=displayed), row(accepted=listed))


def test_a_missing_time_zone_database_is_refused(tool, monkeypatch):
    def missing(name):
        raise tool.ZoneInfoNotFoundError(name)
    monkeypatch.setattr(tool, "ZoneInfo", missing)
    with pytest.raises(ValueError, match="time zone database"):
        tool.check_index(page(), row())


def test_a_page_or_a_list_without_any_acceptance_time_is_refused(tool):
    with pytest.raises(ValueError, match="no single value for Accepted"):
        tool.check_index(page().replace(b"Accepted", b"Received"), row())
    listing = json.loads(submissions(row()))
    del listing["filings"]["recent"]["acceptanceDateTime"]
    with pytest.raises(KeyError, match="acceptanceDateTime"):  # main reports it and stops
        tool.find_filing(json.dumps(listing), "2026-12")


@pytest.mark.parametrize("other", [None, 0, "", "2027-01-20T12:00:00"])
def test_the_first_filing_is_not_chosen_beside_an_unclear_acceptance_time(tool, other):
    with pytest.raises(ValueError, match="acceptanceDateTime"):
        tool.find_filing(submissions(row(), row(accepted=other, number="0001193125-27-000009")), "2026-12")


def test_the_first_filing_is_chosen_by_instant_and_not_by_spelling(tool):
    first, second = row(accepted="2027-01-15T21:05:00Z"), row(accepted="2027-01-15T21:05:00.500Z", number="0001193125-27-000009")
    assert tool.find_filing(submissions(second, first), "2026-12") == (first, [second])
    same = row(accepted="2027-01-15T21:05:00.000Z", number="0001193125-27-000009")
    with pytest.raises(ValueError, match="share one acceptance time"):
        tool.find_filing(submissions(first, same), "2026-12")


def test_stored_evidence_with_two_acceptance_times_is_refused_later_too(study, tool, tmp_path):  # noqa: F811
    tool.collect(tmp_path, "2026-12", NOW, Edgar())
    plan = score(study, tool, tmp_path)
    place, other = tmp_path / "evidence/filing-2026-12", page(accepted="2027-01-15 16:06:00")
    record = json.loads((place / "filing.json").read_bytes())
    record |= dict(accepted_on_index_page="2027-01-15 16:06:00", index_sha256=tool.sha(other))
    (place / "index.html").write_bytes(other)
    (place / "filing.json").write_text(json.dumps(record))
    with pytest.raises(ValueError, match="Acceptance times differ"):
        tool.package(plan, tmp_path, NOW)
    (tmp_path / "2027-02.receipt.json").unlink()
    with pytest.raises(ValueError, match="Acceptance times differ"):
        tool.ready(plan, tmp_path, NOW, MODEL)


def test_other_acceptance_times_leave_nothing_behind(tool, tmp_path):
    with pytest.raises(ValueError, match="Acceptance times differ"):
        tool.collect(tmp_path, "2026-12", NOW, Edgar(index=page(accepted="2027-01-15 16:05:01")))
    assert [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_no_request_without_a_contact(tool, monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(tool, "urlopen", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(ValueError, match="SEC_USER_AGENT"):
        tool.sec_get(tool.SUBMISSIONS)


def test_ready_only_inside_an_open_window_with_a_verified_filing(study, tool, tmp_path):  # noqa: F811
    plan = study.protocol()
    with pytest.raises(OSError):
        tool.ready(plan, tmp_path, NOW, MODEL)
    tool.collect(tmp_path, "2026-12", NOW, Edgar())
    with pytest.raises(OSError):  # no first reconstruction yet
        tool.ready(plan, tmp_path, NOW, MODEL)
    tool.reference(tmp_path, MODEL, NOW, first=True)
    assert tool.ready(plan, tmp_path, NOW, MODEL)["score_before_utc"] == "2027-02-01T00:00:00Z"
    with pytest.raises(ValueError, match="No scoring window"):
        tool.ready(plan, tmp_path, NOW - timedelta(days=20), MODEL)
    with pytest.raises(ValueError, match="earlier window"):
        tool.ready(plan, tmp_path, datetime(2027, 2, 1, tzinfo=timezone.utc), MODEL)
    score(study, tool, tmp_path)
    with pytest.raises(ValueError, match="already has a receipt"):
        tool.ready(plan, tmp_path, NOW, MODEL)


def test_ready_refuses_changed_files(study, tool, tmp_path):  # noqa: F811
    tool.collect(tmp_path, "2026-12", NOW, Edgar())
    for name in ("2026-12.xml", "evidence/filing-2026-12/index.html"):
        path = tmp_path / name
        before = path.read_bytes()
        path.write_bytes(before + b" ")
        with pytest.raises(ValueError, match="does not agree"):
            tool.ready(study.protocol(), tmp_path, NOW, MODEL)
        path.write_bytes(before)


@pytest.fixture
def packed(study, tool, tmp_path):  # noqa: F811
    folder = tmp_path / "santander-forward"
    tool.collect(folder, "2026-12", NOW, Edgar())
    plan = score(study, tool, folder)
    return plan, folder, tool.package(plan, folder, NOW)


def test_the_package_is_canonical_and_holds_no_loan(tool, packed):
    import rfc8785
    plan, folder, place = packed
    data = (place / "manifest.json").read_bytes()
    manifest = json.loads(data)
    assert rfc8785.dumps(manifest) == data and b"test-" not in data
    assert manifest["receipt_sha256"] == tool.sha((folder / "2027-02.receipt.json").read_bytes())
    with pytest.raises(FileExistsError):
        tool.package(plan, folder, NOW)


@pytest.mark.parametrize("change", [
    dict(outcome="2027-03"), dict(plan_sha256="0" * 64), dict(scored_utc="2027-01-14"), dict(scored_utc="2027-01-17"),
    dict(predictions_sha256="x"), dict(extra=1), dict(anchor=dict(accession="0001193125-27-000002"))])
def test_a_foreign_receipt_is_not_packed(study, tool, tmp_path, change):  # noqa: F811
    tool.collect(tmp_path, "2026-12", NOW, Edgar())
    plan = score(study, tool, tmp_path)
    path = tmp_path / "2027-02.receipt.json"
    path.write_text(json.dumps(json.loads(path.read_bytes()) | change))
    with pytest.raises(ValueError):
        tool.package(plan, tmp_path, NOW)


def test_the_model_and_the_runtime_may_not_change(study, tool, tmp_path, monkeypatch):  # noqa: F811
    saved = tool.reference(tmp_path, MODEL, NOW, first=True)
    assert tool.reference(tmp_path, MODEL, NOW + timedelta(days=60), first=True) == saved
    with pytest.raises(ValueError, match="last digits"):
        tool.reference(tmp_path, "b" * 64, NOW, first=True)
    tool.collect(tmp_path, "2026-12", NOW, Edgar())
    plan = score(study, tool, tmp_path)
    monkeypatch.setattr(tool, "runtime", lambda: dict(python="other"))
    with pytest.raises(ValueError, match="Runtime differs"):
        tool.reference(tmp_path, MODEL, NOW)
    with pytest.raises(ValueError, match="Runtime differs"):
        tool.package(plan, tmp_path, NOW)


def test_the_fingerprint_sees_the_last_bit(tool):
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    model = make_pipeline(StandardScaler(), LogisticRegression()).fit([[0., 1.], [1., 3.], [2., 0.], [3., 5.]], [0, 0, 1, 1])
    before = tool.fingerprint_of(model)
    assert tool.fingerprint_of(model) == before
    for part in (model[0].mean_, model[0].scale_, model[-1].coef_[0], model[-1].intercept_):
        kept = part[0]
        part[0] = np.nextafter(kept, 9)
        assert tool.fingerprint_of(model) != before
        part[0] = kept
    assert tool.fingerprint_of(model) == before


class Authority:
    """A local RFC 3161 authority. It signs with the real clock."""
    def __init__(self, tool, home):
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
        self.root = tool.sha(ssl.PEM_cert_to_DER_cert(self.bundle.read_text()))

    def run(self, *words):
        subprocess.run([OPENSSL, *words], cwd=self.home, check=True, capture_output=True)

    def __call__(self, url, query):
        self.queries.append(query)
        (self.home / "q").write_bytes(query)
        self.run("ts", "-reply", "-config", "ts.cnf", "-section", "tsa", "-queryfile", "q", "-signer", "tsa.pem",
                 "-inkey", "tsa.key", "-out", "r")
        return (self.home / "r").read_bytes()


@pytest.fixture
def authority(tool, tmp_path):
    home = tmp_path / "authority"
    home.mkdir()
    return Authority(tool, home)


@pytest.fixture
def stamped(tool, packed, authority, monkeypatch):
    """The synthetic window lies in the future of the real clock, so only the time rule gets a wider start."""
    monkeypatch.setattr(tool, "SKEW", timedelta(days=36500))
    monkeypatch.setattr(tool, "window_end", lambda window: datetime(2126, 1, 1, tzinfo=timezone.utc))
    plan, folder, place = packed
    result = tool.stamp(place, NOW, authority.bundle, OPENSSL, "test", authority.root, authority)
    return plan, folder, place, result


@needs_openssl
def test_stamp_sends_only_the_digest_and_keeps_every_proof(tool, authority, stamped):
    plan, folder, place, result = stamped
    data = (place / "manifest.json").read_bytes()
    (query,) = authority.queries
    assert bytes.fromhex(tool.sha(data)) in query and len(query) < 100
    assert {p.name for p in place.iterdir()} == {*tool.FILES, "verification.json"}
    assert (place / "chain.pem").read_text().count("BEGIN CERTIFICATE") >= 1
    assert result["nonce"].startswith("0x") and result["manifest_sha256"] == tool.sha(data)
    assert tool.verify(plan, folder, "2027-02", OPENSSL, authority.root) == result
    with pytest.raises(ValueError, match="already has"):
        tool.stamp(place, NOW, authority.bundle, OPENSSL, "test", authority.root, authority)


@needs_openssl
@pytest.mark.parametrize("name", [
    "manifest.json", "request.tsq", "response.tsr", "chain.pem", "root.pem", "../../2027-02.receipt.json",
    "../../2026-12.xml", "../filing-2026-12/submissions.json"])
def test_verify_finds_every_changed_file(tool, authority, stamped, name):
    plan, folder, place, _ = stamped
    path = place / name
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError):
        tool.verify(plan, folder, "2027-02", OPENSSL, authority.root)


@needs_openssl
@pytest.mark.parametrize("same_digest", [False, True])  # the second differs in its nonce alone
def test_an_answer_to_another_request_is_refused(tool, packed, authority, same_digest):
    _, _, place = packed
    digest = tool.sha((place / "manifest.json").read_bytes()) if same_digest else "0" * 64
    subprocess.run([OPENSSL, "ts", "-query", "-digest", digest, "-sha256", "-cert", "-out", "other"],
                   cwd=authority.home, check=True, capture_output=True)
    other = (authority.home / "other").read_bytes()
    with pytest.raises(ValueError, match="openssl ts failed"):
        tool.stamp(place, NOW, authority.bundle, OPENSSL, "test", authority.root, lambda url, query: authority(url, other))
    assert [p.name for p in place.iterdir()] == ["manifest.json"]  # nothing half finished, so a new try is possible


@needs_openssl
def test_an_unpinned_root_is_refused(tool, packed, authority):
    with pytest.raises(ValueError, match="pinned root"):
        tool.stamp(packed[2], NOW, authority.bundle, OPENSSL, "test", tool.ROOT_SHA256, authority)
    assert authority.queries == []


def test_no_stamp_once_the_outcome_month_begins(tool, packed, tmp_path):
    with pytest.raises(ValueError, match="outcome month has begun"):
        tool.stamp(packed[2], datetime(2027, 2, 1, tzinfo=timezone.utc), tmp_path, post=lambda *a: pytest.fail("sent"))


def test_the_token_time_must_lie_in_the_window(tool, packed):
    manifest = json.loads((packed[2] / "manifest.json").read_bytes())
    tool.check_moment(manifest, NOW + timedelta(seconds=30))
    for moment in (NOW - timedelta(hours=1), datetime(2027, 2, 1, tzinfo=timezone.utc)):
        with pytest.raises(ValueError, match="outside"):
            tool.check_moment(manifest, moment)


def test_this_tool_is_no_part_of_the_lock(study):  # noqa: F811
    assert "benchmarks/santander_forward_evidence.py" not in study.protocol()["dependencies"]


@needs_openssl
def test_all_three_windows_from_filing_to_evaluation(study, tool, authority, tmp_path, monkeypatch):  # noqa: F811
    """The whole monthly round on synthetic loans. The evaluation is the locked one."""
    monkeypatch.setattr(tool, "SKEW", timedelta(days=36500))
    folder, plan = tmp_path / "santander-forward", study.protocol()
    tool.reference(folder, MODEL, NOW, first=True)
    for i, month in enumerate(tool.MONTHS):
        now = datetime(2027, i + 1, 18, 12, tzinfo=timezone.utc)
        end = f"{month}-{study.monthrange(*map(int, month.split('-')))[1]}"
        number, filed = f"0001193125-27-00000{i + 1}", f"2027-0{i + 1}-17"
        link = f"/Archives/edgar/data/1383094/{number.replace('-', '')}/sdart243ex102.xml"
        losses = "".join(f"""<assets><assetNumber>test-{j}</assetNumber>
        <reportingPeriodEndingDate>{end[5:]}-{end[:4]}</reportingPeriodEndingDate>
        <reportingPeriodActualEndBalanceAmount>100</reportingPeriodActualEndBalanceAmount>
        <currentDelinquencyStatus>{j}</currentDelinquencyStatus>
        <chargedoffPrincipalAmount>{[0, 1, -1][j]}</chargedoffPrincipalAmount></assets>""" for j in range(3))
        moment = f"{filed}T{21 if i < 2 else 20}:05:00.000Z"  # 16:05 in New York, from 14 March in summer time
        tool.collect(folder, month, now, Edgar(submissions(row(period=end, filed=filed, accepted=moment, number=number)),
                                               page(filed=filed, period=end, link=link, number=number),
                                               f'<root xmlns="{NS}">{losses}</root>'.encode()))
        if i < 3:
            window = tool.ready(plan, folder, now, MODEL)["window"]
            score(study, tool, folder, now)
            tool.stamp(tool.package(plan, folder, now), now, authority.bundle, OPENSSL, "test", authority.root, authority)
            tool.verify(plan, folder, window["outcome"], OPENSSL, authority.root)
    report = study.evaluate(plan, folder, SyntheticModel(), datetime(2027, 5, 31).date())
    assert [r["receipt"]["outcome"] for r in report["evaluations"]] == ["2027-02", "2027-03", "2027-04"]
