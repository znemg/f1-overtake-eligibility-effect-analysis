import numpy as np
import pandas as pd

from f1energy import regression_checks as rc

N_DRIVERS = 8


def _synthetic(jump, seed=0, n=500):
    """Laps with margin uniform on [-1, 1], eligible = margin < 0, a driver intercept, and `jump` km/h added when eligible."""
    rng = np.random.default_rng(seed)
    d = pd.DataFrame({
        "Driver": rng.choice([f"D{i}" for i in range(N_DRIVERS)], n),
        "margin": rng.uniform(-1.0, 1.0, n),
        "Compound": rng.choice(["SOFT", "MEDIUM", "HARD"], n),
        "TyreLife": rng.integers(1, 30, n),
        "LapNumber": rng.integers(2, 57, n),
    })
    d["eligible"] = (d["margin"] < 0).astype(int)
    driver_effect = d["Driver"].map({f"D{i}": rng.normal(0, 2) for i in range(N_DRIVERS)})
    d["vmax"] = 300 + jump * d["eligible"] + 1.0 * d["margin"] + driver_effect + rng.normal(0, 1.0, n)
    return d


SEEDS = range(20)
MIN_COVERED = 16        # a 95% CI covers the truth in 19 of 20 fits on average; P(15 or fewer of 20) is about 0.3%


def _fits(jump):
    return [rc.mixed_jump(_synthetic(jump=jump, seed=s), "vmax")[0].iloc[0] for s in SEEDS]


def test_mixed_jump_recovers_a_planted_jump():
    """One fit's 95% CI misses the truth about 1 time in 20 by design, so check many independent datasets:
    every estimate within 4 SE of 5, the CI covering 5 in at least MIN_COVERED of 20, and no bias on average."""
    fits = _fits(jump=5.0)
    assert all(abs(r["jump_kmh"] - 5.0) < 4 * r["se"] for r in fits)
    assert sum(r["ci_lo"] < 5.0 < r["ci_hi"] for r in fits) >= MIN_COVERED
    assert abs(np.mean([r["jump_kmh"] for r in fits]) - 5.0) < 0.3
    assert all(r["converged"] for r in fits)


def test_mixed_jump_finds_no_jump_when_none_is_planted():
    fits = _fits(jump=0.0)
    assert all(abs(r["jump_kmh"]) < 4 * r["se"] for r in fits)
    assert sum(r["ci_lo"] < 0.0 < r["ci_hi"] for r in fits) >= MIN_COVERED
    assert abs(np.mean([r["jump_kmh"] for r in fits])) < 0.3


def test_mixed_jump_window_restricts_rows():
    d = _synthetic(jump=5.0)
    row, _ = rc.mixed_jump(d, "vmax", lo=-0.5, hi=0.5)
    assert row.iloc[0]["n"] == int(d["margin"].between(-0.5, 0.5).sum())


def test_bandwidth_sweep_returns_one_row_per_bandwidth():
    out = rc.bandwidth_sweep(_synthetic(jump=5.0), "vmax", bandwidths=(0.3, 0.5, 0.75, 1.0))
    assert len(out) == 4
    assert out["jump_kmh"].notna().all()
    assert len(rc.bandwidth_sweep(_synthetic(jump=5.0), "vmax", bandwidths=(0.5, 1.0))) == 2


def test_drop_one_driver_returns_one_row_per_driver():
    d = _synthetic(jump=5.0)
    out = rc.drop_one_driver(d, "vmax", lo=-1.0, hi=1.0)
    assert len(out) == d["Driver"].nunique() == N_DRIVERS
    assert set(out["dropped"]) == set(d["Driver"])
    assert out["jump_kmh"].is_monotonic_increasing
