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
