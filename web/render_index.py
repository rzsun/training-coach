"""Render the index page and weekly mileage SVG chart."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
import json
from typing import Any

from .formatting import esc, fmt_num, fmt_pace, fmt_short_date, render_pwa_head, render_topbar, trend_badge


def _build_weekly_series(runs: list[dict[str, Any]]) -> list[list[Any]]:
    """Build a contiguous oldest-to-newest [[monday_iso, miles], ...] series."""
    weekly: dict[str, float] = defaultdict(float)
    min_monday = None
    for r in runs:
        date_str = r.get("date")
        dist = r.get("distance_mi") or 0.0
        if not date_str:
            continue
        try:
            dt = datetime.strptime(date_str[:10], "%Y-%m-%d").date()
        except ValueError:
            continue
        monday = dt - timedelta(days=dt.weekday())
        weekly[monday.strftime("%Y-%m-%d")] += float(dist)
        if min_monday is None or monday < min_monday:
            min_monday = monday

    if min_monday is None:
        return []

    today = datetime.now().date()
    cur_monday = today - timedelta(days=today.weekday())
    series: list[list[Any]] = []
    wk = min_monday
    while wk <= cur_monday:
        k = wk.strftime("%Y-%m-%d")
        series.append([k, round(weekly.get(k, 0.0), 1)])
        wk += timedelta(days=7)
    return series


def render_weekly_chart_svg(runs: list[dict[str, Any]], weeks: int = 12) -> str:
    """Render a compact inline SVG bar chart of weekly mileage."""
    weekly: dict[str, float] = defaultdict(float)
    for r in runs:
        date_str = r.get("date")
        dist = r.get("distance_mi") or 0.0
        if not date_str:
            continue
        try:
            dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
        except ValueError:
            continue
        monday = dt - timedelta(days=dt.weekday())
        weekly[monday.strftime("%Y-%m-%d")] += float(dist)

    if not weekly:
        return ""

    sorted_weeks = sorted(weekly.keys())[-weeks:]
    max_mi = max((weekly[w] for w in sorted_weeks), default=1.0) or 1.0

    w_svg = 760
    h_svg = 150
    pad_l, pad_r, pad_t, pad_b = 12, 12, 22, 26
    chart_w = w_svg - pad_l - pad_r
    chart_h = h_svg - pad_t - pad_b
    n = len(sorted_weeks)
    slot = chart_w / max(n, 1)
    bar_w = max(14, min(42, slot * 0.62))

    bars = []
    for i, wk in enumerate(sorted_weeks):
        mi = weekly[wk]
        bh = (mi / max_mi) * chart_h
        x = pad_l + i * slot + (slot - bar_w) / 2
        y = pad_t + chart_h - bh
        label = wk[5:]  # MM-DD
        fill = "var(--blue-light)" if i == n - 1 else "var(--blue)"
        bars.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{max(bh, 2):.1f}" '
            f'rx="4" fill="{fill}" opacity="0.9"></rect>'
            f'<text x="{x + bar_w / 2:.1f}" y="{y - 6:.1f}" text-anchor="middle" '
            f'font-size="11" fill="var(--text)" font-weight="600">{mi:.1f}</text>'
            f'<text x="{x + bar_w / 2:.1f}" y="{h_svg - 6}" text-anchor="middle" '
            f'font-size="10" fill="var(--muted)">{label}</text>'
        )

    return (
        f'<div class="chart-wrap">'
        f'<svg viewBox="0 0 {w_svg} {h_svg}" width="100%" height="150" role="img" aria-label="Weekly mileage">'
        f'{"".join(bars)}'
        f'</svg></div>'
    )


def _hr_zone_accent(r: dict[str, Any]) -> str:
    """Return CSS color var for a run card's left border: Blue (Z1) -> Green (Z2) -> Amber (Z3) -> Orange (Z4) -> Red (Z5)."""
    easy = float(r.get("easy_pct") or 0.0)
    mod = float(r.get("moderate_pct") or 0.0)
    hard = float(r.get("hard_pct") or 0.0)
    if easy + mod + hard <= 0:
        return ""
    zpct = r.get("hr_zone_pct") or {}
    z4 = float(zpct.get("z4") or 0.0)
    z5 = float(zpct.get("z5") or 0.0)
    if hard >= 25.0 or (hard >= mod and hard >= easy):
        return "var(--red)" if (z5 >= 10.0 or z5 >= z4) else "var(--accent)"
    if mod >= 30.0 or mod >= easy:
        return "var(--amber)"
    z1 = float(zpct.get("z1") or 0.0)
    z2 = float(zpct.get("z2") or 0.0)
    if z1 > z2:
        return "var(--blue)"
    return "var(--green)"


def render_index_page(runs: list[dict[str, Any]], athlete_name: str) -> str:
    now_date = datetime.now().date()
    d7 = now_date - timedelta(days=7)
    d30 = now_date - timedelta(days=30)

    mi_7, cnt_7 = 0.0, 0
    mi_30, cnt_30 = 0.0, 0
    total_mi = 0.0

    for r in runs:
        dist = float(r.get("distance_mi") or 0.0)
        total_mi += dist
        ds = r.get("date")
        if ds:
            try:
                rd = datetime.strptime(ds[:10], "%Y-%m-%d").date()
                if rd >= d7:
                    mi_7 += dist
                    cnt_7 += 1
                if rd >= d30:
                    mi_30 += dist
                    cnt_30 += 1
            except ValueError:
                pass

    chart_svg = render_weekly_chart_svg(runs, weeks=12)
    weekly_series = _build_weekly_series(runs)
    weekly_json = json.dumps(weekly_series, separators=(",", ":"))
    years = sorted({w[0][:4] for w in weekly_series}, reverse=True)
    range_opts = [
        '<option value="3m" selected>Last 3 Months</option>',
        '<option value="6m">Last 6 Months</option>',
        '<option value="1y">Last 1 Year</option>',
        '<option value="all">All Time</option>',
    ]
    for y in years:
        range_opts.append(f'<option value="{y}">{y}</option>')
    range_select_html = (
        '<select id="weekly-range" class="range-select" aria-label="Weekly mileage range">'
        + "".join(range_opts)
        + "</select>"
    )

    cards = []
    for r in runs:
        rid = str(r["id"])
        name = esc(r.get("name") or "Run")
        date_str = fmt_short_date(r.get("start_date_local") or r.get("date"))
        dist = fmt_num(r.get("distance_mi"), 2, " mi")
        pace = fmt_pace(r.get("pace_min_per_mi"))
        hr = fmt_num(r.get("average_heartrate"), 0, " bpm")
        re_val = fmt_num(r.get("relative_effort"), 0)
        badge = trend_badge(r.get("route_trend"), r.get("route_pace_delta_sec_per_mi"))
        search_blob = esc(f"{r.get('name', '')} {r.get('date', '')} {r.get('route_trend', '')}".lower())
        raw_date = str(r.get("date") or "")[:10]
        week_iso = ""
        if raw_date:
            try:
                rd = datetime.strptime(raw_date, "%Y-%m-%d").date()
                week_iso = (rd - timedelta(days=rd.weekday())).strftime("%Y-%m-%d")
            except ValueError:
                pass

        accent = _hr_zone_accent(r)
        border_style = f' style="border-left:3px solid {accent};"' if accent else ""

        cards.append(f"""
        <a class="run-card"{border_style} href="{esc(rid)}.html" data-search="{search_blob}" data-date="{esc(raw_date)}" data-week="{esc(week_iso)}">
          <div class="run-card-top">
            <div>
              <div class="run-title">{name}</div>
              <div class="run-date">{esc(date_str)}</div>
            </div>
            {badge}
          </div>
          <div class="run-card-stats">
            <span><strong>{dist}</strong></span>
            <span>Pace <strong>{pace}</strong></span>
            <span>HR <strong>{hr}</strong></span>
            <span>RE <strong>{re_val}</strong></span>
          </div>
        </a>
        """)

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  {render_pwa_head(root="../")}
  <title>Run Reports</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="../assets/style.css">
  <script src="../assets/theme.js" defer></script>
  <script src="../assets/index.js" defer></script>
</head>
<body>
  <div class="container">
    {render_topbar("runs", root="../", is_detail=False)}
    <header class="hero">
      <div class="hero-header">
        <h1>Run Reports</h1>
        <a class="pill-link" href="../shoes.html">👟 Shoe Rotation →</a>
      </div>
      <div class="hero-stats">
        <div class="stat-box">
          <div class="stat-label">Last 7 Days</div>
          <div class="stat-val">{mi_7:.1f} mi</div>
          <div class="stat-sub">{cnt_7} run{"s" if cnt_7 != 1 else ""}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Last 30 Days</div>
          <div class="stat-val">{mi_30:.1f} mi</div>
          <div class="stat-sub">{cnt_30} run{"s" if cnt_30 != 1 else ""}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Total Logged</div>
          <div class="stat-val">{total_mi:.0f} mi</div>
          <div class="stat-sub">{len(runs)} runs</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Latest Run</div>
          <div class="stat-val">{fmt_num(runs[0].get("distance_mi"), 2, " mi") if runs else "—"}</div>
          <div class="stat-sub">{fmt_short_date(runs[0].get("date")) if runs else "—"}</div>
        </div>
      </div>
    </header>

    <section class="section">
      <div class="section-head">
        <div>
          <h2 style="margin:0;">Weekly Mileage</h2>
          <div id="weekly-summary" class="stat-sub"></div>
        </div>
        {range_select_html}
      </div>
      <div id="weekly-chart">{chart_svg}</div>
      <script id="weekly-mileage-data" type="application/json">{weekly_json}</script>
    </section>

    <input id="run-search" class="search-bar" type="search" placeholder="Filter runs by name, date (YYYY-MM), or trend (faster/slower)...">

    <div class="run-list" id="run-list">
      {"".join(cards)}
    </div>

    <div class="footer">Generated {datetime.now().strftime("%Y-%m-%d %H:%M")}</div>
  </div>
</body>
</html>
"""
