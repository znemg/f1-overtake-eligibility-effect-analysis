# File Index — hierarchy, provenance, and use of every project file

Snapshot as of **2026-10-11**. For each file: which program produced it, what
it is / what it tells you, and its key output. Excludes `.venv/`,
`__pycache__/`, `.DS_Store`. Update this file whenever a script's outputs
change or a file is added/removed (CLAUDE.md's own file inventory is older
and does not yet list 09-14, `ers_state_labels.py`, or the SoC outputs).

## Project journey (how the pieces connect)

```
Tasks 1-4  data QC -> weather join -> FastF1 pull -> clean-lap table (791 laps)
   │          01, 02, 03
   ├── Branch 1a v1 (ARCHIVED): flat n=6 HMM ............ 04, 05
   ├── Layer 0: track_encoding.py (6 power zones, detection point)
   ├── Branch 1a v2 (ACTIVE):
   │      06 covariates -> 07 fast layer (3-state) -> 08 slow layer (n=4 adopted)
   │      09 Overtake-eligibility approximation (fills the Boost/Overtake data gap)
   │      10 fast-layer state-count sweep (+ colab twin)
   └── SoC reconstruction side-track (Mercedes-PU teams):
          ers_state_labels.py (library) -> 12 -> 13, 14 plots
          -> deploy-curve fix (prompt_deploy_curve_fix.md)
          -> Branch 5 pivot to wheel-torque power (no script yet)
```

Data lineage:

```
raw laps/weather CSV + track_status ─02─> master_laps_metadata.csv
external {Driver}/{lap}_tel.json ─03─> resampled_telemetry.parquet
      ├─05─> branch1a_state_labeled_telemetry.parquet   (archived)
      └─06─> behavior_covariates.parquet
                 └─07─> fullthrottle_labeled.parquet
                            └─08─> energy_ladder_sector_obs.parquet
OpenF1 /intervals + master ─09─> overtake_eligibility.parquet
raw tel JSON + master ─12─> soc_samples / soc_grid5m / soc_lap_summary (x3 mask settings)
```

---

## Root `f1/`

| File | Produced by | What it is / tells |
|---|---|---|
| `CLAUDE.md` | hand-written | Authoritative project context: scope, branches, established facts, current state. File inventory section is behind. |
| `FILE_INDEX.md` | hand-written | This file. |
| `README.md` | hand-written (Jul 16) | Short public summary. **Stale** (Branch 4 still described in DRS terms; "9MJ per-lap"). |
| `track_encoding.py` | hand-written library (Layer 0) | `TrackProfile`: 6 power zones (350/250kW, `straight_mode`), Overtake detection point; `annotate_telemetry()` joins zone by `distance`; `load_corner_reference()`; `export_zone_reference_csv()`. Used by 06/07/08/12 and ad-hoc plots. |
| `miami_2026_zone_reference.csv` | `track_encoding.export_zone_reference_csv()` (Jul 21) | Tool-agnostic zone table. **Stale**: still contains `overtake_detection`/`overtake_activation` window rows removed by the 2026-07-23 correction — re-export. |
| `prompt_deploy_curve_fix.md` | hand-written spec (Aug 30) | Spec for replacing the linear deploy ramp with exact Art. C5.2.7/8 piecewise curves; constants frozen so the remaining gap is attributable to the curve alone. |
| `soc_math_derivation.md` | hand-written (Aug 27) | Math behind script 12: power balance, residual R, race-total Γ / B / B_cap, SoC bounds. |
| `.gitignore` | config | Excludes `.venv`, `*.parquet`, caches. |
| `.claude/settings.json` | config | Claude Code permission allowlist. |

## `scripts/` — numbered pipeline

| Script | Reads → Writes | What it does / key result |
|---|---|---|
| `01_fetch_fastf1.py` | FastF1 API → `data/raw/session_results.csv`, `race_control_messages.csv`, `track_status.csv`, `circuit_info_fastf1.json`, `event_info.json`; `reports/fastf1_api_pull_summary.md` | Results/DNF status, RC messages, SC window, corners; cross-checks corners vs `Miami_Race_cor.json`. |
| `02_build_master_laps.py` | raw laps + weather CSV + `track_status.csv` → `laps_weather_merged.csv`, `master_laps_metadata.csv`; `reports/master_clean_lap_report.md` | Backward weather join on `LapStartTime`, sector-time regression check, clean-lap flags → **791 `clean_telemetry_lap`**. |
| `03_build_resampled_dataset.py` | master + external tel JSON → `resampled_telemetry.parquet` (844,187 rows) | 5m distance grid per clean lap, engineered features, rule-based baseline label (`rule_state`). |
| `04_fit_hmm.py` *(ARCHIVED)* | resampled → `models/branch1a_feature_scaler.joblib`, `models/candidate_models/hmm_n{N}.joblib` + `_ll.txt` | v1 flat GaussianHMM, multi-restart, BIC/AIC. |
| `05_finalize_hmm_and_label.py` *(ARCHIVED)* | resampled + n=6 candidate → `branch1a_state_labeled_telemetry.parquet`, `models/branch1a_hmm_model.joblib`, 4 `diagnostics/hmm_*` files | Viterbi decode, state labels, occupancy/transition diagnostics. |
| `06_build_behavior_covariates.py` | resampled + master → `behavior_covariates.parquet` | Deterministic covariates: `pedal_regime` (full 61.3% / partial 23.3% / braking 13.3% / coasting 2.1%), zone columns, tyre covariates. |
| `07_fit_fullthrottle_hmm.py` | behavior_covariates → `fullthrottle_labeled.parquet` (517,866 rows), `models/fullthrottle_hmm_n3{,_scaler,_state_labels}.joblib` | Fast layer: 3-state HMM on full_throttle & straight_mode only. Labels: Deploy-normal 255k / Superclip 149k / Boost_or_Overtake 102k / None 12k. |
| `08_fit_energy_ladder_hmm.py` | fullthrottle_labeled + covariates + master → `energy_ladder_sector_obs.parquet` (2,373 rows), `models/energy_ladder_hmm_n3…n8.joblib`, `energy_ladder_feature_scaler.joblib` | Slow layer, one row per (Driver, Lap, sector). SC-baseline fix + per-sector z-scoring. **n=4 adopted**; semantic labels not yet assigned. |
| `09_fetch_overtake_eligibility.py` | OpenF1 `/intervals` + master → `overtake_eligibility.parquet` (791 rows) | Approximate `next_lap_overtake_eligible` (gap <1s at detection point) + match-quality flags. Not yet joined into 07. |
| `10_sweep_fullthrottle_hmm_states.py` | behavior_covariates → `models/fullthrottle_hmm_sweep_n*.joblib` + `_sweep_scaler.joblib` | Tests whether 07's design-chosen n=3 holds under BIC + confound checks. Colab twin in `colab/`. |
| *(no 11)* | — | Number skipped. |
| `ers_state_labels.py` | library, imported by 12 | Physics-based ERS labels (DEPLOY / SUPERCLIP / HARVEST_BRAKE / …) from residual R = P_est − P_ICE_ref; C5.2 deploy curve; `build_deploy_zone_mask()` (Reading A/B). |
| `12_soc_reconstruction.py` | raw tel JSON + master → `soc_samples_mercedes*.parquet`, `soc_grid5m_mercedes*.parquet`, `soc_lap_summary_mercedes*.csv`, `models/soc_fit_parameters.json`, `models/cda_assumptions.json`, `reports/soc_diagnostics*.md`, `reports/cda_sweep.md`, `reports/superclip_boundary_validation.md` | Integrates R into whole-race SoC trajectories for the 4 Mercedes-PU teams; tests against 4MJ window / harvest caps. Run 3×: mask off (no suffix), `_zonemaskA`, `_zonemaskB`. |
| `13_plot_soc_bands.py` | soc_grid5m + lap_summary → `diagnostics/soc_band_{Team}_{A}_vs_{B}_lap{5,25,45}.png` | Teammate SoC feasibility bands; an inverted band = infeasible lap. |
| `14_plot_soc_speed_behavior.py` | soc_samples + soc_grid5m + lap_summary → `diagnostics/soc_speed_behavior_{ANT1,RUS1,NOR5,PIA5}.png` | 3 panels on one distance axis: SoC band / speed / ERS state ribbon. |

### `scripts/` — ad-hoc diagnostics (unnumbered)

| Script | Writes | What it tells |
|---|---|---|
| `test.py` | `diagnostics/{DRIVER}_single_driver_trace.png` (VER, then NOR) | Sector times + `delta_t_sector` over the race — confirmed SC baseline contamination in laps 11-16. |
| `state_distribution+state_speed_trace.py` | `diagnostics/state_distribution_back_straight.png`, `state_speed_trace_sample_laps.png` | Resolved 07's state-ID conflict: Deploy-normal → brief Boost pulse → Superclip along a straight. |
| `state_distribution_all_zones.py` | `diagnostics/state_distribution_{zone}.png` × 6 | Same stacked-bar view for every Layer 0 zone. |
| `boost_overtake_distribution.py` | `diagnostics/boost_overtake_distribution.png` | Boost_or_Overtake share per 100m bin (eligible-sample denominator). |
| `boost_overtake_distribution_by_lap.py` | `diagnostics/boost_overtake_distribution_by_lap.png`, `boost_overtake_cumulative_by_lap_line.png` | Every 5th lap, split by 09's eligibility: green = possible Overtake, red = must be Boost, grey = unknown (~12.7%). |
| `rain_in_laps.py` | console only | Checks whether `Rainfall==True` was a real event (clustering, track-temp drop, wet tyres). |
| `inspect_graphs.ipynb` | inline only | Sanity monitor on script 12 outputs: bound violations, nulls, feasibility, taper bins, P_ICE_ref curve, ANT vs RUS lap 15 (uses `data/raw/15_tel.json`). |

## `colab/`

| File | What it is |
|---|---|
| `10_sweep_fullthrottle_hmm_states_colab.ipynb` | Google-Drive port of script 10, n=4-10. Not where `fullthrottle_hmm_sweep_n4…n10.joblib` came from (corrected 2026-10-12). `n2` (Aug 4) is from the earlier local run. |

## `data/raw/` — read-only inputs

| File | Source | Contents |
|---|---|---|
| `2026-Miami Grand Prix-Race.csv` | TracingInsights CSV export | Laps table, 1040 × 33. |
| `2026-Miami Grand Prix-Race-weather.csv` | TracingInsights CSV export | Weather time series. |
| `session_results.csv`, `race_control_messages.csv`, `track_status.csv`, `circuit_info_fastf1.json`, `event_info.json` | `01_fetch_fastf1.py` | Results/DNF, 176 RC messages, SC 01:05:34–01:18:52, corners, event metadata. |
| `Miami_Race_cor.json`, `cor.json` | manual download | Corner reference. **Byte-identical to each other and to `circuit_info_fastf1.json`.** |
| `Miami_Practice1_cor.json` | manual, early exploration | Unused. |
| `15_tel.json` | manual copy | ANT lap 15 raw telemetry (707 samples, top speed 332 km/h). Used only by `inspect_graphs.ipynb` §14. |
| *(external)* `../2026/Miami Grand Prix/Race/{Driver}/{lap}_tel.json`, `corners.json`, … | TracingInsights repo | Per-lap telemetry, read by 03, 05, 12, 13. |

## `data/processed/` — regenerable

| File | Produced by | Grain / contents |
|---|---|---|
| `laps_weather_merged.csv` | 02 | Laps + backward-joined weather. |
| `master_laps_metadata.csv` | 02 | Per-lap master table with clean-lap flags. |
| `resampled_telemetry.parquet` | 03 | Per (Driver, Lap, 5m point), 844k rows. |
| `branch1a_state_labeled_telemetry.parquet` | 05 (ARCHIVED) | Resampled + `hmm_state`/`hmm_state_label`. |
| `behavior_covariates.parquet` | 06 | Resampled + pedal_regime, zone, tyre columns. |
| `fullthrottle_labeled.parquet` | 07 | Full-throttle samples + `behavior_label`. |
| `energy_ladder_sector_obs.parquet` | 08 | Per (Driver, Lap, sector): delta_throttle, superclip_occupancy_frac, delta_t_sector, delta_v_trap. |
| `overtake_eligibility.parquet` | 09 | Per (Driver, Lap): `next_lap_overtake_eligible` + match-quality columns. |
| `soc_samples_mercedes{,_zonemaskA,_zonemaskB}.parquet` | 12 | Per 10Hz sample: speed, phase, residuals, `ers_state`. |
| `soc_grid5m_mercedes{,_zonemaskA,_zonemaskB}.parquet` | 12 | Cumulative energy `C_MJ` on the 5m grid. |
| `soc_lap_summary_mercedes{,_zonemaskA,_zonemaskB}.csv` | 12 | 404 laps × 50 cols: energy totals, SoC bounds, feasibility, race Γ. |

## `models/`

| File | Produced by | Notes |
|---|---|---|
| `branch1a_feature_scaler.joblib`, `branch1a_hmm_model.joblib` | 04 / 05 (ARCHIVED) | Finalized v1 n=6 model. |
| `candidate_models/hmm_n{4,6,8}.joblib` + `_ll.txt` | 04 (ARCHIVED) | LL: n4 46.28M, **n6 8.09M (known stale overwrite)**, n8 8.47M. |
| `fullthrottle_hmm_n3.joblib`, `_scaler`, `_state_labels` | 07 | Adopted fast-layer model. |
| `fullthrottle_hmm_sweep_n2…n10.joblib`, `_sweep_scaler.joblib` | 10 | Sweep candidates; 07's model untouched. |
| `energy_ladder_hmm_n3…n8.joblib`, `energy_ladder_feature_scaler.joblib` | 08 | **n=4 adopted**; n=5-7 confounded; n=8 degenerate. |
| `cda_assumptions.json` | 12 | Every unsourced constant + status note (CdA 0.80/1.15, F_off 900N, ramp 30m). |
| `soc_fit_parameters.json` | 12 | Regulatory constants + per-team ICE anchor. |

## `diagnostics/`

| Files | Produced by | What they show |
|---|---|---|
| `hmm_state_feature_table.csv`, `hmm_state_occupancy_by_corner_zone.csv`, `hmm_state_occupancy_sample_laps.png`, `hmm_transition_matrix_heatmap.png` | 05 (ARCHIVED) | v1 per-state means: states 0/3 = same ~285km/h full-throttle behavior; 2/4 = ~153km/h coupled pair (self-transition <0.04); 5 = braking. |
| `resample_qc_sample_lap.png`, `rule_based_baseline_sample_laps.png` | early ad-hoc QC, no script | Resampling / rule-label QC. Not reproducible. |
| `VER_single_driver_trace.png`, `NOR_single_driver_trace.png` | `test.py` | SC-contamination diagnosis. |
| `state_distribution_{6 zones}.png`, `state_speed_trace_sample_laps.png` | state_distribution scripts | Fast-layer label placement along zones. |
| `NOR_state_speed_trace_sample_laps.png` | earlier version of `state_distribution+state_speed_trace.py` | NOR laps 3/4/12/13 (source of the "second Boost cycle" note). No current script writes it. |
| `boost_overtake_distribution.png`, `_by_lap.png`, `_cumulative_by_lap_line.png` | boost_overtake scripts | Boost_or_Overtake usage, split by eligibility. |
| `boost_overtake_pct_by_lap_line.png` | earlier version of `boost_overtake_distribution_by_lap.py` | No current script writes it. |
| `soc_band_*.png` (13) | 13 | Teammate SoC bands, laps 5/25/45. `soc_band_Mercedes_ANT_vs_RUS_lap1.png` (Aug 21) is from an older lap list. |
| `soc_speed_behavior_*.png` (4) | 14 | SoC + speed + ERS state. |

## `reports/`

| Report | Produced by | Key content |
|---|---|---|
| `data_inventory.md`, `data_qc_summary.md` | Tasks 1-2 (ad-hoc) | Schema, dtype parsing, missingness. |
| `data_merge_and_join_qc.md`, `weather_join_fix_report.md` | Task 3 (ad-hoc) | 783 clean-pace / 791 clean-telemetry laps; nearest→backward weather fix, 1040/1040 matched. |
| `fastf1_api_pull_summary.md` | 01 | Results, DNF check, SC messages, corner cross-check. |
| `master_clean_lap_report.md` | 02 | Sector-sum regression PASS (max deviation 0.000s). |
| `branch1a_hmm_report.md` | hand-written from 04/05 | Archived n=6 write-up. |
| `state_decision_chat.md` | saved chat (Chinese) | Proposed own labels for 08's 4 states on a pace-vs-harvest axis. |
| `soc_diagnostics.md`, `_zonemaskA.md`, `_zonemaskB.md` | 12 | Race Γ vs B_cap per driver: **3/8 feasible** (GAS, ANT, RUS); McLaren/Williams Γ ≈ 380-470 MJ, implausible. |
| `cda_sweep.md` | 12 | Name is legacy — no sweep now; fixed-constant diagnostics. Test C slope −2.5 to −3.5 vs target −5.0. |
| `superclip_boundary_validation.md` | 12 | 1.06% of 1414 superclip starts within the 30m ramp vs 6.65% baseline → no ramp artifact. |

---

## Open flags found during this indexing (2026-10-11)

1. **Reading A and Reading B outputs from 12 are byte-identical** (all three file pairs), and race Γ/feasibility match the mask-OFF run. The A/B bound is meant to be reported side by side, so check whether the two masks are actually different for Miami or whether the mask isn't affecting the result.
2. **13/14 plots predate the latest 12 run** (Aug 23-28 vs. Aug 30 deploy-curve fix) — they don't reflect the fix.
3. **CLAUDE.md's "07 needs a re-run" note may be stale** — `fullthrottle_labeled.parquet` (Jul 23 14:31) already uses `Boost_or_Overtake` with no `Overtake-boost候选`.
4. **Stale/orphaned files:** `miami_2026_zone_reference.csv`, `README.md`, and 5 PNGs with no current generator (`resample_qc_sample_lap`, `rule_based_baseline_sample_laps`, `NOR_state_speed_trace_sample_laps`, `boost_overtake_pct_by_lap_line`, `soc_band_Mercedes_ANT_vs_RUS_lap1`).
5. CLAUDE.md file inventory needs 09-14, `ers_state_labels.py`, `colab/`, and the SoC outputs added.
