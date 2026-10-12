"""
Ad-hoc diagnostic. Whole-lap distribution of Boost_or_Overtake usage: for
each 100m distance bin across the full lap, what fraction of ELIGIBLE
samples (full_throttle & straight_mode==True - the only population
07_fit_fullthrottle_hmm.py ever assigns Boost_or_Overtake to) are actually
labeled Boost_or_Overtake.

Denominator is eligible samples, not all samples, on purpose: bins in
non-straight zones (sector1_esses, twisty_complex, t17_18_19_complex) have
zero eligible samples by construction (Boost_or_Overtake can't occur there),
so using "all samples" as the denominator would just silently show 0%
there for a structural reason unrelated to actual usage - using the
eligible-only denominator makes those bins correctly show up as NaN/empty
instead of a misleading true zero.

Note: this is still the COMBINED Boost_or_Overtake label - Boost and
Overtake Mode are not yet split (blocked on joining
09_fetch_overtake_eligibility.py's per-lap eligibility flag into 07, not
yet done - see CLAUDE.md Branch 1a v2 / Branch 4). This chart shows
combined Boost+Overtake usage, not Overtake alone.
"""

import matplotlib.pyplot as plt
import pandas as pd

from f1energy.track import load_miami_2026_profile

from f1energy.config import PROJECT_ROOT
PROJECT_DIR = str(PROJECT_ROOT)
labeled = pd.read_parquet(f"{PROJECT_DIR}/data/processed/fullthrottle_labeled.parquet")

profile = load_miami_2026_profile()
BIN_WIDTH_M = 100
TRACK_LENGTH_M = profile.track_length_m

# Eligible population: only full_throttle & straight_mode==True samples can
# ever be assigned Boost_or_Overtake by 07's design - everything else
# (including full_throttle & straight_mode==False, deterministically
# Deploy-normal) is structurally excluded, not just empirically rare.
eligible = labeled[
    (labeled["pedal_regime"] == "full_throttle") & (labeled["straight_mode"] == True)
].copy()

bins = list(range(0, int(TRACK_LENGTH_M), BIN_WIDTH_M)) + [int(TRACK_LENGTH_M)]
eligible["distance_bin"] = pd.cut(eligible["distance"], bins=bins, right=False, include_lowest=True)

counts = (
    eligible.groupby(["distance_bin", "behavior_label"], observed=True)
    .size()
    .unstack(fill_value=0)
)
pct_boost = (counts.get("Boost_or_Overtake", 0) / counts.sum(axis=1)) * 100
n_eligible = counts.sum(axis=1)

bin_centers = [interval.left + BIN_WIDTH_M / 2 for interval in pct_boost.index]

fig, axes = plt.subplots(2, 1, figsize=(16, 8), sharex=True, height_ratios=[3, 1])

ax = axes[0]
ax.bar(bin_centers, pct_boost.values, width=BIN_WIDTH_M * 0.9, color="tab:red")
for start, end, max_kw, straight_mode, zone_name, desc in profile.power_zones:
    if straight_mode:
        ax.axvspan(start, end, color="tab:green", alpha=0.08)
ax.set_ylabel("% of eligible samples labeled Boost_or_Overtake")
ax.set_title(
    "Boost_or_Overtake usage by lap position "
    "(green bands = straight_mode zones, the only zones where this label can occur)"
)

ax2 = axes[1]
ax2.bar(bin_centers, n_eligible.values, width=BIN_WIDTH_M * 0.9, color="gray")
ax2.set_ylabel("n eligible samples\nin bin")
ax2.set_xlabel("distance (m) along the lap")

plt.tight_layout()
out_path = f"{PROJECT_DIR}/diagnostics/boost_overtake_distribution.png"
plt.savefig(out_path, dpi=150)
print(f"Saved -> {out_path}")

print("\nZone-level summary:")
for start, end, max_kw, straight_mode, zone_name, desc in profile.power_zones:
    zone_eligible = eligible[(eligible["distance"] >= start) & (eligible["distance"] < end)]
    if len(zone_eligible) == 0:
        print(f"  {zone_name}: 0 eligible samples (straight_mode={straight_mode})")
        continue
    n_boost = (zone_eligible["behavior_label"] == "Boost_or_Overtake").sum()
    print(f"  {zone_name}: {n_boost}/{len(zone_eligible)} eligible samples "
          f"({n_boost/len(zone_eligible)*100:.1f}%) labeled Boost_or_Overtake")
