# 2026 Miami GP — Overtake Mode and straight-line speed

Single-race analysis of the 2026 Miami Grand Prix: **are drivers who are
eligible for Overtake Mode faster on the straights?** This is performance
attribution, not race prediction.

In 2026, a driver within 1 s of the car ahead at the detection point may use
Overtake Mode for the whole of the next lap. Those drivers also get
slipstream, so a raw comparison mixes the two. Slipstream fades gradually with
the gap while eligibility switches off at 1 s, so the analysis compares laps
just under and just over the threshold and estimates the jump (a
regression-discontinuity design with a mixed model, driver random intercept).

## Results

Jump in top speed (km/h) at the threshold, narrow window (gap 0.5-1.5 s,
147 laps):

| Straight | Jump (95% CI) | Raw eligible minus not, all laps | Reading |
|---|---|---|---|
| Back straight (T8-T11) | **+4.6 (1.4, 7.8)** | +11.5 | evidence of a gain, plausibly 3-5 km/h |
| Top straight (T16-T17) | -0.7 (-4.3, 2.9) | +8.4 | faster in raw data, effect not established |
| Start straight (line-T1, exploratory) | -0.8 (-4.3, 2.7) | +3.6 | no jump, as expected below ~290 km/h |

- Raw comparisons overstate the effect.
- The back-straight size depends on the window (+2.8 to +8.9 km/h).
- Straight names are this project's own labels, not official F1 terms.

**Limits.** One race and few laps near the threshold. Eligibility is
reconstructed from timing data at a guessed detection point, not an official
record. The estimate is the effect of being *eligible*, not of using Overtake,
and cannot separate Overtake from Boost. It says nothing about lap time or
overtaking. Full discussion: section 6 of
[`notebooks/06_v1_regression.ipynb`](notebooks/06_v1_regression.ipynb).

**Not done:** residual diagnostics, detection-point sensitivity, lap-time
analysis.

An earlier hidden-Markov-model approach to labelling driving states was
shelved, and its code is not part of this repository.

## Reproducing

Built with Python 3.13. Set up the data (next section) first.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt        # exact versions the results were produced with
pip install -e ".[dev]"                # the f1energy package, plus pytest and ruff

# pipeline, in order (only step 01 needs the network)
python scripts/01_fetch_data.py
python scripts/02_build_clean_laps.py
python scripts/03_resample_telemetry.py
python scripts/04_build_covariates.py  # not needed by v1; kept for later analysis
python scripts/07_overtake_eligibility.py

# analysis: open in VS Code or Jupyter and Run All
notebooks/06_v1_regression.ipynb

# checks
pytest                                 # unit tests always run; data tests skip if data/processed is missing
ruff check src scripts tests
```

Step numbers skip 05 and 06: the hidden-Markov-model steps that used them were
shelved. Reusable code lives in `src/f1energy/`; the scripts only call it.
`fastf1` is pinned because the gap data comes from an interface it may change.

## Data setup

The pipeline reads three kinds of input. Only the FastF1 part is downloaded
by the pipeline itself (`scripts/01_fetch_data.py`); after step 01 every
step runs offline.

| Input | Where it comes from | How to get it |
|---|---|---|
| Per-lap telemetry (`{Driver}/{lap}_tel.json`, `corners.json`) | [TracingInsights/2026](https://github.com/TracingInsights/2026) | Clone it yourself (below) |
| Laps + weather CSVs (`data/raw/2026-Miami Grand Prix-Race*.csv`) | TracingInsights [CSV export tool](https://tracinginsights.com/analysis/download-raw-data/) | Already in this repo |
| Results, race control, track status, circuit info, car data, gap to car ahead | FastF1 API | `python scripts/01_fetch_data.py` |

### TracingInsights telemetry

Only the Miami race folder is needed, so use a sparse clone, pinned to the
commit this project's results were built from:

```bash
# run from the folder that contains this repo, so the clone sits next to it
git clone --filter=blob:none --sparse https://github.com/TracingInsights/2026.git
cd 2026
git sparse-checkout set "Miami Grand Prix/Race"
git checkout d0766cbc90efe6fb5f44b3853e70c063e1d80e16   # 2026-06-28
```

By default the pipeline looks for `../2026/Miami Grand Prix/Race` (relative
to this repo). If you cloned it somewhere else, point the pipeline at it:

```bash
export F1_TELEMETRY_DIR="/path/to/2026/Miami Grand Prix/Race"
```

The commit pin matters: TracingInsights can update files after a race, and
a newer commit is not guaranteed to reproduce the same clean-lap telemetry
(791 laps, 844,187 resampled rows).

FastF1 caches its downloads in `~/Library/Caches/fastf1` by default; set
`F1_FASTF1_CACHE` to use another folder.

## Project notes

`reports/v1_final_diagnosis.md` is the record of what v1 found, with every number cited to its source and the limits
ranked. `reports/v1_cleanup_audit.md` records the v1 wrap-up clean-up. `FILE_INDEX.md` lists every file.

## Licence and data

The code and text in this repository are under the MIT licence (`LICENSE`). The data files in `data/` come from
TracingInsights (free to use) and FastF1; the licence does not cover third-party data, so credit the sources above.
