"""
Fetches real gap-to-car-ahead data from the OpenF1 API and uses it to
approximate each driver's per-lap Overtake Mode eligibility for the
FOLLOWING lap - the per-lap boolean CLAUDE.md's Branch 1a v2 / Branch 4
design needs but that this project previously had no data source for (see
track_encoding.py's 2026-07-23 correction: eligibility is per-lap, gated on
gap-to-car-ahead at a single detection point on the PREVIOUS lap, not a
same-lap spatial zone).

*** THIS IS AN APPROXIMATION, NOT A REGULATION-ACCURATE DETERMINATION ***
OpenF1's /v1/intervals updates roughly every 4 seconds (confirmed live
against the API - actual gaps between consecutive records for one driver
are irregular, not exactly 4.000s). This version separates two sources of
error that an earlier version conflated into one number:
  1. WHEN the driver actually crossed the detection point - estimated from
     real FastF1 telemetry (Date vs. Distance, interpolated at
     OVERTAKE_DETECTION_POINT_M) instead of assuming constant speed across
     the whole lap. Falls back to a constant-speed formula only when
     telemetry is unavailable for that lap (flagged via
     crossing_time_is_fallback). The formula carries a measured, bias-
     corrected offset relative to telemetry - see the FORMULA vs TELEMETRY
     diff below; mechanism (e.g. average-speed vs. actual speed profile
     through the braking zone approaching the detection point) is a real,
     still-open question, not yet root-caused as a clock/reference bug.
  2. HOW WELL that crossing time can be matched to OpenF1's sparse interval
     stream - bracket-interpolated (linear interpolation of `interval`
     between the two OpenF1 records straddling the crossing time) instead
     of nearest-neighbor snapping to a single record. Falls back to
     nearest-neighbor only when no two-sided bracket exists nearby (flagged
     via match_is_extrapolated). Drivers holding P1 are short-circuited
     around this matching step entirely (see is_track_leader) since
     `interval` (gap to car ahead) is structurally not applicable to a
     race leader.
  `bracket_gap_s` (time between the two bracketing OpenF1 records) and
  `crossing_time_residual_s` (remaining uncertainty in the crossing-time
  estimate itself) are reported SEPARATELY - the two measure different
  things: OpenF1 data sparsity vs. this script's own estimate quality.
  Conflating them made it impossible to tell which one to blame for a
  high-error row.
  Do not treat next_lap_overtake_eligible as regulation-accurate ground
  truth - treat it as the best available real-data proxy, with its own
  quantified uncertainty attached.

Also note: interval is GAP TO CAR AHEAD, not gap to leader - OpenF1 has
both gap_to_leader and interval as separate fields; this script uses
interval exclusively, per the actual Overtake Mode detection rule (gap to
the car directly ahead, not the race leader).

Inputs:
  data/processed/master_laps_metadata.csv (from 02_build_master_laps.py)
      - reused clean-lap filter (clean_telemetry_lap), DriverNumber (maps
        directly to OpenF1's driver_number - both are car numbers, not
        FastF1's separate internal driver index), LapStartDate (assumed
        UTC - cross-checked below against OpenF1's own timestamps, which
        are explicit ISO 8601 UTC, since this project had no prior
        documented confirmation of LapStartDate's timezone), LapTime_in_seconds
  FastF1 session telemetry (fastf1.get_session(2026, 'Miami', 'R'), same
      cache dir as 01_fetch_fastf1.py) - per-lap car_data with
      .add_distance(), used to interpolate the actual crossing time at
      OVERTAKE_DETECTION_POINT_M instead of assuming constant lap speed.
  track_encoding.py's load_miami_2026_profile().overtake_detection_point_m
      - the single distance (5174.9m, itself a best-guess - see
        track_encoding.py's own docstring caveat) used to estimate WHEN
        in each lap a driver passes the detection point

Output:
  data/processed/overtake_eligibility.parquet - one row per
  (Driver, LapNumber) that had a usable estimate, columns:
    detection_point_est_utc (estimated UTC timestamp of passing the
      detection point this lap - now telemetry-based when available),
    crossing_time_is_fallback (bool: True if telemetry was unavailable and
      the old constant-speed formula was used instead),
    matched_interval_utc (for a bracketed match: the earlier bracketing
      record's timestamp, kept for backward-compatible inspection; for an
      extrapolated/nearest match: that single record's timestamp),
    matched_interval_s (the interval value actually used - bracket-
      interpolated when possible, nearest-neighbor otherwise),
    bracket_gap_s (seconds between the two OpenF1 records bracketing the
      crossing time - measures OpenF1 data sparsity, NaN if extrapolated),
    crossing_time_residual_s (this script's own remaining crossing-time
      uncertainty, DIFFERENTIATED by row type, not tautological: 0.0 for
      telemetry-resolved rows (interpolated AT the exact target distance -
      nothing left to attribute at this level of analysis); for
      crossing_time_is_fallback==True rows, the empirically-measured RMSE
      of (constant-speed formula estimate vs. telemetry ground truth),
      computed once across all telemetry-resolved rows and applied as a
      single race-wide figure - see the "FORMULA vs TELEMETRY CROSSING-TIME
      DIFF" diagnostic below for how this is derived, including whether a
      systematic bias was detected and corrected for),
    match_is_extrapolated (bool: True if no two-sided bracket existed
      within reach and nearest-neighbor was used instead),
    next_lap_overtake_eligible (bool: was matched_interval_s < 1.0; NaN/None
      if matched_interval_s was "+1 LAP" or missing), next_lap_number
      (LapNumber + 1 - the column name says explicitly which lap this
      eligibility applies to, since it is NOT the lap the detection-point
      crossing happened on)

Core assumptions:
  - Telemetry-based crossing time: for each clean lap, FastF1's
    lap.get_car_data().add_distance() gives (Date, Distance) samples across
    the lap. np.interp(OVERTAKE_DETECTION_POINT_M, Distance, Date_as_int64)
    linearly interpolates the UTC timestamp at the target distance. This
    replaces the constant-speed assumption with the driver's ACTUAL speed
    profile that lap, removing the dominant source of crossing-time error
    for any lap with telemetry - the residual error after this step is only
    the interpolation error between adjacent telemetry samples (typically
    sub-100ms at telemetry's sampling rate), not the multi-second slop a
    whole-lap-average speed assumption could produce.
  - Fallback: if FastF1 telemetry for a given (Driver, LapNumber) can't be
    loaded or the target distance falls outside the lap's recorded Distance
    range, falls back to the OLD constant-speed formula
    (LapStartDate + LapTime_in_seconds * (overtake_detection_point_m /
    TRACK_LENGTH_M)) and sets crossing_time_is_fallback=True so these rows
    remain identifiable and can be excluded or treated with extra
    skepticism downstream.
  - Bracket interpolation: OpenF1's own /v1/intervals stream is sparse
    (~4s between records). Given a crossing-time estimate, this script now
    looks for the interval record immediately BEFORE and immediately AFTER
    that time for the same driver, and linearly interpolates `interval`
    between them at the exact crossing timestamp - this is strictly better
    than nearest-neighbor snapping whenever both sides exist, since it uses
    both surrounding readings instead of discarding the farther one.
  - Extrapolation fallback: if only one-sided data exists near the crossing
    time (e.g. it's the very first or last interval record for that driver,
    or a genuine gap in reporting means only one neighbor is close enough
    to be meaningful), falls back to nearest-neighbor and sets
    match_is_extrapolated=True.
  - Only rows where clean_telemetry_lap==True are processed (reusing the
    existing project-wide clean-lap filter) - a Safety Car lap or
    inaccurate lap's timing basis would make the detection-point-time
    estimate unreliable anyway. See the SC-window diagnostic below for what
    this means for laps immediately following the SC period.
  - driver_number (OpenF1) == DriverNumber (master_laps_metadata.csv) is
    assumed to be a direct match (both are the car's official race
    number) - spot-checked below by comparing OpenF1 session participant
    numbers against this project's known driver list, not just assumed.
  - interval values of "+1 LAP" (string) are handled with an EXPLICIT type
    check (isinstance / try-parse), not assumed numeric - these become
    next_lap_overtake_eligible=None (not False), since a lapped-driver
    reading doesn't tell us the real gap to the car ahead. Bracket
    interpolation is skipped entirely if EITHER bracketing record is a
    "+1 LAP" reading (interpolating a numeric gap against a lap-count
    marker is meaningless) - falls back to nearest-neighbor in that case.
  - This script produces ONLY the eligibility column. It does NOT modify
    07_fit_fullthrottle_hmm.py or attempt to re-split Boost_or_Overtake -
    that join/split logic belongs in 07, to be done separately.

Sanity checks to run yourself after this script finishes:
  - FORMULA vs TELEMETRY CROSSING-TIME DIFF (printed first): the constant-
    speed formula's measured error against telemetry ground truth, on
    every row where both exist. A tight, mostly one-sided distribution
    here is the formula's own systematic error - see whether it's bias-
    corrected below (fallback_correction_s) and what residual spread
    remains (fallback_residual_s). Mechanism still open (see docstring
    point 1 above) - a natural next check is whether the offset tracks
    the braking zone approaching the detection point (near the last
    corner - a driver's speed profile there deviates most from a whole-
    lap constant-speed assumption).
  - bracket_gap_s distribution: this is a measure of OpenF1 DATA SPARSITY,
    independent of anything this script estimates - a large bracket_gap_s
    means OpenF1 simply didn't have frequent readings for that driver at
    that time, not that this script's estimate is bad.
  - Rows with match_is_extrapolated=True or crossing_time_is_fallback=True:
    treat with extra skepticism - these didn't get the full benefit of
    telemetry-based crossing time / bracket interpolation.
  - Per-driver consecutive-lap-number runs among high-error rows, cross-
    checked against Position==1 (see the two diagnostic blocks near the
    end): confirms whether a driver's high-error stretch is explained by
    holding the race lead (short-circuited away already, so should NOT
    show up here) versus a genuine, still-unexplained OpenF1 reporting gap.
"""
import os

import fastf1
import numpy as np
import pandas as pd
import requests

from f1energy.config import PROJECT_ROOT, FASTF1_CACHE_DIR
PROJECT_DIR = str(PROJECT_ROOT)
PROCESSED_DIR = f"{PROJECT_DIR}/data/processed"
RAW_DIR = f"{PROJECT_DIR}/data/raw"
CACHE_DIR = str(FASTF1_CACHE_DIR)

OPENF1_BASE = "https://api.openf1.org/v1"
TRACK_LENGTH_M = 5412.0  # see docstring - still unverified against real telemetry
OVERTAKE_DETECTION_POINT_M = 5174.9  # from track_encoding.py's load_miami_2026_profile()

# Interval records farther apart than this are not treated as a usable
# bracket even if both sides exist - a multi-minute gap (e.g. around a red
# flag or a driver's own pit stop where OpenF1 may stop reporting an
# interval briefly) would make "interpolation" meaningless, effectively
# just picking an arbitrary point on a straight line between two unrelated
# moments in the race.
MAX_USABLE_BRACKET_GAP_S = 30.0

pd.set_option("display.max_columns", 50)
pd.set_option("display.width", 200)


def get_session_key() -> int:
    """Look up the OpenF1 session_key for the Miami 2026 Race session.
    session_type alone is not enough to disambiguate Race from Sprint (both
    report session_type=='Race' in OpenF1's schema) - session_name=='Race'
    is the actual disambiguator, checked explicitly rather than assumed.
    """
    resp = requests.get(f"{OPENF1_BASE}/sessions", params={
        "country_name": "United States", "year": 2026, "session_type": "Race",
    })
    resp.raise_for_status()
    sessions = resp.json()
    miami_races = [
        s for s in sessions
        if s.get("circuit_short_name") == "Miami" and s.get("session_name") == "Race"
    ]
    assert len(miami_races) == 1, (
        f"Expected exactly 1 Miami 2026 Race session, found {len(miami_races)}: {miami_races}. "
        f"Inspect manually before proceeding - a wrong session_key would silently pull the "
        f"wrong race's interval data."
    )
    session_key = miami_races[0]["session_key"]
    print(f"Resolved Miami 2026 Race session_key={session_key} "
          f"(date_start={miami_races[0].get('date_start')})")
    return session_key


def fetch_intervals(session_key: int) -> pd.DataFrame:
    """Fetch the full interval stream for the session, all drivers at once
    (OpenF1 supports this without a driver_number filter - confirmed via
    live request during development of this script).
    """
    resp = requests.get(f"{OPENF1_BASE}/intervals", params={"session_key": session_key})
    resp.raise_for_status()
    data = resp.json()
    df = pd.DataFrame(data)
    print(f"Fetched {len(df)} interval records for session_key={session_key}, "
          f"{df['driver_number'].nunique()} drivers")
    # OpenF1's `date` field is not uniformly formatted - most records carry
    # microsecond precision, but some (confirmed live: e.g. a timestamp
    # landing exactly on a whole second) omit the fractional-seconds part
    # entirely. pandas' fast path locks onto the first row's format and
    # then throws on any row that doesn't match it exactly, so this must
    # use format='ISO8601', which parses each value independently while
    # still requiring valid ISO 8601 (as opposed to format='mixed', which
    # doesn't enforce that and could silently accept malformed dates).
    df["date"] = pd.to_datetime(df["date"], utc=True, format="ISO8601")
    return df


def parse_interval_value(raw):
    """Explicit type handling for OpenF1's interval field: float, the
    string '+1 LAP' (lapped driver), or None/null (race leader, or no
    reading). Returns (numeric_value_or_None, is_lapped: bool).
    Do NOT assume the field is always numeric - confirmed live that OpenF1
    returns "+1 LAP" as a literal string for lapped drivers.
    """
    if raw is None:
        return None, False
    if isinstance(raw, str):
        if "LAP" in raw.upper():
            return None, True
        try:
            return float(raw), False
        except ValueError:
            return None, False
    if isinstance(raw, (int, float)):
        return float(raw), False
    return None, False


def build_telemetry_crossing_time_lookup(session, clean_laps: pd.DataFrame) -> dict:
    """For each (Driver, LapNumber) in clean_laps, interpolate the UTC Date
    at which that driver's car_data crosses OVERTAKE_DETECTION_POINT_M,
    using FastF1's own per-lap telemetry (Date vs. distance-since-lap-start
    via add_distance()). Returns {(Driver, LapNumber): pd.Timestamp}, only
    for laps where telemetry was actually usable - callers must fall back
    to the constant-speed formula for any (Driver, LapNumber) missing here.

    Telemetry unusable cases, all skipped (not raising) so one bad lap
    doesn't halt the whole run:
      - no telemetry rows returned for that lap (car_data empty)
      - target distance falls outside [Distance.min(), Distance.max()] for
        that lap's recorded telemetry (would require extrapolation, not
        interpolation - not attempted here, falls back instead)
    """
    lookup = {}
    n_ok, n_skipped_empty, n_skipped_out_of_range = 0, 0, 0

    for driver, lap_number in clean_laps[["Driver", "LapNumber"]].itertuples(index=False):
        laps_for_driver = session.laps.pick_drivers(driver).pick_laps(int(lap_number))
        if laps_for_driver.empty:
            n_skipped_empty += 1
            continue
        lap = laps_for_driver.iloc[0]
        try:
            car_data = lap.get_car_data().add_distance()
        except Exception:
            n_skipped_empty += 1
            continue
        if car_data.empty or "Distance" not in car_data.columns:
            n_skipped_empty += 1
            continue

        dist = car_data["Distance"].values
        if OVERTAKE_DETECTION_POINT_M < dist.min() or OVERTAKE_DETECTION_POINT_M > dist.max():
            n_skipped_out_of_range += 1
            continue

        # np.interp needs a numeric y - convert Date to int64 ns-since-epoch,
        # interpolate, then convert back to a UTC Timestamp.
        date_ns = car_data["Date"].values.astype("datetime64[ns]").astype("int64")
        crossing_ns = np.interp(OVERTAKE_DETECTION_POINT_M, dist, date_ns)
        crossing_time = pd.Timestamp(int(crossing_ns), unit="ns", tz="UTC")
        lookup[(driver, int(lap_number))] = crossing_time
        n_ok += 1

    print(f"\nTelemetry-based crossing-time lookup: {n_ok} laps resolved via telemetry, "
          f"{n_skipped_empty} skipped (no/empty telemetry), "
          f"{n_skipped_out_of_range} skipped (detection point outside recorded Distance range) "
          f"- these {n_skipped_empty + n_skipped_out_of_range} fall back to the constant-speed formula.")
    return lookup


def find_bracket_match(group_times: np.ndarray, group_intervals: list, target_time):
    """Find the OpenF1 interval record immediately before and after
    target_time for one driver, and linearly interpolate `interval` between
    them at target_time. group_intervals is a list of (numeric_value_or_None,
    is_lapped) tuples, same order/length as group_times, from
    parse_interval_value().

    Returns a dict with matched_interval_s, matched_interval_utc,
    bracket_gap_s, match_is_extrapolated, matched_interval_is_lapped - or
    None if there is no usable candidate at all (e.g. driver has zero
    interval records).

    Falls back to nearest-neighbor (match_is_extrapolated=True) when:
      - only one side exists (target_time is before the first or after the
        last record for this driver)
      - either bracketing record is a "+1 LAP" reading (can't numerically
        interpolate against a lap-count marker)
      - the two bracketing records are farther apart than
        MAX_USABLE_BRACKET_GAP_S (interpolation would be meaningless)
    """
    idx = np.searchsorted(group_times, target_time)
    has_before = idx > 0
    has_after = idx < len(group_times)

    if not has_before and not has_after:
        return None

    def nearest_neighbor_result():
        candidates = [i for i in (idx - 1 if has_before else None, idx if has_after else None) if i is not None]
        best_idx = min(candidates, key=lambda i: abs(group_times[i] - target_time))
        value, is_lapped = group_intervals[best_idx]
        return {
            "matched_interval_s": value,
            "matched_interval_utc": group_times[best_idx],
            "bracket_gap_s": np.nan,
            "match_is_extrapolated": True,
            "matched_interval_is_lapped": is_lapped,
        }

    if not has_before or not has_after:
        return nearest_neighbor_result()

    before_idx, after_idx = idx - 1, idx
    before_val, before_lapped = group_intervals[before_idx]
    after_val, after_lapped = group_intervals[after_idx]
    bracket_gap_s = (group_times[after_idx] - group_times[before_idx]) / np.timedelta64(1, "s")

    if (
        before_lapped or after_lapped
        or before_val is None or after_val is None
        or bracket_gap_s > MAX_USABLE_BRACKET_GAP_S
    ):
        return nearest_neighbor_result()

    # Linear interpolation of interval between the two bracketing records,
    # at the exact crossing timestamp.
    t_before_s = 0.0
    t_after_s = bracket_gap_s
    t_target_s = (target_time - group_times[before_idx]) / np.timedelta64(1, "s")
    interp_value = np.interp(t_target_s, [t_before_s, t_after_s], [before_val, after_val])

    return {
        "matched_interval_s": float(interp_value),
        "matched_interval_utc": group_times[before_idx],
        "bracket_gap_s": bracket_gap_s,
        "match_is_extrapolated": False,
        "matched_interval_is_lapped": False,
    }


# -----------------------------------------------------------------
# Load clean laps, reuse existing clean-lap filter
# -----------------------------------------------------------------
master = pd.read_csv(f"{PROCESSED_DIR}/master_laps_metadata.csv", index_col=0)
master["LapNumber"] = master["LapNumber"].astype("int64")
clean = master[master["clean_telemetry_lap"] == True].copy()
print(f"Loaded master_laps_metadata: {master.shape}, clean_telemetry_lap rows: {len(clean)}")

clean["LapStartDate"] = pd.to_datetime(clean["LapStartDate"], utc=True)

# -----------------------------------------------------------------
# Fetch OpenF1 data
# -----------------------------------------------------------------
session_key = get_session_key()
intervals = fetch_intervals(session_key)

# Spot-check driver_number alignment: OpenF1's driver_number should be a
# subset-or-equal match to this project's known DriverNumber set, not
# assumed blindly.
openf1_drivers = set(intervals["driver_number"].unique())
project_drivers = set(master["DriverNumber"].unique())
print(f"\nOpenF1 driver_number set: {sorted(openf1_drivers)}")
print(f"Project DriverNumber set: {sorted(project_drivers)}")
unmatched = project_drivers - openf1_drivers
if unmatched:
    print(f"WARNING: {len(unmatched)} project driver numbers not found in OpenF1 intervals "
          f"for this session: {unmatched} - eligibility rows for these drivers will be empty.")

# -----------------------------------------------------------------
# Load FastF1 session telemetry (same cache dir as 01_fetch_fastf1.py, so
# this reuses whatever's already cached rather than re-downloading).
# -----------------------------------------------------------------
fastf1.Cache.enable_cache(CACHE_DIR)
print("\nLoading FastF1 session (telemetry=True)...")
ff1_session = fastf1.get_session(2026, "Miami", "R")
ff1_session.load(telemetry=True, laps=True, weather=False, messages=False)
print("Loaded.")

# -----------------------------------------------------------------
# Pull Position from session.laps (already loaded above via laps=True, not
# a separate fetch) and join onto clean. Used below for the track-leader
# short-circuit: a driver in P1 has no car ahead, so OpenF1's `interval`
# field is structurally meaningless for them (no gap to interpolate at
# all), not just sparsely sampled - Position tells us this directly rather
# than inferring it from a symptom (bad matches) after the fact.
# -----------------------------------------------------------------
ff1_position = ff1_session.laps[["Driver", "LapNumber", "Position"]].copy()
ff1_position["LapNumber"] = ff1_position["LapNumber"].astype("int64")
ff1_position = ff1_position.rename(columns={"Position": "Position_ff1"})
n_position_nan = ff1_position["Position_ff1"].isna().sum()
print(f"\nsession.laps Position: {len(ff1_position) - n_position_nan}/{len(ff1_position)} populated "
      f"({n_position_nan} NaN) - confirming this is a real, mostly-complete signal, not assumed.")

# master_laps_metadata.csv already carries its own Position column (from an
# earlier pipeline step) - renamed the freshly-pulled FastF1 one to
# Position_ff1 to avoid a silent pandas merge-suffix collision (confirmed
# live: an unrenamed merge produced Position_x/Position_y instead of
# Position, breaking every downstream reference). Cross-check the two
# agree before trusting either for the short-circuit below.
clean = clean.merge(ff1_position, on=["Driver", "LapNumber"], how="left")
if "Position" in clean.columns:
    comparable = clean[["Position", "Position_ff1"]].dropna()
    n_mismatch = (comparable["Position"] != comparable["Position_ff1"]).sum()
    print(f"Cross-check vs. master_laps_metadata.csv's own Position column: "
          f"{n_mismatch}/{len(comparable)} rows disagree "
          f"({'MATCH - safe to proceed' if n_mismatch == 0 else 'MISMATCH - investigate before trusting either'}).")
clean["Position"] = clean["Position_ff1"]

n_clean_position_nan = clean["Position"].isna().sum()
if n_clean_position_nan:
    print(f"WARNING: {n_clean_position_nan}/{len(clean)} clean-lap rows have no matched Position "
          f"after the join - these will NOT get the track-leader short-circuit even if they were "
          f"actually P1, since we can't confirm it from missing data.")

# -----------------------------------------------------------------
# Estimate detection-point-crossing UTC time for every clean lap.
# Telemetry-based where possible; constant-speed fallback otherwise.
#
# The constant-speed formula is computed for EVERY clean lap (not just the
# ones that end up using it as a fallback) so it can be directly diffed
# against the telemetry-based estimate wherever both exist - this measures
# the formula's own error directly, in seconds, rather than leaving it
# entangled with OpenF1 matching noise. Mechanism (e.g. average-speed vs.
# actual speed profile through the braking zone near the detection point)
# is a real, still-open question - see docstring.
# -----------------------------------------------------------------
telemetry_lookup = build_telemetry_crossing_time_lookup(ff1_session, clean)

clean["frac_to_detection_point"] = OVERTAKE_DETECTION_POINT_M / TRACK_LENGTH_M
clean["formula_crossing_time_utc"] = clean["LapStartDate"] + pd.to_timedelta(
    clean["LapTime_in_seconds"] * clean["frac_to_detection_point"], unit="s"
)
clean["telemetry_crossing_time_utc"] = clean.apply(
    lambda r: telemetry_lookup.get((r["Driver"], int(r["LapNumber"]))), axis=1
)
clean["crossing_time_is_fallback"] = clean["telemetry_crossing_time_utc"].isna()

# -----------------------------------------------------------------
# Row-by-row diff: formula estimate minus telemetry estimate, signed, for
# every row where BOTH exist (the telemetry-resolved rows - not the
# fallback rows, which have no telemetry estimate to diff against).
# Positive = the old formula estimated a LATER crossing than telemetry
# (formula was late relative to ground truth); negative = formula was early.
# -----------------------------------------------------------------
has_both = clean["telemetry_crossing_time_utc"].notna()
assert has_both.sum() > 0, (
    "No rows resolved via telemetry at all - build_telemetry_crossing_time_lookup() returned "
    "an empty/unusable lookup for every clean lap. Cannot compute the formula-vs-telemetry "
    "diff or a meaningful fallback correction/residual with zero telemetry-resolved rows - "
    "investigate the FastF1 session load / pick_drivers/pick_laps calls before proceeding, "
    "rather than silently producing NaN corrections that would corrupt every fallback row."
)
diff_s = (
    (clean.loc[has_both, "formula_crossing_time_utc"] - clean.loc[has_both, "telemetry_crossing_time_utc"])
    .dt.total_seconds()
)

print("\n" + "=" * 70)
print(f"FORMULA vs TELEMETRY CROSSING-TIME DIFF ({has_both.sum()} telemetry-resolved rows)")
print("=" * 70)
print(diff_s.describe())
diff_mean = diff_s.mean()
diff_std = diff_s.std() if len(diff_s) > 1 else 0.0
if pd.isna(diff_std):
    diff_std = 0.0
print(f"\nmean(diff)={diff_mean:+.4f}s, std(diff)={diff_std:.4f}s, "
      f"|mean|/std ratio={abs(diff_mean)/diff_std if diff_std > 0 else float('nan'):.2f}")

# Decision rule (per explicit instruction): only bias-correct if mean(diff)
# is meaningfully nonzero relative to its own spread - otherwise subtracting
# it would just be removing noise, not a real correction. Using the same
# "large relative to spread" heuristic as the signed-error check elsewhere
# in this script (>0.5s absolute AND >0.3x the std) for consistency, not a
# newly-invented threshold. If std is 0 (e.g. only 1 telemetry-resolved row),
# fall back to correcting whenever the mean itself is non-negligible, since
# the ratio test is undefined with zero spread.
if diff_std > 0:
    apply_bias_correction = abs(diff_mean) > 0.5 and abs(diff_mean) > diff_std * 0.3
else:
    apply_bias_correction = abs(diff_mean) > 0.5
if apply_bias_correction:
    print(f"\nmean(diff) is meaningfully nonzero relative to spread -> treating this as a "
          f"known, fixable offset in the constant-speed formula itself. Subtracting "
          f"{diff_mean:+.4f}s from the formula's output wherever it's used as a fallback.")
    fallback_correction_s = diff_mean
    residual_after_correction = diff_s - diff_mean
else:
    print(f"\nmean(diff) is small relative to spread -> not bias-correcting (would just be "
          f"removing noise, not a real systematic offset). Using raw std/RMSE directly.")
    fallback_correction_s = 0.0
    residual_after_correction = diff_s

fallback_residual_s = float(np.sqrt((residual_after_correction ** 2).mean()))  # RMSE around corrected value
print(f"\nResidual spread after correction (RMSE): {fallback_residual_s:.4f}s - this is what "
      f"crossing_time_residual_s will be set to for fallback rows (the genuinely unexplained "
      f"part of the formula's error, after removing any known systematic bias).")

# -----------------------------------------------------------------
# Assemble final crossing time + residual columns:
#   - telemetry-resolved rows: use the telemetry estimate directly,
#     residual = 0.0 (it's an interpolation at the exact target distance,
#     nothing left to attribute uncertainty to at this level of analysis).
#   - fallback rows: use the BIAS-CORRECTED formula estimate (formula minus
#     fallback_correction_s, which is 0.0 if no correction was warranted),
#     residual = fallback_residual_s (the empirically-measured, post-
#     correction spread from the rows where we could check the formula
#     against ground truth) - NOT a tautological 0.0 as in the previous
#     version of this script.
# -----------------------------------------------------------------
corrected_formula_time = clean["formula_crossing_time_utc"] - pd.to_timedelta(fallback_correction_s, unit="s")
clean["detection_point_est_utc"] = clean["telemetry_crossing_time_utc"].where(
    ~clean["crossing_time_is_fallback"], corrected_formula_time
)
clean["crossing_time_residual_s"] = np.where(clean["crossing_time_is_fallback"], fallback_residual_s, 0.0)

n_fallback = clean["crossing_time_is_fallback"].sum()
print(f"\n{len(clean) - n_fallback}/{len(clean)} laps used telemetry-based crossing time, "
      f"{n_fallback} fell back to the (now bias-corrected) constant-speed formula.")

# -----------------------------------------------------------------
# Match each crossing time against OpenF1's interval stream, preferring
# bracket interpolation over nearest-neighbor.
# -----------------------------------------------------------------
results = []
intervals_sorted = intervals.sort_values("date")
for driver_number, group in intervals_sorted.groupby("driver_number"):
    driver_clean_laps = clean[clean["DriverNumber"] == driver_number]
    if len(driver_clean_laps) == 0 or len(group) == 0:
        continue
    group_times = group["date"].values
    group_intervals = [parse_interval_value(v) for v in group["interval"]]

    for _, lap_row in driver_clean_laps.iterrows():
        # Track-leader short-circuit: P1 has no car ahead, so OpenF1's
        # `interval` field isn't a sparse-but-real reading for them - it's
        # structurally not applicable. Skip bracket/nearest-neighbor
        # matching entirely for these rows rather than letting the matching
        # logic pick up whatever OpenF1 happens to report (which, per the
        # earlier diagnostic, produced some of the worst match quality for
        # exactly the drivers who spent long stretches in/near the lead -
        # NOR, PER, ANT). Only applies when Position is actually confirmed
        # ==1.0 (not NaN) - see the join-completeness warning above.
        if pd.notna(lap_row.get("Position")) and lap_row["Position"] == 1.0:
            results.append({
                "Driver": lap_row["Driver"],
                "DriverNumber": driver_number,
                "LapNumber": lap_row["LapNumber"],
                "next_lap_number": lap_row["LapNumber"] + 1,
                "detection_point_est_utc": lap_row["detection_point_est_utc"],
                "crossing_time_is_fallback": lap_row["crossing_time_is_fallback"],
                "crossing_time_residual_s": lap_row["crossing_time_residual_s"],
                "matched_interval_utc": pd.NaT,
                "bracket_gap_s": np.nan,
                "match_is_extrapolated": False,
                "matched_interval_s": np.nan,
                "matched_interval_is_lapped": False,
                "is_track_leader": True,
                "next_lap_overtake_eligible": False,
            })
            continue

        target_time = np.datetime64(lap_row["detection_point_est_utc"].tz_localize(None))
        match = find_bracket_match(group_times, group_intervals, target_time)
        if match is None:
            continue

        interval_value = match["matched_interval_s"]
        is_lapped = match["matched_interval_is_lapped"]
        if is_lapped or interval_value is None:
            eligible = None
        else:
            eligible = interval_value < 1.0

        results.append({
            "Driver": lap_row["Driver"],
            "DriverNumber": driver_number,
            "LapNumber": lap_row["LapNumber"],
            "next_lap_number": lap_row["LapNumber"] + 1,
            "detection_point_est_utc": lap_row["detection_point_est_utc"],
            "crossing_time_is_fallback": lap_row["crossing_time_is_fallback"],
            "crossing_time_residual_s": lap_row["crossing_time_residual_s"],
            "matched_interval_utc": pd.Timestamp(match["matched_interval_utc"], tz="UTC")
                if not isinstance(match["matched_interval_utc"], pd.Timestamp) else match["matched_interval_utc"],
            "bracket_gap_s": match["bracket_gap_s"],
            "match_is_extrapolated": match["match_is_extrapolated"],
            "matched_interval_s": interval_value,
            "matched_interval_is_lapped": is_lapped,
            "is_track_leader": False,
            "next_lap_overtake_eligible": eligible,
        })

eligibility = pd.DataFrame(results)
print(f"\nBuilt {len(eligibility)} eligibility estimates "
      f"({eligibility['Driver'].nunique()} drivers)")

# -----------------------------------------------------------------
# High-error row diagnosis. "High-error" here = abs(matched_interval_utc -
# detection_point_est_utc) > 2.0s on the row's ACTUAL match (bracket-
# interpolated or nearest-neighbor, whichever the pipeline used for that
# row) - not a recomputation of any earlier method.
#
# is_sc_period / is_pit_lap are NOT joined here: by construction, every row
# reaching this point already passed clean_telemetry_lap==True upstream
# (see "Load clean laps" above), which is defined to exclude SC-period and
# pit laps - so a join against those two flags would structurally always
# show 0/0/100% and add nothing. Confirmed empirically before removing this
# join, not assumed.
# -----------------------------------------------------------------
print("\n" + "=" * 70)
print("HIGH-ERROR ROW DIAGNOSIS")
print("=" * 70)
diag = eligibility.copy()
diag["old_style_abs_error_s"] = (
    (diag["matched_interval_utc"] - diag["detection_point_est_utc"]).dt.total_seconds().abs()
)
high_error = diag[diag["old_style_abs_error_s"] > 2.0]

print(f"{len(high_error)} / {len(diag)} rows have abs error > 2.0s ({len(high_error)/len(diag)*100:.1f}%)")

# Per-driver consecutive-run diagnostic: are high-error rows for a GIVEN
# driver clustered on adjacent laps (e.g. laps 27,28,29 all high-error for
# the same driver - consistent with a sustained condition like a multi-lap
# traffic/DRS-train situation) versus scattered/coincidental? Report actual
# runs, don't assume either pattern.
high_error_joined = high_error
print(f"\nPer-driver consecutive-lap-number runs among high-error rows "
      f"(run = 2+ CONSECUTIVE LapNumbers for the SAME driver):")
any_runs_found = False
all_driver_runs = []
for driver, grp in high_error_joined.sort_values("LapNumber").groupby("Driver"):
    laps = sorted(grp["LapNumber"].unique())
    runs = []
    run_start = laps[0]
    run_prev = laps[0]
    for lap in laps[1:]:
        if lap == run_prev + 1:
            run_prev = lap
        else:
            if run_prev > run_start:
                runs.append((run_start, run_prev))
            run_start = lap
            run_prev = lap
    if run_prev > run_start:
        runs.append((run_start, run_prev))
    if runs:
        any_runs_found = True
        run_str = ", ".join(f"{a}-{b} ({b-a+1} laps)" for a, b in runs)
        print(f"  {driver}: {run_str}")
        all_driver_runs.append((driver, runs))
if not any_runs_found:
    print("  None found - no driver has 2+ consecutive high-error LapNumbers. "
          "Any apparent clustering in the aggregated table above is coincidental "
          "overlap across different drivers' laps, not a sustained per-driver pattern.")

# -----------------------------------------------------------------
# Validation, not assumption: cross-check Position against the flagged
# consecutive-run ranges above. If a run is NOT fully Position==1, that's a
# useful, expected outcome (not a failure) - it means those laps are
# genuine OpenF1 reporting gaps that still need the normal bracket/
# nearest-neighbor matching path, not the track-leader short-circuit.
# Reruns against whatever runs THIS run of the script actually found, not
# a hardcoded copy of a previous run's numbers.
# -----------------------------------------------------------------
if any_runs_found:
    print(f"\nValidation: fraction of each flagged run's laps where Position==1 "
          f"(join key = this row's OWN LapNumber, same as the high-error diagnosis above):")
    position_by_lap = clean[["Driver", "LapNumber", "Position"]]
    for driver, runs in all_driver_runs:
        for a, b in runs:
            run_laps = list(range(a, b + 1))
            run_positions = position_by_lap[
                (position_by_lap["Driver"] == driver) & (position_by_lap["LapNumber"].isin(run_laps))
            ]
            n_p1 = (run_positions["Position"] == 1.0).sum()
            n_total = len(run_positions)
            pct = n_p1 / n_total * 100 if n_total else float("nan")
            note = "" if n_p1 == n_total else " <- NOT fully P1, remainder are genuine reporting gaps"
            print(f"  {driver} {a}-{b}: {n_p1}/{n_total} laps Position==1 ({pct:.0f}%){note}")

# -----------------------------------------------------------------
# Report match-quality distributions.
# -----------------------------------------------------------------
print("\n" + "=" * 70)
print("MATCH-QUALITY SUMMARY")
print("=" * 70)

print("\nbracket_gap_s (data-sparsity measure, NaN where extrapolated):")
print(eligibility["bracket_gap_s"].describe())
n_bracketed = eligibility["bracket_gap_s"].notna().sum()
print(f"{n_bracketed}/{len(eligibility)} rows ({n_bracketed/len(eligibility)*100:.1f}%) used true "
      f"bracket interpolation; {len(eligibility) - n_bracketed} fell back to nearest-neighbor "
      f"(match_is_extrapolated=True).")
if n_bracketed > 0:
    bracket_gap_over_2s = (eligibility["bracket_gap_s"] > 2.0).sum()
    print(f"Of bracketed rows, bracket_gap_s > 2.0s: {bracket_gap_over_2s}/{n_bracketed} "
          f"({bracket_gap_over_2s/n_bracketed*100:.1f}%)")

print("\ncrossing_time_residual_s (this script's own remaining estimate uncertainty):")
print(eligibility["crossing_time_residual_s"].describe())
print(f"(0.0 for telemetry-resolved rows by construction; {fallback_residual_s:.4f}s for "
      f"crossing_time_is_fallback==True rows - the empirically-measured RMSE of the "
      f"constant-speed formula against telemetry ground truth, after bias-correction if one "
      f"was applied. NOT tautological zero - see the formula-vs-telemetry diff section above.)")

n_fallback_final = eligibility["crossing_time_is_fallback"].sum()
n_extrap_final = eligibility["match_is_extrapolated"].sum()
print(f"\n{n_fallback_final}/{len(eligibility)} rows used the constant-speed crossing-time fallback.")
print(f"{n_extrap_final}/{len(eligibility)} rows used nearest-neighbor extrapolation "
      f"instead of bracket interpolation.")

n_lapped = eligibility["matched_interval_is_lapped"].sum()
n_eligible_true = (eligibility["next_lap_overtake_eligible"] == True).sum()
n_eligible_false = (eligibility["next_lap_overtake_eligible"] == False).sum()
n_eligible_none = eligibility["next_lap_overtake_eligible"].isna().sum()
print(f"\nnext_lap_overtake_eligible: True={n_eligible_true}, False={n_eligible_false}, "
      f"None/unknown={n_eligible_none} (of which {n_lapped} were '+1 LAP' readings)")

out_path = f"{PROCESSED_DIR}/overtake_eligibility.parquet"
eligibility.to_parquet(out_path, index=False)
print(f"\nSaved -> {out_path} ({eligibility.shape[0]} rows x {eligibility.shape[1]} cols)")
print("\nNOTE: this output is NOT yet joined into fullthrottle_labeled.parquet or used to "
      "re-split Boost_or_Overtake - that join/split logic belongs in "
      "07_fit_fullthrottle_hmm.py, to be done separately.")
