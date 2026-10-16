"""All network access: FastF1 session tables and the OpenF1 interval stream. Only scripts/01_fetch_data.py calls this module."""
import json

import fastf1
import pandas as pd
import requests

from f1energy.config import (
    FASTF1_CACHE_DIR, FASTF1_EVENT, FASTF1_SESSION, OPENF1_CIRCUIT, OPENF1_COUNTRY,
    OPENF1_SESSION_NAME, SEASON,
)

OPENF1_BASE = "https://api.openf1.org/v1"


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
    """Per-lap car telemetry timing: Driver, LapNumber, Date (UTC, naive), Distance (m from that lap's start).

    One block of rows per lap with telemetry, in FastF1's sample order.
    Distance comes from FastF1's add_distance() (integrated speed within
    the lap). Laps with no LapNumber, no car data, or a car-data error are
    left out; the consumer decides what a missing lap means.
    """
    blocks = []
    for _, lap in session.laps.iterlaps():
        if pd.isna(lap["LapNumber"]):
            continue
        try:
            car_data = lap.get_car_data().add_distance()
        except Exception:
            continue
        if car_data.empty or "Distance" not in car_data.columns:
            continue
        blocks.append(pd.DataFrame({
            "Driver": lap["Driver"],
            "LapNumber": int(lap["LapNumber"]),
            "Date": car_data["Date"].values,
            "Distance": car_data["Distance"].values,
        }))
    return pd.concat(blocks, ignore_index=True)


def lap_positions(session):
    """Running position at the end of each lap: Driver, LapNumber, Position (1 = leader)."""
    return session.laps[["Driver", "LapNumber", "Position"]].reset_index(drop=True)


def openf1_session_key():
    """OpenF1 session_key of the analysed race; asserts exactly one match so a wrong race can't be pulled silently."""
    resp = requests.get(f"{OPENF1_BASE}/sessions", params={
        "country_name": OPENF1_COUNTRY, "year": SEASON, "session_type": "Race",
    })
    resp.raise_for_status()
    matches = [
        s for s in resp.json()
        if s.get("circuit_short_name") == OPENF1_CIRCUIT and s.get("session_name") == OPENF1_SESSION_NAME
    ]
    assert len(matches) == 1, (
        f"Expected exactly 1 {OPENF1_CIRCUIT} {SEASON} {OPENF1_SESSION_NAME} session, "
        f"found {len(matches)}: {matches}"
    )
    return matches[0]["session_key"]


def openf1_intervals(session_key):
    """Full OpenF1 interval stream: driver_number, date (UTC), interval_json (gap to car ahead in s, as raw JSON text).

    `interval` is stored as its raw JSON text (e.g. `0.523`, `"+1 LAP"`,
    `null`) because OpenF1 mixes numbers, the string "+1 LAP" and nulls in
    one field; json.loads() restores the exact original value, so the
    matching code downstream sees the same inputs as a live fetch. Rows keep
    OpenF1's order. `date` is parsed with format='ISO8601' because some
    timestamps omit fractional seconds.
    """
    resp = requests.get(f"{OPENF1_BASE}/intervals", params={"session_key": session_key})
    resp.raise_for_status()
    raw = pd.DataFrame(resp.json())
    return pd.DataFrame({
        "driver_number": raw["driver_number"],
        "date": pd.to_datetime(raw["date"], utc=True, format="ISO8601"),
        "interval_json": [json.dumps(v) for v in raw["interval"]],
    })
