"""
Branch 1a v2 — slow layer: sector-level H/M/L_harvest/L_derate energy
ladder, adapted from the reference paper (2603.01290v3) per CLAUDE.md's
Branch 1a v2 design. Unlike the fast layer (07), this operates at SECTOR
granularity, not per-distance-gridpoint - one observation per
(Driver, LapNumber, sector).

*** SECTOR BOUNDARIES - THIRD-PARTY SOURCE, NOT FIA PRIMARY, READ BEFORE
TRUSTING OUTPUT ***
This project's own data (track_encoding.py power zones, FastF1's
marshal_sectors) does NOT contain the real FIA timing-sector boundaries -
those are two different, unrelated groupings (power zones are this
project's own MGU-K-rule invention; marshal_sectors is a 20-post
marshaling grid, not timing sectors). SECTOR_BOUNDARIES_M below is instead
derived from a third-party circuit-guide source (oversteer48.com/
miami-grand-prix-layout/, accessed 2026-07-23), which states sector
boundaries in corner-relative terms:
    Sector 1 ends 110m after Turn 8
    Sector 2 ends 70m after Turn 16
    Sector 3 ends at the start/finish line
Converted to absolute distance using this project's own corner reference
(cor.json, via track_encoding.py's load_corner_reference()): T8=1637.07m,
T16=3508.17m -> boundaries at [0, 1747.1, 3578.2, track_length_m].
Plausibility-checked (not just accepted) against this race's actual mean
Sector1/2/3Time: implied average speed per sector is ~190/~186/~254 km/h -
Sector 3 being markedly faster is consistent with track_encoding.py's own
top_straight zone (T16->T17, the documented speed-trap straight) falling
almost entirely inside the new Sector 3 boundary, which is a meaningfully
better fit than the equal-thirds placeholder this script used previously
(that gave no such distinguishing signal). This is still not an FIA
primary source, however - if a discrepancy with an authoritative source
turns up later, update SECTOR_BOUNDARIES_M and re-run; everything
downstream (Δt_sector, δ_throttle, Superclip occupancy, Δv_trap
assignment) depends on this being right.
SPEED_TRAP_SECTOR is set to 3 accordingly (top_straight, the documented
speed-trap zone, now falls almost entirely within the new Sector 3
boundary) - same provenance/confidence caveat as above.

Inputs:
  data/processed/fullthrottle_labeled.parquet (from 07_fit_fullthrottle_hmm.py)
      - per-sample Superclip occupancy signal comes from here
  data/processed/behavior_covariates.parquet (from 06_build_behavior_covariates.py)
      - full per-sample telemetry, for δ_throttle (needs the full
        full_throttle & straight_mode==True population, not just the
        HMM-labeled subset, since δ_throttle is a simple threshold-based
        fraction, not model output)
  data/processed/master_laps_metadata.csv (from 02_build_master_laps.py)
      - Sector1Time/Sector2Time/Sector3Time (already QC'd, float seconds -
        see established project fact on the sector-time dtype bug) and
        SpeedST (official speed trap reading)

Output:
  data/processed/energy_ladder_sector_obs.parquet - one row per
  (Driver, LapNumber, sector in {1,2,3}), columns:
    delta_v_trap (NaN outside SPEED_TRAP_SECTOR), delta_t_sector,
    delta_throttle, superclip_occupancy_frac
  models/energy_ladder_hmm_n3.joblib, energy_ladder_hmm_n4.joblib
      - both candidates fit and saved; BIC/AIC reported for both, no
        preference assumed (per CLAUDE.md: "don't assume 4 is right just
        because the reference paper used 4")

*** 2026-07-27 FIX: rolling baselines now computed on CLEAN LAPS ONLY ***
Previously, Δt_sector's and Δv_trap's 5-lap rolling baselines were computed
over ALL (Driver, LapNumber) rows in master_laps_metadata.csv, without
applying this project's own clean-lap filter (the same
is_green & ~is_pit_lap & is_accurate & ~is_sc_period & ~is_incident_lap
logic already encoded in clean_telemetry_lap and used by 03/04/05).
Consequence: laps slowed by the Safety Car (laps 6-11, an established
project fact) polluted the baseline for laps just after the SC window
ended, producing spurious extreme delta_t_sector values - confirmed by
inspection: values beyond 3 standard deviations were overwhelmingly
concentrated at LapNumber 6-13 (85 of 92 extreme rows, ~92%) before this
fix. Fixed by (a) filtering to clean_telemetry_lap==True BEFORE computing
any rolling baseline, (b) rolling over the clean-lap subsequence itself
(a driver's most recent 5 CLEAN laps, not 5 consecutive lap numbers - a
dirty lap in between no longer counts toward or breaks the window), and
(c) requiring a full 5 prior clean laps before producing a baseline
(min_periods=ROLLING_LAPS, not 1) - a driver with fewer than 5 prior clean
laps gets NaN rather than an average over an under-sized window, which was
producing a smaller number of additional noisy early-lap values before
this fix. sector_obs's own skeleton (all_driver_laps) is now also built
from the SAME clean_telemetry_lap filter, so a Safety Car or pit lap never
appears as its own row in energy_ladder_sector_obs.parquet - the 791-lap
clean-lap definition is the same one used everywhere else in this project,
not reinvented here.

Core assumptions:
  - Δt_sector: same driver's Sector{N}Time relative to that driver's own
    5-lap ROLLING baseline over the driver's own CLEAN laps only (trailing,
    prior laps only - same rationale as 07's speed_baseline_5lap: a
    baseline built from future laps couldn't be used in a real-time/causal
    sense and risks leaking late-race state backwards onto earlier laps).
  - δ_throttle: fraction of full_throttle & straight_mode==True SAMPLES in
    that sector with speed below that sample's own speed_baseline_5lap
    (i.e. reusing 07's per-sample baseline/deviation sign, not a new
    computation) - per CLAUDE.md, "the reference paper's key
    L_harvest/L_derate discriminator". Sectors with zero full_throttle&
    straight_mode samples get NaN, not a fabricated 0/1.
  - Superclip occupancy fraction: fraction of a sector's full_throttle &
    straight_mode==True samples whose fast_layer_label (07's output,
    before the Boost/Overtake-boost split) was Superclip specifically -
    not Anomalous-high-power as a whole, since Boost/Overtake-boost is a
    zone-based relabel of a different underlying phenomenon (see 07).
  - Δv_trap: SpeedST relative to the same driver's 5-lap rolling baseline
    of SpeedST, assigned ONLY to SPEED_TRAP_SECTOR; NaN in the other two
    sectors on every row - not fabricated.
  - Level count is NOT assumed: both 3-level (Ample/L_harvest/L_derate) and
    4-level (H/M/L_harvest/L_derate) models are fit and their BIC/AIC
    reported side by side, matching the model-selection methodology
    already used for the archived-baseline fast-layer n=4/6/8 comparison.
  - Transition structure: L_derate->H and L_harvest->H (4-level) /
    L_derate->Ample and L_harvest->Ample (3-level) are seeded with a low
    prior (not hard zero) using the same manual-transmat_-seed +
    init_params mechanism as 07 - Baum-Welch can still override this with
    strong evidence, it is an initialization, not a constraint.

*** 2026-07-27 FIX #2: per-sector z-scoring of delta_throttle and
superclip_occupancy_frac, to remove a sector-identity confound ***
Diagnosed by decoding Viterbi states from the previously-fit n=3 and n=4
models and checking each state's sector distribution against the overall
distribution: both candidates independently produced a state whose 448
sector-rows were 84.6% Sector 1 (vs. ~33% overall) - the SAME 448 rows in
both models. That state also had superclip_occupancy_frac ~= 0 to floating-
point precision and the lowest self_transition_p in its model (~0.135 in
both) - i.e. the HMM was using this state to recognize "this is Sector 1",
not to represent a genuine energy level. Root cause: Sector 1 (per the
corner-relative boundaries above, 0 to ~1747m) has a much lower
straight_mode==True fraction than Sectors 2/3 - less full_throttle&
straight_mode driving opportunity means both delta_throttle and
superclip_occupancy_frac are structurally suppressed there regardless of
the driver's actual energy management, and the raw (non-normalized) HMM
features conflated "which sector is this" with "what is the energy level"
because Sector 1's baseline level for these two features sits far outside
what Sectors 2/3 ever produce.

Fix: delta_throttle and superclip_occupancy_frac are z-scored PER SECTOR
before being fed to the HMM (subtract that sector's own mean, divide by
that sector's own std, computed over clean sector-rows only - see
delta_throttle_sector_z / superclip_occupancy_frac_sector_z below).
delta_t_sector is NOT touched by this - it is already relative to the
driver's own rolling baseline, which is a per-driver correction, not a
sector-geometry confound, so re-normalizing it per sector would remove a
real signal rather than an artifact. The RAW (non-z-scored)
delta_throttle/superclip_occupancy_frac columns are kept unchanged in
energy_ladder_sector_obs.parquet for interpretability - only the versions
fed into GaussianHMM are normalized.

After this fix, the same per-state sector-distribution diagnostic is
re-run automatically for both refit candidates (see "per-state sector
distribution diagnostic" below) - do NOT assume this fix necessarily
eliminates every sector-binding effect; the diagnostic reports what
actually comes out, including if something is still off.

Sanity check to run yourself: before trusting either candidate's states,
(a) confirm SECTOR_BOUNDARIES_M / SPEED_TRAP_SECTOR against an FIA-primary
source if one turns up (currently third-party, see above), (b) confirm
δ_throttle and Superclip occupancy correlate sector-to-sector as CLAUDE.md
expects ("should correlate with (3); persistent disagreement... is a
diagnostic signal something is wrong with the fast- or slow-layer design"),
and (c) read the printed per-state sector-distribution diagnostic below -
if any state is still concentrated in one sector well beyond the ~33%
baseline, the z-score fix did not fully resolve the confound and that
state should not be given an H/M/L_harvest/L_derate label without further
investigation.
"""
import os

import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from hmmlearn.hmm import GaussianHMM
import joblib
import warnings
warnings.filterwarnings("ignore")

from f1energy.config import PROJECT_ROOT
PROJECT_DIR = str(PROJECT_ROOT)
PROCESSED_DIR = f"{PROJECT_DIR}/data/processed"
MODELS_DIR = f"{PROJECT_DIR}/models"
os.makedirs(MODELS_DIR, exist_ok=True)

ROLLING_LAPS = 5
N_RESTARTS = 5
LOW_TRANSITION_PRIOR = 0.02  # for L_derate->H / L_harvest->H style transitions
N_COMPONENTS_MIN = 3
N_COMPONENTS_MAX = 8  # adjustable - 2026-07-27: extended from a fixed 3-vs-4 comparison
COVARIATE_DEVIATION_THRESHOLD_PCT = 15  # reused for sector/Compound/Stint/Driver checks
DUPLICATE_STATE_DISTANCE_THRESHOLD = 0.5  # euclidean distance on z-scored emission means

# *** Third-party sourced, not FIA primary - see module docstring ***
TRACK_LENGTH_M = 5412.0  # from track_encoding.py's load_miami_2026_profile()
T8_DISTANCE_M = 1637.070471  # from cor.json via track_encoding.load_corner_reference()
T16_DISTANCE_M = 3508.174273  # from cor.json via track_encoding.load_corner_reference()
SECTOR_BOUNDARIES_M = [0.0, T8_DISTANCE_M + 110, T16_DISTANCE_M + 70, TRACK_LENGTH_M]
SPEED_TRAP_SECTOR = 3

# -----------------------------------------------------------------
# Load
# -----------------------------------------------------------------
fullthrottle = pd.read_parquet(f"{PROCESSED_DIR}/fullthrottle_labeled.parquet")
covariates = pd.read_parquet(f"{PROCESSED_DIR}/behavior_covariates.parquet")
master = pd.read_csv(f"{PROCESSED_DIR}/master_laps_metadata.csv", index_col=0)
master["LapNumber"] = master["LapNumber"].astype("int64")

print(f"Loaded fullthrottle_labeled: {fullthrottle.shape}, "
      f"behavior_covariates: {covariates.shape}, master_laps_metadata: {master.shape}")

# -----------------------------------------------------------------
# Clean-lap filter for the rolling-baseline computations (2026-07-27 fix -
# see module docstring). Reuses the same 5 boolean columns and polarity as
# 02_build_master_laps.py's clean_telemetry_lap - printed individually here
# so the exclusion counts can be checked by eye rather than trusted blindly.
# Polarity is NOT uniform: is_green/is_accurate are "True is good" (used
# as-is); is_pit_lap/is_sc_period/is_incident_lap are "True is bad" (negated).
# -----------------------------------------------------------------
clean_lap_cols = {
    "is_green": True,          # True == good, use as-is
    "is_pit_lap": False,       # True == bad, negate
    "is_accurate": True,       # True == good, use as-is
    "is_sc_period": False,     # True == bad, negate
    "is_incident_lap": False,  # True == bad, negate
}
missing_cols = [c for c in clean_lap_cols if c not in master.columns]
assert not missing_cols, f"Expected clean-lap columns missing from master_laps_metadata.csv: {missing_cols}"

print("\nClean-lap filter (per-column exclusion counts, out of "
      f"{len(master)} total rows):")
is_clean = pd.Series(True, index=master.index)
for col, good_when_true in clean_lap_cols.items():
    col_is_good = master[col] if good_when_true else ~master[col]
    n_excluded_by_col = (~col_is_good).sum()
    print(f"  {col} (good when {'True' if good_when_true else 'False'}): "
          f"excludes {n_excluded_by_col} rows")
    is_clean &= col_is_good

n_clean = is_clean.sum()
print(f"  Combined is_clean: {n_clean} / {len(master)} rows pass "
      f"({len(master) - n_clean} excluded overall)")

# Cross-check against the existing clean_telemetry_lap column - should
# match exactly, since it's built from the same 5 columns/polarities.
if "clean_telemetry_lap" in master.columns:
    n_mismatch = (is_clean != master["clean_telemetry_lap"]).sum()
    print(f"  Cross-check vs existing clean_telemetry_lap column: "
          f"{n_mismatch} mismatched rows "
          f"({'OK - matches exactly' if n_mismatch == 0 else 'MISMATCH - investigate before proceeding'})")
    assert n_mismatch == 0, (
        "is_clean computed here does not match master_laps_metadata.csv's own "
        "clean_telemetry_lap column - do not proceed until this is understood; "
        "using clean_telemetry_lap directly below regardless, but this "
        "disagreement means something about the assumed column polarities "
        "above is wrong."
    )

master_clean = master[master["clean_telemetry_lap"]].copy()
print(f"\nProceeding with {len(master_clean)} clean_telemetry_lap rows for all "
      f"rolling-baseline computations below (was previously computed on all "
      f"{len(master)} rows - see module docstring '2026-07-27 FIX').")

# -----------------------------------------------------------------
# Assign sector to every sample in behavior_covariates (distance-based
# placeholder boundaries - see module docstring)
# -----------------------------------------------------------------
covariates = covariates.copy()
covariates["sector"] = pd.cut(
    covariates["distance"], bins=SECTOR_BOUNDARIES_M, labels=[1, 2, 3],
    include_lowest=True, right=False,
).astype("Int64")
assert covariates["sector"].isna().sum() == 0, "Some samples got no sector assignment - check SECTOR_BOUNDARIES_M"

# -----------------------------------------------------------------
# δ_throttle: per (Driver, LapNumber, sector), fraction of full_throttle &
# straight_mode==True samples with speed below the 5-lap rolling baseline.
# Reuses 07's per-sample speed_dev/speed_baseline_5lap where available
# (fullthrottle_labeled.parquet); falls back to computing speed_dev fresh
# for straight_mode==True rows not covered there (shouldn't happen given
# 07's scope, but checked rather than assumed).
# -----------------------------------------------------------------
ft_straight = fullthrottle[fullthrottle["straight_mode"] == True].copy()
ft_straight = ft_straight.merge(
    covariates[["Driver", "LapNumber", "distance", "sector"]],
    on=["Driver", "LapNumber", "distance"], how="left",
)
n_missing_sector = ft_straight["sector"].isna().sum()
print(f"\nfull_throttle & straight_mode samples with no sector match: {n_missing_sector} / {len(ft_straight)}")

ft_straight["below_baseline"] = ft_straight["speed_dev"] < 0
delta_throttle = (
    ft_straight.dropna(subset=["sector", "speed_dev"])
    .groupby(["Driver", "LapNumber", "sector"], observed=True)["below_baseline"]
    .mean()
    .rename("delta_throttle")
    .reset_index()
)

# -----------------------------------------------------------------
# Superclip occupancy fraction: fraction of a sector's full_throttle &
# straight_mode samples whose fast_layer_label was specifically Superclip
# (not Anomalous-high-power/Boost/Overtake-boost候选 - see module docstring)
# -----------------------------------------------------------------
# fast_layer_label isn't saved in fullthrottle_labeled.parquet's final
# columns (07 drops it after deriving behavior_label) - reconstruct from
# behavior_label directly: for straight_mode==True rows, behavior_label IS
# fast_layer_label except Anomalous-high-power got renamed to Boost/
# Overtake-boost候选. So "Superclip" in behavior_label already identifies
# exactly the samples we want; no separate reconstruction needed.
ft_straight["is_superclip"] = ft_straight["behavior_label"] == "Superclip"
superclip_frac = (
    ft_straight.dropna(subset=["sector"])
    .groupby(["Driver", "LapNumber", "sector"], observed=True)["is_superclip"]
    .mean()
    .rename("superclip_occupancy_frac")
    .reset_index()
)

# -----------------------------------------------------------------
# Δt_sector: Sector{N}Time relative to the driver's own 5-CLEAN-lap rolling
# (trailing) baseline. Computed on master_clean (clean_telemetry_lap==True
# only, see 2026-07-27 fix above) so an SC/pit/incident lap's slow sector
# time never enters another lap's baseline, and the rolling window advances
# over "most recent 5 clean laps" rather than "most recent 5 lap numbers"
# (a dirty lap in between does not count toward, or reset, the window).
# min_periods=ROLLING_LAPS (not 1): a driver with fewer than 5 PRIOR clean
# laps at a given point gets NaN, not an average over a partial window.
# -----------------------------------------------------------------
sector_time_long = master_clean[["Driver", "LapNumber", "Sector1Time", "Sector2Time", "Sector3Time"]].melt(
    id_vars=["Driver", "LapNumber"], value_vars=["Sector1Time", "Sector2Time", "Sector3Time"],
    var_name="sector_col", value_name="sector_time",
)
sector_time_long["sector"] = sector_time_long["sector_col"].str.extract(r"Sector(\d)Time").astype("Int64")
sector_time_long = sector_time_long.drop(columns=["sector_col"]).sort_values(["Driver", "sector", "LapNumber"])

sector_time_long["sector_time_baseline_5lap"] = (
    sector_time_long.groupby(["Driver", "sector"], observed=True)["sector_time"]
    .transform(lambda s: s.shift(1).rolling(ROLLING_LAPS, min_periods=ROLLING_LAPS).mean())
)
sector_time_long["delta_t_sector"] = sector_time_long["sector_time"] - sector_time_long["sector_time_baseline_5lap"]

n_no_baseline_dt = sector_time_long["sector_time_baseline_5lap"].isna().sum()
print(f"\ndelta_t_sector: {n_no_baseline_dt} / {len(sector_time_long)} rows have no baseline "
      f"(fewer than {ROLLING_LAPS} prior clean laps for that driver/sector) - these get NaN, "
      f"not a partial-window average.")

# -----------------------------------------------------------------
# Δv_trap: SpeedST relative to 5-CLEAN-lap rolling baseline, assigned only
# to SPEED_TRAP_SECTOR. Same clean-laps-only + min_periods=ROLLING_LAPS
# treatment as delta_t_sector above.
# -----------------------------------------------------------------
speed_trap = master_clean[["Driver", "LapNumber", "SpeedST"]].sort_values(["Driver", "LapNumber"]).copy()
speed_trap["speedst_baseline_5lap"] = (
    speed_trap.groupby("Driver")["SpeedST"]
    .transform(lambda s: s.shift(1).rolling(ROLLING_LAPS, min_periods=ROLLING_LAPS).mean())
)
speed_trap["delta_v_trap"] = speed_trap["SpeedST"] - speed_trap["speedst_baseline_5lap"]

n_no_baseline_trap = speed_trap["speedst_baseline_5lap"].isna().sum()
print(f"delta_v_trap: {n_no_baseline_trap} / {len(speed_trap)} rows have no baseline "
      f"(fewer than {ROLLING_LAPS} prior clean laps for that driver) - these get NaN.")

# -----------------------------------------------------------------
# Assemble the sector-level observation table: one row per
# (Driver, LapNumber, sector in {1,2,3}). Skeleton is built from
# master_clean (clean_telemetry_lap==True), NOT all of master - an SC/pit/
# incident lap should not appear as its own row here at all, same 791-lap
# filter used by 03/04/05, not reinvented (see module docstring
# "2026-07-27 FIX").
# -----------------------------------------------------------------
all_driver_laps = master_clean[["Driver", "LapNumber"]].drop_duplicates()
sector_obs = all_driver_laps.merge(pd.DataFrame({"sector": [1, 2, 3]}), how="cross")

sector_obs = sector_obs.merge(delta_throttle, on=["Driver", "LapNumber", "sector"], how="left")
sector_obs = sector_obs.merge(superclip_frac, on=["Driver", "LapNumber", "sector"], how="left")
sector_obs = sector_obs.merge(
    sector_time_long[["Driver", "LapNumber", "sector", "delta_t_sector"]],
    on=["Driver", "LapNumber", "sector"], how="left",
)
sector_obs = sector_obs.merge(
    speed_trap[["Driver", "LapNumber", "delta_v_trap"]], on=["Driver", "LapNumber"], how="left",
)
# Δv_trap only meaningful in SPEED_TRAP_SECTOR - blank it elsewhere, don't
# fabricate a value for the other two sectors
sector_obs.loc[sector_obs["sector"] != SPEED_TRAP_SECTOR, "delta_v_trap"] = np.nan

sector_obs = sector_obs.sort_values(["Driver", "LapNumber", "sector"]).reset_index(drop=True)
print(f"\nAssembled sector_obs: {sector_obs.shape}")
print("NaN counts per column:")
print(sector_obs[["delta_v_trap", "delta_t_sector", "delta_throttle", "superclip_occupancy_frac"]].isna().sum())

out_path = f"{PROCESSED_DIR}/energy_ladder_sector_obs.parquet"
sector_obs.to_parquet(out_path, index=False)
print(f"\nSaved -> {out_path} (raw, non-z-scored delta_throttle/superclip_occupancy_frac)")

# -----------------------------------------------------------------
# Per-sector z-score of delta_throttle and superclip_occupancy_frac (see
# module docstring "2026-07-27 FIX #2"). Mean/std computed over CLEAN
# sector-rows only (sector_obs is already built on the clean-lap skeleton -
# see "2026-07-27 FIX" above - so no additional filtering is needed here,
# but NaN rows are excluded from the mean/std calculation via pandas'
# default skipna behavior, not silently included as 0).
# delta_t_sector is deliberately NOT z-scored here - it is already relative
# to the driver's own rolling baseline (a per-driver correction), not a
# sector-geometry confound like the other two.
# -----------------------------------------------------------------
for col in ["delta_throttle", "superclip_occupancy_frac"]:
    sector_mean = sector_obs.groupby("sector")[col].transform("mean")
    sector_std = sector_obs.groupby("sector")[col].transform("std")
    sector_obs[f"{col}_sector_z"] = (sector_obs[col] - sector_mean) / sector_std

print("\nPer-sector mean/std used for z-scoring (clean sector-rows only):")
for col in ["delta_throttle", "superclip_occupancy_frac"]:
    print(f"  {col}:")
    print(sector_obs.groupby("sector")[col].agg(["mean", "std", "count"]).to_string())

# -----------------------------------------------------------------
# Fit slow-layer HMM: one shared model across all drivers/laps, sequences
# are one driver's sectors IN ORDER (sector 1,2,3 per lap, laps in
# LapNumber order) - so within-lap sector-to-sector and across-lap
# (sector 3 -> next lap's sector 1) transitions are both learned, matching
# "sector-level hidden state" as a continuous chain across the race, not
# reset each lap. Rows with all-NaN features (a sector with zero
# full_throttle&straight_mode samples at all) are dropped from the fit
# but kept in the saved parquet for completeness.
# -----------------------------------------------------------------
feature_cols = ["delta_v_trap", "delta_t_sector", "delta_throttle", "superclip_occupancy_frac"]

fit_df = sector_obs.sort_values(["Driver", "LapNumber", "sector"]).reset_index(drop=True)
# hmmlearn cannot handle NaN in emissions - Δv_trap is NaN outside
# SPEED_TRAP_SECTOR by design (2/3 of rows), so it cannot be used as a
# per-observation HMM feature without either (a) dropping 2/3 of the data,
# or (b) imputing, both of which distort the model. Per CLAUDE.md, Δv_trap
# is one of 4 emission signals "per sector" - but a sector-level HMM with a
# feature that's structurally NaN in 2 of every 3 rows cannot include it
# directly. This is flagged rather than silently worked around: proceeding
# with the 3 always-available features (delta_t_sector, delta_throttle,
# superclip_occupancy_frac) for the actual HMM fit, and leaving delta_v_trap
# in the saved observation table for separate/manual inspection of the
# speed-trap sector specifically, not fed into GaussianHMM below.
print("\n*** NOTE: delta_v_trap is NaN in 2/3 of sector-rows by design "
      "(only meaningful in SPEED_TRAP_SECTOR) and cannot be used directly "
      "as a GaussianHMM emission feature without dropping most of the data "
      "or imputing. Proceeding with the other 3 features only; "
      "delta_v_trap remains in energy_ladder_sector_obs.parquet for manual "
      "inspection. Flag this design gap before treating the slow layer as final. ***")

hmm_feature_cols = ["delta_t_sector", "delta_throttle_sector_z", "superclip_occupancy_frac_sector_z"]
fit_df_valid = fit_df.dropna(subset=hmm_feature_cols).copy()
print(f"\nSector-rows usable for slow-layer HMM (non-NaN on all 3 features, "
      f"per-sector-z-scored delta_throttle/superclip_occupancy_frac): "
      f"{len(fit_df_valid)} / {len(fit_df)}")

# -----------------------------------------------------------------
# Attach Compound/Stint (from master_clean) for the generalized covariate-
# distribution diagnostic below - sector_obs/fit_df only carry Driver
# natively, Compound/Stint need a join. Stint is checked for presence
# rather than assumed (per request: skip and say so if not found).
# -----------------------------------------------------------------
covariate_join_cols = ["Driver", "LapNumber", "Compound"]
has_stint = "Stint" in master_clean.columns
if has_stint:
    covariate_join_cols.append("Stint")
else:
    print("\nNOTE: 'Stint' column not found in master_laps_metadata.csv - "
          "skipping Stint from the per-state covariate-distribution diagnostic.")

fit_df_valid = fit_df_valid.merge(
    master_clean[covariate_join_cols].drop_duplicates(subset=["Driver", "LapNumber"]),
    on=["Driver", "LapNumber"], how="left",
)
n_missing_covariate = fit_df_valid["Compound"].isna().sum()
if n_missing_covariate:
    print(f"WARNING: {n_missing_covariate} fit_df_valid rows got no Compound match after "
          f"the master_clean join - check (Driver, LapNumber) alignment.")

lengths = fit_df_valid.groupby("Driver", sort=False).size().values
group_id = fit_df_valid["Driver"] != fit_df_valid["Driver"].shift()
assert group_id.sum() == fit_df_valid["Driver"].nunique(), (
    "Driver groups not contiguous after sort - lengths array would be wrong. "
    "NOTE: sequences here are dropped-NaN sector-rows per driver, so gaps "
    "from dropped rows mean this is not a perfectly continuous sector chain - "
    "acceptable for this fit, but do not assume 'lengths' spans literally "
    "every sector of every lap."
)

X_raw = fit_df_valid[hmm_feature_cols].values.astype(np.float64)
scaler = StandardScaler()
X = scaler.fit_transform(X_raw)


def fit_slow_layer(n_components, low_transition_state_indices):
    """low_transition_state_indices: indices (into the n_components states)
    seeded with a low prior for transitioning INTO the "H" (or "Ample")
    state - i.e. the indices representing L_derate and L_harvest, seeded
    low for their transition to whichever index represents the top level.
    Kept simple: seeds a low prior from the LAST TWO state indices into
    the FIRST state index (index 0 = the assumed top level H/Ample by
    convention of how we order states below), everything else uniform.
    Which physical state each index ends up meaning is identified post-hoc
    from fitted means, same approach as 07.
    """
    best_model, best_ll = None, -np.inf
    for seed in range(N_RESTARTS):
        model = GaussianHMM(
            n_components=n_components, covariance_type="diag", n_iter=100,
            tol=1e-3, random_state=seed, verbose=False, min_covar=0.1,
            init_params="mc",
        )
        model.startprob_ = np.full(n_components, 1.0 / n_components)
        transmat_seed = np.full((n_components, n_components), 1.0 / n_components)
        for low_idx in low_transition_state_indices:
            transmat_seed[low_idx, 0] = LOW_TRANSITION_PRIOR
            remaining_mass = 1.0 - LOW_TRANSITION_PRIOR
            other_cols = [c for c in range(n_components) if c != 0]
            transmat_seed[low_idx, other_cols] = remaining_mass / len(other_cols)
        model.transmat_ = transmat_seed

        try:
            model.fit(X, lengths)
            ll = model.score(X, lengths)
            transmat_ok = np.all(np.isfinite(model.transmat_)) and np.allclose(model.transmat_.sum(axis=1), 1.0)
            valid = model.monitor_.converged and np.isfinite(ll) and transmat_ok
            print(f"    seed={seed}: ll={ll if np.isfinite(ll) else 'NaN'}, "
                  f"converged={model.monitor_.converged}, valid={valid}")
        except Exception as e:
            print(f"    seed={seed}: FAILED ({e})")
            continue
        if valid and ll > best_ll:
            best_ll, best_model = ll, model
    return best_model, best_ll


def n_free_params(n_components, n_features):
    n_startprob = n_components - 1
    n_transmat = n_components * (n_components - 1)
    n_means = n_components * n_features
    n_covars = n_components * n_features  # diag
    return n_startprob + n_transmat + n_means + n_covars


def check_covariate_distribution(labeled_df, covariate_col, n_components, threshold_pct=COVARIATE_DEVIATION_THRESHOLD_PCT):
    """Generalized version of the sector-distribution confound check -
    reused as-is for sector, Compound, Stint, Driver. Returns
    (any_flagged: bool, per_state_report: list of str) rather than printing
    directly, so the caller controls formatting/ordering across covariates.
    """
    overall_pct = labeled_df[covariate_col].value_counts(normalize=True) * 100
    categories = overall_pct.index.tolist()
    any_flagged = False
    lines = []
    for s in range(n_components):
        state_rows = labeled_df[labeled_df["slow_state"] == s]
        if len(state_rows) == 0:
            lines.append(f"    state {s}: 0 rows (empty state)")
            continue
        state_pct = state_rows[covariate_col].value_counts(normalize=True) * 100
        deviation = (state_pct.reindex(categories, fill_value=0) - overall_pct.reindex(categories, fill_value=0)).abs()
        max_deviation = deviation.max()
        worst_category = deviation.idxmax()
        flag = f" *** STILL BOUND TO {covariate_col}={worst_category!r} ***" if max_deviation > threshold_pct else ""
        if flag:
            any_flagged = True
        top_categories = state_pct.round(1).sort_values(ascending=False).head(5).to_dict()
        lines.append(f"    state {s} (n={len(state_rows)}): top values {top_categories}{flag}")
    return any_flagged, lines


def compute_run_lengths(labeled_df, n_components):
    """Mean run length per state: within each Driver's sector-sequence (in
    the order rows were sorted for the HMM fit), count consecutive runs of
    the same slow_state and average their lengths per state. A state that
    only ever appears as isolated singletons (mean_run_length close to 1)
    is not persisting the way a genuine, sustained energy level should -
    complements self_transition_p (a per-step probability) with a directly
    interpretable "how many sectors in a row, on average" number.
    """
    run_lengths = {s: [] for s in range(n_components)}
    for driver, group in labeled_df.groupby("Driver", sort=False):
        states = group["slow_state"].to_numpy()
        if len(states) == 0:
            continue
        current_state = states[0]
        current_len = 1
        for st in states[1:]:
            if st == current_state:
                current_len += 1
            else:
                run_lengths[current_state].append(current_len)
                current_state = st
                current_len = 1
        run_lengths[current_state].append(current_len)
    return {s: (np.mean(lens) if lens else float("nan")) for s, lens in run_lengths.items()}


results = {}
for n_components in range(N_COMPONENTS_MIN, N_COMPONENTS_MAX + 1):
    # Low-transition-prior seeded on the two highest state indices,
    # transitioning into state 0 (assumed top level) - same convention as
    # the original hand-written (3,[1,2])/(4,[2,3]) pairs, generalized.
    low_idx = [n_components - 2, n_components - 1] if n_components >= 3 else []
    print(f"\nFitting slow-layer HMM n_components={n_components} "
          f"(low-transition-into-top-level prior seeded on state indices {low_idx})...")
    model, ll = fit_slow_layer(n_components, low_idx)
    if model is None:
        print(f"  n_components={n_components}: ALL {N_RESTARTS} restarts failed/diverged.")
        continue
    k = n_free_params(n_components, len(hmm_feature_cols))
    n_obs = len(X)
    bic = -2 * ll + k * np.log(n_obs)
    aic = -2 * ll + 2 * k
    print(f"  Best: ll={ll:.1f}, per_obs_ll={ll/n_obs:.5f}, free_params={k}, BIC={bic:.1f}, AIC={aic:.1f}")
    results[n_components] = {"model": model, "ll": ll, "bic": bic, "aic": aic}

    means_unscaled = scaler.inverse_transform(model.means_)
    state_table = pd.DataFrame(means_unscaled, columns=hmm_feature_cols)
    state_table.insert(0, "state", range(n_components))
    state_table["self_transition_p"] = np.diag(model.transmat_)
    print(f"  Per-state means (n={n_components}, on the per-sector-z-scored feature scale):")
    print(state_table.to_string(index=False))

    # -------------------------------------------------------------
    # Per-state covariate-distribution diagnostics (re-run after the
    # 2026-07-27 FIX #2 z-scoring change, generalized from sector-only to
    # sector/Compound/Stint/Driver) - do NOT label states H/M/L_harvest/
    # L_derate without checking these first. Same reasoning as the original
    # sector check: a state that is really just recognizing "which
    # (sector/tyre/stint/driver) is this" rather than a genuine energy
    # level would show up as a large deviation from that covariate's
    # overall distribution.
    # -------------------------------------------------------------
    slow_states = model.predict(X, lengths)
    fit_df_valid_labeled = fit_df_valid.copy()
    fit_df_valid_labeled["slow_state"] = slow_states

    covariate_cols_to_check = ["sector", "Compound", "Driver"]
    if has_stint:
        covariate_cols_to_check.append("Stint")

    any_confound_flagged = False
    for covariate_col in covariate_cols_to_check:
        overall_pct = fit_df_valid_labeled[covariate_col].value_counts(normalize=True) * 100
        print(f"\n  Overall {covariate_col} distribution: {overall_pct.round(1).to_dict()}")
        flagged, lines = check_covariate_distribution(fit_df_valid_labeled, covariate_col, n_components)
        print(f"  Per-state {covariate_col} distribution (n={n_components}):")
        for line in lines:
            print(line)
        if flagged:
            any_confound_flagged = True

    if any_confound_flagged:
        print(f"  *** n={n_components}: at least one state remains concentrated in a single category "
              f"of at least one covariate (sector/Compound/Driver{'/Stint' if has_stint else ''}) beyond "
              f"the {COVARIATE_DEVIATION_THRESHOLD_PCT}pp threshold. Do not assign H/M/L_harvest/L_derate "
              f"labels to the flagged state(s) without further investigation. ***")
    else:
        print(f"  n={n_components}: no state's distribution on sector/Compound/Driver"
              f"{'/Stint' if has_stint else ''} deviates from the overall baseline by more than "
              f"{COVARIATE_DEVIATION_THRESHOLD_PCT} percentage points - no evidence of a remaining "
              f"confound in this candidate.")

    # -------------------------------------------------------------
    # Run-length persistence diagnostic (requested in addition to
    # self_transition_p, which is a per-step probability rather than a
    # directly interpretable "how many sectors in a row" number).
    # -------------------------------------------------------------
    mean_run_lengths = compute_run_lengths(fit_df_valid_labeled, n_components)
    print(f"\n  Mean run length per state (n={n_components}) - consecutive sectors in the same "
          f"state, within a driver's own sector sequence:")
    for s, mrl in mean_run_lengths.items():
        print(f"    state {s}: mean_run_length={mrl:.2f}" if not np.isnan(mrl) else f"    state {s}: no occurrences")
    overall_mean_run_length = np.nanmean(list(mean_run_lengths.values()))
    print(f"  Overall mean run length across states: {overall_mean_run_length:.2f}")

    # -------------------------------------------------------------
    # Duplicate-state check: any pair of states whose emission means (on
    # the z-scored feature scale actually fed to the HMM) are within
    # DUPLICATE_STATE_DISTANCE_THRESHOLD of each other may be an
    # over-fragmentation of one real state rather than two distinct
    # physical states - flagged for reference, not auto-resolved.
    # -------------------------------------------------------------
    z_means = model.means_  # already on the standardized (z-scored input) scale
    duplicate_pairs = []
    for i in range(n_components):
        for j in range(i + 1, n_components):
            dist = np.linalg.norm(z_means[i] - z_means[j])
            if dist < DUPLICATE_STATE_DISTANCE_THRESHOLD:
                duplicate_pairs.append((i, j, dist))
    if duplicate_pairs:
        print(f"\n  *** POSSIBLE STATE OVER-FRAGMENTATION (n={n_components}): the following state "
              f"pairs have emission-mean euclidean distance < {DUPLICATE_STATE_DISTANCE_THRESHOLD} "
              f"(on the z-scored feature scale) - may be a split of one real state rather than two "
              f"distinct physical states, not a confirmed conclusion: ***")
        for i, j, dist in duplicate_pairs:
            print(f"    state {i} vs state {j}: distance={dist:.3f}")
    else:
        print(f"\n  No state pairs found with emission-mean distance < "
              f"{DUPLICATE_STATE_DISTANCE_THRESHOLD} (n={n_components}).")

    results[n_components]["any_confound_flagged"] = any_confound_flagged
    results[n_components]["mean_run_lengths"] = mean_run_lengths
    results[n_components]["overall_mean_run_length"] = overall_mean_run_length
    results[n_components]["duplicate_pairs"] = duplicate_pairs

    joblib.dump(model, f"{MODELS_DIR}/energy_ladder_hmm_n{n_components}.joblib")

joblib.dump(scaler, f"{MODELS_DIR}/energy_ladder_feature_scaler.joblib")

# -----------------------------------------------------------------
# Final summary table across all candidates. Deliberately does NOT pick a
# "best" n - per request, that decision is left to manual review. Reports
# BIC/AIC alongside the two confound-style checks (any covariate-distribution
# flag; whether overall run-length looks degraded relative to the smallest
# candidates that were fit) so the choice isn't made on BIC/AIC numbers alone.
# -----------------------------------------------------------------
print("\n" + "=" * 70)
print("SUMMARY ACROSS ALL CANDIDATES (n not auto-selected - review manually)")
print("=" * 70)

fitted_ns = sorted(results.keys())
if fitted_ns:
    baseline_ns = [n for n in fitted_ns if n <= 4]
    baseline_run_length = (
        np.nanmean([results[n]["overall_mean_run_length"] for n in baseline_ns])
        if baseline_ns else float("nan")
    )
    print(f"Baseline mean run length (from n<=4 candidates, {baseline_ns}): {baseline_run_length:.2f}")

    summary_rows = []
    for n in fitted_ns:
        r = results[n]
        run_length_degraded = (
            not np.isnan(baseline_run_length)
            and r["overall_mean_run_length"] < baseline_run_length * 0.7  # >30% drop
        )
        summary_rows.append({
            "n_components": n,
            "BIC": round(r["bic"], 1),
            "AIC": round(r["aic"], 1),
            "any_confound_flagged": r["any_confound_flagged"],
            "run_length_degraded_vs_baseline": run_length_degraded,
            "overall_mean_run_length": round(r["overall_mean_run_length"], 2),
            "n_duplicate_state_pairs": len(r["duplicate_pairs"]),
        })
    summary_df = pd.DataFrame(summary_rows)
    print(summary_df.to_string(index=False))
    print("\nrun_length_degraded_vs_baseline flags candidates whose overall mean run length "
          "dropped more than 30% relative to the average of the n<=4 candidates - a signal "
          "(not proof) that adding states is fragmenting persistence rather than finding real "
          "additional structure.")
else:
    print("No candidates converged - nothing to summarize.")
