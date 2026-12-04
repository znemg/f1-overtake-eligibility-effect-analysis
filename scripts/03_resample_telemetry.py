"""Step 03: every clean_telemetry_lap resampled onto a 5 m distance grid, plus engineered features. Offline.

Inputs:
  data/processed/master_laps_metadata.csv      step 02 (clean_telemetry_lap flag, Team)
  {F1_TELEMETRY_DIR}/{Driver}/{LapNumber}_tel.json
                                               TracingInsights per-lap telemetry (external folder)
Output (data/processed/):
  resampled_telemetry.parquet   one row per (Driver, LapNumber, distance grid point):
                                raw channels on the grid, speed/rpm/gear first
                                differences, acc_x_smooth, rule_state (baseline label)

Replaces old scripts/03_build_resampled_dataset.py with the same output.
"""
import pandas as pd

from f1energy import features
from f1energy.config import (
    ACC_X_SMOOTH_WINDOW,
    DATA_PROCESSED_DIR,
    GRID_STEP_M,
    RULE_FULL_THROTTLE_PCT,
    TELEMETRY_DIR,
)

master = pd.read_csv(DATA_PROCESSED_DIR / "master_laps_metadata.csv", index_col=0)
clean = master[master["clean_telemetry_lap"]].copy()
clean["LapNumber"] = clean["LapNumber"].astype(int)

full, skipped = features.resample_laps(clean, TELEMETRY_DIR, GRID_STEP_M,
                                       ACC_X_SMOOTH_WINDOW, RULE_FULL_THROTTLE_PCT)
full.to_parquet(DATA_PROCESSED_DIR / "resampled_telemetry.parquet", index=False)

n_laps = full.groupby(["Driver", "LapNumber"]).ngroups
print(f"Telemetry from {TELEMETRY_DIR}")
print(f"{len(clean)} clean_telemetry_lap laps, {clean['Driver'].nunique()} drivers; "
      f"resampled {n_laps}, skipped {len(skipped)}")
if skipped:
    print("Skipped:", skipped[:20])
print(f"{len(full)} rows, {len(full) / n_laps:.0f} grid points per lap on average ({GRID_STEP_M} m grid)")
print("rule_state shares: " + ", ".join(f"{k} {v:.4f}" for k, v in
                                        full["rule_state"].value_counts(normalize=True).items()))
print(f"Written to {DATA_PROCESSED_DIR / 'resampled_telemetry.parquet'}")
