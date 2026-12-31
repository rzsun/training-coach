#!/usr/bin/env python3
"""Package machine-generated training data and static run reports into a
tarball in a temporary directory and upload/update it in Google Drive.

Designed for unattended remote automations that cannot push directly to GitHub:
a GitHub Actions workflow in the data repository can pull the tarball from the
configured Drive folder (via a read-only, folder-scoped service account) and
commit any changes to git.

Only machine-generated paths are included in the bundle so hand-edited files
(data/profile.md, data/config.json, active training plans) are never clobbered:
  - data/runs/, data/strength/, data/health/, data/weather/, data/briefings/
  - data/coaching/checkin_*.md (automated Sunday evening check-ins)
  - index.html, runs/, lifts/, checkins/, assets/ (from reports.repo_dir, if present)

Usage:
    python3 scripts/push_sync_bundle.py
    python3 scripts/push_sync_bundle.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from config import DATA_DIR, ROOT_DIR, load_config

DEFAULT_BUNDLE_NAME = "training-coach-sync.tar.gz"


def _resolve_reports_dir(cfg: dict) -> Path | None:
    repo_dir = cfg.get("reports", {}).get("repo_dir")
    if repo_dir:
        p = Path(repo_dir)
        if not p.is_absolute():
            p = (ROOT_DIR / p).resolve()
        if p.exists():
            return p
    if (DATA_DIR.parent / ".git").exists() and (DATA_DIR.parent / "runs").exists():
        return DATA_DIR.parent
    if (ROOT_DIR.parent / "training-coach-data").exists():
        return ROOT_DIR.parent / "training-coach-data"
    return None


def _collect_paths(cfg: dict) -> list[tuple[Path, str]]:
    """Return list of (source_path, archive_arcname) pairs to bundle."""
    items: list[tuple[Path, str]] = []

    for sub in ("runs", "strength", "health", "weather", "briefings"):
        src = DATA_DIR / sub
        if src.exists():
            items.append((src, f"data/{sub}"))

    coaching_dir = DATA_DIR / "coaching"
    if coaching_dir.exists():
        for checkin in sorted(coaching_dir.glob("checkin_*.md")):
            items.append((checkin, f"data/coaching/{checkin.name}"))

    reports_dir = _resolve_reports_dir(cfg)
    if reports_dir is not None:
        for name in ("index.html", "runs", "lifts", "checkins", "assets"):
            src = reports_dir / name
            if src.exists():
                items.append((src, name))

    return items


def _find_existing_file_id(folder_id: str, filename: str) -> str | None:
    """Return the Drive file ID if filename already exists in folder_id."""
    res = subprocess.run(
        ["gdrive", "readonly", "ls", folder_id, "--json"],
        capture_output=True,
        text=True,
        check=True,
    )
    payload = json.loads(res.stdout or "[]")
    files = payload.get("files", payload) if isinstance(payload, dict) else payload
    if not isinstance(files, list):
        return None
    for entry in files:
        if isinstance(entry, dict) and entry.get("name") == filename:
            return entry.get("id")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Bundle generated training data & reports and upload to Google Drive.")
    parser.add_argument("--dry-run", action="store_true", help="List bundled paths without uploading to Drive.")
    args = parser.parse_args()

    cfg = load_config()
    google_cfg = cfg.get("google", {})
    folder_id = google_cfg.get("sync_drive_folder_id")
    bundle_name = google_cfg.get("sync_bundle_name", DEFAULT_BUNDLE_NAME)

    if not folder_id and not args.dry_run:
        print("Error: google.sync_drive_folder_id is not configured in data/config.json.", file=sys.stderr)
        return 1

    items = _collect_paths(cfg)
    if not items:
        print("Nothing to bundle.", file=sys.stderr)
        return 1

    if args.dry_run:
        print(f"Dry run — would bundle {len(items)} top-level entries into {bundle_name}:")
        for src, arcname in items:
            print(f"  {arcname}  <-  {src}")
        print(f"Target Drive folder ID: {folder_id or '(not configured)'}")
        return 0

    with tempfile.TemporaryDirectory(prefix="training-coach-sync-") as tmpdir:
        tar_path = Path(tmpdir) / bundle_name
        with tarfile.open(tar_path, "w:gz") as tf:
            for src, arcname in items:
                tf.add(src, arcname=arcname)

        size_kb = tar_path.stat().st_size / 1024
        print(f"Created {tar_path.name} ({size_kb:.1f} KB, {len(items)} entries)")

        existing_id = _find_existing_file_id(folder_id, bundle_name)
        if existing_id:
            print(f"Updating existing Drive file {existing_id}...")
            subprocess.run(
                ["gdrive", "mutate", "update", existing_id, str(tar_path)],
                check=True,
            )
            print(f"Updated {bundle_name} (ID: {existing_id}) in folder {folder_id}.")
        else:
            print(f"Uploading new Drive file to folder {folder_id}...")
            subprocess.run(
                ["gdrive", "mutate", "upload", str(tar_path), "--parent", folder_id],
                check=True,
            )
            print(f"Uploaded {bundle_name} to folder {folder_id}.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
