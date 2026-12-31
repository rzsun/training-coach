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
from run_reports.data import load_merged_runs
from run_reports.formatting import trim_gps_polyline  # noqa: F401 (re-exported)
from run_reports.render_index import render_index_page
from run_reports.render_run import render_run_page

ASSETS_SRC_DIR = Path(__file__).resolve().parent / "assets"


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
    runs_out.mkdir(parents=True, exist_ok=True)

    runs = load_merged_runs()
    if args.limit is not None:
        runs = runs[: args.limit]

    athlete_name = cfg.get("athlete_name", "Athlete")
    hr_zones = cfg.get("hr_zones_bpm", {})

    copy_static_assets(out_dir)
    (out_dir / "index.html").write_text(render_index_page(runs, athlete_name), encoding="utf-8")

    for idx, run in enumerate(runs):
        prev_id = str(runs[idx - 1]["id"]) if idx > 0 else None
        next_id = str(runs[idx + 1]["id"]) if idx + 1 < len(runs) else None
        page_html = render_run_page(run, prev_id, next_id, athlete_name, hr_zones)
        (runs_out / f"{run['id']}.html").write_text(page_html, encoding="utf-8")

    base_url = reports_cfg.get("base_url", "").rstrip("/")
    print(f"Generated {len(runs)} run report(s) + index.html + assets/ in {out_dir}")
    if base_url and runs:
        print(f"Index URL:  {base_url}/")
        print(f"Latest URL: {base_url}/runs/{runs[0]['id']}.html")

    if args.publish:
        latest_date = runs[0].get("date", "update") if runs else "update"
        publish_repo(out_dir, f"Update run reports ({latest_date})")


if __name__ == "__main__":
    main()
