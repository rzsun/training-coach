#!/usr/bin/env python3
"""Compute run-specific metrics for all runs in data/runs/activities.json.

Runs every calculator registered in `scripts/run_metrics/` (starting with
Relative Effort and Banister TRIMP) and writes:
  - data/runs/run_metrics.json (sorted newest-first)
  - data/runs/run_metrics.csv  (sorted newest-first)

Usage:
  python3 scripts/compute_run_metrics.py
  python3 scripts/compute_run_metrics.py --last 10
"""

import argparse
import csv
import json
from pathlib import Path

from config import HEALTH_DIR, RUNS_DIR, load_config
from run_metrics import MetricContext, compute_all_metrics
from run_metrics.route_matching import enrich_route_comparisons

ACTIVITIES_PATH = RUNS_DIR / "activities.json"
OUT_JSON_PATH = RUNS_DIR / "run_metrics.json"
OUT_CSV_PATH = RUNS_DIR / "run_metrics.csv"
HEALTH_PATH = HEALTH_DIR / "health_metrics.json"

CSV_FIELDS = [
    "id",
    "date",
    "name",
    "distance_mi",
    "moving_time_min",
    "pace_min_per_mi",
    "gap_min_per_mi",
    "grade_pct",
    "average_heartrate",
    "max_heartrate",
    "aerobic_efficiency",
    "watts_per_bpm",
    "relative_effort",
    "relative_effort_method",
    "trimp",
    "easy_pct",
    "moderate_pct",
    "hard_pct",
    "aerobic_decoupling_pct",
    "aerobic_decoupling_status",
    "route_match_count",
    "route_baseline_pace_min_per_mi",
    "route_pace_delta_sec_per_mi",
    "route_ae_delta_pct",
    "route_trend",
]


def _load_resting_hr() -> float | None:
    if not HEALTH_PATH.exists():
        return None
    try:
        health = json.loads(HEALTH_PATH.read_text(encoding="utf-8"))
        summary = health.get("summary") or {}
        rhr = summary.get("resting_hr_7d_avg") or summary.get("resting_hr_28d_avg")
        return float(rhr) if rhr else None
    except (ValueError, TypeError, OSError):
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute run-specific metrics.")
    parser.add_argument(
        "--last",
        type=int,
        default=0,
        help="Print a summary table of the most recent N runs.",
    )
    args = parser.parse_args()

    if not ACTIVITIES_PATH.exists():
        raise SystemExit(f"Activities file not found: {ACTIVITIES_PATH}")

    cfg = load_config()
    ctx = MetricContext.from_config(cfg, hr_rest_override=_load_resting_hr())

    activities = json.loads(ACTIVITIES_PATH.read_text(encoding="utf-8"))
    runs = [
        a for a in activities
        if a.get("type") == "Run" or a.get("sport_type") == "Run"
    ]

    rows: list[dict] = []
    for a in runs:
        dist_mi = round(float(a.get("distance") or 0) / 1609.344, 2)
        mins = round(float(a.get("moving_time") or 0) / 60.0, 1)
        date = (a.get("start_date_local") or a.get("start_date") or "")[:10]
        metrics = compute_all_metrics(a, ctx)
        row = {
            "id": a.get("id"),
            "date": date,
            "name": a.get("name") or "Run",
            "distance_mi": dist_mi,
            "moving_time_min": mins,
            "average_heartrate": a.get("average_heartrate"),
            "max_heartrate": a.get("max_heartrate"),
            **metrics,
        }
        rows.append(row)

    # Preserve newest-first ordering, then run series-level route comparison
    rows.sort(key=lambda r: (r["date"], str(r["id"])), reverse=True)
    activities_by_id = {a.get("id"): a for a in runs}
    enrich_route_comparisons(rows, activities_by_id)

    OUT_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON_PATH.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")

    with OUT_CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print(
        f"Computed run metrics for {len(rows)} runs "
        f"(HR rest={ctx.hr_rest_bpm:.1f}, max={ctx.hr_max_bpm:.0f}) -> {OUT_JSON_PATH.name}, {OUT_CSV_PATH.name}"
    )

    if args.last > 0:
        print(f"\nLast {args.last} runs:")
        print(
            f"{'Date':<10} | {'Dist':>6} | {'Pace':>5} | {'GAP':>5} | {'AvgHR':>5} | "
            f"{'AE':>5} | {'RelEff':>6} | {'Route':>14}"
        )
        print("-" * 76)
        for r in rows[: args.last]:
            pace_s = f"{r['pace_min_per_mi']:.2f}" if r.get("pace_min_per_mi") is not None else "—"
            gap_s = f"{r['gap_min_per_mi']:.2f}" if r.get("gap_min_per_mi") is not None else "—"
            hr_s = f"{r['average_heartrate']:.0f}" if r.get("average_heartrate") is not None else "—"
            ae_s = f"{r['aerobic_efficiency']:.2f}" if r.get("aerobic_efficiency") is not None else "—"
            re_s = f"{r['relative_effort']:.1f}" if r.get("relative_effort") is not None else "—"
            if r.get("route_match_count"):
                route_s = f"{r['route_pace_delta_sec_per_mi']:+.0f}s ({r['route_trend'][:4]},{r['route_match_count']})"
            else:
                route_s = "—"
            print(
                f"{r['date']:<10} | {r['distance_mi']:>5.2f}m | {pace_s:>5} | {gap_s:>5} | "
                f"{hr_s:>5} | {ae_s:>5} | {re_s:>6} | {route_s:>14}"
            )


if __name__ == "__main__":
    main()
