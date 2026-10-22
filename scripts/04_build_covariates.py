"""Step 04: observed covariates on every telemetry grid point (pedal regime, power zone, tyres). Deterministic, no model fitting. Offline.

Inputs (data/processed/):
  resampled_telemetry.parquet   step 03
  master_laps_metadata.csv      step 02 (Compound, TyreLife, FreshTyre, joined as-is)
Output (data/processed/):
  behavior_covariates.parquet   same rows as resampled_telemetry.parquet, plus
                                pedal_regime, zone_name, max_kw, straight_mode,
                                near_overtake_detection_point, Compound, TyreLife, FreshTyre

Options:
  --full-throttle-threshold PCT   pedal_regime's full_throttle cut-off, % (default
                                  config.PEDAL_FULL_THROTTLE_PCT = 98)

Replaces old scripts/06_build_behavior_covariates.py with the same output.
"""
import argparse

import pandas as pd

from f1energy import features
from f1energy.config import DATA_PROCESSED_DIR, PEDAL_FULL_THROTTLE_PCT
from f1energy.track import load_miami_2026_profile

parser = argparse.ArgumentParser()
parser.add_argument("--full-throttle-threshold", type=float, default=PEDAL_FULL_THROTTLE_PCT,
                    help=f"throttle %% at/above which a non-braking sample is full_throttle "
                         f"(default {PEDAL_FULL_THROTTLE_PCT})")
args = parser.parse_args()

telemetry = pd.read_parquet(DATA_PROCESSED_DIR / "resampled_telemetry.parquet")
master = pd.read_csv(DATA_PROCESSED_DIR / "master_laps_metadata.csv", index_col=0)

telemetry["pedal_regime"] = features.pedal_regime(telemetry["brake"], telemetry["throttle"],
                                                  args.full_throttle_threshold)

telemetry = load_miami_2026_profile().annotate_telemetry(telemetry, distance_col="distance")
# annotate_telemetry stores zone_name as str, so a distance outside every zone shows up as "nan", not NaN.
n_unzoned = (telemetry["zone_name"].isna() | (telemetry["zone_name"] == "nan")).sum()
if n_unzoned:
    raise ValueError(f"{n_unzoned} rows fall outside every power zone")

telemetry = features.join_tyre_covariates(telemetry, master)
telemetry.to_parquet(DATA_PROCESSED_DIR / "behavior_covariates.parquet", index=False)

def shares(col):
    return ", ".join(f"{k} {v:.4f}" for k, v in telemetry[col].value_counts(normalize=True).items())

print(f"{len(telemetry)} rows, {telemetry.shape[1]} columns "
      f"(full_throttle threshold {args.full_throttle_threshold} %)")
print(f"pedal_regime: {shares('pedal_regime')}")
print(f"zone_name: {shares('zone_name')}")
print(f"near_overtake_detection_point: {int(telemetry['near_overtake_detection_point'].sum())} rows")
n_no_tyre = telemetry["Compound"].isna().sum()
print(f"Rows without tyre data: {n_no_tyre}")
if n_no_tyre:
    print(telemetry.loc[telemetry["Compound"].isna(), ["Driver", "LapNumber"]].drop_duplicates().head(20).to_string())
print(f"Written to {DATA_PROCESSED_DIR / 'behavior_covariates.parquet'}")
