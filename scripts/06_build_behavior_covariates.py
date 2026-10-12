"""
Branch 1a v2 — deterministic covariate layer. No model fitting here; this
script only derives observed/known columns (per CLAUDE.md's "Observed
covariates (not hidden)" section) so the fast/slow HMMs in 07/08 can treat
them as given rather than re-learning what's already knowable from the data.

Inputs:
  data/processed/resampled_telemetry.parquet (from 03_build_resampled_dataset.py)
      - per-timestep telemetry, 5m distance grid, columns include
        Driver, LapNumber, distance, speed, throttle, brake, ...
  data/processed/master_laps_metadata.csv (from 02_build_master_laps.py)
      - per-lap metadata; only Compound/TyreLife/FreshTyre are pulled in
        here (tyre covariates) - NOT recomputed, joined as-is.
  track_encoding.py's load_miami_2026_profile() (Layer 0)
      - supplies zone_name/max_kw/straight_mode/overtake_detection_zone/
        overtake_activation_zone via annotate_telemetry().

Output:
  data/processed/behavior_covariates.parquet - same row count/grain as
  resampled_telemetry.parquet (one row per Driver/LapNumber/distance
  gridpoint), with these columns added:
    pedal_regime, zone_name, max_kw, straight_mode,
    overtake_detection_zone, overtake_activation_zone,
    Compound, TyreLife, FreshTyre

Core assumptions (see CLAUDE.md, Branch 1a v2 "Observed covariates"):
  - pedal_regime priority order is braking > full_throttle > partial_throttle
    > coasting - `brake==1` always wins regardless of simultaneous throttle
    reading (a throttle blip during trail-braking should still count as
    braking, not partial_throttle).
  - The full_throttle threshold (default 98) is a CLI argument, not
    hardcoded, since where exactly to draw this line is a modeling choice
    that may need revisiting (this project's established fact: `throttle`
    is a continuous 0-100 reading, not binary like `brake`).
  - Tyre covariates are joined from master_laps_metadata.csv AS-IS (not
    recomputed) - this project's design principle is to spend hidden-state
    modeling capacity only where genuine ambiguity exists; tyre compound/age
    are already known per-lap facts, not something to re-infer.
  - Join key dtype mismatch: master_laps_metadata.csv's LapNumber is float64
    (e.g. 1.0) while resampled_telemetry.parquet's is int64 - both are cast
    to int64 before joining so the merge doesn't silently drop everything on
    a dtype mismatch (pandas does NOT raise on this, it just produces an
    all-NaN join - the kind of silent-corruption bug this project has hit
    before with the sector-time dtype issue).

Sanity check to run yourself after this script produces output: spot-check
a few (Driver, LapNumber) pairs' Compound/TyreLife against
master_laps_metadata.csv directly, and confirm pedal_regime's 4-way split
sums to 100% with no NaN/unclassified rows.
"""
import argparse

import numpy as np
import pandas as pd

from f1energy.track import load_miami_2026_profile

from f1energy.config import PROJECT_ROOT
PROJECT_DIR = str(PROJECT_ROOT)
PROCESSED_DIR = f"{PROJECT_DIR}/data/processed"

parser = argparse.ArgumentParser()
parser.add_argument("--full-throttle-threshold", type=float, default=98.0,
                     help="throttle%% at/above which a non-braking sample counts as full_throttle "
                          "(default 98)")
args = parser.parse_args()
FULL_THROTTLE_THRESHOLD = args.full_throttle_threshold

# -----------------------------------------------------------------
# Load
# -----------------------------------------------------------------
telemetry = pd.read_parquet(f"{PROCESSED_DIR}/resampled_telemetry.parquet")
master = pd.read_csv(f"{PROCESSED_DIR}/master_laps_metadata.csv", index_col=0)

print(f"Loaded telemetry: {telemetry.shape}, master_laps_metadata: {master.shape}")

# -----------------------------------------------------------------
# pedal_regime (deterministic, priority order: braking > full_throttle >
# partial_throttle > coasting)
# -----------------------------------------------------------------
conditions = [
    telemetry["brake"] == 1,
    telemetry["throttle"] >= FULL_THROTTLE_THRESHOLD,
    telemetry["throttle"] > 0,
]
choices = ["braking", "full_throttle", "partial_throttle"]
telemetry["pedal_regime"] = np.select(conditions, choices, default="coasting")

print("\npedal_regime distribution:")
print(telemetry["pedal_regime"].value_counts(normalize=True).round(4))
n_unclassified = (~telemetry["pedal_regime"].isin(choices + ["coasting"])).sum()
assert n_unclassified == 0, f"{n_unclassified} rows fell through pedal_regime classification"

# -----------------------------------------------------------------
# Layer 0 zone join (via track_encoding.py's annotate_telemetry)
# -----------------------------------------------------------------
miami = load_miami_2026_profile()
telemetry = miami.annotate_telemetry(telemetry, distance_col="distance")

print("\nzone_name distribution:")
print(telemetry["zone_name"].value_counts(normalize=True).round(4))
n_zone_nan = telemetry["zone_name"].isna().sum()
assert n_zone_nan == 0, f"{n_zone_nan} rows got no zone_name from annotate_telemetry"

# -----------------------------------------------------------------
# Tyre covariates - joined as-is from master_laps_metadata.csv, not
# recomputed. Cast LapNumber to a common dtype on both sides before
# merging (see module docstring - a silent all-NaN join is possible
# otherwise).
# -----------------------------------------------------------------
telemetry["LapNumber"] = telemetry["LapNumber"].astype("int64")
tyre_cols = master[["Driver", "LapNumber", "Compound", "TyreLife", "FreshTyre"]].copy()
tyre_cols["LapNumber"] = tyre_cols["LapNumber"].astype("int64")
tyre_cols = tyre_cols.drop_duplicates(subset=["Driver", "LapNumber"])

before_rows = len(telemetry)
telemetry = telemetry.merge(tyre_cols, on=["Driver", "LapNumber"], how="left")
assert len(telemetry) == before_rows, "Row count changed after tyre join - check for duplicate (Driver, LapNumber) in master_laps_metadata.csv"

n_tyre_nan = telemetry["Compound"].isna().sum()
print(f"\nRows with no matching tyre covariate after join: {n_tyre_nan} / {len(telemetry)}")
if n_tyre_nan > 0:
    missing_pairs = telemetry.loc[telemetry["Compound"].isna(), ["Driver", "LapNumber"]].drop_duplicates()
    print("Unmatched (Driver, LapNumber) pairs (first 20):")
    print(missing_pairs.head(20).to_string())

# -----------------------------------------------------------------
# Save
# -----------------------------------------------------------------
out_path = f"{PROCESSED_DIR}/behavior_covariates.parquet"
telemetry.to_parquet(out_path, index=False)
print(f"\nSaved -> {out_path} ({telemetry.shape[0]} rows x {telemetry.shape[1]} cols)")
print(f"Columns: {list(telemetry.columns)}")
