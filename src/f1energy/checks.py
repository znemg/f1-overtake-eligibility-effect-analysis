"""Sanity checks for the v1 regression tables. Each check raises (ValueError / AssertionError) on failure and returns a
small summary on success, so a notebook cell can print it. None of these fix anything; they only stop you from going on
with a table that is wrong in a way that would not throw an error by itself.

Written for: master_laps_metadata.csv (step 02), overtake_eligibility.parquet (step 07), and the lap x straight
table you build for the regression (columns Driver, LapNumber, straight, ...).

The sector-time unit guard is not here: it lives in f1energy.cleaning (check_sector_sum, laptime_cross_check).
"""
import pandas as pd

from f1energy.config import OVERTAKE_ELIGIBLE_GAP_S

# Flags in master_laps_metadata.csv where True means the lap is BAD (excluded from the clean set).
BAD_IF_TRUE = ["is_pit_lap", "is_sc_period", "is_incident_lap"]
# Flags where True means the lap is OK.
GOOD_IF_TRUE = ["is_green", "is_accurate"]


def check_filter_polarity(master):
    """Check the clean-lap flags have the polarity this project assumes (True = bad for BAD_IF_TRUE, True = ok for
    GOOD_IF_TRUE) and that clean_telemetry_lap is consistent with them.

    Three independent tests, because an inverted flag can pass any single one:
      1. no clean_telemetry_lap row has a BAD_IF_TRUE flag set or a GOOD_IF_TRUE flag unset;
      2. every row with a BAD_IF_TRUE flag set is not clean (the reverse direction);
      3. the flags are plausible in size: a BAD flag is True on a minority of laps, a GOOD flag on a majority.
    Returns a DataFrame of flag, number of True, share of True.
    """
    clean = master["clean_telemetry_lap"] == True
    problems = []
    for col in BAD_IF_TRUE:
        n_clean_but_bad = int((clean & (master[col] == True)).sum())
        if n_clean_but_bad:
            problems.append(f"{n_clean_but_bad} clean laps have {col}=True")
    for col in GOOD_IF_TRUE:
        n_clean_but_bad = int((clean & (master[col] != True)).sum())
        if n_clean_but_bad:
            problems.append(f"{n_clean_but_bad} clean laps have {col}!=True")
    flagged_bad = pd.concat([master[c] == True for c in BAD_IF_TRUE], axis=1).any(axis=1)
    if int((clean & flagged_bad).sum()):
        problems.append("some rows are clean and flagged bad at the same time")

    summary = pd.DataFrame({
        "n_true": [int((master[c] == True).sum()) for c in BAD_IF_TRUE + GOOD_IF_TRUE],
    }, index=BAD_IF_TRUE + GOOD_IF_TRUE)
    summary["share_true"] = summary["n_true"] / len(master)
    for col in BAD_IF_TRUE:
        if summary.loc[col, "share_true"] > 0.5:
            problems.append(f"{col} is True on {summary.loc[col, 'share_true']:.0%} of laps: polarity looks inverted")
    for col in GOOD_IF_TRUE:
        if summary.loc[col, "share_true"] < 0.5:
            problems.append(f"{col} is True on only {summary.loc[col, 'share_true']:.0%} of laps: polarity looks inverted")
    if problems:
        raise AssertionError("Filter polarity check FAILED:\n  " + "\n  ".join(problems))
    return summary


def check_no_duplicates(df, keys=("Driver", "LapNumber", "straight")):
    """Raise if any `keys` combination appears more than once (e.g. a join fan-out). Returns the row count."""
    dup = df.duplicated(subset=list(keys), keep=False)
    if dup.any():
        raise AssertionError(
            f"{int(dup.sum())} rows share a duplicate {list(keys)} key, e.g.:\n"
            f"{df.loc[dup, list(keys)].sort_values(list(keys)).head(10)}"
        )
    return len(df)


def check_eligibility_alignment(elig):
    """Check the eligibility table is keyed the way the join assumes: one row per (Driver, LapNumber) and
    next_lap_number == LapNumber + 1. Eligibility earned on lap N applies to lap N+1, so join the regression table on
    (Driver, LapNumber) == (Driver, next_lap_number), never on LapNumber. Returns the row count."""
    check_no_duplicates(elig, keys=("Driver", "LapNumber"))
    wrong = elig["next_lap_number"] != elig["LapNumber"] + 1
    if wrong.any():
        raise AssertionError(f"{int(wrong.sum())} eligibility rows have next_lap_number != LapNumber + 1")
    return len(elig)


def eligibility_side_counts(df, gap_col="matched_interval_s", eligible_col="next_lap_overtake_eligible",
                            leader_col="is_track_leader", windows_s=(0.3, 0.5, 1.0),
                            threshold_s=OVERTAKE_ELIGIBLE_GAP_S):
    """Counts per eligibility side, overall and within |gap - threshold| < window, plus a consistency check.

    Consistency: where the gap is known, eligible must equal (gap < threshold_s). Track-leader rows (no car ahead,
    gap NaN) and rows with an unknown flag are reported as dropped, never counted as a side.
    Returns a DataFrame indexed by sample (all usable rows, then each window) with columns eligible / not_eligible.
    """
    n_leader = int(df[leader_col].sum()) if leader_col in df else 0
    usable = df[df[gap_col].notna() & df[eligible_col].notna()]
    n_dropped = len(df) - len(usable)
    inconsistent = usable[usable[eligible_col].astype(bool) != (usable[gap_col] < threshold_s)]
    if len(inconsistent):
        raise AssertionError(
            f"{len(inconsistent)} rows where {eligible_col} != ({gap_col} < {threshold_s}):\n"
            f"{inconsistent[[gap_col, eligible_col]].head(10)}"
        )
    rows = {"all usable rows": usable}
    for w in windows_s:
        rows[f"|margin| < {w} s"] = usable[(usable[gap_col] - threshold_s).abs() < w]
    out = pd.DataFrame({name: {"eligible": int(sub[eligible_col].astype(bool).sum()),
                               "not_eligible": int((~sub[eligible_col].astype(bool)).sum())}
                        for name, sub in rows.items()}).T
    print(f"dropped from the sample: {n_dropped} rows ({n_leader} track leaders, {n_dropped - n_leader} other: "
          f"NaN gap or unknown flag)")
    return out
