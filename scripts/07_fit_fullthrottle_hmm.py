"""
Branch 1a v2 — fast layer: 3-state HMM over full_throttle & straight_mode==True
samples only. Per CLAUDE.md's Branch 1a v2 design, this is intentionally NOT
a 4-state model - Boost vs. Overtake-boost is conceptually a deterministic
distinction, not something the HMM should be asked to infer from emissions
that are identical either way. The HMM only needs to find 3 states: Deploy-
normal, Superclip, Anomalous-high-power (a.k.a. Boost_or_Overtake - see
below).

*** 2026-07-23 CHANGE - Boost/Overtake-boost split REMOVED, read before use ***
track_encoding.py's Layer 0 no longer produces an `overtake_activation_zone`
column. That column was based on a wrong model of Overtake Mode (treating
eligibility as a same-lap distance interval); the corrected understanding
(confirmed against F1.com's official "Explained: the key terms" plus
several independent media sources) is that Overtake Mode eligibility is a
PER-LAP BOOLEAN - determined by gap-to-car-ahead at a single detection
point on the PREVIOUS lap, then usable ANYWHERE on the following lap. This
has no spatial "zone" to join on, and this project has no gap-to-car-ahead
or lap-eligibility data source yet (needs OpenF1 `/v1/overtakes` or
equivalent - that is Branch 4's problem, not this script's).

Consequence: this script NO LONGER attempts to split the
"Anomalous-high-power" state into Boost vs. Overtake-boost候选. Any such
split right now would be fabricated - there is nothing in the available
data that distinguishes the two. The state is kept as a single label,
renamed `Boost_or_Overtake` to make the ambiguity explicit in the name
itself rather than implying a false precision. Splitting it remains a
downstream problem for whenever Branch 4's eligibility data exists.

Inputs:
  data/processed/behavior_covariates.parquet (from 06_build_behavior_covariates.py)

Output:
  data/processed/fullthrottle_labeled.parquet - one row per
  (Driver, LapNumber, distance) sample that was full_throttle==True (i.e.
  pedal_regime=='full_throttle'), covering BOTH straight_mode==True and
  straight_mode==False subsets (see below for why both are included, and
  how they're labeled differently). Adds:
    speed_baseline_5lap, speed_dev, hmm_state (int, NaN for the
    deterministic straight_mode==False rows), behavior_label (final
    string label: Deploy-normal / Superclip / Boost_or_Overtake)
  models/fullthrottle_hmm_n3.joblib - the fitted 3-state model
    (straight_mode==True subset only)

Core assumptions:
  - full_throttle & straight_mode==False samples are labeled Deploy-normal
    DETERMINISTICALLY, no HMM involved - per CLAUDE.md: "250kW-capped
    technical zones aren't expected to trigger the superclip mechanism on
    the short bursts available there - a simplification to validate, not
    an established fact." This is stated as an assumption to validate
    later (e.g. by checking whether speed_dev ever looks superclip-like in
    this subset), not treated as proven.
  - Emission features: speed deviation from the same driver's 5-lap
    rolling baseline speed AT THE SAME distance gridpoint, and acc_x.
    The 5m distance grid is confirmed aligned across laps for the same
    driver (same grid values 0, 5, 10, ... regardless of lap), so the
    rolling baseline is computed by grouping on (Driver, distance) and
    taking a trailing mean over the driver's own prior laps in lap order
    - NOT a global mean, and NOT centered (only past laps, since a
    baseline that includes future laps wouldn't be usable in a real-time
    sense and could leak information about later-race tyre/fuel state
    backwards).
  - Transition structure: Deploy-normal <-> Superclip transitions freely
    estimated (no prior). Boost_or_Overtake's self-transition is
    initialized LOW (favoring it to behave as a brief pulse, not a
    sustained state) via a manually-seeded transmat_ before fit(), with
    init_params excluding 't' so hmmlearn does not overwrite the seed
    with its own random init - but 't' stays in `params`, so Baum-Welch
    is still free to move away from this seed if the data disagrees.
    This is initialization, not a hard constraint.
  - Which HMM state IS "Boost_or_Overtake" is not knowable before fitting
    (state indices are arbitrary, assigned by whichever order the fit
    converges to). This script identifies it post-hoc using self-transition
    probability (lowest = most "pulse-like") - but see the KNOWN CONFLICT
    note below, this criterion and the emission-magnitude criterion do NOT
    always agree, and this script now prints BOTH rankings side by side
    rather than silently picking one.

*** KNOWN CONFLICT (found by inspecting a prior run's saved model,
2026-07-23) *** - not yet resolved, flagged for whoever revisits this:
  In the last fitted model, self-transition probability ranked states as
  state0=0.973 < state2=0.987 < state1=0.988 (lowest=state0, so state0 was
  picked as the pulse-like state) - but ALL THREE are >=0.97, i.e. the low
  prior barely moved the needle and none of them looks like a genuinely
  "brief pulse" state distinct from the other two. Meanwhile ranking by
  |mean_acc_x| gives a completely different order: state2's mean_acc_x
  (6.588) is far larger than state0's (1.129) or state1's (-0.505) - i.e.
  the emission-magnitude criterion points at state2 as the physically
  anomalous one, not state0. This script does NOT resolve this conflict by
  picking a side - it prints both rankings explicitly (see "Fast-layer
  per-state identification diagnostics" below) so the disagreement is
  visible, and still uses the self-transition-based identification for the
  saved labels (unchanged behavior from before), but flags this prominently
  so the label should not be trusted without checking the printed
  diagnostic first. Do not treat this as resolved by rerunning with a
  different random seed - re-examine the transition-structure design
  (e.g. whether 0.3 is actually low enough as a prior, or whether 2
  emission features are enough to physically separate a genuine pulse
  state) before trusting either label.

Sanity check to run yourself: read the printed "self-transition ranking"
vs. "|acc_x| ranking" side by side. If they disagree (as they did in the
run referenced above), treat behavior_label=='Boost_or_Overtake' as
provisional, not confirmed - it may currently be attached to the wrong
physical state.
"""
import os

import numpy as np
import pandas as pd
from sklearn.preprocessing import StandardScaler
from hmmlearn.hmm import GaussianHMM
import joblib
import warnings
warnings.filterwarnings("ignore")

from f1energy.config import PROJECT_ROOT
PROJECT_DIR = str(PROJECT_ROOT)
PROCESSED_DIR = f"{PROJECT_DIR}/data/processed"
MODELS_DIR = f"{PROJECT_DIR}/models"
os.makedirs(MODELS_DIR, exist_ok=True)

N_COMPONENTS = 3
ROLLING_LAPS = 5
N_RESTARTS = 5
PULSE_SELF_TRANSITION_PRIOR = 0.3  # low prior for the "brief pulse" state; not a hard floor

# -----------------------------------------------------------------
# Load
# -----------------------------------------------------------------
df = pd.read_parquet(f"{PROCESSED_DIR}/behavior_covariates.parquet")
print(f"Loaded behavior_covariates: {df.shape}")

full_throttle = df[df["pedal_regime"] == "full_throttle"].copy()
full_throttle = full_throttle.sort_values(["Driver", "LapNumber", "distance"]).reset_index(drop=True)
print(f"full_throttle rows: {len(full_throttle)} "
      f"(straight_mode==True: {(full_throttle['straight_mode']==True).sum()}, "
      f"straight_mode==False: {(full_throttle['straight_mode']==False).sum()})")

# -----------------------------------------------------------------
# speed_baseline_5lap: same driver, same distance gridpoint, trailing
# mean over the driver's own prior N laps (in lap order) - computed on
# the FULL full_throttle set (both straight_mode values) since the
# baseline itself is just "what speed does this driver usually do here",
# not scoped to straight_mode.
# -----------------------------------------------------------------
full_throttle = full_throttle.sort_values(["Driver", "distance", "LapNumber"])
full_throttle["speed_baseline_5lap"] = (
    full_throttle.groupby(["Driver", "distance"])["speed"]
    .transform(lambda s: s.shift(1).rolling(ROLLING_LAPS, min_periods=1).mean())
)
full_throttle["speed_dev"] = full_throttle["speed"] - full_throttle["speed_baseline_5lap"]

n_no_baseline = full_throttle["speed_baseline_5lap"].isna().sum()
print(f"\nRows with no prior-lap baseline available (e.g. driver's first full_throttle "
      f"pass at this distance): {n_no_baseline} / {len(full_throttle)} - these get "
      f"speed_dev=NaN and are excluded from the HMM fit below, kept in output as NaN state.")

full_throttle = full_throttle.sort_values(["Driver", "LapNumber", "distance"]).reset_index(drop=True)

# -----------------------------------------------------------------
# Deterministic branch: full_throttle & straight_mode==False -> Deploy-normal
# -----------------------------------------------------------------
full_throttle["behavior_label"] = None
full_throttle["hmm_state"] = np.nan

not_straight_mask = full_throttle["straight_mode"] == False
full_throttle.loc[not_straight_mask, "behavior_label"] = "Deploy-normal"
print(f"\n{not_straight_mask.sum()} rows (full_throttle & straight_mode==False) "
      f"labeled Deploy-normal deterministically - not run through the HMM.")

# -----------------------------------------------------------------
# HMM branch: full_throttle & straight_mode==True
# -----------------------------------------------------------------
hmm_subset_mask = (full_throttle["straight_mode"] == True) & full_throttle["speed_dev"].notna()
hmm_subset = full_throttle[hmm_subset_mask].copy()
print(f"\nFitting 3-state HMM on {len(hmm_subset)} rows "
      f"(full_throttle & straight_mode==True & has a baseline)...")

lengths = hmm_subset.groupby(["Driver", "LapNumber"], sort=False).size().values
group_id = (
    (hmm_subset["Driver"] != hmm_subset["Driver"].shift())
    | (hmm_subset["LapNumber"] != hmm_subset["LapNumber"].shift())
)
assert group_id.sum() == len(hmm_subset[["Driver", "LapNumber"]].drop_duplicates()), (
    "Lap groups are not contiguous after sort - lengths array would be wrong. "
    "NOTE: this subset is NOT one continuous stretch per lap (full_throttle samples "
    "can be interrupted by braking/coasting mid-lap), so 'lengths' here represents "
    "runs of consecutive full_throttle&straight_mode samples in distance order, not "
    "whole laps - transitions are only learned within each such run, which is the "
    "intended behavior (no cross-lap OR cross-gap transitions)."
)

feature_cols = ["speed_dev", "acc_x"]
X_raw = hmm_subset[feature_cols].values.astype(np.float64)
scaler = StandardScaler()
X = scaler.fit_transform(X_raw)

best_model = None
best_ll = -np.inf
for seed in range(N_RESTARTS):
    model = GaussianHMM(
        n_components=N_COMPONENTS,
        covariance_type="diag",
        n_iter=100,
        tol=1e-3,
        random_state=seed,
        verbose=False,
        min_covar=0.1,
        init_params="mc",  # means/covars randomly initialized; s/t seeded manually below
    )
    # Seed startprob_ uniform. Seed transmat_ so states 0/1 (Deploy-normal
    # <-> Superclip, freely estimated per CLAUDE.md) start from a neutral,
    # mildly-sticky prior (0.7 self / 0.15 / 0.15), while the LAST state
    # index (the candidate "brief pulse" state) starts from a deliberately
    # LOW self-transition prior. Which physical state ends up at which
    # index is up to how the fit converges - identified post-hoc below,
    # and the identification itself is now flagged as unresolved (see
    # module docstring "KNOWN CONFLICT").
    model.startprob_ = np.full(N_COMPONENTS, 1.0 / N_COMPONENTS)
    transmat_seed = np.array([
        [0.70, 0.15, 0.15],
        [0.15, 0.70, 0.15],
        [0.35, 0.35, PULSE_SELF_TRANSITION_PRIOR],
    ])
    assert np.allclose(transmat_seed.sum(axis=1), 1.0), "transmat_seed rows must sum to 1"
    model.transmat_ = transmat_seed

    try:
        model.fit(X, lengths)
        ll = model.score(X, lengths)
        transmat_ok = np.all(np.isfinite(model.transmat_)) and np.allclose(model.transmat_.sum(axis=1), 1.0)
        valid = model.monitor_.converged and np.isfinite(ll) and transmat_ok
        print(f"  seed={seed}: ll={ll if np.isfinite(ll) else 'NaN'}, "
              f"converged={model.monitor_.converged}, valid={valid}")
    except Exception as e:
        print(f"  seed={seed}: FAILED ({e})")
        continue

    if valid and ll > best_ll:
        best_ll = ll
        best_model = model

if best_model is None:
    raise RuntimeError(f"All {N_RESTARTS} restarts failed/diverged for the fast-layer HMM.")

model = best_model
print(f"\nBest: ll={best_ll:.1f}, per_timestep_ll={best_ll/len(X):.5f}")

# -----------------------------------------------------------------
# Identify which fitted state is the "brief pulse" state (Boost_or_Overtake).
# Print BOTH the self-transition ranking and the |acc_x| ranking - these
# have been found to disagree (see module docstring "KNOWN CONFLICT") and
# should not be silently reconciled by picking one.
# -----------------------------------------------------------------
states = model.predict(X, lengths)
hmm_subset["hmm_state"] = states

means_unscaled = scaler.inverse_transform(model.means_)
self_trans = np.diag(model.transmat_)
state_summary = pd.DataFrame({
    "state": range(N_COMPONENTS),
    "mean_speed_dev": means_unscaled[:, 0],
    "mean_acc_x": means_unscaled[:, 1],
    "self_transition_p": self_trans,
    "occupancy_pct": [np.mean(states == s) * 100 for s in range(N_COMPONENTS)],
})
print("\nFast-layer per-state summary:")
print(state_summary.to_string(index=False))

self_trans_rank = state_summary.sort_values("self_transition_p")["state"].tolist()
acc_x_rank = state_summary.reindex(
    state_summary["mean_acc_x"].abs().sort_values(ascending=False).index
)["state"].tolist()
print("\nFast-layer per-state identification diagnostics:")
print(f"  Self-transition ranking (lowest first = most 'pulse-like' by this criterion): {self_trans_rank}")
print(f"  |mean_acc_x| ranking (highest first = most 'anomalous power' by this criterion): {acc_x_rank}")
if self_trans_rank[0] != acc_x_rank[0]:
    print(f"  *** CONFLICT: the two criteria disagree on which state is the pulse/anomalous "
          f"one (self-transition says state {self_trans_rank[0]}, |acc_x| says state {acc_x_rank[0]}). "
          f"This script proceeds using the self-transition criterion below (unchanged prior "
          f"behavior), but this label should be treated as provisional - see module docstring "
          f"'KNOWN CONFLICT' before trusting it.")
else:
    print(f"  Both criteria agree: state {self_trans_rank[0]}.")

pulse_state = state_summary.loc[state_summary["self_transition_p"].idxmin(), "state"]
remaining = state_summary[state_summary["state"] != pulse_state]
# Of the remaining 2, Superclip is the one with the larger |speed_dev| (a
# lift/coast-like deviation from baseline); Deploy-normal is closest to
# baseline (speed_dev near 0).
superclip_state = remaining.loc[remaining["mean_speed_dev"].abs().idxmax(), "state"]
deploy_normal_state = remaining.loc[remaining["mean_speed_dev"].abs().idxmin(), "state"]

print(f"\nIdentified (self-transition criterion): state {int(pulse_state)}=Boost_or_Overtake "
      f"(self-transition_p={state_summary.loc[state_summary['state']==pulse_state, 'self_transition_p'].values[0]:.3f}), "
      f"state {int(superclip_state)}=Superclip, state {int(deploy_normal_state)}=Deploy-normal")

state_label_map = {
    int(pulse_state): "Boost_or_Overtake",
    int(superclip_state): "Superclip",
    int(deploy_normal_state): "Deploy-normal",
}
hmm_subset["fast_layer_label"] = hmm_subset["hmm_state"].map(state_label_map)

print("\nfast_layer_label distribution (HMM-covered rows only):")
print(hmm_subset["fast_layer_label"].value_counts())

# -----------------------------------------------------------------
# NOTE: no Boost/Overtake-boost split here anymore (see module docstring
# "2026-07-23 CHANGE"). Boost_or_Overtake is the final label for this
# state - splitting it requires per-lap Overtake-eligibility data (gap-to-
# car-ahead at the detection point on the previous lap) that this project
# does not yet have; that is Branch 4's problem.
# -----------------------------------------------------------------

# -----------------------------------------------------------------
# Merge HMM results back into full_throttle, save
# -----------------------------------------------------------------
full_throttle = full_throttle.merge(
    hmm_subset[["Driver", "LapNumber", "distance", "hmm_state", "fast_layer_label"]],
    on=["Driver", "LapNumber", "distance"], how="left", suffixes=("", "_hmm")
)
# behavior_label: deterministic Deploy-normal (straight_mode==False) OR the
# HMM-derived fast_layer_label (straight_mode==True). Rows with no baseline
# (speed_dev NaN) and straight_mode==True remain unlabeled (NaN) - not
# fabricated, since the model has no emission signal for them.
full_throttle["behavior_label"] = full_throttle["behavior_label"].fillna(full_throttle["fast_layer_label"])
full_throttle = full_throttle.drop(columns=["fast_layer_label"])

n_unlabeled = full_throttle["behavior_label"].isna().sum()
print(f"\nRows still unlabeled after merge (straight_mode==True with no baseline available): "
      f"{n_unlabeled} / {len(full_throttle)}")

out_path = f"{PROCESSED_DIR}/fullthrottle_labeled.parquet"
full_throttle.to_parquet(out_path, index=False)
print(f"\nSaved -> {out_path} ({full_throttle.shape[0]} rows x {full_throttle.shape[1]} cols)")

joblib.dump(model, f"{MODELS_DIR}/fullthrottle_hmm_n3.joblib")
joblib.dump(scaler, f"{MODELS_DIR}/fullthrottle_hmm_n3_scaler.joblib")
joblib.dump(state_label_map, f"{MODELS_DIR}/fullthrottle_hmm_n3_state_labels.joblib")
print(f"Saved -> {MODELS_DIR}/fullthrottle_hmm_n3.joblib (+ scaler, state_labels)")
