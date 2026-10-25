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

# TracingInsights CSV exports (tracinginsights.com/analysis/download-raw-data/),
# FastF1 Session.laps / Session.weather_data schema. Downloaded by hand, not by step 01.
LAPS_CSV = DATA_RAW_DIR / "2026-Miami Grand Prix-Race.csv"
WEATHER_CSV = DATA_RAW_DIR / "2026-Miami Grand Prix-Race-weather.csv"

# Step 02 checks and joins (project choices, not regulation).
SECTOR_SUM_TOLERANCE_S = 0.05     # Sector1+2+3Time vs laptime_sum_sectortimes
WEATHER_JOIN_TOLERANCE_S = 90     # backward join: latest reading at most 90 s before LapStartTime

# Laps removed as incident laps: each driver's own final (uncompleted) lap.
# Source: race_control_messages.csv (Turn 17 collision, GAS + LAW, stewards
# messages 17:17:00-17:19:45). The RCM 'Lap' column (8-9) is the race
# leader's lap, not the drivers' own lap counts.
INCIDENT_DRIVERS = {
    "GAS": "Turn 17 collision (RCM: car 10 GAS noted causing a collision, "
           "stewards investigation 17:17:00-17:19:45; GAS's own final lap "
           "never completed, matching this window). Note: RCM 'Lap' column "
           "(8-9) is the race leader's lap, not GAS's own lap count (GAS had "
           "already retired after his own lap 5).",
    "LAW": "Turn 17 collision (RCM: cars 30 LAW + 10 GAS causing a "
           "collision, stewards update 17:19:18; LAW's own final lap never "
           "completed, matching this window). Note: RCM 'Lap' column (8-9) "
           "is the race leader's lap, not LAW's own lap count (LAW had "
           "already retired after his own lap 6).",
}

# Step 03 resampling (project choices, not regulation).
GRID_STEP_M = 5.0                 # distance grid spacing, m (~1067 points per lap)
ACC_X_SMOOTH_WINDOW = 3           # centered rolling mean of acc_x, grid points; checked on a sample lap
                                  # (plot in _archive/diagnostics/resample_qc_sample_lap.png): removes
                                  # point-to-point jitter, keeps braking/accel transitions
RULE_FULL_THROTTLE_PCT = 99       # rule_state baseline label only. Step 04's pedal_regime uses 98
                                  # (its own threshold); the two are deliberately not unified.

# Step 04 covariates (project choice, not regulation; override with --full-throttle-threshold).
PEDAL_FULL_THROTTLE_PCT = 98.0    # throttle % at/above which a non-braking sample is full_throttle

# Step 05 fast-layer HMM (project choices, not regulation).
FAST_LAYER_N_COMPONENTS = 3       # adopted n (design decision in 07; the --sweep checks it by BIC/AIC)
FAST_LAYER_ROLLING_LAPS = 5       # speed_baseline_5lap window, the driver's own prior laps
FAST_LAYER_N_RESTARTS = 5         # random seeds 0..4, best valid log-likelihood kept
PULSE_SELF_TRANSITION_PRIOR = 0.3 # initial self-transition of the candidate pulse state; initialization only
# --sweep (old script 10)
SWEEP_N_MIN, SWEEP_N_MAX = 4, 10
SWEEP_N_RESTARTS = 20
SWEEP_COVARIATE_DEVIATION_PCT = 15       # eyeballed confound threshold, same as step 06
SWEEP_DUPLICATE_STATE_DISTANCE = 0.5     # euclidean distance of z-scored emission means

# Step 07 Overtake eligibility (project choices, not regulation, except the 1 s rule).
OVERTAKE_ELIGIBLE_GAP_S = 1.0          # gap to the car ahead at the detection point below which next lap is eligible (rule)
MAX_USABLE_BRACKET_GAP_S = 30.0        # interval records farther apart are not interpolated (nearest record instead)
CROSSING_BIAS_MIN_ABS_S = 0.5          # fallback bias correction applied only if |mean error| > this ...
CROSSING_BIAS_MIN_STD_RATIO = 0.3      # ... and > this x its std
HIGH_ERROR_S = 2.0                     # |matched record time - crossing time| above this counts as a high-error row
