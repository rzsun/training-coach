"""Formatting, badge, and GPS privacy helpers for static run reports."""

from __future__ import annotations

import html
import json
import math
from datetime import datetime
from typing import Any, Sequence

M_TO_MI = 1609.344
M_TO_FT = 3.28084
EARTH_RADIUS_M = 6371000.0


def _haversine_m(p1: tuple[float, float], p2: tuple[float, float]) -> float:
    lat1, lon1 = math.radians(p1[0]), math.radians(p1[1])
    lat2, lon2 = math.radians(p2[0]), math.radians(p2[1])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


def trim_gps_polyline(
    points: list[tuple[float, float]],
    trim_start_m: float = 200.0,
    trim_end_m: float = 200.0,
) -> list[tuple[float, float]]:
    """Trim the first `trim_start_m` and last `trim_end_m` meters of a GPS track for privacy."""
    if len(points) < 2:
        return []
    cum = [0.0]
    for i in range(1, len(points)):
        cum.append(cum[-1] + _haversine_m(points[i - 1], points[i]))
    total = cum[-1]
    if total <= trim_start_m + trim_end_m:
        return []
    end_cutoff = total - trim_end_m
    return [pt for pt, d in zip(points, cum) if trim_start_m <= d <= end_cutoff]


def esc(val: Any) -> str:
    return html.escape(str(val)) if val is not None else ""


def fmt_pace(min_per_mi: float | None) -> str:
    if min_per_mi is None or min_per_mi <= 0:
        return "—"
    total_sec = int(round(min_per_mi * 60))
    mins, secs = divmod(total_sec, 60)
    return f"{mins}:{secs:02d}/mi"


def fmt_duration(seconds: float | None) -> str:
    if seconds is None or seconds <= 0:
        return "—"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def fmt_zone_time(seconds: float | None) -> str:
    if seconds is None or seconds <= 0:
        return "0s"
    total = int(round(seconds))
    if total < 60:
        return f"{total}s"
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"


def fmt_date(iso_str: str | None) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%a, %b %-d, %Y · %-I:%M %p")
    except ValueError:
        return iso_str[:10]


def fmt_short_date(iso_str: str | None) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
        return dt.strftime("%b %-d, %Y")
    except ValueError:
        return iso_str[:10]


def fmt_num(val: float | None, decimals: int = 1, suffix: str = "") -> str:
    if val is None:
        return "—"
    return f"{val:.{decimals}f}{suffix}"


def trend_badge(trend: str | None, delta_sec: float | None = None) -> str:
    if not trend or trend == "none":
        return ""
    if trend == "faster":
        label = f"▲ {abs(delta_sec):.0f}s/mi faster" if delta_sec is not None else "▲ Faster"
        return f'<span class="badge badge-green">{esc(label)}</span>'
    if trend == "slower":
        label = f"▼ {abs(delta_sec):.0f}s/mi slower" if delta_sec is not None else "▼ Slower"
        return f'<span class="badge badge-amber">{esc(label)}</span>'
    return '<span class="badge badge-neutral">● Steady</span>'


def decoupling_badge(pct: float | None, status: str | None) -> str:
    if pct is None or not status or status == "none":
        return '<span class="muted">—</span>'
    cls = {
        "coupled": "badge-green",
        "moderate_drift": "badge-amber",
        "high_drift": "badge-red",
    }.get(status, "badge-neutral")
    label = status.replace("_", " ").title()
    return f'<span class="badge {cls}">{pct:+.1f}% · {label}</span>'


def render_pwa_head(root: str = "") -> str:
    """Render iOS & standard PWA meta tags, manifest link, and icons."""
    return (
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
        '  <meta name="apple-mobile-web-app-capable" content="yes">\n'
        '  <meta name="apple-mobile-web-app-status-bar-style" content="default">\n'
        '  <meta name="apple-mobile-web-app-title" content="Hybrid Coach">\n'
        '  <meta name="theme-color" content="#f6f7f9" media="(prefers-color-scheme: light)">\n'
        '  <meta name="theme-color" content="#0f1115" media="(prefers-color-scheme: dark)">\n'
        f'  <link rel="manifest" href="{root}manifest.json">\n'
        f'  <link rel="apple-touch-icon" sizes="180x180" href="{root}assets/apple-touch-icon.png">\n'
        f'  <link rel="icon" type="image/png" sizes="192x192" href="{root}assets/icon-192.png">'
    )


def render_topbar(active: str, root: str = "", is_detail: bool = False) -> str:
    """Render the unified site navigation bar.

    active: one of "dashboard", "runs", "lifts", "checkins"
    root: "" for root pages (index.html), "../" for subdirectory pages
    is_detail: if True, the active nav item remains a clickable link back to its section index
    """
    items = [
        ("dashboard", "Dashboard", f"{root}index.html"),
        ("runs", "Runs", f"{root}runs/index.html"),
        ("lifts", "Lifts", f"{root}lifts/index.html"),
        ("checkins", "Check-Ins", f"{root}index.html#checkin" if root else "#checkin"),
    ]
    links: list[str] = []
    for key, label, href in items:
        if key == active and not is_detail:
            links.append(f'<span class="nav-item active" aria-current="page">{label}</span>')
        elif key == active:
            links.append(f'<a class="nav-item active" href="{href}">{label}</a>')
        else:
            links.append(f'<a class="nav-item" href="{href}">{label}</a>')
    return (
        '<nav class="topbar" aria-label="Main navigation">'
        f'<div class="nav-links">{"".join(links)}</div>'
        '<button id="theme-toggle" class="theme-toggle" type="button" aria-label="Toggle dark mode"></button>'
        '</nav>'
    )


def safe_json_script(element_id: str, payload: Any) -> str:
    """Serialize `payload` into a `<script type="application/json">` tag safely."""
    raw = json.dumps(payload, separators=(",", ":")).replace("</", "<\\/")
    return f'<script id="{esc(element_id)}" type="application/json">{raw}</script>'


def render_page(
    *,
    title: str,
    body: str,
    active: str,
    root: str = "",
    is_detail: bool = False,
    scripts: Sequence[str] = (),
    extra_head: str = "",
    body_class: str = "",
    after_container: str = "",
) -> str:
    """Render the standard Hybrid Coach HTML5 page shell."""
    script_tags = "".join(
        f'\n  <script src="{root}{esc(src)}" defer></script>' for src in scripts
    )
    body_attr = f' class="{esc(body_class)}"' if body_class else ""
    after_html = f"\n{after_container}" if after_container else ""
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  {render_pwa_head(root=root)}
  <title>{esc(title)}</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="{root}assets/style.css">
  <script src="{root}assets/theme.js" defer></script>{script_tags}{extra_head}
  <script>if("serviceWorker"in navigator)window.addEventListener("load",()=>navigator.serviceWorker.register("{root}sw.js"));</script>
</head>
<body{body_attr}>
  <div class="container">
    {render_topbar(active, root=root, is_detail=is_detail)}
{body}
  </div>{after_html}
</body>
</html>
"""
