"""Compare regenerated outputs in data/processed/ against the frozen _baseline/ copy (not part of the pipeline).

Usage:
    python scripts/_check_equivalence.py behavior_covariates.parquet master_laps_metadata.csv ...

Tables must have the same shape, columns, dtypes and values; floats are
compared with rtol = atol = 1e-9. Exits non-zero if any table differs.
"""
import argparse
import sys

import pandas as pd

from f1energy.config import DATA_PROCESSED_DIR, PROJECT_ROOT

BASELINE_PROCESSED_DIR = PROJECT_ROOT / "_baseline" / "processed"
FLOAT_TOL = 1e-9


def read_table(path):
    """Read a processed table (.parquet, or .csv written with its index as the first column)."""
    if path.suffix == ".parquet":
        return pd.read_parquet(path)
    return pd.read_csv(path, index_col=0)


def compare_table(name):
    """Return (passed, message) for one table name, new output vs. baseline."""
    new_path, base_path = DATA_PROCESSED_DIR / name, BASELINE_PROCESSED_DIR / name
    for p in (new_path, base_path):
        if not p.exists():
            return False, f"missing: {p}"
    new, base = read_table(new_path), read_table(base_path)
    if new.shape != base.shape:
        return False, f"shape {new.shape} vs baseline {base.shape}"
    if list(new.columns) != list(base.columns):
        added = sorted(set(new.columns) - set(base.columns))
        dropped = sorted(set(base.columns) - set(new.columns))
        return False, f"columns differ (added {added}, dropped {dropped}, or reordered)"
    try:
        pd.testing.assert_frame_equal(new, base, check_exact=False, rtol=FLOAT_TOL, atol=FLOAT_TOL)
    except AssertionError as e:
        return False, str(e).splitlines()[0] + " | " + " ".join(str(e).splitlines()[1:4])
    return True, f"shape {new.shape}, {len(new.columns)} columns identical"


parser = argparse.ArgumentParser()
parser.add_argument("tables", nargs="+", help="file names inside data/processed/")
args = parser.parse_args()

n_failed = 0
for name in args.tables:
    passed, message = compare_table(name)
    n_failed += not passed
    print(f"{'PASS' if passed else 'FAIL'}  {name}: {message}")

print(f"\n{len(args.tables) - n_failed}/{len(args.tables)} tables match _baseline/.")
sys.exit(1 if n_failed else 0)
