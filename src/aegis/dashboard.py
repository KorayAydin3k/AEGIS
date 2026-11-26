"""Read aggregate research evidence for the dashboard from versioned reports."""
import hashlib
import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, RedirectResponse


WEB = Path(__file__).with_name("web")
router = APIRouter()


@router.get("/", include_in_schema=False)
def home() -> RedirectResponse:
    return RedirectResponse("/dashboard")


@router.get("/dashboard", include_in_schema=False)
def dashboard() -> FileResponse:
    return FileResponse(WEB / "index.html")


@router.get("/dashboard/shield.png", include_in_schema=False)
def shield() -> FileResponse:
    return FileResponse("docs/assets/aegis-shield.png")


def read_evidence(model_id: str, holdout_sha: str, examples: list[dict]) -> dict:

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
    return {"holdout": held, "validation_comparison": comparison["metrics"],
            "score_psi": monitor["score"]["psi"], "model_id": model_id,
            "example_accounts": examples}


@router.get("/dashboard/validation", include_in_schema=False)
def validation_view() -> FileResponse:
    return FileResponse(WEB / "validation.html")
