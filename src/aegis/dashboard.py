"""Read aggregate research evidence for the dashboard from versioned reports."""
import hashlib
import json
from math import fsum
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel

from .portfolio import RiskBand


WEB = Path(__file__).with_name("web")
router = APIRouter()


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
