"""All network access: FastF1 session tables, lap timing and the gap-to-car-ahead stream. Only scripts/01_fetch_data.py calls this module.

Everything comes from FastF1 (the official F1 live-timing feed, cached
locally). OpenF1 was used for the gap to the car ahead until 2026-10-16;
FastF1's own timing stream carries the same field (`IntervalToPositionAhead`,
about one update every 3.6-3.8 s per driver), so it was dropped. See
README.md (data sources).
"""
import warnings

import fastf1
import pandas as pd

from f1energy.config import FASTF1_CACHE_DIR, FASTF1_EVENT, FASTF1_SESSION, SEASON

# fastf1.api warns on import that it "will be considered private in future
# releases". It is the only place the raw timing stream is exposed, so the
# FastF1 version must be pinned (requirements.txt, migration Stage 4; built
# and checked against fastf1 3.8.3) so it can't change underneath the
# pipeline. The warning is silenced for this import only.
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    from fastf1 import api as fastf1_api


def load_session():
    """Load the analysed FastF1 session with laps, telemetry, weather and messages (reads/writes the FastF1 cache)."""
    fastf1.Cache.enable_cache(str(FASTF1_CACHE_DIR))
    session = fastf1.get_session(SEASON, FASTF1_EVENT, FASTF1_SESSION)
    session.load()
    return session


def circuit_info_dict(session):
    """Corners (X/Y in m, Distance in m, Angle in deg), marshal lights/sectors and rotation (deg) as a JSON-ready dict."""
    circuit_info = session.get_circuit_info()
    return {
        "corners": circuit_info.corners.to_dict(orient="records"),
        "marshal_lights": circuit_info.marshal_lights.to_dict(orient="records"),
        "marshal_sectors": circuit_info.marshal_sectors.to_dict(orient="records"),
        "rotation": circuit_info.rotation,
    }


def event_dict(session):
    """Event metadata (round, names, session dates) as a JSON-ready dict."""
    return session.event.to_dict()


def lap_car_data(session):
    """Per-lap car telemetry timing: Driver, LapNumber, SessionTime (timedelta from session start), Distance (m from that lap's start).

    One block of rows per lap with telemetry, in FastF1's sample order.
    Distance comes from FastF1's add_distance() (integrated speed within
    the lap). SessionTime is on the same clock as the interval stream and
    the laps table's LapStartTime, so crossing times and gaps can be matched
    without any timezone conversion. Laps with no LapNumber, no car data, or
    a car-data error are left out; the consumer decides what a missing lap
    means.
    """
    blocks = []
    skipped = []                          # (Driver, LapNumber, reason) for every lap left out
    for _, lap in session.laps.iterlaps():
        if pd.isna(lap["LapNumber"]):
            continue
        try:
            car_data = lap.get_car_data().add_distance()
        except Exception as exc:  # noqa: BLE001  (FastF1 raises several error types for missing car data)
            skipped.append((lap["Driver"], int(lap["LapNumber"]), f"{type(exc).__name__}: {exc}"))
            continue
        if car_data.empty or "Distance" not in car_data.columns:
            skipped.append((lap["Driver"], int(lap["LapNumber"]), "no car data or no Distance column"))
            continue
        blocks.append(pd.DataFrame({
            "Driver": lap["Driver"],
            "LapNumber": int(lap["LapNumber"]),
            "SessionTime": car_data["SessionTime"].values,
            "Distance": car_data["Distance"].values,
        }))
    if skipped:
        print(f"WARNING: {len(skipped)} laps left out of the car-data table (first 10):")
        for driver, lap_number, reason in skipped[:10]:
            print(f"  {driver} lap {lap_number}: {reason}")
    return pd.concat(blocks, ignore_index=True)


def lap_positions(session):
    """Running position at the end of each lap: Driver, LapNumber, Position (1 = leader)."""
    return session.laps[["Driver", "LapNumber", "Position"]].reset_index(drop=True)


def interval_stream(session):
    """Gap-to-car-ahead stream: SessionTime (timedelta from session start), DriverNumber (car number, str), IntervalToPositionAhead (raw text).

    IntervalToPositionAhead is kept exactly as the timing feed sends it:
    a gap in seconds such as "+0.523"; "LAP n" for the race leader (no car
    ahead); "1L", "2L", ... for a driver lapped by the car ahead; missing
    for a few records. Parsing it into seconds belongs to the eligibility
    step, not here. Rows keep the feed's order.
    """
    _, stream, *_ = fastf1_api.timing_data(session.api_path)
    return pd.DataFrame({
        "SessionTime": stream["Time"],
        "DriverNumber": stream["Driver"].astype(str),
        "IntervalToPositionAhead": stream["IntervalToPositionAhead"].astype("string"),
    })
