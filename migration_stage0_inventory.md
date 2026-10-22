# Migration Stage 0 — inventory (read-only)

Written 2026-10-12 for Gate 0 of `migration_plan.md`. Nothing was run or
changed to produce this; it comes from reading the code plus read-only
checks of files on disk. Library versions in `.venv`: hmmlearn 0.3.3,
scikit-learn 1.9.0, pandas 2.3.3, numpy 2.5.1, fastf1 3.8.3.

---

## 1. Per-file inventory

### `track_encoding.py` (330 lines) → `src/f1energy/track.py`
- **Functions:** `ZoneInfo`, `TrackProfile` (`__post_init__`, `get_zone`,
  `annotate_telemetry`, `validate_zone_table`, `validate_against_telemetry`),
  `load_corner_reference`, `export_zone_reference_csv`,
  `load_miami_2026_profile`. Ends with an `if __name__ == "__main__"` usage
  example that uses placeholder paths (`path/to/cor.json`).
- **Inputs/outputs:** none at import. The example block writes
  `miami_2026_zone_reference.csv`.
- **Hardcoded paths:** none (placeholders only).
- **Note:** zone `desc` strings are in Chinese. `annotate_telemetry` does not
  write `desc` into any table, so translating it would not change pipeline
  output. `state_distribution_all_zones.py` already carries an English copy
  (`ZONE_DESC_EN`).

### `01_fetch_fastf1.py` (174) → `scripts/01_fetch_data.py`
- **Blocks:** load session → results (+ DNF check) → race_control_messages →
  track_status → circuit info (+ cross-check vs `Miami_Race_cor.json`) →
  event info → write report. Helpers `s()`, `code()` build markdown.
- **Inputs:** FastF1 API, `data/raw/Miami_Race_cor.json`.
- **Outputs:** `data/raw/{session_results,race_control_messages,track_status}.csv`,
  `circuit_info_fastf1.json`, `event_info.json`, `reports/fastf1_api_pull_summary.md`.
- **Hardcoded:** `PROJECT_DIR`, `CACHE_DIR=~/Library/Caches/fastf1` (macOS-only path).

### `02_build_master_laps.py` (237) → `scripts/02` + `cleaning.py`
- **Blocks:** load raw CSVs → parse timedelta columns (Sector*Time excluded
  on purpose) → **sector-sum regression check (raises)** → LapTime cross-check
  → **backward weather `merge_asof` on LapStartTime, tol 90s** → SC windows
  from `track_status` (Status 4→1) → boolean flags (`is_green`, `is_pit_lap`,
  `is_accurate`, `is_deleted`, `is_sc_period` via `overlaps_sc`,
  `is_incident_lap` from a hand-written GAS/LAW dict) → `clean_pace_lap`,
  `clean_telemetry_lap` → save + report.
- **Inputs:** raw laps CSV, weather CSV, `track_status.csv`.
- **Outputs:** `laps_weather_merged.csv`, `master_laps_metadata.csv`,
  `reports/master_clean_lap_report.md`.
- **Hardcoded:** `PROJECT_DIR`; incident drivers GAS/LAW (data, belongs in config).

### `03_build_resampled_dataset.py` (125) → `scripts/03` + `features.py`
- **Blocks:** single loop over clean laps: read `{RACE_DIR}/{drv}/{lap}_tel.json`
  → monotonic-distance check → 5m grid → linear interp (speed, throttle, rpm,
  acc_x, acc_y) / step interp (gear, brake, drs) → `speed_delta`, `rpm_delta`,
  `gear_delta`, `acc_x_smooth` (3-tap) → `rule_state` (**throttle ≥ 99**) → concat, sort, save.
- **Inputs:** `master_laps_metadata.csv`, external telemetry JSON.
- **Output:** `resampled_telemetry.parquet`.
- **Hardcoded:** `PROJECT_DIR`, `RACE_DIR=/Users/.../2026/Miami Grand Prix/Race`.

### `06_build_behavior_covariates.py` (134) → `scripts/04` + `features.py`
- **Blocks:** argparse `--full-throttle-threshold` (default 98) →
  `pedal_regime` (braking > full > partial > coasting, with assert) →
  `annotate_telemetry` zone join (with assert) → **explicit LapNumber int64
  cast on both sides** → tyre join (row-count assert) → save.
- **Inputs:** `resampled_telemetry.parquet`, `master_laps_metadata.csv`, `track_encoding`.
- **Output:** `behavior_covariates.parquet`.
- **Hardcoded:** `sys.path.insert(0, "/Users/...")`, `PROJECT_DIR`.
- **Stale docstring:** still lists `overtake_detection_zone`/`overtake_activation_zone`;
  the real column is `near_overtake_detection_point`.

### `07_fit_fullthrottle_hmm.py` (342) → `scripts/05` + `hmm.py`
- **Blocks:** load → full_throttle subset → **`speed_baseline_5lap`** (per
  Driver×distance, shift(1).rolling(5, **min_periods=1**)) → deterministic
  Deploy-normal for `straight_mode==False` → HMM subset → `lengths` per
  (Driver, LapNumber) → StandardScaler on `[speed_dev, acc_x]` →
  **multi-seed fit loop** (seeds 0-4, hand-seeded `transmat_`, `init_params="mc"`)
  → state summary → **self-transition labeling** (pulse = lowest self-trans;
  of the rest, larger |speed_dev| = Superclip) → merge back → save.
- **Inputs:** `behavior_covariates.parquet`.
- **Outputs:** `fullthrottle_labeled.parquet`, `models/fullthrottle_hmm_n3{,_scaler,_state_labels}.joblib`.
- **Hardcoded:** `PROJECT_DIR`. **Seeds:** `random_state` 0-4.
- **Note:** `lengths` is per lap, so each sequence crosses the braking/coasting
  gaps inside a lap. The assert message says the opposite ("runs of
  consecutive samples... no cross-gap transitions"). The code is what produced
  the results; only the comment is wrong.

### `10_sweep_fullthrottle_hmm_states.py` (488) → `scripts/05 --sweep`
- **Blocks:** **re-builds 07's population and baseline by copy-paste** →
  `lap_phase` thirds → Stage 1: every n in **4-10** × seeds **0-19** → spread
  table → data-calibrated instability cutoff (10× median spread) → Stage 2 on
  stable n: BIC/AIC, emission table, confound checks (zone_name, lap_phase,
  Compound, Driver), run lengths, duplicate states → save stable models.
- **Functions:** `fit_fast_layer_one_seed`, `n_free_params`,
  `check_covariate_distribution`, `compute_run_lengths`.
- **Outputs:** `models/fullthrottle_hmm_sweep_n{N}.joblib`, `fullthrottle_hmm_sweep_scaler.joblib`.
- **Hardcoded:** `PROJECT_DIR`. **Seeds:** 0-19 per n.
- **Note:** the docstring says "n=2 through 6" but the code runs 4-10.
  `sweep_n2.joblib` (Aug 4) is from an older 2-6 local run. `n4…n10`
  (Aug 18) were NOT fitted on Colab (corrected at Gate 0); the full 4-10 ×
  20-seed sweep is too big to run.

### `colab/10_sweep_fullthrottle_hmm_states_colab.ipynb` → `_archive/`
Same logic as 10, Google Drive paths (`/content/drive/MyDrive/f1_sweep`).

### `08_fit_energy_ladder_hmm.py` (748) → `scripts/06` + `hmm.py`
- **Blocks:** load 3 inputs → **re-implements the clean-lap filter** (5
  columns + polarity) and asserts it equals `clean_telemetry_lap` →
  sector assignment from `SECTOR_BOUNDARIES_M` → `delta_throttle` (from 07's
  `speed_dev`) → `superclip_occupancy_frac` → `delta_t_sector`
  (rolling 5, **min_periods=5**, clean laps only) → `delta_v_trap` → assemble
  sector table → **save `energy_ladder_sector_obs.parquet` (before z-scoring)**
  → per-sector z-score → fit n=3-8 → per n: state table, confound checks
  (sector, Compound, Driver, Stint), run lengths, duplicate states → save
  models → summary table.
- **Functions:** `fit_slow_layer`, `n_free_params`, `check_covariate_distribution`,
  `compute_run_lengths` (the last three are near-copies of 10's).
- **Outputs:** `energy_ladder_sector_obs.parquet`, `energy_ladder_hmm_n{3..8}.joblib`,
  `energy_ladder_feature_scaler.joblib`.
- **Hardcoded:** `PROJECT_DIR`, `TRACK_LENGTH_M=5412.0`, `T8_DISTANCE_M`,
  `T16_DISTANCE_M` (copied by hand from cor.json), `SPEED_TRAP_SECTOR=3`.
- **Seeds:** 0-4 per n.
- **Note:** the saved parquet holds raw (non-z-scored) features, so the
  equivalence check on the table does not cover the z-scoring. The models do.

### `09_fetch_overtake_eligibility.py` (775) → fetch part to `01`, rest to `scripts/07` + `eligibility.py`
- **Functions:** `get_session_key` (OpenF1 network), `fetch_intervals`
  (OpenF1 network), `parse_interval_value`,
  `build_telemetry_crossing_time_lookup` (**FastF1 per-lap car_data, network
  or cache**), `find_bracket_match` (+ nested `nearest_neighbor_result`).
- **Blocks:** clean laps → OpenF1 fetch → driver-number check →
  **FastF1 `session.load(telemetry=True)`** → Position from `session.laps`
  (+ cross-check vs master) → crossing times (telemetry, else constant-speed
  formula) → formula-vs-telemetry diff → bias-correction decision → residual
  → per-driver matching loop (leader short-circuit, bracket, nearest) →
  high-error diagnosis → consecutive-run check → match-quality summary → save.
- **Output:** `overtake_eligibility.parquet`.
- **Hardcoded:** `PROJECT_DIR`, `CACHE_DIR` (macOS), `TRACK_LENGTH_M`,
  `OVERTAKE_DETECTION_POINT_M=5174.9` (copied from track_encoding),
  `MAX_USABLE_BRACKET_GAP_S=30`. Thresholds 0.5s / 0.3×std / 2.0s inline.

### `04_fit_hmm.py`, `05_finalize_hmm_and_label.py`, `models/branch1a_*`, `models/candidate_models/` → `_archive/`
- 04: argparse `n_components`, `n_restarts`, `--covariance-type`, `--min-covar`;
  seeds 0..n_restarts-1. 05: `sys.argv[1]`; hardcoded `CORNERS_PATH`
  to the external `corners.json`.
- `branch1a_hmm_fit_and_label.ipynb` in the mapping table no longer exists
  (removed in commit 9e83d33). Nothing to move.

### Ad-hoc scripts → notebooks
| Script | → | What it does | Hardcoded |
|---|---|---|---|
| `test.py` | nb 04 | Sector times + `delta_t_sector` for one `DRIVER`; **re-implements clean-lap filter a third time**; `SC_WINDOW=(6, 11)` | `PROJECT_DIR`, `DRIVER="NOR"` |
| `state_distribution+state_speed_trace.py` | nb 03 | acc_x scale check, back_straight distance-bin stacked bars (bins `range(1637, 3074, 100)` hardcoded), per-lap speed+state traces | `PROJECT_DIR` |
| `state_distribution_all_zones.py` | nb 03 | Same stacked bars for all 6 zones | `sys.path`, `PROJECT_DIR` |
| `boost_overtake_distribution.py` | nb 05 | Boost share per 100m bin | `sys.path`, `PROJECT_DIR` |
| `boost_overtake_distribution_by_lap.py` | nb 05 | Faceted by lap, split by eligibility (joins on `next_lap_number`); cumulative line chart; `SC` shading 6-11 hardcoded. Docstring says "every 5th lap", code uses `LAP_STEP = 2` | `sys.path`, `PROJECT_DIR` |
| `rain_in_laps.py` | nb 01 | Rainfall check (Chinese comments/prints) | `PROJECT_DIR` |

### `_archive/scripts/ers_state_labels.py` → `regulation.py` (extract only)
Take `p_deploy_max_w(v_kmh, mode)` (normal / overtake / race_sector, returns W)
and its unit test `_test_p_deploy_max_w()`. Leave everything else archived.
`TAPER_ONSET_KMH=290.0` is a derived intersection, not a constant to carry over.

---

## 2. Duplicated logic (each becomes one function in `src/`)

| Logic | Where it is today | Target |
|---|---|---|
| Clean-lap filter (5 flags + polarity) | 02 (defines), **08 (re-implements + asserts)**, **test.py (re-implements)**; 03/09 read the column | `cleaning.py` |
| Full-throttle population + `speed_baseline_5lap` + `speed_dev` | **07, 10, colab** (copy-paste) | `features.py` or `hmm.py` |
| Multi-seed GaussianHMM fit with hand-seeded `transmat_` | 07 (inline), 08 `fit_slow_layer`, 10 `fit_fast_layer_one_seed` (three different `transmat_` seeding shapes) | `hmm.py` (one fit function, seeding passed in) |
| `n_free_params` | 04, 08, 10 | `hmm.py` |
| `check_covariate_distribution`, `compute_run_lengths`, duplicate-state check | 08, 10 | `hmm.py` |
| "Lap groups contiguous" assert + `lengths` | 07, 10 | `hmm.py` |
| Distance-bin stacked bars | state_distribution ×2, boost_overtake ×2 | `plots.py` |
| Constants: track length, detection point, T8/T16, SC window, rolling 5 laps, 15pp threshold, 0.5 duplicate distance | 08, 09, test.py, boost_by_lap, track_encoding | `config.py` / `track.py` |

**Two thresholds that look duplicated but differ, and must stay different
for equivalence:** `rule_state` uses throttle ≥ **99** (03),
`pedal_regime` uses ≥ **98** (06). Rolling baselines use `min_periods=1`
(07/10) vs `min_periods=5` (08).

## 3. Random seeds

| Script | Seeds | Selection |
|---|---|---|
| 04 | 0..n_restarts-1 | best converged LL |
| 07 | 0-4 | best valid LL |
| 08 | 0-4, per n | best valid LL |
| 10 | 0-19, per n | best converged LL among stable n |

No other randomness (`StandardScaler`, merges and interpolation are deterministic).

## 4. Hardcoded paths to centralize in `config.py`

- `PROJECT_DIR = "/Users/zhangyimeng/SportsAnalytics/f1"` — every script.
- `sys.path.insert(0, "/Users/...")` — 06, state_distribution_all_zones, both boost scripts.
- `RACE_DIR` / `CORNERS_PATH` (external TracingInsights folder) — 03, 05 → `F1_TELEMETRY_DIR`.
- FastF1 cache `~/Library/Caches/fastf1` — 01, 09 (macOS-only) → suggest `F1_FASTF1_CACHE` with a project-local default.

---

## 5. Things to decide at Gate 0

1. **07 writes the HMM state into the wrong column.** `hmm_state` is
   created as all-NaN, and the later merge adds the real states as
   `hmm_state_hmm` (checked: `hmm_state` 0 non-null, `hmm_state_hmm`
   379,990 non-null). A clean refactor would naturally fix this and fail the
   equivalence check. **Suggestion:** reproduce it exactly, pass the check,
   then fix it as a separate, announced change with its own expected diff.
2. **The plan's "known exception" for 07 doesn't apply.** The output on disk
   (Jul 23 14:31) is newer than the code (Jul 23 12:41) and already uses
   `Boost_or_Overtake`; label map on disk is `{0: Boost_or_Overtake,
   1: Superclip, 2: Deploy-normal}`. Expect an exact match. CLAUDE.md's
   "07 needs a re-run" note is out of date.
3. **Old 09 needs more than OpenF1 from the network.** It also loads FastF1
   per-lap telemetry (`get_car_data().add_distance()`) and `session.laps`
   Position. For new 07 to be offline, `01_fetch_data.py` must also save
   per-clean-lap `(Driver, LapNumber, Date, Distance)` and the Position
   table to `data/raw/`. Suggest saving the raw car_data columns, not the
   computed crossing times, so all logic stays out of the fetch step.
4. **09's equivalence depends on the API returning the same data as on
   Aug 3.** If OpenF1 or FastF1 data changed since then, a diff would come
   from the data, not the code. Suggest: run old 09 once on the new raw
   dump as well, so new-vs-old code can be compared on identical inputs,
   separately from new-vs-`_baseline/`.
5. **The sweep baseline is not reproducible locally as-is.** `n4…n10`
   came from Colab (different machine, BLAS), so matching to 1e-6 is
   unlikely, and the sweep is the slowest step (7 n × 20 seeds). Suggest:
   compare `--sweep` against a fresh local run of old 10, not the Colab
   files; move `sweep_n2.joblib` (older range) to `_archive/`.
6. **Old diagnostics PNGs** aren't in the mapping table. Suggest: notebooks
   draw figures inline, all current `diagnostics/*.png` go to `_archive/`.
7. **`reports/state_decision_chat.md`** "stays private": it is not
   gitignored today. Suggest moving it to `_archive/`.
8. **Translate `track.py`'s Chinese zone `desc` to English** in Stage 1? It
   does not affect any pipeline table, only the re-exported zone CSV.
9. Stale comments/docstrings to fix while moving code (no behavior change):
   06's zone-column list, 08's "Overtake-boost候选" notes, 07's `lengths`
   comment, 10's "n=2 through 6", boost_by_lap's "every 5th lap".

---

## 6. Baseline snapshot command (Stage 0b — not run)

```bash
cd /Users/zhangyimeng/SportsAnalytics/f1
mkdir -p _baseline
cp -Rp data/processed models _baseline/
(cd _baseline && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 shasum -a 256) > _baseline/SHA256SUMS
grep -qx '_baseline/' .gitignore || echo '_baseline/' >> .gitignore
```

- `cp -Rp` keeps file timestamps, which several notes above rely on.
- `SHA256SUMS` lets you confirm later that the baseline itself was never touched:
  `cd _baseline && shasum -a 256 -c SHA256SUMS`.
- Size is about 280 MB, almost all parquet.

---

## 7. Gate 0 decisions (user, 2026-10-12)

| # | Decision | Done / when |
|---|---|---|
| 1 | `hmm_state` column bug: checked that no downstream script reads `hmm_state` or `hmm_state_hmm` (08 uses `behavior_label` + `speed_dev`; boost scripts use `behavior_label`). Refactor reproduces it exactly, re-run, then consider the fix as a separate change. | Check done 2026-10-12. Fix after Stage 2's 05 equivalence check. |
| 2 | Update CLAUDE.md's stale "07 needs a re-run" notes. | Done 2026-10-12 (6 places). |
| 3 | `01_fetch_data.py` saves the FastF1 telemetry 09 needs, **only the needed columns** (`Driver`, `LapNumber`, `Date`, `Distance`; Position table `Driver`, `LapNumber`, `Position`), as **parquet** in `data/raw/`. | Stage 2, script 01. |
| 4 | Re-run old 09 on the new raw download, then run new 07 (eligibility) on the same download, and compare those two. | Stage 2, scripts 01 + 07. |
| 5 | Sweep runs with smaller parameters: **n = 4-6, seeds 0-2**. New `05 --sweep` takes these as arguments; the comparison reference is old 10 run once with the same reduced range, not the n4-n10 files on disk. | Stage 2, script 05. |
| 6 | Move all `diagnostics/*.png` to `_archive/diagnostics/`. | Done 2026-10-12 (18 PNGs). The two v1 CSVs (`hmm_state_*.csv`) stay until the v1 archive move. |
| 7 | Move `reports/state_decision_chat.md` to a private, gitignored folder. | Done 2026-10-12: `_private/` (added to `.gitignore`). |
| 8 | Translate `track.py`'s zone `desc` to English. | Stage 1. |
| 9 | Fix stale comments/docstrings while moving code; behavior unchanged. | Stages 1-2. |

Outstanding before Stage 1: run the `_baseline/` snapshot command in §6
(not yet run — `_baseline/` does not exist).

## 8. Follow-up checks before Stage 1 (2026-10-12)

- **`state_decision_chat.md` git history:** never committed (`git log --all`
  on both paths is empty), so moving it to `_private/` is enough.
- **Known modeling issues** (07 per-lap `lengths` crossing gaps; `min_periods`
  1 vs 5; hmmlearn `converged` is True at the `n_iter` cap) added to
  CLAUDE.md under "Known modeling issues". Behavior unchanged in the refactor.
- **SC window:** 02's `is_sc_period` is time-based, so its lap range is
  **5-11** (10 drivers' lap 5 overlaps the SC deployment), while the
  hardcoded `(6, 11)` is the race leader's laps (LEC, `Position==1`, laps
  6-11). Refactor: `cleaning.py` gets one function that returns the SC lap
  window as the leader's `is_sc_period` laps, computed from
  `master_laps_metadata.csv`; notebooks use it instead of `(6, 11)`. It
  returns (6, 11) on current data, so the figures don't change.
- **Sweep provenance:** `n4…n10` were fitted locally by old 10 with its full
  config in one run (all written 2026-08-18 18:25:15-18; winning seeds 3, 1,
  6, 12, 15, 12, 5 — several above 4, so the 20-seed run; scaler identical to
  07's, 379,990 rows). Libraries in `.venv` were installed Jul 13-14 and
  haven't changed since.
- **Sweep check (recommended):** compare against `_baseline` directly, but
  refit only each n's recorded winning seed (`model.random_state`) with the
  new fit function: 7 single fits instead of 140. That checks
  "same seed → same LL (1e-6) and same parameters" against the real
  artifacts. The multi-seed selection and stability-cutoff logic, which a
  single-seed refit doesn't exercise, is checked on the reduced run
  (n=4-6, seeds 0-2): old 10 vs. new `05 --sweep`, same inputs.

## 9. Post-migration change queue (decided during the migration, applied after it)

| Change | Why it waits | Decided |
|---|---|---|
| Fix `hmm_state` / `hmm_state_hmm` column (07) | changes a saved table | 2026-10-12 |
| Convergence check: require `monitor_.iter < n_iter` | changes which seeds are valid | 2026-10-12 |
| Drop the 7 weather columns + `laps_weather_merged.csv`; keep a per-lap binary rain flag (read with `Compound`) | changes two saved tables | 2026-10-12 |

## 10. Change of plan: gap source switched to FastF1 (user, 2026-10-16)

Supersedes Gate 0 decision 4 and the OpenF1 part of decision 3.

- `01_fetch_data.py` no longer calls OpenF1. It saves
  `fastf1_interval_stream.parquet` (`SessionTime`, `DriverNumber`,
  `IntervalToPositionAhead` as raw text) from `fastf1.api.timing_data()`,
  and `fastf1_lap_car_data.parquet` now carries `SessionTime` instead of
  `Date`, so crossing times and gaps share one clock.
- Checked before switching (read-only, from the local cache, offline): the
  car data `SessionTime` falls inside each lap's `LapStartTime`-`Time`
  window; non-leaders get ~25 interval updates per lap (~3.6 s apart);
  non-numeric values are `"LAP n"` (leader) and `"1L"`/`"2L"`/`"48L"`
  (lapped). Dry run of the new fetch functions: positions 1040 rows,
  interval stream 26,038 rows, car data 385,514 samples over all 1040 laps,
  parquet round-trip exact.
- **Consequence for the eligibility round:** `overtake_eligibility.parquet`
  is expected to differ from `_baseline/`. That round is a source
  comparison, not an equivalence check: new 07 (FastF1 gaps) vs. old 09
  (OpenF1, live re-run, saved to `_rerun/`) on the same laps — report how
  many laps change eligibility and whether they sit near the 1.0 s
  threshold. The rest of the eligibility logic (crossing-time
  interpolation, fallback formula, bracket interpolation, leader
  short-circuit) is carried over unchanged, now on session time.
