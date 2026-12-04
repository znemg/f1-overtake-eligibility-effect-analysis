"""Step 07: per-lap Overtake-Mode eligibility proxy for the FOLLOWING lap. Offline.

Eligibility is earned at one detection point near the last corner: gap to the car ahead < 1 s there on lap N makes lap N+1
eligible (anywhere on the lap). This step estimates that gap for every clean lap.

Inputs:
  data/processed/master_laps_metadata.csv     step 02 (clean_telemetry_lap, DriverNumber, LapStartTime, LapTime_in_seconds)
  data/raw/fastf1_lap_car_data.parquet        step 01 (SessionTime vs Distance, every lap)
  data/raw/fastf1_lap_positions.parquet       step 01 (Position, identifies the race leader)
  data/raw/fastf1_interval_stream.parquet     step 01 (gap-to-car-ahead stream, raw text, ~3.8 s cadence)
Output:
  data/processed/overtake_eligibility.parquet one row per clean lap, columns:
    Driver, DriverNumber, LapNumber, next_lap_number
    detection_point_est_session_s      session-clock second the driver crossed the detection point
    crossing_time_is_fallback          True if car data could not give it and the constant-speed formula was used
    crossing_time_residual_s           0.0 for car-data rows; the formula's post-correction RMSE for fallback rows
    matched_interval_session_s         session second of the interval record used (earlier record of a bracket)
    matched_interval_s                 gap used, s (interpolated when bracketed)
    bracket_gap_s                      seconds between the two bracketing records (NaN if nearest record was used)
    match_is_extrapolated              True if no usable two-sided bracket, nearest record used instead
    matched_interval_is_lapped         the matched record said the driver is lapped ("1L"), gap unknown
    is_track_leader                    Position == 1 on that lap (no car ahead)
    next_lap_overtake_eligible         True/False/None (None = lapped or no reading)

This is a proxy, not the regulation's own determination: the gap stream is sparse and the detection-point distance
(config via track profile, 5174.9 m) is a best guess. Hold the extrapolated, fallback and high-error rows to a lower standard.

Replaces the matching half of old scripts/09_fetch_overtake_eligibility.py (its download half moved to step 01). Not an
equivalence step: the gap now comes from FastF1's timing stream instead of OpenF1, and times are session seconds instead of
UTC. Compare with scripts/_compare_eligibility_sources.py. Two deliberate differences from old 09, both visible in that comparison:
  - a matched "LAP n" record (leader marker) on a lap whose Position is not 1 counts as no car ahead (eligible False);
    OpenF1 reported null there, which old 09 left as None.
  - timestamps: detection_point_est_session_s / matched_interval_session_s replace the *_utc columns.
"""
import pandas as pd

from f1energy import eligibility
from f1energy.config import (
    CROSSING_BIAS_MIN_ABS_S,
    CROSSING_BIAS_MIN_STD_RATIO,
    DATA_PROCESSED_DIR,
    DATA_RAW_DIR,
    HIGH_ERROR_S,
    MAX_USABLE_BRACKET_GAP_S,
    OVERTAKE_ELIGIBLE_GAP_S,
)
from f1energy.track import load_miami_2026_profile

profile = load_miami_2026_profile()
DETECTION_POINT_M = profile.overtake_detection_point_m
TRACK_LENGTH_M = profile.track_length_m

pd.set_option("display.max_columns", 50)
pd.set_option("display.width", 200)

# ---------------------------------------------------------------- inputs
master = pd.read_csv(DATA_PROCESSED_DIR / "master_laps_metadata.csv", index_col=0)
master["LapNumber"] = master["LapNumber"].astype("int64")
clean = master[master["clean_telemetry_lap"] == True].copy()
clean["LapStartSession_s"] = pd.to_timedelta(clean["LapStartTime"]).dt.total_seconds()
print(f"Loaded master_laps_metadata: {master.shape}, clean_telemetry_lap rows: {len(clean)}")

car_data = pd.read_parquet(DATA_RAW_DIR / "fastf1_lap_car_data.parquet")
positions = pd.read_parquet(DATA_RAW_DIR / "fastf1_lap_positions.parquet")
intervals = pd.read_parquet(DATA_RAW_DIR / "fastf1_interval_stream.parquet")
print(f"Car data {car_data.shape}, positions {positions.shape}, interval stream {intervals.shape}")

# interval stream DriverNumber is text, master's is an int: compare as int
intervals["DriverNumber"] = intervals["DriverNumber"].astype(int)
unmatched = set(master["DriverNumber"].unique()) - set(intervals["DriverNumber"].unique())
print(f"Project driver numbers missing from the interval stream: {sorted(unmatched) if unmatched else 'none'}")

# ---------------------------------------------------------------- Position (race-leader short-circuit)
clean, n_compared, n_mismatch = eligibility.attach_positions(clean, positions)
print(f"Position vs master's own Position column: {n_mismatch}/{n_compared} rows disagree "
      f"({'MATCH' if n_mismatch == 0 else 'MISMATCH - investigate before trusting either'})")
if clean["Position"].isna().any():
    print(f"WARNING: {int(clean['Position'].isna().sum())} clean laps have no Position; they get no leader short-circuit.")

# ---------------------------------------------------------------- detection-point crossing time
clean, crossing = eligibility.add_crossing_times(
    clean, car_data, DETECTION_POINT_M, TRACK_LENGTH_M, CROSSING_BIAS_MIN_ABS_S, CROSSING_BIAS_MIN_STD_RATIO)
diff_s = crossing["diff_s"]
print(f"\nFORMULA vs CAR-DATA CROSSING-TIME DIFF ({crossing['n_car_data']} laps)")
print(diff_s.describe())
print(f"mean(diff)={diff_s.mean():+.4f}s std={diff_s.std():.4f}s -> bias correction {crossing['correction_s']:+.4f}s, "
      f"residual RMSE {crossing['residual_s']:.4f}s (set on fallback rows only)")
print(f"{crossing['n_car_data']}/{len(clean)} laps used car-data crossing time, "
      f"{crossing['n_fallback']} used the (corrected) constant-speed fallback")

# ---------------------------------------------------------------- match against the interval stream
result, n_leader_marker = eligibility.build_eligibility_table(
    clean, intervals, OVERTAKE_ELIGIBLE_GAP_S, MAX_USABLE_BRACKET_GAP_S)
print(f"\nBuilt {len(result)} eligibility rows ({result['Driver'].nunique()} drivers); "
      f"{n_leader_marker} non-P1 rows matched a leader marker ('LAP n') and were set not eligible")

# ---------------------------------------------------------------- match quality
print("\n" + "=" * 70)
print("MATCH-QUALITY SUMMARY")
print("=" * 70)
print("bracket_gap_s (data sparsity, NaN where the nearest record was used):")
print(result["bracket_gap_s"].describe())
n_bracketed = int(result["bracket_gap_s"].notna().sum())
print(f"{n_bracketed}/{len(result)} rows ({n_bracketed / len(result) * 100:.1f}%) interpolated between two records; "
      f"{int(result['match_is_extrapolated'].sum())} used the nearest record")
if n_bracketed:
    n_wide = int((result["bracket_gap_s"] > 2.0).sum())
    print(f"Of bracketed rows, bracket_gap_s > 2.0 s: {n_wide}/{n_bracketed} ({n_wide / n_bracketed * 100:.1f}%)")
matched_rows = result["matched_interval_session_s"].notna()
abs_err = (result.loc[matched_rows, "matched_interval_session_s"] - result.loc[matched_rows, "detection_point_est_session_s"]).abs()
print(f"High-error rows (|matched record time - crossing time| > {HIGH_ERROR_S} s): "
      f"{int((abs_err > HIGH_ERROR_S).sum())}/{int(matched_rows.sum())}")
print(f"Fallback crossing-time rows: {int(result['crossing_time_is_fallback'].sum())}/{len(result)}; "
      f"track leaders: {int(result['is_track_leader'].sum())}; lapped readings: {int(result['matched_interval_is_lapped'].sum())}")
elig = result["next_lap_overtake_eligible"]
print(f"next_lap_overtake_eligible: True={int((elig == True).sum())}, False={int((elig == False).sum())}, "
      f"None/unknown={int(elig.isna().sum())}")

out_path = DATA_PROCESSED_DIR / "overtake_eligibility.parquet"
result.to_parquet(out_path, index=False)
print(f"\nSaved {out_path} ({result.shape[0]} rows x {result.shape[1]} cols)")
