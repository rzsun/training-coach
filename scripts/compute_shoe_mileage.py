#!/usr/bin/env python3
"""Compute per-shoe mileage and auto-assign unassigned runs to the default shoe.

Reads:
  - data/shoes/shoes.json
  - data/shoes/assignments.json (created if missing)
  - data/runs/activities.json

Writes:
  - data/shoes/assignments.json (when unassigned runs are auto-assigned)
  - data/shoes/summary.json

Zero external dependencies.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import RUNS_DIR, SHOES_DIR

M_TO_MI = 1609.344

SHOES_PATH = SHOES_DIR / "shoes.json"
ASSIGNMENTS_PATH = SHOES_DIR / "assignments.json"
SUMMARY_PATH = SHOES_DIR / "summary.json"
ACTIVITIES_PATH = RUNS_DIR / "activities.json"


def _load_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def compute_shoe_summary(
    shoes_path: Path = SHOES_PATH,
    assignments_path: Path = ASSIGNMENTS_PATH,
    activities_path: Path = ACTIVITIES_PATH,
    summary_path: Path = SUMMARY_PATH,
) -> dict[str, Any]:
    """Auto-assign unassigned runs to the default shoe and write summary.json."""
    shoes: list[dict[str, Any]] = _load_json(shoes_path, [])
    assignments: dict[str, str] = _load_json(assignments_path, {})
    activities: list[dict[str, Any]] = _load_json(activities_path, [])

    runs = [
        a for a in activities
        if a.get("type") == "Run" or a.get("sport_type") == "Run"
    ]

    # Identify current default shoe (prefer active default)
    default_shoe = next(
        (s for s in shoes if s.get("is_default") and s.get("status", "active") == "active"),
        None,
    )
    if default_shoe is None:
        default_shoe = next((s for s in shoes if s.get("is_default")), None)
    default_shoe_id = str(default_shoe["id"]) if default_shoe else None

    # Auto-assign any unassigned runs to the current default shoe
    assigned_new = 0
    if default_shoe_id:
        for r in runs:
            rid = str(r.get("id"))
            if rid and rid not in assignments:
                assignments[rid] = default_shoe_id
                assigned_new += 1

    if assigned_new > 0:
        assignments_path.parent.mkdir(parents=True, exist_ok=True)
        assignments_path.write_text(
            json.dumps(assignments, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

    # Aggregate miles & run counts per shoe
    miles_by_shoe: dict[str, float] = {}
    count_by_shoe: dict[str, int] = {}
    last_used_by_shoe: dict[str, str] = {}

    for r in runs:
        rid = str(r.get("id"))
        sid = assignments.get(rid)
        if not sid:
            continue
        dist_mi = float(r.get("distance") or 0.0) / M_TO_MI
        miles_by_shoe[sid] = miles_by_shoe.get(sid, 0.0) + dist_mi
        count_by_shoe[sid] = count_by_shoe.get(sid, 0) + 1
        rdate = str(r.get("start_date_local") or r.get("start_date") or "")[:10]
        if rdate and (sid not in last_used_by_shoe or rdate > last_used_by_shoe[sid]):
            last_used_by_shoe[sid] = rdate

    shoe_rows: list[dict[str, Any]] = []
    alerts: list[dict[str, Any]] = []

    for s in shoes:
        sid = str(s.get("id", ""))
        brand = str(s.get("brand") or "").strip()
        model = str(s.get("model") or "").strip()
        name = str(s.get("name") or f"{brand} {model}".strip() or sid)
        status = str(s.get("status") or "active")
        is_default = bool(s.get("is_default", False))
        initial_miles = float(s.get("initial_miles") or 0.0)
        max_miles = float(s.get("max_miles") or 400.0)
        assigned_miles = round(miles_by_shoe.get(sid, 0.0), 2)
        total_miles = round(initial_miles + assigned_miles, 2)
        run_count = count_by_shoe.get(sid, 0)

        pct_used = round((total_miles / max_miles) * 100.0, 1) if max_miles > 0 else None
        remaining_miles = round(max(0.0, max_miles - total_miles), 2) if max_miles > 0 else None

        if status == "retired":
            retirement_status = "retired"
        elif pct_used is not None and pct_used >= 100.0:
            retirement_status = "overdue"
        elif pct_used is not None and pct_used >= 75.0:
            retirement_status = "approaching"
        else:
            retirement_status = "ok"

        row = {
            "id": sid,
            "brand": brand,
            "model": model,
            "name": name,
            "status": status,
            "is_default": is_default,
            "initial_miles": round(initial_miles, 2),
            "assigned_miles": assigned_miles,
            "total_miles": total_miles,
            "max_miles": round(max_miles, 2),
            "pct_used": pct_used,
            "remaining_miles": remaining_miles,
            "run_count": run_count,
            "retirement_status": retirement_status,
            "acquired_date": s.get("acquired_date"),
            "retired_date": s.get("retired_date"),
            "last_used_date": last_used_by_shoe.get(sid),
            "notes": s.get("notes") or "",
        }
        shoe_rows.append(row)

        if status == "active" and retirement_status in ("approaching", "overdue"):
            alerts.append({
                "shoe_id": sid,
                "name": name,
                "total_miles": total_miles,
                "max_miles": round(max_miles, 2),
                "pct_used": pct_used,
                "retirement_status": retirement_status,
            })

    summary = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "default_shoe_id": default_shoe_id,
        "auto_assigned_runs": assigned_new,
        "active_count": sum(1 for r in shoe_rows if r["status"] == "active"),
        "retired_count": sum(1 for r in shoe_rows if r["status"] == "retired"),
        "alerts": alerts,
        "shoes": shoe_rows,
    }

    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def main() -> None:
    if not SHOES_PATH.exists():
        print(f"No shoes file found at {SHOES_PATH}. Add a shoe with scripts/shoes.py add.")
        return

    summary = compute_shoe_summary()
    print(
        f"Computed shoe mileage for {len(summary['shoes'])} shoe(s) "
        f"({summary['active_count']} active, {summary['retired_count']} retired, "
        f"{summary['auto_assigned_runs']} newly auto-assigned) -> {SUMMARY_PATH.name}"
    )
    for alert in summary["alerts"]:
        tag = "OVERDUE" if alert["retirement_status"] == "overdue" else "APPROACHING"
        print(
            f"  [{tag}] {alert['name']}: {alert['total_miles']:.1f} / {alert['max_miles']:.0f} mi "
            f"({alert['pct_used']:.0f}%)"
        )


if __name__ == "__main__":
    main()
