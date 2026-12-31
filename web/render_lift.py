"""Render Lift Reports (lifts/index.html and lifts/<week_of>.html)."""

from __future__ import annotations

import csv
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any

from .formatting import esc, fmt_short_date, render_topbar


def load_strength_log(data_dir: Path) -> dict[str, Any]:
    path = data_dir / "strength" / "strength_log.json"
    if not path.exists():
        return {"sessions": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"sessions": []}


def load_all_lift_sessions(data_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Merge active sessions from strength_log.json with historical strength_workouts.csv."""
    slog = load_strength_log(data_dir)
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
        cards.append(f"""
        <a class="run-card" href="{esc(wk)}.html">
          <div class="run-card-top">
            <div>
              <div class="run-title">{esc(s.get('label') or f'Week of {wk}')}</div>
              <div class="run-date">{esc(s.get('coach') or fmt_short_date(wk))}</div>
            </div>
            {_status_badge(s)}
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
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Lift Reports</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="../assets/style.css">
  <script src="../assets/theme.js" defer></script>
</head>
<body>
  <div class="container">
    {render_topbar("lifts", root="../", is_detail=False)}

    <header class="hero">
      <div class="hero-kicker">Strength Log</div>
      <h1>Lift Reports</h1>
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

    rows = []
    for s in sess.get("sets") or []:
        is_w = bool(s.get("is_warmup"))
        row_cls = ' style="opacity:0.65;"' if is_w else ""
        type_lbl = "Warmup" if is_w else "<strong>Working</strong>"
        rows.append(
            f"<tr{row_cls}>"
            f"<td>{esc(s.get('exercise') or '—')}</td>"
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
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(sess.get('label') or f'Week of {wk}')} — Lift Report</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="../assets/style.css">
  <script src="../assets/theme.js" defer></script>
</head>
<body>
  <div class="container">
    {render_topbar("lifts", root="../", is_detail=True)}

    <header class="hero">
      <div class="hero-kicker">Strength Session · {esc(sess.get('coach') or wk)}</div>
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <h1 style="margin:6px 0 0;">{esc(sess.get('label') or f'Week of {wk}')}</h1>
        {_status_badge(sess)}
      </div>
      <div class="hero-stats">
        <div class="stat-box">
          <div class="stat-label">Working Sets</div>
          <div class="stat-val">{st['working_count']}</div>
          <div class="stat-sub">{st['warmup_count']} warmup</div>
        </div>
        <div class="stat-box">
          <div class="stat-label">Exercises</div>
          <div class="stat-val">{st['exercise_count']}</div>
          <div class="stat-sub">movements</div>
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
