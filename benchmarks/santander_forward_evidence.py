"""Evidence around the locked Santander forward study. The study itself stays in santander_forward.py.

reference  rebuild the fixed historical model once more and hold its exact numbers against the first time
collect    find the first original ABS-EE of a month on EDGAR, verify it and store it with the official evidence
ready      say whether the locked score command may run now
package    bind the score receipt, the filing evidence and the runtime in one canonical manifest
stamp      send only the SHA-256 of that manifest to an RFC 3161 authority and keep everything that proves the answer
verify     check a stored package again, offline

The only fit is the protocol's own reconstruction from the old training data. Nothing here scores or evaluates a
Santander month, and no finished file is ever overwritten.
"""
import argparse
import hashlib
import html
import json
import os
import platform
import re
import shutil
import ssl
import subprocess
import tempfile
import time
from calendar import monthrange
from datetime import datetime, timedelta, timezone
from importlib.metadata import version
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import numpy as np
import rfc8785
from threadpoolctl import threadpool_info, threadpool_limits

import santander_forward as study

SEC = "https://www.sec.gov/Archives/edgar/data/2024522/"
SUBMISSIONS = "https://data.sec.gov/submissions/CIK0002024522.json"
EXHIBIT = "sdart243ex102.xml"
AUTHORITY = "http://timestamp.digicert.com"
ROOT_SHA256 = "552f7bdcf1a7af9e6ce672017f4f12abf77240c78e761ac203d1d9d20ac89988"  # DigiCert Trusted Root G4
MONTHS = ("2026-12", "2027-01", "2027-02", "2027-03", "2027-04")
SKEW = timedelta(minutes=5)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def utc(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_new(path, data):
    with path.open("xb") as file:
        file.write(data)


def sec_get(url):
    """One polite request. A refusal is reported and never retried."""
    agent = os.environ.get("SEC_USER_AGENT", "")
    if "@" not in agent:
        raise ValueError("Set SEC_USER_AGENT with a descriptive name and contact email")
    time.sleep(2)
    with urlopen(Request(url, headers={"User-Agent": agent}), timeout=180) as stream:
        return stream.read()


def listed_instant(value):
    """acceptanceDateTime of the submissions list. Its Z means UTC, and no other form is accepted."""
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{3})?Z", value, re.ASCII):
        raise ValueError("acceptanceDateTime is missing or not a UTC time")
    try:
        return datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError("acceptanceDateTime is no real time") from error


def find_filing(submissions, month):
    """The first original ABS-EE of the month, and every other ABS-EE or ABS-EE/A of the same period."""
    data = json.loads(submissions)
    if str(data["cik"]).lstrip("0") != "2024522":
        raise ValueError("Submissions of another registrant")
    recent = data["filings"]["recent"]
    keys = ("form", "reportDate", "filingDate", "acceptanceDateTime", "accessionNumber")
    rows = [dict(zip(keys, values)) for values in zip(*(recent[k] for k in keys), strict=True)]
    end = f"{month}-{monthrange(*map(int, month.split('-')))[1]}"
    same = sorted((r for r in rows if r["form"] in ("ABS-EE", "ABS-EE/A") and r["reportDate"] == end),
                  key=lambda r: listed_instant(r["acceptanceDateTime"]))
    originals = [r for r in same if r["form"] == "ABS-EE"]
    if not originals:
        late = [r["accessionNumber"] for r in rows if r["form"].startswith("ABS-EE") and r["filingDate"] > end]
        raise ValueError(f"No original ABS-EE with period {end}. Later ABS-EE filings to look at: {late or 'none'}")
    if len({listed_instant(r["acceptanceDateTime"]) for r in originals}) != len(originals):
        raise ValueError("Two originals share one acceptance time")
    return originals[0], [r for r in same if r is not originals[0]]


def displayed_instant(value):
    """Accepted on the index page. EDGAR shows New York time without saying so, in winter UTC-5 and in summer UTC-4."""
    try:
        zone = ZoneInfo("America/New_York")
    except ZoneInfoNotFoundError as error:
        raise ValueError("The time zone database is missing") from error
    if not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", value, re.ASCII):
        raise ValueError("Accepted is not a plain date and time")
    try:
        local = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=zone)
    except ValueError as error:
        raise ValueError("Accepted is no real time") from error
    if local.utcoffset() != local.replace(fold=1).utcoffset():  # an hour that comes twice or never
        raise ValueError("Accepted lies in the hour of a clock change")
    return local.astimezone(timezone.utc)


def check_index(page, filing):
    """The filing's own index page must agree with the submissions list, also on the instant of acceptance."""
    text = page.decode("utf-8", "replace")
    links = {link for link in re.findall(r'href="([^"]+)"', text) if link.rsplit("/", 1)[-1] == EXHIBIT}
    words = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text)))

    def field(name, pattern):
        found = set(re.findall(name + r"\s*:?\s*(" + pattern + ")", words))
        if len(found) != 1:
            raise ValueError(f"Index page has no single value for {name}")
        return found.pop()

    if (filing["accessionNumber"] not in words or not re.search(r"\bForm ABS-EE(?![/\w-])", words)
            or field("Filing Date", r"\d{4}-\d\d-\d\d") != filing["filingDate"]
            or field("Period of Report", r"\d{4}-\d\d-\d\d") != filing["reportDate"]):
        raise ValueError("Index page disagrees with the submissions list")
    folder = filing["accessionNumber"].replace("-", "")
    allowed = {f"/Archives/edgar/data/{cik}/{folder}/{EXHIBIT}" for cik in ("2024522", "1383094")}
    if len(links) != 1 or not links <= allowed:
        raise ValueError("Index page does not link exactly one expected exhibit")
    # Read from the page's own fields, so that a zone, an offset or a second label cannot hide beside the time.
    shown = re.findall(r'<div class="infoHead">Accepted</div>\s*<div class="info">([^<]*)</div>', text)
    if len(shown) != 1 or len(re.findall(r">\s*accepted\s*:?\s*<", text, re.IGNORECASE)) != 1:
        raise ValueError("Index page has no single value for Accepted")
    accepted = shown[0]
    if displayed_instant(accepted) != listed_instant(filing["acceptanceDateTime"]):
        raise ValueError("Acceptance times differ between the index page and the submissions list")
    return "https://www.sec.gov" + links.pop(), accepted


def collect(folder, month, now, get=sec_get):
    if month not in MONTHS:
        raise ValueError("Not a month of this study")
    evidence = folder / "evidence" / ("filing-" + month)
    exhibit, metadata = folder / (month + ".xml"), folder / (month + ".json")
    if any(path.exists() for path in (evidence, exhibit, metadata)):
        raise ValueError("This month is already stored")
    submissions = get(SUBMISSIONS)
    filing, others = find_filing(submissions, month)
    accession = filing["accessionNumber"]
    index_url = SEC + accession.replace("-", "") + "/" + accession + "-index.html"
    index = get(index_url)
    url, accepted = check_index(index, filing)
    data = get(url)
    info = dict(filed=filing["filingDate"], cik="2024522", accession=accession, sha256=sha(data), url=url)
    record = dict(month=month, retrieved_utc=utc(now), filing=filing, accepted_on_index_page=accepted,
                  other_filings_of_the_period=others, index_url=index_url, submissions_url=SUBMISSIONS,
                  exhibit_sha256=sha(data), index_sha256=sha(index), submissions_sha256=sha(submissions))
    folder.mkdir(parents=True, exist_ok=True)
    evidence.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        temp = Path(temp)
        write_new(temp / exhibit.name, data)
        write_new(temp / metadata.name, json.dumps(info, indent=2).encode() + b"\n")
        study.exhibit(temp, month, now.astimezone(timezone.utc).date())  # the locked checks, before anything is kept
        kept = temp / "evidence"
        kept.mkdir()
        for name, content in (("submissions.json", submissions), ("index.html", index),
                              ("filing.json", json.dumps(record, indent=2).encode() + b"\n")):
            write_new(kept / name, content)
        os.rename(kept, evidence)
        os.rename(temp / exhibit.name, exhibit)
        os.rename(temp / metadata.name, metadata)
    return record


def filing_evidence(folder, month):
    """Digests of the stored official evidence, after checking that all of it still belongs together."""
    place = folder / "evidence" / ("filing-" + month)
    record = json.loads((place / "filing.json").read_bytes())
    info = json.loads((folder / (month + ".json")).read_bytes())
    submissions, index = (place / "submissions.json").read_bytes(), (place / "index.html").read_bytes()
    filing, others = find_filing(submissions, month)
    url, accepted = check_index(index, filing)
    expected = dict(filed=filing["filingDate"], cik="2024522", accession=filing["accessionNumber"],
                    sha256=study.digest(folder / (month + ".xml")), url=url)
    if (info != expected or record["filing"] != filing or record["other_filings_of_the_period"] != others
            or record["accepted_on_index_page"] != accepted or record["exhibit_sha256"] != info["sha256"]
            or record["index_sha256"] != sha(index) or record["submissions_sha256"] != sha(submissions)):
        raise ValueError("Stored filing evidence for " + month + " does not agree")
    return dict(accepted=accepted, exhibit_sha256=info["sha256"], filing_sha256=study.digest(place / "filing.json"),
                index_sha256=sha(index), submissions_sha256=sha(submissions))


def runtime():
    libraries = sorted((i["internal_api"], str(i["version"]), str(i.get("architecture"))) for i in threadpool_info())
    return dict(system=platform.system(), machine=platform.machine(), processor=platform.processor(), python=platform.python_version(),
                **{name: version(name) for name in ("numpy", "scipy", "scikit-learn", "threadpoolctl")},
                libraries=[list(item) for item in libraries])


def fingerprint_of(model):
    """SHA-256 over every bit of the fitted numbers. Rounded metrics can agree while predictions differ."""
    scaler, logistic = model[0], model[-1]
    return sha(b"".join(np.asarray(part, dtype="<f8").tobytes()
                        for part in (scaler.mean_, scaler.scale_, logistic.coef_, logistic.intercept_)))


@threadpool_limits.wrap(limits=1)
def rebuild(data):
    """The locked reconstruction, which stops unless the historical metrics match exactly."""
    _, models = study.prior.sponsor.transfer.external.fit_reference(data / "auto-transfer/2006743", False)
    return fingerprint_of(models[0])


def reference(folder, fingerprint, now, first=False):
    """Store the first fingerprint with its runtime. Every later one must be identical."""
    path, current = folder / "evidence" / "reference.json", runtime()
    if first and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        record = dict(model_sha256=fingerprint, recorded_utc=utc(now), runtime=current)
        write_new(path, json.dumps(record, indent=2).encode() + b"\n")
    saved = json.loads(path.read_bytes())
    if saved["runtime"] != current:
        raise ValueError("Runtime differs from the one of the first reconstruction")
    if saved["model_sha256"] != fingerprint:
        raise ValueError("The rebuilt model differs from the first one in its last digits")
    return saved


def current_window(plan, now):
    month = utc(now)[:7]
    window = next((w for w in plan["windows"] if w["interim"] == month), None)
    if not window:
        raise ValueError("No scoring window is open this month")
    return window


def window_end(window):
    return datetime.fromisoformat(window["outcome"] + "-01T00:00:00+00:00")


def ready(plan, folder, now, fingerprint):
    window = current_window(plan, now)
    today = now.astimezone(timezone.utc).date()
    if (folder / (window["outcome"] + ".receipt.json")).exists():
        raise ValueError("This window already has a receipt")
    earlier = [w for w in plan["windows"] if w["outcome"] < window["outcome"]]
    if any(not (folder / "evidence" / ("package-" + w["outcome"]) / "verification.json").exists() for w in earlier):
        raise ValueError("An earlier window has no verified timestamp, so the comparison is incomplete")
    evidence = filing_evidence(folder, window["anchor"])
    info, _ = study.exhibit(folder, window["anchor"], today)
    study.check_time(window, info["filed"], today, today)
    return dict(window=window, filed=info["filed"], evidence=evidence, reference=reference(folder, fingerprint, now),
                score_before_utc=utc(window_end(window)))


def package(plan, folder, now):
    window = current_window(plan, now)
    today = now.astimezone(timezone.utc).date()
    path = folder / (window["outcome"] + ".receipt.json")
    receipt = json.loads(path.read_bytes())
    evidence = filing_evidence(folder, window["anchor"])
    info = json.loads((folder / (window["anchor"] + ".json")).read_bytes())
    if (set(receipt) != {"plan_sha256", "outcome", "scored_utc", "anchor", "eligible", "predictions_sha256"}
            or receipt["plan_sha256"] != study.digest(study.PLAN) or receipt["outcome"] != window["outcome"]
            or receipt["anchor"] != info or not re.fullmatch("[0-9a-f]{64}", receipt["predictions_sha256"])):
        raise ValueError("The receipt does not belong to this window")
    study.check_time(window, info["filed"], study.date.fromisoformat(receipt["scored_utc"]), today)
    base = json.loads((folder / "evidence/reference.json").read_bytes())
    if base["runtime"] != runtime():
        raise ValueError("Runtime differs from the one of the first reconstruction")
    manifest = rfc8785.dumps(dict(
        kind="aegis.santander-forward.prediction-package", format=1, study=plan["study"], window=window,
        packaged_utc=utc(now), receipt=receipt, receipt_sha256=study.digest(path), filing_evidence=evidence,
        runner_sha256=plan["dependencies"]["benchmarks/santander_forward.py"], reference=base))
    place = folder / "evidence" / ("package-" + window["outcome"])
    place.mkdir(exist_ok=True)
    write_new(place / "manifest.json", manifest)
    return place


def openssl(program, place, *words):
    result = subprocess.run([program, *words], cwd=place, capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f"openssl {words[0]} failed: " + (result.stderr or result.stdout).strip()[-400:])
    return result.stdout + result.stderr


def trusted_root(bundle, fingerprint):
    """The one pinned root out of a certificate bundle."""
    for pem in re.findall(r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----",
                          bundle.read_text(encoding="utf-8", errors="replace"), re.S):
        if sha(ssl.PEM_cert_to_DER_cert(pem)) == fingerprint:
            return pem.encode() + b"\n"
    raise ValueError("The pinned root certificate is not in this bundle")


def post_query(url, query):
    request = Request(url, data=query, headers={"Content-Type": "application/timestamp-query"})
    with urlopen(request, timeout=60) as stream:
        return stream.read()


def check_token(place, program, fingerprint):
    """Verify the stored token against the manifest and against the query with its nonce, using only stored files."""
    if sha(ssl.PEM_cert_to_DER_cert((place / "root.pem").read_text())) != fingerprint:
        raise ValueError("Stored root is not the pinned one")
    trust = ("-CAfile", "root.pem", "-untrusted", "chain.pem")
    openssl(program, place, "ts", "-verify", "-queryfile", "request.tsq", "-in", "response.tsr", *trust)
    openssl(program, place, "ts", "-verify", "-data", "manifest.json", "-in", "response.tsr", *trust)
    query = openssl(program, place, "ts", "-query", "-in", "request.tsq", "-text")
    reply = openssl(program, place, "ts", "-reply", "-in", "response.tsr", "-text")

    def field(text, name):
        found = re.findall(rf"^{name}: (.+?)\s*$", text, re.M)
        if len(found) != 1 or found[0] == "unspecified":
            raise ValueError("Timestamp has no " + name.lower())
        return found[0]

    nonce = field(query, "Nonce")
    if nonce != field(reply, "Nonce") or field(reply, "Hash Algorithm") != "sha256":
        raise ValueError("Timestamp answers another request")
    stamped = re.sub(r"\.\d+", "", field(reply, "Time stamp"))
    moment = datetime.strptime(stamped, "%b %d %H:%M:%S %Y GMT").replace(tzinfo=timezone.utc)
    return dict(stamped_utc=utc(moment), nonce=nonce, serial=field(reply, "Serial number"),
                policy=field(reply, "Policy OID")), moment


def check_moment(manifest, moment):
    packaged = datetime.fromisoformat(manifest["packaged_utc"])
    if not packaged - SKEW <= moment < window_end(manifest["window"]):
        raise ValueError("The timestamp lies outside the scoring window")


FILES = ("manifest.json", "request.tsq", "response.tsr", "token.der", "chain.pem", "root.pem")


def stamp(place, now, bundle, program="openssl", url=AUTHORITY, fingerprint=ROOT_SHA256, post=post_query):
    data = (place / "manifest.json").read_bytes()
    manifest = json.loads(data)
    if (place / "verification.json").exists():
        raise ValueError("This package already has a verified timestamp")
    if now >= window_end(manifest["window"]):
        raise ValueError("The outcome month has begun")
    root = trusted_root(bundle, fingerprint)
    with tempfile.TemporaryDirectory(dir=place) as temp:
        temp = Path(temp)
        write_new(temp / "manifest.json", data)
        write_new(temp / "root.pem", root)
        openssl(program, temp, "ts", "-query", "-digest", sha(data), "-sha256", "-cert", "-out", "request.tsq")
        write_new(temp / "response.tsr", post(url, (temp / "request.tsq").read_bytes()))
        openssl(program, temp, "ts", "-reply", "-in", "response.tsr", "-token_out", "-out", "token.der")
        openssl(program, temp, "pkcs7", "-inform", "DER", "-in", "token.der", "-print_certs", "-out", "chain.pem")
        token, moment = check_token(temp, program, fingerprint)
        check_moment(manifest, moment)
        result = dict(manifest_sha256=sha(data), authority=url, root_sha256=fingerprint, **token,
                      files={name: study.digest(temp / name) for name in FILES},
                      openssl=openssl(program, temp, "version").strip())
        write_new(temp / "verification.json", json.dumps(result, indent=2).encode() + b"\n")
        for name in (*FILES[1:], "verification.json"):  # the verification last, so that it never stands alone
            os.replace(temp / name, place / name)
    return result


def verify(plan, folder, outcome, program="openssl", fingerprint=ROOT_SHA256):
    place = folder / "evidence" / ("package-" + outcome)
    data = (place / "manifest.json").read_bytes()
    manifest, saved = json.loads(data), json.loads((place / "verification.json").read_bytes())
    window = next(w for w in plan["windows"] if w["outcome"] == outcome)
    receipt = folder / (outcome + ".receipt.json")
    if (rfc8785.dumps(manifest) != data or manifest["window"] != window
            or manifest["receipt_sha256"] != study.digest(receipt)
            or manifest["receipt"] != json.loads(receipt.read_bytes())
            or manifest["receipt"]["plan_sha256"] != study.digest(study.PLAN)
            or manifest["filing_evidence"] != filing_evidence(folder, window["anchor"])):
        raise ValueError("The manifest no longer matches the stored files")
    if saved["manifest_sha256"] != sha(data) or saved["files"] != {n: study.digest(place / n) for n in FILES}:
        raise ValueError("A stored timestamp file changed")
    token, moment = check_token(place, program, fingerprint)
    check_moment(manifest, moment)
    if any(saved[key] != value for key, value in token.items()):
        raise ValueError("The verification record differs from the token")
    return saved


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["reference", "collect", "ready", "package", "stamp", "verify"])
    parser.add_argument("--month", help="reporting month for collect, outcome month for stamp and verify")
    parser.add_argument("--data", type=Path, default=study.ROOT / "data/raw")
    parser.add_argument("--openssl", default=shutil.which("openssl") or "openssl")
    parser.add_argument("--roots", type=Path, help="certificate bundle that holds the pinned root, for stamp")
    args = parser.parse_args()
    plan, folder, now = study.protocol(), args.data / "santander-forward", datetime.now(timezone.utc)
    if args.action in ("collect", "stamp", "verify") and not args.month:
        parser.error("--month is required")
    if args.action == "reference":
        result = reference(folder, rebuild(args.data), now, first=True)
    elif args.action == "collect":
        result = collect(folder, args.month, now)
    elif args.action == "ready":
        current_window(plan, now)  # before the slow part
        result = ready(plan, folder, now, rebuild(args.data))
    elif args.action == "package":
        place = package(plan, folder, now)
        result = dict(package=place.name, manifest_sha256=study.digest(place / "manifest.json"))
    elif args.action == "stamp":
        if not args.roots:
            parser.error("--roots is required")
        result = stamp(folder / "evidence" / ("package-" + args.month), now, args.roots, args.openssl)
    else:
        result = verify(plan, folder, args.month, args.openssl)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, OSError, ValueError) as error:
        raise SystemExit(f"Forward evidence stopped: {error}") from error
