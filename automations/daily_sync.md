# Daily Training Sync & Coaching Briefing Automation

- **Recommended schedule:** `0 4,12,20 * * *` (3x daily at 4:00 AM, 12:00 PM, and 8:00 PM in `timezone` from `data/config.json`)
- **Mode:** Fresh conversation per run, `skip_if_still_running: true`

---

## Prompt / Runbook

Execute the daily zero-touch workflow from the repo root, following the rules and templates in `AGENTS.md`, `data/config.json`, `data/profile.md`, and the active plan in `data/coaching/`:

1. **Sync Running, Strength, Health & Weather Data:**
   - Run `git pull --rebase`.
   - Run `python3 scripts/sync_all.py --skip-web` to pull new HealthFit `.fit` runs, fetch historical weather & normalized HR, compute run metrics, shoe mileage, and Tiered INOL strength metrics, sync health metrics, and fetch the 7-day weather forecast.

2. **Sunday Evening Full Check-In (Conditional):**
   - **Only on Sunday evening (e.g., the 8:00 PM run in `timezone`):** Follow the **Full Check-In** path in the `coaching-checkin` skill to grade the completed ISO week (Mon–Sun) against the active plan, benchmark aerobic efficiency/power/mileage/strength, evaluate week-over-week spikes and deload signals, and define 2–3 concrete priorities for the upcoming week.
   - Save the dated review to `data/coaching/checkin_YYYY-MM-DD.md`.

3. **Write Today's and Tomorrow's Daily Briefings:**
   - Using `timezone` and `reports.base_url` from `data/config.json`, build the weekly scorecard (ISO Mon–Sun) from the active plan, `data/runs/runs_weather_normalized.json`, `data/runs/run_metrics.json`, `data/strength/strength_log.json`, `data/health/health_metrics.json`, and `data/weather/forecast.json`.
   - Write both **today's** and **tomorrow's** Markdown briefings to `data/briefings/YYYY-MM-DD.md` following the `daily-briefing` skill (including clickable run report links `<reports.base_url>/runs/<id>.html` in **Weekly Recap** when `reports.base_url` is set, never prescribing a rigid day-by-day schedule, calling out any weather-unfeasible days, and on Sunday evening reflecting the completed week's wrap-up on today's briefing and next week's priorities/fresh `0/Y` scorecard on Monday's briefing).

4. **Generate Site, Push Sync Bundle & Summarize:**
   - Run `python3 web/generate.py` to regenerate the Training Dashboard (`index.html`), Run Reports (`runs/`), Lift Reports (`lifts/`), and Coach Check-Ins (`checkins/`) with the latest runs, lifts, check-ins, and daily briefings (do **not** pass `--publish` during unattended scheduled runs).
   - If `google.sync_drive_folder_id` is configured in `data/config.json`, run `python3 scripts/push_sync_bundle.py` to upload the generated data (including `data/briefings/`), check-ins, and static site tarball to Google Drive. If `reports.github_repo` is also configured, immediately trigger the sync workflow with `gh workflow run sync-from-gdrive.yml -R <reports.github_repo>` so the data repo ingests the bundle right away.
   - Briefly report synced runs/lifts, any Sunday check-in findings (if run), and the dates of the generated daily briefings. *(Skip git commit and push during unattended scheduled runs; save commits for interactive coaching sessions.)*
