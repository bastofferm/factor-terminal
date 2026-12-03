"""Macro history beside the relative-value signals: the arithmetic.

Return Forecasts > Macro shows the economy the views were scored in -
inflation, growth, financial conditions, interest rates and the equity market -
month by month, and how each view's value and carry inputs moved with it. This
module holds the pure functions: monthly transforms, where a series stands
today, and a correlation with a noise band that allows for how slowly these
series move.

Correlation, not regression and not a forecast. Nothing here says that a macro
variable predicts a spread; it says whether the two have tended to sit high
together (levels) or to rise together (twelve-month changes).

The band matters more than the coefficient. Two monthly series that each move
slowly share far fewer independent observations than they have months: a
valuation spread and an inflation rate that both trend for years will show a
large correlation whether or not they are related. With r1 and r2 the lag-one
autocorrelations of the two series, the effective sample size is

    n_eff = n (1 - r1 r2) / (1 + r1 r2)                  (Bretherton et al. 1999)

and under no relationship the sample correlation has a standard deviation of
about 1 / sqrt(n_eff). Twelve-month changes overlap, and the dependence that
leaves sits at lag twelve rather than lag one, which Bartlett's sum over lags
sees and the AR(1) form does not; the smaller of the two is used. A correlation
inside +-2 / sqrt(n_eff) is one two unrelated series of that persistence
produce about one time in twenty, and the page fades it. For twenty-five years
of levels with r ~ 0.98 that band is near +-0.8; for twelve-month changes it is
nearer +-0.4.

Pure functions over pandas objects; no I/O.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TRADING_DAYS = 252
MIN_OVERLAP = 36          # months two series must share before a correlation is shown
CHANGE_MONTHS = 12        # the horizon of the "changes" correlation


# ---------------------------------------------------------------------------
# monthly transforms
# ---------------------------------------------------------------------------

def monthly(x: pd.Series | None) -> pd.Series:
    """Last observation in each calendar month, on a regular month-end index.

    Months with no observation are NaN rather than dropped, so a shift of twelve
    is always twelve months and never twelve observations.
    """
    if x is None:
        return pd.Series(dtype=float)
    if isinstance(x, pd.Series) and isinstance(x.index, pd.DatetimeIndex) and x.index.freqstr == "ME":
        # Already on a regular month-end index (what window() returns): the
        # resample would change nothing, and the history makes a few thousand
        # of these calls when it correlates.
        s = x.astype(float)
        return s.where(np.isfinite(s))
    s = pd.Series(x, dtype=float).dropna()
    s = s[np.isfinite(s)]
    if s.empty:
        return pd.Series(dtype=float)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s.resample("ME").last()


def yoy(level: pd.Series | None) -> pd.Series:
    """Twelve-month percentage change of a monthly level (CPI, payrolls).

    A single month missing inside the level is filled log-linearly from its two
    neighbours before the change is taken. October 2025 has no CPI (the federal
    shutdown cancelled its collection), and without the fill October 2026 would
    have no twelve-month change either, a year after the gap. Two or more missing
    months in a row stay missing.
    """
    m = monthly(level)
    if not m.empty and m.dropna().gt(0).all():
        # pandas' interpolate(limit=1) would also fill the first month of a longer
        # gap; only a month with a reading on both sides qualifies.
        alone = m.isna() & m.shift(1).notna() & m.shift(-1).notna()
        if alone.any():
            filled = np.exp(np.log(m).interpolate(limit_area="inside"))
            m = m.where(~alone, filled)
    return (m / m.shift(12) - 1.0).dropna()


def change(x: pd.Series | None, months: int) -> pd.Series:
    """Difference over `months` months, in the series' own units."""
    m = monthly(x)
    return (m - m.shift(months)).dropna()


def trailing_return(daily_log: pd.Series | None, months: int = 12) -> pd.Series:
    """Compound total return over the trailing `months`, at each month-end, from
    daily log returns."""
    if daily_log is None:
        return pd.Series(dtype=float)
    r = pd.Series(daily_log, dtype=float).dropna()
    if r.empty:
        return pd.Series(dtype=float)
    lp = r.cumsum().resample("ME").last()
    return np.expm1(lp - lp.shift(months)).dropna()


def drawdown(daily_log: pd.Series | None) -> pd.Series:
    """Month-end distance below the running peak of the total-return level."""
    if daily_log is None:
        return pd.Series(dtype=float)
    r = pd.Series(daily_log, dtype=float).dropna()
    if r.empty:
        return pd.Series(dtype=float)
    lp = r.cumsum()
    dd = np.expm1(lp - lp.cummax())
    return dd.resample("ME").last().dropna()


def realised_vol(daily_log: pd.Series | None, days: int = 63) -> pd.Series:
    """Annualised volatility of daily returns over the trailing `days`, at month-ends."""
    if daily_log is None:
        return pd.Series(dtype=float)
    r = pd.Series(daily_log, dtype=float).dropna()
    if r.empty:
        return pd.Series(dtype=float)
    vol = r.rolling(days, min_periods=int(days * 0.8)).std(ddof=1) * np.sqrt(TRADING_DAYS)
    return vol.resample("ME").last().dropna()


def window(x: pd.Series | None, start, end) -> pd.Series:
    """A monthly series on exactly the month-ends from `start` to `end`."""
    months = pd.date_range(pd.Timestamp(start) + pd.offsets.MonthEnd(0),
                           pd.Timestamp(end) + pd.offsets.MonthEnd(0), freq="ME")
    return monthly(x).reindex(months)


# ---------------------------------------------------------------------------
# where a series stands
# ---------------------------------------------------------------------------

def snapshot(x: pd.Series | None) -> dict | None:
    """The latest value of a monthly series against the span it is given.

    Changes are over three and twelve calendar months, in the series' own units
    (percentage points for a rate). The percentile is the share of the span's
    months at or below the latest value, so it says "high for this span", not
    "high for all time".
    """
    m = monthly(x)
    s = m.dropna()
    if s.size < 2:
        return None
    last_on = s.index[-1]
    last = float(s.iloc[-1])

    def back(k: int) -> float | None:
        # A release skipped that month (the October 2025 shutdown left CPI and
        # unemployment without one) falls back to the month before it, no further.
        for lag in (k, k + 1):
            v = m.get(last_on - pd.offsets.MonthEnd(lag), np.nan)
            if not pd.isna(v):
                return last - float(v)
        return None

    return {"value": last, "as_of": last_on.date().isoformat(),
            "chg_3m": back(3), "chg_12m": back(12),
            "pct": float((s <= last).mean()), "min": float(s.min()), "max": float(s.max()),
            "mean": float(s.mean()), "n": int(s.size), "from": s.index[0].date().isoformat()}


# ---------------------------------------------------------------------------
# moving together
# ---------------------------------------------------------------------------

def ar1(x: pd.Series) -> float:
    """Lag-one autocorrelation of a regular monthly series; pairs with a gap drop out."""
    return float(acf(x, 1)[0])


def effective_n(n: int, r1: float, r2: float) -> float:
    """Bretherton et al. (1999): the independent observations two AR(1)-like
    series of n months share. Never more than n - negative persistence products
    would claim extra information the sample does not have - and never below 2."""
    if not (np.isfinite(r1) and np.isfinite(r2)):
        return float(n)
    rr = float(np.clip(r1 * r2, -0.999, 0.999))
    return float(np.clip(n * (1.0 - rr) / (1.0 + rr), 2.0, n))


def acf(x: pd.Series, lags: int) -> np.ndarray:
    """Autocorrelations at lags 1..lags of a regular monthly series; pairs with a
    gap drop out. NaN where a lag has too few pairs.

    Each lag is the Pearson correlation of the pairs it has, as pandas'
    s.corr(s.shift(k)) computes it, in numpy: a run correlates a few thousand
    pairs of series, and a pandas call per lag tripled its time."""
    v = np.asarray(pd.Series(x, dtype=float), dtype=float)
    out = np.full(lags, np.nan)
    for k in range(1, min(lags, v.size - 1) + 1):
        a, b = v[k:], v[:-k]
        ok = np.isfinite(a) & np.isfinite(b)
        if ok.sum() < 3:
            continue
        a, b = a[ok] - a[ok].mean(), b[ok] - b[ok].mean()
        d = np.sqrt((a * a).sum() * (b * b).sum())
        if d > 0:
            out[k - 1] = (a * b).sum() / d
    return out


BARTLETT_LAGS = 24


def effective_n_bartlett(n: int, a: pd.Series, b: pd.Series, lags: int = BARTLETT_LAGS) -> float:
    """Bartlett (1935): n / (1 + 2 sum_k r_a(k) r_b(k)), over lags up to `lags`
    (and a quarter of the sample). Unlike the AR(1) form it sees the dependence
    twelve-month changes carry at lag twelve, where their overlap ends."""
    k = int(min(lags, max(n // 4, 1)))
    s = np.nansum(acf(a, k) * acf(b, k))
    return float(np.clip(n / (1.0 + 2.0 * s), 2.0, n)) if 1.0 + 2.0 * s > 0 else 2.0


def comove(x: pd.Series | None, y: pd.Series | None, changes: int | None = None,
           min_overlap: int = MIN_OVERLAP) -> dict | None:
    """Correlation of two monthly series, with the band it must clear to be told
    apart from two unrelated series of the same persistence.

    `changes` correlates `changes`-month differences instead of levels. The
    differences overlap month to month, which their own autocorrelation already
    carries into n_eff. None when the two share fewer than `min_overlap` months
    or either is constant over them.
    """
    a, b = monthly(x), monthly(y)
    if a.empty or b.empty:
        return None
    if changes:
        a, b = a - a.shift(changes), b - b.shift(changes)
    both = pd.concat({"a": a, "b": b}, axis=1, join="inner")
    paired = both.dropna()
    n = int(paired.shape[0])
    if n < min_overlap:
        return None
    if not (paired["a"].std(ddof=1) > 0 and paired["b"].std(ddof=1) > 0):
        return None
    rho = float(np.corrcoef(paired["a"], paired["b"])[0, 1])
    # Persistence over the shared span, on the regular index so a gap is a gap.
    # The smaller of the two estimates: the AR(1) form is the cautious one for
    # slow-moving levels, Bartlett's for overlapping changes (simulated in the
    # tests: together they keep unrelated series inside the band 95-98% of the
    # time; either alone falls to 87-89% in one of the cases).
    span = both.loc[paired.index[0]:paired.index[-1]]
    n_eff = min(effective_n(n, ar1(span["a"]), ar1(span["b"])),
                effective_n_bartlett(n, span["a"], span["b"]))
    band = float(min(2.0 / np.sqrt(n_eff), 1.0))
    return {"rho": rho, "n": n, "n_eff": n_eff, "band": band,
            "clear": bool(abs(rho) > band),
            "from": paired.index[0].date().isoformat(), "to": paired.index[-1].date().isoformat()}
