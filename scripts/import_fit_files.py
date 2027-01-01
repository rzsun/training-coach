#!/usr/bin/env python3
"""Import running workouts from HealthFit .fit files (local or Google Drive).

Parses binary Garmin/Apple Watch FIT files (pure Python, zero external deps),
deduplicates against data/runs/activities.json by UTC start timestamp (±120s),
merges new activities into data/runs/activities.json, and regenerates
data/runs/weekly_summary.csv.

Usage:
  # Import local .fit file(s) or a directory
  python3 scripts/import_fit_files.py /path/to/run.fit
  python3 scripts/import_fit_files.py /path/to/fit_dir --dry-run

  # Pull new running .fit files directly from Google Drive HealthFit/ folder
  python3 scripts/import_fit_files.py --from-gdrive
  python3 scripts/import_fit_files.py --from-gdrive --since 2026-12-01 --dry-run
"""

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import struct
import subprocess
import tempfile
from zoneinfo import ZoneInfo

from config import RUNS_DIR, is_commute_run, load_config
from run_metrics import DEFAULT_HR_ZONES
from run_metrics.decoupling import summarize_half_splits
from run_metrics.relative_effort import bucket_hr_samples

SEMICIRCLE_TO_DEG = 180.0 / (2**31)
FIT_EPOCH = datetime(1989, 12, 31, 0, 0, 0, tzinfo=timezone.utc)
DEDUP_WINDOW_SEC = 120

# FIT base type -> (struct format char, invalid sentinel value or None)
BASE_TYPE_FMT: dict[int, tuple[str, int | None]] = {
    0: ("B", 0xFF),          # enum
    1: ("b", 0x7F),          # sint8
    2: ("B", 0xFF),          # uint8
    3: ("h", 0x7FFF),        # sint16
    4: ("H", 0xFFFF),        # uint16
    5: ("i", 0x7FFFFFFF),    # sint32
    6: ("I", 0xFFFFFFFF),    # uint32
    8: ("f", None),          # float32
    9: ("d", None),          # float64
    10: ("B", 0),            # uint8z
    11: ("H", 0),            # uint16z
    12: ("I", 0),            # uint32z
    13: ("B", 0xFF),         # byte
}

FIT_SPORT_MAP = {
    1: "Run",
    2: "Ride",
    11: "Walk",
    17: "Hike",
}

HEALTHFIT_FILENAME_RE = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2})-(?P<time>\d{6})-(?P<sport>[^-]+)-.*\.fit$",
    re.IGNORECASE,
)


def _decode_field(raw: bytes, pos: int, size: int, base_type: int, endian: str):
    bt = base_type & 0x1F
    if bt == 7:  # string
        return raw[pos : pos + size].split(b"\x00", 1)[0].decode("utf-8", errors="replace")
    spec = BASE_TYPE_FMT.get(bt)
    if spec is None:
        return None
    fmt, invalid = spec
    if size != struct.calcsize(fmt):
        return None
    val = struct.unpack_from(f"{endian}{fmt}", raw, pos)[0]
    if invalid is not None and val == invalid:
        return None
    return val


def _default_activity_name(act_type: str, local_dt: datetime, sub_sport: int | None) -> str:
    if act_type == "Run" and sub_sport == 1:
        return "Treadmill Run"
    hr = local_dt.hour
    if hr < 11:
        tod = "Morning"
    elif hr < 14:
        tod = "Lunch"
    elif hr < 17:
        tod = "Afternoon"
    elif hr < 21:
        tod = "Evening"
    else:
        tod = "Night"
    return f"{tod} {act_type}"


def _compute_mile_splits(
    records: list[tuple[int, float, int | None, float | None]],
) -> list[dict[str, float | int | None]] | None:
    """Compute per-mile splits from (timestamp_s, dist_m, hr_bpm, alt_m) records."""
    if len(records) < 2:
        return None
    MILE_M = 1609.344
    splits: list[dict[str, float | int | None]] = []
    cur_mile = 1
    b_dist = 0.0
    b_time = 0.0
    b_hrs: list[int] = []
    b_start_alt: float | None = None
    b_end_alt: float | None = None

    def flush(mile_idx: int, dist_m: float, moving_s: float, hrs: list[int], s_alt: float | None, e_alt: float | None) -> None:
        dist_mi = dist_m / MILE_M
        if dist_mi < 0.08 or moving_s <= 0:
            return
        pace = (moving_s / 60.0) / dist_mi
        elev = round(e_alt - s_alt, 1) if (s_alt is not None and e_alt is not None) else None
        splits.append({
            "mile": mile_idx,
            "distance_mi": round(dist_mi, 2),
            "moving_s": round(moving_s, 1),
            "pace_min_per_mi": round(pace, 2),
            "avg_hr": round(sum(hrs) / len(hrs), 1) if hrs else None,
            "elev_diff_m": elev,
        })

    prev_ts, prev_d, _, prev_alt = records[0]
    b_start_alt = prev_alt
    b_end_alt = prev_alt

    for ts, d, hr, alt in records[1:]:
        dt = ts - prev_ts
        dd = d - prev_d
        if dt > 0 and dt <= 30 and dd >= 0:
            # Handle crossing a mile boundary cleanly
            target = cur_mile * MILE_M
            if d >= target and prev_d < target and dd > 0:
                frac = (target - prev_d) / dd
                dt1 = dt * frac
                dd1 = target - prev_d
                mid_alt = (prev_alt + (alt - prev_alt) * frac) if (prev_alt is not None and alt is not None) else alt
                b_dist += dd1
                b_time += dt1
                if hr is not None:
                    b_hrs.append(hr)
                if mid_alt is not None:
                    b_end_alt = mid_alt
                flush(cur_mile, b_dist, b_time, b_hrs, b_start_alt, b_end_alt)
                cur_mile += 1
                b_dist = d - target
                b_time = dt - dt1
                b_hrs = [hr] if hr is not None else []
                b_start_alt = mid_alt
                b_end_alt = alt
            else:
                b_dist += dd
                b_time += dt
                if hr is not None:
                    b_hrs.append(hr)
                if alt is not None:
                    if b_start_alt is None:
                        b_start_alt = alt
                    b_end_alt = alt
        prev_ts, prev_d, prev_alt = ts, d, alt

    flush(cur_mile, b_dist, b_time, b_hrs, b_start_alt, b_end_alt)
    return splits or None


def _compute_timeseries(
    records: list[tuple[int, float, float | None, int | None, float | None]],
    max_points: int = 180,
) -> list[list[float | int | None]] | None:
    """Build a downsampled, lightly smoothed distance-indexed timeseries.

    Returns a list of [dist_mi, pace_min_per_mi, hr_bpm, elev_ft] points.
    """
    if len(records) < 4:
        return None
    MILE_M = 1609.344
    M_TO_FT = 3.280839895

    max_dist_m = max(r[1] for r in records)
    if max_dist_m < 100.0:
        return None

    num_bins = min(max_points, max(20, int(max_dist_m / 30.0)))
    bin_size = max_dist_m / num_bins

    bin_spd: list[list[float]] = [[] for _ in range(num_bins)]
    bin_hr: list[list[int]] = [[] for _ in range(num_bins)]
    bin_alt: list[list[float]] = [[] for _ in range(num_bins)]

    for _ts, dist_m, spd, hr, alt in records:
        idx = int(dist_m / bin_size)
        if idx >= num_bins:
            idx = num_bins - 1
        elif idx < 0:
            idx = 0
        if spd is not None and 0.8 <= spd <= 8.5:
            bin_spd[idx].append(spd)
        if hr is not None and 30 <= hr <= 240:
            bin_hr[idx].append(hr)
        if alt is not None:
            bin_alt[idx].append(alt)

    raw_pace: list[float | None] = []
    raw_hr: list[float | None] = []
    raw_elev: list[float | None] = []
    dists_mi: list[float] = []

    for i in range(num_bins):
        dist_mi = ((i + 0.5) * bin_size) / MILE_M
        dists_mi.append(round(dist_mi, 3 if max_dist_m < MILE_M else 2))
        if bin_spd[i]:
            avg_spd = sum(bin_spd[i]) / len(bin_spd[i])
            pace = 1609.344 / (avg_spd * 60.0)
            raw_pace.append(min(20.0, max(3.5, pace)))
        else:
            raw_pace.append(None)
        raw_hr.append((sum(bin_hr[i]) / len(bin_hr[i])) if bin_hr[i] else None)
        raw_elev.append(((sum(bin_alt[i]) / len(bin_alt[i])) * M_TO_FT) if bin_alt[i] else None)

    def smooth(vals: list[float | None]) -> list[float | None]:
        out: list[float | None] = []
        n = len(vals)
        for i in range(n):
            v = vals[i]
            if v is None:
                out.append(None)
                continue
            acc = v * 0.5
            w = 0.5
            if i > 0 and vals[i - 1] is not None:
                acc += float(vals[i - 1]) * 0.25
                w += 0.25
            if i + 1 < n and vals[i + 1] is not None:
                acc += float(vals[i + 1]) * 0.25
                w += 0.25
            out.append(acc / w)
        return out

    sm_pace = smooth(raw_pace)
    sm_hr = smooth(raw_hr)
    sm_elev = smooth(raw_elev)

    points: list[list[float | int | None]] = []
    valid_pace = 0
    valid_hr = 0
    for i in range(num_bins):
        p = round(sm_pace[i], 2) if sm_pace[i] is not None else None
        h = int(round(sm_hr[i])) if sm_hr[i] is not None else None
        e = int(round(sm_elev[i])) if sm_elev[i] is not None else None
        if p is not None:
            valid_pace += 1
        if h is not None:
            valid_hr += 1
        if p is not None or h is not None:
            points.append([dists_mi[i], p, h, e])

    if valid_pace < 2 and valid_hr < 2:
        return None
    return points


def parse_fit_activity(raw: bytes, filename: str, local_tz: ZoneInfo) -> dict | None:
    """Parse a binary FIT file into a Strava-compatible activity dict."""
    if len(raw) < 14:
        return None
    header_size = raw[0]
    if header_size < 12 or raw[8:12] != b".FIT":
        return None
    data_size = struct.unpack_from("<I", raw, 4)[0]
    pos = header_size
    end = min(len(raw), header_size + data_size)

    local_defs: dict[int, tuple[int, str, list[tuple[int, int, int]], int]] = {}
    session: dict[int, int | float | str] | None = None
    first_gps: list[float] | None = None
    gps_points: list[list[float]] = []
    hr_samples: list[int] = []
    pwr_samples: list[int] = []
    cad_samples: list[float] = []
    split_samples: list[tuple[float, float, float]] = []
    mile_records: list[tuple[int, float, int | None, float | None]] = []
    ts_records: list[tuple[int, float, float | None, int | None, float | None]] = []
    prev_ts: int | None = None
    prev_dist_m: float | None = None

    while pos < end:
        rh = raw[pos]
        pos += 1
        if rh & 0x80:
            local_num = (rh >> 5) & 0x03
            is_def = False
            has_dev = False
        else:
            is_def = bool(rh & 0x40)
            has_dev = bool(rh & 0x20)
            local_num = rh & 0x0F

        if is_def:
            if pos + 5 > end:
                break
            arch = raw[pos + 1]
            endian = "<" if arch == 0 else ">"
            gmsg = struct.unpack_from(f"{endian}H", raw, pos + 2)[0]
            nfields = raw[pos + 4]
            pos += 5
            fields: list[tuple[int, int, int]] = []
            for _ in range(nfields):
                if pos + 3 > end:
                    break
                fields.append((raw[pos], raw[pos + 1], raw[pos + 2]))
                pos += 3
            dev_bytes = 0
            if has_dev:
                if pos >= end:
                    break
                ndev = raw[pos]
                pos += 1
                for _ in range(ndev):
                    if pos + 3 > end:
                        break
                    dev_bytes += raw[pos + 1]
                    pos += 3
            local_defs[local_num] = (gmsg, endian, fields, dev_bytes)
        else:
            defn = local_defs.get(local_num)
            if defn is None:
                break
            gmsg, endian, fields, dev_bytes = defn
            rec_len = sum(sz for _, sz, _ in fields) + dev_bytes
            if pos + rec_len > end:
                break

            if gmsg in (18, 20):
                rec: dict[int, int | float | str] = {}
                fpos = pos
                for fnum, fsize, btype in fields:
                    val = _decode_field(raw, fpos, fsize, btype, endian)
                    if val is not None:
                        rec[fnum] = val
                    fpos += fsize

                if gmsg == 18:
                    session = rec
                elif gmsg == 20:
                    if 0 in rec and 1 in rec:
                        lat_r, lng_r = int(rec[0]), int(rec[1])
                        if lat_r != 0 or lng_r != 0:
                            lat = round(lat_r * SEMICIRCLE_TO_DEG, 6)
                            lng = round(lng_r * SEMICIRCLE_TO_DEG, 6)
                            if -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0:
                                if first_gps is None:
                                    first_gps = [lat, lng]
                                gps_points.append([round(lat, 5), round(lng, 5)])
                    if 3 in rec:
                        hr_samples.append(int(rec[3]))
                    if 4 in rec and int(rec[4]) > 0:
                        frac = (int(rec[53]) / 128.0) if 53 in rec else 0.0
                        cad_samples.append((int(rec[4]) + frac) * 2.0)
                    if 7 in rec and int(rec[7]) > 0:
                        pwr_samples.append(int(rec[7]))

                    # Collect (timestamp_s, speed_mps, hr_bpm) for half-split decoupling
                    ts_val = int(rec[253]) if 253 in rec else None
                    dist_val = int(rec[5]) / 100.0 if 5 in rec else None
                    spd_val: float | None = None
                    if 73 in rec:
                        spd_val = int(rec[73]) / 1000.0
                    elif 6 in rec:
                        spd_val = int(rec[6]) / 1000.0
                    elif ts_val is not None and dist_val is not None and prev_ts is not None and prev_dist_m is not None:
                        dt = ts_val - prev_ts
                        if dt > 0:
                            spd_val = max(0.0, (dist_val - prev_dist_m) / dt)
                    if ts_val is not None and spd_val is not None and 3 in rec:
                        split_samples.append((float(ts_val), spd_val, float(rec[3])))
                    if ts_val is not None and dist_val is not None:
                        alt_val: float | None = None
                        if 78 in rec:
                            alt_val = int(rec[78]) / 5.0 - 500.0
                        elif 2 in rec:
                            alt_val = int(rec[2]) / 5.0 - 500.0
                        hr_v = int(rec[3]) if 3 in rec else None
                        mile_records.append((ts_val, dist_val, hr_v, alt_val))
                        ts_records.append((ts_val, dist_val, spd_val, hr_v, alt_val))
                    if ts_val is not None:
                        prev_ts = ts_val
                    if dist_val is not None:
                        prev_dist_m = dist_val

            pos += rec_len

    if session is None or 2 not in session:
        return None

    start_utc = FIT_EPOCH + timedelta(seconds=int(session[2]))
    start_local = start_utc.astimezone(local_tz)
    offset_sec = start_local.utcoffset().total_seconds() if start_local.utcoffset() else 0.0

    sport_code = int(session.get(5, 0))
    sub_sport = int(session[6]) if 6 in session else None
    act_type = FIT_SPORT_MAP.get(sport_code, "Workout")

    if first_gps is None and 3 in session and 4 in session:
        lat_r, lng_r = int(session[3]), int(session[4])
        if lat_r != 0 or lng_r != 0:
            lat = round(lat_r * SEMICIRCLE_TO_DEG, 6)
            lng = round(lng_r * SEMICIRCLE_TO_DEG, 6)
            if -90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0:
                first_gps = [lat, lng]

    dist_m = round(int(session[9]) / 100.0, 1) if 9 in session else 0.0
    elapsed_s = int(round(int(session[7]) / 1000.0)) if 7 in session else 0
    moving_s = int(round(int(session[8]) / 1000.0)) if 8 in session else elapsed_s
    elev_m = float(session[22]) if 22 in session else 0.0

    if 124 in session:
        avg_speed = round(int(session[124]) / 1000.0, 3)
    elif 14 in session:
        avg_speed = round(int(session[14]) / 1000.0, 3)
    elif moving_s > 0:
        avg_speed = round(dist_m / moving_s, 3)
    else:
        avg_speed = None

    if 125 in session:
        max_speed = round(int(session[125]) / 1000.0, 3)
    elif 15 in session:
        max_speed = round(int(session[15]) / 1000.0, 3)
    else:
        max_speed = None

    if hr_samples:
        avg_hr: float | None = round(sum(hr_samples) / len(hr_samples), 1)
    elif 16 in session:
        avg_hr = float(session[16])
    else:
        avg_hr = None

    if 17 in session:
        max_hr: float | None = float(session[17])
    elif hr_samples:
        max_hr = float(max(hr_samples))
    else:
        max_hr = None

    if pwr_samples:
        avg_watts: float | None = round(sum(pwr_samples) / len(pwr_samples), 1)
    elif 20 in session:
        avg_watts = float(session[20])
    else:
        avg_watts = None

    if cad_samples:
        avg_cadence_spm: float | None = round(sum(cad_samples) / len(cad_samples), 1)
    elif 18 in session and int(session[18]) > 0:
        avg_cadence_spm = round(float(session[18]) * 2.0, 1)
    else:
        avg_cadence_spm = None

    avg_stride_m: float | None = None
    if avg_speed and avg_cadence_spm and avg_cadence_spm > 0:
        avg_stride_m = round((avg_speed * 60.0) / avg_cadence_spm, 2)

    max_watts = int(session[21]) if 21 in session else (max(pwr_samples) if pwr_samples else None)
    weighted_watts = (
        int(session[34])
        if 34 in session
        else (int(round(avg_watts)) if avg_watts is not None else None)
    )

    local_hour = start_local.hour + start_local.minute / 60.0
    is_commute = is_commute_run(first_gps, local_hour)

    # Deterministic synthetic ID (900B + UTC epoch seconds) — never collides with Strava IDs
    act_id = 900_000_000_000 + int(start_utc.timestamp())

    hr_zone_seconds: dict[str, float] | None = None
    if hr_samples:
        zones = dict(DEFAULT_HR_ZONES)
        zones.update(load_config().get("hr_zones_bpm") or {})
        hr_zone_seconds = bucket_hr_samples(hr_samples, zones, moving_time_s=moving_s)

    half_splits = summarize_half_splits(split_samples) if split_samples else None
    mile_splits = _compute_mile_splits(mile_records) if mile_records else None
    timeseries = _compute_timeseries(ts_records) if ts_records else None

    gps_track: list[list[float]] | None = None
    if len(gps_points) >= 2:
        max_pts = 250
        if len(gps_points) > max_pts:
            step = (len(gps_points) - 1) / (max_pts - 1)
            gps_track = [gps_points[int(round(i * step))] for i in range(max_pts)]
        else:
            gps_track = gps_points

    return {
        "id": act_id,
        "id_str": str(act_id),
        "name": _default_activity_name(act_type, start_local, sub_sport),
        "distance": dist_m,
        "moving_time": moving_s,
        "elapsed_time": elapsed_s,
        "total_elevation_gain": elev_m,
        "type": act_type,
        "sport_type": act_type,
        "start_date": start_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "start_date_local": start_local.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "timezone": f"(GMT{int(offset_sec // 3600):+03d}:00) {local_tz.key}",
        "utc_offset": offset_sec,
        "commute": is_commute,
        "gear_id": None,
        "gear_name": None,
        "start_latlng": first_gps,
        "average_speed": avg_speed,
        "max_speed": max_speed,
        "average_watts": avg_watts,
        "max_watts": max_watts,
        "weighted_average_watts": weighted_watts,
        "average_cadence": avg_cadence_spm,
        "average_stride_length_m": avg_stride_m,
        "has_heartrate": avg_hr is not None,
        "average_heartrate": avg_hr,
        "max_heartrate": max_hr,
        "hr_zone_seconds": hr_zone_seconds,
        "half_splits": half_splits,
        "mile_splits": mile_splits,
        "timeseries": timeseries,
        "gps_track": gps_track,
        "source": "healthfit_fit",
        "source_file": filename,
    }


def _parse_iso_epoch(ts_str: str | None) -> float | None:
    if not ts_str:
        return None
    try:
        return datetime.strptime(ts_str[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def _is_duplicate(candidate_epoch: float, existing_epochs: list[float], window_sec: int = DEDUP_WINDOW_SEC) -> bool:
    return any(abs(candidate_epoch - e) <= window_sec for e in existing_epochs)


def list_gdrive_candidates(
    folder_id: str,
    since_date: str | None,
    all_sports: bool,
    existing_local_epochs: list[float],
    include_existing: bool = False,
) -> list[dict]:
    """List HealthFit .fit files in Google Drive and pre-filter before downloading."""
    cmd = ["gdrive", "readonly", "ls", folder_id, "--max", "0", "--json"]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    files = json.loads(res.stdout) if res.stdout.strip() else []

    candidates: list[dict] = []
    for f in files:
        name = f.get("name", "")
        if not name.lower().endswith(".fit"):
            continue
        m = HEALTHFIT_FILENAME_RE.match(name)
        if m:
            fdate = m.group("date")
            ftime = m.group("time")
            fsport = m.group("sport").lower()
            if since_date and fdate < since_date:
                continue
            if not all_sports and "running" not in fsport:
                continue
            if not include_existing:
                # Pre-check filename local timestamp against existing local timestamps (±300s)
                try:
                    local_dt = datetime.strptime(f"{fdate}T{ftime}", "%Y-%m-%dT%H%M%S").replace(tzinfo=timezone.utc)
                    if _is_duplicate(local_dt.timestamp(), existing_local_epochs, window_sec=300):
                        continue
                except ValueError:
                    pass
        candidates.append(f)

    candidates.sort(key=lambda x: x.get("name", ""))
    return candidates


def download_gdrive_file(file_id: str, out_path: Path, retries: int = 3) -> None:
    import time

    for attempt in range(retries):
        res = subprocess.run(
            ["gdrive", "readonly", "download", file_id, "--out", str(out_path)],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0:
            return
        if attempt + 1 < retries:
            time.sleep(1.5 * (attempt + 1))
        else:
            raise subprocess.CalledProcessError(res.returncode, res.args, output=res.stdout, stderr=res.stderr)


def regenerate_weekly_summary(activities: list[dict]) -> None:
    weeks: dict[str, dict] = defaultdict(
        lambda: {"count": 0, "dist_m": 0.0, "moving_s": 0.0, "elev_m": 0.0, "sports": Counter()}
    )
    for a in activities:
        d = a.get("start_date_local") or a.get("start_date")
        if not d:
            continue
        dt = datetime.strptime(d[:10], "%Y-%m-%d")
        iso_y, iso_w, _ = dt.isocalendar()
        key = f"{iso_y}-W{iso_w:02d}"
        w = weeks[key]
        w["count"] += 1
        w["dist_m"] += float(a.get("distance") or 0.0)
        w["moving_s"] += float(a.get("moving_time") or 0.0)
        w["elev_m"] += float(a.get("total_elevation_gain") or 0.0)
        sport = a.get("sport_type") or a.get("type") or "Other"
        w["sports"][sport] += 1

    out_path = RUNS_DIR / "weekly_summary.csv"
    with open(out_path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["iso_week", "activities", "distance_km", "moving_time_hours", "elevation_m", "sports_breakdown"])
        for key in sorted(weeks.keys(), reverse=True):
            w = weeks[key]
            breakdown = ";".join(f"{k}:{v}" for k, v in w["sports"].most_common())
            writer.writerow([
                key,
                w["count"],
                round(w["dist_m"] / 1000.0, 2),
                round(w["moving_s"] / 3600.0, 2),
                round(w["elev_m"], 1),
                breakdown,
            ])
    print(f"Regenerated {out_path.name} ({len(weeks)} ISO weeks).")


def main() -> None:
    cfg = load_config()
    default_folder_id = cfg.get("google", {}).get("healthfit_drive_folder_id")
    default_tz = cfg.get("timezone", "America/New_York")

    parser = argparse.ArgumentParser(description="Import HealthFit .fit files into data/runs/activities.json.")
    parser.add_argument("paths", nargs="*", help="Local .fit file(s) or directories to import")
    parser.add_argument("--from-gdrive", action="store_true", help="Pull new .fit files from Google Drive HealthFit/")
    parser.add_argument("--folder-id", default=default_folder_id, help="Google Drive HealthFit folder ID")
    parser.add_argument(
        "--since",
        default=None,
        help="Only check Drive files dated >= YYYY-MM-DD (default: 30 days ago when using --from-gdrive)",
    )
    parser.add_argument("--all-sports", action="store_true", help="Import non-running sports too (default: runs only)")
    parser.add_argument(
        "--backfill",
        type=int,
        default=None,
        metavar="N",
        help="Re-parse the most recent N .fit files and update existing activities in place (e.g. hr_zone_seconds, half_splits)",
    )
    parser.add_argument("--tz", default=default_tz, help=f"Local timezone (default: {default_tz})")
    parser.add_argument("--dry-run", action="store_true", help="Parse and print summary without modifying repo files")
    args = parser.parse_args()

    if not args.paths and not args.from_gdrive:
        parser.error("Provide local .fit path(s) or pass --from-gdrive")
    if args.from_gdrive and not args.folder_id:
        parser.error("Provide --folder-id or set google.healthfit_drive_folder_id in data/config.json")

    local_tz = ZoneInfo(args.tz)
    acts_path = RUNS_DIR / "activities.json"
    existing: list[dict] = json.loads(acts_path.read_text()) if acts_path.exists() else []

    existing_utc_epochs = [
        ts for a in existing if (ts := _parse_iso_epoch(a.get("start_date"))) is not None
    ]
    existing_local_epochs = [
        ts for a in existing if (ts := _parse_iso_epoch(a.get("start_date_local"))) is not None
    ]

    fit_inputs: list[tuple[str, bytes]] = []

    for raw_p in args.paths:
        p = Path(raw_p).expanduser().resolve()
        if p.is_dir():
            for fp in sorted(p.glob("*.fit")):
                fit_inputs.append((fp.name, fp.read_bytes()))
        elif p.is_file():
            fit_inputs.append((p.name, p.read_bytes()))
        else:
            raise FileNotFoundError(f"Path not found: {p}")

    if args.from_gdrive:
        since_date = args.since or (datetime.now(local_tz) - timedelta(days=30)).strftime("%Y-%m-%d")
        candidates = list_gdrive_candidates(
            args.folder_id,
            since_date=since_date,
            all_sports=args.all_sports,
            existing_local_epochs=existing_local_epochs,
            include_existing=args.backfill is not None,
        )
        if args.backfill is not None and args.backfill > 0:
            candidates = candidates[-args.backfill :]
        mode_lbl = f"backfill {len(candidates)}" if args.backfill is not None else f"{len(candidates)} candidate new"
        print(f"Google Drive HealthFit/ scan (since {since_date}): {mode_lbl} .fit file(s).")
        if candidates:
            with tempfile.TemporaryDirectory(prefix="healthfit_") as tmpdir:
                for c in candidates:
                    out_fp = Path(tmpdir) / f"{c['id']}.fit"
                    download_gdrive_file(c["id"], out_fp)
                    fit_inputs.append((c["name"], out_fp.read_bytes()))

    added_acts: list[dict] = []
    updated_count = 0
    skipped_dup = 0
    skipped_sport = 0
    failed = 0

    for fname, raw in fit_inputs:
        act = parse_fit_activity(raw, fname, local_tz)
        if act is None:
            failed += 1
            print(f"  [WARN] Could not parse FIT session: {fname}")
            continue
        if not args.all_sports and act["type"] != "Run":
            skipped_sport += 1
            continue
        cand_epoch = _parse_iso_epoch(act["start_date"])
        if cand_epoch is not None and _is_duplicate(cand_epoch, existing_utc_epochs):
            if args.backfill is not None:
                matched = next(
                    (
                        ex
                        for ex in existing
                        if (ex_ep := _parse_iso_epoch(ex.get("start_date"))) is not None
                        and abs(cand_epoch - ex_ep) <= DEDUP_WINDOW_SEC
                    ),
                    None,
                )
                if matched is not None:
                    matched["hr_zone_seconds"] = act.get("hr_zone_seconds")
                    matched["half_splits"] = act.get("half_splits")
                    if act.get("mile_splits"):
                        matched["mile_splits"] = act.get("mile_splits")
                    if act.get("timeseries"):
                        matched["timeseries"] = act.get("timeseries")
                    if act.get("gps_track"):
                        matched["gps_track"] = act.get("gps_track")
                    if act.get("average_cadence") is not None:
                        matched["average_cadence"] = act.get("average_cadence")
                    if act.get("average_stride_length_m") is not None:
                        matched["average_stride_length_m"] = act.get("average_stride_length_m")
                    if not matched.get("source_file"):
                        matched["source_file"] = act.get("source_file")
                    updated_count += 1
                    tag = "[DRY-UPD]" if args.dry_run else "[UPD]"
                    print(
                        f"  {tag}  {matched.get('start_date_local')} | id={matched.get('id')} | "
                        f"hr_zones={'yes' if act.get('hr_zone_seconds') else 'no'} | "
                        f"half_splits={'yes' if act.get('half_splits') else 'no'} | {fname}"
                    )
                    continue
            skipped_dup += 1
            if args.dry_run:
                print(f"  [DUP]  {act['start_date_local']} | {act['distance']/1609.344:.2f} mi | HR {act['average_heartrate']} | {fname}")
            continue
        added_acts.append(act)
        if cand_epoch is not None:
            existing_utc_epochs.append(cand_epoch)
        tag = "[DRY]" if args.dry_run else "[NEW]"
        commute_tag = " [COMMUTE]" if act["commute"] else ""
        print(
            f"  {tag}  {act['start_date_local']} | {act['distance']/1609.344:.2f} mi | "
            f"HR {act['average_heartrate']} | W {act['average_watts']} | GPS {act['start_latlng']}{commute_tag} | {fname}"
        )

    print(
        f"FIT import summary: {len(fit_inputs)} inspected | "
        f"{len(added_acts)} new | {updated_count} updated | {skipped_dup} duplicates skipped | "
        f"{skipped_sport} non-run skipped | {failed} failed"
    )

    if args.dry_run or (not added_acts and not updated_count):
        return

    merged = sorted(existing + added_acts, key=lambda x: x.get("start_date", ""), reverse=True)
    acts_path.write_text(json.dumps(merged, indent=2) + "\n")
    print(f"Updated {acts_path.name} (total: {len(merged)} activities).")
    if added_acts:
        regenerate_weekly_summary(merged)


if __name__ == "__main__":
    main()
