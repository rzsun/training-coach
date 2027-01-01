"""Render individual run detail pages."""

from __future__ import annotations

import json
from typing import Any

from .formatting import (
    M_TO_FT,
    esc,
    fmt_date,
    fmt_duration,
    fmt_num,
    fmt_pace,
    fmt_short_date,
    fmt_zone_time,
    render_page,
    trend_badge,
)


def _render_route_section(run: dict[str, Any], pace: str, ae_raw: str) -> str:
    rm_count = run.get("route_match_count") or 0
    if rm_count <= 0:
        return ""
    badge = trend_badge(run.get("route_trend"), run.get("route_pace_delta_sec_per_mi"))
    base_pace = fmt_pace(run.get("route_baseline_pace_min_per_mi"))
    base_ae = fmt_num(run.get("route_baseline_ae"), 3)
    ae_delta = run.get("route_ae_delta_pct")
    ae_delta_str = f"{ae_delta:+.1f}%" if ae_delta is not None else "—"
    matches = run.get("route_matches") or []
    best_match = None
    valid_matches = [m for m in matches if m.get("pace_min_per_mi")]
    if valid_matches:
        best_match = min(valid_matches, key=lambda m: float(m["pace_min_per_mi"]))
    if best_match:
        best_pace = fmt_pace(best_match.get("pace_min_per_mi"))
        best_id = esc(str(best_match.get("id", "")))
        best_date = esc(fmt_short_date(best_match.get("date")))
        best_sub = f'<a href="{best_id}.html" style="color:var(--link);">{best_date}</a>'
    else:
        best_pace = "—"
        best_sub = "—"
    matches_html = ""
    if matches:
        match_rows = []
        for m in matches:
            mid = esc(str(m.get("id", "")))
            mdate = esc(fmt_short_date(m.get("date")))
            mname = esc(m.get("name") or "Run")
            mpace = fmt_pace(m.get("pace_min_per_mi"))
            mhr = fmt_num(m.get("average_heartrate"), 0, " bpm")
            mae = fmt_num(m.get("aerobic_efficiency"), 2)
            match_rows.append(
                f'<tr>'
                f'<td><a href="{mid}.html">{mdate}</a></td>'
                f'<td><a href="{mid}.html">{mname}</a></td>'
                f'<td>{mpace}</td>'
                f'<td>{mhr}</td>'
                f'<td>{mae}</td>'
                f'</tr>'
            )
        matches_html = (
            '<table class="table" style="margin-top:14px;">'
            '<thead><tr><th>Date</th><th>Run</th><th>Pace</th><th>Avg HR</th><th>AE</th></tr></thead>'
            f'<tbody>{"".join(match_rows)}</tbody>'
            '</table>'
        )
    return f"""
    <section class="section">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:12px;">
        <h2 style="margin:0;">Route Comparison ({rm_count} recent match{"es" if rm_count != 1 else ""})</h2>
        {badge}
      </div>
      <div class="metrics-grid">
        <div class="metric-card">
          <div class="stat-label">Today vs Baseline Pace</div>
          <div class="stat-val" style="font-size:17px;">{pace}</div>
          <div class="stat-sub">Baseline: {base_pace}</div>
        </div>
        <div class="metric-card">
          <div class="stat-label">Aerobic Efficiency</div>
          <div class="stat-val" style="font-size:17px;">{ae_raw}</div>
          <div class="stat-sub">Baseline: {base_ae} ({ae_delta_str})</div>
        </div>
        <div class="metric-card">
          <div class="stat-label">Best Match</div>
          <div class="stat-val" style="font-size:17px;">{best_pace}</div>
          <div class="stat-sub">{best_sub}</div>
        </div>
      </div>
      {matches_html}
    </section>
    """


def _render_hr_analysis_section(
    run: dict[str, Any],
    hr_zones: dict[str, Any],
    moving_sec: float | None,
) -> str:
    zpct = run.get("hr_zone_pct")
    zsec = run.get("hr_zone_seconds") or {}
    if not (isinstance(zpct, dict) and any((v or 0) > 0 for v in zpct.values())):
        return ""

    z1 = float(zpct.get("z1") or 0.0)
    z2 = float(zpct.get("z2") or 0.0)
    z3 = float(zpct.get("z3") or 0.0)
    z4 = float(zpct.get("z4") or 0.0)
    z5 = float(zpct.get("z5") or 0.0)
    z1_max = hr_zones.get("z1_max")
    z2_max = hr_zones.get("z2_max")
    z3_max = hr_zones.get("z3_max")
    z4_max = hr_zones.get("z4_max")

    zone_specs = [
        ("z5", "Z5", "Anaerobic", f"&gt; {z4_max}" if z4_max else "—"),
        ("z4", "Z4", "Threshold", f"{z3_max + 1} - {z4_max}" if (z3_max and z4_max) else "—"),
        ("z3", "Z3", "Tempo", f"{z2_max + 1} - {z3_max}" if (z2_max and z3_max) else "—"),
        ("z2", "Z2", "Endurance", f"{z1_max + 1} - {z2_max}" if (z1_max and z2_max) else "—"),
        ("z1", "Z1", "Recovery", f"&lt; {z1_max + 1}" if z1_max else "—"),
    ]
    rows = []
    for zk, zcode, zname, zrange in zone_specs:
        pct = float(zpct.get(zk) or 0.0)
        sec = zsec.get(zk)
        if sec is None and moving_sec:
            sec = moving_sec * (pct / 100.0)
        bar_w = min(max(pct, 0.0), 100.0)
        rows.append(
            f'<div class="hr-zone-row">'
            f'<div class="hr-cell hr-cell-code hr-code-{zk}">{zcode}</div>'
            f'<div class="hr-cell hr-cell-name">{zname}</div>'
            f'<div class="hr-cell hr-cell-range">{zrange}</div>'
            f'<div class="hr-cell hr-cell-val">{fmt_zone_time(sec)}</div>'
            f'<div class="hr-cell hr-cell-val">{pct:.1f}%</div>'
            f'<div class="hr-bar-cell"><div class="hr-bar-fill hr-bar-{zk}" style="width:{bar_w:.1f}%"></div></div>'
            f'</div>'
        )

    return f"""
    <section class="section">
      <h2>Heart Rate Analysis</h2>
      <div class="hr-analysis">
        {"".join(rows)}
      </div>
      <div style="margin-top:16px;padding-top:12px;border-top:1px solid var(--border);">
        <div class="bar-track" style="height:10px;margin-bottom:6px;">
          <div class="z1" style="width:{z1:.1f}%"></div>
          <div class="z2" style="width:{z2:.1f}%"></div>
          <div class="z3" style="width:{z3:.1f}%"></div>
          <div class="z4" style="width:{z4:.1f}%"></div>
          <div class="z5" style="width:{z5:.1f}%"></div>
        </div>
        <div style="display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--muted);">
          <span><strong style="color:#60a5fa">{z1:.0f}%</strong> Z1 Recovery</span>
          <span><strong style="color:#34d399">{z2:.0f}%</strong> Z2 Endurance</span>
          <span><strong style="color:#fbbf24">{z3:.0f}%</strong> Z3 Tempo</span>
          <span><strong style="color:#fb923c">{z4:.0f}%</strong> Z4 Threshold</span>
          <span><strong style="color:#f87171">{z5:.0f}%</strong> Z5 Anaerobic</span>
        </div>
      </div>
    </section>
    """


def _weather_info(run: dict[str, Any], size: int = 34) -> tuple[str, str]:
    """Return (condition_label, inline_svg) for the run's weather conditions."""
    temp = run.get("weather_temp_f")
    if temp is None:
        return ("", "")
    precip = float(run.get("weather_precip_mm") or 0.0)
    wind = float(run.get("weather_wind_mph") or 0.0)
    hum = float(run.get("weather_humidity_pct") or 0.0)
    local_str = str(run.get("start_date_local") or "")
    hour: int | None = None
    if "T" in local_str:
        try:
            hour = int(local_str.split("T", 1)[1][:2])
        except ValueError:
            hour = None
    is_night = hour is not None and (hour < 6 or hour >= 20)

    svg_open = (
        f'<svg class="weather-icon-lg" width="{size}" height="{size}" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
        'stroke-linejoin="round" aria-hidden="true">'
    )
    if precip > 0.1 and float(temp) <= 34.0:
        label = "Snow"
        body = (
            '<path stroke="#93c5fd" d="M20 16.58A5 5 0 0 0 18 7h-1.26A8 8 0 1 0 4 15.25"/>'
            '<line stroke="#93c5fd" x1="8" y1="16" x2="8.01" y2="16"/>'
            '<line stroke="#93c5fd" x1="8" y1="20" x2="8.01" y2="20"/>'
            '<line stroke="#93c5fd" x1="12" y1="18" x2="12.01" y2="18"/>'
            '<line stroke="#93c5fd" x1="12" y1="22" x2="12.01" y2="22"/>'
            '<line stroke="#93c5fd" x1="16" y1="16" x2="16.01" y2="16"/>'
            '<line stroke="#93c5fd" x1="16" y1="20" x2="16.01" y2="20"/>'
        )
    elif precip > 0.1:
        label = "Rain"
        body = (
            '<path stroke="#60a5fa" d="M20 16.58A5 5 0 0 0 18 7h-1.26A8 8 0 1 0 4 15.25"/>'
            '<line stroke="#60a5fa" x1="8" y1="19" x2="8" y2="21"/>'
            '<line stroke="#60a5fa" x1="12" y1="17" x2="12" y2="19"/>'
            '<line stroke="#60a5fa" x1="16" y1="19" x2="16" y2="21"/>'
        )
    elif wind >= 15.0:
        label = "Windy"
        body = (
            '<path stroke="#94a3b8" d="M9.59 4.59A2 2 0 1 1 11 8H2"/>'
            '<path stroke="#94a3b8" d="M12.59 19.41A2 2 0 1 0 14 16H2"/>'
            '<path stroke="#94a3b8" d="M17.73 7.73A2.5 2.5 0 1 1 19.5 12H2"/>'
        )
    elif is_night:
        label = "Clear Night"
        body = '<path stroke="#a5b4fc" d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>'
    elif hum >= 80.0:
        label = "Overcast"
        body = '<path stroke="#9aa4b5" d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z"/>'
    else:
        color = "#fb923c" if float(temp) >= 80.0 else "#fbbf24"
        label = "Hot & Clear" if float(temp) >= 80.0 else "Clear"
        body = (
            f'<circle stroke="{color}" cx="12" cy="12" r="5"/>'
            f'<line stroke="{color}" x1="12" y1="1" x2="12" y2="3"/>'
            f'<line stroke="{color}" x1="12" y1="21" x2="12" y2="23"/>'
            f'<line stroke="{color}" x1="4.22" y1="4.22" x2="5.64" y2="5.64"/>'
            f'<line stroke="{color}" x1="18.36" y1="18.36" x2="19.78" y2="19.78"/>'
            f'<line stroke="{color}" x1="1" y1="12" x2="3" y2="12"/>'
            f'<line stroke="{color}" x1="21" y1="12" x2="23" y2="12"/>'
            f'<line stroke="{color}" x1="4.22" y1="19.78" x2="5.64" y2="18.36"/>'
            f'<line stroke="{color}" x1="18.36" y1="5.64" x2="19.78" y2="4.22"/>'
        )
    return (label, f"{svg_open}{body}</svg>")


def _render_weather_strip(run: dict[str, Any]) -> str:
    temp = run.get("weather_temp_f")
    if temp is None:
        return ""
    cond_label, icon_svg = _weather_info(run, size=32)
    feels = run.get("weather_apparent_temp_f")
    hum = run.get("weather_humidity_pct")
    wind = run.get("weather_wind_mph")
    dew = run.get("weather_dew_point_f")

    temp_str = f"{float(temp):.0f} °F"
    feels_str = f"{float(feels):.0f} °F" if feels is not None else "—"
    hum_str = f"{float(hum):.0f}%" if hum is not None else "—"
    wind_str = f"{float(wind):.1f} mph" if wind is not None else "—"
    dew_str = f"{float(dew):.0f} °F" if dew is not None else "—"

    return f"""
    <section class="section weather-section">
      <div class="weather-strip">
        <div class="weather-icon-wrap">{icon_svg}</div>
        <div class="weather-cols">
          <div class="weather-col">
            <div class="weather-row weather-cond"><span>{esc(cond_label)}</span><span></span></div>
            <div class="weather-row"><span class="weather-k">Temperature</span><span class="weather-v">{temp_str}</span></div>
            <div class="weather-row"><span class="weather-k">Humidity</span><span class="weather-v">{hum_str}</span></div>
          </div>
          <div class="weather-col">
            <div class="weather-row"><span class="weather-k">Feels like</span><span class="weather-v">{feels_str}</span></div>
            <div class="weather-row"><span class="weather-k">Wind Speed</span><span class="weather-v">{wind_str}</span></div>
            <div class="weather-row"><span class="weather-k">Dew Point</span><span class="weather-v">{dew_str}</span></div>
          </div>
        </div>
      </div>
    </section>"""


def _render_compact_splits_panel(run: dict[str, Any], hr_zones: dict[str, Any]) -> str:
    """Render a compact Splits sidebar table (Mile, Pace, HR, Elev) for side-by-side map layout."""
    splits = run.get("mile_splits")
    if not (isinstance(splits, list) and splits):
        return ""
    rows = []
    for s in splits:
        dist_mi = float(s.get("distance_mi") or 0.0)
        mile_num = s.get("mile")
        label = str(mile_num) if dist_mi >= 0.95 else f"{dist_mi:.2f}"
        p = s.get("pace_min_per_mi")
        pace_str = fmt_pace(p).replace("/mi", "") if p is not None else "—"
        hr_val = s.get("avg_hr")
        hr_str = fmt_num(hr_val, 0)
        hr_col = _hr_color(float(hr_val) if hr_val is not None else None, hr_zones)
        hr_style = f"color:{hr_col};font-weight:600;" if hr_col else ""
        elev_m = s.get("elev_diff_m")
        if elev_m is not None:
            elev_ft = int(round(float(elev_m) * M_TO_FT))
            elev_str = f"{elev_ft:+d}" if elev_ft != 0 else "0"
        else:
            elev_str = "—"
        rows.append(
            f'<tr>'
            f'<td><strong>{esc(label)}</strong></td>'
            f'<td>{pace_str}</td>'
            f'<td style="{hr_style}">{hr_str}</td>'
            f'<td>{elev_str}</td>'
            f'</tr>'
        )
    return (
        '<div class="map-splits-panel">'
        '<div class="map-splits-title">Splits</div>'
        '<div class="map-splits-scroll">'
        '<table class="map-splits-table">'
        '<thead><tr><th>Mi</th><th>Pace</th><th>HR</th><th>Elev</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody>'
        '</table>'
        '</div>'
        '</div>'
    )


def _render_mile_splits_section(run: dict[str, Any], hr_zones: dict[str, Any]) -> str:
    splits = run.get("mile_splits")
    if not (isinstance(splits, list) and splits):
        return ""
    paces = [float(s["pace_min_per_mi"]) for s in splits if s.get("pace_min_per_mi")]
    if not paces:
        return ""
    min_p = min(paces)
    max_p = max(paces)
    span = max(max_p - min_p, 0.25)

    rows = []
    for s in splits:
        dist_mi = float(s.get("distance_mi") or 0.0)
        mile_num = s.get("mile")
        label = str(mile_num) if dist_mi >= 0.95 else f"{dist_mi:.2f} mi"
        p = s.get("pace_min_per_mi")
        pace_str = fmt_pace(p)
        # Faster pace -> longer bar (between 35% and 100%)
        if p is not None:
            norm = (max_p - float(p)) / span
            bar_w = 35.0 + norm * 65.0
        else:
            bar_w = 0.0
        elev_m = s.get("elev_diff_m")
        if elev_m is not None:
            elev_ft = int(round(float(elev_m) * M_TO_FT))
            elev_str = f"{elev_ft:+d} ft" if elev_ft != 0 else "0 ft"
        else:
            elev_str = "—"
        hr_val = s.get("avg_hr")
        hr_str = fmt_num(hr_val, 0, " bpm")
        hr_col = _hr_color(float(hr_val) if hr_val is not None else None, hr_zones)
        bar_style = f"width:{bar_w:.1f}%" + (f";background:{hr_col}" if hr_col else "")
        rows.append(
            f'<tr>'
            f'<td><strong>{esc(label)}</strong></td>'
            f'<td style="font-variant-numeric:tabular-nums;">{pace_str}</td>'
            f'<td class="split-bar-col"><div class="split-bar-track"><div class="split-bar-fill" style="{bar_style}"></div></div></td>'
            f'<td style="font-variant-numeric:tabular-nums;">{elev_str}</td>'
            f'<td style="font-variant-numeric:tabular-nums;">{hr_str}</td>'
            f'</tr>'
        )
    return f"""
    <section class="section">
      <h2>Splits</h2>
      <table class="table">
        <thead><tr><th>Mile</th><th>Pace</th><th class="split-bar-col"></th><th>Elev</th><th>Avg HR</th></tr></thead>
        <tbody>{"".join(rows)}</tbody>
      </table>
    </section>
    """


def _grade_label(grade_pct: float | None) -> str:
    """Return a runner-friendly terrain label with grade percentage."""
    if grade_pct is None:
        return "—"
    g = float(grade_pct)
    if g < 0.5:
        lbl = "Flat"
    elif g < 1.5:
        lbl = "Rolling"
    elif g < 3.0:
        lbl = "Hilly"
    else:
        lbl = "Steep"
    return f"{lbl} · {g:.1f}% grade"


def _re_info(re_val: float | None) -> tuple[str, str]:
    """Return (label, css_color) for a Relative Effort score."""
    if re_val is None:
        return ("", "")
    v = float(re_val)
    if v < 30.0:
        return ("Light", "var(--blue)")
    if v < 75.0:
        return ("Moderate", "var(--green)")
    if v < 125.0:
        return ("Hard", "var(--amber)")
    if v < 200.0:
        return ("Very Hard", "var(--accent)")
    return ("Massive", "var(--red)")


def _hr_color(hr: float | None, hr_zones: dict[str, Any]) -> str:
    """Return CSS color var for an average HR value based on configured HR zones."""
    if hr is None or not hr_zones:
        return ""
    z1 = hr_zones.get("z1_max")
    z2 = hr_zones.get("z2_max")
    z3 = hr_zones.get("z3_max")
    z4 = hr_zones.get("z4_max")
    if z1 and hr <= z1:
        return "var(--blue)"
    if z2 and hr <= z2:
        return "var(--green)"
    if z3 and hr <= z3:
        return "var(--amber)"
    if z4 and hr <= z4:
        return "var(--accent)"
    if z4 and hr > z4:
        return "var(--red)"
    return ""


def render_run_page(
    run: dict[str, Any],
    prev_id: str | None,
    next_id: str | None,
    hr_zones: dict[str, Any],
) -> str:
    rid = str(run["id"])
    name = esc(run.get("name") or "Run")
    date_label = fmt_date(run.get("start_date_local") or run.get("date"))
    dist_mi = run.get("distance_mi")
    dist_km = (dist_mi * 1.609344) if dist_mi is not None else None
    moving_sec = run.get("moving_time") or ((run.get("moving_time_min") or 0) * 60)
    elev_m = run.get("total_elevation_gain")
    elev_ft = (elev_m * M_TO_FT) if elev_m is not None else None

    pace = fmt_pace(run.get("pace_min_per_mi"))
    gap = fmt_pace(run.get("gap_min_per_mi"))
    avg_hr = fmt_num(run.get("average_heartrate"), 0, " bpm")
    ae_raw = fmt_num(run.get("aerobic_efficiency"), 2)
    ae_norm = fmt_num(run.get("aerobic_efficiency_normalized"), 2)
    hr_norm = fmt_num(run.get("normalized_average_heartrate"), 0, " bpm")
    re_val = fmt_num(run.get("relative_effort"), 0)
    trimp = fmt_num(run.get("trimp"), 0)
    watts = fmt_num(run.get("average_watts"), 0, " W")
    wpb = fmt_num(run.get("watts_per_bpm"), 2, " W/bpm")

    raw_cad = run.get("average_cadence")
    cad_spm: float | None = None
    if raw_cad is not None and float(raw_cad) > 0:
        cad_spm = float(raw_cad) * 2.0 if float(raw_cad) < 120.0 else float(raw_cad)
    cad_str = fmt_num(cad_spm, 0, " spm")
    stride_m = run.get("average_stride_length_m")
    if stride_m is None and cad_spm and run.get("average_speed"):
        stride_m = (float(run["average_speed"]) * 60.0) / cad_spm
    stride_str = fmt_num(stride_m, 2, " m stride") if stride_m else "—"

    weather_html = _render_weather_strip(run)
    route_html = _render_route_section(run, pace, ae_raw)
    zones_html = _render_hr_analysis_section(run, hr_zones, moving_sec)
    mile_splits_html = _render_mile_splits_section(run, hr_zones)

    hs = run.get("half_splits")
    half_split_sub = ""
    if isinstance(hs, dict) and hs.get("first_half") and hs.get("second_half"):
        h1, h2 = hs["first_half"], hs["second_half"]
        s1 = h1.get("avg_speed_mps") or h1.get("avg_speed")
        s2 = h2.get("avg_speed_mps") or h2.get("avg_speed")
        p1 = fmt_pace(1609.344 / (s1 * 60)).replace("/mi", "") if s1 else "—"
        p2 = fmt_pace(1609.344 / (s2 * 60)).replace("/mi", "") if s2 else "—"
        hr1 = fmt_num(h1.get("avg_hr"), 0)
        hr2 = fmt_num(h2.get("avg_hr"), 0)
        half_split_sub = (
            f'<div class="stat-sub" title="1st half: {p1}/mi @ {hr1} bpm → 2nd half: {p2}/mi @ {hr2} bpm">'
            f'{p1}/{hr1} → {p2}/{hr2}'
            f'</div>'
        )

    route_points = run.get("route_points") or []
    extra_head_parts: list[str] = []
    map_html = ""
    if len(route_points) >= 2:
        extra_head_parts.append(
            '\n  <link rel="stylesheet" href="../assets/vendor/leaflet.css">'
            '\n  <script src="../assets/vendor/leaflet.js" defer></script>'
            '\n  <script src="../assets/map.js" defer></script>'
        )
        pts_json = json.dumps(route_points, separators=(",", ":"))
        compact_splits_html = _render_compact_splits_panel(run, hr_zones)
        if compact_splits_html:
            mile_splits_html = ""  # Merged into map card
            map_html = (
                '\n    <section class="section map-section map-with-splits">'
                f'\n      {compact_splits_html}'
                '\n      <div class="map-canvas-wrap">'
                '\n        <div id="run-map"></div>'
                f'\n        <script id="run-map-data" type="application/json">{pts_json}</script>'
                '\n      </div>'
                '\n    </section>'
            )
        else:
            map_html = (
                '\n    <section class="section map-section">'
                '\n      <div id="run-map"></div>'
                f'\n      <script id="run-map-data" type="application/json">{pts_json}</script>'
                '\n    </section>'
            )

    timeseries = run.get("timeseries") or []
    chart_html = ""
    if isinstance(timeseries, list) and len(timeseries) >= 2:
        extra_head_parts.append('\n  <script src="../assets/run_chart.js" defer></script>')
        chart_payload = json.dumps(
            {"points": timeseries, "hr_zones": hr_zones},
            separators=(",", ":"),
        )
        chart_html = (
            '\n    <section class="section">'
            '\n      <h2>Pace &amp; Heart Rate</h2>'
            '\n      <div id="run-pace-hr-chart" class="run-ts-container"></div>'
            f'\n      <script id="run-chart-data" type="application/json">{chart_payload}</script>'
            '\n    </section>'
        )
    extra_head = "".join(extra_head_parts)

    hr_col = _hr_color(
        float(run["average_heartrate"]) if run.get("average_heartrate") is not None else None,
        hr_zones,
    )
    hr_val_style = f"color:{hr_col};" if hr_col else ""

    dec_pct = run.get("aerobic_decoupling_pct")
    dec_status = run.get("aerobic_decoupling_status")
    if dec_pct is not None and dec_status and dec_status != "none":
        dec_col = {
            "coupled": "var(--green)",
            "moderate_drift": "var(--amber)",
            "high_drift": "var(--red)",
        }.get(str(dec_status), "")
        dec_lbl = str(dec_status).replace("_", " ").title()
        dec_style = f"color:{dec_col};" if dec_col else ""
        dec_val_html = f'<div class="stat-val-sm" style="{dec_style}" title="{esc(dec_lbl)}">{float(dec_pct):+.1f}%</div>'
    else:
        dec_val_html = '<div class="stat-val-sm">—</div>'

    re_label, re_col = _re_info(
        float(run["relative_effort"]) if run.get("relative_effort") is not None else None
    )
    re_val_style = f"color:{re_col};" if re_col else ""
    re_sub = f"{re_label} · TRIMP {trimp}" if re_label else f"TRIMP {trimp}"

    shoe_name = run.get("shoe_name")
    shoe_mi = run.get("shoe_total_miles")
    if shoe_name and shoe_mi is not None:
        shoe_sub = f" · 👟 {esc(shoe_name)} ({shoe_mi:.1f} mi)"
    elif shoe_name:
        shoe_sub = f" · 👟 {esc(shoe_name)}"
    else:
        shoe_sub = ""

    body = f"""
    <header class="hero">
      <div class="hero-header">
        <h1>{name}</h1>
        <div class="hero-kicker">{esc(date_label)}{shoe_sub}</div>
      </div>
      <div class="hero-stats">
        <div class="stat-box">
          <div class="stat-label">Distance</div>
          <div class="stat-val">{fmt_num(dist_mi, 2, " mi")}</div>
          <div class="stat-sub">{fmt_num(dist_km, 2, " km")}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Moving Time</div>
          <div class="stat-val">{fmt_duration(moving_sec)}</div>
          <div class="stat-sub">{f"Elapsed {fmt_duration(run.get('elapsed_time'))}" if run.get("elapsed_time") and moving_sec and (float(run["elapsed_time"]) - float(moving_sec)) >= 15 else ""}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Avg Pace</div>
          <div class="stat-val">{pace}</div>
          <div class="stat-sub">GAP {gap}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Elevation Gain</div>
          <div class="stat-val">{fmt_num(elev_ft, 0, " ft")}</div>
          <div class="stat-sub">{_grade_label(run.get("grade_pct"))}</div>
        </div>
      </div>
      <div class="run-hero-secondary">
        <div class="run-stat-sm">
          <div class="stat-label">Heart Rate</div>
          <div class="stat-val-sm" style="{hr_val_style}">{avg_hr}</div>
          <div class="stat-sub">Max {fmt_num(run.get("max_heartrate"), 0)}{f" · Norm {fmt_num(run.get('normalized_average_heartrate'), 0)}" if hr_norm != "—" else ""}</div>
        </div>
        <div class="run-stat-sm">
          <div class="stat-label">Rel. Effort</div>
          <div class="stat-val-sm" style="{re_val_style}"{f' title="{esc(re_label)}"' if re_label else ""}>{re_val}</div>
          <div class="stat-sub">{re_sub}</div>
        </div>
        <div class="run-stat-sm">
          <div class="stat-label">Decoupling</div>
          {dec_val_html}
          {half_split_sub}
        </div>
        <div class="run-stat-sm">
          <div class="stat-label">Aerobic Eff.</div>
          <div class="stat-val-sm">{ae_raw}</div>
          <div class="stat-sub">{f"Norm {ae_norm}" if ae_norm != "—" else "m/min / bpm"}</div>
        </div>
        <div class="run-stat-sm">
          <div class="stat-label">Power</div>
          <div class="stat-val-sm">{watts}</div>
          <div class="stat-sub">{wpb}</div>
        </div>
        <div class="run-stat-sm">
          <div class="stat-label">Cadence</div>
          <div class="stat-val-sm">{cad_str}</div>
          <div class="stat-sub">{stride_str}</div>
        </div>
      </div>
    </header>
    {map_html}
    {weather_html}
    {chart_html}
    {mile_splits_html}
    {zones_html}
    {route_html}

    <nav class="pager">
      <div>{f'<a href="{esc(prev_id)}.html">← Newer Run</a>' if prev_id else ""}</div>
      <div>{f'<a href="{esc(next_id)}.html">Older Run →</a>' if next_id else ""}</div>
    </nav>

    <div class="footer">Run ID {esc(rid)}</div>"""

    raw_name = str(run.get("name") or "Run")
    return render_page(
        title=f'{raw_name} · {fmt_short_date(run.get("start_date_local") or run.get("date"))}',
        body=body,
        active="runs",
        root="../",
        is_detail=True,
        extra_head=extra_head,
    )
