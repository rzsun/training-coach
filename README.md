# Hybrid Coach

An open-source, agent-friendly running & strength coaching framework backed by Google Workspace (`gdrive`, `gsheets`, `gcalendar`) and Open-Meteo.

All scripts use **Python 3 standard library only** (zero external dependencies). Athlete-specific data, configs, logs, and plans live outside the repo (via a gitignored `data/` symlink or `HYBRID_COACH_DATA_DIR`), keeping the framework completely standalone.

## Features

- **Run Sync & Analytics:** Pulls `.fit` files exported by HealthFit from Google Drive, computes Relative Effort, TRIMP, aerobic decoupling, pace/HR efficiency, and route matching.
- **Weather Normalization & Forecast:** Fetches historical Open-Meteo weather for every run to compute heat/humidity-normalized HR, plus a 7-day run feasibility forecast.
- **Strength & Health Tracking:** Bidirectionally syncs a Google Sheet strength tracker (with double-progression support, Tiered INOL difficulty metrics, and a mobile-first **Log Lifts** PWA) alongside HealthFit health metrics (resting HR, HRV, sleep, weight).
- **Shoe Rotation Tracker:** Zero-server shoe rotation and mileage tracking via CLI (`scripts/shoes.py`, `scripts/compute_shoe_mileage.py`) and an interactive Shoes PWA page.
- **Static Dashboard & iOS PWA:** Generates a self-contained static site ready for GitHub Pages and iPhone Home Screen installation — including an interactive training dashboard (color-coded calendar, daily briefings, weekly volume), per-run reports (Leaflet maps, Z1–Z5 HR zone bars, mile splits), per-lift reports (Tiered INOL), check-in reports, Shoes tracker, and mobile Log Lifts logger.
- **AI Coaching Skills & Daily Briefings:** Includes reusable agent skills (`coaching-checkin`, `strength-sheet`, `daily-briefing`) and a daily sync runbook (`automations/daily_sync.md`) that archives briefings and upserts daily training briefings onto Google Calendar.

---

## Prerequisites

- **Python 3.10+** (no `pip install` needed)
- **HealthFit** (iOS) or another exporter writing `.fit` files to a Google Drive folder (and optionally Health Metrics to a Google Sheet)
- **Google Workspace CLI tools / agent plugins:** `gdrive`, `gsheets`, and `gcalendar` authenticated to your Google account

---

## Setup

### 1. Clone the framework

```bash
git clone https://github.com/rzsun/hybrid-coach.git
cd hybrid-coach
```

### 2. Create your personal data repo (`hybrid-coach-data`)

Keep your personal data, plans, and generated HTML run reports in a separate **private** GitHub repository (e.g. `hybrid-coach-data`):

1. Create a new private repository named `hybrid-coach-data` on GitHub and clone it alongside `hybrid-coach`:
   ```bash
   git clone https://github.com/<your-user>/hybrid-coach-data.git ../hybrid-coach-data
   mkdir -p ../hybrid-coach-data/data
   ```
2. Link it to `hybrid-coach` via a symlink or environment variable:
   ```bash
   # Option A: Symlink (recommended — works automatically with all scripts and agent skills)
   ln -s ../hybrid-coach-data/data data

   # Option B: Environment variable
   export HYBRID_COACH_DATA_DIR=/path/to/hybrid-coach-data/data
   ```

> `data/` is listed in `.gitignore`, so your personal files will never be committed to `hybrid-coach`.

### 3. Configure `data/config.json` and `data/profile.md`

Copy the starter templates into your data directory:

```bash
cp templates/config.example.json data/config.json
cp templates/profile.example.md data/profile.md
```

Edit `data/config.json` with your details:
- `athlete_name` & `timezone` (IANA timezone, e.g. `America/New_York`)
- `google.healthfit_drive_folder_id`: Google Drive folder ID where HealthFit exports `.fit` files
- `google.strength_sheet_id`: Google Sheet ID for your strength tracker
- `google.health_metrics_sheet_id`: Google Sheet ID for HealthFit's Health Metrics export
- `google.training_calendar_id`: Dedicated Google Calendar ID for daily training briefings
- `google.sync_drive_folder_id` *(optional)*: Google Drive folder ID for uploading `hybrid-coach-sync.tar.gz` (used for remote automation sync via GitHub Actions)
- `hr_zones_bpm`: Your Z1–Z4 upper bounds (Z5 is above `z4_max`)
- `commute_filter` *(optional)*: Bounding box & time window to tag commute runs separately from aerobic benchmarks
- `reports` *(optional)*: Configure static HTML report output and GitHub Pages publishing (a relative `repo_dir` like `../hybrid-coach-data` works both locally and in remote agent containers):
  ```json
  "reports": {
    "repo_dir": "../hybrid-coach-data",
    "github_repo": "<your-user>/hybrid-coach-data",
    "base_url": "https://<your-user>.github.io/hybrid-coach-data",
    "privacy_trim_start_m": 200,
    "privacy_trim_end_m": 200
  }
  ```

Edit `data/profile.md` with your training history, shoe rotation, HR zones, strength constraints, and current goal.

### 4. Commit your data repo (and optionally enable GitHub Pages)

Commit and push `data/config.json` and `data/profile.md` to `hybrid-coach-data`:

```bash
cd ../hybrid-coach-data
git add data/config.json data/profile.md
git commit -m "Initialize athlete config and profile"
git push -u origin main
cd ../hybrid-coach
```

*(Optional — for hosted run reports)* In your `hybrid-coach-data` repo on GitHub, go to **Settings → Pages**, set **Source** to **Deploy from a branch**, and select `main` / `/ (root)`. *(GitHub Pages on a private repo requires GitHub Pro/Team/Enterprise.)*

---

## Usage

Run all commands from the `hybrid-coach` repo root. Use `scripts/sync_all.py` as the single entrypoint for the full data sync and site generation pipeline:

```bash
# Run the full pipeline (runs, weather, run metrics, shoe mileage, strength, strength metrics, health, forecast, static site)
python3 scripts/sync_all.py

# Common flags
python3 scripts/sync_all.py --publish          # Also commit & push reports.repo_dir
python3 scripts/sync_all.py --skip-weather     # Skip Open-Meteo historical weather & forecast
python3 scripts/sync_all.py --skip-web         # Sync data only (skip web/generate.py)
python3 scripts/sync_all.py --push-bundle      # Also bundle & upload to Google Drive sync folder
python3 scripts/sync_all.py --only strength,strength_metrics  # Run a targeted subset of steps
python3 scripts/sync_all.py --dry-run          # Preview the exact commands without executing
```

You can also run individual scripts directly when needed:

```bash
python3 scripts/import_fit_files.py --from-gdrive  # Pull new .fit runs -> data/runs/activities.json + weekly_summary.csv
python3 scripts/augment_weather_hr.py              # Historical weather & normalized HR -> data/runs/runs_weather_normalized.{csv,json}
python3 scripts/compute_run_metrics.py             # Relative Effort, TRIMP, decoupling, routes -> data/runs/run_metrics.{json,csv}
python3 scripts/compute_shoe_mileage.py            # Per-shoe mileage & alerts -> data/shoes/summary.json
python3 scripts/shoes.py status                    # Manage shoe rotation (add, retire, set-default, assign, status)
python3 scripts/sync_strength.py                   # Bidirectionally sync strength tracker <-> data/strength/strength_log.json
python3 scripts/compute_strength_metrics.py        # Tiered INOL strength metrics -> data/strength/strength_metrics.json
python3 scripts/sync_health.py                     # Sync HealthFit health metrics -> data/health/health_metrics.json
python3 scripts/fetch_weather_forecast.py          # 7-day weather forecast & run feasibility -> data/weather/forecast.json
python3 web/generate.py [--publish]                # Generate static site & PWA
python3 scripts/push_sync_bundle.py                # Bundle generated data & site -> Google Drive
```

---

## Agent Skills & Automation

This repo ships with agent instructions and skills that work with Antigravity (or any compatible coding agent):

- **`AGENTS.md`**: Core rules, mode guardrails, and Google Workspace scope restrictions.
- **`.agents/skills/coaching-checkin/`**: Interactive coaching check-ins, weekly reviews, and training plan updates.
- **`.agents/skills/strength-sheet/`**: Inspecting and updating the Google Sheet strength tracker with double progression.
- **`.agents/skills/daily-briefing/`**: Upserting today's and tomorrow's `Hybrid Coach` all-day briefing events on Google Calendar.
- **`automations/daily_sync.md`**: Zero-touch scheduled runbook (recommended 3x daily) that syncs all data, regenerates reports, updates calendar briefings, and runs a full check-in on Sunday evenings.

### Remote Automation Sync (Google Drive → GitHub Actions)

If you run `automations/daily_sync.md` in a remote agent environment (e.g. Antigravity Remote) that blocks `git push`, set up Google Drive → GitHub Actions sync **before** scheduling the automation:

1. **Attach both repos to your remote project:** In your remote project settings (**Resources → Add Resource → GitHub repository**), attach both `hybrid-coach` and your personal data repo (`<your-user>/hybrid-coach-data`).
2. **Create a Drive sync folder** and set its folder ID as `google.sync_drive_folder_id` in `data/config.json` (then commit & push `data/config.json` to `hybrid-coach-data`).
3. **Create a GCP service account** with the **Google Drive API** enabled (free tier; no billing account required), generate a JSON key, and share the Drive sync folder with the service account email as **Viewer** (`reader`).
4. **Add GitHub Actions secrets** in `hybrid-coach-data` (**Settings → Secrets and variables → Actions**):
   - `GCP_SA_KEY`: Contents of the service account JSON key
   - `GDRIVE_SYNC_FOLDER_ID`: Your Drive sync folder ID
5. **Add the sync workflow** to `hybrid-coach-data` from the included template:
   ```bash
   mkdir -p ../hybrid-coach-data/.github/workflows
   cp templates/sync-from-gdrive.yml ../hybrid-coach-data/.github/workflows/sync-from-gdrive.yml
   ```
   Adjust the `cron` schedule in `sync-from-gdrive.yml` to run ~30 minutes after your daily automation, then commit and push it to `hybrid-coach-data`. The workflow authenticates with `drive.readonly` scope, downloads `hybrid-coach-sync.tar.gz`, validates tar member paths against an allowlist, extracts into the repo root, and commits/pushes changes using `GITHUB_TOKEN`.
6. **Verify end-to-end:** Run `python3 scripts/push_sync_bundle.py` locally, then trigger **Sync from Google Drive** manually via **Actions → Run workflow** in `hybrid-coach-data`.

When `google.sync_drive_folder_id` is configured, `automations/daily_sync.md` automatically runs `python3 scripts/push_sync_bundle.py`, which bundles only machine-generated files (`data/runs/`, `data/strength/`, `data/health/`, `data/weather/`, `data/briefings/`, `data/coaching/checkin_*.md`, plus `index.html`, `runs/`, `lifts/`, `checkins/`, `assets/`) so hand-edited files like `data/profile.md`, `data/config.json`, and active training plans are never overwritten.

### Scheduled Automation Prompt

Once setup is complete, use a prompt like the following when creating a recurring automation (e.g. 3x daily at 4:00 AM, 12:00 PM, and 8:00 PM in your local timezone), replacing `<workspace>` with the directory containing both repos:

```text
Scheduled training sync & coaching briefing for <workspace>/hybrid-coach.

In <workspace>/hybrid-coach:
1. Run `ln -sfn ../hybrid-coach-data/data data`, and run `git pull --rebase` in both `<workspace>/hybrid-coach-data` and `<workspace>/hybrid-coach` to pull the latest version of the repos and runbook.
2. Read `automations/daily_sync.md` (along with `AGENTS.md`, `data/config.json`, `data/profile.md`, and the active plan in `data/coaching/`) and execute every step in `automations/daily_sync.md` verbatim.
3. Summarize the results concisely for the user.
```
