"""Compare step 07's eligibility (FastF1 timing stream) with old 09's (OpenF1 /v1/intervals) on the same laps
(not part of the pipeline; read-only).

Usage:
    python scripts/_compare_eligibility_sources.py

Reference: _rerun/overtake_eligibility_old09.parquet (old 09 re-run on OpenF1, saved 2026-10-16). New: data/processed/
overtake_eligibility.parquet. This is a source comparison, not an equivalence check: the two feeds are the same official
timing data but sampled and stamped differently, so small differences are expected and large or one-sided ones need explaining.
"""
import numpy as np
import pandas as pd

from f1energy.config import DATA_PROCESSED_DIR, PROJECT_ROOT

old = pd.read_parquet(PROJECT_ROOT / "_rerun" / "overtake_eligibility_old09.parquet")
new = pd.read_parquet(DATA_PROCESSED_DIR / "overtake_eligibility.parquet")
print(f"old (OpenF1) {old.shape}, new (FastF1) {new.shape}")

key = ["Driver", "LapNumber"]
j = old.merge(new, on=key, how="outer", suffixes=("_old", "_new"), indicator=True)
print(f"\nLap coverage: {j['_merge'].value_counts().to_dict()} (both = same laps in both)")
j = j[j["_merge"] == "both"].copy()

print("\nCrossing-time source (car data vs. fallback):")
print(pd.crosstab(j["crossing_time_is_fallback_old"], j["crossing_time_is_fallback_new"], rownames=["old fallback"], colnames=["new fallback"]))
print(f"is_track_leader differs on {int((j['is_track_leader_old'] != j['is_track_leader_new']).sum())} rows")

# matched gap, on rows where both have a numeric gap
both_gap = j["matched_interval_s_old"].notna() & j["matched_interval_s_new"].notna()
d = (j.loc[both_gap, "matched_interval_s_new"] - j.loc[both_gap, "matched_interval_s_old"])
print(f"\nMatched gap, rows with a number in both: {int(both_gap.sum())}")
print(d.describe())
print(f"|diff| quantiles: " + ", ".join(f"p{q}={d.abs().quantile(q / 100):.3f}" for q in (50, 90, 95, 99)) + f", max={d.abs().max():.3f}")
print(f"rows with |diff| > 0.5 s: {int((d.abs() > 0.5).sum())}, > 1.0 s: {int((d.abs() > 1.0).sum())}")
print(f"numeric in old only: {int((j['matched_interval_s_old'].notna() & j['matched_interval_s_new'].isna()).sum())}, "
      f"numeric in new only: {int((j['matched_interval_s_old'].isna() & j['matched_interval_s_new'].notna()).sum())}")

# the eligibility flag itself
eo, en = j["next_lap_overtake_eligible_old"], j["next_lap_overtake_eligible_new"]
print("\nnext_lap_overtake_eligible (rows = old, columns = new):")
print(pd.crosstab(eo.astype("object").fillna("None"), en.astype("object").fillna("None")))
known = eo.notna() & en.notna()
agree = (eo[known].astype(bool) == en[known].astype(bool))
print(f"Agreement where both are known: {int(agree.sum())}/{int(known.sum())} ({agree.mean() * 100:.1f}%)")
print(f"True in old {int((eo == True).sum())} vs new {int((en == True).sum())} laps")

# disagreements and how close to the 1 s line they sit (a flip near 1 s is a small timing difference)
flip = j[known & ~agree.reindex(j.index, fill_value=True)]
if len(flip):
    cols = ["Driver", "LapNumber", "matched_interval_s_old", "matched_interval_s_new",
            "bracket_gap_s_old", "bracket_gap_s_new", "next_lap_overtake_eligible_old", "next_lap_overtake_eligible_new"]
    print(f"\n{len(flip)} flipped rows (first 25):")
    print(flip[cols].head(25).to_string(index=False))
    near = (flip[["matched_interval_s_old", "matched_interval_s_new"]].mean(axis=1) - 1.0).abs() < 0.3
    print(f"flips within 0.3 s of the 1 s line: {int(near.sum())}/{len(flip)}")

print("\nBracket quality: median bracket_gap_s old "
      f"{j['bracket_gap_s_old'].median():.2f} s vs new {j['bracket_gap_s_new'].median():.2f} s; "
      f"extrapolated old {int(j['match_is_extrapolated_old'].sum())} vs new {int(j['match_is_extrapolated_new'].sum())}")
