"""Render the main Training Coach dashboard (index.html) and check-in pages."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
import html
import json
from pathlib import Path
import re
from typing import Any

from .formatting import esc, fmt_num, fmt_short_date, render_pwa_head, render_topbar


def _rewrite_run_links(text: str, prefix: str = "") -> str:
    """Rewrite absolute run-report URLs to relative paths so links work everywhere."""
    text = re.sub(r'https?://[^"\'\s>]+/runs/([^"\'\s>]+\.html)', rf'{prefix}runs/\1', text)
    return text


def parse_briefing_md(md_text: str) -> dict[str, Any]:
    """Parse a daily Markdown briefing into structured HTML sections with full-HTML fallback."""
    text = _rewrite_run_links(md_text.strip())
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    scorecard_meta = ""
    scorecard_items: list[str] = []
    coaching_notes: list[str] = []
    weekly_recap: list[str] = []
    section = None

    for ln in lines:
        if "Weekly Scorecard" in ln:
            section = "scorecard"
            m = re.search(r"\*\(([^)]+)\)\*", ln)
            if m:
                scorecard_meta = m.group(1)
            continue
        if "Coaching Notes" in ln:
            section = "notes"
            continue
        if "Weekly Recap" in ln:
            section = "recap"
            continue
        if ln.startswith(("📈", "📋", "💬")):
            section = None
            continue

        item = re.sub(r"^[-*•]\s+", "", ln).strip()
        if not item:
            continue
        rendered = _inline_md(item, checkin_link_prefix="checkins/")
        if section == "scorecard":
            scorecard_items.append(rendered)
        elif section == "notes":
            coaching_notes.append(rendered)
        elif section == "recap":
            weekly_recap.append(rendered)

    parsed: dict[str, Any] = {
        "scorecard_meta": scorecard_meta,
        "scorecard": scorecard_items,
        "notes": coaching_notes,
        "recap": weekly_recap,
    }
    if not (scorecard_items or coaching_notes or weekly_recap):
        parsed["fallback_html"] = markdown_to_html(text, checkin_link_prefix="checkins/")
    return parsed


def parse_briefing_html(raw_html: str) -> dict[str, Any]:
    """Parse a daily calendar briefing HTML into structured sections."""
    text = _rewrite_run_links(raw_html.strip())
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    scorecard_meta = ""
    scorecard_items: list[str] = []
    coaching_notes: list[str] = []
    weekly_recap: list[str] = []
    section = None

    for ln in lines:
        if "Weekly Scorecard" in ln:
            section = "scorecard"
            m = re.search(r"<i>\(([^)]+)\)</i>", ln)
            if m:
                scorecard_meta = m.group(1)
            continue
        if "Coaching Notes" in ln:
            section = "notes"
            continue
        if "Weekly Recap" in ln:
            section = "recap"
            continue
        if ln.startswith(("📈", "📋", "💬")):
            section = None
            continue

        item = ln.lstrip("•").strip()
        if not item:
            continue
        if section == "scorecard":
            scorecard_items.append(item)
        elif section == "notes":
            coaching_notes.append(item)
        elif section == "recap":
            weekly_recap.append(item)

    return {
        "scorecard_meta": scorecard_meta,
        "scorecard": scorecard_items,
        "notes": coaching_notes,
        "recap": weekly_recap,
    }


def _inline_md(text: str, checkin_link_prefix: str = "checkins/") -> str:
    """Convert inline Markdown (code, bold, italic, links) to safe HTML."""
    code_tokens: list[str] = []

    def _stash_code(m: re.Match[str]) -> str:
        code_tokens.append(f"<code>{html.escape(m.group(1))}</code>")
        return f"\x00CODE{len(code_tokens) - 1}\x00"

    s = re.sub(r"`([^`]+)`", _stash_code, text)
    s = html.escape(s)

    def _link_repl(m: re.Match[str]) -> str:
        label = m.group(1)
        href = m.group(2)
        if href.endswith(".md") and href.startswith("checkin_"):
            href = f"{checkin_link_prefix}{href[:-3]}.html"
        elif href.endswith(".md") and not href.startswith(("http://", "https://")):
            return f"<span>{label}</span>"
        return f'<a href="{href}">{label}</a>'

    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _link_repl, s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", s)

    for idx, tok in enumerate(code_tokens):
        s = s.replace(f"\x00CODE{idx}\x00", tok)
    return s


def markdown_to_html(md_text: str, checkin_link_prefix: str = "checkins/") -> str:
    """Lightweight zero-dependency Markdown-to-HTML renderer for coach check-ins."""
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)

    while i < n:
        ln = lines[i].rstrip()
        stripped = ln.strip()

        if not stripped:
            i += 1
            continue

        if re.match(r"^-{3,}$|^\*{3,}$", stripped):
            out.append("<hr>")
            i += 1
            continue

        m_head = re.match(r"^(#{1,4})\s+(.*)$", stripped)
        if m_head:
            lvl = len(m_head.group(1))
            tag = f"h{min(lvl + 1, 5)}" if lvl == 1 else f"h{min(lvl + 1, 5)}"
            out.append(f"<{tag}>{_inline_md(m_head.group(2), checkin_link_prefix)}</{tag}>")
            i += 1
            continue

        # GFM table
        if "|" in stripped and i + 1 < n and re.match(r"^\|?[\s:\-|]+\|?$", lines[i + 1].strip()):
            header_cells = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            body_rows = []
            while i < n and "|" in lines[i].strip() and lines[i].strip():
                row_cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                body_rows.append(row_cells)
                i += 1
            thead = "".join(f"<th>{_inline_md(c, checkin_link_prefix)}</th>" for c in header_cells)
            tbody = "".join(
                "<tr>" + "".join(f"<td>{_inline_md(c, checkin_link_prefix)}</td>" for c in r) + "</tr>"
                for r in body_rows
            )
            out.append(
                f'<div class="table-wrap"><table class="table"><thead><tr>{thead}</tr></thead>'
                f"<tbody>{tbody}</tbody></table></div>"
            )
            continue

        # Unordered list
        if re.match(r"^[-*]\s+", stripped):
            items = []
            while i < n and re.match(r"^\s*[-*]\s+", lines[i]):
                item_txt = re.sub(r"^\s*[-*]\s+", "", lines[i]).strip()
                items.append(f"<li>{_inline_md(item_txt, checkin_link_prefix)}</li>")
                i += 1
            out.append(f"<ul>{''.join(items)}</ul>")
            continue

        # Ordered list
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < n and re.match(r"^\s*\d+\.\s+", lines[i]):
                item_txt = re.sub(r"^\s*\d+\.\s+", "", lines[i]).strip()
                items.append(f"<li>{_inline_md(item_txt, checkin_link_prefix)}</li>")
                i += 1
            out.append(f"<ol>{''.join(items)}</ol>")
            continue

        # Paragraph
        para_lines = [stripped]
        i += 1
        while i < n:
            nxt = lines[i].strip()
            if (
                not nxt
                or re.match(r"^#{1,4}\s+", nxt)
                or re.match(r"^[-*]\s+", nxt)
                or re.match(r"^\d+\.\s+", nxt)
                or re.match(r"^-{3,}$", nxt)
                or ("|" in nxt and i + 1 < n and re.match(r"^\|?[\s:\-|]+\|?$", lines[i + 1].strip()))
            ):
                break
            para_lines.append(nxt)
            i += 1
        out.append(f"<p>{'<br>'.join(_inline_md(p, checkin_link_prefix) for p in para_lines)}</p>")

    return "\n".join(out)


def load_briefings(data_dir: Path) -> dict[str, dict[str, Any]]:
    """Load all data/briefings/YYYY-MM-DD.md (or legacy .html) files sorted newest-first."""
    briefings_dir = data_dir / "briefings"
    result: dict[str, dict[str, Any]] = {}
    if not briefings_dir.exists():
        return result
    for p in sorted(briefings_dir.glob("*.md"), reverse=True):
        if re.match(r"^\d{4}-\d{2}-\d{2}$", p.stem):
            parsed = parse_briefing_md(p.read_text(encoding="utf-8"))
            parsed["date"] = p.stem
            result[p.stem] = parsed
    for p in sorted(briefings_dir.glob("*.html"), reverse=True):
        if re.match(r"^\d{4}-\d{2}-\d{2}$", p.stem) and p.stem not in result:
            parsed = parse_briefing_html(p.read_text(encoding="utf-8"))
            parsed["date"] = p.stem
            result[p.stem] = parsed
    return dict(sorted(result.items(), key=lambda kv: kv[0], reverse=True))


def load_checkins(data_dir: Path) -> list[dict[str, Any]]:
    """Load all data/coaching/checkin_*.md files sorted newest-first."""
    coaching_dir = data_dir / "coaching"
    items: list[dict[str, Any]] = []
    if not coaching_dir.exists():
        return items
    for p in sorted(coaching_dir.glob("checkin_*.md"), reverse=True):
        md = p.read_text(encoding="utf-8")
        title = p.stem
        for ln in md.splitlines():
            if ln.startswith("# "):
                title = ln[2:].strip()
                break
        m_date = re.search(r"(\d{4}-\d{2}-\d{2})", p.stem)
        c_date = m_date.group(1) if m_date else ""
        items.append({
            "stem": p.stem,
            "date": c_date,
            "title": title,
            "markdown": md,
        })
    return items


def load_strength_lifts(data_dir: Path, briefings: dict[str, dict[str, Any]]) -> dict[str, list[dict[str, str]]]:
    """Map YYYY-MM-DD -> list of lift summaries from strength_log.json and briefings."""
    lifts_by_date: dict[str, list[dict[str, str]]] = defaultdict(list)

    # 1. Check briefings for exact "<Day> Lift:" entries in Weekly Recap
    day_map = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}
    seen_weeks: set[str] = set()
    for b_date, b in briefings.items():
        try:
            bd = datetime.strptime(b_date, "%Y-%m-%d").date()
        except ValueError:
            continue
        monday = bd - timedelta(days=bd.weekday())
        for item in b.get("recap", []):
            plain = re.sub(r"<[^>]+>", "", item)
            m = re.match(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+Lift:\s*(.+)$", plain)
            if m:
                lift_date = (monday + timedelta(days=day_map[m.group(1)])).strftime("%Y-%m-%d")
                wk_key = monday.strftime("%Y-%m-%d")
                if not any(x.get("week_of") == wk_key for x in lifts_by_date[lift_date]):
                    lifts_by_date[lift_date].append({
                        "label": "Lift",
                        "summary": m.group(2).strip(),
                        "week_of": wk_key,
                    })
                    seen_weeks.add(wk_key)

    # 2. Fall back to completed sessions in strength_log.json
    strength_path = data_dir / "strength" / "strength_log.json"
    if strength_path.exists():
        try:
            slog = json.loads(strength_path.read_text(encoding="utf-8"))
        except Exception:
            slog = {}
        for sess in slog.get("sessions", []):
            if not sess.get("completed") or sess.get("skipped"):
                continue
            wk = str(sess.get("week_of") or "")
            if not wk or wk in seen_weeks:
                continue
            # Use explicit date if present, otherwise place on Sunday of that week (or Monday if week_of)
            target_date = str(sess.get("date") or wk)[:10]
            exercises = []
            for s in sess.get("sets", []):
                if s.get("is_warmup"):
                    continue
                ex = s.get("exercise")
                if ex and ex not in exercises:
                    exercises.append(ex)
            summary = ", ".join(exercises[:4]) if exercises else (sess.get("coach") or "Strength session")
            lifts_by_date[target_date].append({
                "label": "Lift",
                "summary": summary,
                "week_of": wk,
            })

    return dict(lifts_by_date)


def render_checkin_page(checkin: dict[str, Any], prev_stem: str | None, next_stem: str | None, athlete_name: str) -> str:
    """Render an individual check-in page under checkins/<stem>.html."""
    body_html = markdown_to_html(checkin["markdown"], checkin_link_prefix="")
    topbar = render_topbar("checkins", root="../", is_detail=True)

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  {render_pwa_head(root="../")}
  <title>{esc(checkin['title'])}</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="../assets/style.css">
  <script src="../assets/theme.js" defer></script>
</head>
<body>
  <div class="container">
    {topbar}

    <header class="hero">
      <div class="hero-kicker">Coach Check-In · {esc(fmt_short_date(checkin['date']))}</div>
      <h1>{esc(checkin['title'])}</h1>
    </header>

    <section class="section md-body">
      {body_html}
    </section>

    <nav class="pager">
      <div>{f'<a href="{esc(prev_stem)}.html">← Newer Check-In</a>' if prev_stem else ""}</div>
      <div>{f'<a href="{esc(next_stem)}.html">Older Check-In →</a>' if next_stem else ""}</div>
    </nav>

    <div class="footer">Generated {datetime.now().strftime("%Y-%m-%d %H:%M")}</div>
  </div>
</body>
</html>
"""


def _render_shoe_rotation_card(shoe_summary: dict[str, Any] | None) -> str:
    """Render a compact Shoe Rotation card for the dashboard."""
    shoes = [
        s for s in (shoe_summary or {}).get("shoes", [])
        if s.get("status", "active") == "active"
    ]
    if not shoes:
        return ""

    items_html: list[str] = []
    for s in shoes:
        name = esc(s.get("name") or f"{s.get('brand', '')} {s.get('model', '')}".strip())
        total_mi = float(s.get("total_miles") or 0.0)
        max_mi = float(s.get("max_miles") or 400.0)
        pct = float(s.get("pct_used") or 0.0)
        bar_pct = min(100.0, pct)
        status = str(s.get("retirement_status") or "ok")
        bar_cls = f"shoe-bar-{status}" if status in ("ok", "approaching", "overdue") else "shoe-bar-ok"
        badges: list[str] = []
        if s.get("is_default"):
            badges.append('<span class="badge badge-green">Default</span>')
        if status == "overdue":
            badges.append('<span class="badge badge-red">Overdue</span>')
        elif status == "approaching":
            badges.append('<span class="badge badge-amber">Approaching</span>')
        items_html.append(f"""
        <div class="shoe-card">
          <div class="shoe-card-head">
            <div>
              <div class="shoe-name">{name}</div>
              <div class="shoe-meta">{total_mi:.1f} / {max_mi:.0f} mi ({pct:.0f}%) · {int(s.get('run_count') or 0)} runs</div>
            </div>
            <div style="display:flex;gap:6px;">{"".join(badges)}</div>
          </div>
          <div class="shoe-bar-track">
            <div class="shoe-bar-fill {bar_cls}" style="width:{bar_pct:.1f}%;"></div>
          </div>
        </div>
        """)

    return f"""
    <section class="section" id="shoe-rotation">
      <div class="section-head">
        <div>
          <h2 style="margin:0;">Shoe Rotation</h2>
          <div class="stat-sub">{len(shoes)} active shoe{"s" if len(shoes) != 1 else ""}</div>
        </div>
        <a class="pill-link" href="shoes.html">Manage Shoes →</a>
      </div>
      <div class="shoe-list">{"".join(items_html)}</div>
    </section>
    """


def render_dashboard_page(
    runs: list[dict[str, Any]],
    briefings: dict[str, dict[str, Any]],
    checkins: list[dict[str, Any]],
    lifts_by_date: dict[str, list[dict[str, str]]],
    athlete_name: str,
    strength_sheet_id: str | None = None,
    shoe_summary: dict[str, Any] | None = None,
) -> str:
    """Render the main Training Coach dashboard (index.html)."""
    today = date.today()
    today_iso = today.strftime("%Y-%m-%d")
    cur_monday = today - timedelta(days=today.weekday())
    d7 = today - timedelta(days=7)

    # Stats
    wk_mi, wk_runs = 0.0, 0
    mi_7, cnt_7 = 0.0, 0
    runs_by_date: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for r in runs:
        ds = str(r.get("date") or "")[:10]
        dist = float(r.get("distance_mi") or 0.0)
        easy = float(r.get("easy_pct") or 0.0)
        mod = float(r.get("moderate_pct") or 0.0)
        hard = float(r.get("hard_pct") or 0.0)
        tone = ""
        if easy + mod + hard > 0:
            zpct = r.get("hr_zone_pct") or {}
            if hard >= 25.0 or (hard >= mod and hard >= easy):
                z4 = float(zpct.get("z4") or 0.0)
                z5 = float(zpct.get("z5") or 0.0)
                tone = "red" if (z5 >= 10.0 or z5 >= z4) else "accent"
            elif mod >= 30.0 or mod >= easy:
                tone = "amber"
            else:
                tone = "blue" if float(zpct.get("z1") or 0.0) > float(zpct.get("z2") or 0.0) else "green"
        if ds:
            runs_by_date[ds].append({
                "id": str(r["id"]),
                "name": r.get("name") or "Run",
                "dist": round(dist, 2),
                "hr": round(float(r["average_heartrate"])) if r.get("average_heartrate") else None,
                "tone": tone,
            })
            try:
                rd = datetime.strptime(ds, "%Y-%m-%d").date()
                if rd >= cur_monday:
                    wk_mi += dist
                    wk_runs += 1
                if rd >= d7:
                    mi_7 += dist
                    cnt_7 += 1
            except ValueError:
                pass

    # Choose default briefing: today if present, else latest available <= today, else latest
    briefing_dates = sorted(briefings.keys(), reverse=True)
    default_briefing_date = ""
    if today_iso in briefings:
        default_briefing_date = today_iso
    else:
        past_or_today = [d for d in briefing_dates if d <= today_iso]
        default_briefing_date = past_or_today[0] if past_or_today else (briefing_dates[0] if briefing_dates else "")

    active_briefing = briefings.get(default_briefing_date, {})
    latest_checkin = checkins[0] if checkins else None

    # Pre-render initial briefing sections
    scorecard_html = "".join(f"<li>{item}</li>" for item in active_briefing.get("scorecard", [])) or "<li class='muted'>No scorecard available.</li>"
    notes_html = "".join(f"<li>{item}</li>" for item in active_briefing.get("notes", [])) or "<li class='muted'>No coaching notes for this date.</li>"
    recap_html = "".join(f"<li>{item}</li>" for item in active_briefing.get("recap", [])) or "<li class='muted'>No weekly recap items yet.</li>"
    scorecard_meta = f" ({esc(active_briefing['scorecard_meta'])})" if active_briefing.get("scorecard_meta") else ""

    briefing_opts = "".join(
        f'<option value="{esc(d)}"{" selected" if d == default_briefing_date else ""}>{esc(d)}</option>'
        for d in briefing_dates
    )

    # Latest check-in section
    if latest_checkin:
        checkin_body = markdown_to_html(latest_checkin["markdown"], checkin_link_prefix="checkins/")
        latest_checkin_html = f"""
        <section class="section" id="checkin">
          <div class="section-head">
            <div>
              <h2 style="margin:0;">Latest Coach Check-In</h2>
              <div class="stat-sub">{esc(latest_checkin['title'])}</div>
            </div>
            <a class="pill-link" href="checkins/{esc(latest_checkin['stem'])}.html">Open Full Page →</a>
          </div>
          <div class="md-body">{checkin_body}</div>
        </section>
        """
    else:
        latest_checkin_html = ""

    # Past check-ins list
    if checkins:
        past_cards = []
        for c in checkins:
            past_cards.append(f"""
            <a class="run-card" href="checkins/{esc(c['stem'])}.html">
              <div class="run-card-top">
                <div>
                  <div class="run-title">{esc(c['title'])}</div>
                  <div class="run-date">{esc(fmt_short_date(c['date']))}</div>
                </div>
                <span class="badge badge-neutral">Check-In</span>
              </div>
            </a>
            """)
        past_checkins_html = f"""
        <section class="section" id="past-checkins">
          <h2>Coach Check-Ins ({len(checkins)})</h2>
          <div class="run-list">{"".join(past_cards)}</div>
        </section>
        """
    else:
        past_checkins_html = ""

    sheet_link_html = (
        f'<a class="pill-link" href="https://docs.google.com/spreadsheets/d/{esc(strength_sheet_id)}/edit" target="_blank" rel="noopener">📋 Lifting Tracker</a>'
        if strength_sheet_id
        else ""
    )

    dashboard_payload = {
        "today": today_iso,
        "defaultBriefingDate": default_briefing_date,
        "runsByDate": dict(runs_by_date),
        "liftsByDate": lifts_by_date,
        "briefingsByDate": briefings,
    }
    payload_json = json.dumps(dashboard_payload, separators=(",", ":")).replace("</", "<\\/")

    shoe_rotation_html = _render_shoe_rotation_card(shoe_summary)

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  {render_pwa_head(root="")}
  <title>Training Coach</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="assets/style.css">
  <script src="assets/theme.js" defer></script>
  <script src="assets/dashboard.js" defer></script>
</head>
<body>
  <div class="container">
    {render_topbar("dashboard", root="", is_detail=False)}

    <header class="hero">
      <h1>Training Dashboard</h1>
      <div class="hero-stats">
        <div class="stat-box">
          <div class="stat-label">This Week</div>
          <div class="stat-val">{wk_mi:.1f} mi</div>
          <div class="stat-sub">{wk_runs} run{"s" if wk_runs != 1 else ""}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Last 7 Days</div>
          <div class="stat-val">{mi_7:.1f} mi</div>
          <div class="stat-sub">{cnt_7} run{"s" if cnt_7 != 1 else ""}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Latest Briefing</div>
          <div class="stat-val" style="font-size:18px;">{esc(fmt_short_date(default_briefing_date)) if default_briefing_date else "—"}</div>
          <div class="stat-sub">{len(briefings)} archived</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Latest Check-In</div>
          <div class="stat-val" style="font-size:18px;">{esc(fmt_short_date(latest_checkin['date'])) if latest_checkin else "—"}</div>
          <div class="stat-sub">{len(checkins)} total</div>
        </div>
      </div>
    </header>

    <section class="section">
      <div class="section-head">
        <div>
          <h2 style="margin:0;" id="cal-month-label">Calendar</h2>
          <div class="stat-sub">Click a run to open its report, or click a day with a dot to view its briefing</div>
        </div>
        <div class="cal-controls">
          <button type="button" id="cal-prev" class="cal-btn" aria-label="Previous month">‹</button>
          <button type="button" id="cal-today" class="cal-btn">Today</button>
          <button type="button" id="cal-next" class="cal-btn" aria-label="Next month">›</button>
        </div>
      </div>
      <div class="cal-weekdays">
        <div>Mon</div><div>Tue</div><div>Wed</div><div>Thu</div><div>Fri</div><div>Sat</div><div>Sun</div>
      </div>
      <div id="cal-grid" class="cal-grid"></div>
    </section>

    <section class="section" id="briefing-section">
      <div class="section-head">
        <div>
          <h2 style="margin:0;">Daily Briefing</h2>
          <div class="stat-sub" id="briefing-subtitle">Showing {esc(default_briefing_date or "none")}</div>
        </div>
        <div class="nav-links">
          <select id="briefing-date-select" class="range-select" aria-label="Select briefing date">{briefing_opts}</select>
        </div>
      </div>

      <div class="briefing-grid">
        <div class="briefing-card">
          <h3 id="scorecard-heading">📊 Weekly Scorecard{scorecard_meta}</h3>
          <ul id="scorecard-list" class="briefing-list">{scorecard_html}</ul>
        </div>
        <div class="briefing-card">
          <h3>🏃 Weekly Recap</h3>
          <ul id="recap-list" class="briefing-list">{recap_html}</ul>
        </div>
      </div>

      <div class="briefing-card" style="margin-top:12px;">
        <h3>🧠 Coaching Notes</h3>
        <ul id="notes-list" class="briefing-list">{notes_html}</ul>
      </div>
    </section>

    {shoe_rotation_html}
    {latest_checkin_html}
    {past_checkins_html}

    <script id="dashboard-data" type="application/json">{payload_json}</script>
    <div class="footer">Generated {datetime.now().strftime("%Y-%m-%d %H:%M")}</div>
  </div>
</body>
</html>
"""
