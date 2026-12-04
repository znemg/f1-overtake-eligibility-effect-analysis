import warnings

import pandas as pd
import pytest

from f1energy import checks, cleaning
from f1energy.config import SECTOR_SUM_TOLERANCE_S


def _td(text):
    """'H:MM:SS' -> Timedelta, built from numeric seconds (string parsing trips a numpy/pandas deprecation warning)."""
    h, m, sec = (int(x) for x in text.split(":"))
    return pd.to_timedelta(h * 3600 + m * 60 + sec, unit="s")


def _laps(n=5):
    s1, s2, s3 = [30.0 + i for i in range(n)], [28.0] * n, [25.0] * n
    return pd.DataFrame({
        "Driver": ["AAA"] * n, "LapNumber": range(1, n + 1),
        "Sector1Time": s1, "Sector2Time": s2, "Sector3Time": s3,
        "laptime_sum_sectortimes": [a + b + c for a, b, c in zip(s1, s2, s3)],
    })


def test_sector_sum_passes_on_float_seconds():
    n, max_dev = cleaning.check_sector_sum(_laps(), SECTOR_SUM_TOLERANCE_S)
    assert n == 5 and max_dev == 0.0


def test_sector_sum_raises_on_nanosecond_bug():
    """Float seconds passed through pd.to_timedelta without unit='s' become nanoseconds (about 3e-8 s)."""
    laps = _laps()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)      # the bug itself triggers this warning
        for col in ("Sector1Time", "Sector2Time", "Sector3Time"):
            laps[col] = pd.to_timedelta(laps[col]).dt.total_seconds()
    assert laps["Sector1Time"].max() < 1e-6          # the bug really produced near-zero values
    with pytest.raises(ValueError, match="Sector-time regression check FAILED"):
        cleaning.check_sector_sum(laps, SECTOR_SUM_TOLERANCE_S)


def test_sector_columns_are_not_parsed_as_timedelta():
    assert not {"Sector1Time", "Sector2Time", "Sector3Time"} & set(cleaning.TIMEDELTA_COLUMNS)


def _flag_input():
    t = _td
    return pd.DataFrame({
        "Driver": ["AAA", "AAA", "AAA", "BBB", "BBB"],
        "LapNumber": [1, 2, 3, 1, 2],
        "TrackStatus": ["1", "1", "1", "1", "1"],
        "PitOutTime": [pd.NaT, pd.NaT, pd.NaT, pd.NaT, pd.NaT],
        "PitInTime": [pd.NaT, t("0:03:05"), pd.NaT, pd.NaT, pd.NaT],      # AAA lap 2 is a pit-in lap
        "IsAccurate": [True] * 5,
        "Deleted": [False] * 5,
        "LapStartTime": [t("0:00:00"), t("0:01:30"), t("0:03:00"), t("0:00:00"), t("0:01:30")],
        "Time": [t("0:01:30"), t("0:03:00"), t("0:04:30"), t("0:01:30"), t("0:03:00")],
    })


def test_flag_polarity_true_means_bad():
    df = cleaning.add_clean_lap_flags(_flag_input(), windows=[], incident_drivers={"BBB": "crash"})
    assert df["is_pit_lap"].tolist() == [False, True, False, False, False]
    assert df["is_incident_lap"].tolist() == [False, False, False, False, True]    # BBB's final lap only
    assert df["clean_telemetry_lap"].tolist() == [True, False, True, True, False]


def test_sc_period_flag_marks_overlapping_laps():
    t = _td
    df = cleaning.add_clean_lap_flags(_flag_input(), windows=[(t("0:01:40"), t("0:02:00"))], incident_drivers={})
    # lap 2 of each driver (1:30 to 3:00) overlaps the window, lap 1 and AAA lap 3 do not
    assert df.loc[df["LapNumber"] == 2, "is_sc_period"].all()
    assert not df.loc[df["LapNumber"] != 2, "is_sc_period"].any()
    assert not df.loc[df["is_sc_period"], "clean_telemetry_lap"].any()


def _master_flags(**overrides):
    base = pd.DataFrame({
        "is_pit_lap": [False] * 10, "is_sc_period": [False] * 10, "is_incident_lap": [False] * 10,
        "is_green": [True] * 10, "is_accurate": [True] * 10, "clean_telemetry_lap": [True] * 10,
    })
    for col, values in overrides.items():
        base[col] = values
    return base


def test_filter_polarity_check_accepts_consistent_flags():
    summary = checks.check_filter_polarity(_master_flags())
    assert summary.loc["is_pit_lap", "n_true"] == 0


def test_filter_polarity_check_raises_when_a_bad_flag_is_on_a_clean_lap():
    with pytest.raises(AssertionError, match="is_pit_lap"):
        checks.check_filter_polarity(_master_flags(is_pit_lap=[True] + [False] * 9))


def test_filter_polarity_check_raises_on_inverted_flag():
    inverted = _master_flags(is_pit_lap=[True] * 10, clean_telemetry_lap=[False] * 10)
    with pytest.raises(AssertionError, match="inverted"):
        checks.check_filter_polarity(inverted)


def test_weather_join_is_backward_not_nearest():
    t = _td
    laps = pd.DataFrame({"Driver": ["AAA"], "LapNumber": [1], "Time": [t("0:03:00")], "LapStartTime": [t("0:01:40")]})
    weather = pd.DataFrame({"Time": [t("0:01:00"), t("0:01:50")], "AirTemp": [20.0, 99.0]})
    # at lap start (1:40) the nearest reading is the one at 1:50 (future); backward must pick 1:00
    out = cleaning.join_weather_backward(laps, weather, tolerance_s=90)
    assert out["AirTemp"].iloc[0] == 20.0


def test_weather_join_respects_tolerance():
    t = _td
    laps = pd.DataFrame({"Driver": ["AAA"], "LapNumber": [1], "Time": [t("0:10:00")], "LapStartTime": [t("0:05:00")]})
    weather = pd.DataFrame({"Time": [t("0:01:00")], "AirTemp": [20.0]})
    assert cleaning.join_weather_backward(laps, weather, tolerance_s=90)["AirTemp"].isna().all()


def test_sc_windows_and_lap_window():
    t = _td
    status = pd.DataFrame({"Time": [t("0:00:00"), t("0:10:00"), t("0:20:00")], "Status": [1, 4, 1]})
    assert cleaning.sc_windows(status) == [(t("0:10:00"), t("0:20:00"))]
    master = pd.DataFrame({"Position": [1, 1, 1, 2], "is_sc_period": [False, True, True, True],
                           "LapNumber": [4, 5, 6, 3]})
    assert cleaning.sc_lap_window(master) == (5, 6)       # only the leader's laps count


@pytest.mark.data
def test_data_sc_lap_window_is_6_to_11(master):
    assert cleaning.sc_lap_window(master) == (6, 11)


@pytest.mark.data
def test_data_791_clean_laps_of_1040(master):
    assert len(master) == 1040
    assert int(master["clean_telemetry_lap"].sum()) == 791


@pytest.mark.data
def test_data_sector_sum_and_polarity_pass(master):
    cleaning.check_sector_sum(master, SECTOR_SUM_TOLERANCE_S)
    checks.check_filter_polarity(master)
