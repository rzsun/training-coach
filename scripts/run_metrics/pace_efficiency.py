"""Pace, Grade-Adjusted Pace (GAP), and Efficiency calculator.

Computes:
- `pace_min_per_mi`, `pace_min_per_km`: Raw moving pace.
- `grade_pct`: Average elevation gain per unit distance (%).
- `gap_min_per_mi`, `gap_min_per_km`: Grade-Adjusted Pace using Minetti's
  metabolic cost-of-running polynomial. Uses per-record `.fit` grade stream
  (`gap_speed_mps`) when present, otherwise a loop-grade estimate from
  `total_elevation_gain` and `distance`.
- `gap_method`: `"fit_grade_stream"`, `"summary_elev_estimate"`, or `"none"`.
- `aerobic_efficiency`: Speed (m/min) divided by average HR (bpm).
- `watts_per_bpm`: Average running power (W) divided by average HR (bpm).
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from . import MetricContext

METERS_PER_MILE = 1609.344
METERS_PER_KM = 1000.0
MINETTI_FLAT_COST = 3.6  # J / (kg * m) at 0% grade


def minetti_cost_ratio(grade: float) -> float:
    """Return metabolic cost of running at `grade` (rise/run) relative to flat.

    Uses Minetti et al. (2002) polynomial, clamped to [-0.45, 0.45] grade.
    """
    g = max(-0.45, min(0.45, float(grade)))
    cost = (
        155.4 * (g**5)
        - 30.4 * (g**4)
        - 43.3 * (g**3)
        + 46.3 * (g**2)
        + 19.5 * g
        + MINETTI_FLAT_COST
    )
    return max(0.5, cost / MINETTI_FLAT_COST)


def _speed_to_pace_min(speed_mps: float, unit_meters: float) -> float:
    return round((unit_meters / speed_mps) / 60.0, 2)


def compute_pace_efficiency(activity: dict[str, Any], ctx: "MetricContext") -> dict[str, Any]:
    """Compute pace, GAP, and aerobic/power efficiency for a single run."""
    dist_m = float(activity.get("distance") or 0.0)
    moving_s = float(activity.get("moving_time") or 0.0)
    elev_m = float(activity.get("total_elevation_gain") or 0.0)

    avg_speed = activity.get("average_speed")
    if avg_speed is not None and float(avg_speed) > 0:
        speed_mps = float(avg_speed)
    elif dist_m > 0 and moving_s > 0:
        speed_mps = dist_m / moving_s
    else:
        speed_mps = None

    pace_mi: float | None = None
    pace_km: float | None = None
    grade_pct: float | None = None
    gap_mi: float | None = None
    gap_km: float | None = None
    gap_method = "none"

    if speed_mps is not None and speed_mps > 0:
        pace_mi = _speed_to_pace_min(speed_mps, METERS_PER_MILE)
        pace_km = _speed_to_pace_min(speed_mps, METERS_PER_KM)

        if dist_m > 0:
            grade_pct = round((elev_m / dist_m) * 100.0, 2)

        fit_gap_speed = activity.get("gap_speed_mps")
        if fit_gap_speed is not None and float(fit_gap_speed) > 0:
            gap_speed = float(fit_gap_speed)
            gap_mi = _speed_to_pace_min(gap_speed, METERS_PER_MILE)
            gap_km = _speed_to_pace_min(gap_speed, METERS_PER_KM)
            gap_method = "fit_grade_stream"
        elif dist_m > 0 and elev_m >= 0:
            # Loop-grade approximation: half distance uphill at +g, half downhill at -g
            g_up = (elev_m / (dist_m / 2.0)) if elev_m > 0 else 0.0
            cost_factor = 0.5 * (minetti_cost_ratio(g_up) + minetti_cost_ratio(-g_up))
            gap_speed = speed_mps * cost_factor
            gap_mi = _speed_to_pace_min(gap_speed, METERS_PER_MILE)
            gap_km = _speed_to_pace_min(gap_speed, METERS_PER_KM)
            gap_method = "summary_elev_estimate"

    avg_hr = activity.get("average_heartrate")
    aerobic_eff: float | None = None
    if speed_mps is not None and speed_mps > 0 and avg_hr is not None and float(avg_hr) > 0:
        aerobic_eff = round((speed_mps * 60.0) / float(avg_hr), 3)

    avg_watts = activity.get("average_watts")
    watts_per_bpm: float | None = None
    if avg_watts is not None and float(avg_watts) > 0 and avg_hr is not None and float(avg_hr) > 0:
        watts_per_bpm = round(float(avg_watts) / float(avg_hr), 2)

    return {
        "pace_min_per_mi": pace_mi,
        "pace_min_per_km": pace_km,
        "grade_pct": grade_pct,
        "gap_min_per_mi": gap_mi,
        "gap_min_per_km": gap_km,
        "gap_method": gap_method,
        "aerobic_efficiency": aerobic_eff,
        "watts_per_bpm": watts_per_bpm,
    }
