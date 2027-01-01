"""Render individual run detail pages."""

from __future__ import annotations

import json
from typing import Any

from .formatting import (
    M_TO_FT,
    decoupling_badge,
    esc,
    fmt_date,
    fmt_duration,
    fmt_num,
    fmt_pace,
    fmt_short_date,
    fmt_zone_time,
    render_pwa_head,
    render_topbar,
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


def _weather_icon_svg(run: dict[str, Any]) -> str:
    """Return a small inline SVG icon representing the run's weather conditions."""
    temp = run.get("weather_temp_f")
    if temp is None:
        return ""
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
        '<svg class="weather-icon" width="14" height="14" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" '
        'stroke-linejoin="round" style="vertical-align:-2px;margin-right:4px;" aria-hidden="true">'
    )
    if precip > 0.1 and float(temp) <= 34.0:
        # Snow
        body = (
            '<title>Snow</title>'
            '<path stroke="#93c5fd" d="M20 16.58A5 5 0 0 0 18 7h-1.26A8 8 0 1 0 4 15.25"/>'
            '<line stroke="#93c5fd" x1="8" y1="16" x2="8.01" y2="16"/>'
            '<line stroke="#93c5fd" x1="8" y1="20" x2="8.01" y2="20"/>'
            '<line stroke="#93c5fd" x1="12" y1="18" x2="12.01" y2="18"/>'
            '<line stroke="#93c5fd" x1="12" y1="22" x2="12.01" y2="22"/>'
            '<line stroke="#93c5fd" x1="16" y1="16" x2="16.01" y2="16"/>'
            '<line stroke="#93c5fd" x1="16" y1="20" x2="16.01" y2="20"/>'
        )
    elif precip > 0.1:
        # Rain
        body = (
            '<title>Rain</title>'
            '<path stroke="#60a5fa" d="M20 16.58A5 5 0 0 0 18 7h-1.26A8 8 0 1 0 4 15.25"/>'
            '<line stroke="#60a5fa" x1="8" y1="19" x2="8" y2="21"/>'
            '<line stroke="#60a5fa" x1="12" y1="17" x2="12" y2="19"/>'
            '<line stroke="#60a5fa" x1="16" y1="19" x2="16" y2="21"/>'
        )
    elif wind >= 15.0:
        # Windy
        body = (
            '<title>Windy</title>'
            '<path stroke="#94a3b8" d="M9.59 4.59A2 2 0 1 1 11 8H2"/>'
            '<path stroke="#94a3b8" d="M12.59 19.41A2 2 0 1 0 14 16H2"/>'
            '<path stroke="#94a3b8" d="M17.73 7.73A2.5 2.5 0 1 1 19.5 12H2"/>'
        )
    elif is_night:
        # Night
        body = (
            '<title>Night</title>'
            '<path stroke="#a5b4fc" d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>'
        )
    elif hum >= 80.0:
        # Cloudy / humid
        body = (
            '<title>Overcast</title>'
            '<path stroke="#9aa4b5" d="M18 10h-1.26A8 8 0 1 0 9 20h9a5 5 0 0 0 0-10z"/>'
        )
    else:
        # Sun (warm orange if hot, amber otherwise)
        color = "#fb923c" if float(temp) >= 80.0 else "#fbbf24"
        label = "Hot &amp; Clear" if float(temp) >= 80.0 else "Clear"
        body = (
            f'<title>{label}</title>'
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
    return f"{svg_open}{body}</svg>"


def _render_mile_splits_section(run: dict[str, Any]) -> str:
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
        hr_str = fmt_num(s.get("avg_hr"), 0, " bpm")
        is_fastest = len(paces) > 1 and p is not None and float(p) == min_p
        bar_cls = "split-bar-fill fastest" if is_fastest else "split-bar-fill"
        rows.append(
            f'<tr>'
            f'<td><strong>{esc(label)}</strong></td>'
            f'<td style="font-variant-numeric:tabular-nums;">{pace_str}</td>'
            f'<td class="split-bar-col"><div class="split-bar-track"><div class="{bar_cls}" style="width:{bar_w:.1f}%"></div></div></td>'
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


def _render_half_splits_section(run: dict[str, Any]) -> str:
    hs = run.get("half_splits")
    if not (isinstance(hs, dict) and hs.get("first_half") and hs.get("second_half")):
        return ""
    h1, h2 = hs["first_half"], hs["second_half"]
    s1 = h1.get("avg_speed_mps") or h1.get("avg_speed")
    s2 = h2.get("avg_speed_mps") or h2.get("avg_speed")
    p1 = fmt_pace(1609.344 / (s1 * 60)) if s1 else "—"
    p2 = fmt_pace(1609.344 / (s2 * 60)) if s2 else "—"
    hr1 = fmt_num(h1.get("avg_hr"), 0, " bpm")
    hr2 = fmt_num(h2.get("avg_hr"), 0, " bpm")
    return f"""
    <section class="section">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:10px;">
        <h2 style="margin:0;">Half-Split Aerobic Drift</h2>
        {decoupling_badge(run.get("aerobic_decoupling_pct"), run.get("aerobic_decoupling_status"))}
      </div>
      <table class="table">
        <thead><tr><th>Segment</th><th>Avg Pace</th><th>Avg HR</th></tr></thead>
        <tbody>
          <tr><td>1st Half</td><td>{p1}</td><td>{hr1}</td></tr>
          <tr><td>2nd Half</td><td>{p2}</td><td>{hr2}</td></tr>
        </tbody>
      </table>
    </section>
    """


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
    athlete_name: str,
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
    max_hr = fmt_num(run.get("max_heartrate"), 0, " bpm")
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

    nav_parts = []
    if prev_id:
        nav_parts.append(f'<a href="{esc(prev_id)}.html">← Newer</a>')
    if next_id:
        nav_parts.append(f'<a href="{esc(next_id)}.html">Older →</a>')
    nav_html = " ".join(nav_parts)

    weather_temp = run.get("weather_temp_f")
    weather_sub = ""
    weather_icon = ""
    if weather_temp is not None:
        parts = [f"{weather_temp:.0f}°F"]
        if run.get("weather_humidity_pct") is not None:
            parts.append(f"{run['weather_humidity_pct']:.0f}% humidity")
        if run.get("weather_wind_mph") is not None:
            parts.append(f"{run['weather_wind_mph']:.0f} mph wind")
        weather_sub = " · ".join(parts)
        weather_icon = _weather_icon_svg(run)

    route_html = _render_route_section(run, pace, ae_raw)
    zones_html = _render_hr_analysis_section(run, hr_zones, moving_sec)
    mile_splits_html = _render_mile_splits_section(run)
    splits_html = _render_half_splits_section(run)

    route_points = run.get("route_points") or []
    map_head = ""
    map_html = ""
    if len(route_points) >= 2:
        map_head = (
            '\n  <link rel="stylesheet" href="../assets/vendor/leaflet.css">'
            '\n  <script src="../assets/vendor/leaflet.js" defer></script>'
            '\n  <script src="../assets/map.js" defer></script>'
        )
        pts_json = json.dumps(route_points, separators=(",", ":"))
        map_html = (
            '\n    <section class="section map-section">'
            '\n      <div id="run-map"></div>'
            f'\n      <script id="run-map-data" type="application/json">{pts_json}</script>'
            '\n    </section>'
        )

    hr_col = _hr_color(
        float(run["average_heartrate"]) if run.get("average_heartrate") is not None else None,
        hr_zones,
    )
    hr_val_style = f"font-size:18px;color:{hr_col};" if hr_col else "font-size:18px;"

    shoe_name = run.get("shoe_name")
    shoe_mi = run.get("shoe_total_miles")
    if shoe_name and shoe_mi is not None:
        shoe_sub = f" · 👟 {esc(shoe_name)} ({shoe_mi:.1f} mi)"
    elif shoe_name:
        shoe_sub = f" · 👟 {esc(shoe_name)}"
    else:
        shoe_sub = ""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  {render_pwa_head(root="../")}
  <title>{name} · {fmt_short_date(run.get("start_date_local") or run.get("date"))}</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="../assets/style.css">
  <script src="../assets/theme.js" defer></script>{map_head}
</head>
<body>
  <div class="container">
    {render_topbar("runs", root="../", is_detail=True)}

    <header class="hero">
      <div class="hero-header">
        <h1>{name}</h1>
        <div class="hero-kicker">{esc(date_label)}{f" · {weather_icon}{esc(weather_sub)}" if weather_sub else ""}{shoe_sub}</div>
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
          <div class="stat-sub">{fmt_num(run.get("grade_pct"), 1, "% avg grade")}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Avg Pace</div>
          <div class="stat-val">{pace}</div>
          <div class="stat-sub">GAP {gap}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Elevation Gain</div>
          <div class="stat-val">{fmt_num(elev_ft, 0, " ft")}</div>
          <div class="stat-sub">{fmt_num(elev_m, 0, " m")}</div>
        </div>
      </div>
    </header>
    {map_html}

    <section class="section">
      <h2>Performance &amp; Load</h2>
      <div class="metrics-grid">
        <div class="metric-card">
          <div class="stat-label">Heart Rate</div>
          <div class="stat-val" style="{hr_val_style}">{avg_hr}</div>
          <div class="stat-sub">Max {max_hr}{f" · Norm {hr_norm}" if hr_norm != "—" else ""}</div>
        </div>
        <div class="metric-card">
          <div class="stat-label">Aerobic Efficiency</div>
          <div class="stat-val" style="font-size:18px;">{ae_raw}</div>
          <div class="stat-sub">{f"Weather-norm {ae_norm}" if ae_norm != "—" else "m/min per bpm"}</div>
        </div>
        <div class="metric-card">
          <div class="stat-label">Relative Effort</div>
          <div class="stat-val" style="font-size:18px;">{re_val}</div>
          <div class="stat-sub">TRIMP {trimp}</div>
        </div>
        <div class="metric-card">
          <div class="stat-label">Running Power</div>
          <div class="stat-val" style="font-size:18px;">{watts}</div>
          <div class="stat-sub">{wpb}</div>
        </div>
        <div class="metric-card">
          <div class="stat-label">Decoupling (Pa:HR)</div>
          <div style="margin-top:4px;">{decoupling_badge(run.get("aerobic_decoupling_pct"), run.get("aerobic_decoupling_status"))}</div>
        </div>
        <div class="metric-card">
          <div class="stat-label">Cadence &amp; Stride</div>
          <div class="stat-val" style="font-size:18px;">{cad_str}</div>
          <div class="stat-sub">{stride_str}</div>
        </div>
      </div>
    </section>

    {mile_splits_html}
    {zones_html}
    {route_html}
    {splits_html}

    <nav class="pager">
      <div>{f'<a href="{esc(prev_id)}.html">← Newer Run</a>' if prev_id else ""}</div>
      <div>{f'<a href="{esc(next_id)}.html">Older Run →</a>' if next_id else ""}</div>
    </nav>

    <div class="footer">Run ID {esc(rid)}</div>
  </div>
</body>
</html>
"""
