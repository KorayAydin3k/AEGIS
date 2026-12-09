"""Serve the frozen UCI 350 model and its held-out evaluation."""
import hashlib
import json
import os
from datetime import datetime
from uuid import UUID

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal, Optional

import numpy as np
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sklearn.pipeline import Pipeline

from . import ledger
from .dashboard import (
    WEB, DIST, DashboardEvidence, cohort_view, read_evidence,
    _spa_index, router as dashboard_router,
)
from .explain import explain_rows
from .holdout import HOLDOUT_SHA256, POLICY_SHA256, read_policy
from .portfolio import PortfolioSummary, summarize_portfolio
from .report import render_report
from .split import FEATURES
from .release_model import load_release_pipeline

MODEL_ID = "uci350-xgb-raw-v1"
# Whole TWD amounts must convert exactly to the model's input array.
MAX_AMOUNT = 2**53 - 1
Status = Annotated[int, Field(ge=-2, le=9)]
Statement = Annotated[int, Field(ge=-MAX_AMOUNT, le=MAX_AMOUNT)]
Payment = Annotated[int, Field(ge=0, le=MAX_AMOUNT)]
EXAMPLE = {
    "LIMIT_BAL": 100000, "PAY_0": 2, "PAY_2": 0, "PAY_3": 0, "PAY_4": -1, "PAY_5": 0, "PAY_6": 0,
    "BILL_AMT1": 25000, "BILL_AMT2": 23000, "BILL_AMT3": 21000,
    "BILL_AMT4": 19000, "BILL_AMT5": 17000, "BILL_AMT6": 15000,
    "PAY_AMT1": 1000, "PAY_AMT2": 2000, "PAY_AMT3": 2000,
    "PAY_AMT4": 1500, "PAY_AMT5": 1500, "PAY_AMT6": 1500,
}


class Account(BaseModel):
    """One existing card account, six monthly observations from latest to earliest, amounts in whole TWD."""

    model_config = ConfigDict(strict=True, extra="forbid", json_schema_extra={"examples": [EXAMPLE]})
    LIMIT_BAL: Annotated[int, Field(gt=0, le=MAX_AMOUNT)]
    PAY_0: Status
    PAY_2: Status
    PAY_3: Status
    PAY_4: Status
    PAY_5: Status
    PAY_6: Status
    BILL_AMT1: Statement
    BILL_AMT2: Statement
    BILL_AMT3: Statement
    BILL_AMT4: Statement
    BILL_AMT5: Statement
    BILL_AMT6: Statement
    PAY_AMT1: Payment
    PAY_AMT2: Payment
    PAY_AMT3: Payment
    PAY_AMT4: Payment
    PAY_AMT5: Payment
    PAY_AMT6: Payment

    def row(self) -> np.ndarray:
        return np.array([[getattr(self, field) for field in FEATURES]], dtype=float)


class PortfolioRequest(BaseModel):
    """One input row per account in the same observation month."""

    model_config = ConfigDict(extra="forbid", json_schema_extra={
        "examples": [{"accounts": [EXAMPLE, EXAMPLE | {"PAY_0": -1}]}],
    })
    accounts: Annotated[list[Account], Field(min_length=1, max_length=6000)]


class Prediction(BaseModel):
    model_id: str
    horizon_months: Literal[1] = 1
    default_probability: float
    review_threshold: float
    flagged_for_review: bool


class Contribution(BaseModel):
    feature: str
    log_odds: float


class Explanation(Prediction):
    base_log_odds: float
    model_log_odds: float
    contributions: list[Contribution]


class ModelInfo(BaseModel):
    model_id: str
    population: str
    target: str
    limitation: str


class TestMetrics(BaseModel):
    model_id: str
    partition: Literal["test"]
    cohort: str
    customers: int
    events: int
    roc_auc: float
    average_precision: float
    brier_score: float
    log_loss: float
    review_threshold: float
    reviewed: int
    captured: int


@dataclass(frozen=True)
class ServingModel:
    pipeline: Pipeline
    cutoffs: tuple[float, ...]
    metrics: TestMetrics

    @property
    def threshold(self) -> float:
        return self.cutoffs[-1]

    def assessment(self, probability: float) -> Prediction:
        return Prediction(model_id=MODEL_ID, default_probability=probability,
                          review_threshold=self.threshold, flagged_for_review=probability >= self.threshold)


def load_serving_model() -> ServingModel:
    policy = read_policy(Path("reports/uci350-operating-point.json").read_bytes())
    raw_report = Path("reports/uci350-holdout.json").read_bytes()
    if hashlib.sha256(raw_report).hexdigest() != HOLDOUT_SHA256:
        raise ValueError("Held-out evaluation differs from the published report")
    report = json.loads(raw_report)
    pipeline = load_release_pipeline()
    booster = hashlib.sha256(pipeline.named_steps["tree"].get_booster().save_raw()).hexdigest()
    if booster != policy["booster_sha256"] or report["booster_sha256"] != booster or report["policy_sha256"] != POLICY_SHA256:
        raise ValueError("Model, validation policy and held-out evaluation disagree")
    threshold = policy["cutoffs_low_to_high"][-1]
    metrics = TestMetrics(model_id=MODEL_ID, partition=report["partition"], cohort=report["cohort"],
                          customers=report["customers"], events=report["events"], **report["metrics"],
                          review_threshold=threshold, reviewed=report["review"]["reviewed"],
                          captured=report["review"]["true_positive"])
    return ServingModel(pipeline, tuple(policy["cutoffs_low_to_high"]), metrics)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.model = load_serving_model()
    yield


app = FastAPI(title="AEGIS Credit Risk Research API", version="1.0", lifespan=lifespan)


app.include_router(dashboard_router)
app.mount("/dashboard/assets", StaticFiles(directory=DIST / "assets"), name="dashboard-assets")


# SPA fallback: serve index.html for direct dashboard page navigation
@app.get("/dashboard", include_in_schema=False)
def spa_dashboard() -> FileResponse:
    return _spa_index()


@app.get("/dashboard/validation", include_in_schema=False)
def spa_validation() -> FileResponse:
    return _spa_index()


@app.get("/dashboard/taiwan-cards", include_in_schema=False)
def spa_taiwan_cards() -> FileResponse:
    return _spa_index()


@app.get("/dashboard/governance", include_in_schema=False)
def spa_governance() -> FileResponse:
    return _spa_index()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ready", "model_id": MODEL_ID}


@app.get("/api/v1/models")
def models() -> list[ModelInfo]:
    return [ModelInfo(model_id=MODEL_ID, population="Existing Taiwanese credit card accounts",
                      target="Recorded payment default in the next month",
                      limitation="Evaluated within the October 2005 cohort. Later periods require separate validation.")]


@app.get("/api/v1/models/{model_id}/metrics")
def metrics(model_id: str, request: Request) -> TestMetrics:
    if model_id != MODEL_ID:
        raise HTTPException(status_code=404, detail="Unknown model ID")
    return request.app.state.model.metrics


@app.post("/api/v1/risk/predict")
def predict(account: Account, request: Request) -> Prediction:
    model: ServingModel = request.app.state.model
    return model.assessment(float(model.pipeline.predict_proba(account.row())[0, 1]))


def account_explanation(account: Account, model: ServingModel) -> Explanation:
    base, grouped, margin, probability = explain_rows(model.pipeline, account.row())
    ranked = np.argsort(-np.abs(grouped[0]), kind="stable")
    contributions = [Contribution(feature=FEATURES[j], log_odds=float(grouped[0, j])) for j in ranked]
    return Explanation(**model.assessment(float(probability[0])).model_dump(),
                       base_log_odds=float(base[0]), model_log_odds=float(margin[0]), contributions=contributions)


@app.post("/api/v1/risk/explain")
def explain(account: Account, request: Request) -> Explanation:
    return account_explanation(account, request.app.state.model)


@app.post("/api/v1/risk/report", response_class=HTMLResponse, summary="Download account risk assessment")
def report(account: Account, request: Request) -> HTMLResponse:
    model: ServingModel = request.app.state.model
    html = render_report(account, account_explanation(account, model), model.metrics)
    return HTMLResponse(html, headers={
        "Content-Disposition": 'attachment; filename="AEGIS-account-risk.html"',
        "Cache-Control": "no-store",
    })


@app.post("/api/v1/portfolio/summary")
def portfolio_summary(portfolio: PortfolioRequest, request: Request) -> PortfolioSummary:
    """Score a submitted batch and summarize it using the frozen validation risk bands."""
    model: ServingModel = request.app.state.model
    rows = np.concatenate([account.row() for account in portfolio.accounts])
    scores = model.pipeline.predict_proba(rows)[:, 1]
    return summarize_portfolio(scores, model.cutoffs, MODEL_ID)


@app.get("/api/v1/dashboard/evidence")
def dashboard_evidence(cohort_id: Optional[str] = None) -> DashboardEvidence:
    return read_evidence(MODEL_ID, HOLDOUT_SHA256, [EXAMPLE, EXAMPLE | {"PAY_0": -1}], cohort_id)


@app.get("/api/v1/dashboard/validation")
def validation_evidence() -> dict:
    """Historical validation diagnostics for the published XGBoost policy."""
    report = json.loads(Path("reports/uci350-segments.json").read_text())
    policy = read_policy(Path("reports/uci350-operating-point.json").read_bytes())
    if (report["partition"] != "validation" or report["policy_sha256"] != POLICY_SHA256
            or any(report[key] != policy[key] for key in ("booster_sha256", "manifest_sha256"))):
        raise HTTPException(503, "Segment evidence differs from the frozen policy")
    return report


class RecordingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prediction_id: UUID
    score_month: Annotated[str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]
    account: Account
    cohort_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = None


class RecordedPrediction(Prediction):
    prediction_id: str
    score_month: str
    cohort_id: str
    scored_at: datetime


@app.post("/api/v1/risk/predict-recorded")
def predict_recorded(payload: RecordingRequest, request: Request) -> RecordedPrediction:
    if not os.environ.get("AEGIS_LEDGER_DSN"):
        raise HTTPException(503, "Prediction ledger is not configured")
    try:
        import psycopg
    except ImportError:
        raise HTTPException(503, "Install the ledger extra") from None
    assessment = predict(payload.account, request)
    digest = hashlib.sha256(payload.account.model_dump_json().encode()).hexdigest()
    cohort = payload.cohort_id or cohort_view("evidence")
    try:
        return RecordedPrediction(**ledger.record(payload.prediction_id, payload.score_month, digest, assessment, cohort))
    except ledger.ConflictingPrediction as exc:
        raise HTTPException(409, str(exc)) from exc
    except psycopg.Error:
        raise HTTPException(503, "Prediction ledger unavailable") from None
