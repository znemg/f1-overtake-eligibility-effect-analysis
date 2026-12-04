import dataclasses

import pytest

from f1energy.track import load_miami_2026_profile


@pytest.fixture(scope="module")
def profile():
    return load_miami_2026_profile()


def test_zones_tile_the_lap_without_gaps_or_overlaps(profile):
    zones = profile.power_zones
    assert zones[0][0] == 0.0
    assert zones[-1][1] == profile.track_length_m == 5412.0
    for a, b in zip(zones, zones[1:]):
        assert a[1] == b[0]
    profile.validate_zone_table()                      # the module's own check agrees


def test_validate_zone_table_raises_on_a_gap(profile):
    z = list(profile.power_zones)
    z[1] = (z[1][0] + 10.0, *z[1][1:])                 # open a 10 m gap after zone 0
    broken = dataclasses.replace(profile, power_zones=tuple(z))
    with pytest.raises(AssertionError):
        broken.validate_zone_table()


def test_get_zone_wraps_modulo_lap_length(profile):
    L = profile.track_length_m
    for d in (0.0, 100.0, 2000.0, 5000.0):
        assert profile.get_zone(d + L).zone_name == profile.get_zone(d).zone_name
        assert profile.get_zone(d + 3 * L).zone_name == profile.get_zone(d).zone_name


def test_get_zone_boundaries(profile):
    assert profile.get_zone(368.6).zone_name == "start_straight"
    assert profile.get_zone(368.7).zone_name == "sector1_esses"          # a zone includes its start, excludes its end
    assert profile.get_zone(5411.9).zone_name == "t17_18_19_complex"
    assert profile.get_zone(5412.0).zone_name == "start_straight"        # wraps to 0


def test_detection_point_is_5174_9(profile):
    assert profile.overtake_detection_point_m == 5174.9
    assert profile.get_zone(5174.9).near_overtake_detection_point
    assert not profile.get_zone(2000.0).near_overtake_detection_point


def test_three_straight_mode_zones(profile):
    names = [z[4] for z in profile.power_zones if z[3]]
    assert names == ["start_straight", "back_straight", "top_straight"]
