"""Load and merge run datasets for static report generation."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "scripts"))

from config import RUNS_DIR, SHOES_DIR
from web.formatting import trim_gps_polyline


def load_shoe_summary() -> dict[str, Any]:
    """Load data/shoes/summary.json if present."""
    path = SHOES_DIR / "summary.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_shoe_assignments() -> dict[str, str]:
    """Load data/shoes/assignments.json if present."""
    path = SHOES_DIR / "assignments.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def decode_polyline(encoded: str) -> list[tuple[float, float]]:
    """Decode a Google Encoded Polyline string into (lat, lng) tuples."""
    points: list[tuple[float, float]] = []
    idx, lat, lng, length = 0, 0, 0, len(encoded)
    while idx < length:
        for is_lng in (False, True):
            shift, result = 0, 0
            while idx < length:
                b = ord(encoded[idx]) - 63
                idx += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            delta = ~(result >> 1) if (result & 1) else (result >> 1)
            if is_lng:
                lng += delta
            else:
                lat += delta
        points.append((lat / 1e5, lng / 1e5))
    return points


def _extract_trimmed_route(activity: dict[str, Any]) -> list[list[float]]:
    raw_pts: list[tuple[float, float]] = []
    track = activity.get("gps_track")
    if isinstance(track, list) and len(track) >= 2:
        raw_pts = [(float(p[0]), float(p[1])) for p in track if isinstance(p, (list, tuple)) and len(p) >= 2]
    else:
        poly = (activity.get("map") or {}).get("summary_polyline")
        if isinstance(poly, str) and poly:
            raw_pts = decode_polyline(poly)
    if len(raw_pts) < 2:
        return []
    trimmed = trim_gps_polyline(raw_pts, trim_start_m=200.0, trim_end_m=200.0)
    return [[round(lat, 5), round(lng, 5)] for lat, lng in trimmed]


def load_merged_runs() -> list[dict[str, Any]]:
    metrics_path = RUNS_DIR / "run_metrics.json"
    activities_path = RUNS_DIR / "activities.json"
    weather_path = RUNS_DIR / "runs_weather_normalized.json"

    if not metrics_path.exists():
        raise FileNotFoundError(f"Missing {metrics_path}; run scripts/compute_run_metrics.py first.")

    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    activities_by_id: dict[str, dict[str, Any]] = {}
    if activities_path.exists():
        for a in json.loads(activities_path.read_text(encoding="utf-8")):
            activities_by_id[str(a.get("id"))] = a

    weather_by_id: dict[str, dict[str, Any]] = {}
    if weather_path.exists():
        for w in json.loads(weather_path.read_text(encoding="utf-8")):
            weather_by_id[str(w.get("id"))] = w

    shoe_assignments = load_shoe_assignments()
    shoe_summary = load_shoe_summary()
    shoe_by_id: dict[str, dict[str, Any]] = {
        str(s.get("id")): s
        for s in shoe_summary.get("shoes", [])
        if s.get("id")
    }

    merged: list[dict[str, Any]] = []
    for m in metrics:
        rid = str(m.get("id"))
        a = activities_by_id.get(rid, {})
        w = weather_by_id.get(rid, {})
        combined = {
            **a,
            **w,
            **m,  # run_metrics takes precedence for computed fields
        }
        sid = shoe_assignments.get(rid)
        if sid:
            s_info = shoe_by_id.get(sid, {})
            combined["shoe_id"] = sid
            combined["shoe_name"] = str(
                s_info.get("name") or f"{s_info.get('brand', '')} {s_info.get('model', '')}".strip() or sid
            )
            if s_info.get("total_miles") is not None:
                combined["shoe_total_miles"] = float(s_info["total_miles"])
        combined["route_points"] = _extract_trimmed_route(a)
        # Strip raw GPS coordinates so they never leak into static HTML
        combined.pop("start_latlng", None)
        combined.pop("end_latlng", None)
        combined.pop("gps_track", None)
        combined.pop("map", None)
        merged.append(combined)

    return merged
