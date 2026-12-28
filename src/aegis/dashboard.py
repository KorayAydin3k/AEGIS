"""Read aggregate research evidence for the dashboard from versioned reports."""
import csv
import gzip
import hashlib
import json
from math import fsum
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel

from .portfolio import RiskBand
from .scenario_api import router as scenario_router
from .taiwan_cards import SNAPSHOT, UnknownMonth, report_with_months


WEB = Path(__file__).with_name("web")
router = APIRouter()
router.include_router(scenario_router)


@router.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse("/dashboard")


@router.get("/dashboard", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


@router.get("/dashboard/shield.png", include_in_schema=False)
def shield() -> FileResponse:
    return FileResponse("docs/assets/aegis-shield.png")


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
    historical_portfolio: HistoricalPortfolio
    holdout: dict
    validation_comparison: dict
    score_psi: float
    example_accounts: list[dict[str, int]]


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
    # The frozen review bands retain more precision than the headline metrics.
    expected = fsum(b.accounts * b.mean_default_probability for b in bands if b.accounts)
    return HistoricalPortfolio(
        model_id=model_id, horizon_months=1, cohort=report["cohort"], partition=report["partition"],
        accounts=accounts, events=report["events"], mean_default_probability=expected / accounts,
        expected_default_count=expected, flagged_accounts=review["reviewed"],
        flagged_share=review["review_fraction"], review_threshold=review["threshold"],
        bands=bands, review=ReviewOutcomes.model_validate(review),
    )


def read_evidence(model_id: str, holdout_sha: str, examples: list[dict]) -> DashboardEvidence:

    def report(name: str) -> bytes:
        return Path(f"reports/uci350-{name}.json").read_bytes()

    raw = report("holdout")
    if hashlib.sha256(raw).hexdigest() != holdout_sha:
        raise HTTPException(503, "Held-out evidence differs from the frozen report")
    held = json.loads(raw)
    comparison = json.loads(report("comparison"))
    monitor = json.loads(report("monitoring"))
    if (monitor["model_id"] != model_id or monitor["policy_sha256"] != held["policy_sha256"]
            or monitor["booster_sha256"] != held["booster_sha256"]
            or any(r["manifest_sha256"] != held["manifest_sha256"] for r in (comparison, monitor))):
        raise HTTPException(503, "Research reports refer to different model or split versions")
    return DashboardEvidence(
        model_id=model_id, historical_portfolio=historical_portfolio(held, model_id),
        holdout=held, validation_comparison=comparison["metrics"],
        score_psi=monitor["score"]["psi"], example_accounts=examples,
    )


@router.get("/dashboard/validation", include_in_schema=False)
def validation_view() -> FileResponse:
    return FileResponse(WEB / "validation.html", headers={"Cache-Control": "no-cache"})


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
    source_rows: int
    accepted_rows: int
    excluded_this_month: int
    unassigned_across_snapshot: int
    csv_sha256: str


@router.get("/dashboard/taiwan-cards", include_in_schema=False)
def market_view() -> FileResponse:
    return FileResponse(WEB / "market.html", headers={"Cache-Control": "no-cache"})


@router.get("/api/v1/market/taiwan-cards")
def market_month(month: str | None = None) -> MarketMonth:
    try:
        summary, months = report_with_months(gzip.decompress(SNAPSHOT.read_bytes()), month)
    except UnknownMonth as error:
        raise HTTPException(404, "Observation month unavailable") from error
    except (ValueError, OSError, EOFError, csv.Error) as error:
        raise HTTPException(503, "Market snapshot unavailable") from error
    selected = summary["selected_observation_month"]
    issues = summary["issues"]
    return MarketMonth(
        month=selected, months=months, institutions=summary["institutions"],
        source_rows=summary["source_rows"], accepted_rows=summary["accepted_rows"],
        excluded_this_month=sum(issue.get("period") == selected for issue in issues),
        unassigned_across_snapshot=sum("period" not in issue for issue in issues),
        csv_sha256=summary["csv_sha256"],
    )


@router.get("/dashboard/governance", include_in_schema=False)
def governance_view() -> FileResponse:
    return FileResponse(WEB / "governance.html", headers={"Cache-Control": "no-cache"})


@router.get("/api/v1/governance/model-card", include_in_schema=False)
def governance_card() -> FileResponse:
    path = Path("docs/model-card.md")
    if not path.is_file():
        raise HTTPException(503, "Published model card unavailable")
    return FileResponse(path, media_type="text/plain", headers={"Cache-Control": "no-cache"})


@router.get("/api/v1/governance/demographics", include_in_schema=False)
def demographic_audit() -> FileResponse:
    path = Path("reports/uci350-demographics.json")
    if not path.is_file():
        raise HTTPException(503, "Published demographic audit unavailable")
    return FileResponse(path, media_type="application/json", headers={"Cache-Control": "no-cache"})


@router.get("/api/v1/benchmarks/sba-2022")
def sba_2022_report() -> FileResponse:
    path = Path("reports/sba-holdout-2022.json")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="SBA report unavailable")
    return FileResponse(path, media_type="application/json", headers={"Cache-Control": "no-cache"})


@router.get("/dashboard/benchmarks", include_in_schema=False)
def benchmark_explorer() -> FileResponse:
    return FileResponse(WEB / "benchmarks.html", headers={"Cache-Control": "no-cache"})


@router.get("/api/v1/research/supporting-status")
def supporting_status() -> dict[str, bool]:
    from .supporting_evidence import status
    return status()


PUBLISHED_EVIDENCE = frozenset({
    "supporting-replays", "sba-intervention-2022",
    "recorded-auto-replays",
    "uci350-comparison.lineage",
    "uci350-capacity.lineage",
    "uci350-monitoring.lineage",
    "uci350-forest-study.lineage",
    "uci350-catboost-study.lineage",
    "sba7a-36m.lineage",
    "sba-challengers.lineage",

    "uci350-group-ablation",
    "uci350-subgroup-stability",
    "uci350-refit-stability",
    "uci350-threshold-stability",
    "sba-temporal-sensitivity",
    "sba-capacity-2022", "sba-snapshot-revisions", "sba-snapshot-queues",
    "sba-calibration-2023.lineage", "sba-holdout-2022.lineage", "south-german-credit.lineage", "uci350-holdout.lineage",
    "uci350-holdout", "uci350-monitoring", "uci350-audit", "uci350-capacity",
    "uci350-comparison", "uci350-catboost-study", "uci350-forest-study",
    "bridgecrest-2024-1-pilot", "auto-transfer", "auto-external", "auto-shift", "auto-monotone", "auto-holdout", "auto-exeter", "auto-recalibration", "auto-frozen", "auto-transport", "auto-sponsor", "auto-confirmation",
    "sba7a-36m", "sba-challengers", "sba-calibration-2023", "south-german-credit",
    "portfolio-auto",
    "portfolio-concentration",
})


@router.get("/api/v1/research/reports/{report_id}")
def research_report(report_id: str) -> FileResponse:
    if report_id not in PUBLISHED_EVIDENCE:
        raise HTTPException(status_code=404, detail="Unknown research report")
    path = Path("reports") / f"{report_id}.json"
    if not path.is_file():
        raise HTTPException(status_code=503, detail="Published report unavailable")
    return FileResponse(path, media_type="application/json", headers={"Cache-Control": "no-cache"})


@router.get("/api/v1/market/taiwan-cards/history")
def institution_history(kind: str, institution: str) -> dict:
    try:
        data, _ = report_with_months(gzip.decompress(SNAPSHOT.read_bytes()),
                                     institution_key=(kind, institution))
    except (ValueError, OSError, EOFError, csv.Error) as error:
        raise HTTPException(503, "Market snapshot unavailable") from error
    return {"observations": data["history"], "csv_sha256": data["csv_sha256"]}


@router.get("/dashboard/portfolio", include_in_schema=False)
def portfolio_view() -> FileResponse:
    return FileResponse(WEB / "portfolio.html", headers={"Cache-Control": "no-cache"})


@router.get("/dashboard/concentration", include_in_schema=False)
def concentration_view() -> FileResponse:
    return FileResponse(WEB / "concentration.html", headers={"Cache-Control": "no-cache"})


@router.get("/dashboard/scenarios", include_in_schema=False)
def scenario_view() -> FileResponse:
    return FileResponse(WEB / "scenarios.html", headers={"Cache-Control": "no-cache"})
