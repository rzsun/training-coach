#!/usr/bin/env python3
"""CLI helper for managing running shoes in data/shoes/.

Usage:
  python3 scripts/shoes.py status
  python3 scripts/shoes.py add --brand ASICS --model "Superblast 2" [--max-miles 400] [--initial-miles 0] [--default]
  python3 scripts/shoes.py set-default <shoe_id>
  python3 scripts/shoes.py retire <shoe_id> [--date YYYY-MM-DD]
  python3 scripts/shoes.py assign <activity_id> <shoe_id>
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from typing import Any

from compute_shoe_mileage import (
    ASSIGNMENTS_PATH,
    SHOES_PATH,
    compute_shoe_summary,
)


def _load_shoes() -> list[dict[str, Any]]:
    if not SHOES_PATH.exists():
        return []
    return json.loads(SHOES_PATH.read_text(encoding="utf-8"))


def _save_shoes(shoes: list[dict[str, Any]]) -> None:
    SHOES_PATH.parent.mkdir(parents=True, exist_ok=True)
    SHOES_PATH.write_text(json.dumps(shoes, indent=2) + "\n", encoding="utf-8")


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "shoe"


def _unique_id(base: str, existing_ids: set[str]) -> str:
    if base not in existing_ids:
        return base
    n = 2
    while f"{base}-{n}" in existing_ids:
        n += 1
    return f"{base}-{n}"


def cmd_add(args: argparse.Namespace) -> None:
    shoes = _load_shoes()
    existing_ids = {str(s.get("id")) for s in shoes}
    brand = args.brand.strip()
    model = args.model.strip()
    name = (args.name.strip() if args.name else f"{brand} {model}").strip()
    shoe_id = _unique_id(_slugify(name), existing_ids)

    has_active_default = any(
        s.get("is_default") and s.get("status", "active") == "active"
        for s in shoes
    )
    make_default = bool(args.default) or not has_active_default
    if make_default:
        for s in shoes:
            s["is_default"] = False

    new_shoe = {
        "id": shoe_id,
        "brand": brand,
        "model": model,
        "name": name,
        "status": "active",
        "is_default": make_default,
        "initial_miles": round(float(args.initial_miles), 2),
        "max_miles": round(float(args.max_miles), 2),
        "acquired_date": args.acquired_date or date.today().isoformat(),
        "retired_date": None,
        "notes": args.notes or "",
    }
    shoes.append(new_shoe)
    _save_shoes(shoes)
    compute_shoe_summary()
    print(f"Added shoe '{name}' (id: {shoe_id}{', default' if make_default else ''}).")


def cmd_set_default(args: argparse.Namespace) -> None:
    shoes = _load_shoes()
    target = next((s for s in shoes if s.get("id") == args.shoe_id), None)
    if not target:
        sys.exit(f"Shoe not found: {args.shoe_id}")
    if target.get("status") == "retired":
        sys.exit(f"Cannot set retired shoe '{args.shoe_id}' as default.")
    for s in shoes:
        s["is_default"] = s.get("id") == args.shoe_id
    _save_shoes(shoes)
    compute_shoe_summary()
    print(f"Set default shoe to '{target.get('name', args.shoe_id)}' ({args.shoe_id}).")


def cmd_retire(args: argparse.Namespace) -> None:
    shoes = _load_shoes()
    target = next((s for s in shoes if s.get("id") == args.shoe_id), None)
    if not target:
        sys.exit(f"Shoe not found: {args.shoe_id}")
    target["status"] = "retired"
    target["is_default"] = False
    target["retired_date"] = args.date or date.today().isoformat()
    _save_shoes(shoes)
    compute_shoe_summary()
    print(f"Retired shoe '{target.get('name', args.shoe_id)}' ({args.shoe_id}).")


def cmd_assign(args: argparse.Namespace) -> None:
    shoes = _load_shoes()
    target = next((s for s in shoes if s.get("id") == args.shoe_id), None)
    if not target:
        sys.exit(f"Shoe not found: {args.shoe_id}")
    assignments: dict[str, str] = {}
    if ASSIGNMENTS_PATH.exists():
        assignments = json.loads(ASSIGNMENTS_PATH.read_text(encoding="utf-8"))
    assignments[str(args.activity_id)] = args.shoe_id
    ASSIGNMENTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    ASSIGNMENTS_PATH.write_text(
        json.dumps(assignments, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    compute_shoe_summary()
    print(f"Assigned run {args.activity_id} -> '{target.get('name', args.shoe_id)}' ({args.shoe_id}).")


def cmd_status(_args: argparse.Namespace) -> None:
    if not SHOES_PATH.exists():
        print("No shoes configured yet. Run: python3 scripts/shoes.py add --brand ... --model ...")
        return
    summary = compute_shoe_summary()
    rows = summary.get("shoes", [])
    if not rows:
        print("No shoes configured yet.")
        return

    print(f"{'ID':<24} | {'Name':<24} | {'Miles':>13} | {'Pct':>5} | {'Runs':>4} | {'Status'}")
    print("-" * 92)
    for r in rows:
        miles_s = f"{r['total_miles']:.1f}/{r['max_miles']:.0f}"
        pct_s = f"{r['pct_used']:.0f}%" if r.get("pct_used") is not None else "—"
        status_parts = [r["retirement_status"]]
        if r.get("is_default"):
            status_parts.append("default")
        print(
            f"{r['id']:<24} | {r['name']:<24} | {miles_s:>13} | {pct_s:>5} | "
            f"{r['run_count']:>4} | {', '.join(status_parts)}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage running shoes.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Add a new shoe")
    p_add.add_argument("--brand", required=True, help="Shoe brand (e.g. ASICS)")
    p_add.add_argument("--model", required=True, help="Shoe model (e.g. Superblast 2)")
    p_add.add_argument("--name", default=None, help="Display name (defaults to '<brand> <model>')")
    p_add.add_argument("--initial-miles", type=float, default=0.0, help="Initial mileage (default: 0)")
    p_add.add_argument("--max-miles", type=float, default=400.0, help="Max mileage before retirement (default: 400)")
    p_add.add_argument("--default", action="store_true", help="Set as default shoe")
    p_add.add_argument("--acquired-date", default=None, help="Acquired date YYYY-MM-DD (default: today)")
    p_add.add_argument("--notes", default="", help="Optional notes")
    p_add.set_defaults(func=cmd_add)

    p_def = sub.add_parser("set-default", help="Set the default active shoe")
    p_def.add_argument("shoe_id", help="Shoe ID")
    p_def.set_defaults(func=cmd_set_default)

    p_ret = sub.add_parser("retire", help="Retire a shoe")
    p_ret.add_argument("shoe_id", help="Shoe ID")
    p_ret.add_argument("--date", default=None, help="Retired date YYYY-MM-DD (default: today)")
    p_ret.set_defaults(func=cmd_retire)

    p_asg = sub.add_parser("assign", help="Assign a run to a shoe")
    p_asg.add_argument("activity_id", help="Activity ID")
    p_asg.add_argument("shoe_id", help="Shoe ID")
    p_asg.set_defaults(func=cmd_assign)

    p_st = sub.add_parser("status", help="Show shoe rotation status")
    p_st.set_defaults(func=cmd_status)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
