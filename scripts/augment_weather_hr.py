#!/usr/bin/env python3
"""Augment Strava runs with Open-Meteo historical weather and normalize heart rates.

Outputs:
  - runs_weather_normalized.csv
  - runs_weather_normalized.json
"""

from collections import defaultdict
import csv
from datetime import datetime, timedelta, timezone
import json
import math
import time
import urllib.request

from config import RUNS_DIR, c_to_f, is_commute_run, load_config

DATA_DIR = RUNS_DIR


def _fetch_json_with_retry(url: str, retries: int = 3, backoff: float = 1.0, timeout: int = 15) -> dict:
    last_err: Exception | None = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as req:
                return json.loads(req.read().decode())
        except Exception as e:
            last_err = e
            if attempt < retries - 1:
                time.sleep(backoff * (2 ** attempt))
    assert last_err is not None
    raise last_err


def fetch_weather_clusters(runs: list[dict]) -> dict[tuple[float, float, str], dict[str, dict]]:
    groups: dict[tuple[float, float, str], list[dict]] = defaultdict(list)
    for r in runs:
        ll = r.get("start_latlng")
        if ll and len(ll) == 2:
            lat_r = round(ll[0], 1)
            lng_r = round(ll[1], 1)
            era = "2020_2021" if r["start_date"][:4] in ("2020", "2021") else r["start_date"][:4]
            groups[(lat_r, lng_r, era)].append(r)

    if not groups:
        print("All runs with GPS already have cached weather; skipping Open-Meteo fetch.")
        return {}

    print(f"Fetching weather for {len(groups)} location-era cluster(s) with missing weather...")
    weather_cache: dict[tuple[float, float, str], dict[str, dict]] = {}
    today_utc = datetime.now(timezone.utc).replace(tzinfo=None)

    for (lat, lng, era), grp in groups.items():
        dates = sorted(r["start_date"][:10] for r in grp)
        start_d = dates[0]
        end_dt = min(datetime.strptime(dates[-1], "%Y-%m-%d") + timedelta(days=1), today_utc)
        end_d = end_dt.strftime("%Y-%m-%d")

        # Only query archive API if any missing run is older than 5 days (forecast API covers last 7 days)
        oldest_age_days = (today_utc - datetime.strptime(start_d, "%Y-%m-%d")).days
        if oldest_age_days > 5:
            url = (
                f"https://archive-api.open-meteo.com/v1/archive?"
                f"latitude={lat}&longitude={lng}&start_date={start_d}&end_date={end_d}"
                f"&hourly=temperature_2m,relative_humidity_2m,dew_point_2m,apparent_temperature,wind_speed_10m,precipitation"
                f"&timezone=UTC"
            )
            try:
                data = _fetch_json_with_retry(url)
                hourly = data["hourly"]
                lookup = {}
                for i, t in enumerate(hourly["time"]):
                    lookup[t] = {
                        "temp_c": hourly["temperature_2m"][i],
                        "humidity_pct": hourly["relative_humidity_2m"][i],
                        "dew_point_c": hourly["dew_point_2m"][i],
                        "apparent_temp_c": hourly["apparent_temperature"][i],
                        "wind_kmh": hourly["wind_speed_10m"][i],
                        "precip_mm": hourly["precipitation"][i],
                    }
                weather_cache[(lat, lng, era)] = lookup
                print(f"  Fetched archive ({lat}, {lng}, {era}): {start_d} to {end_d} ({len(lookup)} hrs)")
                time.sleep(0.2)
            except Exception as e:
                print(f"  Warning: could not fetch archive weather for ({lat}, {lng}, {era}): {e}")

        # Fallback/primary to forecast API past_days for recent runs where archive API lags (~2-5 days)
        if (today_utc - datetime.strptime(dates[-1], "%Y-%m-%d")).days <= 7:
            f_url = (
                f"https://api.open-meteo.com/v1/forecast?"
                f"latitude={lat}&longitude={lng}&past_days=7&forecast_days=1"
                f"&hourly=temperature_2m,relative_humidity_2m,dew_point_2m,apparent_temperature,wind_speed_10m,precipitation"
                f"&timezone=UTC"
            )
            try:
                f_data = _fetch_json_with_retry(f_url)
                f_hourly = f_data["hourly"]
                lookup = weather_cache.setdefault((lat, lng, era), {})
                filled = 0
                for i, t in enumerate(f_hourly["time"]):
                    if t not in lookup or lookup[t].get("temp_c") is None:
                        if f_hourly["temperature_2m"][i] is not None:
                            lookup[t] = {
                                "temp_c": f_hourly["temperature_2m"][i],
                                "humidity_pct": f_hourly["relative_humidity_2m"][i],
                                "dew_point_c": f_hourly["dew_point_2m"][i],
                                "apparent_temp_c": f_hourly["apparent_temperature"][i],
                                "wind_kmh": f_hourly["wind_speed_10m"][i],
                                "precip_mm": f_hourly["precipitation"][i],
                            }
                            filled += 1
                if filled:
                    print(f"  Filled {filled} recent hrs from forecast API for ({lat}, {lng}, {era})")
            except Exception as e:
                print(f"  Warning: could not fetch recent forecast weather for ({lat}, {lng}, {era}): {e}")

    return weather_cache


def main() -> None:
    cfg = load_config()
    with open(DATA_DIR / "activities.json") as f:
        acts = json.load(f)

    runs = [a for a in acts if a.get("type") == "Run" or a.get("sport_type") == "Run"]
    print(f"Loaded {len(runs)} runs.")

    existing_by_id = {}
    existing_by_date = {}
    json_path = DATA_DIR / "runs_weather_normalized.json"
    if json_path.exists():
        try:
            with open(json_path) as f:
                prev_runs = json.load(f)
            for pr in prev_runs:
                if "id" in pr:
                    existing_by_id[pr["id"]] = pr
                if "start_date_local" in pr:
                    existing_by_date[pr["start_date_local"][:13]] = pr
        except Exception as e:
            print(f"Warning loading existing weather cache: {e}")

    runs_missing_weather = [
        r for r in runs
        if not (
            (existing_by_id.get(r["id"]) or existing_by_date.get(r["start_date_local"][:13]) or {})
            .get("weather_temp_f")
            is not None
        )
    ]
    weather_cache = fetch_weather_clusters(runs_missing_weather)

    augmented = []
    for r in runs:
        ll = r.get("start_latlng")
        start_utc = datetime.strptime(r["start_date"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        mid_utc = start_utc + timedelta(seconds=r.get("moving_time", 0) / 2.0)
        if mid_utc.minute >= 30:
            mid_utc = (mid_utc + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
        else:
            mid_utc = mid_utc.replace(minute=0, second=0, microsecond=0)
        hour_key = mid_utc.strftime("%Y-%m-%dT%H:00")

        local_dt = datetime.strptime(r["start_date_local"], "%Y-%m-%dT%H:%M:%SZ")
        local_hour = local_dt.hour + local_dt.minute / 60.0

        w = None
        if ll and len(ll) == 2:
            lat_r = round(ll[0], 1)
            lng_r = round(ll[1], 1)
            era = "2020_2021" if r["start_date"][:4] in ("2020", "2021") else r["start_date"][:4]
            w = weather_cache.get((lat_r, lng_r, era), {}).get(hour_key)

        existing_run = existing_by_id.get(r["id"]) or existing_by_date.get(r["start_date_local"][:13])
        if w and w.get("temp_c") is not None:
            temp_f = c_to_f(w["temp_c"])
            dew_f = c_to_f(w["dew_point_c"])
            app_f = c_to_f(w["apparent_temp_c"])
            hum = w["humidity_pct"]
            wind_mph = round(w["wind_kmh"] * 0.621371, 1) if w["wind_kmh"] is not None else None
            precip_mm = w["precip_mm"]
        elif existing_run and existing_run.get("weather_temp_f") is not None:
            temp_f = existing_run.get("weather_temp_f")
            dew_f = existing_run.get("weather_dew_point_f")
            app_f = existing_run.get("weather_apparent_temp_f")
            hum = existing_run.get("weather_humidity_pct")
            wind_mph = existing_run.get("weather_wind_mph")
            precip_mm = existing_run.get("weather_precip_mm")
        else:
            temp_f = None
            dew_f = None
            app_f = None
            hum = None
            wind_mph = None
            precip_mm = None
        temp_plus_dew_f = round(temp_f + dew_f, 1) if (temp_f is not None and dew_f is not None) else None

        avg_hr = r.get("average_heartrate")
        hr_weather_adj = None
        hr_tod_adj = None
        hr_dur_adj = None
        norm_hr = None

        if avg_hr is not None:
            # 1. Weather adjustment (baseline: temp+dew <= 105°F, temp >= 35°F)
            if temp_plus_dew_f is not None:
                if temp_plus_dew_f > 105.0:
                    hr_weather_adj = round((temp_plus_dew_f - 105.0) * 0.25, 2)
                elif temp_f is not None and temp_f < 35.0:
                    hr_weather_adj = round(min(2.0, (35.0 - temp_f) * 0.1), 2)
                else:
                    hr_weather_adj = 0.0
            else:
                hr_weather_adj = 0.0

            # 2. Time-of-day circadian adjustment (0 bpm at 6:00 AM, +3.0 bpm at 6:00 PM)
            hr_tod_adj = round(1.5 * (1.0 - math.cos(2.0 * math.pi * (local_hour - 6.0) / 24.0)), 2)

            # 3. Duration cardiac drift adjustment (+1 bpm per 15 min beyond 35 min, capped at +6 bpm)
            dur_min = r.get("moving_time", 0) / 60.0
            hr_dur_adj = round(min(6.0, (dur_min - 35.0) / 15.0), 2) if dur_min > 35.0 else 0.0

            norm_hr = round(avg_hr - hr_weather_adj - hr_tod_adj - hr_dur_adj, 1)

        dist_mi = round(r["distance"] / 1609.344, 2)
        avg_spd = r.get("average_speed") or 0
        pace_min_mi = round((1609.344 / avg_spd) / 60.0, 2) if avg_spd > 0 else None
        eff_raw = round((avg_spd * 60.0) / avg_hr, 3) if (avg_spd > 0 and avg_hr) else None
        eff_norm = round((avg_spd * 60.0) / norm_hr, 3) if (avg_spd > 0 and norm_hr) else None
        is_commute = is_commute_run(ll, local_hour, cfg)

        augmented.append({
            "id": r["id"],
            "name": r["name"],
            "start_date_local": r["start_date_local"],
            "local_hour": round(local_hour, 2),
            "is_commute": is_commute,
            "distance_mi": dist_mi,
            "moving_time_min": round(r.get("moving_time", 0) / 60.0, 1),
            "elevation_gain_m": r.get("total_elevation_gain", 0),
            "pace_min_per_mi": pace_min_mi,
            "average_heartrate": avg_hr,
            "max_heartrate": r.get("max_heartrate"),
            "weather_temp_f": temp_f,
            "weather_dew_point_f": dew_f,
            "weather_temp_plus_dew_f": temp_plus_dew_f,
            "weather_humidity_pct": hum,
            "weather_apparent_temp_f": app_f,
            "weather_wind_mph": wind_mph,
            "weather_precip_mm": precip_mm,
            "hr_weather_adj_bpm": hr_weather_adj,
            "hr_time_of_day_adj_bpm": hr_tod_adj,
            "hr_duration_adj_bpm": hr_dur_adj,
            "normalized_average_heartrate": norm_hr,
            "aerobic_efficiency_raw": eff_raw,
            "aerobic_efficiency_normalized": eff_norm,
        })

    csv_path = DATA_DIR / "runs_weather_normalized.csv"
    json_path = DATA_DIR / "runs_weather_normalized.json"

    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(augmented[0].keys()))
        writer.writeheader()
        writer.writerows(augmented)

    with open(json_path, "w") as f:
        json.dump(augmented, f, indent=2)

    print(f"Wrote {len(augmented)} runs to {csv_path.name} and {json_path.name}")


if __name__ == "__main__":
    main()
