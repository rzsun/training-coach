"""Run-specific metric calculators.

Each calculator is a pure function with signature:
    (activity: dict, ctx: MetricContext) -> dict[str, Any]

To add a new calculation (e.g. Grade-Adjusted Pace, Aerobic Decoupling,
Cadence/Power Efficiency, Best Efforts), create a module under
`scripts/run_metrics/` and register its calculator in `CALCULATORS`.
"""

from dataclasses import dataclass, field
from typing import Any, Callable

from .decoupling import compute_aerobic_decoupling
from .intensity_distribution import compute_intensity_distribution
from .pace_efficiency import compute_pace_efficiency
from .relative_effort import compute_relative_effort

DEFAULT_HR_ZONES = {
    "z1_max": 122,
    "z2_max": 151,
    "z3_max": 166,
    "z4_max": 181,
}


@dataclass(frozen=True)
class MetricContext:
    """Athlete-specific configuration shared across all run metric calculators."""

    hr_zones_bpm: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_HR_ZONES))
    hr_rest_bpm: float = 60.0
    hr_max_bpm: float = 190.0

    @classmethod
    def from_config(cls, cfg: dict, hr_rest_override: float | None = None) -> "MetricContext":
        zones = dict(DEFAULT_HR_ZONES)
        zones.update(cfg.get("hr_zones_bpm") or {})
        hr_rest = float(
            hr_rest_override
            if hr_rest_override is not None
            else cfg.get("hr_rest_bpm", 60.0)
        )
        # Default max HR: explicit config, else ~z4_max + 9 bpm
        hr_max = float(cfg.get("hr_max_bpm", zones["z4_max"] + 9))
        return cls(hr_zones_bpm=zones, hr_rest_bpm=hr_rest, hr_max_bpm=hr_max)


Calculator = Callable[[dict[str, Any], MetricContext], dict[str, Any]]

# Ordered registry of run-specific metric calculators.
CALCULATORS: list[tuple[str, Calculator]] = [
    ("relative_effort", compute_relative_effort),
    ("pace_efficiency", compute_pace_efficiency),
    ("intensity_distribution", compute_intensity_distribution),
    ("aerobic_decoupling", compute_aerobic_decoupling),
]


def compute_all_metrics(activity: dict[str, Any], ctx: MetricContext) -> dict[str, Any]:
    """Run all registered calculators for a single run activity."""
    results: dict[str, Any] = {}
    for _name, fn in CALCULATORS:
        results.update(fn(activity, ctx))
    return results
