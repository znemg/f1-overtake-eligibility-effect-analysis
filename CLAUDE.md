# CLAUDE.md — F1 2026 Miami GP Decision Analytics Project

This file is standing context for every session in this repo. Read it before
doing anything else.

## How to work in this project (read this first)

- **Do not run any code automatically.** Write scripts, explain what they do
  section by section, and stop. I will run them myself and come back with
  output/questions. This applies to every task unless I explicitly say
  "go ahead and run it" in a specific message.
- **Read-only inspection is fine without asking** (e.g. checking a file's
  columns/shape to answer a question), but building or modifying any dataset,
  report, or pipeline step is write-the-code-and-stop.
- When you hand back a script, flag anywhere I should sanity-check the output
  myself rather than trust it blindly — especially anything involving
  time/unit conversions (see the sector-time bug below — that class of bug
  won't throw an error, it just silently corrupts data).
- Keep each processing step's output as an explicit, separate file/report
  rather than silently overwriting prior work, so earlier QC stays auditable.
  **This is why Branch 1a v2 (below) lives in new numbered scripts (06-08)
  rather than editing 04/05 in place** — it's a structurally different model
  (conditional branching + two timescales), not a patch to the old flat HMM.
- Python only for this project (not R) — see rationale in prior discussion:
  nested JSON handling, HMM/clustering/Shapley library maturity.

## Project scope

Single-race (2026 Miami GP) decision analytics and performance attribution —
how strategic decisions, driver behavior, vehicle characteristics, and race
conditions interact to produce outcomes. This is **not** race prediction.
Analytical lens prioritizes car/engineering behavior over driver-vs-driver
comparison (driver comparison is a secondary lens, not primary).

Methodological inspiration: baseball sabermetrics (*Statistical Thinking in
Sports*) — skill-vs-luck separation, hierarchical shrinkage, Shapley
decomposition, adapted to F1. Approach is ML-driven unsupervised discovery,
not hypothesis-first regression. Single-GP scope means n≈20 drivers per race
— regression-heavy or large-n methods are out of scope.

## Root question and branch structure — finalized wording, do not paraphrase away the specifics

Full bilingual version lives in `F1_questions_updated.docx` (supersedes any
earlier `F1_questions.docx`) — this section is the authoritative English
summary for quick reference.

**[ROOT] The energy allocation curve across the lap.** Across different
corner and straight terrain, does a driver's actual harvest/deploy
allocation track the theoretical marginal-utility curve implied by the
350kW rate cap and per-session harvest limits — and where does the gap
between actual and optimal allocation show up?

**Methodology note — what the "optimal curve" actually means.** This is
**not** a known, publicly available physical optimum — real power-unit
energy management strategy is proprietary team IP, and this project lacks
the vehicle mass, aero maps, and true battery SoC data needed to compute a
genuine physical optimum. The project substitutes an **empirical frontier**
for a theoretical physical optimum: within the Miami race itself, laps are
grouped by track segment (per `track_encoding.py`'s zones, see Layer 0
below), and the best-performing instances in each segment (by segment time or
harvest efficiency) define the practical frontier. The gap between other
drivers/teams and this empirical benchmark is the analysis target. This
relies entirely on the ~700–800 clean laps already available within this
single race — extending to multiple races is a separate, deliberate scope
decision, not a default, and should only be revisited if the single-race
sample proves insufficient.

**Analysis framework — Engine-family control.** For 2026, the Mercedes
power unit supplies four teams (Mercedes, McLaren, Williams, Alpine); the
Ferrari power unit supplies three (Ferrari, Haas, Cadillac). Any branch
comparing behavior across teams — especially Branch 3, and secondarily
team-level slices of Branches 2/4/5 — should default to comparing **within
an engine family** rather than pooling all 11 teams, to strip out engine
hardware as a confound. Primary comparison group: the four Mercedes-engine
teams. Secondary cross-check group: the three Ferrari-engine teams, to test
whether doctrine divergence within a shared engine family is a robust
pattern rather than a Mercedes-specific fluke. Known limitations to state
explicitly, not assume away: customer teams sometimes receive engine
upgrades later than the works team, so "same engine" doesn't guarantee
identical hardware all season; and chassis/cooling architecture itself
constrains available harvest strategy, so this only controls for engine
hardware, not aerodynamics cleanly.

**BRANCH 1 — Segment discovery: what the car is actually doing, corner by
corner. (Hard dependency — nothing downstream gets built before this is
validated. Branch 1a v2 is now complete enough to consume — see
Analysis Order below for what is active.)**
- *1a.* Can unsupervised segmentation recover a driving-state vocabulary
  without those states being predefined? **Superseded design as of
  2026-07-23 — see "Branch 1a v2" below.** The flat single-layer n=6 HMM
  (04/05, `pure acceleration / friction braking / lift-and-coast /
  engine-brake harvest / super-clipping`) is kept as an archived baseline,
  not deleted, but is no longer the active design.
- *1b.* Does the mix of discovered states vary systematically by terrain
  type — heavy-braking hairpin vs. medium-speed flowing corner vs.
  traction-limited corner exit vs. long straight — in a way consistent with
  harvesting being concentrated near top speed and on lift-off before
  hard-braking zones, and engine-brake harvest concentrated in low-gear,
  high-RPM deceleration zones? Now answerable more precisely via
  `track_encoding.py`'s zone definitions instead of the old arbitrary
  100m-near-corner threshold (see Layer 0 below).

**BRANCH 2 — Corner-exit deployment intensity.** At corner-exit segments,
does MGU-K deployment intensity scale with the length of the straight
ahead — i.e., is more energy committed on corner exits that feed longer
straights, where the resulting speed gain compounds over more distance?
Compare specifically corner-exits feeding into `max_kw=350` zones vs.
`max_kw=250` zones (Layer 0 zone table) as the primary contrast.

**BRANCH 3 — Harvest doctrine within an engine family (rewritten).**
Holding power-unit hardware constant, does the engine-family group
(primarily the four Mercedes-engine teams) show systematically different
harvest doctrines — friction-braking-heavy, lift-and-coast/super-clip-heavy,
or engine-brake-heavy — based on the behavioral segments discovered in
Branch 1? Cluster within the engine-family group without assuming a fixed
number of doctrines; let the data determine how many are statistically
supported. Relate discovered doctrine differences to this race's results
(grid position, pace, finishing position) to test whether doctrine
differences actually translate into results. Cross-check by repeating the
same analysis on the three Ferrari-engine teams as an independent second
sample. Primary battleground: Zone B (`back_straight`, T8→T11) — note this
is no longer "the one zone with no Overtake interaction": since Overtake
Mode eligibility is per-lap and usable anywhere (see Layer 0's 2026-07-23
correction), no zone is structurally immune to it. Zone B is still the best
practical choice for a "clean" doctrine comparison, just not for the reason
originally stated — it's the longest straight and the least likely place a
driver would *save* Overtake energy for (vs. spending it on the final
straight into Turn 1), not a zone Overtake physically can't reach.

**BRANCH 4 — Overtake Mode / Boost as a deployment decision under attack.**
**Mechanics corrected 2026-07-23 (was a real design error, not just an open
question) — see Layer 0.** Overtake Mode eligibility is earned at a single
detection point (near the last corner) based on gap-to-car-ahead on the
*previous* lap, and is then usable *anywhere* on the following lap — not a
same-lap, zone-restricted bonus as earlier drafts of this project assumed.
This means: (a) there is no spatial "activation zone" to compare against a
free-air straight — the comparison has to be "a lap where Overtake was
earned last time through the detection point" vs. "a lap where it wasn't,"
not "inside vs. outside a distance window"; (b) distinguishing a Boost
event from an Overtake-boost event now requires a **per-lap eligibility
flag** (was gap-to-car-ahead <1s at the detection point last lap?), which
this project does not yet have a data source for — OpenF1's `/v1/overtakes`
endpoint or a lap-by-lap gap/timing feed is needed before Branch 4 can
distinguish the two; until then, telemetry-only analysis should treat
"Boost or Overtake-boost" as one unresolved combined label, not force a
guess. Once eligibility data exists: does deployment behavior (timing,
intensity, and source) on an eligible lap differ systematically from a
non-eligible lap of equivalent length, and does that difference predict
overtake-attempt success — separating "attacked because energy was
available" from "attacked and it worked"?

**BRANCH 5 — Phase attribution to competitive advantage.** Using the
discovered behavioral segments as the decomposition basis, which state —
high-speed harvest, corner-exit deployment, or Active-Aero-linked drag
configuration — carries the largest Shapley weight in explaining a team's
sector-time advantage at this Grand Prix? Use `track_encoding.py`'s 6 zones
as the Shapley "players" (2⁶=64 coalitions, exact computation, no need for
Kernel SHAP approximation).

## v1 regression results (recorded 2026-11-30)

Notebook: `notebooks/06_v1_regression.ipynb`. **Supersedes every statement
below that the regression is not started**, and the old HMM-based
`deploy_used` design. Pre-specified 2026-11-19: MixedLM (driver random
intercept), jump at the 1 s eligibility threshold, controls = margin (slope
per side), Compound, TyreLife, LapNumber. 648 outcome laps (131 eligible);
narrow window |margin| < 0.5 s: 147 laps (90 eligible); wide window margin
-1 to 3 s: 343 laps (131 eligible). All three data checks pass.

**Jump in Vmax, km/h (95% CI)**

| Straight | Narrow | Wide | Wide + quadratic |
|---|---|---|---|
| back_straight (T8-T11) | +4.6 (1.4, 7.8) | +8.9 (7.0, 10.9) | +5.3 (2.3, 8.4) |
| top_straight (T16-T17) | -0.7 (-4.3, 2.9) | +4.6 (2.0, 7.2) | +0.9 (-3.1, 4.9) |
| start_straight (0-369 m, exploratory) | -0.8 (-4.3, 2.7) | -2.3 (-4.8, 0.1) | -1.2 (-5.1, 2.6) |

**Secondary, speed at fixed distance (narrow / wide):** back -0.6 (-4.7, 3.5)
/ +3.8 (1.4, 6.1); top -0.7 (-5.4, 3.9) / +1.5 (-1.3, 4.4).

**Robustness, `SpeedST` (pre-specified, run 2026-11-30), top_straight:**
narrow -1.0 (-6.0, 4.1), wide +1.6 (-1.2, 4.4), wide + quadratic +0.1
(-4.3, 4.5), driver fixed effects -1.2 (-5.0, 2.6); bandwidth 0.3 to 1.0 all
include 0; placebos include 0 (wide CIs). 791 clean laps, none missing. The
trap is at ~4655 m (median |telemetry - SpeedST| 1.0 km/h, mean 3.3), next to
the 4650 m fixed point, so `SpeedST` is **not independent** of the secondary
outcome and shares its early-braking bias. It confirms the measurement, and is
weak evidence about the bias.

**Raw mean Vmax, eligible minus not (no adjustment), all laps / within
0.5 s:** back +11.5 / +7.5; top +8.4 / +3.2; start +3.6 / -2.2.

**Sensitivity (exploratory, added after seeing results):**
- Driver fixed effects (narrow): back +4.9 (0.7, 9.1); top -0.6; start -0.4.
- Back, bandwidth 0.3 / 0.5 / 0.75 / 1.0: +2.8 (CI includes 0) / +4.6 / +7.2
  / +7.9. Drop-one-driver range +3.5 to +5.8, every CI above 0.
- Placebo cuts: no jump detected, but wide CIs (weak evidence).
- Density at the threshold: 57 vs 33 within 0.3 s (p=0.015), 13 vs 10 within
  0.1 s; reads as a sloping distribution, not clear sorting.

**Reading and implications**
1. Raw comparisons overstate the effect (back: +11.5 raw vs +4.6 at the
   threshold).
2. Back straight: moderate evidence of a gain, "plausibly about 3-5 km/h".
3. Top straight: **eligible laps (gap within 1 s) are faster in the raw
   data** (+8.4 all laps, +3.2 near the threshold; 326.9 at gap 0.5-1.0 s vs
   323.7 at 1.0-1.5 s), the same direction as the back straight. The model
   does **not** separate this from the gap trend: no jump in the narrow
   window or with a quadratic. So: pattern present, effect of eligibility not
   established (and not shown to be zero).
4. Start straight: no jump detected, consistent with Overtake adding little
   around 290 km/h (a loose negative control, not a proof). Vmax typically
   falls ~215 m after the line, before T1 braking.
5. Not shown: that drivers used Overtake, Overtake vs Boost, any effect on
   lap time or overtaking.

**Limits:** one race; few laps near the threshold; `eligible` is our
reconstruction (FastF1 interval stream, interpolated at a **guessed**
detection point, 5174.9 m; interval is to the car one position ahead);
fixed-distance speed is biased because more eligible laps have already braked
there (back 21% vs 7%, top 19% vs 7%); raw-mean error bars ignore
within-driver correlation.

**Not done:** residual plots, Part 2 (lap time), detection-point sensitivity
(suggested, not pre-specified). Notebook section 6 and README written
2026-11-30.

## Analysis order (updated 2026-10-24: HMM layers shelved, see first block)

**2026-10-24 decision — both HMM layers are shelved** (write-up:
`Phase 1 HMM results and decision to shelve.md`). The fast layer (script 05)
and slow layer (old 08) no longer feed downstream analysis: the project no
longer decomposes battery charge/discharge, the physically interpretable
states (Superclip, acceleration climb) are readable with simple speed/acc_x
rules, and `Boost_or_Overtake` has insufficient evidence (state 0's low
self-transition may just be truncation by the braking point; its
high-speed/flat-acceleration signature is consistent with slipstream; the
two checks that would confirm this — distance to braking point, gap to the
car ahead — were not run). Consequences:
- **Migration round 6 (`06_fit_slow_layer.py`, old 08) is cancelled** — not
  written. Script 05 stays as passed (Stage 2 round 5), pending the
  decision to archive it or keep it as a reference. The migration's old 07
  eligibility script is round 7 and is still active (renumbered below
  only if 06 is removed from the plan).
- **The original v1 regression design is dead.** Its response variables
  `deploy_used` / `deploy_frac` (defined in `prompt_regression_wrapup.md`,
  not in the repo) came from the fast layer and were never built. Open:
  end-of-straight speed with the gap to the car ahead controlled, or close
  v1 descriptively. Any Overtake analysis must control the gap to the car
  ahead (eligibility = within 1 s of the car ahead, so slipstream is
  confounded with eligibility).
- **Open items:** simple speed/acc_x analysis of Superclip and deployment
  (method to be discussed); whether 05/06 and notebooks 03/04 are
  archived or kept as reference; the fast-layer state count (migration notes
  say n=3, older notes say 4 physical states — n=3 was a design decision in
  old 07, not a BIC-adopted one).
- Kept: data cleaning and the 791 clean laps (scripts 01–04), the
  full-throttle/straight_mode population logic, the Overtake eligibility
  table, and the physical framing climb → high-speed decay → Superclip.

Older text below (2026-10-18) still describes the order before this
decision; items referring to the HMM or to the regression's HMM-derived
variables are superseded by the block above.

Branch 1a v2 is complete enough to consume (07 fast layer validated, 08 n=4
adopted). Order of work, decided by the user (reverses the 2026-10-11 plan,
which put the regression before the GitHub clean-up):

1. **Active now: code clean-up / GitHub-ready standardization**, carried out
   as the staged migration in `migration_plan.md` (see Current state for the
   last passed gate). Hard rule: no result may change.
2. **Then the v1 wrap-up logistic regression** (plan A0–A6: does Overtake
   eligibility predict deploy use on the following lap). Not started; the
   `prompt_regression_wrapup.md` referenced by the 2026-10-11 version of
   this section is not in the repo, and no regression script exists yet.
   It will be built on the migrated pipeline, so its script numbering
   follows the new 01–07 scheme.
3. **Then freeze v1** (tag `v1-final`); new work moves to the separate
   `f1_v2` optimization project. Branches 2–5 beyond the regression are not
   being pursued in v1.


## Layer 0 — Track & regulation encoding (`track_encoding.py`)

Generalized (not Miami-only) module, one `TrackProfile` per circuit. Lives
outside the numbered-script pipeline (used as a library by 06+ and by any
future track's analysis). Key design points:

- `TrackProfile.power_zones`: 6 hand-authored zones tiling the full lap
  (`start_straight`, `sector1_esses`, `back_straight`, `twisty_complex`,
  `top_straight`, `t17_18_19_complex`), each with `max_kw` (350 or 250) and
  `straight_mode` (bool). **These zone_name strings are our own descriptive
  labels, not official F1 terminology** — don't quote them as if FIA/F1.com
  used these names.
- The **350/250kW split itself** (as a regulation) is confirmed by multiple
  independent sources; the **exact spatial mapping** of which zone gets
  which kW value is our own inference (straight = high-power zone), not
  something any single source states as an explicit turn-by-turn map — treat
  as a testable hypothesis against real telemetry, not confirmed regulation
  text.
- **Overtake Mode mechanics corrected 2026-07-23** — an earlier design
  error, not just an open question. Previously modeled as a same-lap,
  zone-restricted bonus (`overtake_detection_m` T17→T18,
  `overtake_activation_m` T18→line→T1). Multiple independent sources
  (F1.com's own "Explained: the key terms" article, GPFans, RacingNews365,
  Silverstone, PlanetF1) now confirm this was wrong: detection happens at a
  **single point** (near the last corner, not a T17→T18 span), gap-to-car-
  ahead <1s there earns eligibility for the **entire following lap**, usable
  **anywhere** on that lap (one burst or spread out) — not a same-lap,
  zone-bound reward. `TrackProfile` no longer has an
  `overtake_activation_m` field at all (there is no spatial zone to encode);
  it has a single `overtake_detection_point_m` instead, and Miami's value
  (T19's distance, 5174.9m) is a best-guess placeholder, not a confirmed
  coordinate — no source gives Miami's exact detection-point distance.
  Actual per-lap Overtake eligibility requires gap/timing data this project
  does not yet have (OpenF1 `/v1/overtakes` or similar).
- **Correction, same date: "X-Mode"/"Z-Mode" are real F1-official terms**,
  not informal fan naming as an earlier version of this file claimed —
  multiple sources (including The Independent, ESPN Africa) confirm F1
  itself finalized "X (straight) mode" / "Z (corner) mode" as simplified
  terminology for Active Aero ahead of 2026. Safe to use these terms now.
- `track_length_m = 5412.0` — confirmed independently by the FIA's own
  Round 4 media fact sheet (`Length of lap: 5.412 km`), upgraded from an
  earlier lower-confidence citation.
- **New fact (2026-07-23): Start line / Finish line offset = 156m**, per the
  same FIA fact sheet. Cross-checked internally: 57 laps × 5.412km =
  308.484km vs. the FIA's stated `Total race distance: 308.326km` — a
  0.158km gap, matching the 156m offset almost exactly. **Not yet resolved:
  whether `cor.json`'s corner distances and the telemetry `distance` column
  are referenced to the same line** (start vs. finish) — this may explain
  the previously-observed gap between configured `track_length_m` and real
  telemetry's max observed distance (~5330-5405m). Check before trusting
  zone boundaries at the meter level.
- `load_corner_reference()`: generic loader for the FastF1 circuit-info
  corner schema (`{X, Y, Number, Letter, Angle, Distance}`), shared by
  `session.get_circuit_info()` and TracingInsights' `cor.json` (already
  cross-validated as identical for Miami — see Established data facts).
  **The `Angle` field is not a reliable corner-severity proxy** (e.g. T11 is
  officially a heavy-braking zone but has a low Angle magnitude) — don't use
  it as a stand-in for harvest-intensity or severity features; derive
  severity from telemetry speed deltas instead, or from XY-coordinate
  curvature if a continuous geometric measure is needed.
- `export_zone_reference_csv()`: exports the zone table (not telemetry) to a
  small, tool-agnostic CSV, so the zone definition doesn't only live inside
  Python — reusable per-track.
- Confirmed via Mercedes' official W17 tech spec: 4.0MJ max useable on-track
  energy storage, MGU-K stepped from 120kW→350kW, and **"Boost" and
  "Overtake Mode" are two distinct official replacements for DRS**, not two
  names for the same thing — supports keeping them as separate concepts in
  Branch 4 / Branch 1a v2 rather than merging them.

## Branch 1a v2 — Hierarchical behavior taxonomy (active design, 2026-07-23)

Supersedes the flat n=6 HMM as the active Branch 1a approach (04/05 kept as
an archived baseline, not deleted — see file inventory). Motivating problem,
distinct from the Task 1-5 data-QC work: telemetry's observable channels
(speed/throttle/brake/gear/distance) do not directly record the power
unit's true energy-management state — that has to be inferred, and not
every candidate distinction is equally inferable from the columns we have.
Design principle: **concentrate hidden-state inference only where genuine
ambiguity exists**; treat everything else as a deterministic/observed
covariate rather than wasting model capacity re-learning what's already
known.

### Observed covariates (not hidden)

- **`pedal_regime`** (derived from `throttle`/`brake`, priority order):
  `braking` (brake==1, regardless of throttle) → `full_throttle`
  (brake==0, throttle≥98, threshold configurable) → `partial_throttle`
  (brake==0, 0<throttle<98) → `coasting` (brake==0, throttle==0).
  **`partial_throttle` was a coverage gap in the first draft of this design
  (a large fraction of samples — corner-exit throttle ramp-up — didn't fit
  any of the original 3 buckets) and was added to make the taxonomy
  exhaustive.**
- **`zone_name`/`max_kw`/`straight_mode`/`near_overtake_detection_point`**
  — from Layer 0, joined by `distance`. **`overtake_activation_zone` no
  longer exists as of the 2026-07-23 Overtake Mode mechanics correction**
  (see Layer 0) — there is no spatial activation zone to join.
- **`tyre_compound`/`tyre_age`** — from existing lap metadata, not a hidden
  chain (see Established data facts: direct proxies cover most of the
  variance; only residual severity would be genuinely hidden, and that's
  deferred until diagnostics show the covariate isn't enough).
- **`sector`** (1/2/3, from the already-QC'd `Sector1/2/3Time` columns) —
  the slow layer's time index. Not the same granularity as `zone` — zone
  conditions the fast layer, sector paces the slow layer. Don't conflate
  the two.

### Fast layer — hidden state, only within `full_throttle & straight_mode==True`

3 states, not 4 (corrected from an earlier draft): **Deploy-normal**,
**Superclip**, **Anomalous-high-power**. `full_throttle` samples where
`straight_mode==False` are labeled `Deploy-normal` deterministically, not
run through the HMM (250kW-capped technical zones aren't expected to trigger
the superclip mechanism on the short bursts available there — a
simplification to validate, not an established fact).

**Boost vs. Overtake-boost split — redesigned 2026-07-23, previous version
was based on a mechanics error.** The original plan was a deterministic
post-hoc relabel keyed on a spatial `overtake_activation_zone` — that zone
turned out not to exist (see Layer 0's correction: Overtake eligibility is
per-lap and usable anywhere, not tied to any distance window). Zone alone
can no longer distinguish Boost from Overtake-boost.

**Current state: this split is blocked on data this project doesn't have
yet.** The only thing that actually distinguishes the two is a per-lap
boolean — was this driver within 1s of the car ahead at the detection point
on the *previous* lap? That requires a gap/timing data source (OpenF1
`/v1/overtakes` or equivalent) not yet wired into the pipeline. Until that
exists:
- Do **not** guess the split from zone or any telemetry signature — there
  isn't one; Boost and Overtake-boost should be physically identical in the
  emission signals available here.
- Keep `Anomalous-high-power` as the terminal label for now (rename to
  something like `Boost_or_Overtake` if that's clearer downstream), and
  treat the Boost/Overtake distinction as a Branch 4 problem to solve once
  eligibility data is available, not a Branch 1a v2 problem.
- **Resolved (checked 2026-10-12):** `07_fit_fullthrottle_hmm.py`'s saved
  output already uses the single `Boost_or_Overtake` label — it was written
  after the last code change (Jul 23 14:31 vs. 12:41). No re-run needed.

Emission signals (per telemetry sample): speed deviation from the same
driver's 5-lap rolling baseline at that distance; `acc_x`.

Transition structure: Deploy-normal ↔ Superclip transitions freely
estimated; `Anomalous-high-power` self-transition initialized low (it's a
brief pulse, not a sustained state) — initialization only, not a hard
constraint; Baum-Welch converges the actual values.

### Slow layer — hidden state, sector-level (H/M/L_harvest/L_derate ladder)

Adapted from the reference paper (`2603.01290v3`, Opponent State Inference
under Partial Observability), but **not copied wholesale** — see rationale
below.

- **Level count is not fixed at 4.** Test 3 levels (`Ample` = merged H+M /
  `L_harvest` / `L_derate`) against 4 levels (`H`/`M`/`L_harvest`/
  `L_derate`) via BIC/AIC, same methodology already used for the fast-layer
  n=4/6/8 comparison in the old 04/05 pipeline — don't assume 4 is right
  just because the reference paper used 4; that number was derived for a
  different problem (opponent attack/defend decisions), not driver-behavior
  attribution.
- **Why L_harvest/L_derate still matters here even though this isn't
  opponent inference:** SoC is unobservable to a third-party analyst
  regardless of whose car it is (see Established data facts) — the paper's
  core problem (inferring hidden energy state from indirect signals)
  genuinely transfers. And the harvest/derate distinction is directly the
  thing Branch 3 (harvest doctrine) wants to measure: is a team conserving
  deliberately, or genuinely depleted.
- **Override Mode (available/spent) and tyre degradation are deliberately
  NOT separate hidden dimensions here** (unlike the reference paper's 40
  states) — Override/Overtake status is deferred to Branch 4 (proximity-
  gated, opponent-relative, doesn't apply across 80%+ of the lap); tyre
  degradation is a covariate (see above), not inferred.
- Emission signals (per sector, 4 of them — a 5th, "recharge intensity
  normalized by session MJ cap," was considered and dropped: it would
  require a third-party energy-estimate model, adding a layer of
  uncertainty on top of an uncertainty, given confirmed unavailability of
  true SoC):
  1. `Δv_trap` — only meaningful for the sector containing Miami's official
     speed trap; leave NaN elsewhere, don't fabricate a value.
  2. `Δt_sector` — from the already-QC'd `Sector1/2/3Time`, relative to the
     same driver's 5-lap rolling baseline.
  3. `δ_throttle` — fraction of `full_throttle & straight_mode==True`
     samples in that sector with speed below baseline (the reference
     paper's key L_harvest/L_derate discriminator).
  4. Fast-layer `Superclip` occupancy fraction within that sector — a
     signal this project has that the reference paper's opponent-inference
     setup didn't (it can only see sector-level aggregates of someone
     else's car; here we have our own fast-layer decode to aggregate from).
     Should correlate with (3); persistent disagreement between the two is
     a diagnostic signal something is wrong with the fast- or slow-layer
     design, not just a nice-to-have.
- Transition structure: `L_derate→H` and `L_harvest→H` initialized to very
  low probability (not hard zero — allow Baum-Welch to override with strong
  evidence), everything else freely estimated.

### Track-map output

Every telemetry sample carries `distance` → joins to Layer 0's zone. Plan:
Viterbi-decode fast layer → attach `pedal_regime`-derived labels for the
other 3 regimes → aggregate behavior-label frequency by distance bin →
visualize distribution along the track map. This is the mechanism for "see
where on track behavior differs by driver/team," not a separate model.

### Known modeling issues (recorded 2026-10-12, not yet fixed)

Found during the migration's Stage 0 inventory. The migration must not
change any result, so these are kept as-is through the refactor and only
considered for fixing afterwards, each as its own announced change.

- **07 (and 10): HMM sequences cross braking/coasting gaps.** `lengths` is
  built per `(Driver, LapNumber)`, so one sequence holds every
  `full_throttle & straight_mode` sample of a lap in distance order. The
  model therefore learns "transitions" between samples that are not
  adjacent on track (e.g. end of `back_straight` → start of
  `top_straight`). The assert message in 07 says the opposite (runs of
  consecutive samples, no cross-gap transitions); the code, not the
  comment, produced the current results.
- **Rolling-baseline `min_periods` differs between layers.** 07/10's
  `speed_baseline_5lap` uses `min_periods=1` (a baseline can come from a
  single prior lap), while 08's `delta_t_sector`/`delta_v_trap` use
  `min_periods=5` (NaN until 5 prior clean laps). Early-race fast-layer
  `speed_dev` is therefore noisier than the slow layer's baselines, and
  the two layers aren't treating the start of a driver's race the same way.
- **hmmlearn's `monitor_.converged` is also True when EM hits `n_iter`**
  (hmmlearn 0.3.3: `iter == n_iter or ΔLL < tol`). The `valid` checks in
  07/08/10 rely on it, so runs that stopped at the 100-iteration cap count
  as converged. Checked 2026-10-12: the adopted 07 n=3 model stopped at
  100/100 with last ΔLL = 0.00114 (tol 0.001) — practically, not strictly,
  converged. The adopted 08 n=4 model genuinely converged (43 iterations).
  Also at the cap: 08 n=6 and n=8 (n=8 last ΔLL = 2.25, consistent with
  its "degenerate" verdict), and sweep n=5/7/8/9/10.
  **Future fix (after the migration, not during it):** require
  `model.monitor_.iter < model.n_iter` explicitly in the `valid` check
  (in addition to `converged`), and report how many seeds per n hit the
  cap. This will change which seeds count as valid, so it is a deliberate,
  separately reviewed change with its own before/after comparison.

## Data sources

- **TracingInsights 2026 repo** (`github.com/TracingInsights/2026`) — primary
  telemetry source. Path structure: `{Event}/{Session}/{Driver}/{lap}_tel.json`.
  Channels in the `tel` dict: `time, distance, rel_distance, speed, throttle,
  brake, gear, rpm, acc_x, acc_y, acc_z, x, y, z, DriverAhead,
  DistanceToDriverAhead, drs`. Also per-session: `corners.json`,
  `drivers.json`, `rcm.json`, `session_laptimes.json`, `weather.json`.
- **TracingInsights CSV export tool**
  (tracinginsights.com/analysis/download-raw-data/) — source of the laps CSV
  and weather CSV. These match FastF1's `Session.laps` /
  `Session.weather_data` schema almost exactly (TracingInsights builds on
  FastF1).
- **FastF1 API** (`docs.fastf1.dev`) — used for `session.results`,
  `session.race_control_messages`, `session.track_status`,
  `session.get_circuit_info()`, `session.event`. Treat as a cross-check /
  supplementary source, not a telemetry replacement — the JSON telemetry
  above already has channel-level data.
- **FastF1 timing stream (since 2026-10-16) — source of the gap to the car
  ahead** for the per-lap Overtake-eligibility flag (gap <1s at the
  detection point, previous lap). `fastf1.api.timing_data()` →
  `stream_data["IntervalToPositionAhead"]`: ~25 updates per lap per driver
  (median 3.8s apart), raw text values (`"+0.523"` = gap in s; `"LAP n"` =
  race leader, no car ahead; `"1L"`/`"2L"`/... = lapped), timestamped in
  session time — the same clock as car data `SessionTime` and the laps
  table's `LapStartTime`, so no UTC conversion is needed. `fastf1.api`
  warns it may become private in a future release, so FastF1 must stay
  pinned (built and checked on 3.8.3). Downloaded by `scripts/01_fetch_data.py`
  to `data/raw/fastf1_interval_stream.parquet`.
- **OpenF1 API** (`openf1.org`) — **no longer used as of 2026-10-16.** Its
  `/v1/intervals` stream (same official timing feed, ~4s cadence) supplied
  the gap to the car ahead in old `09_fetch_overtake_eligibility.py`; it was
  replaced by the FastF1 timing stream above so FastF1 is the only API the
  pipeline downloads from. Old 09 still calls OpenF1 live and is kept only
  as the reference for the one-off OpenF1-vs-FastF1 eligibility comparison
  in migration Stage 2. `/v1/overtakes` was never used.
- **Jolpica-F1 API** (`jolpi.ca`) — grid positions, DNF/retirement reasons,
  not yet used.
- **TracingInsights-Archive** — 2018–2025 historical data, same schema,
  potential future pre/post-2026 comparison (not yet in scope).
- **Official circuit guide** (F1.com) and **FIA Round 4 media fact sheet** —
  Layer 0's zone/regulation sourcing (see above).
- **Mercedes-AMG F1 official W17 technical specification page** — power
  unit hardware facts (see Layer 0 above).

## Established data facts — don't re-derive, use these

- **`drs` field is unreliable for 2026 Overtake Mode detection** (legacy
  field, stale) — infer Overtake Mode from other signals instead.
- **`brake` is binary (0/1), not continuous pressure.** Braking *intensity*
  must come from `acc_x`, not from `brake` itself.
- **Battery/MGU-K state-of-charge is not available from any public source**
  — true for any car, not just rivals; this is why Branch 1a v2's slow layer
  is a genuine inference problem even for the analyzed team's own car.
- **Real per-lap energy throughput ceiling is ~9–13MJ vs. a 4MJ storage
  cap** (4MJ confirmed by Mercedes' official W17 spec) — super-clipping and
  engine-brake harvesting are mechanically distinct behaviors, both relevant
  to Branch 3.
- **"Manual Override Mode" and "Overtake Mode" are the same system**, not
  distinct regimes. **"Boost" is a separate, distinct official mode**
  (unconstrained, not proximity-gated, capped at +150kW above baseline as of
  the Miami regulation tweak) — don't merge Boost and Overtake Mode into one
  concept; Mercedes' own W17 materials describe them as the two separate
  replacements for DRS.
- **Lead-car derating above 290km/h is continuous physics** (battery-state
  linked), not a discrete mode.
- **ERS-K deploy power limit — exact piecewise curves, FIA 2026 Technical
  Regulations Article C5.2 (confirmed 2026-08-30, primary text, not a
  secondary summary).** `C5.2.7`: absolute DC power cap, flat **350kW**,
  applies symmetrically to both deploy and harvest. `C5.2.8`: an
  additional, deploy-only, speed-dependent cap — the effective deploy limit
  is `min(350kW, applicable C5.2.8 branch)`:
  - **i. Overtake not active (normal mode):** `P(kW) = 1800 − 5×v(kph)` for
    `v<340`; `P(kW) = 6900 − 20×v(kph)` for `340≤v<345`; `P(kW) = 0` for
    `v≥345`.
  - **ii. Overtake active:** `P(kW) = 7100 − 20×v(kph)` for `v<355`;
    `P(kW) = 0` for `v≥355`.
  - **iii. Race/Sprint, specified circuit sectors (subject to Art. B7.2):**
    `P(kW) = 250` for `v<310`; `P(kW) = 1800 − 5×v(kph)` for `310≤v<340`;
    `P(kW) = 6900 − 20×v(kph)` for `340≤v<345`; `P(kW) = 0` for `v≥345`.
  - **290kph and 337.5kph are derived intersections, not independent
    regulatory constants** — `1800−5v=350 ⟹ v=290` (where the normal-mode
    curve meets the flat 350kW cap) and `7100−20v=350 ⟹ v=337.5` (same,
    Overtake curve). Below the intersection the flat cap binds; above it
    the speed formula binds.
  - **Correction, supersedes an earlier entry:** the taper terminus for
    *normal* mode is **345kph, not 355** — 355 applies only to the
    Overtake curve. An earlier version of this file recorded "350 or 355,
    sources disagree" — that was wrong, sourced from secondary web
    material. A still-earlier LLM-generated project summary that gave
    345 (normal) / 355 (Overtake) was **correct** and was wrongly
    overruled during a later pass; its article-number citations
    (C5.2.7, C5.2.8.i) were also correct.
  - **The taper is piecewise-linear with a slope change at 340kph, not a
    single linear ramp.** Code previously modeled it as
    `350×(355−v)/(355−290)` (a single straight-line approximation) — that
    formula is wrong at every point above ~290kph and its error grows to
    +54kW at v=345 (predicts ~54kW deploy still available where the real
    limit is exactly 0). The correct normal-mode slope is exactly
    **−5kW/kph**, not the approximation's implied −5.38.
- **20 Apr 2026 FIA regulation refinements, effective from Miami** (agreed
  after the first three 2026 events; every item below applies to this
  race's data) —
  source: https://www.fia.com/news/refinements-2026-fia-formula-1-regulations-agreed-all-stakeholders
  - **"Specified circuit sectors" (C5.2.8.iii) is now geometrically
    defined** — previously the highest-value unconfirmed fact in this
    project: "MGU-K deployment is maintained at 350kW in key acceleration
    zones (from corner exit to braking point, including overtaking zones)
    but will be limited to 250kW in other parts of the lap." Constructible
    from `corners.json`/`track_encoding.py`. **One ambiguity remains,
    handled as a reported bound, not resolved by guessing:** "key" implies
    a subset of corner exits, not all of them — Reading A (every
    corner-exit→braking segment gets 350kW) vs. Reading B (only designated
    straights/overtaking zones get 350kW, technical section T11–16 falls
    under 250kW). Both readings are run in parallel and reported side by
    side.
  - **Superclip peak raised 250kW→350kW, including in Race conditions,
    from Miami onward** — this is **date-dependent**: Miami is the first
    event on the post-change side, so the pipeline's existing symmetric
    ±350kW harvest bound is correct for Miami but would be wrong applied
    unchanged to the first three 2026 races.
  - **Recharge cap 8MJ→7MJ is stated under the "Qualifying" heading only**
    (unlike the superclip bullet immediately below it in the same
    announcement, which explicitly says "also applied in Race
    conditions") — treat 7MJ as qualifying-specific; the Miami **race**
    harvest cap remains unconfirmed (see Open questions). The number of
    events with alternative lower energy limits was also expanded from 8
    to 12 races for the season — Miami's membership in that list is
    unknown.
  - **Superclip 2–4s duration target is now FIA-primary-sourced** (was
    previously a secondary-source note) — still **design intent, not a
    hard regulatory limit**, and measured duration remains a lower bound
    only (sub-threshold diversion is undetectable in telemetry) — must not
    be used as a hard gate.
  - **Boost confirmed capped at +150kW** (or the car's power level at
    activation if higher) — consistent with what this file already
    recorded; confirms Boost has no separate 350kW-style curve of its own.
  - **New regulatory basis (in addition to the standing-start one) to
    exclude lap 1:** a "low power start detection" system, tested at
    Miami specifically, can trigger **automatic MGU-K deployment**
    independent of driver intent on cars with abnormally low
    post-clutch-release acceleration.
  - **Energy counter reset at the start of the formation lap** — defines a
    counter origin, but does **not** establish that SoC is at the window
    ceiling at that point; must not be used to assume that.
- **Weather join must use `direction='backward'`**, not `'nearest'`, on
  `LapStartTime` (or `Time`, document which), tolerance ~90s — `'nearest'`
  can pull a future weather reading relative to the lap. This was a
  corrected error in this project; don't reintroduce it.
- **`Sector1Time`/`Sector2Time`/`Sector3Time` in the laps CSV are already
  float seconds** — never call `pd.to_timedelta()` on them without
  `unit='s'` (or at all, since they don't need it). Doing so silently
  truncates them into near-zero nanosecond values with no error thrown. This
  was a real bug caught in this project — always include a regression check
  (`Sector1Time + Sector2Time + Sector3Time ≈ LapTime_in_seconds`) after any
  script that touches these columns.
- **Clean-lap filter (Miami GP, validated across two independent sources):**
  `is_green` (`TrackStatus=='1'`) & not pit in/out & `IsAccurate==True` & not
  in the Safety Car window (laps 6–11 — the *only* caution period in the
  race, confirmed via `race_control_messages.csv` and `track_status.csv`
  agreeing) & not an incident lap. Multi-digit `TrackStatus` codes (`12`,
  `41`, `24`, `124`) are within-lap status-change concatenations, not
  separate incidents — all trace back to the single SC period plus scattered
  local yellows.
- **Confirmed 2026-07-24: Overtake Mode is disabled during Safety Car
  periods, and only re-enabled once every car has passed the detection
  point at least once after the SC period ends** (not immediately when SC
  ends) — confirmed via web search corroborating a direct video-recording
  observation. Overtaking itself is also prohibited under SC/VSC generally
  (standard F1 rule, not 2026-specific). **This does not replace the
  rolling-baseline SC-contamination diagnosis below — the observed extreme
  `delta_t_sector` values in laps 11-16 are already fully explained by
  baseline dilution alone (magnitude and decay-shape both check out).**
  What this new fact *does* suggest: after fixing the baseline computation
  to exclude SC-period laps, watch for a smaller, genuine residual
  "faster than normal" signal in the first lap(s) right after the restart
  (once cars cross the detection point again) — plausibly real
  banked-energy + restored-Overtake-Mode behavior, not noise, and worth
  its own look rather than being filtered away as another artifact.
- **Root cause found and being fixed (2026-07-24): `08_fit_energy_ladder_
  hmm.py`'s rolling baselines (`delta_t_sector`, `delta_v_trap`) and its
  `all_driver_laps` cross-join skeleton do not apply this project's
  clean-lap filter.** Diagnosed via an extreme-`delta_t_sector` state
  (n=3 candidate's state 0: mean -9.5s; n=4's state 3: mean -11.2s, both
  with high self-transition ~0.86-0.91) appearing in both slow-layer BIC
  candidates. Confirmed (not just suspected) by checking the LapNumber
  distribution of `delta_t_sector < -5` rows: 237/241 fall in laps 11-16,
  matching the SC window (6-11) plus the 5-lap rolling-baseline lag almost
  exactly, with a decay shape consistent with linear dilution of SC laps
  out of the trailing window. Fix in progress: apply the clean-lap filter
  before computing rolling baselines (on the filtered driver-lap
  subsequence, not calendar LapNumber) and to the `all_driver_laps`
  skeleton itself; re-run and re-compare BIC/AIC once fixed — the current
  n=3 vs. n=4 comparison is not yet trustworthy, since a contaminated
  extreme state distorts both the log-likelihood and the other states'
  fitted means.
- **GAS and LAW retired from the same Turn 17 collision** (laps 8–9) — not
  two independent retirements. `session.results['Status']` only says
  generic "Retired" for all DNFs; the real cause comes from
  `race_control_messages`. HUL and HAD have no race control mentions —
  likely mechanical retirements with no reportable incident.
- **FastF1's circuit corner/marshal data matches the existing
  `corners.json` exactly** (19 corners, rotation 2.0°, ~0.00 coordinate
  deviation) — no discrepancy between sources, safe to treat as one
  consistent reference. Same schema also confirmed to match
  `session.get_circuit_info()`'s corner output generically (not
  Miami-specific), which is what makes `track_encoding.py`'s
  `load_corner_reference()` reusable across tracks.
- **`Angle` field in the corners data is not a reliable severity proxy** —
  e.g. T11 is officially a heavy-braking zone but has low Angle magnitude.
  Don't use Angle as a stand-in for corner severity or harvest-intensity
  features; derive severity from telemetry speed deltas, or from
  XY-coordinate curvature if a continuous geometric measure is needed.
- **Reddit thread used for early ideation is background only** — research
  questions must stand independently, never cite it directly.
- **2026 engine-family groupings:** Mercedes power unit → Mercedes, McLaren,
  Williams, Alpine. Ferrari power unit → Ferrari, Haas, Cadillac. Red Bull
  Powertrains (Ford) → Red Bull, Racing Bulls. Honda → Aston Martin. Audi →
  Audi (in-house). Constructor points spread within the Mercedes-engine
  group as of mid-July 2026 is large (Mercedes ~333, McLaren ~179, Alpine
  ~60, Williams ~11) — supports the premise that within-engine-family
  results diverge a lot, i.e. hardware isn't the dominant driver of outcome
  and there's real strategy variance worth analyzing. These standings will
  keep moving over the season — re-check before citing specific numbers.
- **Miami-specific track length: 5412m**, independently confirmed by the
  FIA's own Round 4 media fact sheet (upgraded confidence from an earlier
  lower-confidence citation). **Start/Finish line offset: 156m** — see
  Layer 0 above; not yet reconciled with the telemetry-distance discrepancy.
- **The 350kW/250kW MGU-K zone split's exact spatial mapping in
  `track_encoding.py` is our own inference, not a confirmed regulation
  map** — the split's existence is multiply-confirmed, its precise
  turn-by-turn location is not. Treat as testable hypothesis (see Layer 0).
- **RESOLVED 2026-07-23 (was previously listed as unresolved): Overtake
  Mode's earned energy is usable following-lap, anywhere on that lap** —
  confirmed by F1.com's own "Explained: the key terms" article plus
  multiple independent media sources, overturning this project's earlier
  same-lap/zone-restricted assumption (which had come from one circuit-guide
  reading). See Layer 0 for the full correction and its downstream impact on
  `track_encoding.py` and Branch 1a v2's Boost/Overtake-boost split.
- **New data gap surfaced by the above:** no per-lap Overtake-eligibility
  flag (gap-to-car-ahead <1s at the detection point, previous lap) exists in
  this project yet. Blocks Branch 4 and the Boost/Overtake-boost split in
  Branch 1a v2 — see both sections above.
- **"X-Mode"/"Z-Mode" terminology correction (2026-07-23):** an earlier
  version of this file called these "likely informal, not official" — that
  was wrong. Multiple sources confirm F1 itself finalized this as simplified
  official terminology for Active Aero. Safe to use.

## Open questions / not yet decided

- Whether unsupervised segment discovery + physics-consistency validation is
  a sufficient standalone contribution, or needs a supervised/rule-based
  companion.
- Whether a rule-based segmentation fallback should be scoped in from the
  start (in case the HMM doesn't validate cleanly).
- Whether a pre/post-2026 same-track comparison (via TracingInsights-Archive)
  is an acceptable scope extension.
- Slow-layer level count (3 vs. 4) — pending BIC/AIC comparison, see Branch
  1a v2.
- Whether `cor.json`/telemetry `distance` reference the same line (start vs.
  finish) given the newly-confirmed 156m offset — see Layer 0.
- Whether tyre-degradation residual (beyond age+compound covariates) is
  large enough to warrant promoting it to a genuine hidden chain later.
- **Which reading of "key acceleration zones" (Art. C5.2.8.iii, see
  Established data facts) is correct** — Reading A (every corner-exit→
  braking segment at 350kW) vs. Reading B (only designated straights/
  overtaking zones at 350kW, technical section T11–16 at 250kW). The FIA
  wording "key" implies a subset, so this is deliberately handled as a
  reported bound (both readings run in parallel), not resolved by
  guessing.
- **The Miami race harvest cap remains unconfirmed.** The 7MJ figure from
  the 20 Apr 2026 announcement is qualifying-specific; the
  alternative-lower-limit list was expanded from 8 to 12 races for the
  season and Miami's membership in it is unknown. Test E stays a loose
  upper-bound check against the Art. 5.4.7 9MJ ceiling, not a confirmed
  Miami-specific value.
- **No clean corner-exit marker exists in the current data.**
  `cor.json`/`load_corner_reference()` gives one `Distance` per numbered
  corner (entry-ish reference point only) — there is no encoded apex,
  exit, or throttle-on transition. `build_deploy_zone_mask()`'s Reading
  A/B (see above) is therefore built from `track_encoding.py`'s existing
  hand-authored `power_zones` straight/non-straight boundaries, not from a
  geometrically derived corner-exit point — this is a real gap in the
  precision of the zone mask, not a solved problem, and should be
  revisited if a sharper geometric or `Brake`-channel-derived exit marker
  is ever built.

## File inventory (update paths if the working folder moves)

As of 2026-07-16 the project root was reorganized into subfolders (was
previously flat). Update this section any time a file's location changes.

```
f1/
├── CLAUDE.md
├── track_encoding.py             Layer 0, generalized across circuits,
│                                 not Miami-specific — library, not a
│                                 numbered pipeline step
├── scripts/                     numbered pipeline scripts, run in order
│   ├── 01_fetch_fastf1.py
│   ├── 02_build_master_laps.py
│   ├── 03_build_resampled_dataset.py
│   ├── 04_fit_hmm.py             ARCHIVED BASELINE as of 2026-07-23 — flat
│   │                             n=6 HMM, kept for comparison, not the
│   │                             active Branch 1a design. See known
│   │                             `hmm_n6.joblib` staleness issue below,
│   │                             still unresolved, still applies to this
│   │                             archived version.
│   ├── 05_finalize_hmm_and_label.py   ARCHIVED BASELINE, same caveat
│   ├── 06_build_behavior_covariates.py   Branch 1a v2 — pedal_regime +
│   │                                     zone join + tyre covariate,
│   │                                     deterministic, no model fitting
│   ├── 07_fit_fullthrottle_hmm.py        Branch 1a v2 — fast layer,
│   │                                     3-state, full_throttle &
│   │                                     straight_mode subset only.
│   │                                     UPDATED 2026-07-24: Boost/
│   │                                     Overtake-boost post-hoc split
│   │                                     removed (zone-based rule
│   │                                     invalidated), terminal label is
│   │                                     `Boost_or_Overtake`. Script and
│   │                                     its saved output are both
│   │                                     current (checked 2026-10-12) -
│   │                                     no re-run needed.
│   └── 08_fit_energy_ladder_hmm.py       Branch 1a v2 — slow layer,
│                                          sector-level. UPDATED
│                                          2026-07-27: clean-lap filter
│                                          fix + per-sector z-scoring both
│                                          implemented and verified (see
│                                          Established data facts and
│                                          Current state below). n=4
│                                          adopted after a 3-8 sweep with
│                                          confound/run-length/duplicate-
│                                          state diagnostics; semantic
│                                          (H/M/L_harvest/L_derate)
│                                          labeling of the 4 states not
│                                          yet done.
│   (branch1a_hmm_fit_and_label.ipynb also present - notebook version of
│   04+05, not actively used per latest instruction, kept for reference)
├── data/
│   ├── raw/                     source data, read-only, never edit in place
│   └── processed/                pipeline-built tables, safe to regenerate
├── models/                      fitted HMM + scaler
│   └── candidate_models/        n=4/6/8 (+ sensitivity-check variants) —
│                                 archived-baseline candidates (04/05)
├── diagnostics/                 plots + per-state tables
└── reports/                     .md writeups, one per pipeline stage
```

**`data/raw/` (read-only, never edit in place):**
- `2026-Miami Grand Prix-Race.csv` — laps table, TracingInsights CSV export tool
- `2026-Miami Grand Prix-Race-weather.csv` — weather table, same export tool
- `session_results.csv`, `race_control_messages.csv`, `track_status.csv`,
  `circuit_info_fastf1.json`, `event_info.json` — FastF1 API pull
  (`01_fetch_fastf1.py`)
- `Miami_Race_cor.json` — used ONLY as the comparison target in
  `01_fetch_fastf1.py`'s FastF1-vs-existing-corners cross-check; NOT used
  anywhere else in the pipeline. Do not read this file for corner geometry
  in any new script — the canonical corners source is
  `Miami Grand Prix/Race/corners.json` under the external TracingInsights
  telemetry folder (different schema, same underlying data — see
  `05_finalize_hmm_and_label.py`'s docstring for the schema difference).
  `track_encoding.py`'s `load_corner_reference()` accepts either schema
  variant generically.
- `Miami_Practice1_cor.json` — **confirmed unused**, zero references
  anywhere in scripts/reports/CLAUDE.md. Leftover from an early exploratory
  step before the project focused on the Race session only. Candidate for
  deletion if disk space matters; harmless to leave.
- (External, outside this project folder entirely — never moved):
  `Miami Grand Prix/Race/{DRIVER}/{lap}_tel.json` per-lap telemetry, and
  `Miami Grand Prix/Race/corners.json`, `drivers.json`, `rcm.json`,
  `session_laptimes.json`, `weather.json` — TracingInsights per-session files

**`data/processed/` (pipeline-built, regenerable by re-running scripts/):**
- `laps_weather_merged.csv`, `master_laps_metadata.csv` — from
  `02_build_master_laps.py`. Weather merge uses
  `merge_asof(direction='backward')` on `LapStartTime` (an earlier
  `'nearest'` version was corrected and superseded — don't reintroduce it).
  Sector-time dtype bug fixed with a regression check that raises if it
  ever fails again.
- `resampled_telemetry.parquet` — from `03_build_resampled_dataset.py`.
  844,187 rows (791 clean_telemetry_lap laps × ~1067 grid points each, 5m
  distance grid), includes engineered features + rule-based baseline label.
- `branch1a_state_labeled_telemetry.parquet` — from
  `05_finalize_hmm_and_label.py` (ARCHIVED BASELINE). Same shape as
  `resampled_telemetry.parquet` plus `hmm_state`/`hmm_state_label` columns.
- `behavior_covariates.parquet` — from `06_build_behavior_covariates.py`
  (Branch 1a v2, not yet built). Same shape plus `pedal_regime`,
  Layer-0 zone columns, tyre covariates.
- `zone_reference.csv` — from `track_encoding.py`'s
  `export_zone_reference_csv()`, tool-agnostic zone definition table.

**`models/`:**
- `branch1a_feature_scaler.joblib` — `StandardScaler` fit on the 5 HMM
  features, from `04_fit_hmm.py` (ARCHIVED BASELINE).
- `branch1a_hmm_model.joblib` — the finalized n=6 model from the ARCHIVED
  BASELINE, written by `05_finalize_hmm_and_label.py`.
- `candidate_models/hmm_n{N}[_covfull][_mincovarX].joblib` +matching
  `_ll.txt` — every fitted candidate from `04_fit_hmm.py` (ARCHIVED
  BASELINE), kept for the model-selection record (log-likelihood, BIC, AIC
  per file).
  **Known issue (2026-07-16, still unresolved):** `candidate_models/
  hmm_n6.joblib` was overwritten during later debugging/testing with a much
  weaker fit (log-likelihood ~8.1M) than the one `reports/
  branch1a_hmm_report.md` describes and was built from (~46.4M).
  `models/branch1a_hmm_model.joblib` + `data/processed/
  branch1a_state_labeled_telemetry.parquet` + everything in `diagnostics/`
  are still consistent with the ORIGINAL good fit (all last written
  2026-07-14, before the overwrite) — those are trustworthy. Only
  `candidate_models/hmm_n6.joblib` itself is stale/wrong. This issue is
  scoped to the archived baseline and does not block Branch 1a v2 work,
  but resolve before doing further n=6 sensitivity comparisons on the old
  model if that's ever revisited.
- `fullthrottle_hmm_n3.joblib` — from `07_fit_fullthrottle_hmm.py`. Built
  and validated (state-identification conflict resolved 2026-07-27, see
  Established data facts). Already reflects the `Boost_or_Overtake`
  terminal label (checked 2026-10-12: state map on disk is
  `{0: Boost_or_Overtake, 1: Superclip, 2: Deploy-normal}`) — no re-run
  needed.
- `energy_ladder_hmm_n{3,4,5,6,7,8}.joblib` — from
  `08_fit_energy_ladder_hmm.py`'s n=3-8 sweep (2026-07-27). **n=4 adopted**
  (best BIC/AIC among candidates with no confound flag and no run-length
  degradation); n=5-7 flagged for sector/Compound/Driver/Stint confounds
  (residual sector-1 zero-inflation the per-sector z-scoring couldn't
  fully remove at higher n); n=8 discarded outright — a >1100-log-
  likelihood spread across random seeds indicates a degenerate,
  non-converged fit, not real structure. Semantic labeling of n=4's 4
  states (H/M/L_harvest/L_derate) not yet done.

**`diagnostics/`:**
- `hmm_state_feature_table.csv`, `hmm_state_occupancy_by_corner_zone.csv`,
  `hmm_state_occupancy_sample_laps.png`, `hmm_transition_matrix_heatmap.png`
  — from `05_finalize_hmm_and_label.py` (ARCHIVED BASELINE).
- `rule_based_baseline_sample_laps.png` — from an earlier ad-hoc QC pass
  (not one of the numbered scripts); static artifact, not reproducible by
  re-running the current pipeline as-is.
- `resample_qc_sample_lap.png` — same caveat as above; referenced by a
  comment in `03_build_resampled_dataset.py` but not generated by it.

**`reports/` (.md writeups, one per pipeline stage):**
- `data_inventory.md`, `data_qc_summary.md` — Task 1–2 (raw CSV inventory + QC)
- `data_merge_and_join_qc.md`, `weather_join_fix_report.md`,
  `fastf1_api_pull_summary.md` — Task 3 (merge + FastF1 API pull)
- `master_clean_lap_report.md` — Task 4 (master clean-lap table)
- `branch1a_hmm_report.md` — Task 5 / Branch 1a (ARCHIVED BASELINE, flat
  n=6 HMM). Predates the BIC/AIC reporting added to `04_fit_hmm.py` — if
  ever revisited, update with BIC numbers once n=8 can be fit reliably
  enough to compute one, and note the n=6 candidate-model staleness issue
  above if it isn't resolved first.

**Reference docs (not part of the pipeline, but authoritative for scope):**
- `F1_questions_updated.docx` — finalized bilingual question set (ROOT +
  methodology note + engine-family framework + 5 branches). Supersedes the
  original `F1_questions.docx`. (Location not yet confirmed inside this
  project folder — check with the user if it's needed and not found.)

## Current state (update this section as work progresses)

- **Code migration per `migration_plan.md` (started 2026-10-12).** Stage 0
  inventory + Gate 0 decisions: `migration_stage0_inventory.md`. `_baseline/`
  snapshot of `data/processed/` + `models/` taken and verified (shasum -c).
  **Gate 1 passed 2026-10-12** (old 02/03/06 re-run: 4/4 tables match `_baseline/`, after restoring
  `ANT/15_tel.json` in the TracingInsights checkout - it had been moved out of it on
  2026-08-31). **Stage 2 round 1 (`scripts/01_fetch_data.py` + `src/f1energy/fetch.py`)
  gate passed 2026-10-18** (FastF1 version run 2026-10-18: car data
  385,514 samples / 1040 laps with `SessionTime`, positions 1040 rows,
  interval stream 26,038 records / 22 drivers, matching the inventory §10
  dry run; the 5 FastF1 CSV/JSON files unchanged in size).
  `data/raw/openf1_intervals.parquet` is a leftover of the OpenF1 version,
  to be moved to `_archive/`. The OpenF1 reference for the later source
  comparison is saved (`_rerun/overtake_eligibility_old09.parquet`,
  2026-10-16). **Stage 2 round 2 (`scripts/02_build_clean_laps.py` +
  `src/f1energy/cleaning.py`, constants `LAPS_CSV`/`WEATHER_CSV`/
  tolerances/`INCIDENT_DRIVERS` in `config.py`) gate passed 2026-10-21**
  (2/2 tables match `_baseline/`: `laps_weather_merged.csv` +
  `master_laps_metadata.csv`). Old `02_build_master_laps.py` is no longer
  used and is left unchanged until it moves to `_archive/`. **Stage 2
  round 3 (`scripts/03_resample_telemetry.py` + `src/f1energy/features.py`,
  constants `GRID_STEP_M`/`ACC_X_SMOOTH_WINDOW`/`RULE_FULL_THROTTLE_PCT`
  in `config.py`) gate passed 2026-10-22** (1/1 table matches
  `_baseline/`; 791 laps, 0 skipped, 844,187 rows). **Stage 2 round 4
  (`scripts/04_build_covariates.py` + `features.pedal_regime()`/
  `join_tyre_covariates()`, constant `PEDAL_FULL_THROTTLE_PCT` in
  `config.py`) gate passed 2026-10-23** (1/1 table matches `_baseline/`:
  `behavior_covariates.parquet`). The TracingInsights data setup
  (sparse clone pinned to commit `d0766cb`, `F1_TELEMETRY_DIR`) is now in
  `README.md`; the local checkout's 4 modified NOR files were checked to
  be formatting-only (parsed JSON identical to that commit). It no longer writes
  `reports/master_clean_lap_report.md` (content goes to notebook 01).
  `cleaning.sc_lap_window()` replaces the hardcoded `(6, 11)` (returns
  (6, 11) on current data). **Stage 2 round 5
  (`scripts/05_fit_fast_layer.py` + `src/f1energy/hmm.py`, fast-layer
  constants in `config.py`) gate passed 2026-10-24**:
  `fullthrottle_labeled.parquet` identical to `_baseline/` (517,866 rows x
  30 cols), label map and Viterbi decoding identical on all 379,990 HMM
  samples. Fitted model parameters drift at the 1e-6 level (`covars_` max
  abs 3.9e-6, `means_` 7e-7), and total log-likelihood differs by 6.3e-5
  (about 1e-10 relative) vs. the plan's absolute 1e-6; source not
  identified (library-version/BLAS noise or EM stopping at tol 1e-3, not
  verified). Accepted as explained, 2026-10-24
  (`scripts/_check_hmm_ll.py` is the ll comparison; `--sweep`, which
  replaces old 10, is not part of the gate and was not run).
  `scripts/_check_hmm_equivalence.py` now compares parameters at rtol =
  atol = 1e-5. **2026-10-24: the HMM layers are shelved (see Analysis
  order), so round 6 (slow layer, old 08) is cancelled; next is the
  eligibility round (old 09).** **Round 7
  (`scripts/07_overtake_eligibility.py` + `src/f1energy/eligibility.py`,
  constants in `config.py`, `scripts/_compare_eligibility_sources.py`)
  written 2026-10-24, awaiting its gate** (source comparison against
  `_rerun/overtake_eligibility_old09.parquet`, not an equivalence check).
  **HMM files moved to `_archive/` (2026-10-24, same folder structure):**
  scripts 04/05(old)/07/08/10, new `05_fit_fast_layer.py`,
  `_check_hmm_*.py`, `src/f1energy/hmm.py`, all HMM models, and the HMM
  outputs (`fullthrottle_labeled`, `energy_ladder_sector_obs`,
  `branch1a_state_labeled_telemetry`, hmm diagnostics/report); `_baseline/`
  untouched. The fast-layer constants in `config.py` are still there.
  Remaining after it: `regulation.py`, Stage 3 notebooks without the HMM
  ones, Stage 4
  `requirements.txt`/README/.gitignore/inventory. Changed 2026-10-16 at the user's decision:
  the gap to the car ahead now comes from FastF1's timing stream instead of
  OpenF1 (see Data sources), and car data is stored with `SessionTime`
  instead of UTC `Date`. This deliberately breaks equivalence for
  `overtake_eligibility.parquet`: the eligibility round becomes a
  documented source comparison (old 09 on OpenF1 vs. new 07 on FastF1,
  same laps), not an equivalence check. Stage 1 contents: package `src/f1energy/`
  (`config.py` = all paths, env vars `F1_TELEMETRY_DIR` / `F1_FASTF1_CACHE`;
  `track.py` = `track_encoding.py` moved, logic unchanged, translated to
  English), `pyproject.toml` (editable install: `pip install -e .`). Old
  `track_encoding.py` is in `_archive/`; every old script now imports
  `f1energy.track` / `f1energy.config` instead of hardcoded paths.
  Wherever this file says `track_encoding.py`, read `src/f1energy/track.py`.
- **Decided 2026-10-12, to do AFTER the migration (own announced change,
  own before/after check):** drop the 7 joined weather columns (`AirTemp`,
  `Humidity`, `Pressure`, `Rainfall`, `TrackTemp`, `WindDirection`,
  `WindSpeed`) from `master_laps_metadata.csv`, stop writing
  `laps_weather_merged.csv`, and keep only a per-lap binary rain flag, to be
  read together with `Compound`. Air density is no longer needed (Branch 5
  wheel-power path dropped it). Checked: no script downstream of 02 reads
  any weather column, so no model or label changes. Note for this race:
  `Rainfall` is True in only 3 of 168 weather readings (rows 159/164/165,
  at the very end of the session) and on 0 of 1040 laps after the backward
  join, and no INTERMEDIATE/WET tyres were used (MEDIUM 507, HARD 468,
  SOFT 65 laps) - so the rain flag will be all False for Miami; it only
  carries information for other races.

- **Repo cleanup, started 2026-10-11 (step 1 done).** Stale/superseded files
  and the whole ERS/SoC-reconstruction line (scripts 12-14,
  `ers_state_labels.py`, `inspect_graphs.ipynb`, all `soc_*` data/plots/
  reports, `cda_assumptions.json`, `soc_fit_parameters.json`,
  `soc_math_derivation.md`, `prompt_deploy_curve_fix.md`) were **moved, not
  deleted**, into `_archive/` (original folder structure preserved so
  anything can be restored with a plain `mv`). `_archive/` and `.claude/`
  are in `.gitignore`, so they stay local and are not uploaded. Also
  archived: `data/raw/{Miami_Practice1_cor.json, cor.json, 15_tel.json}`
  (`cor.json` was byte-identical to `Miami_Race_cor.json`, which is kept
  because `01_fetch_fastf1.py` reads it), the stale
  `candidate_models/hmm_n6.joblib` (+`_ll.txt`), three PNGs no current
  script generates, and the stale `miami_2026_zone_reference.csv`
  (re-export from `track_encoding.py` when needed). **The ERS/SoC line is
  retired for now**; the Branch 5 wheel-power design above reuses its
  CdA/F_off/mass constants and the C5.2 curve, which now live in
  `_archive/scripts/ers_state_labels.py` and `_archive/models/`.
  `FILE_INDEX.md` (project root) documents every file's producer and use,
  but predates this move: paths under `_archive/` there are the old
  locations.
- **Next steps, in order (updated 2026-10-18 — the GitHub-standardization
  pass now comes before the regression, not after):** (1) finish the
  migration (`migration_plan.md`, from Stage 2 round 1's gate onward).
  Hardcoded `/Users/zhangyimeng/...` paths are already replaced by
  `config.py` (Stage 1); `requirements.txt` and the pipeline-order
  `README.md` are Stage 4. Still to decide along the way: whether to trim
  the sweep candidates `energy_ladder_hmm_n{3,5,6,7,8}` and
  `fullthrottle_hmm_sweep_n*` (the Reading A/B open item is moot while ERS
  is archived). (2) Apply the post-migration change queue (inventory §9),
  each as its own announced change. (3) **Run the logistic regression
  locally** (user runs it), then freeze v1. Left to the user, outside the
  migration: confirm TracingInsights data may be published, decide what of
  `CLAUDE.md` goes public.

- **SoC-reconstruction pipeline (`scripts/12_soc_reconstruction.py`):
  CdA sweep removed 2026-08-28, per explicit instruction.** The 20-cell
  grid search (5×`CdA_straight` × 4×`CdA_turn`) was returning 0/20 passing
  cells for every one of the 4 Mercedes-engine teams — it produced no
  information at 20× the compute cost of just using the pre-set constants
  directly, because its own Test C (taper-break detection) could not fire
  while the deploy residual saturates at the flat 350kW clip ceiling
  continuously from ~160-290km/h for essentially every driver (a symptom,
  it turned out, of the deploy-limit model itself being wrong — see below
  — not of the sweep's search range being wrong). `CDA_STRAIGHT_DEFAULT`
  and `CDA_TURN_DEFAULT` are now used directly with **no data-driven
  validation at all**. Any claim of the form "only CdA in [x, y] satisfies
  the regulatory constraints" refers to a validation step that no longer
  exists and must not appear in write-ups going forward.
- **Deploy-limit model rewrite in progress (started 2026-08-30), replacing
  a real, now-diagnosed root cause of implausibly large `race_gamma_mj`
  values.** Root cause chain, confirmed step by step against real data:
  the pipeline's deploy-side power cap used a single linear-ramp
  approximation (`350×(355−v)/(355−290)`) that is wrong in both its taper
  terminus (355 instead of the correct 345 for normal mode) and its shape
  (single ramp instead of piecewise-linear with a slope change at 340kph)
  — see the corrected Art. C5.2 entry under Established data facts above.
  Additionally, Article C5.2.8.iii's 250kW race-sector limit (below
  310kph, in specified circuit sectors) was entirely missing from the
  model; its estimated magnitude (~4.5MJ/lap if applied whole-lap) is the
  right size to explain the observed 0.55–4.08MJ/lap per-driver deficits
  that were driving `race_gamma_mj` up. Fix is being made in a single,
  isolated pass per `prompt_deploy_curve_fix.md`: only the deploy-limit
  model changes this pass — `CDA_STRAIGHT`, `CDA_TURN`, `F_OFF`, and the
  ICE scale are explicitly NOT touched, so that whatever gap remains
  after this fix is attributable to the curve correction alone, not
  conflated with a simultaneous constants change. See that file for the
  full fix specification; this section will be updated with results
  (`race_gamma_mj` per driver × {no zone mask, Reading A, Reading B},
  feasibility counts, and the new Test C slope/intercept fit) once the
  fix is implemented and run.
- **Branch 5 pivot — wheel-torque-derived engine power, decided
  2026-08-31.** ERS SoC reconstruction (`12_soc_reconstruction.py`,
  `C(t) = ∫R dt`) is judged unreliable as a primary path forward — even
  where it produces output, that output depends on `P_ICE_ref` calibration
  and brake-phase `B` reconstruction, both built on unsourced/invented
  constants (see `frac_deploy` 0.665–0.967 and Test C slope failures
  above). **This does not delete Branches 1–4** — the 7 ERS state labels,
  harvest-doctrine work, and everything depending on `R` still needs
  `P_ICE_ref` and stays on the old path. Branch 5 is a **parallel**
  branch that answers a different question (total PU output, cross-year
  comparison) without needing `P_ICE_ref`, `τ`, brake-phase `B`, or SoC
  at all.
  - **Core formula:**
    ```
    m_eff     = m + 4I/R²                      (rotational inertia,
                                                  ~+28kg / 3.4%, four
                                                  wheel assemblies)
    F_total   = m_eff·a + ½ρ·CdA·v² + C_rr·m·g
    P_wheels  = F_total · v
    P_PU      = P_wheels / η_drivetrain          η ≈ 0.96–0.98
    ```
    `P_wheels = F_total·v` is algebraically identical to the existing
    `P_est` — this is a simplification of the *inference* (drops
    `P_ICE_ref`, `τ`, brake `B` reconstruction, SoC/`C_range`/`soc0`),
    **not** of the *inputs*: `CdA`, `F_off`/`C_rr`, and the mass model
    carry over unchanged, still unsourced constants. Cross-year (2025
    vs. 2026) comparison is confounded by `CdA` specifically (active
    aero is new in 2026, unknown both years) — mitigated by restricting
    to `v < 150kph` corner-exit windows, where drag is <6% of the
    accel+drag total, plus a traction-limited-region check (`a`
    plateauing at low speed = grip-limited, exclude).
  - **Implementation status as of 2026-08-31: design/formula finalized,
    no pipeline script written yet.** Everything below ran as one-off
    interactive `bash_tool` snippets, not saved into the pipeline:
    - ✅ Rotational inertia quantified (numbers computed, not yet in code).
    - ✅ G0 top-speed power-balance gate derived and hand-computed for
      all four teams — `½ρ·CdA·v³ + F_off·v ≤ P_ICE_wheel +
      P_deploy_max(v)`, evaluated at each team's top-speed 98th
      percentile with `CdA_straight=0.80`, `F_off=900N`. Mercedes fails
      (needs 487.7kW, 446.0kW available, **−41.7kW**); McLaren/Williams/
      Alpine pass but with thin margins (2.7–12.7kW, <3%). Not yet a
      reusable function.
    - ⬜ Gear-ratio reverse-engineering not run: within each `nGear`,
      `RPM/v` should be constant — fitting the per-gear slope gives the
      effective ratio and cross-validates tyre radius / detects slip.
      `nGear` is a channel this project has never used.
    - ⬜ Test C re-bin not run: current `n_bins=5` over 290–340kph is too
      coarse and mixes in `above_normal_cap` samples, flattening the
      fitted slope (−2.5 to −3.5 vs. target −5.0 kW/kph). Needs ~2kph
      bins (25 bins) with `above_normal_cap` samples excluded before
      fitting, to separate "model is wrong" from "we're averaging in
      Overtake/Boost".
    - ⬜ Branch 5 main script not started: low-speed (`v<150kph`)
      corner-exit `P_PU_total` extraction via `corners.json` /
      `track_encoding.py`, traction-limit exclusion check, and
      cross-year (pre-2026) data ingestion for the PU-output comparison.
  - **Open blocking question, unresolved:** exact semantics of `acc_x`,
    `acc_y`, `acc_z`, `x`, `y`, `z` telemetry fields — specifically
    whether the `z` (elevation/grade) channel's unit is meters or
    decimeters. A 10x unit error there would inflate the grade term
    `m·g·sinθ·v` enough to look like a real signal (a 0.5% grade
    misread 10x at 300km/h ≈ same order as `τ`, 25–52kW). Must be
    confirmed before the grade term in `F_total` above can be trusted.
- Tasks 1–4 (CSV inventory/QC, weather join, FastF1 API pull, master
  clean-lap table) complete and verified — sector-time regression check
  passes, `clean_telemetry_lap` = 791.
- **Branch 1a v2: `06` implemented and run once (stable). `07`'s code is
  fixed (`Boost_or_Overtake` terminal label, state-ID conflict resolved)
  and the saved output on disk already matches it (checked 2026-10-12, no
  re-run needed). Known output quirk: `fullthrottle_labeled.parquet`'s
  `hmm_state` column is all-NaN and the decoded states sit in
  `hmm_state_hmm` (merge-suffix side effect). No downstream script reads
  either column; to be fixed as a separate change after the migration's
  equivalence check passes. `08`
  is implemented, verified, and n=4 has been adopted — no longer
  provisional.**
  - `06_build_behavior_covariates.py`: run successfully.
    `pedal_regime` distribution: full_throttle 61.34%, partial_throttle
    23.31%, braking 13.30%, coasting 2.05%. `zone_name` distribution
    matches the theoretical distance-based split closely (good sanity
    check that `annotate_telemetry` is working correctly on real data).
    Explicitly handled a real `LapNumber` float/int dtype mismatch between
    `master_laps_metadata.csv` and `resampled_telemetry.parquet`.
  - `07_fit_fullthrottle_hmm.py`: run successfully, 5 random seeds
    converged to effectively the same log-likelihood (ll≈-612705.88,
    agreement to 5-6 decimal places) — much more stable than the archived
    n=6 baseline's restart-sensitivity issue, consistent with this
    project's "concentrate model complexity only where real ambiguity
    exists" design principle. **However: this run's `Boost`/
    `Overtake-boost候选` split used the now-invalidated zone-based
    post-hoc rule** (see Branch 1a v2's "Boost vs. Overtake-boost split"
    section above, corrected 2026-07-23). The interim step (collapse both
    into a single `Boost_or_Overtake` label) was taken, and the saved
    output already reflects it (checked 2026-10-12) — no re-run needed.
    **RESOLVED 2026-07-27:** the self-transition-based labeling
    (`Boost_or_Overtake` = low self-transition state, `Deploy-normal` =
    the other) that `07` actually used is confirmed correct — the earlier
    concern (state 2's mean `acc_x` ~6x state 0's, seemingly favoring the
    opposite label) was an apples-to-oranges comparison that didn't
    control for track position. Three-part diagnostic, all pointing the
    same way:
    1. `acc_x_smooth` confirmed to be raw physical units, not standardized
       (mean 2.67, std 3.71, range roughly -72 to 147) — the earlier "6x"
       gap is a real physical-magnitude difference, not a std-dev-scale
       artifact, but its *interpretation* was wrong (see point 3).
    2. Distance-binned distribution on `back_straight`: `Deploy-normal`
       concentrated in the first ~500m (corner-exit acceleration),
       `Boost_or_Overtake` sharply concentrated in a narrow band mid-
       straight (~2137-2337m), `Superclip` dominant for the remainder.
    3. Per-lap speed+state traces (ALB laps 3/4/12, NOR laps 3/4/12/13,
       6 laps across 2 drivers, fully consistent pattern): `Deploy-normal`
       occurs during the steep-acceleration low/mid-speed portion of the
       straight (where `acc_x` is naturally high — explains the "6x" gap,
       corner-exit acceleration is inherently higher-`acc_x` than a
       near-top-speed power injection, regardless of which is the genuine
       anomaly); `Boost_or_Overtake` is a brief pulse right before the
       speed curve plateaus at top speed; `Superclip` begins right as the
       curve flattens/dips — exactly the expected deploy → extra-push →
       harvest sequence. Secondary observation (not yet investigated):
       NOR laps 12/13 show a second, brief `Boost_or_Overtake`/
       `Deploy-normal` cycle after `Superclip` has already begun
       (~2600-2650m) — possibly a second energy decision within the same
       straight (e.g. ahead of the T11 braking zone) — worth a look during
       Branch 4 work, not blocking anything now.
    Conclusion: do not swap the labels. Current `07` output can be
    trusted for this dimension. (The separate, still-open issue is the
    Boost/Overtake-boost split itself, blocked on per-lap eligibility
    data - see above, unrelated to this state-identification question.)
  - `08_fit_energy_ladder_hmm.py`: **complete pipeline of fixes, done
    2026-07-27, n=4 adopted.** History, in order:
    1. First real run (sector boundaries derived from a third-party
       circuit guide + `cor.json`, not FIA-verified but better than the
       original thirds-of-track placeholder) surfaced an implausible
       state (`delta_t_sector` ≈ -9.5 to -11.2s, self-transition ≈
       0.86-0.91) in both n=3 and n=4 candidates.
    2. Diagnosed and confirmed: rolling baselines and the
       `all_driver_laps` cross-join skeleton weren't applying this
       project's clean-lap filter, so laps during the Safety Car window
       (6-11) contaminated the trailing baseline for laps just after it
       (extreme values concentrated in laps 11-16, matching the SC window
       + 5-lap rolling lag almost exactly). Fixed: filter applied
       correctly (with polarity spot-checked per-column after an earlier
       diagnostic-script bug briefly suggested otherwise — that bug was
       in the ad-hoc diagnostic, not the pipeline; `02`'s existing 791-lap
       `clean_telemetry_lap` count was the tell that the real pipeline
       was fine all along), `min_periods` tightened so under-5-clean-lap
       baselines are `NaN` rather than partial-window averages. Also
       confirmed 2026-07-24: Overtake Mode is disabled during SC and only
       re-enabled once every car has passed the detection point post-
       restart — this does NOT replace the baseline-contamination
       explanation (which fully accounts for the observed magnitude and
       decay shape on its own) but predicts a possible smaller genuine
       "restart surge" residual worth watching for separately; none was
       visually evident in a single-driver (VER) check after the fix.
    3. After the clean-lap fix, both n=3 and n=4 still produced a
       state ~84.6% concentrated in Sector 1 (`superclip_occupancy_frac`
       ≈ 0 in both candidates, same 448 rows exactly) — traced to Sector
       1's structurally low `straight_mode==True` fraction (esses,
       few full-throttle opportunities), not a real energy-level state.
       Fixed via per-sector z-scoring of `delta_throttle` and
       `superclip_occupancy_frac` (not `delta_t_sector`, which is already
       driver-relative and not a sector-geometry confound).
    4. Full n=3-8 sweep run with confound checks (sector/Compound/
       Driver/Stint, 15-percentage-point threshold — acknowledged as an
       eyeballed, non-rigorous cutoff, fine for this pass's clearly
       extreme deviations but should become a proper proportion test
       before reuse elsewhere), run-length persistence, and duplicate-
       state-mean checks. Result: n=3/n=4 clean; n=5-7 show recurring
       sector confounds (the z-scoring fix couldn't fully remove Sector
       1's zero-inflated `superclip_occupancy_frac` shape at higher n,
       only its mean/variance); n=8 discarded outright as a degenerate
       fit (>1100 log-likelihood spread across random seeds — a useful
       general tell for an unreliable fit, not just here). **n=4 adopted**
       (best BIC/AIC among the confound-free candidates).
    5. Still open: semantic (H/M/L_harvest/L_derate-style) labeling of
       the 4 adopted states hasn't been done yet — the run-length numbers
       (1.51-2.65, all comfortably >1) are a good sign against pure noise
       but don't by themselves establish which state means what.
    `Δv_trap` remains excluded from the actual HMM fit (structurally NaN
    outside the speed-trap sector), kept in output for manual inspection
    only, per the original design gap noted at first implementation.
- **Branch 1a v1 (archived baseline): complete, not deleted.** `04_fit_hmm.py`
  / `05_finalize_hmm_and_label.py`, flat n=6 model, `branch1a_hmm_report.md`
  documents it (states 0/3 are one behavior; states 2/4 a tightly-coupled
  pair). Known unresolved issue: `candidate_models/hmm_n6.joblib`
  staleness (see File inventory) — scoped to this archived version, does
  not block Branch 1a v2.
- Root-cause code review (2026-07-16) found and fixed two real bugs in
  `05_finalize_hmm_and_label.py` (archived baseline): wrong/undocumented
  corners file, and a missing closed-loop wrap-around in the
  corner-proximity distance calculation. The 100m "near corner" threshold
  used there is superseded by `track_encoding.py`'s zone definitions for
  any new work.
- Per latest instruction, `scripts/branch1a_hmm_fit_and_label.ipynb` is not
  being used going forward.
- **Layer 0 (`track_encoding.py`): implemented, reviewed, and corrected
  2026-07-23.** Generalized across circuits (`TrackProfile` dataclass),
  Miami's zones authored, `__post_init__` guarantees sorted/immutable zone
  ordering, `export_zone_reference_csv()` implemented. **Overtake Mode
  mechanics corrected this same date** — `overtake_activation_m` /
  `overtake_activation_zone` removed entirely (the spatial zone they
  modeled doesn't exist); replaced with a single
  `overtake_detection_point_m` (Miami value is an unconfirmed placeholder,
  T19's distance) and a `near_overtake_detection_point` telemetry column.
  Any code still referencing `overtake_activation_zone` would be stale —
  `07_fit_fullthrottle_hmm.py`'s code was updated accordingly (see Current
  state above), and its saved `.parquet`/`.joblib` output already matches
  (checked 2026-10-12). Open
  item, still not run: validate against real telemetry (distance-column
  alignment, 156m start/finish offset reconciliation, 350/250kW zone
  hypothesis).
- Analysis order per the section above (2026-10-18): code migration first,
  then the v1 regression, then freeze. ROOT, 1b, and Branches 2–5 beyond
  the regression are not being pursued in v1.