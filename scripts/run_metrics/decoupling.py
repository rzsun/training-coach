"""Aerobic Decoupling (Pa:HR / cardiac drift) calculator.

Computes:
- `aerobic_decoupling_pct`: Percentage drop in aerobic efficiency (speed / HR)
  from the first half to the second half of a run:
      ((EF_first - EF_second) / EF_first) * 100
  Positive values indicate cardiac drift (more HR per unit pace in the 2nd half).
- `aerobic_decoupling_status`:
  - `"coupled"` (<= 5.0%)
  - `"moderate_drift"` (5.0% < pct <= 10.0%)
  - `"high_drift"` (> 10.0%)
  - `"none"` when `half_splits` is unavailable.
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from . import MetricContext

MIN_SPLIT_DURATION_S = 300.0  # Require at least 5 min per half


def summarize_half_splits(
    samples: list[tuple[float, float, float]],
    warmup_s: float = 600.0,
    min_total_for_warmup_s: float = 1800.0,
) -> dict[str, Any] | None:
    """Summarize `(elapsed_s, speed_mps, hr_bpm)` moving samples into first/second halves.

    Skips `warmup_s` (default 10 min) when total moving span is at least
    `min_total_for_warmup_s` (default 30 min); otherwise splits the full run
    if total moving span is at least `2 * MIN_SPLIT_DURATION_S` (10 min).
    """
    valid = [(t, s, h) for t, s, h in samples if s > 0.5 and h > 0]
    if len(valid) < 20:
        return None

    t0 = valid[0][0]
    t_end = valid[-1][0]
    total_span = t_end - t0
    if total_span < 2 * MIN_SPLIT_DURATION_S:
        return None

    skip = warmup_s if total_span >= min_total_for_warmup_s else 0.0
    post_warmup = [(t, s, h) for t, s, h in valid if (t - t0) >= skip]
    if len(post_warmup) < 20:
        return None

    mid_t = (post_warmup[0][0] + post_warmup[-1][0]) / 2.0
    first = [x for x in post_warmup if x[0] < mid_t]
    second = [x for x in post_warmup if x[0] >= mid_t]
    if not first or not second:
        return None

    d1 = first[-1][0] - first[0][0]
    d2 = second[-1][0] - second[0][0]
    if d1 < MIN_SPLIT_DURATION_S or d2 < MIN_SPLIT_DURATION_S:
        return None

    return {
        "warmup_skipped_s": int(skip),
        "first_half": {
            "duration_s": int(round(d1)),
            "avg_speed_mps": round(sum(x[1] for x in first) / len(first), 3),
            "avg_hr": round(sum(x[2] for x in first) / len(first), 1),
        },
        "second_half": {
            "duration_s": int(round(d2)),
            "avg_speed_mps": round(sum(x[1] for x in second) / len(second), 3),
            "avg_hr": round(sum(x[2] for x in second) / len(second), 1),
        },
    }


def compute_aerobic_decoupling(
    activity: dict[str, Any], ctx: "MetricContext"
) -> dict[str, Any]:
    """Compute Pa:HR aerobic decoupling percentage from `half_splits`."""
    splits = activity.get("half_splits")
    if not isinstance(splits, dict):
        return {
            "aerobic_decoupling_pct": None,
            "aerobic_decoupling_status": "none",
        }

    h1 = splits.get("first_half") or {}
    h2 = splits.get("second_half") or {}
    s1, hr1 = h1.get("avg_speed_mps"), h1.get("avg_hr")
    s2, hr2 = h2.get("avg_speed_mps"), h2.get("avg_hr")

    if not (s1 and hr1 and s2 and hr2) or float(s1) <= 0 or float(hr1) <= 0 or float(hr2) <= 0:
        return {
            "aerobic_decoupling_pct": None,
            "aerobic_decoupling_status": "none",
        }

    ef1 = (float(s1) * 60.0) / float(hr1)
    ef2 = (float(s2) * 60.0) / float(hr2)
    if ef1 <= 0:
        return {
            "aerobic_decoupling_pct": None,
            "aerobic_decoupling_status": "none",
        }

    pct = round(((ef1 - ef2) / ef1) * 100.0, 2)
    if pct <= 5.0:
        status = "coupled"
    elif pct <= 10.0:
        status = "moderate_drift"
    else:
        status = "high_drift"

    return {
        "aerobic_decoupling_pct": pct,
        "aerobic_decoupling_status": status,
    }
