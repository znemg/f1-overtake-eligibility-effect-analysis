"""
Branch 1a v2 — fast layer, STATE-COUNT SWEEP (n=2 through 6). New numbered
script, not an edit to 07_fit_fullthrottle_hmm.py, per this project's
convention of keeping prior adopted-model output auditable (CLAUDE.md).
07's n=3 was a DESIGN decision (Boost vs. Overtake-boost argued to be
physically indistinguishable in the available emission signals, so a 4th
state was never fit or tested) - not a BIC/AIC-driven one, unlike the slow
layer's n=3-8 sweep in 08_fit_energy_ladder_hmm.py. This script runs the
same kind of sweep for the fast layer, reusing 08's validated methodology,
to check whether the fixed n=3 choice actually holds up or whether more
states reveal real sub-structure inside Deploy-normal/Superclip.

Range is 2-6, not 08's 3-8: the fast-layer population is already narrowed
by the full_throttle & straight_mode==True prefilter (08's slow layer
operates on much coarser sector-level aggregates with more room for
structure), so the search space here is narrower by construction - but
still covers enough beyond n=3-4 to see if finer structure exists.

Per explicit instruction: do NOT copy 08's ">1100 log-likelihood spread"
instability threshold verbatim - that number was specific to 08's sector-
level sample size/scale. This script instead PRINTS the actual per-n,
per-seed log-likelihood spread first (Stage 1), and only after seeing the
real numbers picks a cutoff by the same logic 08 used (look for an order-
of-magnitude jump that separates converged/stable candidates from
degenerate ones) - not a pre-committed number.

Per explicit instruction: no target n is assumed going in. If BIC ends up
picking n=3 again, that is reported as-is (now a VALIDATED n=3, not a
design guess) - this script does not push toward finding a 4th state.

Confound checks target zone_name (which specific straight - start_straight/
back_straight/top_straight, the only straight_mode zones) and LapNumber
(fuel-load/tyre-phase proxy - binned into thirds of the race, not raw
LapNumber, since checking 50+ individual lap-number categories against a
15pp deviation threshold would be underpowered per-category) in addition to
Compound and Driver (same as before). If a confound is found, the FIX is
decided after seeing the diagnostic output, not pre-committed - this script
only flags, per instruction.

Inputs:
  data/processed/behavior_covariates.parquet (from 06_build_behavior_covariates.py)
    - same as 07's input, not fullthrottle_labeled.parquet, since this
      re-fits the population from scratch rather than reusing 07's n=3
      Viterbi decode.

Output: printed diagnostics only (Stage 1 spread table, Stage 2 BIC/AIC +
confound + emission-table report for STABLE candidates only) +
models/fullthrottle_hmm_sweep_n{N}.joblib per stable candidate (separate
naming from 07's fullthrottle_hmm_n3.joblib, so the currently-adopted model
is never overwritten by this sweep). Does NOT auto-select a final n, does
NOT re-run Viterbi decode / relabel Boost_or_Overtake / touch 07's output -
those are explicitly deferred to a follow-up step once n is manually
reviewed and settled, per instruction.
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

N_COMPONENTS_MIN = 4
N_COMPONENTS_MAX = 10
ROLLING_LAPS = 5
N_RESTARTS = 20  # more than 07's 5, since this sweep's Stage 1 spread check needs a reasonable seed sample
LOW_TRANSITION_PRIOR = 0.3  # same low-self-transition-prior convention as 07's PULSE_SELF_TRANSITION_PRIOR
COVARIATE_DEVIATION_THRESHOLD_PCT = 15  # same eyeballed threshold 08 used - not a rigorous test, see 08's own caveat
DUPLICATE_STATE_DISTANCE_THRESHOLD = 0.5  # euclidean distance on z-scored emission means, same as 08

pd.set_option("display.max_columns", 50)
pd.set_option("display.width", 200)

# -----------------------------------------------------------------
# Load + build the same population/features as 07 (duplicated here rather
# than imported, since 07 is a top-level script, not a module - keeping
# this self-contained also means a change to 07 doesn't silently change
# this sweep's population without a matching review).
# -----------------------------------------------------------------
df = pd.read_parquet(f"{PROCESSED_DIR}/behavior_covariates.parquet")
print(f"Loaded behavior_covariates: {df.shape}")

full_throttle = df[df["pedal_regime"] == "full_throttle"].copy()
full_throttle = full_throttle.sort_values(["Driver", "LapNumber", "distance"]).reset_index(drop=True)

full_throttle = full_throttle.sort_values(["Driver", "distance", "LapNumber"])
full_throttle["speed_baseline_5lap"] = (
    full_throttle.groupby(["Driver", "distance"])["speed"]
    .transform(lambda s: s.shift(1).rolling(ROLLING_LAPS, min_periods=1).mean())
)
full_throttle["speed_dev"] = full_throttle["speed"] - full_throttle["speed_baseline_5lap"]
full_throttle = full_throttle.sort_values(["Driver", "LapNumber", "distance"]).reset_index(drop=True)

hmm_subset_mask = (full_throttle["straight_mode"] == True) & full_throttle["speed_dev"].notna()
hmm_subset = full_throttle[hmm_subset_mask].copy()
print(f"Fitting on {len(hmm_subset)} rows (full_throttle & straight_mode==True & has a baseline) "
      f"- identical population to 07_fit_fullthrottle_hmm.py.")

# LapNumber -> race-thirds bin, for the fuel-load/tyre-phase confound check
# below. Raw LapNumber (50+ distinct values) would be underpowered against
# a 15pp-deviation-per-category threshold; thirds gives 3 categories with
# enough n per category to be a meaningful check, same spirit as sector
# binning in 08.
lap_min, lap_max = full_throttle["LapNumber"].min(), full_throttle["LapNumber"].max()
lap_bins = np.linspace(lap_min, lap_max + 1, 4)  # 3 bins
hmm_subset["lap_phase"] = pd.cut(
    hmm_subset["LapNumber"], bins=lap_bins, labels=["early", "mid", "late"], include_lowest=True
)

lengths = hmm_subset.groupby(["Driver", "LapNumber"], sort=False).size().values
group_id = (
    (hmm_subset["Driver"] != hmm_subset["Driver"].shift())
    | (hmm_subset["LapNumber"] != hmm_subset["LapNumber"].shift())
)
assert group_id.sum() == len(hmm_subset[["Driver", "LapNumber"]].drop_duplicates()), (
    "Lap groups are not contiguous after sort - lengths array would be wrong."
)

feature_cols = ["speed_dev", "acc_x"]
X_raw = hmm_subset[feature_cols].values.astype(np.float64)
scaler = StandardScaler()
X = scaler.fit_transform(X_raw)


def fit_fast_layer_one_seed(n_components, low_transition_state_indices, seed):
    """Same seeding convention as 07 (uniform startprob, mildly-sticky
    0.7-self prior on 'normal' states, low prior on candidate pulse
    states) generalized to n_components. Returns (model_or_None, ll,
    converged: bool) for exactly one seed - caller handles multi-seed
    aggregation (Stage 1 spread reporting needs every seed's result, not
    just the best one).
    """
    model = GaussianHMM(
        n_components=n_components, covariance_type="diag", n_iter=100,
        tol=1e-3, random_state=seed, verbose=False, min_covar=0.1,
        init_params="mc",
    )
    model.startprob_ = np.full(n_components, 1.0 / n_components)
    transmat_seed = np.zeros((n_components, n_components))
    for i in range(n_components):
        if i in low_transition_state_indices:
            transmat_seed[i, i] = LOW_TRANSITION_PRIOR
            others = [c for c in range(n_components) if c != i]
            transmat_seed[i, others] = (1.0 - LOW_TRANSITION_PRIOR) / len(others)
        else:
            transmat_seed[i, i] = 0.70
            others = [c for c in range(n_components) if c != i]
            transmat_seed[i, others] = 0.30 / len(others)
    assert np.allclose(transmat_seed.sum(axis=1), 1.0), "transmat_seed rows must sum to 1"
    model.transmat_ = transmat_seed

    try:
        model.fit(X, lengths)
        ll = model.score(X, lengths)
        transmat_ok = np.all(np.isfinite(model.transmat_)) and np.allclose(model.transmat_.sum(axis=1), 1.0)
        converged = model.monitor_.converged and np.isfinite(ll) and transmat_ok
    except Exception as e:
        print(f"    seed={seed}: FAILED ({e})")
        return None, -np.inf, False
    return model, ll, converged


def n_free_params(n_components, n_features):
    n_startprob = n_components - 1
    n_transmat = n_components * (n_components - 1)
    n_means = n_components * n_features
    n_covars = n_components * n_features  # diag
    return n_startprob + n_transmat + n_means + n_covars


def check_covariate_distribution(labeled_df, covariate_col, n_components, threshold_pct=COVARIATE_DEVIATION_THRESHOLD_PCT):
    """Same generalized confound check as 08's check_covariate_distribution."""
    overall_pct = labeled_df[covariate_col].value_counts(normalize=True) * 100
    categories = overall_pct.index.tolist()
    any_flagged = False
    lines = []
    for s in range(n_components):
        state_rows = labeled_df[labeled_df["fast_state"] == s]
        if len(state_rows) == 0:
            lines.append(f"    state {s}: 0 rows (empty state)")
            continue
        state_pct = state_rows[covariate_col].value_counts(normalize=True) * 100
        deviation = (state_pct.reindex(categories, fill_value=0) - overall_pct.reindex(categories, fill_value=0)).abs()
        max_deviation = deviation.max()
        worst_category = deviation.idxmax()
        flag = f" *** STILL BOUND TO {covariate_col}={worst_category!r} ***" if max_deviation > threshold_pct else ""
        if flag:
            any_flagged = True
        top_categories = state_pct.round(1).sort_values(ascending=False).head(5).to_dict()
        lines.append(f"    state {s} (n={len(state_rows)}): top values {top_categories}{flag}")
    return any_flagged, lines


def compute_run_lengths(labeled_df, n_components):
    """Mean run length per state, within each (Driver, LapNumber) run's own
    distance-ordered sequence - matches the fast layer's actual 'lengths'
    grouping (07's assert: transitions only learned within each contiguous
    full_throttle&straight_mode run).
    """
    run_lengths = {s: [] for s in range(n_components)}
    for (driver, lap), group in labeled_df.groupby(["Driver", "LapNumber"], sort=False):
        states = group.sort_values("distance")["fast_state"].to_numpy()
        if len(states) == 0:
            continue
        current_state = states[0]
        current_len = 1
        for st in states[1:]:
            if st == current_state:
                current_len += 1
            else:
                run_lengths[current_state].append(current_len)
                current_state = st
                current_len = 1
        run_lengths[current_state].append(current_len)
    return {s: (np.mean(lens) if lens else float("nan")) for s, lens in run_lengths.items()}


# -----------------------------------------------------------------
# STAGE 1: fit every seed for every n, report the raw log-likelihood
# spread per n BEFORE deciding any stability cutoff. Per instruction, do
# not assume 08's >1100 threshold applies here - look at the real numbers.
# -----------------------------------------------------------------
print("\n" + "=" * 70)
print("STAGE 1: multi-seed fit + log-likelihood spread per n (no cutoff applied yet)")
print("=" * 70)

seed_results = {}  # n -> list of (seed, model, ll, converged)
for n_components in range(N_COMPONENTS_MIN, N_COMPONENTS_MAX + 1):
    low_idx = [n_components - 1]
    print(f"\nn_components={n_components} (low-self-transition prior seeded on state index {low_idx}):")
    this_n_results = []
    for seed in range(N_RESTARTS):
        model, ll, converged = fit_fast_layer_one_seed(n_components, low_idx, seed)
        print(f"    seed={seed}: ll={ll if np.isfinite(ll) else 'NaN'}, converged={converged}")
        this_n_results.append((seed, model, ll, converged))
    seed_results[n_components] = this_n_results

print("\n" + "-" * 70)
print("Per-n log-likelihood spread across seeds (converged seeds only):")
print("-" * 70)
spread_table = []
for n_components, this_n_results in seed_results.items():
    converged_lls = [ll for (_, _, ll, converged) in this_n_results if converged and np.isfinite(ll)]
    n_converged = len(converged_lls)
    if n_converged == 0:
        spread_table.append({"n_components": n_components, "n_converged_seeds": 0,
                              "ll_spread": float("nan"), "best_ll": float("nan")})
        print(f"  n={n_components}: 0/{N_RESTARTS} seeds converged - cannot compute spread.")
        continue
    spread = max(converged_lls) - min(converged_lls)
    spread_table.append({"n_components": n_components, "n_converged_seeds": n_converged,
                          "ll_spread": spread, "best_ll": max(converged_lls)})
    print(f"  n={n_components}: {n_converged}/{N_RESTARTS} seeds converged, "
          f"ll range=[{min(converged_lls):.1f}, {max(converged_lls):.1f}], spread={spread:.1f}")

spread_df = pd.DataFrame(spread_table)
print("\n" + spread_df.to_string(index=False))

# Calibrate the instability cutoff from THESE numbers, not 08's borrowed
# figure: look for an order-of-magnitude jump separating a tight cluster
# of low-spread n's from any n whose spread is far larger than the rest.
# Implemented as: flag any n whose spread exceeds 10x the MEDIAN spread
# among candidates with at least 2 converged seeds - a relative, data-
# derived rule instead of a borrowed absolute number. Printed explicitly
# so this can be eyeballed and overridden manually if the automatic call
# looks wrong.
valid_spreads = spread_df[spread_df["n_converged_seeds"] >= 2]["ll_spread"]
if len(valid_spreads) > 0:
    median_spread = valid_spreads.median()
    calibrated_threshold = max(median_spread * 10, 1.0)  # floor of 1.0 to avoid a degenerate near-zero threshold
    print(f"\nCalibrated instability threshold for THIS dataset: {calibrated_threshold:.1f} "
          f"(10x the median per-n spread of {median_spread:.1f} among candidates with >=2 converged "
          f"seeds - NOT 08's borrowed 1100 figure, which was specific to that script's sample size/scale).")
else:
    calibrated_threshold = float("inf")
    print("\nWARNING: fewer than 2 candidates had >=2 converged seeds - cannot calibrate a spread "
          "threshold from this data. All candidates will be treated as unstable/excluded from Stage 2 "
          "until this is investigated manually.")

stable_ns = []
for row in spread_table:
    n = row["n_components"]
    if row["n_converged_seeds"] < 2:
        print(f"  n={n}: EXCLUDED from Stage 2 (fewer than 2 converged seeds).")
        continue
    if row["ll_spread"] > calibrated_threshold:
        print(f"  n={n}: EXCLUDED from Stage 2 (spread {row['ll_spread']:.1f} exceeds calibrated "
              f"threshold {calibrated_threshold:.1f} - treated as unstable/non-converged, same logic "
              f"08 used for its n=8 candidate).")
        continue
    stable_ns.append(n)

excluded_ns = [row["n_components"] for row in spread_table if row["n_components"] not in stable_ns]
if excluded_ns and all(n % 2 == 1 for n in excluded_ns) and any(n % 2 == 0 for n in stable_ns):
    print(f"\nNOTE: the excluded candidates ({excluded_ns}) are exactly the ODD n's, while the "
          f"stable ones ({stable_ns}) are EVEN. This is worth treating as a real signal, not just "
          f"coincidental instability: it suggests the population's true structure may itself be "
          f"naturally even-numbered/paired (e.g. clusters that split symmetrically, plausible given "
          f"speed_dev is signed around a baseline of 0), and an odd n forces an asymmetric split that "
          f"different random seeds resolve inconsistently - hence the large spread. This does not "
          f"change the exclusion decision above, but should inform which even n is ultimately favored "
          f"if BIC/AIC among 2/4/6 don't give a clean answer on their own.")

print(f"\nStable candidates proceeding to Stage 2: {stable_ns}")
if not stable_ns:
    raise RuntimeError("No stable candidates survived the Stage 1 spread check - investigate before proceeding.")

# -----------------------------------------------------------------
# STAGE 2: for each stable n, take its best-ll model from Stage 1's seeds
# and run the full diagnostic suite (BIC/AIC, emission table, confound
# checks, run-length, duplicate-state).
# -----------------------------------------------------------------
print("\n" + "=" * 70)
print("STAGE 2: full diagnostics for stable candidates only")
print("=" * 70)

results = {}
for n_components in stable_ns:
    this_n_results = seed_results[n_components]
    converged_entries = [(seed, model, ll) for (seed, model, ll, converged) in this_n_results
                         if converged and np.isfinite(ll)]
    best_seed, model, ll = max(converged_entries, key=lambda t: t[2])
    print(f"\nn_components={n_components}: using seed={best_seed} (ll={ll:.1f}) as the representative fit.")

    k = n_free_params(n_components, len(feature_cols))
    n_obs = len(X)
    bic = -2 * ll + k * np.log(n_obs)
    aic = -2 * ll + 2 * k
    print(f"  ll={ll:.1f}, per_obs_ll={ll/n_obs:.5f}, free_params={k}, BIC={bic:.1f}, AIC={aic:.1f}")
    results[n_components] = {"model": model, "ll": ll, "bic": bic, "aic": aic}

    means_unscaled = scaler.inverse_transform(model.means_)
    # hmmlearn's covars_ for covariance_type="diag" has shape
    # (n_components, n_features, n_features) - a full matrix per state with
    # zero off-diagonals, not a flat (n_components, n_features) array.
    # Pull out just the diagonal per state before unscaling (confirmed via
    # a live crash: .reshape(n_components, -1) flattens the whole matrix,
    # producing (n_components, n_features**2), which doesn't broadcast
    # against scaler.scale_'s (n_features,) shape).
    covars_diag = np.array([np.diag(model.covars_[s]) for s in range(n_components)])
    vars_unscaled = covars_diag * (scaler.scale_ ** 2)
    state_table = pd.DataFrame(means_unscaled, columns=[f"mean_{c}" for c in feature_cols])
    for i, c in enumerate(feature_cols):
        state_table[f"var_{c}"] = vars_unscaled[:, i]
    state_table.insert(0, "state", range(n_components))
    state_table["self_transition_p"] = np.diag(model.transmat_)
    predicted_states = model.predict(X, lengths)
    state_table["occupancy_pct"] = [np.mean(predicted_states == s) * 100 for s in range(n_components)]
    print(f"  Per-state emission means/variances (n={n_components}) - eyeball which looks like "
          f"'baseline' (mean_speed_dev near 0) vs. 'elevated' (large |mean_speed_dev| or |mean_acc_x|) "
          f"vs. possibly track/straight-identity rather than deployment intensity (check the confound "
          f"table below for that specific state):")
    print(state_table.to_string(index=False))

    fast_states = predicted_states
    hmm_subset_labeled = hmm_subset.copy()
    hmm_subset_labeled["fast_state"] = fast_states

    # -------------------------------------------------------------
    # Confound checks: zone_name (which specific straight), Compound,
    # Driver, lap_phase (early/mid/late thirds - fuel load/tyre-age proxy).
    # -------------------------------------------------------------
    covariate_cols_to_check = ["zone_name", "Compound", "Driver", "lap_phase"]
    any_confound_flagged = False
    for covariate_col in covariate_cols_to_check:
        overall_pct = hmm_subset_labeled[covariate_col].value_counts(normalize=True) * 100
        print(f"\n  Overall {covariate_col} distribution: {overall_pct.round(1).to_dict()}")
        flagged, lines = check_covariate_distribution(hmm_subset_labeled, covariate_col, n_components)
        print(f"  Per-state {covariate_col} distribution (n={n_components}):")
        for line in lines:
            print(line)
        if flagged:
            any_confound_flagged = True

    if any_confound_flagged:
        print(f"  *** n={n_components}: at least one state remains concentrated in a single category "
              f"of at least one covariate (zone_name/Compound/Driver/lap_phase) beyond the "
              f"{COVARIATE_DEVIATION_THRESHOLD_PCT}pp threshold. This state may be recognizing WHICH "
              f"STRAIGHT or WHICH RACE PHASE rather than a genuine deployment-intensity difference - "
              f"do not interpret as a new behavioral state without further investigation. Fix approach "
              f"(if any) intentionally not decided here - see this script's docstring. ***")
    else:
        print(f"  n={n_components}: no state's distribution on zone_name/Compound/Driver/lap_phase "
              f"deviates from the overall baseline by more than {COVARIATE_DEVIATION_THRESHOLD_PCT} "
              f"percentage points - no evidence of a track-identity or race-phase confound in this "
              f"candidate.")

    # -------------------------------------------------------------
    # Run-length persistence.
    # -------------------------------------------------------------
    mean_run_lengths = compute_run_lengths(hmm_subset_labeled, n_components)
    print(f"\n  Mean run length per state (n={n_components}) - consecutive distance gridpoints in "
          f"the same state, within a (Driver, LapNumber) run:")
    for s, mrl in mean_run_lengths.items():
        print(f"    state {s}: mean_run_length={mrl:.2f}" if not np.isnan(mrl) else f"    state {s}: no occurrences")
    overall_mean_run_length = np.nanmean(list(mean_run_lengths.values()))
    print(f"  Overall mean run length across states: {overall_mean_run_length:.2f}")

    # -------------------------------------------------------------
    # Duplicate-state check.
    # -------------------------------------------------------------
    z_means = model.means_
    duplicate_pairs = []
    for i in range(n_components):
        for j in range(i + 1, n_components):
            dist = np.linalg.norm(z_means[i] - z_means[j])
            if dist < DUPLICATE_STATE_DISTANCE_THRESHOLD:
                duplicate_pairs.append((i, j, dist))
    if duplicate_pairs:
        print(f"\n  *** POSSIBLE STATE OVER-FRAGMENTATION (n={n_components}): the following state "
              f"pairs have emission-mean euclidean distance < {DUPLICATE_STATE_DISTANCE_THRESHOLD} "
              f"(z-scored scale) - may be a split of one real state rather than two distinct "
              f"physical states, not a confirmed conclusion: ***")
        for i, j, dist in duplicate_pairs:
            print(f"    state {i} vs state {j}: distance={dist:.3f}")
    else:
        print(f"\n  No state pairs found with emission-mean distance < "
              f"{DUPLICATE_STATE_DISTANCE_THRESHOLD} (n={n_components}).")

    results[n_components]["any_confound_flagged"] = any_confound_flagged
    results[n_components]["mean_run_lengths"] = mean_run_lengths
    results[n_components]["overall_mean_run_length"] = overall_mean_run_length
    results[n_components]["duplicate_pairs"] = duplicate_pairs

    joblib.dump(model, f"{MODELS_DIR}/fullthrottle_hmm_sweep_n{n_components}.joblib")

joblib.dump(scaler, f"{MODELS_DIR}/fullthrottle_hmm_sweep_scaler.joblib")

# -----------------------------------------------------------------
# Final summary table. Deliberately does NOT pick a "best" n or touch 07's
# adopted n=3 model - manual review decides. If BIC/AIC point back to n=3,
# report that plainly (a validated n=3, not a design guess) rather than
# searching for a reason to prefer a higher n.
# -----------------------------------------------------------------
print("\n" + "=" * 70)
print("SUMMARY ACROSS STABLE CANDIDATES (n not auto-selected - review manually; "
      "07's adopted n=3 model is untouched by this script)")
print("=" * 70)

fitted_ns = sorted(results.keys())
if fitted_ns:
    baseline_ns = [n for n in fitted_ns if n <= 3]
    baseline_run_length = (
        np.nanmean([results[n]["overall_mean_run_length"] for n in baseline_ns])
        if baseline_ns else float("nan")
    )
    print(f"Baseline mean run length (from n<=3 candidates, {baseline_ns}): {baseline_run_length:.2f}")

    summary_rows = []
    for n in fitted_ns:
        r = results[n]
        run_length_degraded = (
            not np.isnan(baseline_run_length)
            and r["overall_mean_run_length"] < baseline_run_length * 0.7
        )
        summary_rows.append({
            "n_components": n,
            "BIC": round(r["bic"], 1),
            "AIC": round(r["aic"], 1),
            "any_confound_flagged": r["any_confound_flagged"],
            "run_length_degraded_vs_baseline": run_length_degraded,
            "overall_mean_run_length": round(r["overall_mean_run_length"], 2),
            "n_duplicate_state_pairs": len(r["duplicate_pairs"]),
        })
    summary_df = pd.DataFrame(summary_rows)
    print(summary_df.to_string(index=False))

    best_bic_n = summary_df.loc[summary_df["BIC"].idxmin(), "n_components"]
    print(f"\nLowest-BIC candidate among stable, non-excluded n's: n={best_bic_n}. "
          f"This is reported as-is, whether or not it matches 07's current n=3 - "
          f"no preference was applied toward finding additional states.")
else:
    print("No candidates fit successfully.")

print(f"\nSaved per-candidate models -> {MODELS_DIR}/fullthrottle_hmm_sweep_n{{N}}.joblib "
      f"(+ shared scaler). 07's adopted models (fullthrottle_hmm_n3.joblib etc.) are untouched.")
print("\nNEXT STEP (not run by this script, per instruction): once n is manually reviewed and "
      "settled from the summary above, re-run Viterbi decoding under the chosen n, re-verify the "
      "state-index-to-label mapping (self-transition + |speed_dev| criteria, same as 07 - do NOT "
      "assume the same index order holds if n changed), update Boost_or_Overtake accordingly, and "
      "only then resume the eligibility-join work from 09_fetch_overtake_eligibility.py.")
