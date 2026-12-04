import numpy as np
import pandas as pd
import pytest

from f1energy import checks, eligibility
from f1energy.config import MAX_USABLE_BRACKET_GAP_S, OVERTAKE_ELIGIBLE_GAP_S


@pytest.mark.parametrize("raw, expected", [
    ("+0.523", (0.523, "gap")),
    ("0.4", (0.4, "gap")),
    ("LAP 12", (np.nan, "leader")),
    ("1L", (np.nan, "lapped")),
    ("2L", (np.nan, "lapped")),
    (None, (np.nan, "missing")),
    (np.nan, (np.nan, "missing")),
    ("garbage", (np.nan, "missing")),
])
def test_parse_interval(raw, expected):
    gap, kind = eligibility.parse_interval(raw)
    assert kind == expected[1]
    assert (np.isnan(gap) and np.isnan(expected[0])) or gap == expected[0]


def test_find_bracket_match_interpolates_between_two_gap_records():
    times = np.array([100.0, 104.0])
    parsed = [(1.0, "gap"), (2.0, "gap")]
    m = eligibility.find_bracket_match(times, parsed, 101.0, MAX_USABLE_BRACKET_GAP_S)
    assert m["matched_interval_s"] == pytest.approx(1.25)
    assert m["bracket_gap_s"] == pytest.approx(4.0)
    assert m["match_is_extrapolated"] is False


def test_find_bracket_match_falls_back_to_nearest_beyond_max_gap():
    times = np.array([0.0, MAX_USABLE_BRACKET_GAP_S + 10.0])
    parsed = [(1.0, "gap"), (3.0, "gap")]
    m = eligibility.find_bracket_match(times, parsed, 5.0, MAX_USABLE_BRACKET_GAP_S)
    assert m["match_is_extrapolated"] is True
    assert m["matched_interval_s"] == 1.0              # the nearer record (5 s from the first, 35 s from the second)


def test_find_bracket_match_uses_nearest_outside_the_record_range_and_when_a_record_is_not_a_gap():
    times = np.array([10.0, 14.0])
    m = eligibility.find_bracket_match(times, [(1.0, "gap"), (2.0, "gap")], 20.0, 30.0)
    assert m["match_is_extrapolated"] and m["matched_interval_s"] == 2.0
    m = eligibility.find_bracket_match(times, [(1.0, "gap"), (np.nan, "lapped")], 12.0, 30.0)
    assert m["match_is_extrapolated"] and m["matched_interval_kind"] in ("gap", "lapped")


def test_find_bracket_match_none_without_records():
    assert eligibility.find_bracket_match(np.array([]), [], 5.0, 30.0) is None


def test_fallback_correction_thresholds():
    # constant bias well above both thresholds: removed
    corr, resid = eligibility.fallback_correction(pd.Series([-2.0, -2.0, -2.0]), 0.5, 0.3)
    assert corr == -2.0 and resid == 0.0
    # mean below the absolute threshold: left alone
    corr, _ = eligibility.fallback_correction(pd.Series([0.3, 0.3, 0.3]), 0.5, 0.3)
    assert corr == 0.0
    # mean above the absolute threshold but small relative to its spread: left alone
    corr, _ = eligibility.fallback_correction(pd.Series([-12.0, 8.0, -12.0, 8.0]), 0.5, 0.3)
    assert corr == 0.0
    # a single value has no spread: only the absolute threshold applies
    corr, _ = eligibility.fallback_correction(pd.Series([-2.0]), 0.5, 0.3)
    assert corr == -2.0


def test_telemetry_crossing_times_interpolates_and_skips_laps_that_miss_the_point():
    car = pd.DataFrame({
        "Driver": ["AAA"] * 3 + ["BBB"] * 2, "LapNumber": [1] * 3 + [1] * 2,
        "Distance": [5000.0, 5200.0, 5400.0, 100.0, 300.0],
        "SessionTime": pd.to_timedelta([100.0, 102.0, 104.0, 50.0, 52.0], unit="s"),
    })
    got = eligibility.telemetry_crossing_times(car, 5100.0)
    assert got == {("AAA", 1): pytest.approx(101.0)}


def _clean(rows):
    return pd.DataFrame(rows, columns=["Driver", "DriverNumber", "LapNumber", "Position", "detection_point_est_session_s"]).assign(
        crossing_time_is_fallback=False, crossing_time_residual_s=0.0)


def _stream(per_driver):
    recs = []
    for number, (gap_a, gap_b) in per_driver.items():
        for t, g in ((0.0, gap_a), (10.0, gap_b)):
            recs.append({"DriverNumber": number, "SessionTime": pd.to_timedelta(t, unit="s"), "IntervalToPositionAhead": g})
    return pd.DataFrame(recs)


def test_eligible_iff_gap_below_one_second():
    assert OVERTAKE_ELIGIBLE_GAP_S == 1.0
    clean = _clean([("AAA", 1, 5, 2, 5.0), ("BBB", 2, 5, 3, 5.0), ("CCC", 3, 5, 4, 5.0)])
    stream = _stream({1: ("+0.990", "+0.990"), 2: ("+1.000", "+1.000"), 3: ("+1.500", "+1.500")})
    table, _ = eligibility.build_eligibility_table(clean, stream, OVERTAKE_ELIGIBLE_GAP_S, MAX_USABLE_BRACKET_GAP_S)
    got = dict(zip(table["Driver"], table["next_lap_overtake_eligible"]))
    assert got == {"AAA": True, "BBB": False, "CCC": False}          # exactly 1.0 s is not eligible
    assert (table["next_lap_number"] == 6).all()


def test_leader_and_leader_marker_rows_are_not_eligible():
    clean = _clean([("AAA", 1, 5, 1, 5.0), ("BBB", 2, 5, 2, 5.0)])
    stream = _stream({1: ("+0.2", "+0.2"), 2: ("LAP 5", "LAP 5")})
    table, n_leader_marker = eligibility.build_eligibility_table(clean, stream, 1.0, 30.0)
    by = table.set_index("Driver")
    assert bool(by.loc["AAA", "is_track_leader"]) and not bool(by.loc["AAA", "next_lap_overtake_eligible"])
    assert np.isnan(by.loc["AAA", "matched_interval_s"])
    assert not bool(by.loc["BBB", "next_lap_overtake_eligible"])
    assert n_leader_marker == 1


def test_alignment_check_rejects_duplicates_and_wrong_next_lap():
    ok = pd.DataFrame({"Driver": ["A", "A"], "LapNumber": [1, 2], "next_lap_number": [2, 3]})
    assert checks.check_eligibility_alignment(ok) == 2
    with pytest.raises(AssertionError):
        checks.check_eligibility_alignment(pd.concat([ok, ok.iloc[[0]]]))
    with pytest.raises(AssertionError):
        checks.check_eligibility_alignment(ok.assign(next_lap_number=[2, 4]))


@pytest.mark.data
def test_data_eligibility_keys_unique_and_aligned(elig):
    assert checks.check_eligibility_alignment(elig) == len(elig) == 791
    checks.check_no_duplicates(elig, keys=("Driver", "LapNumber"))


@pytest.mark.data
def test_data_eligible_flag_matches_gap_rule(elig):
    known = elig[elig["matched_interval_s"].notna()]
    assert (known["next_lap_overtake_eligible"].astype(bool) == (known["matched_interval_s"] < 1.0)).all()
