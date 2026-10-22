"""Step 01: download every external input into data/raw/. Every later step runs offline.

All from FastF1 (through its cache):
  session_results.csv, race_control_messages.csv, track_status.csv,
  circuit_info_fastf1.json, event_info.json
  fastf1_lap_car_data.parquet      Driver, LapNumber, SessionTime, Distance (m), every lap
  fastf1_lap_positions.parquet     Driver, LapNumber, Position
  fastf1_interval_stream.parquet   SessionTime, DriverNumber, IntervalToPositionAhead (raw text)

The last three feed the Overtake-eligibility step: car data says when each
driver crossed the detection point, the interval stream gives the gap to
the car ahead at that moment (same session clock), and positions identify
the race leader, who has no car ahead.

History: until 2026-10-16 the gap came from OpenF1's /v1/intervals
(old scripts/09_fetch_overtake_eligibility.py). It now comes from FastF1's
own timing stream, so FastF1 is the only API this project downloads from.

The TracingInsights laps/weather CSVs and per-lap telemetry JSON are not
downloaded here: they come from the TracingInsights export tool and repo
(see README / config.TELEMETRY_DIR).
"""
import json

from f1energy import fetch
from f1energy.config import DATA_RAW_DIR

DATA_RAW_DIR.mkdir(parents=True, exist_ok=True)

session = fetch.load_session()

session.results.to_csv(DATA_RAW_DIR / "session_results.csv")
session.race_control_messages.to_csv(DATA_RAW_DIR / "race_control_messages.csv")
session.track_status.to_csv(DATA_RAW_DIR / "track_status.csv")
with open(DATA_RAW_DIR / "circuit_info_fastf1.json", "w") as f:
    json.dump(fetch.circuit_info_dict(session), f, indent=2, default=str)
with open(DATA_RAW_DIR / "event_info.json", "w") as f:
    json.dump(fetch.event_dict(session), f, indent=2, default=str)

car_data = fetch.lap_car_data(session)
car_data.to_parquet(DATA_RAW_DIR / "fastf1_lap_car_data.parquet", index=False)
positions = fetch.lap_positions(session)
positions.to_parquet(DATA_RAW_DIR / "fastf1_lap_positions.parquet", index=False)
intervals = fetch.interval_stream(session)
intervals.to_parquet(DATA_RAW_DIR / "fastf1_interval_stream.parquet", index=False)

n_laps = car_data.groupby(["Driver", "LapNumber"]).ngroups
print(f"FastF1 {session.event['EventName']} {session.name}: "
      f"{len(session.results)} drivers, {len(session.race_control_messages)} race-control messages, "
      f"{len(session.track_status)} track-status changes")
print(f"Lap car data: {len(car_data)} samples over {n_laps} laps "
      f"(session has {session.laps['LapNumber'].notna().sum()} numbered laps)")
print(f"Lap positions: {len(positions)} rows, {positions['Position'].isna().sum()} without a position")
print(f"Interval stream: {len(intervals)} records, {intervals['DriverNumber'].nunique()} drivers, "
      f"{intervals['IntervalToPositionAhead'].isna().sum()} without a value")
print(f"Written to {DATA_RAW_DIR}")
