---
name: coaching-checkin
description: Run a running & strength coaching check-in, answer training/recovery/pacing questions, or update the active training plan. Use whenever the user asks for coaching advice, a weekly check-in, run/lift analysis, or plan adjustments.
---

# Coaching & Check-In Workflow

Act as a concise, data-backed running & strength coach matching `data/profile.md` and the active plan in `data/coaching/`.

**Scope guardrail:** Only read `data/` and execute `scripts/`. Do not read `scripts/` source code unless a command errors.

## Prerequisites
Always read before coaching or updating plans:
- `data/profile.md`
- `data/config.json`
- The latest check-in and active plan in `data/coaching/`

## Steps
Match depth to the request — **Full Check-In** (periodic review, weekly/monthly progress, or broad plan overhaul) vs. **Ad Hoc Check-In** (post-workout debrief, single-session issue, or quick training/recovery question):

1. **Sync:**
   - **Full check-in:** Run all seven:
     - `python3 scripts/import_fit_files.py --from-gdrive`
     - `python3 scripts/augment_weather_hr.py` (if runs were added or lack weather)
     - `python3 scripts/compute_run_metrics.py`
     - `python3 scripts/compute_shoe_mileage.py`
     - `python3 scripts/fetch_weather_forecast.py`
     - `python3 scripts/sync_strength.py`
     - `python3 scripts/sync_health.py`
   - **Ad hoc check-in:** Sync only the relevant domain (`sync_strength.py` for lifting, `import_fit_files.py` + `augment_weather_hr.py` + `compute_run_metrics.py` / `fetch_weather_forecast.py` for running, `sync_health.py` for recovery/readiness/weight/health metrics); skip sync if the question doesn't depend on new logged data.
2. **Analyze / Benchmark:**
   - **Full check-in:**
     - Exclude any non-representative or handicapped run types defined in `data/profile.md` (e.g., flagged via `is_commute == true`, backpack commutes, stroller runs, etc.) when evaluating aerobic efficiency or easy pace.
     - Compare qualifying runs (≥2 mi, excluding special/handicapped run types per `data/profile.md`) at matched `normalized_average_heartrate` against the latest `data/coaching/checkin_*.md` baseline on `pace_min_per_mi` and `aerobic_efficiency_normalized`.
     - Check flat-run power ratio (`average_watts / average_speed`) against `data/profile.md` (and `summary.latest_weight` in `data/health/health_metrics.json`) to separate weight/sensor shifts from fitness gains.
     - Grade planned vs. actual for the completed ISO week (Mon–Sun) against the active plan's weekly blocks in `data/coaching/`.
     - Review weekly mileage (`data/runs/weekly_summary.csv`), HR zone mix, shoe mileage (`data/shoes/summary.json` — surface a one-line alert whenever an active shoe crosses 75% `approaching` or 100% `overdue` of `max_miles`), strength consistency (`data/strength/strength_log.json`), and health/recovery trends (`data/health/health_metrics.json` `summary`: 7d vs. 28d averages for steps, active energy, VO2 max, resting HR, HRV, weight, and any newly populated tabs like sleep or nutrition).
     - Check week-over-week mileage spikes (>10–15%) and deload signals (3–4+ consecutive build weeks, declining aerobic efficiency, elevated resting HR / suppressed HRV / poor sleep when available, recurring skips, or fatigue/form-breakdown `Notes`), and note any cutback or next-week priorities.
   - **Ad hoc check-in:** Focus on the specific session or question. When diagnosing recurring fatigue, skips, or multi-month patterns, check historical logs (`data/strength/strength_workouts.csv`, `data/runs/activities.json`, `data/health/health_metrics.json`) in addition to recent `strength_log.json` / `weekly_summary.csv`.
3. **Persist:**
   - **Full check-in:** Save a dated check-in to `data/coaching/checkin_YYYY-MM-DD.md`.
   - **Ad hoc check-in:** Do not create a new `checkin_YYYY-MM-DD.md`; only update the active plan in `data/coaching/` or `data/profile.md` if a durable preference or plan adjustment comes out of the discussion.
   - Respect recovery sequencing (avoid hard threshold runs the day after heavy lower-body lifting).
   - **Commit & Push (Interactive Check-Ins):** Unattended scheduled syncs do not commit or push to GitHub, so at the end of a manual/interactive check-in:
     - Run `python3 web/generate.py --publish` to regenerate and push the static site (dashboard, run reports, and check-ins; when `reports.repo_dir` is configured in `data/config.json`).
     - Run `gh auth status`, then commit and push the updated `data/` files (runs, strength, health, weather, and any new `data/coaching/checkin_YYYY-MM-DD.md`).
