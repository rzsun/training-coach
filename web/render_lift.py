"""Render Lift Reports (lifts/index.html and lifts/<week_of>.html)."""

from __future__ import annotations

import csv
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any

from .formatting import esc, fmt_short_date, render_pwa_head, render_topbar

# Exercise tier classifier (matches scripts/compute_strength_metrics.py)
_TIER2_OVERRIDE_RE = re.compile(
    r"\b(?:split\s*squat|bulgarian|pistol|goblet|leg\s*press|hack\s*squat|lunge|step[- ]?up)\b",
    re.IGNORECASE,
)
_TIER1_RE = re.compile(
    r"\b(?:squat|deadlift|rdl|romanian|trap\s*bar|sumo|good\s*morning|hip\s*thrust|clean|snatch)\b",
    re.IGNORECASE,
)
_TIER2_RE = re.compile(
    r"\b(?:bench|press|ohp|overhead|incline|pull[- ]?ups?|chin[- ]?ups?|rows?|pulldowns?|dips?|push[- ]?ups?|pushups?)\b",
    re.IGNORECASE,
)


def _exercise_tier(name: str) -> int:
    if _TIER2_OVERRIDE_RE.search(name):
        return 2
    if _TIER1_RE.search(name):
        return 1
    if _TIER2_RE.search(name):
        return 2
    return 3


def _difficulty_colors(diff: str) -> tuple[str, str]:
    """Return (fg_var, bg_var) matching 5-zone HR scale: Blue -> Green -> Amber -> Orange -> Red."""
    d = diff.lower()
    if d == "light":
        return ("var(--blue)", "var(--blue-soft)")
    if d == "moderate":
        return ("var(--green)", "var(--green-soft)")
    if d == "challenging":
        return ("var(--amber)", "var(--amber-soft)")
    if d == "hard":
        return ("var(--accent)", "var(--accent-soft)")
    if d == "very hard":
        return ("var(--red)", "var(--red-soft)")
    return ("var(--muted)", "var(--surface-2)")


def _difficulty_badge(diff: str, t_inol: float | None = None) -> str:
    if not t_inol:
        return ""
    fg, bg = _difficulty_colors(diff)
    return (
        f'<span class="badge" style="color:{fg};background:{bg};">'
        f'{t_inol:.2f} · {esc(diff)}</span>'
    )


def _tier_pill(tier: int) -> str:
    if tier == 1:
        return '<span class="badge" style="color:var(--purple);background:var(--purple-soft);font-size:11px;padding:1px 6px;">T1</span>'
    if tier == 2:
        return '<span class="badge" style="color:var(--blue);background:var(--blue-soft);font-size:11px;padding:1px 6px;">T2</span>'
    return '<span class="badge" style="color:var(--green);background:var(--green-soft);font-size:11px;padding:1px 6px;">T3</span>'


def _render_tier_bar(metrics: dict[str, Any]) -> str:
    tier_inol = metrics.get("tier_inol") or {}
    t1 = float(tier_inol.get("1") or 0.0)
    t2 = float(tier_inol.get("2") or 0.0)
    t3 = float(tier_inol.get("3") or 0.0)
    total = t1 + t2 + t3
    if total <= 0:
        return ""
    p1 = (t1 / total) * 100.0
    p2 = (t2 / total) * 100.0
    p3 = (t3 / total) * 100.0
    return f"""
      <div style="margin-top:16px;padding-top:12px;border-top:1px solid var(--border);">
        <div style="display:flex;height:8px;border-radius:999px;overflow:hidden;background:var(--surface-2);margin-bottom:8px;">
          <div style="width:{p1:.1f}%;background:var(--purple);"></div>
          <div style="width:{p2:.1f}%;background:var(--blue);"></div>
          <div style="width:{p3:.1f}%;background:var(--green);"></div>
        </div>
        <div style="display:flex;gap:14px;flex-wrap:wrap;font-size:12px;color:var(--muted);">
          <span><strong style="color:var(--purple)">{p1:.0f}%</strong> Tier 1 Heavy ({t1:.2f})</span>
          <span><strong style="color:var(--blue)">{p2:.0f}%</strong> Tier 2 Compound ({t2:.2f})</span>
          <span><strong style="color:var(--green)">{p3:.0f}%</strong> Tier 3 Accessory ({t3:.2f})</span>
        </div>
      </div>"""


def load_strength_log(data_dir: Path) -> dict[str, Any]:
    path = data_dir / "strength" / "strength_log.json"
    if not path.exists():
        return {"sessions": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"sessions": []}


def load_strength_metrics(data_dir: Path) -> dict[str, dict[str, Any]]:
    path = data_dir / "strength" / "strength_metrics.json"
    if not path.exists():
        return {}
    try:
        items = json.loads(path.read_text(encoding="utf-8"))
        return {str(m.get("id")): m for m in items if m.get("id")}
    except Exception:
        return {}


def load_all_lift_sessions(data_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Merge active sessions from strength_log.json with historical strength_workouts.csv."""
    slog = load_strength_log(data_dir)
    metrics_by_id = load_strength_metrics(data_dir)
    sessions_by_id: dict[str, dict[str, Any]] = {}

    for s in slog.get("sessions") or []:
        wk = str(s.get("week_of") or "")
        if not wk:
            continue
        item = dict(s)
        item["id"] = wk
        item["date"] = str(s.get("date") or wk)[:10]
        item["source"] = "tracker"
        sessions_by_id[wk] = item

    csv_path = data_dir / "strength" / "strength_workouts.csv"
    if csv_path.exists():
        grouped: dict[str, list[dict[str, str]]] = {}
        with csv_path.open("r", encoding="utf-8", newline="") as f:
            for row in csv.DictReader(f):
                d = (row.get("date") or "").strip()[:10]
                if not d:
                    continue
                if (row.get("has_logged_sets") or "").strip().lower() == "false":
                    continue
                grouped.setdefault(d, []).append(row)

        for d, rows in grouped.items():
            if d in sessions_by_id:
                continue
            sets: list[dict[str, Any]] = []
            tabs = []
            for r in rows:
                tab = (r.get("tab") or "").strip()
                if tab and tab not in tabs:
                    tabs.append(tab)
                ex = (r.get("exercise") or "").strip()
                wt_raw = (r.get("weight_lbs") or "").strip()
                if wt_raw.endswith(".0"):
                    wt_raw = wt_raw[:-2]
                tgt = (r.get("target_reps") or "").strip()
                note = (r.get("notes") or "").strip()
                rep_vals = [
                    (r.get(f"set_{k}") or "").strip()
                    for k in range(1, 6)
                    if (r.get(f"set_{k}") or "").strip()
                ]
                if rep_vals:
                    for rep in rep_vals:
                        sets.append({
                            "exercise": ex,
                            "weight": wt_raw,
                            "target": tgt,
                            "actual": rep,
                            "coach": (r.get("section") or "").strip(),
                            "notes": note,
                            "is_warmup": False,
                        })
                        note = ""  # show row note once
                elif (r.get("total_reps") or "").strip():
                    sets.append({
                        "exercise": ex,
                        "weight": wt_raw,
                        "target": tgt,
                        "actual": (r.get("total_reps") or "").strip(),
                        "coach": (r.get("section") or "").strip(),
                        "notes": note,
                        "is_warmup": False,
                    })
            if not sets:
                continue
            sessions_by_id[d] = {
                "id": d,
                "date": d,
                "week_of": d,
                "label": f"Lift — {fmt_short_date(d)}",
                "coach": " · ".join(tabs[:2]) if tabs else "Historical Log",
                "notes": "",
                "status": "completed",
                "completed": True,
                "skipped": False,
                "source": "history",
                "sets": sets,
            }

    sessions = sorted(sessions_by_id.values(), key=lambda s: str(s.get("date") or ""), reverse=True)
    for s in sessions:
        sid = str(s.get("id") or s.get("week_of") or "")
        if sid in metrics_by_id:
            s["metrics"] = metrics_by_id[sid]
    return sessions, slog


def _parse_num(val: Any) -> float | None:
    if val is None:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", str(val))
    return float(m.group(1)) if m else None


def _session_stats(sess: dict[str, Any]) -> dict[str, Any]:
    sets = sess.get("sets") or []
    working = [s for s in sets if not s.get("is_warmup")]
    warmups = [s for s in sets if s.get("is_warmup")]
    exercises: list[str] = []
    top_by_ex: dict[str, str] = {}
    volume_lb = 0.0

    for s in working:
        ex = str(s.get("exercise") or "").strip()
        if ex and ex not in exercises:
            exercises.append(ex)
        w = _parse_num(s.get("weight"))
        reps = _parse_num(s.get("actual"))
        if w is not None and reps is not None:
            volume_lb += w * reps
        if ex and ex not in top_by_ex and s.get("weight"):
            top_by_ex[ex] = str(s.get("weight"))

    return {
        "working_count": len(working),
        "warmup_count": len(warmups),
        "exercise_count": len(exercises),
        "exercises": exercises,
        "top_by_ex": top_by_ex,
        "volume_lb": volume_lb,
    }


def _status_badge(sess: dict[str, Any]) -> str:
    if sess.get("completed"):
        return '<span class="badge badge-faster">Completed</span>'
    if sess.get("skipped"):
        return '<span class="badge badge-slower">Skipped</span>'
    status = str(sess.get("status") or "planned").title()
    return f'<span class="badge badge-neutral">{esc(status)}</span>'


def render_lifts_index_page(sessions: list[dict[str, Any]], strength_log: dict[str, Any]) -> str:
    completed = [s for s in sessions if s.get("completed") and not s.get("skipped")]
    total_working = sum(_session_stats(s)["working_count"] for s in completed)
    latest_wk = completed[0].get("week_of") if completed else (sessions[0].get("week_of") if sessions else "")
    next_act = (strength_log.get("next_action") or {}).get("action", "—")

    cards = []
    for s in sessions:
        wk = str(s.get("week_of") or "")
        if not wk:
            continue
        st = _session_stats(s)
        ex_summary = " · ".join(
            f"{ex} {st['top_by_ex'][ex]}" if ex in st["top_by_ex"] else ex
            for ex in st["exercises"][:4]
        ) or "No sets logged"
        vol_str = f"{st['volume_lb']:,.0f} lb" if st["volume_lb"] > 0 else "—"
        m = s.get("metrics") or {}
        t_inol = m.get("tiered_inol")
        diff = m.get("difficulty") or ""
        fg, _ = _difficulty_colors(diff)
        border_style = f' style="border-left:3px solid {fg};"' if t_inol else ""
        diff_badge = _difficulty_badge(diff, t_inol)
        cards.append(f"""
        <a class="run-card"{border_style} href="{esc(wk)}.html">
          <div class="run-card-top">
            <div>
              <div class="run-title">{esc(s.get('label') or f'Week of {wk}')}</div>
              <div class="run-date">{esc(s.get('coach') or fmt_short_date(wk))}</div>
            </div>
            <div style="display:flex;gap:6px;align-items:center;">
              {diff_badge}
              {_status_badge(s)}
            </div>
          </div>
          <div class="run-card-stats">
            <span><strong>{st['working_count']}</strong> working sets</span>
            <span>Vol <strong>{vol_str}</strong></span>
            <span>{esc(ex_summary)}</span>
          </div>
        </a>
        """)

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  {render_pwa_head(root="../")}
  <title>Lift Reports</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="../assets/style.css">
  <script src="../assets/theme.js" defer></script>
</head>
<body>
  <div class="container">
    {render_topbar("lifts", root="../", is_detail=False)}

    <header class="hero">
      <div class="hero-header">
        <h1>Lift Reports</h1>
        <a class="btn btn-primary btn-sm" href="log.html">🏋️ Log Lifts</a>
      </div>
      <div class="hero-stats">
        <div class="stat-box">
          <div class="stat-label">Completed</div>
          <div class="stat-val">{len(completed)}</div>
          <div class="stat-sub">of {len(sessions)} logged</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Working Sets</div>
          <div class="stat-val">{total_working}</div>
          <div class="stat-sub">completed total</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Latest Session</div>
          <div class="stat-val" style="font-size:18px;">{esc(fmt_short_date(latest_wk)) if latest_wk else "—"}</div>
          <div class="stat-sub">{esc(latest_wk or "—")}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Current Block</div>
          <div class="stat-val" style="font-size:16px;">{esc(str(next_act).replace("_", " ").title())}</div>
          <div class="stat-sub">tracker status</div>
        </div>
      </div>
    </header>

    <div class="run-list">
      {"".join(cards) or '<div class="section muted">No strength sessions logged yet.</div>'}
    </div>

    <div class="footer">Generated {datetime.now().strftime("%Y-%m-%d %H:%M")}</div>
  </div>
</body>
</html>
"""


def render_lift_page(sess: dict[str, Any], prev_wk: str | None, next_wk: str | None) -> str:
    wk = str(sess.get("week_of") or "")
    st = _session_stats(sess)
    vol_str = f"{st['volume_lb']:,.0f} lb" if st["volume_lb"] > 0 else "—"
    m = sess.get("metrics") or {}
    t_inol = m.get("tiered_inol")
    diff = m.get("difficulty") or "Unlogged"
    load_fg, _ = _difficulty_colors(diff)
    load_val = f'<span style="color:{load_fg};">{t_inol:.2f}</span>' if t_inol else "—"
    load_sub = f"{diff} · Tiered INOL" if t_inol else "Tiered INOL"
    tier_bar_html = _render_tier_bar(m)

    rows = []
    for s in sess.get("sets") or []:
        is_w = bool(s.get("is_warmup"))
        row_cls = ' style="opacity:0.6;"' if is_w else ""
        ex_name = str(s.get("exercise") or "—")
        tier = _exercise_tier(ex_name)
        type_lbl = (
            '<span style="color:var(--muted);font-size:12px;">Warmup</span>'
            if is_w
            else '<span class="badge" style="color:var(--accent);background:var(--accent-soft);font-size:11px;padding:1px 7px;">Working</span>'
        )
        rows.append(
            f"<tr{row_cls}>"
            f'<td><div style="display:flex;align-items:center;gap:6px;">{_tier_pill(tier)}<span>{esc(ex_name)}</span></div></td>'
            f"<td>{type_lbl}</td>"
            f"<td>{esc(s.get('weight') or '—')}</td>"
            f"<td>{esc(s.get('target') or '—')}</td>"
            f"<td><strong>{esc(s.get('actual') or '—')}</strong></td>"
            f"<td>{esc(s.get('coach') or '—')}</td>"
            f"<td>{esc(s.get('notes') or '—')}</td>"
            f"</tr>"
        )

    notes_html = (
        f'<section class="section"><h2>Session Notes</h2><p>{esc(sess["notes"])}</p></section>'
        if sess.get("notes")
        else ""
    )

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  {render_pwa_head(root="../")}
  <title>{esc(sess.get('label') or f'Week of {wk}')} — Lift Report</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="../assets/style.css">
  <script src="../assets/theme.js" defer></script>
</head>
<body>
  <div class="container">
    {render_topbar("lifts", root="../", is_detail=True)}

    <header class="hero">
      <div class="hero-header">
        <h1>{esc(sess.get('label') or f'Week of {wk}')}</h1>
        <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap;">
          {f'<a class="btn btn-primary btn-sm" href="log.html?week={esc(wk)}">✏️ Log / Edit</a>' if sess.get("source") == "tracker" else ""}
          {_difficulty_badge(diff, t_inol)}
          {_status_badge(sess)}
        </div>
      </div>
      <div class="hero-stats">
        <div class="stat-box">
          <div class="stat-label">Workout Load</div>
          <div class="stat-val">{load_val}</div>
          <div class="stat-sub">{esc(load_sub)}</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Working Sets</div>
          <div class="stat-val">{st['working_count']}</div>
          <div class="stat-sub">{st['warmup_count']} warmup · {st['exercise_count']} lifts</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Working Volume</div>
          <div class="stat-val">{vol_str}</div>
          <div class="stat-sub">weight × reps</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Week Of</div>
          <div class="stat-val" style="font-size:18px;">{esc(fmt_short_date(wk))}</div>
          <div class="stat-sub">{esc(wk)}</div>
        </div>
      </div>
      {tier_bar_html}
    </header>

    {notes_html}

    <section class="section">
      <h2>Sets &amp; Progression</h2>
      <div class="table-wrap">
        <table class="table">
          <thead>
            <tr>
              <th>Exercise</th>
              <th>Type</th>
              <th>Weight</th>
              <th>Target</th>
              <th>Actual</th>
              <th>Coach</th>
              <th>Notes</th>
            </tr>
          </thead>
          <tbody>
            {"".join(rows)}
          </tbody>
        </table>
      </div>
    </section>

    <nav class="pager">
      <div>{f'<a href="{esc(prev_wk)}.html">← Newer Lift</a>' if prev_wk else ""}</div>
      <div>{f'<a href="{esc(next_wk)}.html">Older Lift →</a>' if next_wk else ""}</div>
    </nav>

    <div class="footer">Week of {esc(wk)}</div>
  </div>
</body>
</html>
"""
