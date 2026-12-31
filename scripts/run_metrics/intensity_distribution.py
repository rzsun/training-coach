"""HR Zone Intensity Distribution (80/20) calculator.

Computes:
- `hr_zone_pct`: Percentage of time spent in each HR zone (`z1`..`z5`).
- `easy_pct`: Z1 + Z2 percentage.
- `moderate_pct`: Z3 percentage.
- `hard_pct`: Z4 + Z5 percentage.
- `intensity_zone_method`: `"fit_hr_zones"` or `"none"`.
"""

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from . import MetricContext

ZONE_KEYS = ("z1", "z2", "z3", "z4", "z5")


def compute_intensity_distribution(
    activity: dict[str, Any], ctx: "MetricContext"
) -> dict[str, Any]:
    """Compute HR zone percentages and 3-zone (easy/moderate/hard) split."""
    zone_secs = activity.get("hr_zone_seconds")
    if not isinstance(zone_secs, dict):
        return {
            "hr_zone_pct": None,
            "easy_pct": None,
            "moderate_pct": None,
            "hard_pct": None,
            "intensity_zone_method": "none",
        }

    total = sum(float(zone_secs.get(z, 0.0) or 0.0) for z in ZONE_KEYS)
    if total <= 0:
        return {
            "hr_zone_pct": None,
            "easy_pct": None,
            "moderate_pct": None,
            "hard_pct": None,
            "intensity_zone_method": "none",
        }

    pcts = {
        z: round((float(zone_secs.get(z, 0.0) or 0.0) / total) * 100.0, 1)
        for z in ZONE_KEYS
    }
    easy = round(((float(zone_secs.get("z1", 0.0) or 0.0) + float(zone_secs.get("z2", 0.0) or 0.0)) / total) * 100.0, 1)
    moderate = pcts["z3"]
    hard = round(((float(zone_secs.get("z4", 0.0) or 0.0) + float(zone_secs.get("z5", 0.0) or 0.0)) / total) * 100.0, 1)

    return {
        "hr_zone_pct": pcts,
        "easy_pct": easy,
        "moderate_pct": moderate,
        "hard_pct": hard,
        "intensity_zone_method": "fit_hr_zones",
    }
