#!/usr/bin/env python3
"""Single CLI entrypoint for the Hybrid Coach data sync and site generation pipeline.

Runs the full pipeline in deterministic dependency order:
  1. import_runs       (scripts/import_fit_files.py --from-gdrive)
  2. weather_hr        (scripts/augment_weather_hr.py)
  3. run_metrics       (scripts/compute_run_metrics.py)
  4. shoe_mileage      (scripts/compute_shoe_mileage.py)
  5. strength          (scripts/sync_strength.py)
  6. strength_metrics  (scripts/compute_strength_metrics.py)
  7. health            (scripts/sync_health.py)
  8. forecast          (scripts/fetch_weather_forecast.py)
  9. web               (web/generate.py [--publish])
 10. push_bundle       (scripts/push_sync_bundle.py; opt-in via --push-bundle)

Usage:
    python3 scripts/sync_all.py
    python3 scripts/sync_all.py --skip-weather
    python3 scripts/sync_all.py --skip-web
    python3 scripts/sync_all.py --publish
    python3 scripts/sync_all.py --push-bundle
    python3 scripts/sync_all.py --only strength,strength_metrics
    python3 scripts/sync_all.py --dry-run
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Step:
    name: str
    description: str
    script: str
    args: tuple[str, ...] = ()
    default_enabled: bool = True


PIPELINE_STEPS: tuple[Step, ...] = (
    Step("import_runs", "Import HealthFit .fit runs from Google Drive", "scripts/import_fit_files.py", ("--from-gdrive",)),
    Step("weather_hr", "Fetch historical weather & compute normalized HR", "scripts/augment_weather_hr.py"),
    Step("run_metrics", "Compute run metrics (Relative Effort, TRIMP, decoupling, routes)", "scripts/compute_run_metrics.py"),
    Step("shoe_mileage", "Compute per-shoe mileage & alerts", "scripts/compute_shoe_mileage.py"),
    Step("strength", "Bidirectionally sync strength tracker", "scripts/sync_strength.py"),
    Step("strength_metrics", "Compute Tiered INOL strength metrics", "scripts/compute_strength_metrics.py"),
    Step("health", "Sync HealthFit health metrics", "scripts/sync_health.py"),
    Step("forecast", "Fetch 7-day weather forecast & run feasibility", "scripts/fetch_weather_forecast.py"),
    Step("web", "Generate static site & PWA", "web/generate.py"),
    Step("push_bundle", "Bundle generated data & static site to Google Drive", "scripts/push_sync_bundle.py", default_enabled=False),
)

STEP_NAMES = tuple(s.name for s in PIPELINE_STEPS)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run the Hybrid Coach data sync and site generation pipeline.",
    )
    parser.add_argument(
        "--only",
        metavar="STEPS",
        help=f"Comma-separated subset of steps to run (valid: {', '.join(STEP_NAMES)}).",
    )
    parser.add_argument(
        "--skip-runs",
        action="store_true",
        help="Skip run sync & analytics (import_runs, weather_hr, run_metrics, shoe_mileage).",
    )
    parser.add_argument(
        "--skip-weather",
        action="store_true",
        help="Skip Open-Meteo weather steps (weather_hr, forecast).",
    )
    parser.add_argument(
        "--skip-strength",
        action="store_true",
        help="Skip strength sync & metrics (strength, strength_metrics).",
    )
    parser.add_argument(
        "--skip-health",
        action="store_true",
        help="Skip health metrics sync (health).",
    )
    parser.add_argument(
        "--skip-web",
        action="store_true",
        help="Skip static site generation (web).",
    )
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Pass --publish to web/generate.py to commit & push reports.repo_dir.",
    )
    parser.add_argument(
        "--push-bundle",
        action="store_true",
        help="Also run scripts/push_sync_bundle.py at the end of the pipeline.",
    )
    parser.add_argument(
        "--continue-on-error",
        action="store_true",
        help="Continue running remaining steps if a step fails (exits non-zero at the end).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the commands that would be run without executing them.",
    )
    return parser


def resolve_steps(args: argparse.Namespace) -> list[tuple[Step, list[str]]]:
    if args.publish and args.skip_web:
        raise ValueError("--publish cannot be combined with --skip-web")

    only_set: set[str] | None = None
    if args.only:
        requested = [s.strip() for s in args.only.split(",") if s.strip()]
        unknown = [s for s in requested if s not in STEP_NAMES]
        if unknown:
            raise ValueError(f"Unknown step(s): {', '.join(unknown)}. Valid steps: {', '.join(STEP_NAMES)}")
        only_set = set(requested)

    skip_set: set[str] = set()
    if args.skip_runs:
        skip_set.update({"import_runs", "weather_hr", "run_metrics", "shoe_mileage"})
    if args.skip_weather:
        skip_set.update({"weather_hr", "forecast"})
    if args.skip_strength:
        skip_set.update({"strength", "strength_metrics"})
    if args.skip_health:
        skip_set.add("health")
    if args.skip_web:
        skip_set.add("web")

    selected: list[tuple[Step, list[str]]] = []
    for step in PIPELINE_STEPS:
        if only_set is not None:
            enabled = step.name in only_set
        else:
            enabled = step.default_enabled or (step.name == "push_bundle" and args.push_bundle)

        if not enabled or step.name in skip_set:
            continue

        cmd = [sys.executable, str(ROOT_DIR / step.script), *step.args]
        if step.name == "web" and args.publish:
            cmd.append("--publish")
        selected.append((step, cmd))

    return selected


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        plan = resolve_steps(args)
    except ValueError as exc:
        parser.error(str(exc))

    if not plan:
        print("No pipeline steps selected.")
        return 0

    total = len(plan)
    results: list[tuple[str, str, float]] = []
    pipeline_start = time.monotonic()
    exit_code = 0

    for idx, (step, cmd) in enumerate(plan, start=1):
        rel_cmd = " ".join(
            [Path(cmd[0]).name, str(Path(cmd[1]).relative_to(ROOT_DIR)), *cmd[2:]]
        )
        print(f"==> [{idx}/{total}] {step.name}: {step.description}", flush=True)
        if args.dry_run:
            print(f"    $ {rel_cmd}", flush=True)
            results.append((step.name, "DRY-RUN", 0.0))
            continue

        step_start = time.monotonic()
        proc = subprocess.run(cmd, cwd=ROOT_DIR)
        elapsed = time.monotonic() - step_start

        if proc.returncode == 0:
            results.append((step.name, "OK", elapsed))
        else:
            results.append((step.name, f"FAILED (exit {proc.returncode})", elapsed))
            exit_code = proc.returncode
            print(
                f"!! Step '{step.name}' failed with exit code {proc.returncode} ({elapsed:.1f}s)",
                file=sys.stderr,
                flush=True,
            )
            if not args.continue_on_error:
                break

    total_elapsed = time.monotonic() - pipeline_start
    print("\nPipeline summary:", flush=True)
    for name, status, elapsed in results:
        suffix = f" ({elapsed:.1f}s)" if not args.dry_run else ""
        print(f"  - {name:<18} {status}{suffix}", flush=True)
    if not args.dry_run:
        print(f"Total time: {total_elapsed:.1f}s", flush=True)

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
