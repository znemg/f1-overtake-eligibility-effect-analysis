# Prompt: v1 wrap-up — clean-up, overlap audit, tests, final diagnosis

Instructions for Claude Code working in `SportsAnalytics/f1/`. Read
`CLAUDE.md`, `migration_plan.md` and `FILE_INDEX.md` before starting.
Everything in `CLAUDE.md` still applies. Where this file is more specific,
this file wins.

**Goal:** leave v1 in a state that can be frozen (tag `v1-final`) and made
public. The repo should be clean, have no duplicated logic, be covered by
tests, and have one file that records every v1 result. The final write-up
and the GitHub push happen **after** this prompt and are not part of it.

---

## Hard rules

1. **No result may change.** The processed tables must stay identical to
   `_baseline/` (`SHA256SUMS`, `scripts/_check_equivalence.py`). The
   regression headline numbers must reproduce exactly, to the printed
   decimal.
2. **Never delete. Move to `_archive/`**, keeping the folder structure (same
   convention as the 2026-10 clean-up).
3. **One change per commit**, on a branch `v1-wrapup`. Don't push.
4. **Who runs what.** You may run `ruff`, `pytest`, import smoke tests and
   read-only inspection of `data/`. You may **not** run the numbered
   scripts, the notebook, or anything that writes to `data/`, `models/` or
   `reports/` (except the two reports this prompt asks you to write).
   Ivy runs those.
5. **Stop at every gate** and report in the format at the end of this
   file. Don't start the next phase until Ivy says go.
6. Flag anything involving unit or time conversions for Ivy to check by
   hand (see the sector-time bug in `CLAUDE.md`).

---

## Phase 0 — Scope decisions already made

- **`regulation.py` is dropped from v1.** No v1 result uses the C5.2.8
  deploy curves (the HMM and SoC lines are archived, and the regression
  doesn't touch them). Mark it in `migration_plan.md` as "moved to f1_v2".
  Leave `_archive/scripts/ers_state_labels.py` (`p_deploy_max_w()` + its
  test table) where it is. f1_v2 copies it.
- **HMM notebooks 03/04 are dropped.** The HMM layers are shelved (see
  `Phase 1 HMM results and decision to shelve.md`). They are mentioned in
  the final diagnosis, not rebuilt.
- **Open for Ivy to decide at Gate 1:** whether notebooks 00/01/02/05 from
  the migration plan are still wanted, or whether `06_v1_regression.ipynb`
  plus the final diagnosis file are enough for v1.

---

## Phase 1 — Inventory and overlap audit (read-only)

Write `reports/v1_cleanup_audit.md`. It has one table with a row per file in
`scripts/`, `src/f1energy/`, `notebooks/`, `reports/`, `data/raw/` and the
project root. Columns: file · what it does · read by / imported by · still
used by the v1 pipeline or regression? · proposed action (keep / merge /
archive / fix) · reason.

Then a second table: **duplicated or overlapping logic**, with file:line
references on both sides. Start from these known candidates, verify each
one, and add any others you find:

- `checks.check_sector_sum_vs_laptime()` vs. `cleaning.check_sector_sum()`
  + `cleaning.laptime_cross_check()`. Is this the same check twice?
- `scripts/09_fetch_overtake_eligibility.py` (old, OpenF1) vs.
  `scripts/07_overtake_eligibility.py` + `src/f1energy/eligibility.py`.
- HMM-era ad-hoc scripts: `test.py`, `state_distribution_all_zones.py`,
  `state_distribution+state_speed_trace.py`,
  `boost_overtake_distribution*.py`, `rain_in_laps.py`. Do they read
  archived outputs and still run at all?
- `scripts/_check_equivalence.py` and `_compare_eligibility_sources.py`:
  keep them as audit tools, or archive them once their gates are passed?
- Unused constants in `config.py` (`FAST_LAYER_*`, `SWEEP_*`,
  `PULSE_SELF_TRANSITION_PRIOR`, `RULE_FULL_THROTTLE_PCT` vs.
  `PEDAL_FULL_THROTTLE_PCT`): grep for every use.
- Inline code in `notebooks/06_v1_regression.ipynb` (variable construction,
  `run_fits`) that duplicates or should live in `src/f1energy/` next to
  `regression_checks.py`.
- `data/raw/openf1_intervals.parquet` (leftover, per `CLAUDE.md`).
- Stale text: the `pyproject.toml` description mentions HMM states;
  `FILE_INDEX.md` predates the `_archive/` move; `README.md` pipeline order.
- The eligibility round (Stage 2 round 7): `CLAUDE.md` says "awaiting its
  gate". Confirm whether it was passed (the regression uses its output),
  and say so in the audit.

**Gate 1:** Ivy approves or edits the proposed action for every row.

---

## Phase 2 — Clean-up (one commit per approved action)

For each approved action:

1. Make the change. Archive moves keep their path under `_archive/`.
   Merges keep one implementation and update every caller.
2. Self-check: `ruff check src scripts tests`, an import smoke test of every
   module in `src/f1energy/`, then `pytest` (from Phase 3, once it exists).
3. Commit with a message that names the audit row.

Also in this phase:

- If approved, move the regression's variable construction out of the
  notebook into `src/f1energy/regression.py` (e.g.
  `build_outcome_table(master, elig, tele, profile)`). Leave the notebook
  calling it. **Gate:** Ivy re-runs the notebook, and every printed
  estimate and CI is identical to the current output.
- Write `requirements.txt` with only the packages the pipeline and notebook
  import, pinned to the versions in `.venv` (`pip freeze`, filtered).
  Add `pytest` and `ruff` as dev dependencies in `pyproject.toml`.
- Update the `pyproject.toml` description, `README.md` (how to run 01→07,
  then the notebook, then `pytest`) and `FILE_INDEX.md`.
- After the clean-up commits, give Ivy the exact commands to re-run scripts
  01–04 and 07, and to run `shasum -c _baseline/processed/SHA256SUMS`.
  **Don't run them yourself.**

**Gate 2:** Ivy's re-run matches `_baseline/`, and the notebook numbers are
unchanged.

---

## Phase 3 — Tests for v1

Create `tests/` with `conftest.py` and pytest settings in `pyproject.toml`.
There are two kinds of test:

- **Unit tests** use small synthetic fixtures built in the test, and always
  run.
- **Data tests** read the real `data/processed/` files read-only. Mark them
  `@pytest.mark.data` and skip them if the files are missing, so the suite
  passes on a fresh clone.

Minimum set:

| File | Tests |
| --- | --- |
| `test_cleaning.py` | The sector-sum check **raises** on the nanosecond bug (float seconds passed through `pd.to_timedelta` without `unit='s'`). Filter polarity: `is_pit_lap` / `is_sc_period` / `is_incident_lap` True means bad. Weather join is backward, not nearest. Data: `sc_lap_window()` returns (6, 11); 791 clean laps out of 1040. |
| `test_features.py` | `resample_lap` gives a 5 m grid with monotonic distance and no NaN in continuous channels. `pedal_regime` labels synthetic samples correctly at the 98% throttle boundary. Data: `resampled_telemetry` has 844,187 rows and 791 laps. |
| `test_track.py` | Zones tile [0, 5412) with no gaps or overlaps. `get_zone` wraps modulo the lap length. Detection point is 5174.9 m. |
| `test_eligibility.py` | `parse_interval` on representative raw strings (gap, lapped, missing). `find_bracket_match` interpolates correctly on a synthetic pair, and falls back to nearest beyond `MAX_USABLE_BRACKET_GAP_S`. `fallback_correction` thresholds. Eligible iff gap < 1.0 s. Data: eligibility keys are unique and `check_eligibility_alignment` passes. |
| `test_regression_checks.py` | On synthetic data with a planted +5 km/h jump at margin 0, `mixed_jump` recovers it (CI covers 5). With no jump, the CI covers 0. `bandwidth_sweep` returns one row per bandwidth. `drop_one_driver` returns one row per driver. |
| `test_v1_results.py` (data) | Rebuild the analysis table and refit the pre-specified narrow-window model. Assert back_straight Vmax = +4.6 (1.4, 7.8) and top_straight = −0.7 (−4.3, 2.9) to the printed decimal. This is the regression lock: if it fails, a result changed. |

Self-check: run each new test file as it's written, then the full suite.
Never weaken, skip or delete a test to make it pass. If a test exposes a
real bug in v1 code, **stop and report it**. Don't fix it silently, because
a fix might change a result.

**Gate 3:** full suite green, with output pasted. Ivy reviews the test list.

---

## Phase 4 — Final diagnosis file

Write `reports/v1_final_diagnosis.md`: the single record of what v1 found
and how far each claim can be trusted. **Take every number from the source
output (notebook output cells, report files, script summaries), not from
`CLAUDE.md` or memory.** Cite the source next to each number (file + cell
or section). If a number in `CLAUDE.md` disagrees with the source, list the
mismatch at the top.

Sections:

1. **Question and answer in one paragraph.** Does Overtake eligibility
   change straight-line speed? Back straight: plausibly +3 to 5 km/h.
   Top straight: not established. Start straight: no jump detected.
2. **Data pipeline.** Sources, 1040 → 791 clean laps and why, SC window,
   weather/rain check, compounds, the 5 m grid, the sector-time bug and
   its guard.
3. **Track and rule encoding.** Zones (our labels, not official ones),
   lap length, 156 m start/finish offset (unresolved), Overtake mechanics,
   detection point (a placeholder).
4. **Eligibility reconstruction.** Method, match quality, FastF1 vs. OpenF1
   source comparison, known biases.
5. **Regression.** Pre-specified design (date, model, controls, windows),
   data checks, every results table (primary, secondary, SpeedST, the
   sensitivity runs marked exploratory), and how to read them.
6. **Limits and threats to validity**, ranked. Detection-point placement
   comes first, then clustering (about 20 drivers), the bandwidth
   dependence, and the fixed-distance braking bias.
7. **Lines tried and shelved.** HMM phase 1 and SoC reconstruction, one
   paragraph each, with links to their write-ups in `_archive/`.
8. **Not done** (residual plots, Part 2 lap time, detection-point
   sensitivity) and **what f1_v2 picks up** (the RD estimate as the
   validation target for the lap-time LP).

**Gate 4:** Ivy reviews the file.

---

## After this prompt (not part of it)

Final report → pre-push checks → push → tag `v1-final`. Pre-push checks for
later: no `/Users/...` paths (grep), no parquet or `_private/` in git,
TracingInsights publish permission confirmed, and a decision on what of
`CLAUDE.md` goes public.

---

## Report format at every gate

```
Phase N: <name>
Commits: <hash> <message>, ...
Static checks: ruff <pass/fail>, imports <pass/fail>
Tests: X passed, Y failed, Z skipped   (paste pytest output)
Needs your hand check: <units, distances, anything result-adjacent>
Commands for you to run: <exact commands, if any>
Waiting for: Gate N
```
