"""Read aggregate research evidence for the dashboard from versioned reports."""
import csv
import gzip
import hashlib
import json
from math import fsum
from pathlib import Path
from typing import Any, Dict, Literal, Optional

import yaml
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .portfolio import RiskBand
from .taiwan_cards import UnknownMonth, report_with_months

WEB = Path(__file__).with_name("web")
DIST = Path(__file__).parent.parent.parent / "frontend" / "dist"
REGISTRY = Path("config/datasets.yaml")
router = APIRouter()

# Serve built frontend static assets.
if DIST.is_dir():
    router.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


# --- Cohort registry ---

def load_registry() -> Dict[str, Any]:
    """Read the registry that maps dataset names to cohorts and their sources."""
    try:
        registry = yaml.safe_load(REGISTRY.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        raise HTTPException(503, "Cohort registry unavailable") from None
    if not isinstance(registry, dict) or not registry:
        raise HTTPException(503, "Cohort registry unavailable")
    return registry


def cohort_entry(cohort_id: str) -> Dict[str, Any]:
    """Return the registry entry that owns a cohort identifier."""
    for entry in load_registry().values():
        if isinstance(entry, dict) and entry.get("cohort_id") == cohort_id:
            return entry
    raise HTTPException(404, f"Cohort {cohort_id} is not registered")


def cohort_view(view: str) -> str:
    """Return the cohort identifier registered for a dashboard view."""
    for entry in load_registry().values():
        if isinstance(entry, dict) and entry.get("view") == view:
            return entry["cohort_id"]
    raise HTTPException(503, f"No cohort is registered for the {view} view")


def load_cohort_csv(cohort_id: str) -> bytes:
    """Return the CSV bytes of a registered cohort, decompressing a stored gzip copy."""
    entry = cohort_entry(cohort_id)
    if entry.get("type") == "zip_archive":
        raise HTTPException(404, "Cohort does not publish a CSV snapshot")
    path = entry.get("path")
    if not path:
        raise HTTPException(503, "Cohort source is not stored locally")
    source = Path(path)
    if not source.is_file():
        raise HTTPException(503, "Cohort source unavailable")
    raw = source.read_bytes()
    if source.suffix == ".gz":
        try:
            raw = gzip.decompress(raw)
        except OSError:
            raise HTTPException(503, "Cohort source unavailable") from None
    return raw


def published(path: str, media_type: str) -> Response:
    """Return a committed evidence file unchanged, or report that it is unavailable."""
    source = Path(path)
    try:
        content = source.read_bytes()
    except OSError:
        raise HTTPException(503, "Published evidence unavailable") from None
    return Response(content=content, media_type=media_type)


# --- Pydantic Models ---

class HistoricalBand(RiskBand):
    observed_rate: float | None

class ReviewOutcomes(BaseModel):
    true_positive: int
    false_negative: int
    precision: float
    recall: float

class HistoricalPortfolio(BaseModel):
    model_id: str
    horizon_months: Literal[1]
    cohort: str
    partition: Literal["test"]
    accounts: int
    events: int
    mean_default_probability: float
    expected_default_count: float
    flagged_accounts: int
    flagged_share: float
    review_threshold: float
    bands: list[HistoricalBand]
    review: ReviewOutcomes

class DashboardEvidence(BaseModel):
    model_id: str
    cohort_id: str
    historical_portfolio: HistoricalPortfolio
    holdout: dict
    validation_comparison: dict
    score_psi: float
    example_accounts: list[dict[str, int]]

class MarketInstitution(BaseModel):
    institution: str
    institution_type: str
    source_line: int
    cards_in_circulation: int
    active_cards: int
    revolving_balance: int

class MarketMonth(BaseModel):
    month: str
    months: list[str]
    institutions: list[MarketInstitution]
    excluded_this_month: int
    unassigned_across_snapshot: int
    csv_sha256: str

# --- Core Logic ---

def historical_portfolio(report: dict, model_id: str) -> HistoricalPortfolio:
    review = report["review"]
    accounts = report["customers"]
    bands = [
        HistoricalBand(
            band_low_to_high=row["band_low_to_high"],
            accounts=row["customers"],
            share=row["customers"] / accounts,
            mean_default_probability=row["mean_prediction"],
            observed_rate=row["observed_fraction"],
        )
        for row in review["bands"]
    ]
    expected = fsum(b.accounts * b.mean_default_probability for b in bands if b.accounts)
    return HistoricalPortfolio(
        model_id=model_id, horizon_months=1, cohort=report["cohort"], partition=report["partition"],
        accounts=accounts, events=report["events"], mean_default_probability=expected / accounts,
        expected_default_count=expected, flagged_accounts=review["reviewed"],
        flagged_share=review["review_fraction"], review_threshold=review["threshold"],
        bands=bands, review=ReviewOutcomes.model_validate(review),
    )

def read_evidence(model_id: str, holdout_sha: str, examples: list[dict],
                  cohort_id: Optional[str] = None) -> DashboardEvidence:
    """Load the published held-out evidence for the registered research cohort."""
    cohort = cohort_id or cohort_view("evidence")
    if cohort_entry(cohort).get("view") != "evidence":
        raise HTTPException(404, "No published evidence for this cohort")

    path = Path("reports/uci350-holdout.json")
    try:
        raw = path.read_bytes()
    except OSError:
        raise HTTPException(503, "Held-out evidence unavailable") from None
    if hashlib.sha256(raw).hexdigest() != holdout_sha:
        raise HTTPException(503, "Held-out evidence differs from the frozen report")
    held = json.loads(raw)

    def read_fixed_report(name: str) -> dict:
        report_path = Path(f"reports/uci350-{name}.json")
        if not report_path.is_file():
            raise HTTPException(503, f"Fixed report {name} unavailable at {report_path}")
        return json.loads(report_path.read_text(encoding="utf-8"))

    comparison = read_fixed_report("comparison")
    monitor = read_fixed_report("monitoring")
    if (monitor["model_id"] != model_id or monitor["policy_sha256"] != held["policy_sha256"]
            or monitor["booster_sha256"] != held["booster_sha256"]
            or any(r["manifest_sha256"] != held["manifest_sha256"] for r in (comparison, monitor))):
        raise HTTPException(503, "Research reports refer to different model or split versions")

    return DashboardEvidence(
        model_id=model_id, cohort_id=cohort, historical_portfolio=historical_portfolio(held, model_id),
        holdout=held, validation_comparison=comparison["metrics"],
        score_psi=monitor["score"]["psi"], example_accounts=examples,
    )


# --- API Routes ---

@router.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse("/dashboard")


def _spa_index() -> FileResponse:
    if not DIST.is_dir():
        raise HTTPException(503, "Frontend build not available. Run `cd frontend && npm run build`")
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})


@router.get("/dashboard", include_in_schema=False)
def dashboard() -> FileResponse:
    return _spa_index()


@router.get("/dashboard/validation", include_in_schema=False)
def validation() -> FileResponse:
    return _spa_index()


@router.get("/dashboard/taiwan-cards", include_in_schema=False)
def taiwan_cards() -> FileResponse:
    return _spa_index()


@router.get("/dashboard/governance", include_in_schema=False)
def governance() -> FileResponse:
    return _spa_index()

@router.get("/dashboard/shield.png", include_in_schema=False)
def shield() -> FileResponse:
    return FileResponse("docs/assets/aegis-shield.png")

@router.get("/api/v1/governance/model-card")
def model_card() -> Response:
    return published("docs/model-card.md", "text/plain")

@router.get("/api/v1/governance/demographics")
def demographics() -> Response:
    return published("reports/uci350-demographics.json", "application/json")

@router.get("/api/v1/market/taiwan-cards")
def market_month(cohort_id: Optional[str] = None, month: Optional[str] = None) -> MarketMonth:
    raw_bytes = load_cohort_csv(cohort_id or cohort_view("market"))

    try:
        summary, months = report_with_months(raw_bytes, month)
    except UnknownMonth as error:
        raise HTTPException(404, "Observation month unavailable") from error
    except (ValueError, OSError, EOFError, csv.Error):
        raise HTTPException(503, "Market snapshot unavailable") from None

    selected = summary["selected_observation_month"]
    issues = summary["issues"]

    return MarketMonth(
        month=selected, months=months, institutions=summary["institutions"],
        excluded_this_month=sum(issue.get("period") == selected for issue in issues),
        unassigned_across_snapshot=sum("period" not in issue for issue in issues),
        csv_sha256=summary["csv_sha256"],
    )


@router.get("/favicon.svg", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse("docs/assets/aegis-shield.png")

