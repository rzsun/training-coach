#!/usr/bin/env python3
"""Compute deterministic Tiered INOL strength workout difficulty metrics.

Reads:
  - data/strength/strength_log.json (active tracker)
  - data/strength/strength_workouts.csv (historical log, optional)

Writes:
  - data/strength/strength_metrics.json (newest-first list of session metrics)

Formula (Tiered INOL):
  - Rolling 180-day e1RM per canonical exercise via Epley: weight * (1 + reps / 30)
  - %1RM = clamp(weight / rolling_e1rm * 100, 30, 95)
  - Set INOL = reps / (100 - %1RM)  (fallback: 0.25 per working set for BW/unweighted)
  - Tiered INOL = Set INOL * exercise_tier_multiplier
      Tier 1 (1.5x): Heavy bilateral lower/posterior compounds (Squat, Deadlift, RDL, ...)
      Tier 2 (1.0x): Upper compounds & unilateral lower (Bench, Press, Pull-up, Row, ...)
      Tier 3 (0.5x): Isolations, accessories, core

Usage:
  python3 scripts/compute_strength_metrics.py
"""

from __future__ import annotations

import csv
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
from typing import Any

from config import STRENGTH_DIR

# Order matters: check Tier 2 unilateral/machine overrides before Tier 1 squat/deadlift
TIER2_OVERRIDE_RE = re.compile(
    r"\b(?:split\s*squat|bulgarian|pistol|goblet|leg\s*press|hack\s*squat|lunge|step[- ]?up)\b",
    re.IGNORECASE,
)
TIER1_RE = re.compile(
    r"\b(?:squat|deadlift|rdl|romanian|trap\s*bar|sumo|good\s*morning|hip\s*thrust|clean|snatch)\b",
    re.IGNORECASE,
)
TIER2_RE = re.compile(
    r"\b(?:bench|press|ohp|overhead|incline|pull[- ]?ups?|chin[- ]?ups?|rows?|pulldowns?|dips?|push[- ]?ups?|pushups?)\b",
    re.IGNORECASE,
)

BW_SET_INOL = 0.25
ROLLING_WINDOW_DAYS = 180


def canonical_exercise(name: str) -> str:
    s = name.strip().lower()
    s = re.sub(r"[-_]+", " ", s)
    s = re.sub(r"\s+", " ", s)
    # Normalize common plurals/variants
    s = re.sub(r"\bpull\s*ups?\b", "pull up", s)
    s = re.sub(r"\bchin\s*ups?\b", "chin up", s)
    s = re.sub(r"\bpush\s*ups?\b", "push up", s)
    return s


def exercise_tier(name: str) -> tuple[int, float]:
    """Return (tier_number, multiplier) for an exercise name."""
    if TIER2_OVERRIDE_RE.search(name):
        return (2, 1.0)
    if TIER1_RE.search(name):
        return (1, 1.5)
    if TIER2_RE.search(name):
        return (2, 1.0)
    return (3, 0.5)


def _parse_num(val: Any) -> float | None:
    if val is None:
        return None
    s = str(val).strip()
    if not s or s.upper() in ("BW", "BODYWEIGHT", "SKIPPED", "—", "-"):
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    return float(m.group(1)) if m else None


def epley_e1rm(weight: float, reps: float) -> float:
    if reps <= 1.0:
        return weight
    return weight * (1.0 + reps / 30.0)


def difficulty_label(tiered_inol: float) -> str:
    if tiered_inol <= 0:
        return "Unlogged"
    if tiered_inol < 2.0:
        return "Light"
    if tiered_inol < 3.5:
        return "Moderate"
    if tiered_inol < 5.0:
        return "Challenging"
    if tiered_inol < 7.0:
        return "Hard"
    return "Very Hard"


def load_raw_sessions(strength_dir: Path) -> list[dict[str, Any]]:
    """Merge strength_log.json and strength_workouts.csv into a unified session list."""
    sessions_by_id: dict[str, dict[str, Any]] = {}

    log_path = strength_dir / "strength_log.json"
    if log_path.exists():
        try:
            slog = json.loads(log_path.read_text(encoding="utf-8"))
            for s in slog.get("sessions") or []:
                wk = str(s.get("week_of") or "")
                if not wk:
                    continue
                item = dict(s)
                item["id"] = wk
                item["date"] = str(s.get("completed_date") or s.get("date") or wk)[:10]
                item["source"] = "tracker"
                sessions_by_id[wk] = item
        except Exception:
            pass

    csv_path = strength_dir / "strength_workouts.csv"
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
            for r in rows:
                ex = (r.get("exercise") or "").strip()
                wt_raw = (r.get("weight_lbs") or "").strip()
                if wt_raw.endswith(".0"):
                    wt_raw = wt_raw[:-2]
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
                            "actual": rep,
                            "is_warmup": False,
                        })
                elif (r.get("total_reps") or "").strip():
                    sets.append({
                        "exercise": ex,
                        "weight": wt_raw,
                        "actual": (r.get("total_reps") or "").strip(),
                        "is_warmup": False,
                    })
            if not sets:
                continue
            sessions_by_id[d] = {
                "id": d,
                "date": d,
                "week_of": d,
                "completed": True,
                "skipped": False,
                "source": "history",
                "sets": sets,
            }

    return list(sessions_by_id.values())


def compute_all_metrics(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute Tiered INOL chronologically with rolling 180-day e1RM per exercise."""
    chrono = sorted(sessions, key=lambda s: (str(s.get("date") or ""), str(s.get("id") or "")))
    # history[canon_ex] = list of (date_obj, e1rm)
    e1rm_history: dict[str, list[tuple[datetime, float]]] = {}
    results: list[dict[str, Any]] = []

    for sess in chrono:
        sid = str(sess.get("id") or sess.get("week_of") or "")
        date_str = str(sess.get("date") or sess.get("week_of") or "")[:10]
        try:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            dt = datetime(1970, 1, 1)

        sets = sess.get("sets") or []
        working = [s for s in sets if not s.get("is_warmup")]

        # First pass: update rolling e1RM history with this session's logged weighted sets
        # so %1RM never exceeds 100% on a PR day.
        session_e1rms: dict[str, float] = {}
        for s in working:
            ex = str(s.get("exercise") or "").strip()
            if not ex:
                continue
            w = _parse_num(s.get("weight"))
            reps = _parse_num(s.get("actual"))
            if w is not None and w > 0 and reps is not None and reps > 0:
                canon = canonical_exercise(ex)
                est = epley_e1rm(w, reps)
                if est > session_e1rms.get(canon, 0.0):
                    session_e1rms[canon] = est

        for canon, est in session_e1rms.items():
            e1rm_history.setdefault(canon, []).append((dt, est))

        cutoff = dt - timedelta(days=ROLLING_WINDOW_DAYS)

        def get_rolling_e1rm(canon: str) -> float | None:
            hist = e1rm_history.get(canon)
            if not hist:
                return None
            recent = [val for d_h, val in hist if d_h >= cutoff]
            if recent:
                return max(recent)
            return max(val for _, val in hist)

        raw_inol = 0.0
        tiered_inol = 0.0
        volume_lb = 0.0
        logged_working_sets = 0
        tier_breakdown = {"1": 0.0, "2": 0.0, "3": 0.0}

        for s in working:
            ex = str(s.get("exercise") or "").strip()
            if not ex:
                continue
            reps = _parse_num(s.get("actual"))
            if reps is None or reps <= 0:
                continue
            logged_working_sets += 1
            w = _parse_num(s.get("weight"))
            tier_num, mult = exercise_tier(ex)
            canon = canonical_exercise(ex)

            if w is not None and w > 0:
                volume_lb += w * reps
                ref_e1rm = get_rolling_e1rm(canon) or epley_e1rm(w, reps)
                pct_1rm = max(30.0, min(95.0, (w / ref_e1rm) * 100.0))
                set_inol = reps / (100.0 - pct_1rm)
            else:
                set_inol = BW_SET_INOL

            t_inol = set_inol * mult
            raw_inol += set_inol
            tiered_inol += t_inol
            tier_breakdown[str(tier_num)] += t_inol

        results.append({
            "id": sid,
            "date": date_str,
            "source": sess.get("source", "tracker"),
            "working_sets": len(working),
            "logged_working_sets": logged_working_sets,
            "volume_lb": round(volume_lb, 1),
            "raw_inol": round(raw_inol, 2),
            "tiered_inol": round(tiered_inol, 2),
            "difficulty": difficulty_label(tiered_inol),
            "tier_inol": {k: round(v, 2) for k, v in tier_breakdown.items()},
        })

    # Newest-first, matching run_metrics.json convention
    results.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    return results


def main() -> None:
    sessions = load_raw_sessions(STRENGTH_DIR)
    metrics = compute_all_metrics(sessions)
    out_path = STRENGTH_DIR / "strength_metrics.json"
    out_path.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    scored = [m["tiered_inol"] for m in metrics if m["tiered_inol"] > 0]
    if scored:
        scored_sorted = sorted(scored)
        n = len(scored_sorted)
        p25 = scored_sorted[n // 4]
        p50 = scored_sorted[n // 2]
        p75 = scored_sorted[(3 * n) // 4]
        print(
            f"Wrote {out_path.name}: {len(metrics)} session(s) ({n} scored). "
            f"Tiered INOL p25={p25:.2f}, median={p50:.2f}, p75={p75:.2f}, max={scored_sorted[-1]:.2f}"
        )
    else:
        print(f"Wrote {out_path.name}: {len(metrics)} session(s) (0 scored).")


if __name__ == "__main__":
    main()
