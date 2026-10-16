"""Filesystem locations and the session this project analyses. No other module or script hardcodes a path."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]

DATA_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
MODELS_DIR = PROJECT_ROOT / "models"
REPORTS_DIR = PROJECT_ROOT / "reports"
DIAGNOSTICS_DIR = PROJECT_ROOT / "diagnostics"

# TracingInsights per-session folder (github.com/TracingInsights/2026):
# {Driver}/{lap}_tel.json, corners.json, drivers.json, ...
# Default assumes that repo is checked out next to this one.
TELEMETRY_DIR = Path(os.environ.get(
    "F1_TELEMETRY_DIR",
    PROJECT_ROOT.parent / "2026" / "Miami Grand Prix" / "Race",
))

# FastF1 HTTP cache. Default is FastF1's macOS cache location, so an existing
# cache is reused instead of re-downloading.
FASTF1_CACHE_DIR = Path(os.environ.get(
    "F1_FASTF1_CACHE",
    Path.home() / "Library" / "Caches" / "fastf1",
))

# Session analysed: 2026 Miami Grand Prix, Race (FIA Round 4).
SEASON = 2026
FASTF1_EVENT = "Miami"
FASTF1_SESSION = "R"
# OpenF1 identifies the same session by country + circuit short name +
# session_name ("Race" also separates it from the Sprint, which OpenF1 also
# labels session_type "Race").
OPENF1_COUNTRY = "United States"
OPENF1_CIRCUIT = "Miami"
OPENF1_SESSION_NAME = "Race"
