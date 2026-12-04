# v1 final diagnosis: does Overtake eligibility change straight-line speed?

2026 Miami GP, race session only. Written 2026-12-03 at the end of the v1 wrap-up. This is the single record of what v1
found and how far each claim can be trusted.

**How numbers are cited.** `NB[n]` is cell `n` of `notebooks/06_v1_regression.ipynb` (outputs saved from the Gate 2
re-run, 2026-12-03, identical to the earlier run). `S02`, `S03`, `S04`, `S07` are the printed summaries of
`scripts/02_build_clean_laps.py`, `03_resample_telemetry.py`, `04_build_covariates.py` and `07_overtake_eligibility.py`
from the Gate 2 re-run (2026-12-03; script outputs are not saved to a file). `CMP` is the printed output of
`scripts/_compare_eligibility_sources.py`, run read-only on 2026-12-03. Reports in `reports/` are cited by file name.
`CLAUDE.md`, cited below, is the author's local working-notes file and is not published; the claims taken from it are labelled as such.
A number marked **‡** is not from a saved output: it was recomputed read-only from `data/processed/` on 2026-12-03 for
this file. Reproduce it with a notebook cell before relying on it in a publication.

---

## Mismatches with CLAUDE.md (listed first, as required)

I compared every number in CLAUDE.md's "v1 regression results" section with the notebook output. **All of them agree**
at the rounding CLAUDE.md uses (primary, secondary, SpeedST, raw means, sensitivity, density, braking shares, sample
counts). Differences found:

| # | CLAUDE.md says | The source says | Source |
|---|---|---|---|
| 1 | Eligibility round (Stage 2 round 7) "awaiting its gate". | The OpenF1 vs FastF1 comparison was run on 2026-12-03: 785 of 791 flags agree (99.2%). Gate 1 answer: passed. See section 4. | CMP |
| 2 | Telemetry max distance "~5330-5405 m" (Layer 0). | Per-lap maximum distance: median 5330 m, 5th to 95th percentile 5310 to 5350 m, minimum 5090 m, maximum 5405 m. 5405 is one lap's maximum, not the typical range. | ‡ |
| 3 | `SpeedST` narrow jump "-1.0 (-6.0, 4.1)". | The notebook prints -0.950 (-5.998, 4.097). The rounding in CLAUDE.md is half away from zero. Same number. | NB[31] |
| 4 | "Vmax typically falls ~215 m after the line" (start straight). | Median position of the start-straight Vmax is 215 m (middle half: 190 to 230 m). "Falls" should read "occurs". | ‡ |
| 5 | The clean-lap filter lists SC window and incident laps as exclusions. | Applied in order, green flag, pit and `IsAccurate` already take 1040 to 791. The SC and incident flags remove no further lap. True, but not a mismatch: they are redundant guards, not the cause of any exclusion. | `master_clean_lap_report.md`; ‡ |

**Stale text in CLAUDE.md (no numbers involved, to fix in the end-of-wrap-up update):** the "Current state" section still
describes the migration as in progress and the old HMM-based regression plan; the "File inventory" lists old script names
(`01_fetch_fastf1.py`, `04_fit_hmm.py`, ...) and `track_encoding.py` at the project root; the "Analysis order" section
says the logistic regression is "not started"; the Branch 1a v2 design and the SoC/Branch 5 sections describe lines that
are shelved or retired (section 7).

---

## 1. Question and answer

**Question.** In the Miami GP a driver within 1 s of the car ahead at the detection point earns Overtake Mode for the
whole next lap. Does an eligible lap reach a higher speed on the straights?

**Answer.** Back straight: plausibly **about +3 to +5 km/h** (narrow-window jump +4.609, 95% CI 1.413 to 7.804; NB[23]),
with moderate, not precise, evidence. Top straight: **not established** (jump -0.706, CI -4.291 to 2.880; NB[23]). Eligible
laps are faster in the raw data on that straight, but the model cannot separate that from the gradual slipstream trend.
Start straight (exploratory): **no jump detected** (-0.815, CI -4.341 to 2.710; NB[46]). The estimates are for being
eligible (intent to treat), not for using Overtake, and rest on a guessed detection point (section 6).

The "+3 to +5" range is a reading of several estimates, not one output: narrow window +4.6, driver fixed effects +4.9,
drop-one-driver range +3.5 to +5.8, quadratic +5.3 (NB[23], NB[35]). It is wider at other bandwidths (+2.8 to +7.9).

---

## 2. Data pipeline

**Sources.** Laps and weather: TracingInsights CSV export (`data/raw/2026-Miami Grand Prix-Race*.csv`). Per-lap
telemetry: TracingInsights `{lap}_tel.json` (sparse checkout pinned in `README.md`). Session results, race control
messages, track status, circuit info: FastF1 (`fastf1_api_pull_summary.md`). Car data with `SessionTime`, lap positions
and the interval stream (gap to the car ahead): FastF1 3.8.3, script 01. The interval stream is 26,038 records for 22
drivers; car data is 385,514 samples over 1040 laps (Stage 2 round 1 gate, CLAUDE.md "Current state"; the S07 summary
printed the same shapes: car data (385514, 4), positions (1040, 3), interval stream (26038, 3)).

**1040 to 791 clean laps.** Filters applied in this order, each count is what remains (‡; flag totals agree with S02):

| Step | Laps left |
|---|---|
| All laps (22 drivers) | 1040 |
| `TrackStatus == 1` (green) | 852 |
| Not a pit-in or pit-out lap | 811 |
| `IsAccurate` | 791 |
| Not in the Safety Car window | 791 |
| Not an incident lap | 791 |

`clean_telemetry_lap` = 791 (S02). `clean_pace_lap` = 783 (S02): the same laps minus 8 whose lap time was deleted by the
stewards (‡). Flag totals printed by S02: `is_green` 852, `is_pit_lap` 47, `is_accurate` 858, `is_deleted` 13,
`is_sc_period` 121, `is_incident_lap` 2. Lap 1 is never clean (0 clean laps on lap 1, ‡), so the pre-specified exclusion of
lap 1 holds without a separate rule. The two incident laps are the final laps of GAS and LAW (Turn 17 collision;
`master_clean_lap_report.md`).

**Safety Car window.** One period only: session time 01:05:34.079 to 01:18:52.924, which is laps 6 to 11 on the leader's
count (S02; `cleaning.sc_lap_window()` returns (6, 11), a test asserts it). Other drivers' `is_sc_period` laps span 5 to 11
because some lap 5s overlap the deployment (`cleaning.py` docstring). Race control and track status agree
(`fastf1_api_pull_summary.md`).

**Weather and rain.** The join is backward on `LapStartTime`, tolerance 90 s: 1040 of 1040 laps matched (S02). An earlier
`nearest` join leaked future readings and was replaced (`weather_join_fix_report.md`: no lap lost its match under the new
rule). `Rainfall` is True in 3 of 168 readings (the last ones of the session; CLAUDE.md "Current state", 168 rows and 3
True re-counted ‡) and on 0 of 1040 laps (‡). No intermediate or wet tyres were used.

**Compounds.** All laps: MEDIUM 507, HARD 468, SOFT 65 (`data_qc_summary.md`). The 791 clean laps: HARD 416, MEDIUM 325,
SOFT 50 (‡). Compound is a control in the model (MEDIUM is the reference).

**5 m grid.** Each lap is resampled onto a 5 m distance grid: 791 laps, 0 skipped, 844,187 rows, 1067 grid points per lap on
average (S03). `behavior_covariates.parquet` has the same 844,187 rows and 25 columns (S04), no lap without tyre data.

**The sector-time bug and its guard.** `Sector1Time`, `Sector2Time`, `Sector3Time` are already float seconds. Passing them
through `pd.to_timedelta()` without `unit='s'` turns them into near-zero nanosecond values with no error. The guard
`cleaning.check_sector_sum` raises if the three sectors stop adding up to `laptime_sum_sectortimes`: 1016 laps compared,
maximum deviation 0.000000 s (tolerance 0.05 s; S02, NB[5] shows 2.8e-14). The informational cross-check against
`LapTime_in_seconds` finds 0 laps over tolerance. A unit test feeds the bug through the check and requires it to raise
(`tests/test_cleaning.py`).

**Equivalence.** After the wrap-up clean-up, the four processed tables (`master_laps_metadata.csv`,
`laps_weather_merged.csv`, `resampled_telemetry.parquet`, `behavior_covariates.parquet`) match the frozen `_baseline/`
copies, and the regenerated eligibility table is identical to its snapshot (Gate 2, 2026-12-03).

---

## 3. Track and rule encoding

**Zones** (`src/f1energy/track.py`, `load_miami_2026_profile()`; our own descriptive labels, not FIA or F1.com terms):

| Zone | Start to end (m) | Max kW | Straight mode |
|---|---|---|---|
| start_straight | 0 to 368.7 | 350 | yes |
| sector1_esses | 368.7 to 1637.1 | 250 | no |
| back_straight (T8 to T11) | 1637.1 to 3073.9 | 350 | yes |
| twisty_complex | 3073.9 to 3508.2 | 250 | no |
| top_straight (T16 to T17) | 3508.2 to 4825.5 | 350 | yes |
| t17_18_19_complex | 4825.5 to 5412 | 250 | no |

They tile [0, 5412) with no gap or overlap (test). The 350/250 kW split exists in the regulations; which zone gets which
value is this project's inference. The regression does not use kW.

**Lap length and the 156 m offset.** `track_length_m` = 5412 m, from the FIA Round 4 media fact sheet (5.412 km). The same
sheet gives a 156 m offset between the start and finish lines. Check: 57 x 5.412 km = 308.484 km against the sheet's
308.326 km, a gap of 0.158 km. **Unresolved:** whether the corner distances and the telemetry `distance` column refer to
the same line. Telemetry laps end at a median 5330 m (middle 90%: 5310 to 5350 m; ‡), about 80 m below 5412. Zone
boundaries are therefore not reliable at the metre level. Sources: CLAUDE.md "Layer 0" (FIA figures, not re-verified in
this wrap-up).

**Overtake mechanics.** Eligibility is earned at a single detection point (gap to the car ahead below 1 s, previous lap)
and applies to the whole following lap, usable anywhere on it (F1.com "Explained: the key terms" and independent media,
checked 2026-07-23; CLAUDE.md "Layer 0"). Boost is a separate mode. Overtake is disabled under the Safety Car and returns
only after every car has crossed the detection point once after the restart (checked 2026-07-24).

**Detection point: a placeholder.** `overtake_detection_point_m` = 5174.9 m is T19's distance, a best guess. No source gives
Miami's actual coordinate (`track.py`, `load_miami_2026_profile` docstring). It is the first threat to validity
(section 6).

---

## 4. Eligibility reconstruction

**Method** (`src/f1energy/eligibility.py`, script 07). For each clean lap: (1) find the session time at which the lap
crosses the detection point. 790 of 791 laps use the car-data crossing time (linear interpolation of `SessionTime` against
distance). One lap lacks car data at that distance and uses a constant-speed formula, corrected by the mean bias measured
on the other 790 (-2.0513 s, residual RMSE 0.2027 s). (2) Read the gap to the car ahead from the FastF1 interval stream,
interpolated between the two records either side of that time. (3) Eligible for the next lap if the gap is below 1.0 s
(exactly 1.000 is not eligible). Race leaders have no car ahead and are not eligible. All numbers in this paragraph: S07.

**Match quality** (S07):
- 746 of 791 rows (94.3%) are interpolated between two records, 0 use the nearest record; 45 rows are track leaders.
- The two bracketing records are a median of 3.10 s apart (`bracket_gap_s` range 0.782 to 3.863 s); 745 of the 746
  bracketed rows have a bracket wider than 2.0 s.
- 60 of 746 rows are "high error" (the matched record time and the crossing time differ by more than 2.0 s).
- `next_lap_overtake_eligible`: True 158, False 633, unknown 0.
- The car-data crossing time is 2.05 s earlier than the formula on average (790 laps, std 0.203 s, range -3.64 to -0.88 s).
- Position check: the FastF1 position agrees with the laps table on all 791 rows (0 disagree).

The stream is sparse: median spacing between records is 3.8 s per driver (‡), roughly 25 records per driver-lap (‡). At
about 300 km/h a 3 s gap between records is hundreds of metres of travel, so the interpolated gap is an estimate.

**FastF1 vs OpenF1** (`scripts/_compare_eligibility_sources.py`, read-only, 2026-12-03; old 09 re-run on OpenF1 saved
2026-10-16). Same 791 laps in both. Same crossing-time source on every lap (790 car data, 1 fallback), same track
leaders. Where both feeds give a number (696 rows) the matched gaps differ by at most 0.003 s (median 0.000, 99th
percentile 0.000). The feeds differ in coverage: OpenF1 had no numeric gap for 50 rows where FastF1 has one (0 the other
way), and the old script marked those 50 not eligible. Six of them have a FastF1 gap under 1 s (0.511 to 0.889 s; five of the six within
0.3 s of the line), so they flip to eligible. Net: 152 eligible with OpenF1, 158 with
FastF1; flags agree on 785 of 791 rows (99.2%), and all 6 disagreements are those rows. The FastF1 table is therefore the
more complete one, not a different answer. This is a source comparison, not an equivalence check; the regression uses
the FastF1 table.

**Known biases.**
- The detection point is guessed (section 6).
- The gap is to the car one position ahead, which is not always the car that matters.
- Eligibility is reconstructed, not an official record; the reconstruction was not validated against actual Overtake
  activations, which are not public.
- Interpolating a gap over about 3 s smooths short changes. A driver who closed from 1.3 s to 0.9 s just before the line
  can be misclassified.
- Intent to treat: eligible does not mean the driver used Overtake.

---

## 5. Regression

**Pre-specified design (2026-11-19; `NB[0]`).** Unit: lap x straight, `back_straight` and `top_straight` fitted separately.
Treatment: eligible (previous-lap gap below 1 s). Running variable: margin = gap - 1 s (negative means eligible). Model:
statsmodels MixedLM with a random intercept per driver, a separate margin slope each side of 0, and controls Compound
(MEDIUM reference), TyreLife and LapNumber. Primary outcome: Vmax (highest speed in the straight, km/h). Secondary: speed
at a fixed distance (2900 m back, 4650 m top). Robustness: `SpeedST`. Windows: narrow (|margin| below 0.5 s) and wide
(margin -1 to 3 s). Exclusions: lap 1, SC laps, pit laps, incident laps, race leaders.

**Deviations, added after results were seen (marked in the notebook, 2026-11-30):** the same model on `start_straight`
(exploratory); every sensitivity check (driver fixed effects, bandwidth sweep, quadratic margin, drop-one-driver, placebo
cuts, braking share, density test) is **exploratory**, including the checks run on `SpeedST`. The `SpeedST` outcome itself
and its main fits (narrow, wide) were pre-specified.

**Data checks** (NB[5], NB[7], NB[9], NB[11]). Sector sum, filter polarity and eligibility alignment all pass. Row counts:
791 clean laps, 688 whose previous lap has an eligibility row, 648 after dropping track leaders, 648 with a numeric gap.
648 outcome laps (131 eligible); 1296 rows (two straights). Narrow window: 147 laps (90 eligible, 57 not); wide window: 343
laps (131 eligible, 212 not). Near the line: within 0.3 s, 57 eligible vs 33 not; within 1.0 s, 131 vs 98 (NB[13]). No lap
has a truncated straight or a Vmax on the edge of its window (NB[11]).

### 5.1 Primary: jump in Vmax, km/h (95% CI)

| Straight | Narrow | Wide | Wide + quadratic |
|---|---|---|---|
| back_straight | +4.609 (1.413, 7.804) | +8.922 (6.963, 10.882) | +5.335 (2.317, 8.353) |
| top_straight | -0.706 (-4.291, 2.880) | +4.578 (2.004, 7.153) | +0.912 (-3.064, 4.889) |
| start_straight (exploratory) | -0.815 (-4.341, 2.710) | -2.323 (-4.781, 0.134) | -1.245 (-5.077, 2.587) |

Sources: NB[23] (back and top, narrow and wide), NB[35] (quadratic), NB[46] (start, narrow and wide), NB[50] (start
quadratic). All fits converged; the random-intercept variance is above 0 in every fit. Narrow back_straight, full model
(NB[23]): eligible +4.609 (SE 1.630, p = 0.005), margin -8.867, LapNumber -0.182 per lap (p = 0.045), HARD +4.219 and SOFT
+7.086 relative to MEDIUM (neither significant), driver variance 28.748.

### 5.2 Secondary: speed at the fixed distance, km/h

| Straight | Narrow | Wide |
|---|---|---|
| back_straight (2900 m) | -0.582 (-4.656, 3.492) | +3.778 (1.427, 6.129) |
| top_straight (4650 m) | -0.741 (-5.375, 3.893) | +1.516 (-1.335, 4.366) |

Source: NB[25]. Biased downward: more eligible laps are already braking at the fixed distance (share of laps already
braking, narrow window: back 21.1% eligible vs 7.0% not, 19 of 90 vs 4 of 57; top 18.9% vs 7.0%, 17 of 90 vs 4 of 57;
NB[35]). On the back straight Vmax occurs at a median 2340 m (middle half 2290 to 2395 m), 560 m before the 2900 m
point; on the top straight at a median 4145 m, 505 m before 4650 m (‡). The fixed point sits after the peak, in the
braking approach.

### 5.3 Robustness: `SpeedST` (speed trap), top straight

The trap is at 4655 m on the top straight (best match of telemetry speed to `SpeedST` over 791 laps, median |difference|
1.0 km/h, mean 3.3; NB[29]). All 791 clean laps have `SpeedST`.

| Variant | Jump (95% CI) | Source |
|---|---|---|
| Narrow | -0.950 (-5.998, 4.097) | NB[31] |
| Wide | +1.589 (-1.228, 4.406) | NB[31] |
| Wide + quadratic | +0.072 (-4.319, 4.463) | NB[33] |
| Driver fixed effects (narrow) | -1.212 (-5.033, 2.609) | NB[33] |
| Bandwidth 0.3 / 0.5 / 0.75 / 1.0 s | -1.940 / -0.950 / -0.293 / +0.779, every CI includes 0 | NB[33] |

The trap sits next to the 4650 m fixed point, so `SpeedST` is **not independent** of the secondary outcome and shares its
early-braking bias. It confirms the measurement is consistent, not that the bias is absent.

### 5.4 Sensitivity runs (exploratory)

**Back straight, Vmax** (NB[35]): driver fixed effects +4.923 (0.718, 9.127). Bandwidth 0.3 / 0.5 / 0.75 / 1.0 s: +2.806
(-1.565, 7.178) / +4.609 / +7.225 (4.584, 9.865) / +7.867 (5.339, 10.395). Drop-one-driver: +3.476 (dropping LIN) to
+5.779 (dropping ANT), lower CI end above 0 in all 22 refits (smallest 0.226, dropping RUS).

**Top straight, Vmax** (NB[35]): driver fixed effects -0.620 (-4.510, 3.270). Bandwidth 0.3 / 0.5 / 0.75 / 1.0 s: -0.232 /
-0.706 / +1.868 / +3.219 (-0.128, 6.566). Drop-one-driver: -2.087 (BEA) to +0.129 (BOR), every CI includes 0.

**Start straight, Vmax** (NB[50]): driver fixed effects -0.380 (-3.770, 3.009). Bandwidth 0.3 / 0.5 / 0.75 / 1.0 s: -0.678 /
-0.815 / -3.101 / -2.530, every CI includes 0.

**Placebo cuts** (fake threshold 0.5 s either side, one side's laps only; NB[27], NB[33], NB[50]). Vmax back: +0.665
(-4.484, 5.814) and -2.275 (-4.993, 0.444); top: -4.938 (-12.070, 2.194) and -2.654 (-6.881, 1.573); start: +3.411 and
+1.013. `SpeedST`: +3.255 (-3.620, 10.129) and -5.779 (-14.796, 3.238). Every interval includes 0. The intervals are wide
(54 to 81 laps), so this is weak evidence that no spurious jump exists.

**Density at the threshold** (NB[17]). Laps just below vs just above 1 s: within 0.1 s, 13 vs 10 (p = 0.678); within 0.2 s,
32 vs 22 (p = 0.220); within 0.3 s, 57 vs 33 (p = 0.015). This reads as a sloping distribution, not clear sorting at the
threshold, but it cannot be ruled out.

**Balance in the narrow window** (NB[19]). Mean TyreLife 13.3 vs 13.2; mean LapNumber 26.5 (not eligible) vs 21.8
(eligible); compounds not eligible: HARD 29, MEDIUM 28, SOFT 0; eligible: HARD 30, MEDIUM 58, SOFT 2. Several drivers
sit mostly on one side (for example ALO 1 vs 10, COL 4 vs 0). Compound, TyreLife and LapNumber are controls.

### 5.5 Descriptive tables (no adjustment)

Average Vmax, eligible vs not, km/h (NB[40]); the difference mixes Overtake with slipstream:

| Straight | All laps: eligible / not / difference | Within 0.5 s: eligible / not / difference |
|---|---|---|
| back_straight | 334.4 / 322.9 / +11.5 | 334.5 / 327.0 / +7.5 |
| top_straight | 326.5 / 318.1 / +8.4 | 326.9 / 323.7 / +3.2 |
| start_straight | 293.6 / 290.0 / +3.6 | 292.5 / 294.7 / -2.2 |

Average Vmax by previous-lap gap (NB[44]), top straight: 325.7 (gap 0.0 to 0.5 s), 326.9 (0.5 to 1.0), 323.7 (1.0 to 1.5),
322.2, 322.2, 316.6, 314.2, 316.9 (3.5 to 4.0 s). Back straight: 334.2, 334.5, 327.0, 325.4, 325.7, 323.2, 321.5, 322.3.
Speed falls steadily as the gap grows on both straights.

### 5.6 How to read the results

1. **Raw comparisons overstate the effect** (back straight: +11.5 raw vs +4.6 at the threshold; NB[40], NB[23]). Eligible
   drivers are close behind another car, so the raw difference includes slipstream.
2. **Back straight: moderate evidence of a gain,** about +3 to +5 km/h. The narrow estimate is positive with a CI above 0,
   holds with driver fixed effects and when any one driver is dropped, but its size changes with the window (+2.8 at 0.3 s
   with a CI that includes 0, up to +8.9 in the wide window, +5.3 with a quadratic). The larger values likely absorb
   curvature in the gap trend.
3. **Top straight: pattern present, effect not established.** Eligible laps are faster in the raw data (+8.4 all laps, +3.2
   near the line; 326.9 at gap 0.5 to 1.0 s vs 323.7 at 1.0 to 1.5 s), the same direction as the back straight. The model
   finds no jump in the narrow window or with a quadratic, and the intervals still allow a few km/h. Not shown to be zero.
   Fixed-distance speed and `SpeedST` agree but are not independent evidence (section 5.3).
4. **Start straight: no jump,** consistent with Overtake adding little at about 290 km/h (the normal-mode deployment limit
   starts to fall there). A loose negative control, not proof; it was added after the other results, and the window covers
   only the part after the timing line (0 to 369 m), where Vmax occurs at a median 215 m (‡).
5. **Not shown:** that drivers used Overtake, the difference between Overtake and Boost, any effect on lap time or on
   overtaking.

---

## 6. Limits and threats to validity, ranked

1. **Detection-point placement.** The point is a guess (5174.9 m, T19's distance), the telemetry distance may be on a
   different reference line (156 m offset, unresolved), and the gap is read from a stream with records about 3 s apart.
   If the true point is elsewhere, `eligible` is misclassified near the 1 s line, which is the only place the design
   learns from. Misclassification near the line would bias the jump toward zero or blur it; the size and sign of the
   effect on the estimate were **not tested** (section 8).
2. **Clustering.** About 20 drivers contribute 1 to 23 laps each in the narrow window (NB[19], NB[23]); consecutive laps in
   a train have nearly the same gap, and the two straights of one lap are correlated. The random intercept handles driver
   level, not lap-to-lap dependence. The raw-mean error bars in 5.5 treat laps as independent and are too narrow.
3. **Bandwidth dependence.** Back straight: +2.8 / +4.6 / +7.2 / +7.9 at 0.3 / 0.5 / 0.75 / 1.0 s. Top straight: -0.2 / -0.7 /
   +1.9 / +3.2. The estimate depends on how much of the gap slope the model must absorb, and on few laps near the line
   (147 in the narrow window, 90 of them eligible). The narrow window was pre-specified, the sweep was not.
4. **Fixed-distance braking bias.** The secondary outcome and `SpeedST` are read after the Vmax position, where more eligible
   laps (about 19 to 21%) than not (7%) are already braking. They cannot be used to confirm the Vmax result.
5. **Eligibility is reconstructed, not observed,** and is intent to treat. The sources agree with each other (section 4),
   so this is a modelling limit, not a data conflict.
6. **Imbalance near the threshold.** Eligible laps have more MEDIUM tyres and come earlier in the race (both controlled for),
   and several drivers sit mostly on one side.
7. **Possible sorting.** 57 vs 33 laps within 0.3 s of the line (p = 0.015) may reflect a sloping distribution or drivers
   pushing to get inside 1 s.
8. **Multiple looks.** Several outcomes, windows and straights were examined with no correction. The sensitivity checks and
   `start_straight` were added after results were seen.
9. **One race.** Residual-vs-fitted, QQ and autocorrelation plots were not made (section 8).

---

## 7. Lines tried and shelved

**HMM (phase 1).** Two hidden Markov layers were fitted on the resampled telemetry: a fast layer within full-throttle
straight-mode samples (3 states) and a slow layer on sector-level observations of the 791 clean laps (4 states, semantic
labels never assigned). They were shelved on 2026-10-24: the project stopped decomposing battery charge and discharge,
the physically readable states (superclip, acceleration climb) can be read with simple speed and acceleration rules, and
the only label beyond those rules, `Boost_or_Overtake`, had insufficient evidence. The code, models and outputs are in
`_archive/`. Write-up: `_archive/Phase 1 HMM results and decision to shelve.md` (in Chinese) and
`_archive/reports/branch1a_hmm_report.md` (the earlier flat six-state HMM baseline). `_archive/` is git-ignored, so these
links work in a local checkout only.

**SoC reconstruction (ERS state of charge).** The ERS line (scripts 12 to 14, `ers_state_labels.py`) tried to reconstruct
battery state from speed and acceleration. It was judged unreliable on 2026-08-31 (constants unsourced, checks failing) and archived on 2026-10-11 (CLAUDE.md "Current state": the CdA sweep passed 0 of 20 cells, and the deploy-limit curve used in it was
wrong at every speed above about 290 km/h; the corrected curves are FIA Art. C5.2.8). Files: `_archive/soc_math_derivation.md`,
`_archive/reports/soc_diagnostics.md`, `_archive/reports/superclip_boundary_validation.md`. This paragraph is taken from
CLAUDE.md; the archived files were not re-read for this report.

---

## 8. Not done, and what f1_v2 picks up

**Not done.**
- Residual diagnostics for the mixed models (residual vs fitted, QQ, autocorrelation).
- Part 2 of the notebook: lap time on eligible vs not eligible laps (NB[51] says "Not yet done").
- Detection-point sensitivity: refit with the point moved by, say, plus or minus 100 and 200 m (suggested, not pre-specified).
- Any validation of `eligible` against real Overtake use (not public).
- Whether the telemetry distance and the corner distances share a reference line (the 156 m question).
- Clustering that accounts for consecutive laps in a train (for example clustering by driver, or by driver and stint).

**What f1_v2 picks up.** Per the wrap-up plan, f1_v2 (the lap-time energy optimisation) uses the v1 estimate as a validation
target: the back-straight jump (+4.609 km/h, 95% CI 1.413 to 7.804, narrow window; NB[23]) is the figure the lap-time model's
Overtake effect is checked against, with the caveat that it measures eligibility, not use. `regulation.py` (the FIA C5.2.8
deploy-limit curves) was not part of any v1 result and moves to f1_v2; the original sits in `_archive/scripts/ers_state_labels.py`
(`p_deploy_max_w()`). f1_v2's own plan is not in this repository.
