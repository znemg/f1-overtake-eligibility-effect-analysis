"""Overtake-eligibility helpers: parse the FastF1 interval text, find when each lap crosses the detection point, and
match that moment against the sparse gap-to-car-ahead stream. Moved from old scripts/09_fetch_overtake_eligibility.py
(matching logic only; all downloading is in step 01) and converted from OpenF1 UTC timestamps to FastF1 session-clock
seconds. Pure functions on in-memory data, no network.

All times here are seconds on the FastF1 session clock (the clock of car data `SessionTime`, the interval stream's
`SessionTime` and the laps table's `LapStartTime`), so nothing needs a timezone.
"""
import numpy as np
import pandas as pd


def parse_interval(raw):
    """Parse one raw `IntervalToPositionAhead` text value. Returns (gap_s, kind), gap_s NaN unless kind == "gap".

    kind:
      "gap"     "+0.523" -> a gap to the car ahead in seconds
      "leader"  "LAP 12" -> race leader, no car ahead
      "lapped"  "1L", "2L", ... -> lapped by the car ahead, the real gap is not given
      "missing" NA or unparseable
    """
    if raw is None or pd.isna(raw):
        return np.nan, "missing"
    text = str(raw).strip()
    if text.upper().startswith("LAP"):
        return np.nan, "leader"
    if text.upper().endswith("L") and text[:-1].isdigit():
        return np.nan, "lapped"
    try:
        return float(text), "gap"
    except ValueError:
        return np.nan, "missing"


def telemetry_crossing_times(car_data, detection_point_m):
    """Session time (s) at which each lap's car data crosses `detection_point_m` (linear interpolation of
    SessionTime against Distance). Returns {(Driver, LapNumber): seconds}. Laps whose recorded Distance range does not
    contain the point are left out (no extrapolation); the caller falls back to the constant-speed formula for them."""
    crossing = {}
    for (driver, lap_number), lap in car_data.groupby(["Driver", "LapNumber"], sort=False):
        distance = lap["Distance"].to_numpy()
        if detection_point_m < distance.min() or detection_point_m > distance.max():
            continue
        session_s = lap["SessionTime"].dt.total_seconds().to_numpy()
        crossing[(driver, int(lap_number))] = float(np.interp(detection_point_m, distance, session_s))
    return crossing


def fallback_correction(diff_s, min_abs_s, min_std_ratio):
    """Bias-correct the constant-speed fallback from its measured error against telemetry.

    `diff_s` = formula crossing time minus telemetry crossing time on laps where both exist. The mean is subtracted
    only if it is meaningfully nonzero relative to its spread (|mean| > min_abs_s and > min_std_ratio x std; with zero
    spread, |mean| > min_abs_s alone). Returns (correction_s, residual_rmse_s), the RMSE being the spread left after
    correcting; it is the `crossing_time_residual_s` of every fallback row."""
    mean = diff_s.mean()
    std = diff_s.std() if len(diff_s) > 1 else 0.0
    if pd.isna(std):
        std = 0.0
    apply = abs(mean) > min_abs_s and abs(mean) > std * min_std_ratio if std > 0 else abs(mean) > min_abs_s
    correction = float(mean) if apply else 0.0
    residual = diff_s - correction
    return correction, float(np.sqrt((residual ** 2).mean()))


def find_bracket_match(times_s, parsed, target_s, max_gap_s):
    """Gap to the car ahead at `target_s` for one driver from their interval stream.

    `times_s` sorted ascending (seconds); `parsed` the matching list of (gap_s, kind) from parse_interval.
    Linearly interpolates the gap between the record before and the record after `target_s` when both exist, are
    both kind "gap", and are at most `max_gap_s` apart. Otherwise falls back to the nearest record
    (match_is_extrapolated=True), whatever its kind. Returns a dict, or None if the driver has no records.
    """
    idx = int(np.searchsorted(times_s, target_s))
    has_before, has_after = idx > 0, idx < len(times_s)
    if not has_before and not has_after:
        return None

    def nearest():
        candidates = [i for i in (idx - 1 if has_before else None, idx if has_after else None) if i is not None]
        best = min(candidates, key=lambda i: abs(times_s[i] - target_s))
        gap_s, kind = parsed[best]
        return {"matched_interval_s": gap_s, "matched_interval_kind": kind,
                "matched_interval_session_s": float(times_s[best]),
                "bracket_gap_s": np.nan, "match_is_extrapolated": True}

    if not (has_before and has_after):
        return nearest()
    (before_gap, before_kind), (after_gap, after_kind) = parsed[idx - 1], parsed[idx]
    bracket_gap_s = float(times_s[idx] - times_s[idx - 1])
    if before_kind != "gap" or after_kind != "gap" or bracket_gap_s > max_gap_s:
        return nearest()
    value = float(np.interp(target_s - times_s[idx - 1], [0.0, bracket_gap_s], [before_gap, after_gap]))
    return {"matched_interval_s": value, "matched_interval_kind": "gap",
            "matched_interval_session_s": float(times_s[idx - 1]),
            "bracket_gap_s": bracket_gap_s, "match_is_extrapolated": False}


def attach_positions(clean, positions):
    """Add the FastF1 running position to the clean-lap table, by (Driver, LapNumber).

    `positions` has Driver, LapNumber, Position (1 = leader). The column is stored as `Position_ff1` and also
    replaces `Position`. Returns (table, rows compared, rows where master's own Position disagrees); a disagreement
    count above 0 means one of the two sources is wrong and should be looked at before trusting either.
    """
    positions = positions.copy()
    positions["LapNumber"] = positions["LapNumber"].astype("int64")
    positions = positions.rename(columns={"Position": "Position_ff1"})
    clean = clean.merge(positions, on=["Driver", "LapNumber"], how="left")
    comparable = clean[["Position", "Position_ff1"]].dropna()
    n_mismatch = int((comparable["Position"] != comparable["Position_ff1"]).sum())
    clean["Position"] = clean["Position_ff1"]
    return clean, len(comparable), n_mismatch


def add_crossing_times(clean, car_data, detection_point_m, track_length_m, min_abs_s, min_std_ratio):
    """Add the session time (s) at which each lap crosses the detection point.

    Uses the car-data crossing time where the lap's Distance range contains the point; otherwise the constant-speed
    formula (LapStartSession_s + LapTime_in_seconds x detection_point_m / track_length_m), bias-corrected with
    fallback_correction. Needs the columns LapStartSession_s (s) and LapTime_in_seconds (s).

    Adds: telemetry_crossing_s, crossing_time_is_fallback, formula_crossing_s, detection_point_est_session_s and
    crossing_time_residual_s (0.0 for car-data rows, the formula's post-correction RMSE for fallback rows).
    Returns (table, info) with info = {"diff_s": formula minus car-data time on laps with both, "correction_s",
    "residual_s", "n_car_data", "n_fallback"}. Raises if no lap resolved from car data.
    """
    clean = clean.copy()
    telemetry_lookup = telemetry_crossing_times(car_data, detection_point_m)
    clean["telemetry_crossing_s"] = [telemetry_lookup.get((d, int(n)), np.nan)
                                     for d, n in zip(clean["Driver"], clean["LapNumber"])]
    clean["crossing_time_is_fallback"] = clean["telemetry_crossing_s"].isna()
    # constant-speed formula, computed for every lap so it can be checked against car data wherever both exist
    clean["formula_crossing_s"] = clean["LapStartSession_s"] + clean["LapTime_in_seconds"] * (detection_point_m / track_length_m)

    has_both = ~clean["crossing_time_is_fallback"]
    if has_both.sum() == 0:
        raise ValueError("No lap resolved from car data: check the car-data table before going on.")
    diff_s = clean.loc[has_both, "formula_crossing_s"] - clean.loc[has_both, "telemetry_crossing_s"]
    correction_s, residual_s = fallback_correction(diff_s, min_abs_s, min_std_ratio)

    clean["detection_point_est_session_s"] = clean["telemetry_crossing_s"].where(
        has_both, clean["formula_crossing_s"] - correction_s)
    clean["crossing_time_residual_s"] = np.where(clean["crossing_time_is_fallback"], residual_s, 0.0)
    info = {"diff_s": diff_s, "correction_s": correction_s, "residual_s": residual_s,
            "n_car_data": int(has_both.sum()), "n_fallback": int(clean["crossing_time_is_fallback"].sum())}
    return clean, info


def build_eligibility_table(clean, intervals, eligible_gap_s, max_bracket_gap_s):
    """One row per clean lap: the gap to the car ahead at the detection point and whether it earns Overtake next lap.

    `clean` needs Driver, DriverNumber (int), LapNumber, Position, detection_point_est_session_s,
    crossing_time_is_fallback and crossing_time_residual_s (see add_crossing_times and attach_positions).
    `intervals` is the FastF1 interval stream with SessionTime (timedelta), DriverNumber (int) and
    IntervalToPositionAhead (raw text).

    Race leaders (Position == 1) are not matched: not eligible, no gap. Everywhere else the gap is interpolated
    between the two stream records around the crossing time (find_bracket_match). Eligible when gap < eligible_gap_s (s);
    a "LAP n" leader marker on a non-leader lap counts as no car ahead (not eligible); a lapped or missing reading
    gives None (unknown). Returns (table, number of non-leader laps that matched a leader marker).
    """
    intervals = intervals.sort_values("SessionTime")
    rows = []
    for driver_number, stream in intervals.groupby("DriverNumber"):
        laps = clean[clean["DriverNumber"] == driver_number]
        if laps.empty:
            continue
        times_s = stream["SessionTime"].dt.total_seconds().to_numpy()
        parsed = [parse_interval(v) for v in stream["IntervalToPositionAhead"]]
        for lap in laps.itertuples(index=False):
            base = {
                "Driver": lap.Driver, "DriverNumber": driver_number, "LapNumber": lap.LapNumber,
                "next_lap_number": lap.LapNumber + 1,
                "detection_point_est_session_s": lap.detection_point_est_session_s,
                "crossing_time_is_fallback": lap.crossing_time_is_fallback,
                "crossing_time_residual_s": lap.crossing_time_residual_s,
            }
            # the race leader has no car ahead: skip matching (Position confirmed == 1, never inferred from NaN)
            if pd.notna(lap.Position) and lap.Position == 1.0:
                rows.append({**base, "matched_interval_session_s": np.nan, "bracket_gap_s": np.nan,
                             "match_is_extrapolated": False, "matched_interval_s": np.nan,
                             "matched_interval_is_lapped": False, "is_track_leader": True,
                             "next_lap_overtake_eligible": False})
                continue
            match = find_bracket_match(times_s, parsed, lap.detection_point_est_session_s, max_bracket_gap_s)
            if match is None:
                continue
            kind = match["matched_interval_kind"]
            if kind == "gap":
                eligible = bool(match["matched_interval_s"] < eligible_gap_s)
            elif kind == "leader":
                eligible = False     # "LAP n" while Position != 1: no car ahead at that moment
            else:
                eligible = None      # lapped ("1L") or no reading: gap to the car ahead unknown
            rows.append({**base,
                         "matched_interval_session_s": match["matched_interval_session_s"],
                         "bracket_gap_s": match["bracket_gap_s"],
                         "match_is_extrapolated": match["match_is_extrapolated"],
                         "matched_interval_s": match["matched_interval_s"],
                         "matched_interval_is_lapped": kind == "lapped",
                         "is_track_leader": False,
                         "next_lap_overtake_eligible": eligible,
                         "_kind": kind})

    result = pd.DataFrame(rows)
    n_leader_marker = int((result.get("_kind") == "leader").sum())
    return result.drop(columns="_kind"), n_leader_marker
