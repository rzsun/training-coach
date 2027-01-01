#!/usr/bin/env python3
"""Sync the active Google Sheet strength tracker into data/strength/strength_log.json.

Reads the spreadsheet configured in data/config.json (`google.strength_sheet_id`)
via `gsheets`, parses all `Week of YYYY-MM-DD` 1-row-per-set blocks
(Lift | Wt | Tgt | Act | Coach | Notes), writes
data/strength/strength_log.json, and evaluates the weekly state machine:
  - IN_PROGRESS: current week's block is open and unlogged.
  - PREP_NEXT_WEEK: current/latest week is completed; apply double progression
    and append `Week of <next_monday>`.
  - MARK_SKIPPED_AND_PREP_THIS_WEEK: a past week's block was never logged; mark its
    header row Actual = `SKIPPED` and append `Week of <this_monday>` holding weights.

Usage:
  python3 scripts/sync_strength.py
"""

import argparse
from datetime import datetime, timedelta, timezone
import json
import re
import subprocess
import time
from zoneinfo import ZoneInfo

from config import STRENGTH_DIR, load_config

WEEK_OF_RE = re.compile(r"^(?:week\s+of\s+)?(\d{4}-\d{2}-\d{2})$", re.IGNORECASE)
WARMUP_RE = re.compile(r"\b(?:wu|warm(?:[- ]?up)?)\b", re.IGNORECASE)


def fetch_sheet_rows(spreadsheet_id: str, max_retries: int = 3) -> dict[str, list[list[str]]]:
    for attempt in range(max_retries):
        res = subprocess.run(
            ["gsheets", "readonly", "read-all", spreadsheet_id, "--json"],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            parts = re.split(r"(?m)^--- (.+?) ---\s*$", res.stdout)
            tabs: dict[str, list[list[str]]] = {}
            for i in range(1, len(parts), 2):
                tab_name = parts[i].strip()
                body = parts[i + 1].strip()
                tabs[tab_name] = json.loads(body) if body else []
            return tabs
        if "429" in res.stderr or "RATE_LIMIT_EXCEEDED" in res.stderr:
            if attempt < max_retries - 1:
                wait_sec = 25 * (attempt + 1)
                time.sleep(wait_sec)
                continue
        res.check_returncode()
    raise RuntimeError("Failed to fetch sheet rows after retries")


def parse_strength_rows(rows: list[list[str]], tab_name: str) -> list[dict]:
    sessions: list[dict] = []
    current_session: dict | None = None
    current_exercise = ""

    for row_idx, row in enumerate(rows, start=1):
        cells = [str(c).strip() for c in row] + [""] * max(0, 6 - len(row))
        c0, weight, target, actual, coach, notes = cells[:6]
        if not any(cells[:6]):
            continue
        if c0.lower() in ("lift", "exercise", "date / exercise", "week / exercise"):
            continue

        m = WEEK_OF_RE.match(c0)
        if m:
            week_date = m.group(1)
            is_skipped = (
                actual.strip().upper() == "SKIPPED"
                or "skipped" in coach.lower()
                or "skipped" in notes.lower()
            )
            current_session = {
                "tab": tab_name,
                "header_row": row_idx,
                "label": c0,
                "week_of": week_date,
                "coach": coach,
                "notes": notes,
                "status": "skipped" if is_skipped else "planned",
                "completed": False,
                "skipped": is_skipped,
                "sets": [],
            }
            sessions.append(current_session)
            current_exercise = ""
            continue

        if current_session is None:
            continue

        if c0:
            current_exercise = c0

        is_warmup = bool(WARMUP_RE.search(coach))
        if actual != "" and actual.strip().upper() != "SKIPPED":
            current_session["completed"] = True
            current_session["skipped"] = False
            current_session["status"] = "completed"

        current_session["sets"].append(
            {
                "row": row_idx,
                "exercise": current_exercise,
                "weight": weight,
                "target": target,
                "actual": actual,
                "coach": coach,
                "notes": notes,
                "is_warmup": is_warmup,
            }
        )

    return sessions


def monday_of_week(dt: datetime) -> str:
    mon = dt - timedelta(days=dt.weekday())
    return mon.strftime("%Y-%m-%d")


def evaluate_action(sessions: list[dict], today_local: datetime) -> dict:
    this_monday = monday_of_week(today_local)
    next_monday = (datetime.strptime(this_monday, "%Y-%m-%d") + timedelta(days=7)).strftime("%Y-%m-%d")

    if not sessions:
        return {"action": "PREP_INITIAL_WEEK", "target_week_of": this_monday}

    latest = sessions[-1]
    latest_week = latest["week_of"]

    if latest["status"] == "planned":
        if latest_week < this_monday:
            return {
                "action": "MARK_SKIPPED_AND_PREP_THIS_WEEK",
                "skip_tab": latest["tab"],
                "skip_row": latest["header_row"],
                "skip_cell": f"{latest['tab']}!D{latest['header_row']}",
                "skipped_week_of": latest_week,
                "target_week_of": this_monday,
                "bump_weights": False,
            }
        return {"action": "IN_PROGRESS", "current_week_of": latest_week}

    if latest["status"] == "completed":
        target = next_monday if latest_week >= this_monday else this_monday
        return {
            "action": "PREP_NEXT_WEEK",
            "completed_week_of": latest_week,
            "target_week_of": target,
            "bump_weights": True,
        }

    # Latest is already marked skipped
    if latest_week < this_monday:
        return {
            "action": "PREP_THIS_WEEK_HOLD_WEIGHTS",
            "target_week_of": this_monday,
            "bump_weights": False,
        }
    return {"action": "SKIPPED_THIS_WEEK", "current_week_of": latest_week}


def _escape_gsheets_cell(val: str) -> str:
    """Escape cell text for `gsheets mutate write` (comma-separated, pipe-delimited rows)."""
    return str(val or "").replace("\n", " ").replace("|", "/").replace(",", r"\,")


def _push_pwa_sessions_to_sheet(
    spreadsheet_id: str,
    local_sessions: list[dict],
    tabs: dict[str, list[list[str]]],
    force_push: bool = False,
    last_synced_utc: str = "",
) -> int:
    """Push any PWA-edited sessions from local strength_log.json back to Google Sheets."""
    dirty = [
        s for s in local_sessions
        if s.get("updated_by") == "pwa"
        and (force_push or not last_synced_utc or str(s.get("updated_at_utc") or "") > last_synced_utc)
    ]
    if not dirty:
        return 0

    pushed = 0
    # Push from bottom-most header_row upward so row insertions/deletions don't shift earlier targets
    for sess in sorted(dirty, key=lambda s: int(s.get("header_row") or 0), reverse=True):
        tab = sess.get("tab") or next(iter(tabs.keys()), "Sheet1")
        week_of = sess.get("week_of")
        if not week_of or tab not in tabs:
            continue

        live_sessions = parse_strength_rows(tabs[tab], tab)
        match = next((ls for ls in live_sessions if ls.get("week_of") == week_of), None)
        if not match:
            print(f"Warning: could not find Week of {week_of} in {tab}; skipping push.")
            continue

        header_row = int(match["header_row"])
        old_sets = match.get("sets") or []
        old_count = len(old_sets)
        new_sets = sess.get("sets") or []
        new_count = len(new_sets)
        delta = new_count - old_count

        if delta > 0:
            ins_start = header_row + old_count + 1
            ins_end = ins_start + delta - 1
            subprocess.run(
                ["gsheets", "mutate", "insert-rows", spreadsheet_id, "--range", f"{tab}!{ins_start}:{ins_end}"],
                check=True,
                capture_output=True,
                text=True,
            )
        elif delta < 0:
            del_start = header_row + new_count + 1
            del_end = header_row + old_count
            subprocess.run(
                ["gsheets", "mutate", "delete-rows", spreadsheet_id, "--range", f"{tab}!{del_start}:{del_end}"],
                check=True,
                capture_output=True,
                text=True,
            )

        rows_out: list[list[str]] = [
            [
                sess.get("label") or f"Week of {week_of}",
                "",
                "",
                "SKIPPED" if sess.get("skipped") else "",
                sess.get("coach") or "",
                sess.get("notes") or "",
            ]
        ]
        prev_ex = ""
        for st in new_sets:
            ex = str(st.get("exercise") or "").strip()
            ex_cell = ex if ex != prev_ex else ""
            prev_ex = ex
            rows_out.append([
                ex_cell,
                str(st.get("weight") or ""),
                str(st.get("target") or ""),
                str(st.get("actual") or ""),
                str(st.get("coach") or ""),
                str(st.get("notes") or ""),
            ])

        end_row = header_row + len(rows_out) - 1
        range_str = f"{tab}!A{header_row}:F{end_row}"
        payload = "|".join(",".join(_escape_gsheets_cell(c) for c in r) for r in rows_out)
        subprocess.run(
            ["gsheets", "mutate", "write", spreadsheet_id, range_str, payload],
            check=True,
            capture_output=True,
            text=True,
        )
        pushed += 1
        print(f"Pushed PWA edits for {sess.get('label') or week_of} -> {range_str}")

    return pushed


def main() -> None:
    cfg = load_config()
    default_sheet_id = cfg.get("google", {}).get("strength_sheet_id")
    tz = ZoneInfo(cfg.get("timezone", "America/New_York"))

    parser = argparse.ArgumentParser(description="Bidirectionally sync strength tracker with Google Sheets.")
    parser.add_argument("--spreadsheet-id", default=default_sheet_id)
    parser.add_argument("--push", action="store_true", help="Force push any PWA-edited sessions to Google Sheets")
    parser.add_argument("--no-push", action="store_true", help="Skip pushing local PWA edits before pulling")
    args = parser.parse_args()
    if not args.spreadsheet_id:
        parser.error("Provide --spreadsheet-id or set google.strength_sheet_id in data/config.json")

    out_path = STRENGTH_DIR / "strength_log.json"
    prev_data: dict = {}
    if out_path.exists():
        try:
            prev_data = json.loads(out_path.read_text())
        except (json.JSONDecodeError, OSError):
            prev_data = {}

    tabs = fetch_sheet_rows(args.spreadsheet_id)
    if not args.no_push and prev_data.get("sessions"):
        pushed = _push_pwa_sessions_to_sheet(
            args.spreadsheet_id,
            prev_data.get("sessions", []),
            tabs,
            force_push=args.push,
            last_synced_utc=str(prev_data.get("synced_at_utc") or ""),
        )
        if pushed > 0:
            tabs = fetch_sheet_rows(args.spreadsheet_id)

    all_sessions: list[dict] = []
    for tab_name, rows in tabs.items():
        all_sessions.extend(parse_strength_rows(rows, tab_name))

    all_sessions.sort(key=lambda s: (s["week_of"], s["header_row"]))
    today_local = datetime.now(tz)
    today_str = today_local.strftime("%Y-%m-%d")

    prev_completed_dates: dict[tuple[str, str], str] = {}
    for ps in prev_data.get("sessions", []):
        if ps.get("completed_date"):
            prev_completed_dates[(ps.get("tab", ""), ps.get("week_of", ""))] = ps["completed_date"]

    for s in all_sessions:
        key = (s["tab"], s["week_of"])
        if s["status"] == "completed":
            s["completed_date"] = prev_completed_dates.get(key, today_str)
        else:
            s["completed_date"] = None

    next_action = evaluate_action(all_sessions, today_local)

    out = {
        "spreadsheet_id": args.spreadsheet_id,
        "synced_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "next_action": next_action,
        "sessions": all_sessions,
    }
    out_path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")

    completed = sum(1 for s in all_sessions if s["status"] == "completed")
    skipped = sum(1 for s in all_sessions if s["status"] == "skipped")
    planned = sum(1 for s in all_sessions if s["status"] == "planned")
    print(
        f"Synced {out_path.name}: {len(all_sessions)} week(s) "
        f"({completed} completed, {skipped} skipped, {planned} planned)."
    )
    print(f"State: {json.dumps(next_action)}")


if __name__ == "__main__":
    main()
