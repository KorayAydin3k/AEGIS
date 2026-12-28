"""Offline check of one monthly report against two stored SEC pages: the pool's submissions list and the filing's index page.

Every value comes from the pages, nothing is typed by hand. Anything missing, unclear or contradictory stops the run.
"""
import hashlib
import html
import json
import re
from calendar import monthrange
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CIK = "2006743"
POOL_WORDS = ("bridgecrest", "2024-1")
SEC = "https://www.sec.gov"


def utc(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def month_end(month):
    return f"{month}-{monthrange(*map(int, month.split('-')))[1]}"


def listed_instant(text):
    """acceptanceDateTime of the submissions list, which is a UTC time."""
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.000)?Z", text, re.ASCII):
        raise ValueError("The submissions list has no usable acceptance time")
    return datetime.fromisoformat(text)


def shown_instant(text):
    """Accepted on the index page. EDGAR shows New York time without saying so."""
    try:
        zone = ZoneInfo("America/New_York")
    except ZoneInfoNotFoundError as error:
        raise ValueError("The time zone database is missing") from error
    if not re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", text, re.ASCII):
        raise ValueError("The index page has no usable acceptance time")
    local = datetime.fromisoformat(text).replace(tzinfo=zone)
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        raise ValueError("The acceptance time lies in the hour of a clock change")
    return local.astimezone(timezone.utc)


def read_list(content):
    """Pool name and all filings of the submissions list."""
    try:
        data = json.loads(content)
        recent, older = data["filings"]["recent"], data["filings"]["files"]
        keys = ("form", "reportDate", "filingDate", "acceptanceDateTime", "accessionNumber")
        entries = [dict(zip(keys, values, strict=True)) for values in zip(*(recent[key] for key in keys), strict=True)]
        cik, name = str(data["cik"]).lstrip("0"), data["name"].strip()
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ValueError("The submissions list cannot be read") from error
    if cik != CIK or not all(word in name.casefold().split() for word in POOL_WORDS):
        raise ValueError("The submissions list belongs to another registrant")
    if older:
        raise ValueError("The submissions list is incomplete, older filings are on further pages")
    return name, entries


def first_original(entries, month):
    """The first original ABS-EE of the month, and every other ABS-EE or amendment of the same period."""
    same = sorted((entry for entry in entries if str(entry["form"]).startswith("ABS-EE")
                   and entry["reportDate"] == month_end(month)), key=lambda entry: listed_instant(entry["acceptanceDateTime"]))
    originals = [entry for entry in same if entry["form"] == "ABS-EE"]
    if not originals:
        raise ValueError(f"No original ABS-EE for {month}")
    first = originals[0]
    if sum(listed_instant(entry["acceptanceDateTime"]) == listed_instant(first["acceptanceDateTime"]) for entry in originals) > 1:
        raise ValueError(f"Two originals for {month} share one acceptance time")
    return first, [entry for entry in same if entry is not first]


def plain(fragment):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", fragment)).split())


def single(values, what):
    if len(values) != 1:
        raise ValueError(f"The index page has no single {what}")
    return values[0]


def read_index(content):
    """What the filing's own page says about form, number, dates, companies and documents."""
    text = content.decode("utf-8", "replace")

    def info(label):
        return plain(single(re.findall(rf'<div class="infoHead">\s*{label}\s*</div>\s*<div class="info">(.*?)</div>', text, re.S), label))

    documents = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", text, re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)
        if len(cells) == 5:  # sequence, description, document, type, size
            documents.append((plain(cells[3]), re.findall(r'href="([^"]*)"', cells[2])))
    companies = []
    for span in re.findall(r'<span class="companyName">(.*?)</span>', text, re.S):
        found = re.fullmatch(r"(.+?) \([^()]*\)(?: ?/ ?\([^()]*\))* CIK ?: (\d{10})\b.*", plain(span))
        if found:
            companies.append((found[1], found[2].lstrip("0")))
    number = single(re.findall(r'<div id="secNum">(.*?)</div>', text, re.S), "accession number")
    return dict(form=plain(single(re.findall(r'<div id="formName">\s*<strong>(.*?)</strong>', text, re.S), "form")),
                accession=single(re.findall(r"\d{10}-\d\d-\d{6}", plain(number)), "accession number"),
                filed=info("Filing Date"), period=info("Period of Report"), accepted=info("Accepted"),
                companies=companies, documents=documents)


def verify(folder, month):
    """Description of the month's report, taken from the two pages after checking that they agree."""
    pages = [folder / "submissions.json", folder / "index.html"]
    if not all(path.is_file() for path in pages):
        raise ValueError(f"No official SEC pages for {month}")
    submissions, index = (path.read_bytes() for path in pages)
    name, entries = read_list(submissions)
    filing, others = first_original(entries, month)
    shown, accession = read_index(index), filing["accessionNumber"]
    accepted = listed_instant(filing["acceptanceDateTime"])
    if (shown["form"] != "Form ABS-EE" or shown["accession"] != accession or shown["filed"] != filing["filingDate"]
            or shown["period"] != month_end(month) or shown_instant(shown["accepted"]) != accepted):
        raise ValueError(f"The index page for {month} disagrees with the submissions list")
    if [company.casefold() for company, cik in shown["companies"] if cik == CIK] != [name.casefold()]:
        raise ValueError(f"The index page for {month} does not name this pool")
    if utc(accepted)[:10] <= month_end(month):
        raise ValueError(f"The report for {month} cannot be older than its month")
    exhibits = [links for kind, links in shown["documents"] if kind == "EX-102"]
    link = exhibits[0][0] if len(exhibits) == 1 and len(exhibits[0]) == 1 else ""
    address = re.fullmatch(rf"/Archives/edgar/data/(\d+)/{accession.replace('-', '')}/[\w.-]+\.xml", link, re.ASCII)
    if not address or address[1] not in {cik for _, cik in shown["companies"]}:
        raise ValueError(f"The index page for {month} does not list exactly one EX-102 file of this filing")
    return dict(month=month, form="ABS-EE", document_type="EX-102", cik=CIK, pool=name, period=month_end(month),
                accession=accession, filed=filing["filingDate"], accepted_utc=utc(accepted), url=SEC + link,
                index_url=f"{SEC}/Archives/edgar/data/{CIK}/{accession.replace('-', '')}/{accession}-index.html",
                index_sha256=hashlib.sha256(index).hexdigest(), submissions_sha256=hashlib.sha256(submissions).hexdigest(),
                not_used=[dict(form=entry["form"], accession=entry["accessionNumber"],
                               accepted_utc=utc(listed_instant(entry["acceptanceDateTime"]))) for entry in others])


def names_report(folder, month):
    """Whether this list already holds a report for a month."""
    _, entries = read_list((folder / "submissions.json").read_bytes())
    return any(str(entry["form"]).startswith("ABS-EE") and entry["reportDate"] == month_end(month) for entry in entries)
