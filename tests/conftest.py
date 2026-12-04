"""Shared fixtures. Unit tests build their own small synthetic data. Data tests (marker `data`) read the real
data/processed/ files read-only and skip when a file is missing, so the suite passes on a fresh clone."""
import pandas as pd
import pytest

from f1energy.config import DATA_PROCESSED_DIR


def _require(name):
    path = DATA_PROCESSED_DIR / name
    if not path.exists():
        pytest.skip(f"{path} not found (run the pipeline first)")
    return path


@pytest.fixture(scope="session")
def master():
    """master_laps_metadata.csv as the notebook loads it (LapNumber int64)."""
    df = pd.read_csv(_require("master_laps_metadata.csv"), index_col=0)
    df["LapNumber"] = df["LapNumber"].astype("int64")
    return df


@pytest.fixture(scope="session")
def elig():
    return pd.read_parquet(_require("overtake_eligibility.parquet"))


@pytest.fixture(scope="session")
def tele_full():
    """resampled_telemetry.parquet, all columns."""
    return pd.read_parquet(_require("resampled_telemetry.parquet"))


@pytest.fixture(scope="session")
def tele(tele_full):
    """The four columns the regression uses (plus keys), as the notebook loads them."""
    t = tele_full[["Driver", "LapNumber", "distance", "speed", "brake"]].copy()
    t["LapNumber"] = t["LapNumber"].astype("int64")
    return t
