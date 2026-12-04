"""Laps table cleaning: time parsing, sector-sum guard, backward weather join, Safety Car window, clean-lap flags.

Two errors this module exists to prevent, both silent (no exception, just
wrong numbers):
- Sector1Time/Sector2Time/Sector3Time are already float seconds. Passing
  them through pd.to_timedelta() without unit='s' turns them into
  nanoseconds. They are deliberately not in TIMEDELTA_COLUMNS, and
  check_sector_sum() raises if they ever stop adding up to the lap.
- The weather join is direction='backward': a lap only gets a reading taken
  at or before its LapStartTime. 'nearest' was used once and leaked future
  weather into laps.
"""
import pandas as pd

# Laps CSV columns stored as "0 days HH:MM:SS.ffffff" text. Sector*Time is
# excluded on purpose (float seconds, see module docstring).
TIMEDELTA_COLUMNS = ["Time", "LapTime", "Sector1SessionTime", "Sector2SessionTime",
                     "Sector3SessionTime", "PitOutTime", "PitInTime", "LapStartTime"]

TRACK_STATUS_ALL_CLEAR = 1
TRACK_STATUS_SC_DEPLOYED = 4


def load_laps(path):
    """Read the laps CSV; timedelta columns parsed (from session start), LapStartDate as datetime, Sector*Time left as float s."""
    laps = pd.read_csv(path, index_col=0)
    for col in TIMEDELTA_COLUMNS:
        laps[col] = pd.to_timedelta(laps[col], errors="coerce")
    laps["LapStartDate"] = pd.to_datetime(laps["LapStartDate"], errors="coerce")
    return laps


def load_weather(path):
    """Read the weather CSV; Time parsed as timedelta from session start."""
    weather = pd.read_csv(path, index_col=0)
    weather["Time"] = pd.to_timedelta(weather["Time"], errors="coerce")
    return weather


def check_sector_sum(laps, tol_s):
    """Raise if Sector1+2+3Time (s) differs from laptime_sum_sectortimes (s) by more than tol_s; return (rows compared, max deviation in s)."""
    sector_sum = laps["Sector1Time"] + laps["Sector2Time"] + laps["Sector3Time"]
    comparable = laps["laptime_sum_sectortimes"].notna()
    diff = (sector_sum - laps["laptime_sum_sectortimes"]).abs()
    bad = laps[comparable & (diff > tol_s)]
    if len(bad) > 0:
        raise ValueError(
            f"Sector-time regression check FAILED: {len(bad)} rows exceed {tol_s}s. "
            f"Do not trust anything downstream until this is understood:\n"
            f"{bad[['Driver', 'LapNumber', 'Sector1Time', 'Sector2Time', 'Sector3Time', 'laptime_sum_sectortimes']]}"
        )
    return int(comparable.sum()), float(diff[comparable].max())


def laptime_cross_check(laps, tol_s):
    """Informational: (rows where |LapTime_in_seconds - laptime_sum_sectortimes| > tol_s, max deviation in s). Does not raise."""
    comparable = laps["laptime_sum_sectortimes"].notna()
    diff = (laps["LapTime_in_seconds"] - laps["laptime_sum_sectortimes"]).abs()
    return int((comparable & (diff > tol_s)).sum()), float(diff[comparable].max())


def join_weather_backward(laps, weather, tolerance_s):
    """Attach to each lap the latest weather reading at or before its LapStartTime, at most tolerance_s (s) earlier; laps keep their order and index."""
    weather_sorted = weather.sort_values("Time").reset_index(drop=True)
    by_start = (laps.sort_values("LapStartTime")
                .reset_index(drop=False).rename(columns={"index": "orig_index"})
                .drop(columns=["Time"]).rename(columns={"LapStartTime": "Time"}))
    merged = pd.merge_asof(by_start, weather_sorted, on="Time", direction="backward",
                           tolerance=pd.to_timedelta(tolerance_s, unit="s"))
    merged = merged.rename(columns={"Time": "LapStartTime"}).set_index("orig_index").sort_index()
    merged.index.name = None
    merged.insert(0, "Time", laps["Time"])
    return merged


def sc_windows(track_status):
    """Safety Car periods as [(start, end)] timedeltas from session start: SC deployed (Status 4) to the next all-clear (Status 1)."""
    status = track_status.sort_values("Time").reset_index(drop=True)
    windows, start = [], None
    for t, code in zip(status["Time"], status["Status"]):
        if code == TRACK_STATUS_SC_DEPLOYED:
            start = t
        elif code == TRACK_STATUS_ALL_CLEAR and start is not None:
            windows.append((start, t))
            start = None
    if start is not None:
        windows.append((start, status["Time"].max()))
    return windows


def add_clean_lap_flags(merged, windows, incident_drivers):
    """Add is_* flags, incident_note, clean_pace_lap and clean_telemetry_lap to the weather-joined laps table.

    is_sc_period: the lap's [LapStartTime, Time] interval overlaps any SC
    window (laps with a missing start or end time are not SC laps).
    is_incident_lap: each driver in incident_drivers (driver -> note) on
    their own final lap. clean_telemetry_lap is clean_pace_lap without the
    is_deleted condition (a deleted lap time still has usable telemetry).
    """
    df = merged.copy()
    df["is_green"] = df["TrackStatus"].astype(str) == "1"
    df["is_pit_lap"] = df["PitOutTime"].notna() | df["PitInTime"].notna()
    df["is_accurate"] = df["IsAccurate"] == True
    df["is_deleted"] = df["Deleted"] == True

    in_sc = pd.Series(False, index=df.index)
    for sc_start, sc_end in windows:
        in_sc |= (df["LapStartTime"] <= sc_end) & (df["Time"] >= sc_start)
    df["is_sc_period"] = in_sc

    df["is_incident_lap"] = False
    df["incident_note"] = None
    for driver, note in incident_drivers.items():
        is_driver = df["Driver"] == driver
        final_lap = is_driver & (df["LapNumber"] == df.loc[is_driver, "LapNumber"].max())
        df.loc[final_lap, "is_incident_lap"] = True
        df.loc[final_lap, "incident_note"] = note

    usable = df["is_green"] & ~df["is_pit_lap"] & df["is_accurate"] & ~df["is_sc_period"] & ~df["is_incident_lap"]
    df["clean_pace_lap"] = usable & ~df["is_deleted"]
    df["clean_telemetry_lap"] = usable
    return df


def sc_lap_window(master):
    """(first, last) LapNumber of the Safety Car period, counted on the race leader's laps (Position 1 with is_sc_period).

    Other drivers' lap counts differ: on Miami data is_sc_period covers laps
    5-11 across the field, because some drivers' lap 5 overlaps the SC
    deployment, while the leader's SC laps are 6-11.
    """
    leader_sc = master.loc[(master["Position"] == 1) & master["is_sc_period"], "LapNumber"]
    return int(leader_sc.min()), int(leader_sc.max())
