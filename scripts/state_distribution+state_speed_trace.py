"""
Ad-hoc diagnostic. Resolves the state 0 (self-transition-based label:
Anomalous-high-power) vs state 2 (emission-mean-based label: Deploy-normal)
identification conflict from 07_fit_fullthrottle_hmm.py.
"""
import matplotlib.pyplot as plt
import pandas as pd

from f1energy.config import PROJECT_ROOT
PROJECT_DIR = str(PROJECT_ROOT)
labeled = pd.read_parquet(f"{PROJECT_DIR}/data/processed/fullthrottle_labeled.parquet")

# --- Check 1: acc_x_smooth scale — is it raw units or standardized? ---
print("=== acc_x_smooth scale check ===")
print(labeled["acc_x_smooth"].describe())
# If min/max are roughly in [-1, 40] or similar physical-looking range -> raw units.
# If mean~0, std~1, range roughly [-4, 4] -> already standardized (z-scored) before the HMM fit.

# --- Check 2: distance-binned state distribution on back_straight only ---
# back_straight is the one clean zone: no Overtake interaction, long enough
# to show the full deploy -> superclip -> (maybe) boost cycle clearly.
back_straight = labeled[
    (labeled["zone_name"] == "back_straight") & labeled["behavior_label"].notna()
].copy()

bins = list(range(1637, 3074, 100))  # 100m bins across back_straight's ~1437m span
back_straight["distance_bin"] = pd.cut(back_straight["distance"], bins=bins)

state_by_distance = (
    back_straight.groupby(["distance_bin", "behavior_label"], observed=True)
    .size()
    .unstack(fill_value=0)
)
state_by_distance_pct = state_by_distance.div(state_by_distance.sum(axis=1), axis=0) * 100

fig, ax = plt.subplots(figsize=(14, 6))
state_by_distance_pct.plot(kind="bar", stacked=True, ax=ax)
ax.set_ylabel("% of samples in this distance bin")
ax.set_xlabel("distance bin (m along back_straight)")
ax.set_title("behavior_label distribution by position on back_straight")
plt.tight_layout()
plt.savefig(f"{PROJECT_DIR}/diagnostics/state_distribution_back_straight.png", dpi=150)
print(f"\nSaved -> {PROJECT_DIR}/diagnostics/state_distribution_back_straight.png")
print("\nLook for: does the disputed state (currently labeled Anomalous-high-power / "
      "Boost_or_Overtake) show up concentrated early on the straight (near corner exit, "
      "consistent with normal high-acceleration Deploy-normal) or late/scattered "
      "(consistent with an actual power injection on top of already-high speed)?")

# --- Check 3: per-lap state + speed trace for a couple of sample laps ---
sample = labeled[labeled["zone_name"] == "back_straight"].dropna(subset=["behavior_label"])
sample_keys = sample[["Driver", "LapNumber"]].drop_duplicates().head(3).values

fig, axes = plt.subplots(len(sample_keys), 1, figsize=(14, 4 * len(sample_keys)), sharex=False)
if len(sample_keys) == 1:
    axes = [axes]

for ax, (driver, lap) in zip(axes, sample_keys):
    lap_data = labeled[
        (labeled["Driver"] == driver) & (labeled["LapNumber"] == lap)
        & (labeled["zone_name"] == "back_straight")
    ].sort_values("distance")
    ax2 = ax.twinx()
    ax.plot(lap_data["distance"], lap_data["speed"], color="black", linewidth=1, label="speed")
    for state, grp in lap_data.groupby("behavior_label"):
        ax2.scatter(grp["distance"], [state] * len(grp), s=10, label=state)
    ax.set_ylabel("speed")
    ax2.set_ylabel("behavior_label")
    ax.set_title(f"{driver} lap {lap} — speed + state along back_straight")
    ax.legend(loc="upper left")
    ax2.legend(loc="upper right")

plt.tight_layout()
plt.savefig(f"{PROJECT_DIR}/diagnostics/state_speed_trace_sample_laps.png", dpi=150)
print(f"Saved -> {PROJECT_DIR}/diagnostics/state_speed_trace_sample_laps.png")