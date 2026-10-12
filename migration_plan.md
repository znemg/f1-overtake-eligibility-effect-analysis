# Migration plan — scripts → `src/` + clean scripts + notebooks

Goal: a public-ready repo where anyone can (1) run the pipeline in order
and (2) read the notebooks to understand what each step does and why.

**Hard rule: this refactor must not change any result.** Every new script
is checked against a frozen copy of the old outputs before moving on.

Working rules from CLAUDE.md still apply. Write code, explain it, and stop;
I run everything myself. Proceed one stage at a time, and wait for my
go-ahead at each gate.

---

## Target structure

```
f1/
├── src/f1energy/
│   ├── config.py        paths + constants (no hardcoded /Users/... anywhere)
│   ├── track.py         ← track_encoding.py (moved, logic unchanged)
│   ├── regulation.py    ← C5.2.7/C5.2.8 deploy-limit functions only, extracted
│   │                      from _archive/scripts/ers_state_labels.py
│   ├── cleaning.py      ← clean-lap flags, backward weather join, sector-sum check (from 02)
│   ├── features.py      ← resampling + engineered features (03), pedal_regime + covariates (06)
│   ├── hmm.py           ← shared HMM helpers from 07/08/10: multi-seed fit, sweep,
│   │                      confound / run-length / duplicate-state diagnostics,
│   │                      self-transition-based labeling
│   ├── eligibility.py   ← interval matching + bracket interpolation + leader short-circuit (09)
│   └── plots.py         ← track-map plot + stacked state-distribution helpers, if
│                           the same plotting code appears in 2+ notebooks
├── scripts/
│   ├── 01_fetch_data.py            ← old 01 + the OpenF1 /intervals download from old 09
│   ├── 02_build_clean_laps.py      ← old 02
│   ├── 03_resample_telemetry.py    ← old 03
│   ├── 04_build_covariates.py      ← old 06
│   ├── 05_fit_fast_layer.py        ← old 07 + old 10 behind a --sweep flag
│   ├── 06_fit_slow_layer.py        ← old 08
│   └── 07_overtake_eligibility.py  ← old 09 matching logic (offline, reads raw dump)
├── notebooks/
│   ├── 00_overview.ipynb
│   ├── 01_data_cleaning.ipynb
│   ├── 02_track_and_rules.ipynb
│   ├── 03_fast_layer.ipynb
│   ├── 04_slow_layer.ipynb
│   └── 05_overtake_eligibility.ipynb
├── data/raw/  data/processed/  models/
├── requirements.txt
└── README.md
```

Design decision: **all network access lives in `01_fetch_data.py`.**
After step 01, the whole pipeline and every notebook run offline.

---

## Old → new mapping

| Old file | Goes to | Notes |
|---|---|---|
| `track_encoding.py` | `src/f1energy/track.py` | Move; update imports. |
| `01_fetch_fastf1.py` | `scripts/01_fetch_data.py` | Add the OpenF1 raw download (saved to `data/raw/`). |
| `02_build_master_laps.py` | `scripts/02` + `cleaning.py` | Keep the sector-sum regression check as a raising assert. |
| `03_build_resampled_dataset.py` | `scripts/03` + `features.py` | |
| `06_build_behavior_covariates.py` | `scripts/04` + `features.py` | Keep the LapNumber dtype fix explicit. |
| `07_fit_fullthrottle_hmm.py` | `scripts/05` + `hmm.py` | |
| `10_sweep_fullthrottle_hmm_states.py` | `scripts/05 --sweep` | |
| `colab/10_..._colab.ipynb` | `_archive/` | Replaced by `--sweep`. |
| `08_fit_energy_ladder_hmm.py` | `scripts/06` + `hmm.py` | Clean-lap filter must call `cleaning.py`, not a private copy. |
| `09_fetch_overtake_eligibility.py` | `scripts/07` + `eligibility.py` | Fetch part moves to 01. |
| `04_fit_hmm.py`, `05_finalize_hmm_and_label.py`, `branch1a_hmm_fit_and_label.ipynb`, `models/branch1a_*`, `models/candidate_models/` | `_archive/` | v1 flat HMM; mentioned only in `00_overview`. |
| `test.py` | notebook 04 | SC-contamination diagnosis. |
| `state_distribution+state_speed_trace.py`, `state_distribution_all_zones.py` | notebook 03 | State-ID diagnostic. |
| `boost_overtake_distribution*.py` | notebook 05 | |
| `rain_in_laps.py` | notebook 01 | |
| `reports/*.md` | absorbed into notebook markdown, then `_archive/` | `state_decision_chat.md` stays private. |
| `miami_2026_zone_reference.csv` (stale) | regenerate via `track.py` in notebook 02 | |

---

## Notebook contents

Each notebook follows the same rhythm per section:
**Question → Method → Result (figure/table) → Decision.**
Notebooks only **read** from `data/processed/` and `models/`. They never
write files that a script depends on, and they never fit a model that
takes more than about a minute. They must pass Restart & Run All.

- **00_overview** — research question, data sources, pipeline diagram,
  how to run (`pip install -r requirements.txt`, then scripts 01→07), and
  "What we tried and moved on from" (v1 flat HMM; SoC reconstruction,
  in 3-5 sentences).
- **01_data_cleaning** — SC window from two sources, clean-lap filter
  (791 laps), backward vs nearest weather join, sector-time dtype bug and
  its guard, rain check.
- **02_track_and_rules** — 6 power zones on the track map, C5.2.8 deploy
  curves plotted vs speed, Overtake Mode mechanics (detection point,
  following-lap eligibility), re-exported zone table.
- **03_fast_layer** — pedal_regime distribution, why the HMM runs only on
  full_throttle & straight_mode, 3-state result, state-ID diagnostic
  (distance-binned + per-lap speed traces), sweep BIC table.
- **04_slow_layer** — SC baseline contamination (before/after),
  per-sector z-scoring (before/after), n=3–8 sweep with confound /
  run-length / seed-spread diagnostics, n=4 adopted. Ends with an open
  item: semantic labels not yet assigned.
- **05_overtake_eligibility** — matching approach, match-quality
  distribution, Boost_or_Overtake usage split by eligibility.

---

## Code style

- Minimal: no dead code, no commented-out blocks, no unused imports.
- Every function has a one-line docstring that states the **units** of its
  inputs and outputs (m, km/h, kW, s).
- Constants live in `config.py` and carry their source (FIA article,
  fact sheet) in a comment.
- Scripts are thin: parse args → call `src` functions → write outputs →
  print a 5-10 line summary.
- `config.py` reads the external TracingInsights folder from an
  environment variable (`F1_TELEMETRY_DIR`), with a documented default.

---

## Stages and gates

### Stage 0 — Inventory + baseline snapshot (read-only, plus one copy)

a. For every file in the mapping table, list its functions and top-level
   blocks, inputs, outputs, and hardcoded paths. Flag logic that is
   **duplicated** across scripts (for example, the clean-lap filter
   re-implemented in 08) and any random seeds used.
b. Give me a command (do not run it) that copies `data/processed/` and
   `models/` to `_baseline/` (gitignored). This frozen copy is the
   reference for every equivalence check.

**Gate 0:** I review the inventory and confirm or adjust the mapping.

### Stage 1 — `config.py` + `track.py`

Move `track_encoding.py` and centralize paths. No logic changes.

**Gate 1:** the old scripts still run with the new imports.

### Stage 2 — `src/` modules + scripts 01→07, one script per round

After each script, write a check script (`scripts/_check_equivalence.py`,
not part of the pipeline) that compares the new output with `_baseline/`:

- **Tables:** same shape and columns, `assert_frame_equal` with float
  tolerance 1e-9.
- **HMMs:** same seeds give the same log-likelihood (to 1e-6) and identical
  per-state label counts.
- **Known exception:** if old 07's output on disk predates its last code
  fix, a difference here is expected. Report it, don't silently accept it.

**Gate 2 (per script):** the equivalence check passes, or every
difference is explained.

### Stage 3 — Notebooks 00→05, one per round

**Gate 3:** Restart & Run All passes, runtime is under a few minutes,
and there are no writes to `data/processed/` or `models/`.

### Stage 4 — Repo surface

`requirements.txt` (pinned versions), a `README.md` that follows the
pipeline order, `.gitignore` updated (`_archive/`, `_baseline/`), and
updated CLAUDE.md file inventory plus FILE_INDEX with an old→new
numbering table.

**Not in this stage:** deciding whether TracingInsights data may be
published, and how much of CLAUDE.md goes public. I'll handle those.
