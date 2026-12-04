"""Regression lock: rebuild the v1 analysis table from data/processed/ and refit the pre-specified narrow-window model.
If any assertion here fails, a v1 result has changed."""
import pytest

from f1energy import checks
from f1energy import regression as rg
from f1energy.track import load_miami_2026_profile

pytestmark = pytest.mark.data

NARROW = {"narrow": (-0.5, 0.5)}


@pytest.fixture(scope="module")
def built(master, elig, tele):
    profile = load_miami_2026_profile()
    laps, counts = rg.build_outcome_table(master, elig)
    zones = rg.straight_zones(profile, rg.MODELLED_STRAIGHTS)
    long = rg.straight_outcomes(tele, laps, zones)
    return profile, laps, counts, long


def test_outcome_table_counts(built):
    _, laps, counts, long = built
    assert list(counts.values()) == [791, 688, 648, 648]
    assert len(laps) == 648 and int(laps["eligible"].sum()) == 131
    assert len(long) == 2 * 648
    checks.check_no_duplicates(long)


def test_narrow_window_vmax_estimates_are_unchanged(built):
    _, _, _, long = built
    table, _ = rg.run_fits(long, "vmax", rg.MODELLED_STRAIGHTS, NARROW)
    got = table.set_index("straight")
    back, top = got.loc["back_straight"], got.loc["top_straight"]
    assert (back["jump_kmh"], back["ci_lo"], back["ci_hi"]) == (4.609, 1.413, 7.804)
    assert (top["jump_kmh"], top["ci_lo"], top["ci_hi"]) == (-0.706, -4.291, 2.880)
    assert back["n"] == top["n"] == 147 and back["n_treated"] == top["n_treated"] == 90


def test_speed_trap_location(built, tele, master):
    trap_m, _, n_laps = rg.locate_speed_trap(tele, master)
    assert trap_m == 4655.0 and n_laps == 791
