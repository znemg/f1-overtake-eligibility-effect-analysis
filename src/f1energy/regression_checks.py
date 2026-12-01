"""Robustness checks for the v1 regression (notebooks/06_v1_regression.ipynb). Import these from the notebook.

Status of every function: EXPLORATORY / SENSITIVITY, not part of the pre-specification of 2026-11-19. They were added after
the primary and secondary fits had been seen (see the balance check: some drivers sit almost entirely on one side of the
threshold). Report them as such, with the date, and do not use them to choose between specifications after the fact.

All functions take the lap x straight table for ONE straight (columns Driver, LapNumber, eligible (0/1), margin, Compound,
TyreLife, plus the outcome column) and return DataFrames of estimates; nothing is printed or plotted here.

The quantity of interest is always the coefficient on the treatment term: the jump at the threshold, in km/h.
"""
import pandas as pd
import statsmodels.formula.api as smf

CONTROLS = "C(Compound, Treatment('MEDIUM')) + TyreLife + LapNumber"


def _window(d, running, lo, hi):
    if lo is not None:
        d = d[d[running] >= lo]
    if hi is not None:
        d = d[d[running] <= hi]
    return d


def _summary(label, res, term, d, treat):
    ci = res.conf_int().loc[term]
    return {"check": label, "n": len(d), "n_treated": int(d[treat].sum()), "n_drivers": d["Driver"].nunique(),
            "jump_kmh": res.params[term], "se": res.bse[term], "ci_lo": ci.iloc[0], "ci_hi": ci.iloc[1]}


def mixed_jump(d, outcome, treat="eligible", running="margin", extra="", lo=None, hi=None, label="mixed"):
    """Same model as the primary fit (driver random intercept), generalised so the treatment and running variable can be
    swapped (placebo cuts) and extra terms added (`extra`, e.g. a quadratic). Returns (one-row DataFrame, fit)."""
    d = _window(d, running, lo, hi).dropna(subset=[outcome, running, treat, "TyreLife", "LapNumber", "Compound"])
    rhs = f"{treat} + {running} + {running}:{treat}{extra} + {CONTROLS}"
    res = smf.mixedlm(f"{outcome} ~ {rhs}", data=d, groups=d["Driver"]).fit(reml=True)
    row = _summary(label, res, treat, d, treat)
    row["converged"] = res.converged
    row["driver_var"] = float(res.cov_re.iloc[0, 0])
    return pd.DataFrame([row]), res


def driver_fixed_effects(d, outcome, lo=None, hi=None):
    """Driver dummies instead of a random intercept: uses within-driver variation only. Cluster-robust SE by driver
    (about 20 clusters, so the SE is approximate). If the jump collapses here, the random-intercept estimate was leaning on
    between-driver differences (some drivers sit almost entirely on one side of the threshold)."""
    d = _window(d, "margin", lo, hi).dropna(subset=[outcome, "margin", "TyreLife", "LapNumber", "Compound"])
    rhs = f"eligible + margin + margin:eligible + {CONTROLS} + C(Driver)"
    res = smf.ols(f"{outcome} ~ {rhs}", data=d).fit(cov_type="cluster", cov_kwds={"groups": d["Driver"]})
    return pd.DataFrame([_summary("driver fixed effects (OLS, cluster SE)", res, "eligible", d, "eligible")])


def bandwidth_sweep(d, outcome, bandwidths=(0.3, 0.5, 0.75, 1.0)):
    """Primary model refitted on |margin| < bw for each bandwidth. A jump that changes a lot across bandwidths is
    sensitive to functional form. A failed fit gets a row with the error message instead of stopping the sweep."""
    rows = []
    for bw in bandwidths:
        try:
            row, _ = mixed_jump(d, outcome, lo=-bw, hi=bw, label=f"|margin| < {bw}")
            rows.append(row)
        except Exception as exc:  # noqa: BLE001  (report, don't hide: the message is in the table)
            rows.append(pd.DataFrame([{"check": f"|margin| < {bw}", "error": f"{type(exc).__name__}: {exc}"}]))
    return pd.concat(rows, ignore_index=True)


def quadratic_margin(d, outcome, lo=-1.0, hi=3.0):
    """Curvature check on the wide window: adds margin^2 (separate on each side) to the primary model. If the wide-window
    jump shrinks toward the narrow-window one, the gap between them was curvature, not an effect."""
    row, _ = mixed_jump(d, outcome, extra=" + I(margin**2) + I(margin**2):eligible", lo=lo, hi=hi,
                          label=f"wide [{lo}, {hi}] + quadratic")
    return row


def placebo_jump(d, outcome, side, offset_s=0.5, bw=0.25):
    """Fake threshold on ONE side of the real one, where no jump should exist.

    side="eligible":     rows with margin < 0 only; fake cut at margin = -offset_s (gap = 1 - offset_s s).
    side="not_eligible": rows with margin >= 0 only; fake cut at margin = +offset_s (gap = 1 + offset_s s).
    The fake treatment is 'closer than the fake cut'; the running variable is re-centred on it; fitted on |running| < bw.
    Returns a one-row DataFrame; n / n_treated tell you whether the placebo is estimable at all."""
    if side == "eligible":
        cut, rows = -offset_s, d[d["margin"] < 0]
    elif side == "not_eligible":
        cut, rows = offset_s, d[d["margin"] >= 0]
    else:
        raise ValueError("side must be 'eligible' or 'not_eligible'")
    rows = rows.assign(fake_treat=(rows["margin"] < cut).astype(int), fake_margin=rows["margin"] - cut)
    row, _ = mixed_jump(rows, outcome, treat="fake_treat", running="fake_margin", lo=-bw, hi=bw,
                        label=f"placebo, {side} side, cut at margin {cut:+.2f}")
    return row


def drop_one_driver(d, outcome, lo=-0.5, hi=0.5):
    """Primary model refitted without each driver in turn, in the narrow window. Returns one row per dropped driver,
    sorted by jump; a large swing means one or two drivers drive the estimate."""
    rows = []
    for drv in sorted(d["Driver"].unique()):
        try:
            row, _ = mixed_jump(d[d["Driver"] != drv], outcome, lo=lo, hi=hi, label=f"without {drv}")
            row["dropped"] = drv
            rows.append(row)
        except Exception as exc:  # noqa: BLE001
            rows.append(pd.DataFrame([{"check": f"without {drv}", "dropped": drv, "error": f"{type(exc).__name__}: {exc}"}]))
    return pd.concat(rows, ignore_index=True).sort_values("jump_kmh").reset_index(drop=True)


def braked_before_fixed_by_side(long, window=(-0.5, 0.5)):
    """Share of laps that were already braking at the fixed distance, per straight and eligibility side, in the window.
    If eligible laps brake earlier, speed at the fixed distance is biased by that. Needs the columns `straight`,
    `braked_before_fixed`, `eligible`, `margin` from the lap x straight table."""
    w = _window(long, "margin", *window)
    return (w.groupby(["straight", "eligible"])["braked_before_fixed"]
              .agg(share="mean", n="size", n_braked="sum").round(3))
