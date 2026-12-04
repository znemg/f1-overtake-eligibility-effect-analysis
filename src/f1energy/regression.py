"""Tables and fits for the v1 regression (notebooks/06_v1_regression.ipynb): does being eligible for Overtake Mode
(gap to the car ahead < 1 s at the detection point on the previous lap) change straight-line speed?

The notebook keeps the pre-specified choices (bandwidth, windows, outcomes) and calls these functions. Robustness
helpers that refit the model (bandwidth sweep, placebo cuts, drop-one-driver) are in f1energy.regression_checks.

Units: speed in km/h, distance in m, gap and margin in s. margin = matched gap - 1 s, so margin < 0 means eligible.
"""
import numpy as np
import pandas as pd

from f1energy import checks
from f1energy import regression_checks as rc
from f1energy.config import GRID_STEP_M

# The two long straights the pre-specified model uses, and the distance (m) where speed is read for the secondary outcome.
MODELLED_STRAIGHTS = ("back_straight", "top_straight")
FIXED_M = {"back_straight": 2900.0, "top_straight": 4650.0}
STATUS = {1: "eligible", 0: "not eligible"}


def build_outcome_table(master, elig):
    """One row per outcome lap: the lap's tyres and SpeedST joined to the eligibility earned on the PREVIOUS lap.

    Eligibility earned on lap N applies to lap N+1, so the eligibility row is joined on (Driver, next_lap_number).
    Keeps clean_telemetry_lap laps that have an eligibility row, drops track leaders (no car ahead, no margin) and laps
    without a numeric gap. Adds margin (s, gap - 1) and eligible (0/1); Compound becomes categorical.
    Returns (table, counts) where counts holds the row count after each step, for printing.
    """
    clean = master[master["clean_telemetry_lap"] == True]  # == True also excludes NaN
    counts = {"clean laps": len(clean)}

    elig_cols = ["Driver", "matched_interval_s", "next_lap_overtake_eligible",
                 "is_track_leader", "match_is_extrapolated", "crossing_time_is_fallback"]
    e = elig.assign(LapNumber=elig["next_lap_number"])[["LapNumber"] + elig_cols]

    laps = clean[["Driver", "LapNumber", "Stint", "Compound", "TyreLife", "SpeedST"]].merge(
        e, on=["Driver", "LapNumber"], how="inner", validate="one_to_one")
    counts["clean laps whose previous lap has an eligibility row"] = len(laps)

    assert laps["LapNumber"].min() >= 2
    laps = laps[~laps["is_track_leader"]]
    counts["after dropping track leaders"] = len(laps)
    laps = laps[laps["matched_interval_s"].notna()].copy()
    counts["with a numeric gap"] = len(laps)

    laps["margin"] = laps["matched_interval_s"] - 1.0          # < 0: eligible
    laps["eligible"] = laps["next_lap_overtake_eligible"].astype(int)
    laps["Compound"] = pd.Categorical(laps["Compound"])
    assert laps[["TyreLife", "Compound", "margin"]].notna().all().all()
    checks.check_no_duplicates(laps, keys=("Driver", "LapNumber"))
    return laps, counts


def straight_zones(profile, names=None):
    """{zone name: (start_m, end_m)} for the given zones, or for every zone with straight_mode when names is None."""
    return {z[4]: (z[0], z[1]) for z in profile.power_zones
            if (z[4] in names if names is not None else z[3])}


def straight_outcomes(tele, laps, zones, fixed_m=FIXED_M, grid_step_m=GRID_STEP_M):
    """Lap x straight table of speed outcomes, joined to the outcome-lap table `laps`: two rows per lap for two zones.

    `tele` has Driver, LapNumber, distance, speed, brake on the 5 m grid. For each lap and zone:
    vmax (highest speed in the zone) with vmax_dist_m and vmax_at_edge (peak within 10 m of the zone edge);
    speed_fixed (speed at fixed_m[zone]); first_brake_m (first braking point more than 300 m into the zone) and
    braked_before_fixed (the car was already braking at the fixed distance, which makes speed_fixed a braking speed).
    Raises if any lap has a truncated zone (under 95% of its grid points).
    """
    t = tele.merge(laps[["Driver", "LapNumber"]], on=["Driver", "LapNumber"])
    pieces = []
    for name, (lo, hi) in zones.items():
        w = t[(t["distance"] >= lo) & (t["distance"] <= hi)]

        # completeness: every lap should have (almost) all grid points of the window
        n_pts = w.groupby(["Driver", "LapNumber"]).size()
        expected = (hi - lo) / grid_step_m
        assert (n_pts >= 0.95 * expected).all(), f"{name}: truncated window\n{n_pts[n_pts < 0.95 * expected]}"

        # primary: Vmax in the zone, and where it happens
        imax = w.groupby(["Driver", "LapNumber"])["speed"].idxmax()
        out = (w.loc[imax, ["Driver", "LapNumber", "speed", "distance"]]
                 .rename(columns={"speed": "vmax", "distance": "vmax_dist_m"})
                 .set_index(["Driver", "LapNumber"]))
        out["vmax_at_edge"] = (out["vmax_dist_m"] - lo < 10) | (hi - out["vmax_dist_m"] <= 10)

        # secondary: speed at the fixed distance (both distances are grid points)
        out["speed_fixed"] = t[np.isclose(t["distance"], fixed_m[name])].set_index(["Driver", "LapNumber"])["speed"]

        # braking check; the first 300 m are skipped so corner-exit braking is not counted
        braking = w[(w["brake"] == 1) & (w["distance"] > lo + 300)]
        out["first_brake_m"] = braking.groupby(["Driver", "LapNumber"])["distance"].min()
        out["braked_before_fixed"] = out["first_brake_m"] <= fixed_m[name]

        out["straight"] = name
        pieces.append(out.reset_index())

    long = pd.concat(pieces, ignore_index=True).merge(
        laps, on=["Driver", "LapNumber"], how="left", validate="many_to_one")
    checks.check_no_duplicates(long)
    return long


def straight_vmax(tele, laps, zones):
    """Vmax per lap and zone for any set of zones (Vmax only, no braking columns), with eligible, margin and status.

    Same Vmax definition as straight_outcomes. Used for the descriptive tables across all three straights.
    """
    frames = []
    for name, (lo, hi) in zones.items():
        w = tele[(tele["distance"] >= lo) & (tele["distance"] <= hi)]
        v = w.groupby(["Driver", "LapNumber"], as_index=False)["speed"].max().rename(columns={"speed": "vmax"})
        v = v.merge(laps[["Driver", "LapNumber", "eligible", "margin"]], on=["Driver", "LapNumber"],
                    validate="one_to_one")
        frames.append(v.assign(straight=name))
    out = pd.concat(frames, ignore_index=True)
    out["status"] = out["eligible"].map(STATUS)
    return out


def run_fits(long, outcome, straights, windows):
    """One mixed-model fit (driver random intercept) per straight x window for `outcome`.

    `windows` is {label: (lo, hi)} on margin. Returns (table rounded to 3 decimals, fits keyed by (straight, window)).
    """
    rows, fits = [], {}
    for name in straights:
        d = long[long["straight"] == name]
        for label, (lo, hi) in windows.items():
            row, res = rc.mixed_jump(d, outcome, lo=lo, hi=hi, label=f"{outcome} {name} {label}")
            row.insert(0, "window", label)
            row.insert(0, "straight", name)
            rows.append(row)
            fits[(name, label)] = res
    return pd.concat(rows, ignore_index=True).round(3), fits


def fit_vmax_all_straights(straight_vmax_table, laps, straights, windows):
    """The Vmax model on every straight in `straights` (including ones outside the pre-specification), same windows.

    Joins Compound and TyreLife onto `straight_vmax_table` (output of straight_vmax) and fits per straight x window.
    Returns (long table with the controls, results table).
    """
    table = straight_vmax_table[["Driver", "LapNumber", "straight", "vmax"]].merge(
        laps[["Driver", "LapNumber", "eligible", "margin", "Compound", "TyreLife"]],
        on=["Driver", "LapNumber"], how="left", validate="many_to_one")
    rows = []
    for name in straights:
        d = table[table["straight"] == name]
        for label, (lo, hi) in windows.items():
            row, _ = rc.mixed_jump(d, "vmax", lo=lo, hi=hi, label=f"vmax {name} {label}")
            rows.append(row.assign(straight=name, window=label))
    return table, pd.concat(rows, ignore_index=True)


def locate_speed_trap(tele, master):
    """Distance (m) where telemetry speed best matches the official speed-trap value SpeedST, over all clean laps.

    For every grid distance seen on more than 90% of the laps, the mean absolute difference between telemetry speed there
    and SpeedST; the trap is where it is smallest. Uses no eligibility information.
    Returns (trap distance, per-distance table with median / mean / count of |difference|, number of laps used).
    """
    clean = master[master["clean_telemetry_lap"] == True]  # == True also excludes NaN
    st = clean[["Driver", "LapNumber", "SpeedST"]].dropna()
    cmp_st = tele.merge(st, on=["Driver", "LapNumber"])
    cmp_st["abs_err"] = (cmp_st["speed"] - cmp_st["SpeedST"]).abs()
    err = cmp_st.groupby("distance")["abs_err"].agg(["median", "mean", "count"])
    err = err[err["count"] > 0.9 * len(st)]
    return float(err["mean"].idxmin()), err, len(st)


def fit_speedst(laps, windows):
    """The same model with SpeedST (km/h, one value per lap) as the outcome; one row per window (top straight)."""
    d_st = laps.dropna(subset=["SpeedST"])          # one row per lap
    rows = []
    for label, (lo, hi) in windows.items():
        row, _ = rc.mixed_jump(d_st, "SpeedST", lo=lo, hi=hi, label=f"SpeedST {label}")
        rows.append(row.assign(outcome="SpeedST", straight="top_straight", window=label))
    return d_st, rows
