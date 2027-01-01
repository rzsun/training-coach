#!/usr/bin/env python3
"""Generate a self-contained static HTML run report site (index + per-run pages).

Reads:
  - data/runs/activities.json
  - data/runs/run_metrics.json
  - data/runs/runs_weather_normalized.json (optional)
  - data/config.json

Writes:
  - <output_dir>/assets/{style.css,index.js}
  - <output_dir>/index.html
  - <output_dir>/runs/<activity_id>.html

Zero external dependencies. Safe for static hosting (e.g. GitHub Pages):
raw GPS coordinates are intentionally omitted from generated HTML.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
if str(ROOT_DIR / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "scripts"))

from config import DATA_DIR, ROOT_DIR, RUNS_DIR, load_config
from web.data import load_merged_runs, load_shoe_summary
from web.formatting import trim_gps_polyline  # noqa: F401 (re-exported)
from web.render_dashboard import (
    load_briefings,
    load_checkins,
    load_strength_lifts,
    render_checkin_page,
    render_dashboard_page,
)
from web.render_index import render_index_page
from web.render_lift import load_all_lift_sessions, render_lift_page, render_lifts_index_page
from web.render_lift_logger import render_lift_logger_page
from web.render_run import render_run_page
from web.render_shoes import render_shoes_page

ASSETS_SRC_DIR = Path(__file__).resolve().parent / "assets"


def write_pwa_manifest(out_dir: Path) -> None:
    manifest = {
        "name": "Training Coach",
        "short_name": "Coach",
        "description": "Running & strength training dashboard, reports, and shoe tracker.",
        "start_url": "./index.html",
        "scope": "./",
        "display": "standalone",
        "background_color": "#0f1115",
        "theme_color": "#0f1115",
        "icons": [
            {"src": "assets/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "assets/icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def copy_static_assets(out_dir: Path) -> None:
    assets_out = out_dir / "assets"
    if assets_out.exists():
        shutil.rmtree(assets_out)
    shutil.copytree(ASSETS_SRC_DIR, assets_out)


def publish_repo(repo_dir: Path, message: str) -> None:
    def _run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(cmd, cwd=repo_dir, text=True, capture_output=True)

    _run(["git", "add", "-A"])
    status = _run(["git", "status", "--porcelain"])
    if not status.stdout.strip():
        print("No report changes to commit.")
        return
    commit = _run(["git", "commit", "-m", message])
    if commit.returncode != 0:
        print(commit.stderr, file=sys.stderr)
        sys.exit(commit.returncode)
    push = _run(["git", "push"])
    if push.returncode != 0:
        print(push.stderr, file=sys.stderr)
        sys.exit(push.returncode)
    print(f"Published reports from {repo_dir}")


def main() -> None:
    cfg = load_config()
    reports_cfg = cfg.get("reports", {})
    configured_out = reports_cfg.get("repo_dir")
    if configured_out and Path(configured_out).expanduser().exists():
        default_out = str(Path(configured_out).expanduser().resolve())
    elif (DATA_DIR.parent / ".git").exists() and (DATA_DIR.parent / "runs").exists():
        default_out = str(DATA_DIR.parent.resolve())
    elif (ROOT_DIR.parent / "training-coach-data").exists():
        default_out = str((ROOT_DIR.parent / "training-coach-data").resolve())
    elif configured_out:
        default_out = configured_out
    else:
        default_out = str(RUNS_DIR.parent / "reports" / "site")

    parser = argparse.ArgumentParser(description="Generate static HTML run reports.")
    parser.add_argument("--output-dir", default=default_out, help="Directory to write index.html and runs/*.html")
    parser.add_argument("--limit", type=int, default=None, help="Only include the most recent N runs")
    parser.add_argument("--publish", action="store_true", help="Git commit and push output-dir after generating")
    args = parser.parse_args()

    out_dir = Path(args.output_dir).expanduser().resolve()
    runs_out = out_dir / "runs"
    lifts_out = out_dir / "lifts"
    checkins_out = out_dir / "checkins"
    runs_out.mkdir(parents=True, exist_ok=True)
    lifts_out.mkdir(parents=True, exist_ok=True)
    checkins_out.mkdir(parents=True, exist_ok=True)

    runs = load_merged_runs()
    if args.limit is not None:
        runs = runs[: args.limit]

    athlete_name = cfg.get("athlete_name", "Athlete")
    hr_zones = cfg.get("hr_zones_bpm", {})
    strength_sheet_id = cfg.get("google", {}).get("strength_sheet_id")

    briefings = load_briefings(DATA_DIR)
    checkins = load_checkins(DATA_DIR)
    lifts_by_date = load_strength_lifts(DATA_DIR, briefings)
    lift_sessions, strength_log = load_all_lift_sessions(DATA_DIR)
    shoe_summary = load_shoe_summary()

    # Attach difficulty tone to calendar lifts & surface historical lifts
    diff_to_tone = {"light": "blue", "moderate": "green", "challenging": "amber", "hard": "accent", "very hard": "red"}
    tone_by_wk = {
        str(sess.get("id") or sess.get("week_of") or ""): diff_to_tone.get(
            str((sess.get("metrics") or {}).get("difficulty") or "").lower(), ""
        )
        for sess in lift_sessions
    }
    for items in lifts_by_date.values():
        for item in items:
            wk_key = str(item.get("week_of") or "")
            if wk_key in tone_by_wk and tone_by_wk[wk_key]:
                item["tone"] = tone_by_wk[wk_key]

    for sess in lift_sessions:
        if not sess.get("completed") or sess.get("skipped"):
            continue
        d = str(sess.get("date") or "")[:10]
        sid = str(sess.get("id") or d)
        if d and d not in lifts_by_date:
            lifts_by_date[d] = [{
                "label": "Lift",
                "summary": sess.get("coach") or "Strength session",
                "week_of": sid,
                "tone": tone_by_wk.get(sid, ""),
            }]

    copy_static_assets(out_dir)
    write_pwa_manifest(out_dir)
    (out_dir / "shoes.html").write_text(render_shoes_page(), encoding="utf-8")
    (out_dir / "index.html").write_text(
        render_dashboard_page(
            runs=runs,
            briefings=briefings,
            checkins=checkins,
            lifts_by_date=lifts_by_date,
            athlete_name=athlete_name,
            strength_sheet_id=strength_sheet_id,
            shoe_summary=shoe_summary,
        ),
        encoding="utf-8",
    )
    (runs_out / "index.html").write_text(render_index_page(runs, athlete_name), encoding="utf-8")
    (lifts_out / "index.html").write_text(render_lifts_index_page(lift_sessions, strength_log), encoding="utf-8")
    (lifts_out / "log.html").write_text(render_lift_logger_page(), encoding="utf-8")

    for idx, sess in enumerate(lift_sessions):
        wk = str(sess.get("id") or sess.get("week_of") or "")
        if not wk:
            continue
        prev_wk = str(lift_sessions[idx - 1].get("id") or "") if idx > 0 else None
        next_wk = str(lift_sessions[idx + 1].get("id") or "") if idx + 1 < len(lift_sessions) else None
        (lifts_out / f"{wk}.html").write_text(
            render_lift_page(sess, prev_wk, next_wk),
            encoding="utf-8",
        )

    for idx, c in enumerate(checkins):
        prev_stem = checkins[idx - 1]["stem"] if idx > 0 else None
        next_stem = checkins[idx + 1]["stem"] if idx + 1 < len(checkins) else None
        (checkins_out / f"{c['stem']}.html").write_text(
            render_checkin_page(c, prev_stem, next_stem, athlete_name),
            encoding="utf-8",
        )

    for idx, run in enumerate(runs):
        prev_id = str(runs[idx - 1]["id"]) if idx > 0 else None
        next_id = str(runs[idx + 1]["id"]) if idx + 1 < len(runs) else None
        page_html = render_run_page(run, prev_id, next_id, athlete_name, hr_zones)
        (runs_out / f"{run['id']}.html").write_text(page_html, encoding="utf-8")

    base_url = reports_cfg.get("base_url", "").rstrip("/")
    print(
        f"Generated dashboard + {len(runs)} run report(s) + {len(lift_sessions)} lift report(s) + {len(checkins)} check-in(s) + assets/ in {out_dir}"
    )
    if base_url and runs:
        print(f"Dashboard URL: {base_url}/")
        print(f"Runs URL:      {base_url}/runs/")
        print(f"Latest Run:    {base_url}/runs/{runs[0]['id']}.html")

    if args.publish:
        latest_date = runs[0].get("date", "update") if runs else "update"
        publish_repo(out_dir, f"Update run reports ({latest_date})")


if __name__ == "__main__":
    main()
