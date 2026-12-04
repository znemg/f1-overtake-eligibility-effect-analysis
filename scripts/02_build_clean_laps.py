"""Step 02: laps table with backward-joined weather and clean-lap flags. Offline.

Inputs (data/raw/):
  2026-Miami Grand Prix-Race.csv, 2026-Miami Grand Prix-Race-weather.csv
                                   TracingInsights CSV exports
  track_status.csv                 step 01
Outputs (data/processed/):
  laps_weather_merged.csv          laps + weather (backward join on LapStartTime)
  master_laps_metadata.csv         the above + is_* flags, clean_pace_lap,
                                   clean_telemetry_lap (every later step filters on this)

Replaces old scripts/02_build_master_laps.py with the same two outputs. The
old markdown report (reports/master_clean_lap_report.md) is no longer
written; its content moves to notebooks/01_data_cleaning.ipynb.
"""
import pandas as pd

from f1energy import cleaning
from f1energy.config import (
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    INCIDENT_DRIVERS,
    LAPS_CSV,
    SECTOR_SUM_TOLERANCE_S,
    WEATHER_CSV,
    WEATHER_JOIN_TOLERANCE_S,
)

laps = cleaning.load_laps(LAPS_CSV)
weather = cleaning.load_weather(WEATHER_CSV)
track_status = pd.read_csv(DATA_RAW_DIR / "track_status.csv", index_col=0)
track_status["Time"] = pd.to_timedelta(track_status["Time"], errors="coerce")

n_compared, max_sector_dev = cleaning.check_sector_sum(laps, SECTOR_SUM_TOLERANCE_S)
n_laptime_bad, max_laptime_dev = cleaning.laptime_cross_check(laps, SECTOR_SUM_TOLERANCE_S)

merged = cleaning.join_weather_backward(laps, weather, WEATHER_JOIN_TOLERANCE_S)
windows = cleaning.sc_windows(track_status)
master = cleaning.add_clean_lap_flags(merged, windows, INCIDENT_DRIVERS)

DATA_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
merged.to_csv(DATA_PROCESSED_DIR / "laps_weather_merged.csv")
master.to_csv(DATA_PROCESSED_DIR / "master_laps_metadata.csv")

flags = ["is_green", "is_pit_lap", "is_accurate", "is_deleted", "is_sc_period", "is_incident_lap"]
print(f"Sector-sum check PASS: {n_compared} laps compared, max deviation {max_sector_dev:.6f} s "
      f"(tolerance {SECTOR_SUM_TOLERANCE_S} s)")
print(f"LapTime cross-check: {n_laptime_bad} laps over tolerance, max deviation {max_laptime_dev:.6f} s")
print(f"Weather: {merged['AirTemp'].notna().sum()} / {len(merged)} laps matched "
      f"(backward, <= {WEATHER_JOIN_TOLERANCE_S} s)")
print(f"SC windows (session time): {[(str(a), str(b)) for a, b in windows]}; "
      f"leader's SC laps: {cleaning.sc_lap_window(master)}")
print("Flags: " + ", ".join(f"{f} {int(master[f].sum())}" for f in flags) + f" (of {len(master)} laps)")
print(f"clean_pace_lap {int(master['clean_pace_lap'].sum())}, "
      f"clean_telemetry_lap {int(master['clean_telemetry_lap'].sum())}")
print(f"Written to {DATA_PROCESSED_DIR}: laps_weather_merged.csv, master_laps_metadata.csv")
