"""Relative value and timing: the views, the series behind them, and a run.

The arithmetic lives in backend/core/relative_value.py. This module decides what
each view compares and reads what it needs:

  * the latest ten-year forecast (return_forecast_run) is the anchor - each
    leg's expected compound return and strategic volatility. Three legs the
    forecast does not cover (TIPS, high yield, investment grade) get the same
    building block a bond gets there: the yield today, less expected defaults;
  * the four signals are rebuilt month by month from the database's own
    history, so the score's last three years sit on the page beside today's and
    every z-score at a month uses only what was known then;
  * a run is stored (relative_value_run) with the assumptions it used, and the
    page opens on the latest one.

Which inputs each view uses, and why, is in VIEWS and in _value / _carry below.
Where the database cannot supply what the method wants - credit spreads before
May 2023, forward earnings, euro-area real yields, activity and CPI releases -
the substitute is named in the run's caveats rather than hidden.

    python -m backend.pipeline.relative_value [--no-persist]
"""

from __future__ import annotations

import json
import uuid
from dataclasses import asdict, dataclass, fields, replace
from datetime import date
from typing import Callable

import numpy as np
import pandas as pd

from backend.core import relative_value as rv
from backend.core import returns as rt
from backend.pipeline import macro as macro_history
from backend.pipeline import return_forecast as rf
from backend.pipeline.dbsync import connect

HISTORY_MONTHS = 36

# Funds read for the views and the class table. FXE and FXY are the CurrencyShares
# trusts: a trust's total return is spot plus the foreign deposit rate, so a fund's
# return less its trust's is the currency-hedged excess return (seed.FX_SPOT).
FUNDS = ("SPY", "VGK", "EWJ", "EEM", "VNQ", "IEF", "TLT", "AGG", "BNDX", "EMB", "DBC", "GLD",
         "HYG", "LQD", "TIP", "FXE", "FXY")

# name -> (series, stored in percent)
LEVELS: dict[str, tuple[str, bool]] = {
    "dff": ("FRED:DFF", True), "ecb": ("ECB:DFR", True), "boj": ("BOJ:IR01_OCRT", True),
    "dfii10": ("FRED:DFII10", True), "t10yie": ("FRED:T10YIE", True),
    "dgs10": ("FRED:DGS10", True), "acm_tp": ("NYFED:ACM_TP10", True),
    "hy_oas": ("FRED:BAMLH0A0HYM2", True), "ig_oas": ("FRED:BAMLC0A0CM", True),
    "ccc_oas": ("FRED:BAMLH0A3HYC", True), "bbb_oas": ("FRED:BAMLC0A4CBBB", True),
    "hy_ey": ("FRED:BAMLH0A0HYM2EY", True), "ig_ey": ("FRED:BAMLC0A0CMEY", True),
    "nfci": ("FRED:NFCI@release", False), "vix": ("FRED:VIXCLS", False),
    # Read only for the macro history (backend/pipeline/macro.py), never scored.
    **macro_history.SERIES,
}

# Constant-maturity bond funds on the Treasury curve: where each sits.
BOND_MATURITY = {"IEF": 8.5, "TLT": 25.0, "AGG": 8.0}

# Legs the ten-year forecast does not cover.
EXTRA_LEGS = {"TIP": "US TIPS", "HYG": "US high yield", "LQD": "US investment grade"}

# The credit legs' yield: the effective yield of the ICE BofA index each fund
# stands for, and its OAS. The index yield carries the curve point of its own
# bonds; Treasury-at-a-maturity plus OAS needed that point typed in by hand
# (4 years for high yield, 8.5 for investment grade), and a flat 4.0/8.5 mixed
# a maturity with a duration. (fund, level key of the yield, of the OAS, name)
CREDIT_LEGS = (("HYG", "hy_ey", "hy_oas", "high yield"),
               ("LQD", "ig_ey", "ig_oas", "investment grade"))


@dataclass(frozen=True)
class View:
    id: str
    label: str
    long: str
    short: str | None            # None: against cash
    hedge_long: str | None = None
    hedge_rate: str | None = None    # the foreign short rate a hedged leg's carry is measured over
    s_growth: float = 0.0
    s_inflation: float = 0.0
    note: str = ""


# The macro signs follow the growth x inflation quadrants, read as momentum:
# equities and credit gain when growth accelerates, duration and gold when it
# slows, TIPS, commodities and gold when inflation rises. The regional equity pairs carry no sign: no regime favours
# Europe or Japan over the US reliably enough to state one.
VIEWS: tuple[View, ...] = (
    View("us_eq_vs_tips", "US equities vs TIPS", "SPY", "TIP", s_growth=1.0, s_inflation=-1.0,
         note="Equity risk premium: excess CAPE yield against real yields"),
    View("hy_vs_ig", "US high yield vs investment grade", "HYG", "LQD", s_growth=1.0,
         note="Credit quality: the high-yield spread against the investment-grade one"),
    View("eu_vs_us_eq", "European vs US equities, hedged", "VGK", "SPY",
         hedge_long="FXE", hedge_rate="ecb",
         note="Regional: CAPE earnings yields, euro hedged into dollars"),
    View("jp_vs_us_eq", "Japanese vs US equities, hedged", "EWJ", "SPY",
         hedge_long="FXY", hedge_rate="boj",
         note="Regional: CAPE earnings yields, yen hedged into dollars"),
    View("em_vs_us_eq", "EM vs US equities", "EEM", "SPY",
         note="Regional: dividend yields, unhedged (no EM short rates in the database)"),
    View("tips_vs_nominal", "TIPS vs nominal Treasuries", "TIP", "IEF", s_inflation=1.0,
         note="Inflation protection: the breakeven against realised inflation"),
    View("duration", "Treasuries 7-10y vs cash", "IEF", None, s_growth=-1.0, s_inflation=-1.0,
         note="Duration: the term premium and the carry of the curve"),
    View("commodities", "Commodities vs cash", "DBC", None, s_growth=1.0, s_inflation=1.0,
         note="No valuation or carry measure: no futures curve in the database"),
    View("gold", "Gold vs cash", "GLD", None, s_growth=-1.0, s_inflation=1.0,
         note="No valuation measure; carry is the cash rate gold forgoes"),
)
BY_ID = {v.id: v for v in VIEWS}


@dataclass(frozen=True)
class Assumptions:
    """Every judgement the scores make, with its default. Stored with each run."""
    w_value: float = 0.25
    w_carry: float = 0.25
    w_trend: float = 0.25
    w_macro: float = 0.25
    z_clip: float = 3.0
    min_history_months: int = 60
    # Growth or inflation momentum inside +-regime_band is "steady"; a quadrant
    # is named only when both clear it.
    regime_band: float = rv.REGIME_BAND
    # |S| below neutral: neutral; above strong: a full over- or underweight.
    neutral: float = 0.25
    strong: float = 0.75
    # The no-trade band: the score must move this much in a month to act.
    no_trade: float = 0.25
    # Tilt per unit of score on the long leg, its cap, and the TE budget.
    k: float = 0.02
    a_max: float = 0.05
    te_budget: float = 0.02
    # Credit. Moody's baseline US speculative-grade default rate for December
    # 2026 (August 2026 release). It counts issuers and includes loans, so it
    # overstates a high-yield bond index; hy_pd_low shows how much that matters.
    hy_pd: float = 0.037
    hy_pd_low: float = 0.020
    ig_pd: float = 0.001
    lgd: float = 0.60
    hy_spread_duration: float = 3.5
    ig_spread_duration: float = 7.0

    @classmethod
    def from_dict(cls, d: dict | None) -> "Assumptions":
        if not d:
            return cls()
        known = {f.name for f in fields(cls)}
        bad = sorted(set(d) - known)
        if bad:
            raise ValueError(f"unknown assumptions: {bad}")
        out = {}
        for f in fields(cls):
            if f.name in d:
                v = d[f.name]
                out[f.name] = int(v) if f.type in ("int", int) else float(v)
        a = replace(cls(), **out)
        if min(a.w_value, a.w_carry, a.w_trend, a.w_macro) < 0:
            raise ValueError("signal weights cannot be negative")
        if not 0 <= a.neutral <= a.strong:
            raise ValueError("need 0 <= neutral <= strong")
        if a.min_history_months < 24:
            raise ValueError("min_history_months below 24 gives a z-score with little meaning")
        if a.regime_band < 0:
            raise ValueError("regime_band cannot be negative")
        return a

    @classmethod
    def from_stored(cls, d: dict | None) -> "Assumptions":
        """A stored run's assumptions, read by today's code: a setting the code no
        longer has is dropped, one added since takes its default. from_dict refuses
        unknown names, which is right for a request and wrong for history."""
        known = {f.name for f in fields(cls)}
        return cls.from_dict({k: v for k, v in (d or {}).items() if k in known})

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def weights(self) -> dict[str, float]:
        return {"value": self.w_value, "carry": self.w_carry, "trend": self.w_trend,
                "macro": self.w_macro}


# ---------------------------------------------------------------------------
# inputs
# ---------------------------------------------------------------------------

@dataclass
class Inputs:
    ret: dict[str, pd.Series]          # fund -> daily log total return
    income: dict[str, pd.Series]       # fund -> trailing 12-month distribution yield, daily
    levels: dict[str, pd.Series]       # name -> daily level (decimals; NFCI and VIX as published)
    us_curve: pd.DataFrame             # month-end x tenor, decimals
    # Barclays 'Europe', 'Japan' and six EM markets, monthly. The US CAPE is
    # Shiller's, in `shiller`, on every row: one US number across the page.
    cape: dict[str, pd.Series]
    shiller: pd.DataFrame
    forecast: dict | None              # latest return_forecast_run, with run_id and created_at
    licences: list[dict]


def _level_history(cur, series_id: str, pct: bool) -> pd.Series:
    cur.execute("SELECT date, value FROM fact_input_level WHERE series_id = %s "
                "AND value IS NOT NULL ORDER BY date", (series_id,))
    rows = cur.fetchall()
    s = pd.Series([float(v) for _, v in rows], index=pd.to_datetime([d for d, _ in rows]),
                  dtype=float)
    return s / 100.0 if pct else s


def _curve_history(cur, curve_id: str) -> pd.DataFrame:
    cur.execute("""SELECT r.tenor_years, l.date, l.value
                   FROM ref_level_series r JOIN fact_input_level l ON l.series_id = r.series_id
                   WHERE r.curve_id = %s AND l.value IS NOT NULL""", (curve_id,))
    df = pd.DataFrame(cur.fetchall(), columns=["tenor", "date", "value"])
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    wide = df.pivot_table(index="date", columns="tenor", values="value", aggfunc="last")
    wide.columns = [float(c) for c in wide.columns]
    return (wide.sort_index() / 100.0).resample("ME").last()


def _latest_forecast(cur) -> dict | None:
    cur.execute("SELECT run_id, created_at, result FROM return_forecast_run "
                "ORDER BY created_at DESC LIMIT 1")
    row = cur.fetchone()
    if not row:
        return None
    result = row[2] if isinstance(row[2], dict) else json.loads(row[2])
    return {**result, "run_id": row[0], "created_at": row[1].isoformat()}


def load_inputs(cur) -> Inputs:
    ret, income = {}, {}
    for t in FUNDS:
        px = rf._prices(cur, t)
        if px.empty:
            continue
        ret[t] = px["ret"].dropna()
        income[t] = rt.income_yield(px["close"], px["adj"])
    levels = {k: _level_history(cur, sid, pct) for k, (sid, pct) in LEVELS.items()}
    # The six EM markets are read for the macro history's EM valuation only.
    # Barclays' own US CAPE is not read: the US is Shiller's S&P 500 CAPE on every
    # row, as in the ten-year forecasts (return_forecast.CAPE_SOURCE).
    cape = {c: rf._cape(cur, c, "barclays")
            for c in ("Europe", "Japan", *macro_history.EM_CAPE)}
    return Inputs(ret, income, levels, _curve_history(cur, rf.US_CURVE), cape, rf._shiller(cur),
                  _latest_forecast(cur), rf._licences(cur))


# ---------------------------------------------------------------------------
# signal inputs
# ---------------------------------------------------------------------------

def _m(s: pd.Series | None) -> pd.Series:
    return rv.month_end(s) if s is not None and not s.empty else pd.Series(dtype=float)


def _daily_cash(inp: Inputs, index: pd.DatetimeIndex, rate: str = "dff") -> pd.Series:
    """A daily log return of cash at an annual rate, on the given dates."""
    r = inp.levels[rate]
    r = r[~r.index.duplicated(keep="last")].sort_index()
    return np.log1p(r.reindex(r.index.union(index)).ffill().reindex(index)) / rv.TRADING_DAYS


def _monthly_rate(inp: Inputs, rate: str) -> pd.Series:
    """Month-end level of a rate. Policy rates are step functions, so a rate
    that last changed months ago is carried to every month-end since."""
    s = inp.levels[rate].dropna()
    if s.empty:
        return s
    idx = pd.date_range(s.index[0], max(s.index[-1], *(r.index[-1] for r in inp.ret.values())),
                        freq="D")
    return s.reindex(s.index.union(idx)).ffill().resample("ME").last()


def excess_daily(inp: Inputs, fund: str, hedge: str | None = None) -> pd.Series:
    """Daily log excess return of a fund over dollar cash; for a hedged leg, its
    return less the currency trust's, which is the hedged return over the
    foreign deposit rate."""
    r = inp.ret[fund]
    if hedge:
        h = inp.ret.get(hedge)
        if h is None:
            raise ValueError(f"no prices for the currency trust {hedge}")
        return (r - h).dropna()
    return (r - _daily_cash(inp, r.index)).dropna()


def _shiller_ecy(sh: pd.DataFrame) -> pd.Series:
    """Shiller's excess CAPE yield: 1/CAPE less the real long rate, the real
    rate being GS10 less trailing ten-year CPI inflation. One construction from
    1881 to today, so the z-score compares like with like."""
    cpi = sh["cpi"]
    infl10 = (cpi / cpi.shift(120)) ** 0.1 - 1.0
    return (1.0 / sh["cape"] - (sh["gs10"] / 100.0 - infl10)).dropna()


def _us_cape(inp: Inputs) -> pd.Series:
    """The US CAPE, monthly: Shiller's S&P 500 CAPE, the one series every row,
    the ten-year forecasts and the macro page quote. Barclays' US CAPE is a
    different construction - 39.4 against Shiller's 40.6 for September 2026 -
    and two US numbers on one page read as a contradiction."""
    sh = inp.shiller
    return sh["cape"].dropna() if "cape" in sh else pd.Series(dtype=float)


def _cpi_3m(sh: pd.DataFrame) -> pd.Series:
    """Annualised three-month CPI inflation (not seasonally adjusted, as TIPS accrue)."""
    cpi = sh["cpi"].dropna()
    return ((cpi / cpi.shift(3)) ** 4 - 1.0).dropna()


def _bond_carry(inp: Inputs, maturity: float) -> pd.Series:
    """Carry of a constant-maturity Treasury fund: yield at its maturity, plus
    roll-down, less cash. Month by month off the curve as it stood."""
    cash = _monthly_rate(inp, "dff")
    out = {}
    for d, row in inp.us_curve.iterrows():
        row = row.dropna()
        if row.size < 4 or d not in cash.index or not np.isfinite(cash.get(d, np.nan)):
            continue
        t, y = row.index.to_numpy(float), row.to_numpy(float)
        ym = rt.interpolate_yield(t, y, maturity)
        rd = rt.rolldown(t, y, maturity, rf.par_duration(ym, maturity))
        out[d] = ym + rd - cash[d]
    return pd.Series(out, dtype=float).sort_index()


def leg_carry(inp: Inputs, fund: str, hedge_rate: str | None = None) -> tuple[pd.Series | None, str]:
    """Monthly carry of one leg over cash - what it earns if prices do not move -
    and how it was measured."""
    cash = _monthly_rate(inp, hedge_rate or "dff")
    if fund in BOND_MATURITY:
        return _bond_carry(inp, BOND_MATURITY[fund]), \
            f"Treasury yield at {BOND_MATURITY[fund]:g}y + roll-down - cash"
    if fund == "TIP":
        c = (_m(inp.levels["dfii10"]) + _cpi_3m(inp.shiller).reindex(cash.index) - cash).dropna()
        return c, "10y TIPS real yield + 3-month CPI inflation - cash"
    if fund == "GLD":
        return (-cash).dropna(), "minus the cash rate gold forgoes"
    if fund == "DBC":
        return None, "no futures curve in the database, so no roll yield"
    over = "the foreign short rate (hedged)" if hedge_rate else "cash"
    return (_m(inp.income[fund]) - cash).dropna(), f"trailing 12-month distribution yield - {over}"


def _value(view: View, inp: Inputs) -> tuple[pd.Series | None, dict]:
    """The valuation spread behind a view, monthly, oriented so that higher
    means the long leg is cheaper."""
    if view.id == "us_eq_vs_tips":
        return _shiller_ecy(inp.shiller), {
            "label": "excess CAPE yield (Shiller)", "unit": "pct", "licence": "shiller",
            "how": "1/CAPE - (GS10 - trailing 10y CPI inflation), Shiller's monthly data from 1881"}
    if view.id in ("eu_vs_us_eq", "jp_vs_us_eq"):
        region = "Europe" if view.id == "eu_vs_us_eq" else "Japan"
        a, b = inp.cape[region], _us_cape(inp)
        x = (1.0 / a - 1.0 / b).dropna()
        return x, {"label": f"CAPE earnings yield, {region} - US", "unit": "pct",
                   "licence": "barclays",
                   "how": f"1/CAPE {region} (Barclays) - 1/CAPE US (Shiller, S&P 500), "
                          f"monthly from 1982"}
    if view.id == "em_vs_us_eq":
        x = (_m(inp.income["EEM"]) - _m(inp.income["SPY"])).dropna()
        return x, {"label": "distribution yield, EEM - SPY", "unit": "pct", "licence": None,
                   "how": "trailing 12-month distribution yields; no EM CAPE long enough for a norm"}
    if view.id == "hy_vs_ig":
        x = (_m(inp.income["HYG"]) - _m(inp.income["LQD"])).dropna()
        return x, {"label": "distribution yield, HYG - LQD", "unit": "pct", "licence": None,
                   "how": "fund distribution yields as a spread proxy: the ICE BofA OAS on FRED "
                          "starts only in May 2023"}
    if view.id == "tips_vs_nominal":
        return -_m(inp.levels["t10yie"]), {
            "label": "minus the 10y breakeven", "unit": "pct", "licence": None,
            "how": "a low breakeven makes inflation protection cheap"}
    if view.id == "duration":
        return _m(inp.levels["acm_tp"]), {
            "label": "ACM 10y term premium", "unit": "pct", "licence": None,
            "how": "Adrian-Crump-Moench: the yield in excess of expected short rates"}
    return None, {"label": None, "how": view.note}


# ---------------------------------------------------------------------------
# the plain numbers
# ---------------------------------------------------------------------------

def _item(leg: str, fund: str | None, label: str, value, as_of, unit: str, source: str,
          note: str | None = None) -> dict | None:
    if value is None or not np.isfinite(value):
        return None
    return {"leg": leg, "fund": fund, "label": label, "value": float(value), "unit": unit,
            "as_of": as_of, "source": source, "note": note}


def _curve_yield(inp: Inputs, maturity: float) -> tuple[float | None, str | None]:
    """The Treasury yield at a maturity, off the latest month-end curve."""
    curve = inp.us_curve.dropna(how="all")
    if curve.empty:
        return None, None
    row = curve.iloc[-1].dropna()
    if row.size < 4:
        return None, None
    return (float(rt.interpolate_yield(row.index.to_numpy(float), row.to_numpy(float), maturity)),
            curve.index[-1].date().isoformat())


def view_levels(view: View, inp: Inputs) -> list[dict]:
    """The numbers a reader would quote for each leg - a P/E, a yield - beside the
    z-scores built from them.

    The first item per leg is the one the scorecard shows; the rest are in the
    row's detail. Each says what it is and where it is from, because the sources
    differ in ways that matter: Shiller's earnings run months behind his prices,
    and a credit yield here is the effective yield of the ICE BofA index, not the
    fund's own yield (HYG and LQD track iBoxx indices and charge a fee). The US
    CAPE is Shiller's on every row (_us_cape), at its latest month, so SPY reads
    the same number wherever it is a leg.
    """
    out: list = []
    sh = inp.shiller
    cash, cash_on = _latest(inp.levels["dff"])
    cash_item = lambda: _item("short", None, "cash", cash, cash_on, "pct", "fed funds (FRED DFF)")

    def barclays_cape(leg, fund, country):
        v, on = _latest(inp.cape[country])
        return _item(leg, fund, "CAPE", v, on, "x", f"Barclays, {country}")

    def us_cape(leg):
        return _item(leg, "SPY", "CAPE", *_latest(_us_cape(inp)), "x", "Shiller, S&P 500")

    if view.id == "us_eq_vs_tips":
        out.append(us_cape("long"))
        p, e = sh["price"].dropna(), sh["earnings"].dropna()
        if not p.empty and not e.empty:
            out.append(_item("long", "SPY", "P/E", p.iloc[-1] / e.iloc[-1], p.index[-1].date().isoformat(),
                             "x", "Shiller, S&P 500",
                             f"trailing: price of {p.index[-1]:%b %Y} over 12-month earnings to "
                             f"{e.index[-1]:%b %Y}; no forward earnings in the database"))
        out.append(_item("short", "TIP", "real yield", *_latest(inp.levels["dfii10"]), "pct",
                         "10y TIPS (FRED DFII10)"))
    elif view.id in ("eu_vs_us_eq", "jp_vs_us_eq"):
        region = "Europe" if view.id == "eu_vs_us_eq" else "Japan"
        out += [barclays_cape("long", view.long, region), us_cape("short")]
    elif view.id == "em_vs_us_eq":
        for leg, fund in (("long", "EEM"), ("short", "SPY")):
            out.append(_item(leg, fund, "dist. yield", *_latest(inp.income[fund]), "pct",
                             "trailing 12-month distributions over price",
                             "no emerging-market P/E in the database" if fund == "EEM" else None))
        out.append(us_cape("short"))
    elif view.id == "hy_vs_ig":
        for (fund, ey_key, oas_key, name), leg in zip(CREDIT_LEGS, ("long", "short")):
            out.append(_item(leg, fund, "yield", *_latest(inp.levels[ey_key]), "pct",
                             f"ICE BofA US {name} effective yield (FRED)",
                             "the index's yield, Treasury and spread together; not the fund's"))
            out.append(_item(leg, fund, "OAS", *_latest(inp.levels[oas_key]), "bp",
                             f"ICE BofA {name} OAS (FRED)"))
    elif view.id == "tips_vs_nominal":
        out.append(_item("long", "TIP", "real yield", *_latest(inp.levels["dfii10"]), "pct",
                         "10y TIPS (FRED DFII10)"))
        out.append(_item("short", "IEF", "yield", *_curve_yield(inp, BOND_MATURITY["IEF"]), "pct",
                         f"Treasury curve at {BOND_MATURITY['IEF']:g}y"))
        out.append(_item("pair", None, "breakeven", *_latest(inp.levels["t10yie"]), "pct",
                         "10y breakeven (FRED T10YIE)"))
        out.append(_item("short", "IEF", "10y yield", *_latest(inp.levels["dgs10"]), "pct", "FRED DGS10"))
    elif view.id == "duration":
        out.append(_item("long", "IEF", "yield", *_curve_yield(inp, BOND_MATURITY["IEF"]), "pct",
                         f"Treasury curve at {BOND_MATURITY['IEF']:g}y"))
        out.append(cash_item())
        out.append(_item("pair", None, "term premium", *_latest(inp.levels["acm_tp"]), "pct",
                         "ACM 10y (New York Fed)"))
    elif view.id in ("commodities", "gold"):
        out.append(cash_item())
    return [x for x in out if x is not None]


SPREAD_LABEL = {"us_eq_vs_tips": "ECY", "hy_vs_ig": "dist. yield gap", "eu_vs_us_eq": "EY gap",
                "jp_vs_us_eq": "EY gap", "em_vs_us_eq": "yield gap", "tips_vs_nominal": "breakeven",
                "duration": "term premium"}


def view_spread(view: View, value: dict | None, levels: list[dict], inp: Inputs | None = None,
                min_months: int = 60) -> dict | None:
    """The spread the value z ranks, named and quoted the way a reader would.

    It is the value signal's raw input, so the scorecard reads level, spread, z
    in a line. With the inputs, it also carries how it is calculated
    (spread_formula): the definition, the same with this month's numbers in it,
    and where it parts from the Level column beside it. The breakeven is shown as
    quoted, positive; the value z is of its negative, since a high breakeven
    makes inflation protection dear.
    """
    if not value or value.get("raw") is None:
        return None
    raw = float(value["raw"])
    out = {"label": SPREAD_LABEL.get(view.id) or value.get("label") or "spread",
           "value": -raw if view.id == "tips_vs_nominal" else raw, "note": value.get("how")}
    f = spread_formula(view, inp, value, levels, min_months) if inp is not None else None
    if f:
        out.update(f)
        out["note"] = f["plain"] + (f". {f['why']['text']}" if f.get("why") else "")
    return out


# ---------------------------------------------------------------------------
# the spread, worked
# ---------------------------------------------------------------------------

def _month_obs(s: pd.Series | None, t: pd.Timestamp) -> tuple[float | None, str | None]:
    """The last observation of a series in t's calendar month, and its date: the
    number rv.month_end labelled t."""
    if s is None or s.empty:
        return None, None
    s = s.dropna()
    s = s[(s.index.year == t.year) & (s.index.month == t.month)]
    if s.empty:
        return None, None
    return float(s.iloc[-1]), s.index[-1].date().isoformat()


def _tp(x: float, sign: bool = False, d: int = 2) -> str:
    """A rate as LaTeX, in percent to d decimals."""
    return (f"{x * 100:+.{d}f}" if sign else f"{x * 100:.{d}f}") + r"\%"


def _pp(x: float, sign: bool = False, d: int = 2) -> str:
    """The same rate, plain."""
    return (f"{x * 100:+.{d}f}" if sign else f"{x * 100:.{d}f}") + "%"


def _closing(a: float, b: float, result: float) -> int:
    """Decimals for the operands of a - b so the printed subtraction lands on the
    printed result: two where it does, three where rounding each side to two
    would leave it a hundredth off (4.48% - 2.46% printed as +2.01%)."""
    shown = round(result * 100, 2)
    return 2 if abs(round(a * 100, 2) - round(b * 100, 2) - shown) < 1e-9 else 3


def _month(on: str | None) -> str:
    return pd.Timestamp(on).strftime("%B %Y") if on else "-"


def _term(tex: str, plain: str, what: str, value: float | None, unit: str, as_of: str | None,
          source: str) -> dict:
    """One symbol of a formula: what it stands for, its value and where it is from.
    unit is "x" a multiple, "pct" a decimal rate, "num" an index level; a value of
    None is a model quantity the page does not hold."""
    return {"tex": tex, "plain": plain, "what": what, "value": value, "unit": unit,
            "as_of": as_of, "source": source}


def _prose(*parts) -> dict:
    """Running text with mathematics in it, twice from one description: `tex`
    with $...$ spans for KaTeX (Math.Prose) and `text` for a title or a console.
    A part is a string of text or a (latex, plain) pair."""
    tex, text = [], []
    for p in parts:
        if isinstance(p, tuple):
            tex.append(f"${p[0]}$")
            text.append(p[1])
        else:
            tex.append(p)
            text.append(p)
    return {"tex": "".join(tex), "text": "".join(text)}


def spread_formula(view: View, inp: Inputs, value: dict, levels: list[dict],
                   min_months: int = 60) -> dict | None:
    """How a view's spread is calculated, with the numbers that went into it.

    `tex` is the definition, a display line each; `calc` is the same with this
    month's inputs put in, ending on the number the cell shows; `terms` says what
    each symbol is, its value, date and source; `why` reconciles the spread with
    the Level column beside it wherever the two do not simply subtract. The
    inputs come from the series the value signal ranks, in the month of its
    latest observation (`as_of`), so the arithmetic closes on the cell to
    rounding. None where an input is missing: the cell then keeps its note.
    """
    if not value.get("as_of"):
        return None
    t = pd.Timestamp(value["as_of"])
    raw = float(value["raw"])
    lv = {(x["leg"], x["label"]): x for x in levels}
    since = pd.Timestamp(value["from"]).year if value.get("from") else None

    if view.id == "us_eq_vs_tips":
        sh = inp.shiller
        if not {"cape", "gs10", "cpi"} <= set(sh.columns) or t not in sh.index:
            return None
        i = sh.index.get_loc(t)
        cape, y = float(sh["cape"].iloc[i]), float(sh["gs10"].iloc[i]) / 100.0
        c1, c0 = float(sh["cpi"].iloc[i]), float(sh["cpi"].shift(120).iloc[i])
        if not all(np.isfinite([cape, y, c1, c0])) or i < 120:
            return None
        on, on0 = sh.index[i].date().isoformat(), sh.index[i - 120].date().isoformat()
        pi = (c1 / c0) ** 0.1 - 1.0
        d = _closing(1 / cape, y - pi, raw)
        tips = lv.get(("short", "real yield"))
        why = None
        if tips:
            r = tips["value"]
            why = _prose(
                "Against the TIPS real yield in the Level column the gap would be ",
                (rf"\frac{{1}}{{{cape:.2f}}} - {_tp(r)} = {_tp(1 / cape - r, True)}",
                 f"1/{cape:.2f} - {_pp(r)} = {_pp(1 / cape - r, True)}"),
                f". The z ranks Shiller's real rate instead - the ten-year Treasury yield less "
                f"trailing ten-year CPI inflation - because it runs from {since}, so today is "
                f"compared with every month since; TIPS start in 2003. The yield is Shiller's "
                f"monthly average for {_month(on)}, not today's.")
        return {
            "as_of": on,
            "tex": [r"\mathrm{ECY} = \frac{1}{\mathrm{CAPE}} - \left(y_{10} - \pi_{10}\right)",
                    r"\pi_{10} = \left(\frac{\mathrm{CPI}_t}{\mathrm{CPI}_{t-120}}\right)^{1/10} - 1"],
            "calc": [rf"\pi_{{10}} = \left(\frac{{{c1:.2f}}}{{{c0:.2f}}}\right)^{{1/10}} - 1 = {_tp(pi, d=d)}",
                     rf"\mathrm{{ECY}} = \frac{{1}}{{{cape:.2f}}} - \left({_tp(y)} - {_tp(pi, d=d)}\right) "
                     rf"= {_tp(1 / cape, d=d)} - {_tp(y - pi, d=d)} = {_tp(raw, True)}"],
            "plain": f"ECY = 1/CAPE - (y10 - pi10) = 1/{cape:.2f} - ({_pp(y)} - {_pp(pi, d=d)}) "
                     f"= {_pp(raw, True)}",
            "terms": [
                _term(r"\mathrm{CAPE}", "CAPE", "S&P 500 price over ten-year average real earnings",
                      cape, "x", on, "Shiller"),
                _term("y_{10}", "y10", "ten-year Treasury yield, monthly average (GS10)", y, "pct",
                      on, "Shiller"),
                _term(r"\pi_{10}", "pi10", "trailing ten-year CPI inflation, a year", pi, "pct", on,
                      "Shiller"),
                _term(r"\mathrm{CPI}_t", "CPI_t", "consumer prices (CPI-U, not seasonally adjusted)",
                      c1, "num", on, "Shiller"),
                _term(r"\mathrm{CPI}_{t-120}", "CPI_t-120", "the same, 120 months earlier", c0, "num",
                      on0, "Shiller")],
            "why": why}

    if view.id in ("hy_vs_ig", "em_vs_us_eq"):
        fa, fb = ("HYG", "LQD") if view.id == "hy_vs_ig" else ("EEM", "SPY")
        a, on = _month_obs(inp.income.get(fa), t)
        b, on_b = _month_obs(inp.income.get(fb), t)
        if a is None or b is None:
            return None
        d = _closing(a, b, raw)
        out = {
            "as_of": on,
            "tex": [rf"\Delta DY = DY_{{\mathrm{{{fa}}}}} - DY_{{\mathrm{{{fb}}}}}",
                    r"DY = \frac{\text{distributions paid over the last 12 months}}{\text{price}}"],
            "calc": [rf"\Delta DY = {_tp(a, d=d)} - {_tp(b, d=d)} = {_tp(raw, True)}"],
            "plain": f"DY {fa} - DY {fb} = {_pp(a, d=d)} - {_pp(b, d=d)} = {_pp(raw, True)}",
            "terms": [_term(rf"DY_{{\mathrm{{{f}}}}}", f"DY {f}",
                            f"{f}'s distributions over the last twelve months over its price", x,
                            "pct", d, "fund distributions")
                      for f, x, d in ((fa, a, on), (fb, b, on_b))],
        }
        if view.id == "em_vs_us_eq":
            out["why"] = _prose(
                "The gap of the two distribution yields in the Level column. Distribution yields "
                "stand in for valuation on both legs: the database has no emerging-market P/E for "
                f"EEM. The z ranks the gap against every month since {since}.")
            return out
        hy, ig = lv.get(("long", "yield")), lv.get(("short", "yield"))
        ho, io = lv.get(("long", "OAS")), lv.get(("short", "OAS"))
        ey = _m(inp.levels["hy_ey"])
        if hy and ig:
            h, g = hy["value"], ig["value"]
            oas = (f"; the option-adjusted spreads alone differ by "
                   f"{round((ho['value'] - io['value']) * 1e4)} bp" if ho and io else "")
            further = "high yield" if h - a > g - b else "investment grade"
            moves = "shrinks" if raw < h - g else "widens"
            out["why"] = _prose(
                "The Level column shows the effective yields of the ICE BofA indices, ",
                (f"{_tp(h)} - {_tp(g)} = {_tp(h - g, True)}", f"{_pp(h)} - {_pp(g)} = {_pp(h - g, True)}"),
                f"{oas}. They are what the index bonds yield at today's prices, and they set the 10y "
                f"excess column. A distribution yield is the coupons the fund paid over the last "
                f"twelve months, after its fee, over today's price: it trails moves in yields and "
                f"leaves out the pull to par of bonds priced below it, which the effective yield "
                f"counts. Both legs sit below their index yields - HYG {_pp(a)} against {_pp(h)}, "
                f"LQD {_pp(b)} against {_pp(g)} - and as {further} falls further short, the gap "
                f"{moves} from {_pp(h - g)} to {_pp(raw)}. The z ranks the "
                f"distribution yields because FRED's effective yields begin in "
                f"{ey.index[0]:%B %Y}, {ey.size} months against the {min_months} the z needs; the "
                f"distribution yields go back to {_month(value.get('from'))}."
                if not ey.empty else ".")
        return out

    if view.id in ("eu_vs_us_eq", "jp_vs_us_eq"):
        region = "Europe" if view.id == "eu_vs_us_eq" else "Japan"
        a, on = _month_obs(inp.cape.get(region), t)
        b, _ = _month_obs(_us_cape(inp), t)
        if a is None or b is None:
            return None
        d = _closing(1 / a, 1 / b, raw)
        parts = [f"Both CAPEs at {_month(on)}, the last month Barclays has for {region}"]
        us_now = lv.get(("short", "CAPE"))
        if us_now and us_now.get("as_of") != on:
            parts.append(f"; the US CAPE in the Level column is the latest, {us_now['value']:.2f} "
                         f"for {_month(us_now['as_of'])}")
        parts.append(". The US side is Shiller's S&P 500 CAPE, as on the US equities vs TIPS row "
                     "and in the ten-year forecasts.")
        if value.get("z") is None:
            parts.append(f" Barclays' file ends more than two months before prices, so the value "
                         f"signal is left out of this month's score.")
        return {
            "as_of": on,
            "tex": [rf"\text{{EY gap}} = \frac{{1}}{{\mathrm{{CAPE}}_{{\text{{{region}}}}}}} "
                    r"- \frac{1}{\mathrm{CAPE}_{\text{US}}}"],
            "calc": [rf"\text{{EY gap}} = \frac{{1}}{{{a:.2f}}} - \frac{{1}}{{{b:.2f}}} "
                     rf"= {_tp(1 / a, d=d)} - {_tp(1 / b, d=d)} = {_tp(raw, True)}"],
            "plain": f"EY gap = 1/CAPE {region} - 1/CAPE US = 1/{a:.2f} - 1/{b:.2f} = {_pp(raw, True)}",
            "terms": [
                _term(rf"\mathrm{{CAPE}}_{{\text{{{region}}}}}", f"CAPE {region}",
                      f"{region}: price over ten-year average real earnings", a, "x", on,
                      f"Barclays, {region}"),
                _term(r"\mathrm{CAPE}_{\text{US}}", "CAPE US",
                      "S&P 500: price over ten-year average real earnings", b, "x", on, "Shiller")],
            "why": _prose(*parts)}

    if view.id == "tips_vs_nominal":
        be, on = _month_obs(inp.levels["t10yie"], t)
        pair = pd.concat({"y": inp.levels["dgs10"], "r": inp.levels["dfii10"]}, axis=1).dropna()
        if be is None or pair.empty:
            return None
        pair = pair[pair.index <= pd.Timestamp(on)]
        if pair.empty:
            return None
        y, r = float(pair["y"].iloc[-1]), float(pair["r"].iloc[-1])
        on_pair = pair.index[-1].date().isoformat()
        if on_pair == on:
            calc = [rf"\pi^{{\mathrm{{BE}}}}_{{10}} = {_tp(y)} - {_tp(r)} = {_tp(be)}"]
            lag = ""
        else:
            calc = [rf"\pi^{{\mathrm{{BE}}}}_{{10}} = {_tp(be)} \quad \text{{(T10YIE, {on})}}",
                    rf"y_{{10}} - r_{{10}} = {_tp(y)} - {_tp(r)} = {_tp(y - r)} \quad \text{{({on_pair})}}"]
            lag = (f"; its {on} print is newer than the last pair of yields stored, from "
                   f"{on_pair}")
        ief = lv.get(("short", "yield"))
        z = value.get("z")
        return {
            "as_of": on,
            "tex": [r"\pi^{\mathrm{BE}}_{10} = y_{10} - r_{10}",
                    r"z_{\text{value}} = z\!\left(-\pi^{\mathrm{BE}}_{10}\right)"],
            "calc": calc,
            "plain": f"breakeven = y10 - r10 = {_pp(be)}",
            "terms": [
                _term(r"\pi^{\mathrm{BE}}_{10}", "BE10", "ten-year breakeven inflation (T10YIE)", be,
                      "pct", on, "FRED"),
                _term("y_{10}", "y10", "ten-year Treasury yield (DGS10)", y, "pct", on_pair, "FRED"),
                _term("r_{10}", "r10", "ten-year TIPS real yield (DFII10)", r, "pct", on_pair, "FRED")],
            "why": _prose(
                f"FRED publishes the breakeven as the ten-year Treasury yield less the ten-year TIPS "
                f"yield{lag}.",
                (f" The IEF yield in the Level column is the curve at {BOND_MATURITY['IEF']:g} years, "
                 f"{_pp(ief['value'])}, not the ten-year {_pp(y)}." if ief else ""),
                " The value z is of minus the breakeven: a high breakeven makes TIPS dear against "
                "nominals" + (f", so {_pp(be)} gives a value z of {z:+.2f}." if z is not None else "."))}

    if view.id == "duration":
        tp, on = _month_obs(inp.levels["acm_tp"], t)
        if tp is None:
            return None
        y, c = lv.get(("long", "yield")), lv.get(("short", "cash"))
        carry = ([" The Level column's yield over cash, ",
                  (f"{_tp(y['value'])} - {_tp(c['value'])} = {_tp(y['value'] - c['value'], True)}",
                   f"{_pp(y['value'])} - {_pp(c['value'])} = {_pp(y['value'] - c['value'], True)}"),
                  ", is the curve's carry before roll-down: the carry signal's input with the "
                  "roll-down added, not this one."] if y and c else [])
        return {
            "as_of": on,
            "tex": [r"TP_{10} = y_{10} - \bar{r}^{\,e}_{10}"],
            "calc": [rf"TP_{{10}} = {_tp(tp, True)} \quad \text{{(ACM, {on})}}"],
            "plain": f"TP10 = y10 - expected average short rate = {_pp(tp, True)}",
            "terms": [
                _term("TP_{10}", "TP10", "ten-year term premium", tp, "pct", on,
                      "New York Fed (ACM)"),
                _term("y_{10}", "y10", "ten-year zero-coupon yield, as the model fits it", None,
                      "pct", None, "ACM model"),
                _term(r"\bar{r}^{\,e}_{10}", "r_e", "average short rate expected over the next ten "
                      "years", None, "pct", None, "ACM model")],
            "why": _prose(
                "A model estimate the New York Fed publishes (Adrian, Crump and Moench): an affine "
                "term-structure model fitted to the whole Treasury curve splits the ten-year yield "
                "into the short rates expected over ten years and the premium for holding duration. "
                "It cannot be rebuilt from two quotes.", *carry)}

    return None


# ---------------------------------------------------------------------------
# one view
# ---------------------------------------------------------------------------

def _detail(series: pd.Series | None, a: Assumptions) -> dict | None:
    if series is None:
        return None
    return rv.describe_last(series, a.min_history_months, a.z_clip)


def build_view(view: View, inp: Inputs, a: Assumptions, macro_z: dict[str, pd.Series],
               month: pd.Timestamp, keep: dict | None = None) -> dict:
    """Signals, score, history and the pair's volatility for one view.

    With `keep`, the view's value and carry inputs and their z's are also left in
    keep[view.id] as series, for the macro history (backend/pipeline/macro.py),
    which correlates exactly what was scored rather than rebuilding it."""
    long_x = excess_daily(inp, view.long, view.hedge_long)
    short_x = excess_daily(inp, view.short) if view.short else None
    pair, w = rv.vol_neutral_pair(long_x, short_x)
    # Unclipped, so the trend's histogram shows where a +4 really sits; the score
    # takes the clipped z like every other signal.
    tr = rv.trend(pair, clip=None)
    tr_z = tr["z"].clip(-a.z_clip, a.z_clip)
    w_m = w.resample("ME").last()
    pair_vol = float(pair.resample("ME").sum().std(ddof=1) * np.sqrt(12)) if pair.size > 60 else None

    value_x, value_meta = _value(view, inp)
    value_z = rv.expanding_z(value_x, a.min_history_months, a.z_clip) if value_x is not None else None

    carry_x, carry_how = None, None
    if view.id not in ("em_vs_us_eq",):       # EEM's carry is its yield spread: already the value signal
        c_long, how_long = leg_carry(inp, view.long, view.hedge_rate)
        if c_long is not None:
            if view.short:
                c_short, how_short = leg_carry(inp, view.short)
                if c_short is not None:
                    carry_x = (c_long - w_m.reindex(c_long.index) * c_short).dropna()
                    carry_how = f"long: {how_long}; short, at the volatility weight: {how_short}"
            else:
                carry_x, carry_how = c_long, how_long
    carry_z = rv.expanding_z(carry_x, a.min_history_months, a.z_clip) if carry_x is not None else None
    if keep is not None:
        upto = lambda s: s[s.index <= month]
        keep[view.id] = {
            "value": None if value_x is None else {
                "label": value_meta.get("label"), "how": value_meta.get("how"),
                "unit": value_meta.get("unit", "pct"), "licence": value_meta.get("licence"),
                "raw": upto(value_x), "z": upto(value_z)},
            "carry": None if carry_x is None else {
                "label": "carry over cash" if not view.short else "carry, long less short",
                "how": carry_how, "unit": "pct", "licence": None,
                "raw": upto(carry_x), "z": upto(carry_z)},
        }

    macro = rv.macro_signal(macro_z["growth"], macro_z["inflation"], view.s_growth, view.s_inflation,
                            a.z_clip)

    cols = {"value": value_z, "carry": carry_z, "trend": tr_z, "macro": macro}
    frame = pd.concat({k: v for k, v in cols.items() if v is not None}, axis=1)
    frame = frame[frame.index <= month].ffill(limit=2)
    for k in rv.SIGNALS:
        if k not in frame:
            frame[k] = np.nan
    score_hist = rv.composite_frame(frame[list(rv.SIGNALS)], a.weights)

    last = frame.iloc[-1] if not frame.empty else pd.Series(dtype=float)
    now = {k: (float(last[k]) if k in last and np.isfinite(last[k]) else None) for k in rv.SIGNALS}
    score, used = rv.composite(now, a.weights)
    prev = score_hist.iloc[-2] if score_hist.size >= 2 else None
    prev = float(prev) if prev is not None and np.isfinite(prev) else None
    band = rv.band_decision(score, prev, a.no_trade)

    tr_in = tr[tr.index <= month]
    tr_last = tr_in.iloc[-1] if not tr_in.empty else None
    hist = score_hist.dropna().iloc[-HISTORY_MONTHS:]

    def _sig(z, x, meta_how, meta=None):
        d = _detail(x, a)
        if d is None and z is None:
            return None
        out = {"z": z, "how": meta_how}
        if d:
            out.update({"raw": d["value"], "mean": d["mean"], "pct": d["pct"], "n": d["n"],
                        "from": d["from"], "as_of": d["as_of"]})
            # The same series describe_last ranked, so the histogram's dot and the
            # percentile printed beside it agree.
            out["dist"] = rv.distribution(x, d["value"])
        if meta:
            out.update({k: v for k, v in meta.items() if k != "how"})
        return out

    # Trend and macro have no raw level to rank; their own z's history is the
    # reference instead, which says whether today's reading is an unusual one.
    trend_dist = rv.distribution(tr_in["z"])
    macro_dist = rv.distribution(macro[macro.index <= month]) if macro is not None else None
    signals = {
        "value": _sig(now["value"], value_x, value_meta.get("how"), value_meta) if value_x is not None else None,
        "carry": _sig(now["carry"], carry_x, carry_how, {"unit": "pct"}) if carry_x is not None else None,
        "trend": None if tr_last is None else {
            "z": now["trend"], "ret": tr_last["ret"], "vol": tr_last["vol"],
            "above_sma": None if pd.isna(tr_last["above_sma"]) else bool(tr_last["above_sma"]),
            "how": "12-1 month return of the volatility-neutral pair over its volatility",
            "as_of": pair.index[-1].date().isoformat(),
            "pct": trend_dist["pct"] if trend_dist else None, "dist": trend_dist, "unit": "z"},
        "macro": None if macro is None else {
            "z": now["macro"], "s_growth": view.s_growth, "s_inflation": view.s_inflation,
            "how": "growth and inflation momentum, signed by the pair's regime exposure",
            "pct": macro_dist["pct"] if macro_dist else None, "dist": macro_dist, "unit": "z"},
    }

    def _at(d, k):
        x = frame.at[d, k] if d in frame.index else np.nan
        return float(x) if np.isfinite(x) else None
    return {
        "id": view.id, "label": view.label, "long": view.long, "short": view.short,
        "hedge": view.hedge_long, "note": view.note,
        "signals": signals, "score": score, "weights_used": used,
        "stance": rv.stance(score, a.neutral, a.strong),
        "previous": prev, "change": band["change"], "act": band["act"],
        "weight_short": float(w.dropna().iloc[-1]) if view.short and w.notna().any() else 0.0,
        "pair_vol": pair_vol,
        # Each month's score with the four z's it averaged, so the page can say
        # which signal moved it.
        "history": [{"month": d.date().isoformat(), "score": float(v),
                     **{k: _at(d, k) for k in rv.SIGNALS}} for d, v in hist.items()],
        "pair_from": pair.index[0].date().isoformat() if pair.size else None,
    }


# ---------------------------------------------------------------------------
# anchor, classes, credit
# ---------------------------------------------------------------------------

def _fund_vol(inp: Inputs, fund: str) -> float | None:
    r = inp.ret.get(fund)
    if r is None or r.size < 500:
        return None
    return float(r.resample("ME").sum().std(ddof=1) * np.sqrt(12))


def _latest(s: pd.Series) -> tuple[float | None, str | None]:
    s = s.dropna()
    return (float(s.iloc[-1]), s.index[-1].date().isoformat()) if not s.empty else (None, None)


def leg_expectations(inp: Inputs, a: Assumptions) -> dict[str, dict]:
    """Ten-year expected compound return and volatility per fund.

    From the latest forecast run where it covers the fund; for TIPS, high yield
    and investment grade, the bond building block with the yield unchanged:
    real yield + the forecast's inflation, and the ICE BofA index's effective
    yield - PD x LGD. A credit leg whose effective yield is not in the database
    gets no expectation, and the run's caveats say so."""
    out: dict[str, dict] = {}
    f = inp.forecast
    if f:
        etf_of = {c["key"]: c["etf"] for c in f["classes"]}
        for b in f["blocks"]:
            out[etf_of[b["key"]]] = {"key": b["key"], "expected": b["total"], "vol": b["vol"],
                                     "source": f"ten-year forecast run {f['run_id']}"}
    infl = (f or {}).get("meta", {}).get("inflation", {}).get("value")
    tips, _ = _latest(inp.levels["dfii10"])
    if tips is not None and infl is not None:
        out["TIP"] = {"key": "tips", "expected": tips + infl, "vol": _fund_vol(inp, "TIP"),
                      "source": "10y TIPS real yield + the forecast's inflation"}
    pd_of = {"HYG": a.hy_pd, "LQD": a.ig_pd}
    for fund, ey_key, _, name in CREDIT_LEGS:
        ey, _ = _latest(inp.levels[ey_key])
        if ey is not None:
            out[fund] = {"key": fund.lower(), "expected": ey - pd_of[fund] * a.lgd,
                         "vol": _fund_vol(inp, fund),
                         "source": f"ICE BofA US {name} effective yield - PD x LGD"}
    return out


def anchor(view: dict, legs: dict[str, dict], cash: float | None) -> dict | None:
    """The ten-year building blocks' verdict on a pair: expected excess return of
    the long leg less the short leg at its volatility weight, and per unit of the
    pair's volatility."""
    if cash is None or view["long"] not in legs:
        return None
    lo = legs[view["long"]]["expected"] - cash
    if view["short"]:
        if view["short"] not in legs:
            return None
        sh = legs[view["short"]]["expected"] - cash
    else:
        sh = 0.0
    pair = lo - view["weight_short"] * sh
    vol = view["pair_vol"]
    return {"long_excess": lo, "short_excess": sh if view["short"] else None, "pair_excess": pair,
            "per_risk": pair / vol if vol else None}


def class_rows(inp: Inputs, legs: dict[str, dict], cash: float | None, a: Assumptions) -> list[dict]:
    """Every class the forecast covers, plus the three extra legs: its ten-year
    expected excess return per unit of risk beside its own trend."""
    labels = {c.etf: c.label for c in rf.RISKY} | EXTRA_LEGS
    rows = []
    for fund, leg in legs.items():
        if fund not in inp.ret:
            continue
        tr = rv.trend(excess_daily(inp, fund), clip=a.z_clip)
        t = tr.iloc[-1] if not tr.empty else None
        excess = leg["expected"] - cash if cash is not None else None
        vol = leg["vol"]
        rows.append({
            "fund": fund, "key": leg["key"], "label": labels.get(fund, fund),
            "expected": leg["expected"], "excess": excess, "vol": vol,
            "per_risk": excess / vol if excess is not None and vol else None,
            "trend_z": None if t is None or pd.isna(t["z"]) else float(t["z"]),
            "ret_12_1": None if t is None or pd.isna(t["ret"]) else float(t["ret"]),
            "above_sma": None if t is None or pd.isna(t["above_sma"]) else bool(t["above_sma"]),
            "source": leg["source"]})
    rows.sort(key=lambda r: -(r["per_risk"] if r["per_risk"] is not None else -9e9))
    for i, r in enumerate(rows):
        r["rank"] = i + 1
    return rows


def credit_detail(inp: Inputs, a: Assumptions) -> dict | None:
    hy, hy_on = _latest(inp.levels["hy_oas"])
    ig, ig_on = _latest(inp.levels["ig_oas"])
    if hy is None or ig is None:
        return None
    hy_m = _m(inp.levels["hy_oas"])
    change_3m = float(hy_m.iloc[-1] / hy_m.iloc[-4] - 1.0) if hy_m.size >= 4 else None
    ccc, _ = _latest(inp.levels["ccc_oas"])
    bbb, _ = _latest(inp.levels["bbb_oas"])
    return {
        "as_of": hy_on, "hy_oas": hy, "ig_oas": ig, "ccc_oas": ccc, "bbb_oas": bbb,
        "hy_oas_change_3m": change_3m,
        "oas_from": inp.levels["hy_oas"].dropna().index[0].date().isoformat(),
        "hy": rv.credit_breakeven(hy, a.hy_pd, a.lgd, a.hy_spread_duration),
        "hy_low_pd": rv.credit_breakeven(hy, a.hy_pd_low, a.lgd, a.hy_spread_duration),
        "ig": rv.credit_breakeven(ig, a.ig_pd, a.lgd, a.ig_spread_duration),
    }


def macro_state(inp: Inputs, a: Assumptions) -> tuple[dict, dict[str, pd.Series]]:
    """Growth and inflation momentum from the market proxies the database holds.

    Growth: minus the three-month change in the Chicago Fed NFCI - financial
    conditions easing is what growth looks like in a market series, and the NFCI
    is stored as first releases on their publication dates. Inflation: the
    three-month change in the 10-year breakeven. Neither is an activity or price
    release; both are z-scored against their own history."""
    nfci = _m(inp.levels["nfci"])
    g_raw = -(nfci - nfci.shift(3))
    be = _m(inp.levels["t10yie"])
    i_raw = be - be.shift(3)
    zg = rv.expanding_z(g_raw, a.min_history_months, a.z_clip)
    zi = rv.expanding_z(i_raw, a.min_history_months, a.z_clip)
    vix = _m(inp.levels["vix"])
    g_now, g_on = _latest(zg)
    i_now, i_on = _latest(zi)
    vix_d = rv.describe_last(vix, a.min_history_months, a.z_clip)
    state = {
        "growth": {"z": g_now, "raw": _latest(g_raw)[0], "as_of": g_on,
                   "how": "minus the 3-month change in the Chicago Fed NFCI (first releases)"},
        "inflation": {"z": i_now, "raw": _latest(i_raw)[0], "as_of": i_on,
                      "how": "3-month change in the 10y breakeven (T10YIE)"},
        "regime": rv.regime(g_now, i_now, a.regime_band),
        "vix": None if vix_d is None else {"level": vix_d["value"], "z": vix_d["z"],
                                           "pct": vix_d["pct"], "as_of": vix_d["as_of"]},
    }
    return state, {"growth": zg, "inflation": zi}


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------

def caveats(inp: Inputs, result: dict, today: date) -> list[str]:
    out = []
    data_as_of = date.fromisoformat(result["data_as_of"])
    if (today - data_as_of).days > 7:
        out.append(f"The price data run to {result['data_as_of']}, {(today - data_as_of).days} days "
                   f"before this run; refresh the inputs on the Operations page.")
    f = result.get("forecast_run")
    if not f:
        out.append("No ten-year forecast has been run, so the views have no building-block anchor.")
    elif (today - date.fromisoformat(f["as_of"])).days > 31:
        out.append(f"The ten-year anchor is forecast run {f['run_id']} of {f['as_of']}; re-run it on "
                   f"the Ten-Year Forecasts page.")
    credit = result.get("credit")
    if credit:
        out.append(f"Credit spreads (ICE BofA OAS on FRED) start on {credit['oas_from']}, too short "
                   f"for a norm: the high-yield value signal uses the HYG and LQD distribution "
                   f"yields instead.")
    missing = [fund for fund, ey_key, _, _ in CREDIT_LEGS if inp.levels[ey_key].dropna().empty]
    if missing:
        out.append(f"No ICE BofA effective yield is stored for {' and '.join(missing)}, so "
                   f"{'it has' if len(missing) == 1 else 'they have'} no ten-year anchor; the "
                   f"next refresh fetches the series.")
    out += [
        "No forward earnings in the database: US valuation is Shiller's excess CAPE yield, not a "
        "forward P/E.",
        "Euro-area and Japanese real yields are not observable here, so the regional views compare "
        "CAPE earnings yields rather than equity risk premia.",
        "Macro is read from market proxies (NFCI, the breakeven); no activity or CPI releases are in "
        "the database, and the views' regime signs are set by hand, not estimated.",
        "Tilts treat the views as independent; views sharing a leg (three against US equities) are "
        "correlated, so the true tracking error is higher.",
        "The signals' out-of-sample record is not measured yet: the scores are a structured reading "
        "of the data, not a tested strategy.",
    ]
    return out


def _clean(x):
    """rf._num, plus numpy booleans, which json cannot write."""
    if isinstance(x, (bool, np.bool_)):
        return bool(x)
    if isinstance(x, dict):
        return {k: _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    return rf._num(x)


def run(assumptions: Assumptions | dict | None = None,
        progress: Callable[[str], None] | None = None, persist: bool = True) -> dict:
    a = assumptions if isinstance(assumptions, Assumptions) else Assumptions.from_dict(assumptions)
    say = progress or (lambda m: None)

    say("Reading prices, yields, spreads and valuations")
    with connect() as conn, conn.cursor() as cur:
        inp = load_inputs(cur)
    needed = ({v.long for v in VIEWS} | {v.short for v in VIEWS if v.short}
              | {v.hedge_long for v in VIEWS if v.hedge_long})
    missing = sorted(needed - set(inp.ret))
    if missing:
        raise ValueError(f"no prices for {missing}")

    data_last = inp.ret["SPY"].index[-1]
    month = data_last + pd.offsets.MonthEnd(0)
    say("Macro regime")
    macro, macro_z = macro_state(inp, a)

    say("Scoring the views")
    kept: dict[str, dict] = {}
    views = [build_view(v, inp, a, macro_z, month, kept) for v in VIEWS]

    legs = leg_expectations(inp, a)
    cash = inp.forecast["cash"]["total"] if inp.forecast else None
    for v in views:
        v["anchor"] = anchor(v, legs, cash)

    sized = rv.tilts({v["id"]: v["score"] for v in views}, {v["id"]: v["pair_vol"] for v in views},
                     a.k, a.a_max, a.te_budget)
    for v in views:
        v["tilt"] = sized["tilts"][v["id"]]["a"]
        v["te"] = sized["tilts"][v["id"]]["te"]

    say("Classes and credit")
    today = date.today()
    us_detail = {}
    ecy = _shiller_ecy(inp.shiller)
    cape_now, cape_on = _latest(inp.shiller["cape"])
    tips_now, tips_on = _latest(inp.levels["dfii10"])
    if cape_now and tips_now is not None:
        us_detail = {"cape": cape_now, "cape_as_of": cape_on, "tips_real": tips_now,
                     "tips_as_of": tips_on, "ecy_tips": 1.0 / cape_now - tips_now,
                     "ecy_shiller": _latest(ecy)[0]}
    be_now, be_on = _latest(inp.levels["t10yie"])
    cpi3, cpi_on = _latest(_cpi_3m(inp.shiller))
    for v in views:
        v["levels"] = view_levels(BY_ID[v["id"]], inp)
        v["spread"] = view_spread(BY_ID[v["id"]], v["signals"].get("value"), v["levels"], inp,
                                  a.min_history_months)
        if v["id"] == "us_eq_vs_tips":
            v["detail"] = us_detail
        elif v["id"] == "tips_vs_nominal":
            v["detail"] = {"breakeven": be_now, "breakeven_as_of": be_on, "cpi_3m": cpi3,
                           "cpi_as_of": cpi_on, "tips_real": tips_now}
        elif v["id"] == "duration":
            v["detail"] = {"term_premium": _latest(inp.levels["acm_tp"])[0],
                           "dgs10": _latest(inp.levels["dgs10"])[0], "cash": _latest(inp.levels["dff"])[0]}

    f = inp.forecast
    used_sources = {"shiller", "barclays"}
    result = {
        "as_of": today.isoformat(),
        "data_as_of": data_last.date().isoformat(),
        "forecast_run": None if not f else {"run_id": f["run_id"], "as_of": f["as_of"],
                                            "created_at": f["created_at"], "cash": cash},
        "assumptions": a.as_dict(),
        "macro": macro,
        "views": views,
        "sizing": {k: sized[k] for k in ("te_total", "te_unscaled", "scale", "te_budget")},
        "classes": class_rows(inp, legs, cash, a),
        "credit": credit_detail(inp, a),
        "licences": [l for l in inp.licences if l["source"] in used_sources],
    }
    result["caveats"] = caveats(inp, result, today)

    # The Macro page's history: the economy beside each view's value and carry,
    # from this run's inputs and month. Large next to the rest of the run, so the
    # API leaves it out of everything but GET /macro.
    say("Macro history")
    result["macro_history"] = macro_history.history(
        macro_history.variables(inp.levels, inp.shiller, inp.ret, macro_z, inp.income, inp.cape),
        [macro_history.ViewSeries(v.id, v.label, v.long, v.short, **kept.get(v.id, {})) for v in VIEWS],
        month)
    used = {v["licence"] for v in result["macro_history"]["variables"] if v["licence"]}
    if used:
        result["macro_history"]["licences"] = [l for l in inp.licences if l["source"] in used]
    result = _clean(result)
    if persist:
        run_id = uuid.uuid4().hex[:12]
        with connect() as conn, conn.cursor() as cur:
            cur.execute("INSERT INTO relative_value_run (run_id, as_of, data_as_of, forecast_run_id, "
                        "assumptions, result) VALUES (%s, %s, %s, %s, %s, %s)",
                        (run_id, today, data_last.date(), f["run_id"] if f else None,
                         json.dumps(a.as_dict()), json.dumps(result)))
        result["run_id"] = run_id
    return result


def latest_assumptions() -> Assumptions | None:
    """The assumptions of the most recent stored run, or None before the first."""
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SELECT assumptions FROM relative_value_run ORDER BY created_at DESC LIMIT 1")
        row = cur.fetchone()
    if not row:
        return None
    stored = row[0] if isinstance(row[0], dict) else json.loads(row[0])
    return Assumptions.from_stored(stored)


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Relative value and timing scores")
    ap.add_argument("--no-persist", action="store_true")
    # The launcher re-scores when this code changes; with this flag the new run
    # keeps whatever weights and thresholds the reader last ran with.
    ap.add_argument("--keep-assumptions", action="store_true",
                    help="score with the latest stored run's assumptions (defaults where it has none)")
    args = ap.parse_args()
    a = latest_assumptions() if args.keep_assumptions else None
    r = run(a, progress=print, persist=not args.no_persist)
    m = r["macro"]
    print(f"\nData to {r['data_as_of']}; {(m['regime'] or {}).get('label', 'no regime')} "
          f"(growth z {m['growth']['z']}, inflation z {m['inflation']['z']})")
    print(f"{'view':34s} {'value':>6s} {'carry':>6s} {'trend':>6s} {'macro':>6s} {'score':>6s}  stance")
    for v in r["views"]:
        s = {k: (v["signals"][k] or {}).get("z") for k in rv.SIGNALS}
        fmt = lambda x: f"{x:+6.2f}" if x is not None else "     -"
        print(f"{v['label']:34s} {fmt(s['value'])} {fmt(s['carry'])} {fmt(s['trend'])} "
              f"{fmt(s['macro'])} {fmt(v['score'])}  {v['stance']}"
              + ("" if v["act"] else "  (hold: inside the band)"))
    if r.get("run_id"):
        print(f"\nstored as run {r['run_id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
