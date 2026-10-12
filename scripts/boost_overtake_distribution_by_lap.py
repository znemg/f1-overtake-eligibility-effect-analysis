"""
Ad-hoc diagnostic. Same normalization logic as boost_overtake_distribution.py
(Boost_or_Overtake usage %, denominator = eligible full_throttle &
straight_mode==True samples only), but faceted by LapNumber instead of one
pooled whole-race chart - one subplot per sampled lap (every 5th lap across
the race, all 22 drivers pooled together within that lap number), combined
into a single grid PNG.

Each bin's Boost_or_Overtake bar is now split into three stacked colors by
the driver's Overtake-eligibility status for THAT lap (from
09_fetch_overtake_eligibility.py's next_lap_overtake_eligible, joined on
next_lap_number == this LapNumber, i.e. keyed off the PREVIOUS lap's
gap-to-car-ahead reading, per the Overtake Mode mechanics correction in
CLAUDE.md - eligibility earned last lap, usable anywhere this lap):
  - green: eligible (True) - could be genuine Overtake Mode use
  - red: not eligible (False) - must be plain Boost, not Overtake Mode
  - grey: unknown - no eligibility row available for this (Driver, Lap)
    combo. CONFIRMED root cause (2026-08-02 diagnostic): 09 only estimates
    eligibility from clean_telemetry_lap==True laps (unreliable timing
    otherwise), so whenever the PREVIOUS lap wasn't clean (e.g. lap 11, the
    last Safety Car lap - explains why lap 12 is grey-heavy for nearly
    every driver - or a scattered pit-in/pit-out/inaccurate lap), the
    following lap's Boost_or_Overtake samples have no eligibility to
    inherit. This is the clean-lap filter propagating forward as designed,
    not a join bug - ~12.7% of all Boost_or_Overtake samples project-wide
    fall into this grey/unknown bucket (recomputed 2026-08-03 after 09's
    telemetry-based crossing time / bracket interpolation / track-leader
    short-circuit rewrite - the earlier ~10.5% figure predates that rewrite
    and is now stale). The rewrite improved MATCH QUALITY for laps that DO
    have an eligibility row (fewer nearest-neighbor extrapolations, a
    bias-corrected fallback formula, leader laps resolved to a confident
    False instead of a noisy match) but did NOT change which laps get a
    row in the first place - the clean_telemetry_lap gate on the PREVIOUS
    lap is untouched by that rewrite, so the grey fraction here isn't
    expected to shrink from it, and didn't.

This is still about the COMBINED Boost_or_Overtake label itself (fast-layer
HMM state identity is unchanged) - the eligibility split shown here is an
ADDITIONAL overlay on top of that label, not a re-run of 07's HMM. A True
bar segment is a plausible Overtake Mode use; a False segment must be Boost
(Overtake Mode requires eligibility); True/False are not yet used to
relabel anything in 07 itself - see CLAUDE.md's Branch 1a v2 / Branch 4.

Every-5th-lap sampling (not every lap) is a deliberate volume tradeoff, not
a data-quality decision - if a sampled lap happens to be within the Safety
Car window (laps 6-11, CLAUDE.md) that lap's panel will look sparse/odd
because most cars weren't at green-flag pace/full throttle then; that's
expected, not a bug in this chart.
"""

import matplotlib.pyplot as plt
import pandas as pd

from f1energy.track import load_miami_2026_profile

from f1energy.config import PROJECT_ROOT
PROJECT_DIR = str(PROJECT_ROOT)
labeled = pd.read_parquet(f"{PROJECT_DIR}/data/processed/fullthrottle_labeled.parquet")
eligibility = pd.read_parquet(f"{PROJECT_DIR}/data/processed/overtake_eligibility.parquet")

profile = load_miami_2026_profile()
BIN_WIDTH_M = 100
TRACK_LENGTH_M = profile.track_length_m
LAP_STEP = 2

# eligibility's next_lap_overtake_eligible is keyed by next_lap_number (the
# lap the flag actually applies to), not by the lap it was ESTIMATED from -
# rename before joining so it lines up with labeled's own LapNumber.
elig_by_target_lap = eligibility[["Driver", "next_lap_number", "next_lap_overtake_eligible"]].rename(
    columns={"next_lap_number": "LapNumber"}
)

eligible_pop = labeled[
    (labeled["pedal_regime"] == "full_throttle") & (labeled["straight_mode"] == True)
].copy()

eligible_pop = eligible_pop.merge(elig_by_target_lap, on=["Driver", "LapNumber"], how="left")

# Three mutually-exclusive Boost_or_Overtake sub-categories. Everything
# that's not Boost_or_Overtake collapses into "other_label" for the
# denominator (matches boost_overtake_distribution.py's normalization).
is_boost = eligible_pop["behavior_label"] == "Boost_or_Overtake"
eligible_pop["subcategory"] = "other_label"
eligible_pop.loc[is_boost & (eligible_pop["next_lap_overtake_eligible"] == True), "subcategory"] = "boost_eligible"
eligible_pop.loc[is_boost & (eligible_pop["next_lap_overtake_eligible"] == False), "subcategory"] = "boost_not_eligible"
eligible_pop.loc[is_boost & eligible_pop["next_lap_overtake_eligible"].isna(), "subcategory"] = "boost_unknown"

bins = list(range(0, int(TRACK_LENGTH_M), BIN_WIDTH_M)) + [int(TRACK_LENGTH_M)]
eligible_pop["distance_bin"] = pd.cut(eligible_pop["distance"], bins=bins, right=False, include_lowest=True)

min_lap, max_lap = int(labeled["LapNumber"].min()), int(labeled["LapNumber"].max())
sampled_laps = list(range(min_lap, max_lap + 1, LAP_STEP))

n_cols = 3
n_rows = -(-len(sampled_laps) // n_cols)  # ceil division
fig, axes = plt.subplots(n_rows, n_cols, figsize=(6 * n_cols, 3.5 * n_rows), sharex=True, sharey=True)
axes = axes.flatten()

straight_zones = [(s, e) for s, e, kw, sm, name, desc in profile.power_zones if sm]

SUBCATS = ["boost_eligible", "boost_not_eligible", "boost_unknown"]
COLORS = {"boost_eligible": "tab:green", "boost_not_eligible": "tab:red", "boost_unknown": "gray"}
LABELS = {"boost_eligible": "eligible (True)", "boost_not_eligible": "not eligible (False)", "boost_unknown": "unknown (no match)"}

for ax, lap in zip(axes, sampled_laps):
    lap_data = eligible_pop[eligible_pop["LapNumber"] == lap]
    if lap_data.empty:
        ax.set_title(f"Lap {lap} (no eligible samples)")
        ax.axis("off")
        continue

    counts = (
        lap_data.groupby(["distance_bin", "subcategory"], observed=True)
        .size()
        .unstack(fill_value=0)
    )
    n_total = counts.sum(axis=1)
    pct = counts.div(n_total, axis=0) * 100
    bin_centers = [interval.left + BIN_WIDTH_M / 2 for interval in pct.index]

    for s, e in straight_zones:
        ax.axvspan(s, e, color="tab:green", alpha=0.06)

    bottom = pd.Series(0.0, index=pct.index)
    for cat in SUBCATS:
        vals = pct[cat] if cat in pct.columns else pd.Series(0.0, index=pct.index)
        ax.bar(bin_centers, vals.values, bottom=bottom.values, width=BIN_WIDTH_M * 0.9,
               color=COLORS[cat], label=LABELS[cat])
        bottom = bottom + vals

    ax.set_title(f"Lap {lap} (n_eligible={int(n_total.sum())}, {lap_data['Driver'].nunique()} drivers)",
                 fontsize=9)
    ax.tick_params(labelsize=7)

for ax in axes[len(sampled_laps):]:
    ax.axis("off")

handles, labels_ = axes[0].get_legend_handles_labels()
fig.legend(handles, labels_, loc="lower center", ncol=3, fontsize=9, bbox_to_anchor=(0.5, -0.01))

fig.supxlabel("distance (m) along the lap")
fig.supylabel("% of eligible samples labeled Boost_or_Overtake, split by eligibility status")
fig.suptitle(
    f"Boost_or_Overtake usage by lap position, every {LAP_STEP}th lap, all drivers pooled per lap\n"
    "(green shading = straight_mode zones; bar colors = Overtake-eligibility status, grey = unknown)",
    fontsize=11,
)
plt.tight_layout(rect=[0, 0.03, 1, 0.96])

out_path = f"{PROJECT_DIR}/diagnostics/boost_overtake_distribution_by_lap.png"
plt.savefig(out_path, dpi=150)
print(f"Saved -> {out_path}")
print(f"Sampled laps ({len(sampled_laps)} of {max_lap - min_lap + 1}): {sampled_laps}")

n_boost_total = is_boost.sum()
n_unknown = (eligible_pop["subcategory"] == "boost_unknown").sum()
print(f"\nOf {n_boost_total} total Boost_or_Overtake samples: "
      f"{n_unknown} ({n_unknown/n_boost_total*100:.1f}%) have unknown eligibility (grey).")

# -----------------------------------------------------------------
# Second chart: line graph, x = LapNumber, y = CUMULATIVE count (not %) of
# Boost_or_Overtake samples across all drivers pooled, one line per
# eligibility subcategory (same red/green/grey semantics as the faceted bar
# chart above - grey means "no eligibility estimate available", not "not
# eligible"). Cumulative counts, unlike a per-lap %, aren't dominated by
# single-lap noise (e.g. a lap with very few eligible samples producing a
# wild % swing) - the accumulation trend/slope is the signal: a flattening
# green line means eligible-and-boosting tapered off, a steepening red line
# means non-eligible Boost use picked up, etc.
# -----------------------------------------------------------------
per_lap_counts = (
    eligible_pop.groupby(["LapNumber", "subcategory"], observed=True)
    .size()
    .unstack(fill_value=0)
    .reindex(range(min_lap, max_lap + 1), fill_value=0)
)
cumulative_counts = per_lap_counts.cumsum()

fig2, ax2 = plt.subplots(figsize=(14, 6))
for cat in SUBCATS:
    vals = cumulative_counts[cat] if cat in cumulative_counts.columns else pd.Series(0, index=cumulative_counts.index)
    ax2.plot(cumulative_counts.index, vals.values, marker="o", markersize=3,
             color=COLORS[cat], label=LABELS[cat])

ax2.axvspan(6, 11, color="orange", alpha=0.15, label="Safety Car window (laps 6-11)")
ax2.set_xlabel("LapNumber")
ax2.set_ylabel("Cumulative count of Boost_or_Overtake samples")
ax2.set_title(
    "Cumulative Boost_or_Overtake usage across the race, all drivers pooled, split by eligibility status\n"
    "(grey = no eligibility estimate available for that lap, not \"not eligible\")"
)
ax2.legend(loc="upper left", fontsize=9)
plt.tight_layout()

out_path2 = f"{PROJECT_DIR}/diagnostics/boost_overtake_cumulative_by_lap_line.png"
plt.savefig(out_path2, dpi=150)
print(f"Saved -> {out_path2}")
