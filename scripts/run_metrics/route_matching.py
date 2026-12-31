"""Same-route matching and pace/efficiency trend comparison.

Matches each run against recent prior runs along the same route using:
- Start GPS proximity (Haversine distance <= 300 m)
- Distance similarity (within +/- 10%)
- Elevation gain similarity (within +/- 40% or +/- 25 m)

Compares the run's pace and aerobic efficiency against the recent baseline
(up to 5 prior matching runs within 180 days) and outputs:
- `route_match_count`: number of prior matching runs in the baseline
- `route_baseline_pace_min_per_mi`: mean pace of matched prior runs
- `route_pace_delta_sec_per_mi`: (current - baseline) in sec/mi (negative = faster)
- `route_baseline_ae`: mean aerobic efficiency of matched prior runs
- `route_ae_delta_pct`: % change in aerobic efficiency vs baseline
- `route_trend`: `"faster"`, `"slower"`, `"steady"`, or `"none"`
"""

from datetime import datetime
import math
from typing import Any

EARTH_RADIUS_M = 6_371_000.0
DEFAULT_MAX_START_DIST_M = 300.0
DEFAULT_DIST_TOLERANCE = 0.10
DEFAULT_LOOKBACK_DAYS = 180
DEFAULT_MAX_MATCHES = 5
TREND_THRESHOLD_SEC_PER_MI = 5.0


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Return great-circle distance in meters between two (lat, lng) points."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def _parse_date(date_str: str | None) -> datetime | None:
    if not date_str:
        return None
    try:
        return datetime.strptime(date_str[:10], "%Y-%m-%d")
    except ValueError:
        return None


def is_same_route(
    a: dict[str, Any],
    b: dict[str, Any],
    max_start_dist_m: float = DEFAULT_MAX_START_DIST_M,
    dist_tolerance: float = DEFAULT_DIST_TOLERANCE,
) -> bool:
    """Return True if two runs start in the same area with matching distance & elevation."""
    gps_a = a.get("start_latlng")
    gps_b = b.get("start_latlng")
    if not (isinstance(gps_a, list) and len(gps_a) == 2 and isinstance(gps_b, list) and len(gps_b) == 2):
        return False

    if haversine_m(float(gps_a[0]), float(gps_a[1]), float(gps_b[0]), float(gps_b[1])) > max_start_dist_m:
        return False

    dist_a = float(a.get("distance") or 0.0)
    dist_b = float(b.get("distance") or 0.0)
    if dist_a <= 0 or dist_b <= 0:
        return False
    if abs(dist_a - dist_b) / max(dist_a, dist_b) > dist_tolerance:
        return False

    elev_a = float(a.get("total_elevation_gain") or 0.0)
    elev_b = float(b.get("total_elevation_gain") or 0.0)
    if elev_a > 0 and elev_b > 0:
        diff = abs(elev_a - elev_b)
        if diff > 25.0 and diff / max(elev_a, elev_b) > 0.40:
            return False

    return True


def enrich_route_comparisons(
    rows: list[dict[str, Any]],
    activities_by_id: dict[Any, dict[str, Any]],
    lookback_days: int = DEFAULT_LOOKBACK_DAYS,
    max_matches: int = DEFAULT_MAX_MATCHES,
) -> None:
    """In-place annotate each row in `rows` (newest-first) with same-route trend stats."""
    parsed_dates = [_parse_date(r.get("date")) for r in rows]

    for i, row in enumerate(rows):
        act_i = activities_by_id.get(row.get("id"))
        dt_i = parsed_dates[i]
        pace_i = row.get("pace_min_per_mi")

        if act_i is None or dt_i is None or pace_i is None:
            row.update(
                {
                    "route_match_count": 0,
                    "route_baseline_pace_min_per_mi": None,
                    "route_pace_delta_sec_per_mi": None,
                    "route_baseline_ae": None,
                    "route_ae_delta_pct": None,
                    "route_trend": "none",
                    "route_matches": [],
                }
            )
            continue

        matches: list[dict[str, Any]] = []
        # rows is newest-first, so prior runs are at indices j > i
        for j in range(i + 1, len(rows)):
            dt_j = parsed_dates[j]
            if dt_j is None:
                continue
            age_days = (dt_i - dt_j).days
            if age_days < 0:
                continue
            if age_days > lookback_days:
                break
            if rows[j].get("pace_min_per_mi") is None:
                continue
            act_j = activities_by_id.get(rows[j].get("id"))
            if act_j is not None and is_same_route(act_i, act_j):
                matches.append(rows[j])
                if len(matches) >= max_matches:
                    break

        if not matches:
            row.update(
                {
                    "route_match_count": 0,
                    "route_baseline_pace_min_per_mi": None,
                    "route_pace_delta_sec_per_mi": None,
                    "route_baseline_ae": None,
                    "route_ae_delta_pct": None,
                    "route_trend": "none",
                    "route_matches": [],
                }
            )
            continue

        base_pace = sum(float(m["pace_min_per_mi"]) for m in matches) / len(matches)
        pace_delta_sec = round((float(pace_i) - base_pace) * 60.0, 1)

        if pace_delta_sec <= -TREND_THRESHOLD_SEC_PER_MI:
            trend = "faster"
        elif pace_delta_sec >= TREND_THRESHOLD_SEC_PER_MI:
            trend = "slower"
        else:
            trend = "steady"

        ae_i = row.get("aerobic_efficiency")
        match_aes = [float(m["aerobic_efficiency"]) for m in matches if m.get("aerobic_efficiency") is not None]
        base_ae: float | None = None
        ae_delta_pct: float | None = None
        if ae_i is not None and match_aes:
            base_ae = round(sum(match_aes) / len(match_aes), 3)
            if base_ae > 0:
                ae_delta_pct = round(((float(ae_i) - base_ae) / base_ae) * 100.0, 1)

        row.update(
            {
                "route_match_count": len(matches),
                "route_baseline_pace_min_per_mi": round(base_pace, 2),
                "route_pace_delta_sec_per_mi": pace_delta_sec,
                "route_baseline_ae": base_ae,
                "route_ae_delta_pct": ae_delta_pct,
                "route_trend": trend,
                "route_matches": [
                    {
                        "id": m.get("id"),
                        "date": m.get("date"),
                        "name": m.get("name"),
                        "pace_min_per_mi": m.get("pace_min_per_mi"),
                        "average_heartrate": m.get("average_heartrate"),
                        "aerobic_efficiency": m.get("aerobic_efficiency"),
                    }
                    for m in matches
                ],
            }
        )
