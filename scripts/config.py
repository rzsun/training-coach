"""Shared configuration and path resolution for hybrid-coach scripts.

Personal data, goals, and Google Workspace IDs live under `data/` (or the path
specified by the `HYBRID_COACH_DATA_DIR` environment variable), keeping all
scripts and agent scaffolding completely generic and shareable.
"""

import json
import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("HYBRID_COACH_DATA_DIR", str(ROOT_DIR / "data"))).expanduser().resolve()
RUNS_DIR = DATA_DIR / "runs"
STRENGTH_DIR = DATA_DIR / "strength"
HEALTH_DIR = DATA_DIR / "health"
WEATHER_DIR = DATA_DIR / "weather"
SHOES_DIR = DATA_DIR / "shoes"
CONFIG_PATH = DATA_DIR / "config.json"


def load_config() -> dict:
    """Load personal configuration from data/config.json if present."""
    if not CONFIG_PATH.exists():
        return {}
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def c_to_f(c: float | None) -> float | None:
    """Convert Celsius to Fahrenheit rounded to 1 decimal place."""
    return round(c * 9.0 / 5.0 + 32.0, 1) if c is not None else None


def is_commute_run(start_latlng: list[float] | None, local_hour: float, cfg: dict | None = None) -> bool:
    """Return True if a run matches the configured commute bounding box & hour."""
    if not start_latlng or len(start_latlng) != 2:
        return False
    c = (cfg if cfg is not None else load_config()).get("commute_filter", {})
    if not c.get("enabled", False):
        return False
    lat, lng = start_latlng
    return (
        float(c["lat_min"]) <= lat <= float(c["lat_max"])
        and float(c["lng_min"]) <= lng <= float(c["lng_max"])
        and local_hour >= float(c.get("min_local_hour", 0.0))
    )
