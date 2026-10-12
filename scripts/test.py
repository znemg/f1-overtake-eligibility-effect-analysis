"""
Ad-hoc diagnostic (not part of the numbered pipeline, doesn't need a script
number - same category as the earlier `rule_based_baseline_sample_laps.png`
QC pass). Plots one driver's full-race sector-time trace to visually confirm
the SC-window baseline-contamination hypothesis from the delta_t_sector
extreme-value investigation.

Usage: edit DRIVER below, run, look at the saved PNG.

What to look for:
  - Top panel (raw Sector1/2/3Time): a visible spike during the shaded SC
    window (laps 6-11) - sector times should jump up during the caution
    period, then drop back to normal green-flag pace after.
  - Bottom panel (delta_t_sector): should show large NEGATIVE spikes in the
    laps just after the SC window ends (11-16ish) - this is the artifact
    we diagnosed: green-flag pace compared against a baseline still partly
    built from the slow SC laps looks artificially "too fast".
  - Vertical dashed lines mark laps this project's clean-lap filter would
    exclude (if the relevant boolean columns are present in
    master_laps_metadata.csv) - these should visually line up with the SC
    window and any pit laps.
"""
import os

import matplotlib.pyplot as plt
import pandas as pd

from f1energy.config import PROJECT_ROOT
PROJECT_DIR = str(PROJECT_ROOT)
PROCESSED_DIR = f"{PROJECT_DIR}/data/processed"
DIAGNOSTICS_DIR = f"{PROJECT_DIR}/diagnostics"
os.makedirs(DIAGNOSTICS_DIR, exist_ok=True)

DRIVER = "NOR"  # <- change this to whichever driver you want to inspect
SC_WINDOW = (6, 11)  # established project fact, CLAUDE.md

master = pd.read_csv(f"{PROCESSED_DIR}/master_laps_metadata.csv", index_col=0)
sector_obs = pd.read_parquet(f"{PROCESSED_DIR}/energy_ladder_sector_obs.parquet")

driver_laps = master[master["Driver"] == DRIVER].sort_values("LapNumber").copy()
driver_sectors = sector_obs[sector_obs["Driver"] == DRIVER].sort_values(["LapNumber", "sector"]).copy()

if driver_laps.empty:
    raise ValueError(f"No rows found for Driver=={DRIVER!r} in master_laps_metadata.csv - "
                      f"check the driver code (3-letter code expected, e.g. 'VER', 'NOR').")

print(f"{DRIVER}: {len(driver_laps)} laps in master_laps_metadata, "
      f"{driver_sectors['LapNumber'].nunique()} laps in energy_ladder_sector_obs")

# Don't assume which clean-lap boolean columns exist under exactly these
# names - check what's actually there rather than hardcoding and failing.
possible_clean_cols = ["is_green", "is_pit_lap", "is_accurate", "is_sc_period", "is_incident_lap"]
present_clean_cols = [c for c in possible_clean_cols if c in driver_laps.columns]

is_clean = (
    driver_laps["is_green"].astype(bool)
    & ~driver_laps["is_pit_lap"].astype(bool)
    & driver_laps["is_accurate"].astype(bool)
    & ~driver_laps["is_sc_period"].astype(bool)
    & ~driver_laps["is_incident_lap"].astype(bool)
)
excluded_laps = driver_laps.loc[~is_clean, "LapNumber"].tolist()
print(f"排除圈数: {len(excluded_laps)} / {len(driver_laps)}: {excluded_laps}")
    
missing_clean_cols = [c for c in possible_clean_cols if c not in driver_laps.columns]
if missing_clean_cols:
    print(f"NOTE: expected clean-lap columns not found in master_laps_metadata.csv: "
          f"{missing_clean_cols} - check actual column names, proceeding with what's present: "
          f"{present_clean_cols}")

if present_clean_cols:
    is_clean = driver_laps[present_clean_cols].all(axis=1) if len(present_clean_cols) > 1 else driver_laps[present_clean_cols[0]]
    excluded_laps = driver_laps.loc[~is_clean, "LapNumber"].tolist()
else:
    excluded_laps = []
    print("NOTE: no clean-lap columns found at all - skipping the excluded-lap markers, "
          "check master_laps_metadata.csv's actual schema.")

fig, axes = plt.subplots(2, 1, figsize=(14, 8), sharex=True)

# --- Panel 1: raw sector times ---
ax = axes[0]
for i, col in enumerate(["Sector1Time", "Sector2Time", "Sector3Time"], start=1):
    if col in driver_laps.columns:
        ax.plot(driver_laps["LapNumber"], driver_laps[col], marker="o", markersize=3,
                 label=col, linewidth=1)
ax.axvspan(SC_WINDOW[0], SC_WINDOW[1], color="orange", alpha=0.2, label=f"SC window {SC_WINDOW}")
for lap in excluded_laps:
    ax.axvline(lap, color="red", linestyle="--", alpha=0.15, linewidth=1)
ax.set_ylabel("Sector time (s)")
ax.set_title(f"{DRIVER} — raw sector times across the race")
ax.legend(loc="upper right", fontsize=8)

# --- Panel 2: delta_t_sector (the diagnostic signal) ---
ax = axes[1]
for sector_n, grp in driver_sectors.groupby("sector"):
    ax.plot(grp["LapNumber"], grp["delta_t_sector"], marker="o", markersize=3,
             label=f"Sector {sector_n}", linewidth=1)
ax.axhline(0, color="gray", linewidth=0.8)
ax.axvspan(SC_WINDOW[0], SC_WINDOW[1], color="orange", alpha=0.2)
for lap in excluded_laps:
    ax.axvline(lap, color="red", linestyle="--", alpha=0.15)
ax.set_ylabel("delta_t_sector (s, vs. 5-lap trailing baseline)")
ax.set_xlabel("LapNumber")
ax.set_title(f"{DRIVER} — delta_t_sector: look for large negative spikes right after the SC window")
ax.legend(loc="lower right", fontsize=8)

plt.tight_layout()
out_path = f"{DIAGNOSTICS_DIR}/{DRIVER}_single_driver_trace.png"
plt.savefig(out_path, dpi=150)
print(f"Saved -> {out_path}")
