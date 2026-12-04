import numpy as np
import pytest

from f1energy import features
from f1energy.config import GRID_STEP_M, PEDAL_FULL_THROTTLE_PCT


def _tel(n=200, max_m=1000.0):
    d = np.linspace(0.0, max_m, n)
    return {
        "distance": d.tolist(), "speed": (100 + 0.1 * d).tolist(), "throttle": np.full(n, 50.0).tolist(),
        "rpm": (8000 + d).tolist(), "gear": (1 + (d // 250)).astype(int).tolist(),
        "brake": (d > 900).astype(int).tolist(), "drs": [0] * n, "acc_x": np.zeros(n).tolist(), "acc_y": np.zeros(n).tolist(),
    }


def test_resample_lap_gives_a_5m_grid():
    out, reason = features.resample_lap(_tel(), GRID_STEP_M)
    assert reason is None
    assert out["distance"].iloc[0] == 0.0
    assert np.allclose(np.diff(out["distance"]), 5.0)
    assert out["distance"].is_monotonic_increasing
    assert out["distance"].max() < 1000.0
    assert not out[features.CONTINUOUS_CHANNELS].isna().any().any()


def test_resample_lap_interpolates_continuous_and_holds_discrete():
    out, _ = features.resample_lap(_tel(), GRID_STEP_M)
    row = out.loc[out["distance"] == 500.0].iloc[0]
    assert row["speed"] == pytest.approx(150.0)                       # linear: 100 + 0.1 * 500
    assert set(out["gear"].unique()) <= {1, 2, 3, 4}                   # no fractional gear invented
    assert set(out["brake"].unique()) <= {0.0, 1.0}


def test_resample_lap_without_drs_channel_gets_zero():
    tel = _tel()
    tel["drs"] = None
    out, _ = features.resample_lap(tel, GRID_STEP_M)
    assert (out["drs"] == 0).all()


def test_resample_lap_skips_non_monotonic_distance():
    tel = _tel()
    tel["distance"][50], tel["distance"][51] = tel["distance"][51], tel["distance"][50]
    out, reason = features.resample_lap(tel, GRID_STEP_M)
    assert out is None and "monotonic" in reason


def test_pedal_regime_boundary_at_98_percent():
    assert PEDAL_FULL_THROTTLE_PCT == 98.0
    brake = np.array([0, 0, 0, 0, 1])
    throttle = np.array([98.0, 97.9, 50.0, 0.0, 100.0])
    got = features.pedal_regime(brake, throttle, PEDAL_FULL_THROTTLE_PCT)
    assert got.tolist() == ["full_throttle", "partial_throttle", "partial_throttle", "coasting", "braking"]


def test_rule_state_uses_its_own_threshold():
    got = features.rule_state(np.array([0, 0, 1]), np.array([99.0, 98.5, 100.0]), 99)
    assert got.tolist() == ["full_throttle", "partial_throttle_no_brake", "braking"]


@pytest.mark.data
def test_data_resampled_telemetry_shape(tele_full):
    assert len(tele_full) == 844_187
    assert tele_full[["Driver", "LapNumber"]].drop_duplicates().shape[0] == 791
