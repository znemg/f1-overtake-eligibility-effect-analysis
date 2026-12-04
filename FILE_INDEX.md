# File index

What each tracked file is, what produces it and what uses it. Snapshot of 2026-12-03 (v1 wrap-up). Excludes `.venv/`,
`__pycache__/`, `.DS_Store`. The previous index (2026-10-11, before the migration) is in `_archive/FILE_INDEX_2026-10-11.md`.
Git-ignored local folders: `_archive/` (retired code and data, same folder structure as before), `_baseline/` (frozen
copies of processed tables for equivalence checks), `_rerun/`, `_private/`.

## Data flow

```
01_fetch_data.py     FastF1 API ──> data/raw/ (results, race control, track status, circuit info, car data,
                                    positions, gap-to-car-ahead stream)
02_build_clean_laps  laps + weather CSV (data/raw) + track_status.csv ──> data/processed/master_laps_metadata.csv
                                    (791 clean_telemetry_lap of 1040), laps_weather_merged.csv
03_resample_telemetry  master + TracingInsights telemetry JSON (outside the repo) ──> resampled_telemetry.parquet
04_build_covariates    resampled + master ──> behavior_covariates.parquet   (not used by v1)
07_overtake_eligibility  master + raw car data, positions, interval stream ──> overtake_eligibility.parquet
notebooks/06_v1_regression.ipynb   master + eligibility + resampled telemetry ──> results (read-only, writes no files)
```

## Root

| File | What it is |
|---|---|
| `README.md` | Question, method, results, how to reproduce |
| `FILE_INDEX.md` | This file |
| `pyproject.toml` | Package `f1energy`, dependencies, dev tools, ruff and pytest settings |
| `requirements.txt` | Exact versions used for the results |
| `LICENSE` | MIT |

## `scripts/` (run in order; each is a thin caller of `src/f1energy`)

| Script | Reads | Writes |
|---|---|---|
| `01_fetch_data.py` | FastF1 API (network) | `data/raw/*` |
| `02_build_clean_laps.py` | `data/raw` laps, weather, track status | `data/processed/master_laps_metadata.csv`, `laps_weather_merged.csv` |
| `03_resample_telemetry.py` | master, telemetry JSON | `data/processed/resampled_telemetry.parquet` |
| `04_build_covariates.py` | resampled, master | `data/processed/behavior_covariates.parquet` |
| `07_overtake_eligibility.py` | master, raw car data / positions / interval stream | `data/processed/overtake_eligibility.parquet` |
| `_check_equivalence.py` | moved to `_archive/scripts/` after the Gate 2 pass (2026-12-03) | nothing |
| `_compare_eligibility_sources.py` | moved to `_archive/scripts/` after its result went into `reports/v1_final_diagnosis.md` section 4 | nothing |

## `src/f1energy/`

| Module | What it holds |
|---|---|
| `config.py` | Paths, session, constants |
| `track.py` | Zones (our own labels), corners, detection point |
| `fetch.py` | FastF1 downloads (used by 01) |
| `cleaning.py` | Clean-lap flags, sector-time guard, backward weather join, Safety Car window |
| `features.py` | 5 m resampling, `rule_state`, `pedal_regime`, tyre join |
| `eligibility.py` | Interval parsing and matching, crossing times, `build_eligibility_table` |
| `regression.py` | Outcome table, straight outcomes, model fits, speed-trap location |
| `regression_checks.py` | Sensitivity helpers (bandwidth, placebo, drop-one-driver, ...); exploratory |
| `checks.py` | Table checks (filter polarity, duplicates, eligibility alignment, side counts) |

## `notebooks/`

| File | What it is |
|---|---|
| `06_v1_regression.ipynb` | The v1 analysis, end to end, with interpretation (section 6) |

Notebooks 00-05 from the migration plan were not written (HMM ones dropped, the rest replaced by the final diagnosis).

## `data/`

| File | Producer | Used by |
|---|---|---|
| `raw/2026-Miami Grand Prix-Race.csv`, `...-weather.csv` | TracingInsights export | 02 |
| `raw/track_status.csv` | 01 | 02 |
| `raw/session_results.csv`, `race_control_messages.csv`, `circuit_info_fastf1.json`, `event_info.json` | 01 | record only |
| `raw/fastf1_lap_car_data.parquet`, `fastf1_lap_positions.parquet`, `fastf1_interval_stream.parquet` | 01 | 07 |
| `processed/master_laps_metadata.csv` | 02 | 03, 04, 07, notebook |
| `processed/laps_weather_merged.csv` | 02 | nothing |
| `processed/resampled_telemetry.parquet` | 03 | notebook |
| `processed/behavior_covariates.parquet` | 04 | nothing in v1 |
| `processed/overtake_eligibility.parquet` | 07 | notebook |

Parquet files are git-ignored. TracingInsights telemetry JSON lives outside the repo (see README, data setup).

## `reports/`

Written by the pre-migration scripts, kept as the record of the early data checks: `data_qc_summary.md`,
`weather_join_fix_report.md`, `fastf1_api_pull_summary.md`, `master_clean_lap_report.md`, plus `v1_final_diagnosis.md` (the v1
record) and `v1_cleanup_audit.md` (the wrap-up's audit).

## Old to new script numbers

| Old | New |
|---|---|
| `01_fetch_fastf1.py` | `01_fetch_data.py` (also downloads the gap stream) |
| `02_build_master_laps.py` | `02_build_clean_laps.py` |
| `03_build_resampled_dataset.py` | `03_resample_telemetry.py` |
| `06_build_behavior_covariates.py` | `04_build_covariates.py` |
| `09_fetch_overtake_eligibility.py` | `07_overtake_eligibility.py` (offline; OpenF1 replaced by the FastF1 stream) |
| `04`, `05`, `07`, `08`, `10` (HMM) and the SoC scripts `12`-`14` | archived in `_archive/scripts/` |
| `track_encoding.py` | `src/f1energy/track.py` |
