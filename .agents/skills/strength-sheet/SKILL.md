---
name: strength-sheet
description: Sync, inspect, or update the Google Sheet strength tracker (google.strength_sheet_id), including prepping new weekly lifting blocks, marking skipped weeks, and applying double progression.
---

# Strength Sheet Workflow (`google.strength_sheet_id`)

**Scope guardrail:** Only read `data/` (`data/profile.md`, `data/config.json`, `data/coaching/`, `data/strength/strength_log.json`) and run `scripts/sync_strength.py` / `gsheets`. Do not inspect `scripts/` source code unless a command errors.

## Sheet Layout & Formatting
- Use weekly blocks (`Week of YYYY-MM-DD`, ISO Monday) in **reverse chronological order (newest week at the top, starting at row 2 below the header row)**, formatted **1 row per set** with compact mobile-friendly headers (athlete logs on iPhone): `Lift | Wt | Tgt | Act | Coach | Notes`.
- Keep `Coach` (col E) guidance concise for small screens (brief set role, target RPE/RIR, and rest cues) and follow any exercise-specific target or cue conventions defined in `data/profile.md` and `data/coaching/`.
- Leave `Act` (col D) and `Notes` (col F, athlete's own notes) blank when prepping new blocks, and **never overwrite athlete-entered values in `D` or `F`**. Factor athlete `Notes` (e.g., form breakdown) into progression decisions.
- Follow lift selection, order, warm-ups, and time/equipment constraints in `data/profile.md` and `data/coaching/`.
- When prepping a new week, insert rows at row 2 (`gsheets mutate insert-rows` for the new block + 1 blank separator row), write the new block starting at `A2`, and style row 2 bold with `#F3F6FA` fill across `A:F`.

## Handling `next_action` (`data/strength/strength_log.json`)
- `MARK_SKIPPED_AND_PREP_THIS_WEEK`: Write `SKIPPED` to `skip_cell` via `gsheets mutate write`, then prepend `Week of <target_week_of>` at row 2 **holding weights/targets**.
- `PREP_NEXT_WEEK`: Apply double progression (or the progression rules in `data/profile.md` / `data/coaching/`) — for weighted lifts, bump weight (default `+5 lbs` unless specified otherwise) and restart at the bottom of the rep range only when hitting the top of the range cleanly without form breakdown in `Notes`; otherwise hold. Prepend `Week of <target_week_of>` at row 2.
- `IN_PROGRESS`: Current week is open; no sheet edit needed.
