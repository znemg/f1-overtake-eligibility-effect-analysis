"""Layer 0: static track geometry and regulation facts, one TrackProfile per circuit.

Pure geometry and rules: no telemetry is needed to build or validate it. Its
single job is to map a distance along the lap (m) to the energy/aero rules
that apply there.

Design:
  - Track-specific constants live in a TrackProfile instance, not in module
    globals, so the module works for any circuit.
  - Zone boundaries are hand-authored, not inferred from corner data (see
    load_corner_reference() for why corner data alone is not enough).
  - Corner data uses FastF1's circuit-info schema.
  - TrackProfile.__post_init__ sorts and freezes power_zones, so get_zone()
    and annotate_telemetry() can never disagree because of authoring order.

Overtake Mode (corrected 2026-07-23): the detection line is a single point
(near the last corner). A driver within 1s of the car ahead there earns
Overtake Mode for the whole following lap, usable anywhere on it. Sources:
F1.com "Explained: the key terms", cross-checked with GPFans,
RacingNews365, Silverstone and PlanetF1. Eligibility is therefore a per-lap
boolean that depends on the previous lap's gap to the car ahead, not a
distance window, so this layer only encodes where the detection point is.
There is no `overtake_activation_zone` column.

Sources (record per circuit in CLAUDE.md):
  - Corner Distance/Angle/XY: FastF1 session.get_circuit_info() or an
    equivalent circuit coordinate file.
  - Straight Mode segments: official circuit guide.
  - Overtake Mode detection point and following-lap mechanics: F1.com plus
    independent media (above).
  - 350/250 kW MGU-K deploy zones: the split is FIA-confirmed; the exact
    turn-by-turn mapping is this project's own inference, to be checked
    against telemetry.
  - Per-lap harvest limits: FIA documents, per session and circuit.

Known open issues (Miami; same checks apply to any circuit):
  - track_length_m (5.412 km) is from the FIA Round 4 media fact sheet but
    has not been reconciled with telemetry, whose max lap distance is about
    5330-5405 m (see validate_against_telemetry()). The same fact sheet gives
    a 156 m start/finish line offset, which may explain part of the gap; it
    is not yet confirmed that corner distances and telemetry distance are
    measured from the same line.
  - overtake_detection_point_m uses T19's distance (5174.9 m) as a best
    guess for "the last corner". The general rule is confirmed; Miami's
    exact coordinate is not. Verify against race-control/FIA event documents
    or infer it from OpenF1's /v1/overtakes before relying on it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class ZoneInfo:
    max_kw: int
    straight_mode: bool
    zone_name: str
    near_overtake_detection_point: bool


@dataclass(frozen=True)
class TrackProfile:
    """One circuit's static geometry and regulation facts; all distances in m from the start/finish line.

    Distances follow the `Distance` convention of FastF1's circuit-info corner
    schema (and this project's cor.json exports, which share it).

    track_length_m: authoritative lap length (m). Not derivable from corner
        data; comes from an external source and should be checked against
        telemetry's max lap distance (see validate_against_telemetry()).
    power_zones: (start_m, end_m, max_kw, straight_mode, zone_name,
        description) tuples, hand-authored per track. Must tile
        [0, track_length_m) with no gaps or overlaps (checked by
        validate_zone_table()). Authoring order does not matter:
        __post_init__ sorts and freezes them.
    overtake_detection_point_m: a single distance (m) for the Overtake Mode
        detection line, best guess per track. There is deliberately no
        activation-zone field: eligibility is per lap and usable anywhere
        on the following lap, so it is computed downstream from gap data.
    name: track identifier, used in error messages only.
    notes: free-form per-track caveats, documentation only.
    """
    name: str
    track_length_m: float
    power_zones: tuple[tuple[float, float, int, bool, str, str], ...]
    overtake_detection_point_m: float
    notes: str = ""

    def __post_init__(self) -> None:
        """Sort power_zones by start distance (m) and freeze them as a tuple."""
        sorted_zones = tuple(sorted(self.power_zones, key=lambda z: z[0]))
        object.__setattr__(self, "power_zones", sorted_zones)

    def get_zone(self, distance_m: float, detection_tolerance_m: float = 50.0) -> ZoneInfo:
        """Rule attributes at one distance (m, any lap count; wrapped modulo track length).

        Single-point version for debugging; use annotate_telemetry() for
        whole tables. detection_tolerance_m (m) is only a matching window for
        discrete telemetry samples near the detection point; the official
        rule itself is a single point, not a window.
        """
        d = distance_m % self.track_length_m

        max_kw = straight_mode = zone_name = None
        for start, end, kw, sm, name, _ in self.power_zones:
            if start <= d < end:
                max_kw, straight_mode, zone_name = kw, sm, name
                break
        if zone_name is None:
            raise ValueError(
                f"[{self.name}] distance {d:.1f}m is not covered by any zone; check power_zones boundaries"
            )

        near_detection = abs(d - self.overtake_detection_point_m) <= detection_tolerance_m

        return ZoneInfo(max_kw, straight_mode, zone_name, near_detection)

    def annotate_telemetry(
        self, df: pd.DataFrame, distance_col: str = "distance",
        detection_tolerance_m: float = 50.0,
    ) -> pd.DataFrame:
        """Add zone_name, max_kw (kW), straight_mode and near_overtake_detection_point to a telemetry table keyed by distance (m).

        Assumes distance_col is cumulative distance along the lap (m) that
        resets at the line each lap; check that with
        validate_against_telemetry() first. near_overtake_detection_point is
        only a spatial marker (within detection_tolerance_m, m, of the
        detection point) for matching against gap data; it says nothing
        about eligibility itself.
        """
        df = df.copy()
        d_mod = df[distance_col].to_numpy() % self.track_length_m

        bins = [z[0] for z in self.power_zones] + [self.track_length_m]
        labels = [z[4] for z in self.power_zones]
        kw_map = {z[4]: z[2] for z in self.power_zones}
        straight_map = {z[4]: z[3] for z in self.power_zones}

        zone_name = pd.cut(d_mod, bins=bins, labels=labels, right=False, include_lowest=True)
        df["zone_name"] = zone_name.astype(str)
        df["max_kw"] = df["zone_name"].map(kw_map)
        df["straight_mode"] = df["zone_name"].map(straight_map)

        df["near_overtake_detection_point"] = (
            np.abs(d_mod - self.overtake_detection_point_m) <= detection_tolerance_m
        )
        return df

    def validate_zone_table(self) -> None:
        """Assert power_zones tile [0, track_length_m) (m) completely, with no gaps or overlaps."""
        assert self.power_zones[0][0] == 0.0, f"[{self.name}] the first zone must start at 0"
        for (s1, e1, *_), (s2, *_rest) in zip(self.power_zones, self.power_zones[1:]):
            assert e1 == s2, f"[{self.name}] zone boundaries are not contiguous: {e1} != {s2}"
        assert self.power_zones[-1][1] == self.track_length_m, (
            f"[{self.name}] the last zone must end at track_length_m ({self.track_length_m})"
        )
        print(f"[{self.name}] power_zones cover the lap completely, with no gaps or overlaps.")

    def validate_against_telemetry(
        self, lap_df: pd.DataFrame, distance_col: str = "distance"
    ) -> None:
        """Print one lap's distance range (m) against track_length_m (m) and warn on implausible gaps.

        Only a range check; the manual plot check is still required (speed vs
        distance with corner distances overlaid):
          1. distance_col resets at the line and rises monotonically to about
             track_length_m.
          2. Corner distances sit near telemetry speed minima. A systematic
             shift may come from the 156 m start/finish offset (corner data
             and telemetry measured from different lines).
          3. Straight Mode / high-power zones match high, steady speed.

        The thresholds are deliberately asymmetric: warn if the max is more
        than 1% below the configured length, but only if it is more than 5%
        above it (that catches a different class of error: distance
        accumulating across laps without resetting).
        """
        d = lap_df[distance_col]
        gap_pct = (self.track_length_m - d.max()) / self.track_length_m * 100
        print(f"[{self.name}] {distance_col} range: [{d.min():.1f}, {d.max():.1f}], "
              f"configured track_length_m: {self.track_length_m} "
              f"(observed max is {gap_pct:.1f}% below the configured value)")
        if d.max() > self.track_length_m * 1.05:
            print(f"[{self.name}] WARNING: telemetry distance is well above the configured "
                  f"track_length_m; it may be accumulating across laps and need per-lap "
                  f"splitting/modulo first")
        if d.max() < self.track_length_m * 0.99:
            print(f"[{self.name}] WARNING: telemetry max distance is more than 1% below the "
                  f"configured track_length_m; track_length_m may be too large. Check "
                  f"whether to use the observed max instead, and whether the 156 m "
                  f"start/finish offset is part of the cause")


def load_corner_reference(json_path: str) -> pd.DataFrame:
    """Load a FastF1-schema corner file into corner_number, distance_m (m), angle_deg (deg), X, Y.

    Use as geometric reference points (position, rough turn angle) only, not
    as a severity feature: Angle can contradict the official description of
    a corner (e.g. Miami T11 is a heavy-braking zone but has a small Angle).
    Do not use Angle magnitude as a proxy for corner severity or harvest
    intensity.
    """
    with open(json_path, encoding="utf-8") as f:
        raw = json.load(f)
    corners = pd.DataFrame(raw["corners"])
    corners = corners.rename(
        columns={"Number": "corner_number", "Distance": "distance_m", "Angle": "angle_deg"}
    ).sort_values("distance_m").reset_index(drop=True)
    return corners[["corner_number", "distance_m", "angle_deg", "X", "Y"]]


def export_zone_reference_csv(profile: TrackProfile, output_path: str) -> None:
    """Write the profile's zone table (start/end/length in m, max_kw in kW) to a tool-agnostic CSV."""
    rows = []
    for start, end, kw, straight_mode, name, desc in profile.power_zones:
        rows.append({
            "zone_name": name,
            "start_m": start,
            "end_m": end,
            "length_m": end - start,
            "max_kw": kw,
            "straight_mode": straight_mode,
            "description": desc,
        })
    zone_df = pd.DataFrame(rows)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(f"# {profile.name}, track_length_m={profile.track_length_m}, "
                f"overtake_detection_point_m={profile.overtake_detection_point_m} "
                f"(best-guess, see module docstring)\n")
        zone_df.to_csv(f, index=False)
    print(f"[{profile.name}] zone reference exported -> {output_path}")


def load_miami_2026_profile() -> TrackProfile:
    """Miami International Autodrome under the 2026 regulations (distances in m, power in kW).

    Sources:
      - Corner Distance/Angle/XY: cor.json (FastF1 circuit-info schema).
      - Three Straight Mode segments: F1.com official circuit guide
        (published 2026-04-30).
      - Overtake Mode mechanics (single detection point, usable anywhere on
        the following lap): F1.com "Explained: the key terms" plus
        independent media, verified 2026-07-23.
      - Detection point coordinate: UNCONFIRMED. T19's distance (5174.9 m)
        is a placeholder for "the last corner"; verify with race-control
        documents or OpenF1 /v1/overtakes.
      - 350/250 kW MGU-K deploy zones: FIA rule refinement effective from
        Miami, cross-checked with motorsport.com / PlanetF1. The spatial
        mapping is this project's inference, not an official map.
      - Per-lap harvest limits (8.0/8.5/9.0 MJ by session and Overtake
        state): FIA document of 30 April, as quoted by Total Motorsport.
      - track_length_m: FIA Round 4 media fact sheet (5.412 km), NOT yet
        reconciled with telemetry; run validate_against_telemetry() before
        relying on it. The same sheet gives a 156 m start/finish offset.
    """
    track_length_m = 5412.0

    power_zones: tuple[tuple[float, float, int, bool, str, str], ...] = (
        (0.0,    368.7,  350, True,  "start_straight",     "start/finish -> T1, launch/finish straight"),
        (368.7,  1637.1, 250, False, "sector1_esses",      "T1 -> T8, fast flowing esses incl. T6-8 triple apex"),
        (1637.1, 3073.9, 350, True,  "back_straight",      "T8 -> T11, longest straight (~1437m)"),
        (3073.9, 3508.2, 250, False, "twisty_complex",     "T11 -> T16, T14-15 uphill entry/downhill exit chicane"),
        (3508.2, 4825.5, 350, True,  "top_straight",       "T16 -> T17, top long straight (speed trap location)"),
        (4825.5, track_length_m, 250, False, "t17_18_19_complex", "T17 -> start/finish, T17/18/19 tight corner complex"),
    )

    return TrackProfile(
        name="Miami International Autodrome (2026)",
        track_length_m=track_length_m,
        power_zones=power_zones,
        overtake_detection_point_m=5174.9,  # T19 distance, best guess, unconfirmed
        notes=(
            "Overtake Mode mechanics corrected 2026-07-23: the detection line is a "
            "single point, and eligibility covers the whole following lap, usable "
            "anywhere. The detection point coordinate is still a T19-distance "
            "placeholder, not confirmed by a Miami-specific source. See the module "
            "docstring for the track_length_m / 156 m offset alignment question."
        ),
    )
