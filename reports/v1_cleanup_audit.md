# v1 clean-up audit

Phase 1 of `prompt_v1_wrapup.md`. Read-only: nothing was moved, merged or deleted to produce this file. Written 2026-12-03 on branch `v1-wrapup` (from `d893c84`).

**Rules used to propose actions**
- Where two files do the same job, the one built in or after the migration (`src/f1energy/*`, scripts 01-04 and 07) is the canonical one. The old one is archived or merged into it.
- All reusable methods belong under `src/f1energy/`. Scripts only call them.
- Nothing is deleted. Archive moves keep the folder path under `_archive/`.
- Result-affecting changes need a check before and after (see "Equivalence cover" at the end).

**Checks run (read-only):** `ruff check src scripts` finds 29 issues (26 auto-fixable). Import smoke test of all 8 modules in `src/f1energy/` passes. No `/Users/...` path remains in code (only in a comment in `migration_plan.md`). `ruff` 0.17.6 and `pytest` 9.2.0 were installed into `.venv`.

---

## Table 1: every file

Action key: **keep**, **merge** (one implementation survives), **archive** (move to `_archive/`), **fix** (edit in place).

### Project root

| File | What it does | Read by / imported by | Used by v1? | Action | Reason |
|---|---|---|---|---|---|
| `.gitignore` | Ignore rules | git | n/a | fix | Add `*.egg-info/`. |
| `CLAUDE.md` | Working record, decisions, results | read at session start | record | fix | Several sections are stale (analysis order, "awaiting its gate", HMM branches). Decide at Gate 4 what goes public. |
| `FILE_INDEX.md` | Per-file provenance table | nothing | no | fix | Snapshot of 2026-10-11, names pre-migration scripts and `track_encoding.py`. Rewrite for the current layout. |
| `README.md` | Public summary, results, how to reproduce | people | yes | fix | Add `requirements.txt`, tests and (after wrap-up) the final run order. |
| `Phase 1 HMM results and decision to shelve.md` | Why the HMM was shelved | linked from README | record | keep | Cited by the final diagnosis. |
| `migration_plan.md` | Refactor plan | nothing | record | keep | Phase 0 edit done. Still lists `hmm.py`, `plots.py`, scripts 05/06 and notebooks 00-05 that will not exist; mark them (see Gate 1 question). |
| `migration_stage0_inventory.md` | Stage 0 audit of old scripts | nothing | record | keep | Historical. Archive after Gate 4 if not wanted public. |
| `prompt_v1_wrapup.md` | This wrap-up's instructions | nothing | no | keep | Archive after Gate 4. |
| `pyproject.toml` | Package metadata | pip | yes | fix | Description still says "HMM behavior states". Add dev dependencies, pytest settings and a pinned `[tool.ruff]`. |
| `colab/10_sweep_fullthrottle_hmm_states_colab.ipynb` | Colab copy of the HMM state-count sweep | nothing | no | archive | HMM shelved. The migration plan already says "→ `_archive/`". |
| `diagnostics/`, `models/` | Empty folders, untracked | nothing | no | keep | Empty and invisible to git. Remove later if you want (nothing to archive). |
| `_archive/`, `_baseline/`, `_rerun/`, `_private/` | Local only, git-ignored | `_baseline/` by `_check_equivalence.py`; `_rerun/` by `_compare_eligibility_sources.py` | no | keep | Safety copies and restore points. |

### `scripts/`

| File | What it does | Read by | Used by v1? | Action | Reason |
|---|---|---|---|---|---|
| `01_fetch_data.py` (56 lines) | FastF1 download, the only network step | pipeline | yes | keep | Thin; logic in `fetch.py`. |
| `02_build_clean_laps.py` (51) | Weather join, clean-lap flags | pipeline | yes | keep | Thin; logic in `cleaning.py`. Writes `laps_weather_merged.csv`, which nothing reads (queued for removal after migration, per `CLAUDE.md`). |
| `03_resample_telemetry.py` (38) | 5 m grid, features | pipeline | yes | keep | Thin; logic in `features.py`. |
| `04_build_covariates.py` (58) | `pedal_regime`, zone join, tyre covariates | nothing downstream | **no** | keep (decision) | Only the shelved HMM consumed it. Recommend keeping for `f1_v2` (zones and pedal regime are reusable). Your call at Gate 1. |
| `07_overtake_eligibility.py` (178) | Builds the eligibility table | the regression | yes | fix | Contains the matching loop, leader short-circuit and quality summary inline. Move the methods into `eligibility.py`; script becomes a thin caller (row 2.2 below). |
| `09_fetch_overtake_eligibility.py` (776) | Old OpenF1 version of the same step | nothing | no | archive | Superseded by `07` + `eligibility.py` + `01`. Needs the network, still calls OpenF1. The comparison script reads a saved `_rerun/` copy, not this file. |
| `_check_equivalence.py` (58) | Compare `data/processed/` to `_baseline/` | you, by hand | audit tool | keep until Gate 2 | Needed for Gate 2; archive afterwards. |
| `_compare_eligibility_sources.py` (60) | OpenF1 vs FastF1 eligibility comparison | you, by hand | audit tool | keep until result recorded | See row 11 in Table 2; archive once its outcome is in the final diagnosis. |
| `boost_overtake_distribution.py` (88) | Boost usage by distance bin | nothing | no | archive | Reads `fullthrottle_labeled.parquet` (HMM output, now in `_archive/`); fails at the first read. |
| `boost_overtake_distribution_by_lap.py` (197) | Same, per lap | nothing | no | archive | Same input; same failure. |
| `state_distribution+state_speed_trace.py` (73) | HMM state diagnostics | nothing | no | archive | Same input; same failure. |
| `state_distribution_all_zones.py` (77) | HMM state chart, all zones | nothing | no | archive | Same input; same failure. |
| `test.py` (111) | Sector-time diagnosis, one driver | nothing | no | archive | Reads `energy_ladder_sector_obs.parquet` (HMM slow layer, archived). Re-implements the clean-lap filter a third time. Confusing name beside the new `tests/`. |
| `rain_in_laps.py` (45) | One-off rain check | nothing | no | archive | Still runs, but a one-off. Its finding (rain flag on 0 of 1040 laps) goes in the final diagnosis, section 2. |

### `src/f1energy/`

| File | What it does | Imported by | Used by v1? | Action | Reason |
|---|---|---|---|---|---|
| `config.py` | Paths and constants | everything | yes | fix | 12 constants have no user (Table 2, row 7). |
| `track.py` | Zones, corners, detection point | notebook, 07 | yes | keep | `export_zone_reference_csv` has no caller; keep as public API. |
| `cleaning.py` | Clean-lap flags, sector guard, SC window | 02 | yes | keep | Canonical for the sector check (Table 2, row 1). |
| `features.py` | Resampling, `rule_state`, `pedal_regime`, tyre join | 03, 04 | yes | keep | |
| `fetch.py` | FastF1 pulls | 01 | yes | fix | `fetch.py:67` skips laps whose car data fails to load with a bare `except` and no message. Log how many are skipped. Behaviour otherwise unchanged. |
| `eligibility.py` | Interval parsing and matching | 07 | yes | keep | Will absorb the loop now in 07. |
| `checks.py` | Sanity checks for the regression tables | notebook | yes | merge | Its sector check duplicates `cleaning.py` (Table 2, row 1). Other four checks are unique and stay. 5 ruff issues (unused `noqa` comments). |
| `regression_checks.py` | RD robustness helpers | notebook | yes | keep | Becomes the companion to the new `regression.py`. |
| `regression.py` | **Does not exist yet** | notebook (planned) | yes | create | Phase 2: outcome-table construction and model fitting move here (Table 2, row 8). |
| `__init__.py` | Package marker | | | keep | |
| `src/f1energy.egg-info/` (4 files, tracked) | Build metadata | nothing | no | fix | Generated by `pip install -e .`; untrack with `git rm --cached` and git-ignore. |

### `notebooks/`

| File | What it does | Used by v1? | Action | Reason |
|---|---|---|---|---|
| `06_v1_regression.ipynb` | The analysis and its interpretation | yes | fix | Inline construction code moves to `regression.py` (Table 2, row 8). Numbers must not change. |
| 00, 01, 02, 05 (planned, not written) | Overview, cleaning, track/rules, eligibility notebooks | | decision | **Gate 1 question.** Recommend skipping them: the final diagnosis file covers the same ground (pipeline, track and rules, eligibility). 03/04 are dropped. |

### `reports/` (all tracked, all written by old scripts)

| File | What it records | Used by v1? | Action | Reason |
|---|---|---|---|---|
| `data_inventory.md`, `data_qc_summary.md` | Raw CSV inventory and QC (Jul 8) | record | keep until Phase 4 | Sources for final diagnosis section 2. |
| `data_merge_and_join_qc.md`, `weather_join_fix_report.md` | Weather-join error and fix | record | keep until Phase 4 | Same. |
| `fastf1_api_pull_summary.md` | First FastF1 pull (Jul 14) | record | keep until Phase 4 | Same; predates the new `01_fetch_data.py`. |
| `master_clean_lap_report.md` | Sector check and weather merge output | record | keep until Phase 4 | `02` no longer writes it. |

Proposal: after the final diagnosis cites them, archive all six in one commit (the migration plan always intended this).

### `data/raw/` and `data/processed/`

| File | Producer | Read by | Action | Reason |
|---|---|---|---|---|
| `2026-Miami Grand Prix-Race.csv`, `...-weather.csv` | TracingInsights export | 02 | keep | Primary inputs. Publication permission still to be confirmed (post-prompt). |
| `session_results.csv`, `circuit_info_fastf1.json`, `event_info.json` | 01 | nothing downstream | keep | Raw record of the FastF1 pull; not used by any v1 step. |
| `race_control_messages.csv` | 01 | named in `config.py` comments only | keep | Record of the SC period and incidents. |
| `track_status.csv` | 01 | 02 | keep | |
| `fastf1_lap_car_data.parquet`, `fastf1_lap_positions.parquet`, `fastf1_interval_stream.parquet` | 01 | 07 | keep | Git-ignored. |
| `Miami_Race_cor.json` | manual download | **nothing** | archive | Only the old `01_fetch_fastf1.py` cross-check read it. The new 01 does not. Tracked in git. |
| `openf1_intervals.parquet` | old OpenF1 fetch | nothing | archive | Leftover, per `CLAUDE.md`. Git-ignored. |
| `data/processed/master_laps_metadata.csv` | 02 | 03, 04, 07, notebook | keep | |
| `data/processed/laps_weather_merged.csv` | 02 | nothing | keep for now | Removal is already a queued, separate change; not part of this wrap-up. |
| `data/processed/resampled_telemetry.parquet` | 03 | notebook | keep | |
| `data/processed/behavior_covariates.parquet` | 04 | nothing | keep | Follows the decision on 04. |
| `data/processed/overtake_eligibility.parquet` | 07 | notebook | keep | Not in `_baseline/` (see "Equivalence cover"). |

---

## Table 2: duplicated or overlapping logic

| # | Logic | Location A | Location B | Verified difference | Proposed action |
|---|---|---|---|---|---|
| 1 | Sector-time unit guard | `checks.py:18` `check_sector_sum_vs_laptime` (sector sum vs `LapTime_in_seconds`) | `cleaning.py:40` `check_sector_sum` (sum vs `laptime_sum_sectortimes`) and `cleaning.py:55` `laptime_cross_check` (`LapTime_in_seconds` vs `laptime_sum_sectortimes`, informational) | Same intent, different reference column. Together the two `cleaning.py` functions give the same coverage, because `laptime_sum_sectortimes` sits in the raw export. Message text differs. Both pass on the data. Row counts differ: `cleaning.check_sector_sum` compares 1016 rows; `checks` compares 1011, because 5 laps have a sector sum but no `LapTime_in_seconds` (checked read-only against `master_laps_metadata.csv`). Merging therefore loses nothing: `laptime_cross_check` covers `LapTime_in_seconds` where it exists. | **Merge into `cleaning.py`.** Remove the `checks.py` version. The notebook calls `cleaning.check_sector_sum` and `laptime_cross_check`. Keep a test that fails on the nanosecond bug. |
| 2 | Interval parsing and matching | `scripts/09...py:250` `parse_interval_value`, `:271` crossing-time lookup, `:324` `find_bracket_match`, `:195` `MAX_USABLE_BRACKET_GAP_S`, `:186-187` hard-coded track length and detection point | `eligibility.py:13`, `:35`, `:66`; `config.py:83`; `track.py` profile | New version uses FastF1 text values and session seconds. Documented behaviour changes: `LAP n` marker on a non-leader counts as not eligible; `+1 LAP` handling. 09 hard-codes the two track constants a second time. | **Canonical: `eligibility.py`.** Archive 09. |
| 3 | Eligibility build loop inline in a script | `scripts/07_overtake_eligibility.py` (leader short-circuit, per-driver matching, quality summary, about 120 lines) | none (not yet in `src/`) | Scripts 01-04 are 38-58 lines and only call `f1energy`. 07 is the exception. | **Move to `eligibility.py`** (`build_eligibility_table`), 07 becomes a thin caller. |
| 4 | Clean-lap filter re-implemented | `cleaning.py` `add_clean_lap_flags` | `scripts/test.py` (and the archived HMM slow layer, which is already out) | The copy in `test.py` is the old, separate one. | Archive `test.py`. |
| 5 | HMM-era ad-hoc scripts | `scripts/boost_overtake_distribution.py`, `..._by_lap.py`, `state_distribution+state_speed_trace.py`, `state_distribution_all_zones.py`, `test.py` | `data/processed/fullthrottle_labeled.parquet`, `energy_ladder_sector_obs.parquet` | Neither input exists in `data/processed/` (they are in `_archive/` and `_baseline/`), so each fails at its first read. Not run, only inspected. | Archive all five. |
| 6 | One-off rain check | `scripts/rain_in_laps.py` | `CLAUDE.md` notes the same finding | Still runs. | Archive; record the finding in the final diagnosis. |
| 7 | Unused constants | `config.py:71-74` `FAST_LAYER_N_COMPONENTS`, `FAST_LAYER_ROLLING_LAPS`, `FAST_LAYER_N_RESTARTS`, `PULSE_SELF_TRANSITION_PRIOR`; `config.py:76-79` `SWEEP_N_MIN`, `SWEEP_N_MAX`, `SWEEP_N_RESTARTS`, `SWEEP_COVARIATE_DEVIATION_PCT`, `SWEEP_DUPLICATE_STATE_DISTANCE`; `config.py:9-11` `MODELS_DIR`, `REPORTS_DIR`, `DIAGNOSTICS_DIR` | grep over `scripts/`, `src/`, `notebooks/`: no user for the first nine; `DIAGNOSTICS_DIR` only in `test.py`; the other two none | Only the archived HMM scripts used the first nine, and those are already out. | Move the nine HMM constants to `_archive/` (with a note) and remove them from `config.py`. Remove the three unused dirs. |
| 8 | Notebook inline analysis code | `06_v1_regression.ipynb`: cell 7 (outcome table), cell 9 (straight windows, Vmax, fixed-distance speed, braking flag), cell 21 (`run_fits`), cells 38-46 (second per-straight Vmax computation, summary tables, three-straight fits) | `regression_checks.py` | `ZONES` (cell 9) and `STRAIGHTS` (cell 38) are both built from `profile.power_zones`. Vmax per straight is computed twice with the same definition (cells 9 and 38). | **Create `regression.py`** with `build_outcome_table`, `straight_outcomes` (all three straights, one implementation), `run_fits`, `summarize_by_eligibility`. Notebook calls them; plots stay in the notebook. Needs your approval and the re-run gate. |
| 9 | Throttle thresholds 99 vs 98 | `config.py:64` `RULE_FULL_THROTTLE_PCT`, used by 03 | `config.py:68` `PEDAL_FULL_THROTTLE_PCT`, used by 04 | Intentional and both documented in `config.py`. Not a duplicate. | Keep both; add a test that pins the difference. |
| 10 | Duplicate-key check | `checks.py:76` `check_no_duplicates` (called inside `check_eligibility_alignment` and the notebook) | pandas `duplicated` inline elsewhere | No second copy found. | Keep. |
| 11 | Eligibility round gate | `CLAUDE.md` says "awaiting its gate" | `data/processed/overtake_eligibility.parquet` (regenerated 2026-11-30, used by the regression); `_rerun/overtake_eligibility_old09.parquet` exists | **I can find no record of the OpenF1-vs-FastF1 comparison having been run or its outcome.** The table is clearly in use, but the gate is not recorded as passed. | **Question for you.** If it passed, give me the outcome and I record it. If not, run `scripts/_compare_eligibility_sources.py` (read-only) before the final diagnosis section 4. |
| 12 | Silent lap skipping in the FastF1 pull | `fetch.py:67` | none | Bare `except Exception: continue` drops laps with no message. Not a duplicate, a hazard found while auditing. | Log the count (no change to results). |
| 13 | Stale text | `pyproject.toml` description (HMM); `FILE_INDEX.md` (2026-10-11); `README.md` run order; `migration_plan.md` (`hmm.py`, `plots.py`, scripts 05/06); `CLAUDE.md` "Current state" | | | Update in Phase 2 (pyproject, README, FILE_INDEX); mark in `migration_plan.md`; `CLAUDE.md` at the end. |

### Lint findings (29, from `ruff check src scripts`)

| Where | Findings |
|---|---|
| `scripts/09...py` | 9 (unused import, f-strings): archived anyway. |
| `src/f1energy/checks.py` | 5 (all unused `noqa: E712` comments). |
| Other scripts | 1 each (import order or f-string) in 02, 03, 07, boost x2, state x2, test; 3 in `rain_in_laps.py`; 2 in `_compare_eligibility_sources.py`. |
| `src/f1energy/fetch.py` | 2 (blind except, try-except-continue), see row 12. |

No ruff configuration exists in the repo, and the rule set in use comes from outside it (it flags security and blind-except rules, not just ruff's defaults). Phase 2 should pin the rules in `pyproject.toml` so results are repeatable.

---

## Equivalence cover for the proposed changes

- **Archive moves and doc edits:** no result can change.
- **Merge row 1, constants row 7:** `02` and `03` outputs must match `_baseline/`.
- **Rows 3 and 8 (moving code into `eligibility.py` and `regression.py`):** these touch code that produces results.
  - **Eligibility:** `data/processed/overtake_eligibility.parquet` is **not in `_baseline/`** because its source changed in the migration, so nothing currently guards it. Before row 3, take a checksum and a copy of the current file (you run it), then compare after.
  - **Regression:** the notebook's printed estimates are the lock (Gate 2).
- **Checksum file location:** the prompt says `_baseline/processed/SHA256SUMS`; the file is at `_baseline/SHA256SUMS`. The commands I give you will use that path.

## Questions for Gate 1

1. Approve, edit or reject each proposed action above.
2. Notebooks 00/01/02/05: skip them (my recommendation) or write them?
3. Script `04_build_covariates.py`: keep for `f1_v2` (my recommendation) or archive?
4. Eligibility round gate (row 11): passed? With what outcome?
5. Archive the six `reports/*.md` files after the final diagnosis cites them?


## answers for gate 1

1. approve all the listed actions for each file
2. skip notebooks 00/01/02/05
3. keep script `04_build_covariates.py`. in the future i might comeback and use it for analysis
4. it passed. 
5. yes archive them after the final diagnosis cites them. 