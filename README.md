# 2026 Miami GP — Decision Analytics

Single-race performance attribution: how strategic decisions, driver
behavior, vehicle characteristics, and race conditions interact to produce
outcomes. **Not** race prediction. Focuses on car/engineering behavior more
than driver-vs-driver comparison.

## Root question

**The energy allocation curve across the lap.** Across different corner and
straight terrain, does a driver's actual harvest/deploy allocation track the
theoretical marginal-utility curve implied by the 350kW rate cap and 9MJ
per-lap harvest limit — and where does the gap between actual and optimal
allocation show up?

(No public data gives a true physical optimum, so the project substitutes an
**empirical frontier**: the best-performing laps within this race, grouped
by track segment, stand in for "optimal.")

## Branches

- **Branch 1 — Segment discovery.** *(Hard dependency — nothing else starts
  until this is validated. Currently the only active branch.)* Can
  unsupervised segmentation (HMM) over speed/throttle/brake/gear recover a
  driving-state vocabulary — pure acceleration, friction braking,
  lift-and-coast, engine-brake harvest, super-clipping — without those
  states being predefined? Does the mix of states vary systematically by
  terrain type in a way consistent with known harvest strategy?

- **Branch 2 — Corner-exit deployment intensity.** Does MGU-K deployment on
  corner exit scale with the length of the straight ahead?

- **Branch 3 — Harvest doctrine within an engine family.** Holding
  power-unit hardware constant (Mercedes-engine teams as the primary group,
  Ferrari-engine teams as a cross-check), do teams show distinct,
  data-determined harvest doctrines, and do those doctrines relate to
  results?

- **Branch 4 — Overtake Mode as a deployment decision under attack.** Does
  deployment behavior in DRS-range attacking segments differ from a free-air
  straight of equal length, and does that predict overtake success?

- **Branch 5 — Phase attribution to competitive advantage.** Using the
  Branch 1 segments, which behavioral state carries the largest Shapley
  weight in explaining a team's sector-time advantage?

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

## Status

Branch 1a (state discovery) is fitted and validated; everything else is
blocked on it per the analysis order. See `CLAUDE.md` for full project
context, data sources, established facts, file inventory, and current
open issues — that file is the authoritative, continuously-updated source
of truth for this project, not this README.
