# AGENTS.md — Hybrid Coach

Generic running & strength coaching framework backed by Google Workspace (`gdrive`, `gsheets`, `gcalendar`). All athlete-specific config, profile, plans, and logs live under `data/` (override via `HYBRID_COACH_DATA_DIR`), keeping `AGENTS.md`, `.agents/skills/`, `scripts/`, and `web/` shareable.

## Mode Guardrails
- **Coaching, check-ins, strength sheet, or calendar briefings:** Use the matching workspace skill (`coaching-checkin`, `strength-sheet`, `daily-briefing`), read only `data/` (`data/profile.md`, `data/config.json`, `data/coaching/`, `data/runs/`, `data/strength/`, `data/health/`, `data/weather/`, `data/briefings/`, `data/shoes/`), and run `scripts/`. **Do not inspect `scripts/` source code** unless a script fails or the user asks for code/workflow changes.
- **Code, workflow, or structural updates:** Edit `scripts/`, `web/`, `automations/`, `templates/`, `AGENTS.md`, or `.agents/skills/`. **Do not run data sync scripts or read `data/`** unless needed to check a schema or debug a data issue.

## Google Workspace Scope Guardrails
- **Drive, Sheets, and Docs:** Only access the HealthFit folder and the explicitly configured Sheet/file IDs in `data/config.json`. If a file, folder, or sheet cannot be found, **do not search, list, or browse** the rest of Google Drive, Sheets, or Docs—stop and ask the user instead.
- **Calendar:** Only access the explicitly configured training calendar in `data/config.json` (`google.training_calendar_id`). **Do not list, search, or read** other calendars or unrelated events unless the user explicitly asks.

## Git & GitHub Guardrails
- **PII-free repo:** `hybrid-coach` is shareable and must remain **PII-free** — never commit athlete names, personal locations, Google Drive/Sheet/Calendar IDs, or personal training data to tracked files (all athlete-specific config and data belong in `data/`).
- **Git push:** On a local machine, run `git push` directly using local git credentials. Only run `gh auth status` before `git push` in a fresh remote VM or if `git push` fails with HTTP 403 (to configure the `gh` git credential helper in `~/.gitconfig`).

## Scripts
Run from repo root (zero external dependencies; reads `data/config.json`):
```bash
python3 scripts/sync_all.py                         # Full pipeline entrypoint (--skip-weather, --skip-web, --publish, --push-bundle, --only, --dry-run)
python3 scripts/import_fit_files.py --from-gdrive   # Pull new HealthFit .fit runs -> data/runs/activities.json + weekly_summary.csv
python3 scripts/compute_run_metrics.py              # Compute run metrics (Relative Effort, TRIMP) -> data/runs/run_metrics.{json,csv}
python3 scripts/compute_strength_metrics.py         # Compute Tiered INOL strength metrics -> data/strength/strength_metrics.json
python3 scripts/compute_shoe_mileage.py             # Auto-assign default shoe & compute mileage -> data/shoes/summary.json
python3 scripts/shoes.py status                     # CLI helper for shoe rotation (add, retire, set-default, assign, status)
python3 web/generate.py                             # Generate static site & PWA (dashboard, runs, lifts, check-ins, shoes, lift logger); --publish to push
python3 scripts/augment_weather_hr.py               # Fetch Open-Meteo weather -> data/runs/runs_weather_normalized.{csv,json}
python3 scripts/fetch_weather_forecast.py           # Fetch 7-day Open-Meteo forecast & run feasibility -> data/weather/forecast.json
python3 scripts/sync_strength.py                    # Bidirectionally sync Google Sheet strength tracker <-> data/strength/strength_log.json
python3 scripts/sync_health.py                      # Sync HealthFit Health Metrics sheet -> data/health/health_metrics.json
python3 scripts/push_sync_bundle.py                 # Bundle generated data & static site -> Google Drive sync folder
```
- `normalized_average_heartrate` adjusts raw HR for heat/humidity, time of day, and duration drift; `aerobic_efficiency_normalized = speed_m_per_min / normalized_average_heartrate`.
- `data/runs/activities.json`, `data/runs/weekly_summary.csv`, `data/strength/strength_metrics.json`, and `data/health/health_metrics.json` are sorted **newest-first** (use `head` / leading slice for recent entries, not `tail`).
