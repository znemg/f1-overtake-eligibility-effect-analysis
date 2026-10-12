"""
Ad-hoc diagnostic. Same idea as state_distribution+state_speed_trace.py's
back_straight-only chart, generalized to all 6 track_encoding.py zones -
one behavior_label-by-distance-bin stacked bar chart per zone, so the
back_straight view isn't the only zone we can visually QC.

Note: unlike back_straight, most other zones are NOT straight_mode==True
across their whole span, so many samples in those zones will have
behavior_label == 'Deploy-normal' deterministically (straight_mode==False
branch in 07_fit_fullthrottle_hmm.py) rather than an HMM-decoded label -
that's expected, not a bug. This chart is about visualizing WHERE within
each zone the different labels concentrate, not re-litigating the model fit.
"""

import matplotlib.pyplot as plt
import pandas as pd

from f1energy.track import load_miami_2026_profile

from f1energy.config import PROJECT_ROOT
PROJECT_DIR = str(PROJECT_ROOT)
labeled = pd.read_parquet(f"{PROJECT_DIR}/data/processed/fullthrottle_labeled.parquet")

profile = load_miami_2026_profile()
BIN_WIDTH_M = 100

# track_encoding.py's zone `desc` field is Chinese, and matplotlib's default
# font has no CJK glyphs (confirmed via fc-list - no PingFang/Heiti/Arial
# Unicode found), so desc silently disappears from rendered titles rather
# than erroring. English labels kept local to this diagnostic rather than
# changing track_encoding.py's desc field, which other scripts also consume.
ZONE_DESC_EN = {
    "start_straight": "start/finish -> T1, launch/finish straight",
    "sector1_esses": "T1 -> T8, fast flowing esses incl. T6-8 triple apex",
    "back_straight": "T8 -> T11, longest straight (~1437m)",
    "twisty_complex": "T11 -> T16, T14-15 uphill entry/downhill exit chicane",
    "top_straight": "T16 -> T17, top long straight (speed trap location)",
    "t17_18_19_complex": "T17 -> start/finish, T17/18/19 tight corner complex",
}

for start, end, max_kw, straight_mode, zone_name, desc in profile.power_zones:
    zone_data = labeled[
        (labeled["zone_name"] == zone_name) & labeled["behavior_label"].notna()
    ].copy()

    if zone_data.empty:
        print(f"[{zone_name}] no labeled samples found - skipping.")
        continue

    # Bin edges anchored to the zone's own start/end, not a hardcoded span.
    bins = list(range(int(start), int(end), BIN_WIDTH_M))
    if not bins or bins[-1] < end:
        bins.append(int(end))
    if len(bins) < 2:
        print(f"[{zone_name}] zone span too short for {BIN_WIDTH_M}m bins - skipping.")
        continue

    zone_data["distance_bin"] = pd.cut(zone_data["distance"], bins=bins)

    state_by_distance = (
        zone_data.groupby(["distance_bin", "behavior_label"], observed=True)
        .size()
        .unstack(fill_value=0)
    )
    state_by_distance_pct = state_by_distance.div(state_by_distance.sum(axis=1), axis=0) * 100

    fig, ax = plt.subplots(figsize=(14, 6))
    state_by_distance_pct.plot(kind="bar", stacked=True, ax=ax)
    ax.set_ylabel("% of samples in this distance bin")
    ax.set_xlabel(f"distance bin (m along {zone_name}, {max_kw}kW, straight_mode={straight_mode})")
    desc_en = ZONE_DESC_EN.get(zone_name, desc)
    ax.set_title(f"behavior_label distribution by position on {zone_name} ({desc_en})")
    plt.tight_layout()
    out_path = f"{PROJECT_DIR}/diagnostics/state_distribution_{zone_name}.png"
    plt.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"[{zone_name}] Saved -> {out_path}")
