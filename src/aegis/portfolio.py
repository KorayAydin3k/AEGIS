"""Aggregate frozen one-month account probabilities at equal account weight."""
from typing import Literal

import numpy as np
from pydantic import BaseModel

from .operating_point import assign_bands


class RiskBand(BaseModel):
    band_low_to_high: int
    accounts: int
    share: float
    mean_default_probability: float | None


class PortfolioSummary(BaseModel):
    model_id: str
    horizon_months: Literal[1] = 1
    accounts: int
    mean_default_probability: float
    expected_default_count: float
    review_threshold: float
    flagged_accounts: int
    flagged_share: float
    cutoffs_low_to_high: tuple[float, ...]
    bands: list[RiskBand]


def summarize_portfolio(scores: np.ndarray, cutoffs: tuple[float, ...], model_id: str) -> PortfolioSummary:
    scores = np.asarray(scores, dtype=float)
    indices = assign_bands(scores, np.asarray(cutoffs))
    counts = np.bincount(indices, minlength=10)
    totals = np.bincount(indices, weights=scores, minlength=10)
    bands = [RiskBand(band_low_to_high=i+1, accounts=int(n), share=float(n / len(scores)),
                      mean_default_probability=float(totals[i] / n) if n else None)
             for i, n in enumerate(counts)]
    return PortfolioSummary(model_id=model_id, accounts=len(scores), mean_default_probability=float(scores.mean()),
                            expected_default_count=float(scores.sum()), review_threshold=cutoffs[-1],
                            flagged_accounts=bands[-1].accounts, flagged_share=bands[-1].share,
                            cutoffs_low_to_high=cutoffs, bands=bands)
