#!/usr/bin/env python3
"""Sync HealthFit's Google Sheet health metrics export into data/health/health_metrics.json.

Reads the spreadsheet configured in data/config.json (`google.health_metrics_sheet_id`)
via `gsheets`, normalizes dates (ISO YYYY-MM-DD, sorted newest-first) and numeric
values across all exported tabs (Daily Metrics, Weight, Sleep, Nutrition, Mindfulness,
Blood Sugar, Blood Pressure, Women's Health, etc.), and writes a coach-ready JSON
snapshot with 7-day and 28-day rolling summaries.

Usage:
  python3 scripts/sync_health.py
"""

import argparse
from datetime import datetime, timedelta, timezone
import json
import re
import subprocess
import time
from typing import Any

from config import HEALTH_DIR, load_config

NUM_RE = re.compile(r"^\s*([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*(.*?)\s*$")
DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%Y/%m/%d")
KG_TO_LB = 2.2046226218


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


def slugify(text: str) -> str:
    s = text.strip().lower()
    s = s.replace("₂", "2").replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_")


def parse_date(raw: str) -> str | None:
    s = raw.strip()
    if not s:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return s


def parse_value(raw: str) -> tuple[Any, str | None]:
    """Return (parsed_value, unit_or_none) for a cell string."""
    s = raw.strip()
    if not s:
        return None, None
    # Keep clock times / durations like "7:30" or "23:15" as strings.
    if ":" in s:
        return s, None
    m = NUM_RE.match(s)
    if m:
        num_str = m.group(1).replace(",", "")
        unit = m.group(2).strip() or None
        val: int | float = float(num_str)
        if val.is_integer() and "." not in num_str:
            val = int(val)
        return val, unit
    return s, None


def normalize_headers(raw_headers: list[str]) -> list[str]:
    """Convert raw sheet headers to unique snake_case keys.

    HealthFit repeats `Data Source` after each metric column (e.g. Weight, Data Source,
    Fat, Data Source). Attach each `Data Source` column to its preceding metric.
    """
    keys: list[str] = []
    seen: dict[str, int] = {}
    last_metric = ""
    for h in raw_headers:
        base = slugify(h)
        if not base:
            base = f"col_{len(keys)}"
        if base == "data_source" and last_metric:
            key = f"{last_metric}_source"
        else:
            key = base
            if base not in ("date", "time"):
                last_metric = base
        if key in seen:
            seen[key] += 1
            key = f"{key}_{seen[key]}"
        else:
            seen[key] = 1
        keys.append(key)
    return keys


def parse_tab(rows: list[list[str]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Parse a HealthFit tab into newest-first records and a map of detected units."""
    if len(rows) < 2:
        return [], {}
    keys = normalize_headers(rows[0])
    records: list[dict[str, Any]] = []
    units: dict[str, str] = {}

    for row in rows[1:]:
        if not any(str(c).strip() for c in row):
            continue
        rec: dict[str, Any] = {}
        for idx, key in enumerate(keys):
            raw = str(row[idx]).strip() if idx < len(row) else ""
            if not raw:
                continue
            if key == "date":
                iso = parse_date(raw)
                if iso:
                    rec["date"] = iso
                continue
            if key == "time" or key.endswith("_source"):
                rec[key] = raw
                continue
            val, unit = parse_value(raw)
            if val is not None:
                rec[key] = val
                if unit and key not in units:
                    units[key] = unit
        if rec:
            records.append(rec)

    records.sort(key=lambda r: (r.get("date", ""), r.get("time", "")), reverse=True)
    return records, units


def rolling_averages(
    records: list[dict[str, Any]], anchor_date: str, days: int
) -> dict[str, Any]:
    """Compute averages for numeric fields over the inclusive [anchor - days + 1, anchor] window."""
    anchor = datetime.strptime(anchor_date, "%Y-%m-%d")
    cutoff = (anchor - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    window = [r for r in records if cutoff <= r.get("date", "") <= anchor_date]
    buckets: dict[str, list[float]] = {}
    for r in window:
        for k, v in r.items():
            if k in ("date", "time") or k.endswith("_source"):
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                buckets.setdefault(k, []).append(float(v))
    stats: dict[str, Any] = {"days_logged": len(window)}
    for k, vals in sorted(buckets.items()):
        stats[k] = round(sum(vals) / len(vals), 2)
    return stats


def build_summary(tabs_data: dict[str, list[dict[str, Any]]], units: dict[str, dict[str, str]]) -> dict[str, Any]:
    populated_tabs = [name for name, recs in tabs_data.items() if recs]
    all_dates = [
        recs[0]["date"]
        for recs in tabs_data.values()
        if recs and isinstance(recs[0].get("date"), str)
    ]
    latest_date = max(all_dates) if all_dates else None

    summary: dict[str, Any] = {
        "populated_tabs": populated_tabs,
        "latest_date": latest_date,
    }

    daily = tabs_data.get("daily_metrics", [])
    if daily and daily[0].get("date"):
        anchor = daily[0]["date"]
        summary["daily_metrics_latest"] = daily[0]
        summary["daily_metrics_7d_avg"] = rolling_averages(daily, anchor, 7)
        summary["daily_metrics_28d_avg"] = rolling_averages(daily, anchor, 28)

    weight = tabs_data.get("weight", [])
    if weight:
        latest_w = dict(weight[0])
        w_val = latest_w.get("weight")
        w_unit = units.get("weight", {}).get("weight", "").lower()
        if isinstance(w_val, (int, float)):
            if w_unit == "kg":
                latest_w["weight_kg"] = round(float(w_val), 2)
                latest_w["weight_lb"] = round(float(w_val) * KG_TO_LB, 1)
            elif w_unit in ("lb", "lbs"):
                latest_w["weight_lb"] = round(float(w_val), 1)
                latest_w["weight_kg"] = round(float(w_val) / KG_TO_LB, 2)
        summary["latest_weight"] = latest_w

    sleep = tabs_data.get("sleep", [])
    if sleep and sleep[0].get("date"):
        anchor = sleep[0]["date"]
        summary["sleep_latest"] = sleep[0]
        summary["sleep_7d_avg"] = rolling_averages(sleep, anchor, 7)

    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync HealthFit Health Metrics Google Sheet to local JSON.")
    parser.add_argument("--spreadsheet-id", help="Override google.health_metrics_sheet_id from data/config.json")
    args = parser.parse_args()

    cfg = load_config()
    spreadsheet_id = args.spreadsheet_id or cfg.get("google", {}).get("health_metrics_sheet_id")
    if not spreadsheet_id:
        raise SystemExit(
            "Missing google.health_metrics_sheet_id in data/config.json (or pass --spreadsheet-id)."
        )

    raw_tabs = fetch_sheet_rows(spreadsheet_id)
    tabs_data: dict[str, list[dict[str, Any]]] = {}
    units: dict[str, dict[str, str]] = {}
    for tab_name, rows in raw_tabs.items():
        key = slugify(tab_name)
        recs, tab_units = parse_tab(rows)
        tabs_data[key] = recs
        if tab_units:
            units[key] = tab_units

    summary = build_summary(tabs_data, units)
    payload = {
        "synced_at": datetime.now(timezone.utc).isoformat(),
        "spreadsheet_id": spreadsheet_id,
        "summary": summary,
        "units": units,
        "tabs": tabs_data,
    }

    HEALTH_DIR.mkdir(parents=True, exist_ok=True)
    out_path = HEALTH_DIR / "health_metrics.json"
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print(
        f"Synced {out_path} | populated_tabs={summary['populated_tabs']} "
        f"| latest_date={summary['latest_date']}"
    )


if __name__ == "__main__":
    main()
