#!/usr/bin/env python3
"""Fetch a multi-day Open-Meteo weather forecast and evaluate running feasibility.

Outputs:
  - data/weather/forecast.json
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import urllib.parse
import urllib.request

from config import RUNS_DIR, WEATHER_DIR, load_config

DEFAULT_THRESHOLDS = {
    "heavy_rain_mm_hr": 4.0,
    "high_wind_mph": 25.0,
    "high_gust_mph": 40.0,
    "dangerous_heat_apparent_f": 100.0,
    "dangerous_cold_apparent_f": 10.0,
    "icy_precip_12h_mm": 0.5,
}

# WMO weather interpretation codes
HEAVY_RAIN_OR_STORM_CODES = {65, 82, 95, 96, 99}
ICY_OR_SNOW_CODES = {56, 57, 66, 67, 71, 73, 75, 77, 85, 86}


def c_to_f(c: float | None) -> float | None:
    return round(c * 9.0 / 5.0 + 32.0, 1) if c is not None else None


def kmh_to_mph(kmh: float | None) -> float | None:
    return round(kmh * 0.621371, 1) if kmh is not None else None


def resolve_location(cfg: dict) -> tuple[float, float, str]:
    """Resolve forecast coordinates from config.json, falling back to latest run."""
    wf = cfg.get("weather_forecast", {})
    lat = wf.get("latitude")
    lng = wf.get("longitude")
    if lat is not None and lng is not None:
        return float(lat), float(lng), "config"

    activities_path = RUNS_DIR / "activities.json"
    if activities_path.exists():
        acts = json.loads(activities_path.read_text(encoding="utf-8"))
        for act in acts:
            ll = act.get("start_latlng")
            if ll and len(ll) == 2:
                return round(float(ll[0]), 3), round(float(ll[1]), 3), "latest_run"

    raise RuntimeError(
        "No forecast location found. Set weather_forecast.latitude/longitude in data/config.json "
        "or import runs with GPS coordinates first."
    )


def fetch_open_meteo_forecast(lat: float, lng: float, tz: str, days: int) -> dict:
    params = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lng,
            "timezone": tz or "auto",
            "forecast_days": days,
            "hourly": ",".join(
                [
                    "temperature_2m",
                    "apparent_temperature",
                    "precipitation",
                    "precipitation_probability",
                    "wind_speed_10m",
                    "wind_gusts_10m",
                    "weather_code",
                ]
            ),
            "daily": ",".join(
                [
                    "temperature_2m_max",
                    "temperature_2m_min",
                    "apparent_temperature_max",
                    "apparent_temperature_min",
                    "precipitation_sum",
                    "precipitation_probability_max",
                    "wind_speed_10m_max",
                    "wind_gusts_10m_max",
                    "weather_code",
                ]
            ),
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    with urllib.request.urlopen(url, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def evaluate_hour_hazards(
    temp_f: float | None,
    apparent_f: float | None,
    precip_mm: float,
    precip_12h_mm: float,
    wind_mph: float | None,
    gust_mph: float | None,
    weather_code: int | None,
    thresholds: dict,
) -> list[str]:
    hazards: list[str] = []

    if precip_mm >= thresholds["heavy_rain_mm_hr"] or weather_code in HEAVY_RAIN_OR_STORM_CODES:
        hazards.append("heavy_rain")

    if (wind_mph is not None and wind_mph >= thresholds["high_wind_mph"]) or (
        gust_mph is not None and gust_mph >= thresholds["high_gust_mph"]
    ):
        hazards.append("high_wind")

    if apparent_f is not None and apparent_f >= thresholds["dangerous_heat_apparent_f"]:
        hazards.append("dangerous_heat")

    if apparent_f is not None and apparent_f <= thresholds["dangerous_cold_apparent_f"]:
        hazards.append("dangerous_cold")

    if weather_code in ICY_OR_SNOW_CODES or (
        temp_f is not None and temp_f <= 32.0 and precip_12h_mm >= thresholds["icy_precip_12h_mm"]
    ):
        hazards.append("icy_ground")

    return hazards


def find_longest_feasible_window(feasible_hours: list[int]) -> tuple[int, int] | None:
    if not feasible_hours:
        return None
    best_start = best_end = cur_start = cur_end = feasible_hours[0]
    for h in feasible_hours[1:]:
        if h == cur_end + 1:
            cur_end = h
        else:
            if (cur_end - cur_start) > (best_end - best_start):
                best_start, best_end = cur_start, cur_end
            cur_start = cur_end = h
    if (cur_end - cur_start) > (best_end - best_start):
        best_start, best_end = cur_start, cur_end
    return best_start, best_end


def build_forecast_report(raw: dict, thresholds: dict, run_window: tuple[int, int]) -> list[dict]:
    hourly = raw["hourly"]
    daily = raw["daily"]
    times = hourly["time"]
    precip_list = [float(p or 0.0) for p in hourly["precipitation"]]

    # Group hourly indices by YYYY-MM-DD
    by_date: dict[str, list[int]] = {}
    for idx, ts in enumerate(times):
        by_date.setdefault(ts[:10], []).append(idx)

    days_out: list[dict] = []
    start_h, end_h = run_window

    for d_idx, date_str in enumerate(daily["time"]):
        indices = by_date.get(date_str, [])
        feasible_hours: list[int] = []
        hazard_counts: dict[str, int] = {}
        max_precip_hr = 0.0

        for idx in indices:
            hour = int(times[idx][11:13])
            if not (start_h <= hour <= end_h):
                continue

            temp_f = c_to_f(hourly["temperature_2m"][idx])
            apparent_f = c_to_f(hourly["apparent_temperature"][idx])
            precip_mm = precip_list[idx]
            precip_12h_mm = sum(precip_list[max(0, idx - 11) : idx + 1])
            wind_mph = kmh_to_mph(hourly["wind_speed_10m"][idx])
            gust_mph = kmh_to_mph(hourly["wind_gusts_10m"][idx])
            wcode = hourly["weather_code"][idx]
            max_precip_hr = max(max_precip_hr, precip_mm)

            hazards = evaluate_hour_hazards(
                temp_f=temp_f,
                apparent_f=apparent_f,
                precip_mm=precip_mm,
                precip_12h_mm=precip_12h_mm,
                wind_mph=wind_mph,
                gust_mph=gust_mph,
                weather_code=wcode,
                thresholds=thresholds,
            )
            if hazards:
                for hz in hazards:
                    hazard_counts[hz] = hazard_counts.get(hz, 0) + 1
            else:
                feasible_hours.append(hour)

        best_win = find_longest_feasible_window(feasible_hours)
        longest_len = (best_win[1] - best_win[0] + 1) if best_win else 0

        if longest_len < 2:
            status = "not_feasible"
            best_window_str = None
        elif hazard_counts:
            status = "caution"
            best_window_str = f"{best_win[0]:02d}:00-{best_win[1] + 1:02d}:00"
        else:
            status = "feasible"
            best_window_str = f"{start_h:02d}:00-{end_h + 1:02d}:00"

        summary = {
            "temp_min_f": c_to_f(daily["temperature_2m_min"][d_idx]),
            "temp_max_f": c_to_f(daily["temperature_2m_max"][d_idx]),
            "apparent_min_f": c_to_f(daily["apparent_temperature_min"][d_idx]),
            "apparent_max_f": c_to_f(daily["apparent_temperature_max"][d_idx]),
            "precip_sum_mm": round(float(daily["precipitation_sum"][d_idx] or 0.0), 1),
            "precip_max_mm_hr": round(max_precip_hr, 1),
            "precip_prob_max_pct": daily["precipitation_probability_max"][d_idx],
            "wind_max_mph": kmh_to_mph(daily["wind_speed_10m_max"][d_idx]),
            "gust_max_mph": kmh_to_mph(daily["wind_gusts_10m_max"][d_idx]),
            "weather_code": daily["weather_code"][d_idx],
        }

        reasons: list[str] = []
        if "heavy_rain" in hazard_counts:
            reasons.append(
                f"heavy rain/storm ({summary['precip_max_mm_hr']} mm/hr peak, {summary['precip_sum_mm']} mm total)"
            )
        if "high_wind" in hazard_counts:
            reasons.append(
                f"high wind ({summary['wind_max_mph']} mph sustained, {summary['gust_max_mph']} mph gusts)"
            )
        if "dangerous_heat" in hazard_counts:
            reasons.append(f"dangerous heat (feels like {summary['apparent_max_f']}°F)")
        if "dangerous_cold" in hazard_counts:
            reasons.append(f"dangerous cold (feels like {summary['apparent_min_f']}°F)")
        if "icy_ground" in hazard_counts:
            reasons.append(f"icy/slippery ground risk (low {summary['temp_min_f']}°F with precip/snow/ice)")

        day_name = datetime.strptime(date_str, "%Y-%m-%d").strftime("%a")
        days_out.append(
            {
                "date": date_str,
                "day_of_week": day_name,
                "status": status,
                "reasons": reasons,
                "best_window": best_window_str,
                "summary": summary,
            }
        )

    return days_out


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch Open-Meteo forecast and flag unrunnable days.")
    parser.add_argument("--days", type=int, default=None, help="Number of forecast days (default from config or 7)")
    args = parser.parse_args()

    cfg = load_config()
    wf_cfg = cfg.get("weather_forecast", {})
    days = args.days or int(wf_cfg.get("days", 7))
    tz = cfg.get("timezone") or "auto"
    rw = wf_cfg.get("run_window_hours", [6, 20])
    run_window = (int(rw[0]), int(rw[1]))

    thresholds = dict(DEFAULT_THRESHOLDS)
    thresholds.update(wf_cfg.get("thresholds", {}))

    lat, lng, loc_source = resolve_location(cfg)
    try:
        raw = fetch_open_meteo_forecast(lat, lng, tz, days)
    except Exception as exc:
        print(f"Warning: could not fetch forecast from Open-Meteo ({exc}).")
        return
    report_days = build_forecast_report(raw, thresholds, run_window)

    WEATHER_DIR.mkdir(parents=True, exist_ok=True)
    out_path = WEATHER_DIR / "forecast.json"
    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "location": {"latitude": lat, "longitude": lng, "source": loc_source},
        "timezone": raw.get("timezone", tz),
        "run_window_hours": list(run_window),
        "thresholds": thresholds,
        "days": report_days,
    }
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote {days}-day forecast to {out_path} ({lat}, {lng} via {loc_source}):")
    for d in report_days:
        s = d["summary"]
        tag = {"feasible": "OK", "caution": "CAUTION", "not_feasible": "NO-GO"}[d["status"]]
        reason_txt = f" — {'; '.join(d['reasons'])}" if d["reasons"] else ""
        win_txt = f" (best: {d['best_window']})" if d["status"] == "caution" and d["best_window"] else ""
        print(
            f"  {d['date']} ({d['day_of_week']}): [{tag}] "
            f"{s['temp_min_f']}–{s['temp_max_f']}°F, precip {s['precip_sum_mm']}mm, "
            f"wind/gust {s['wind_max_mph']}/{s['gust_max_mph']} mph{win_txt}{reason_txt}"
        )


if __name__ == "__main__":
    main()
