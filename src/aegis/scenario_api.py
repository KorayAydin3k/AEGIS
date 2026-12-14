"""Dashboard access to the existing one-month scenario engine."""
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .loss_scenario import Scenario, calculate, compare
from .intervention import CAPACITY_SHA, build as evaluate_intervention
from .review_cost import ReviewCost, evaluate_queues

router = APIRouter(prefix="/api/v1/scenarios")


class ScenarioRequest(BaseModel):
    """Preserve decimal literals as text until the engine parses the submitted files."""

    model_config = ConfigDict(extra="forbid")
    base_json: str
    stress_json: str | None = None


def parse_scenario(text: str, label: str) -> Scenario:
    try:
        return Scenario.model_validate(json.loads(text, parse_float=Decimal))
    except ValidationError as error:
        issue = error.errors(include_input=False)[0]
        field = ".".join(map(str, issue["loc"])) or "scenario"
        raise HTTPException(422, f"{label} · {field} · {issue['msg']}") from error
    except (ValueError, InvalidOperation, RecursionError) as error:
        raise HTTPException(422, f"{label} · Check the scenario JSON.") from error


@router.get("/examples/{kind}")
def example(kind: Literal["base", "stress"]) -> FileResponse:
    path = Path("examples/loss-scenario.json" if kind == "base" else "examples/loss-stress.json")
    if not path.is_file():
        raise HTTPException(503, "Example unavailable")
    return FileResponse(path, media_type="application/json")


@router.post("/evaluate")
def evaluate(payload: ScenarioRequest) -> dict:
    base = parse_scenario(payload.base_json, "Base")
    if payload.stress_json is None:
        return calculate(base)
    stress = parse_scenario(payload.stress_json, "Stress")
    try:
        return compare(base, stress)
    except ValueError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/sba-2022-review")
def sba_review(payload: ReviewCost) -> dict:
    """Compare hypothetical benefits against review costs at fixed annual budgets."""
    try:
        return evaluate_queues(payload)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise HTTPException(503, "Matching SBA capacity evidence unavailable. Refresh and retry.") from error


class InterventionRequest(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    capacity_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    cost_cents: int = Field(ge=0, le=10**10)
    avoided_cents: int = Field(ge=0, le=10**10)
    success_bps: int = Field(ge=0, le=10000)


@router.post("/sba-2022-intervention")
def intervention(payload: InterventionRequest) -> dict:
    """Hypothetical cumulative and marginal economics for the published annual queues."""
    if payload.capacity_sha256 != CAPACITY_SHA:
        raise HTTPException(409, "Capacity evidence changed. Reload the study.")
    try:
        return evaluate_intervention(payload.cost_cents, payload.avoided_cents, payload.success_bps)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise HTTPException(503, "Matching SBA evidence unavailable.") from error
