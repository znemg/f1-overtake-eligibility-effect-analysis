"""Telemetry features: per-lap resampling onto a fixed distance grid (step 03) and the observed covariates (step 04).

Resampling. TracingInsights telemetry is sampled at irregular time steps.
Every lap is put on the same distance grid (0, step, 2*step, ... < lap's
max distance) so laps and drivers can be compared point by point:
- continuous channels (speed, throttle, rpm, acc_x, acc_y) are linearly interpolated;
- discrete channels (gear, brake, drs) take the last sample at or before
  the grid point, so no fractional gear or brake value is invented.

Covariates. Everything here is observed or already known, not inferred:
pedal_regime from brake/throttle, power zone from distance (track.py),
tyre compound/age from the laps table. The HMMs take these as given and
spend hidden states only where the data is genuinely ambiguous.
"""
import json

import numpy as np
import pandas as pd

CONTINUOUS_CHANNELS = ["speed", "throttle", "rpm", "acc_x", "acc_y"]
DISCRETE_CHANNELS = ["gear", "brake", "drs"]
GRID_COLUMN_ORDER = ["distance", "speed", "throttle", "rpm", "gear", "brake", "drs", "acc_x", "acc_y"]

MIN_RAW_SAMPLES = 10
MIN_GRID_POINTS = 5


def load_lap_telemetry(telemetry_dir, driver, lap_number):
    """Return the 'tel' dict of {telemetry_dir}/{driver}/{lap_number}_tel.json, or None if the file does not exist."""
    path = telemetry_dir / driver / f"{lap_number}_tel.json"
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)["tel"]


def resample_lap(tel, grid_step_m):
    """Resample one lap's telemetry onto a grid_step_m (m) distance grid; return (DataFrame, None) or (None, skip reason).

    Output columns: distance (m), speed (km/h), throttle (%), rpm, gear,
    brake (0/1), drs, acc_x, acc_y (TracingInsights units). A lap without a
    drs channel gets drs = 0.
    """
    distance = np.array(tel["distance"], dtype=float)
    if len(distance) < MIN_RAW_SAMPLES or not np.all(np.diff(distance) >= 0):
        return None, "distance not monotonic or too few points"

    grid = np.arange(0, distance.max(), grid_step_m)
    if len(grid) < MIN_GRID_POINTS:
        return None, "lap too short for grid"

    out = {"distance": grid}
    for ch in CONTINUOUS_CHANNELS:
        out[ch] = np.interp(grid, distance, np.array(tel[ch], dtype=float))

    idx = np.clip(np.searchsorted(distance, grid, side="right") - 1, 0, len(distance) - 1)
    for ch in DISCRETE_CHANNELS:
        if ch == "drs" and tel.get("drs") is None:
            raw = np.zeros_like(distance)
        else:
            raw = np.array(tel[ch], dtype=float)
        out[ch] = raw[idx]

    return pd.DataFrame({col: out[col] for col in GRID_COLUMN_ORDER}), None


def add_grid_features(lap_df, acc_x_smooth_window):
    """Add per-grid-step first differences (speed_delta km/h, rpm_delta, gear_delta; 0 at the first point) and acc_x_smooth (centered rolling mean over acc_x_smooth_window points)."""
    lap_df["speed_delta"] = lap_df["speed"].diff().fillna(0)
    lap_df["rpm_delta"] = lap_df["rpm"].diff().fillna(0)
    lap_df["gear_delta"] = lap_df["gear"].diff().fillna(0)
    lap_df["acc_x_smooth"] = lap_df["acc_x"].rolling(acc_x_smooth_window, center=True, min_periods=1).mean()
    return lap_df


def rule_state(brake, throttle, full_throttle_pct):
    """Rule-based baseline label per sample: 'braking' (brake == 1) > 'full_throttle' (throttle >= full_throttle_pct, %) > 'partial_throttle_no_brake'."""
    return np.select([brake == 1, throttle >= full_throttle_pct],
                     ["braking", "full_throttle"], default="partial_throttle_no_brake")


def resample_laps(laps, telemetry_dir, grid_step_m, acc_x_smooth_window, rule_full_throttle_pct):
    """Resample every lap in laps (rows with Driver, LapNumber, Team) and add features; return (table sorted by Driver, LapNumber, distance; [(driver, lap, skip reason)])."""
    frames, skipped = [], []
    for _, row in laps.iterrows():
        driver, lap_number = row["Driver"], int(row["LapNumber"])
        tel = load_lap_telemetry(telemetry_dir, driver, lap_number)
        if tel is None:
            skipped.append((driver, lap_number, "file not found"))
            continue
        grid_df, reason = resample_lap(tel, grid_step_m)
        if grid_df is None:
            skipped.append((driver, lap_number, reason))
            continue

        grid_df.insert(0, "Team", row["Team"])
        grid_df.insert(0, "LapNumber", lap_number)
        grid_df.insert(0, "Driver", driver)
        add_grid_features(grid_df, acc_x_smooth_window)
        grid_df["rule_state"] = rule_state(grid_df["brake"], grid_df["throttle"], rule_full_throttle_pct)
        frames.append(grid_df)

    full = pd.concat(frames, ignore_index=True)
    full = full.sort_values(["Driver", "LapNumber", "distance"]).reset_index(drop=True)
    return full, skipped


PEDAL_REGIMES = ["braking", "full_throttle", "partial_throttle", "coasting"]
TYRE_COLUMNS = ["Compound", "TyreLife", "FreshTyre"]


def pedal_regime(brake, throttle, full_throttle_pct):
    """Pedal regime per sample, first match wins: 'braking' (brake == 1, whatever the throttle) > 'full_throttle' (throttle >= full_throttle_pct, %) > 'partial_throttle' (throttle > 0) > 'coasting'.

    brake wins over throttle so a throttle blip while trail-braking still
    counts as braking.
    """
    return np.select([brake == 1, throttle >= full_throttle_pct, throttle > 0],
                     PEDAL_REGIMES[:3], default=PEDAL_REGIMES[3])


def join_tyre_covariates(telemetry, master):
    """Left-join Compound, TyreLife (laps) and FreshTyre from the laps table onto telemetry by (Driver, LapNumber); raise if the row count changes.

    LapNumber is float64 in master_laps_metadata.csv and int64 in the
    parquet. Both sides are cast to int64 first: pandas does not raise on a
    float/int key mismatch, it can silently return an all-NaN join.
    """
    telemetry = telemetry.copy()
    telemetry["LapNumber"] = telemetry["LapNumber"].astype("int64")
    tyres = master[["Driver", "LapNumber"] + TYRE_COLUMNS].copy()
    tyres["LapNumber"] = tyres["LapNumber"].astype("int64")
    tyres = tyres.drop_duplicates(subset=["Driver", "LapNumber"])

    joined = telemetry.merge(tyres, on=["Driver", "LapNumber"], how="left")
    if len(joined) != len(telemetry):
        raise ValueError("Row count changed after tyre join: duplicate (Driver, LapNumber) in the laps table")
    return joined
