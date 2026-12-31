"""Relative Effort & Banister TRIMP calculator.

Computes:
- `relative_effort`: Cardiovascular training load score.
  - When per-zone seconds (`hr_zone_seconds`, e.g. from `.fit` imports) are
    present, uses exponential HR-zone weighting.
  - Otherwise falls back to a smooth HR-reserve exponential calibrated to the
    same scale using `average_heartrate` and `moving_time`.
- `trimp`: Banister TRIMP (male exponential: `mins * HRR * 0.64 * exp(1.92 * HRR)`).
- `relative_effort_method`: `"fit_hr_zones"`, `"summary_hr_estimate"`, or `"none"`.
"""

import math
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from . import MetricContext

# Relative Effort points per minute in each HR zone (Z1..Z5).
ZONE_WEIGHTS_PER_MIN: dict[str, float] = {
    "z1": 0.25,
    "z2": 0.85,
    "z3": 1.75,
    "z4": 2.90,
    "z5": 4.20,
}


def hr_to_zone(hr: float, zones: dict[str, float]) -> str:
    """Map a heart rate (bpm) to its zone key ('z1'..'z5')."""
    if hr < zones["z1_max"]:
        return "z1"
    if hr < zones["z2_max"]:
        return "z2"
    if hr < zones["z3_max"]:
        return "z3"
    if hr < zones["z4_max"]:
        return "z4"
    return "z5"


def bucket_hr_samples(
    hr_samples: list[int | float],
    zones: dict[str, float],
    moving_time_s: float | None = None,
) -> dict[str, float]:
    """Bucket HR samples into seconds spent in each zone ('z1'..'z5').

    Scales sample counts to `moving_time_s` when provided so irregular sampling
    intervals (e.g. Apple Watch smart recording) still sum to moving time.
    """
    counts = {z: 0 for z in ZONE_WEIGHTS_PER_MIN}
    valid = [h for h in hr_samples if h and h > 0]
    if not valid:
        return {z: 0.0 for z in ZONE_WEIGHTS_PER_MIN}
    for h in valid:
        counts[hr_to_zone(h, zones)] += 1
    total_s = float(moving_time_s) if moving_time_s and moving_time_s > 0 else float(len(valid))
    scale = total_s / len(valid)
    return {z: round(c * scale, 1) for z, c in counts.items()}


def compute_relative_effort(activity: dict[str, Any], ctx: "MetricContext") -> dict[str, Any]:
    """Compute Relative Effort and Banister TRIMP for a single run activity."""
    moving_s = float(activity.get("moving_time") or 0)
    mins = moving_s / 60.0
    avg_hr = activity.get("average_heartrate")
    zone_secs = activity.get("hr_zone_seconds")

    # 1. Banister TRIMP (requires avg HR and duration)
    trimp: float | None = None
    hrr: float | None = None
    if avg_hr is not None and mins > 0 and ctx.hr_max_bpm > ctx.hr_rest_bpm:
        hrr = max(0.0, min(1.0, (float(avg_hr) - ctx.hr_rest_bpm) / (ctx.hr_max_bpm - ctx.hr_rest_bpm)))
        trimp = round(mins * hrr * 0.64 * math.exp(1.92 * hrr), 1)

    # 2. Relative Effort (prefer exact HR-zone time from .fit, else summary HR estimate)
    rel_effort: float | None = None
    method = "none"

    if isinstance(zone_secs, dict) and sum(float(v) for v in zone_secs.values()) > 0:
        score = sum(
            (float(zone_secs.get(z, 0.0)) / 60.0) * w
            for z, w in ZONE_WEIGHTS_PER_MIN.items()
        )
        rel_effort = round(score, 1)
        method = "fit_hr_zones"
    elif hrr is not None and mins > 0:
        # Smooth exponential on HRR matching the HR-zone weighting curve
        score = mins * 0.075 * math.exp(4.35 * hrr)
        rel_effort = round(score, 1)
        method = "summary_hr_estimate"

    return {
        "relative_effort": rel_effort,
        "relative_effort_method": method,
        "trimp": trimp,
    }
