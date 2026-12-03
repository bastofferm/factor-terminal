"""Return Forecasts > Macro: the macro variables, and the history a
relative-value run stores beside its scores.

Five themes, each a handful of monthly series the database holds:

  inflation    CPI and core CPI year on year, the 10y breakeven, and the
               scorecard's own inflation momentum
  growth       the Chicago Fed activity index, industrial production and
               payrolls year on year, unemployment, and the scorecard's growth
               proxy
  conditions   the NFCI, the St. Louis Fed stress index, the VIX, the high-yield
               spread
  rates        fed funds, the 2y and 10y Treasury, the 10y real yield, the curve
               and the ACM term premium
  equity       the S&P 500's twelve-month return, drawdown and realised
               volatility, Shiller's CAPE and earnings growth

Beside them, each scorecard view's value and carry inputs - the same series the
run z-scored - and the correlation of every one with every macro variable, in
levels and in twelve-month changes, with the band of backend/core/macro.py.

Timing. The FRED macro releases (seed.MACRO_LEVELS) are stored revised and
dated by the month they describe, so a CPI print sits in the month it measures,
not the one it was published in. That suits a page that describes history; it
would leak hindsight into anything that traded on it, and nothing does: the
scorecard's macro signal keeps the NFCI first releases and the breakeven. The
history says so in its notes.

Built inside relative_value.run, so the page shows the same run - the same
assumptions, the same month - as the scorecard.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from backend.core import macro as mc

START = "2000-01-31"

THEMES: tuple[tuple[str, str, str], ...] = (
    ("inflation", "Inflation", "Prices: realised, expected, and the scorecard's momentum"),
    ("growth", "Growth", "Activity and labour, and the scorecard's growth proxy"),
    ("conditions", "Financial conditions", "Funding, stress and implied volatility"),
    ("rates", "Interest rates", "The policy rate, the Treasury curve and its premium"),
    ("equity", "Equity market", "The S&P 500: return, drawdown, volatility, valuation"),
)


@dataclass(frozen=True)
class Var:
    id: str
    theme: str
    label: str
    short: str
    unit: str            # "pct" a decimal rate, "index" as published, "x" a multiple, "z"
    source: str
    how: str
    licence: str | None = None
    # Which way is "more": shown beside the reading so a reader need not know
    # that a positive NFCI is tighter, or a negative CFNAI below trend.
    reading: str | None = None


def _var_list(fred_cpi: bool) -> list[Var]:
    cpi_src = ("BLS CPI-U, seasonally adjusted (FRED CPIAUCSL)" if fred_cpi
               else "Shiller's CPI-U, not seasonally adjusted (FRED CPI not stored yet)")
    return [
        # inflation
        Var("cpi_yoy", "inflation", "CPI inflation, y/y", "CPI y/y", "pct", cpi_src,
            "Twelve-month change in the consumer price index."),
        Var("core_cpi_yoy", "inflation", "Core CPI inflation, y/y", "Core CPI", "pct",
            "BLS CPI less food and energy (FRED CPILFESL)",
            "Twelve-month change in CPI excluding food and energy."),
        Var("breakeven_10y", "inflation", "10y breakeven inflation", "Breakeven", "pct",
            "FRED T10YIE", "The nominal 10y Treasury yield less the 10y TIPS real yield: the "
            "inflation the bond market prices, plus a risk premium."),
        Var("inflation_momentum", "inflation", "Inflation momentum (scorecard)", "Infl. mom.", "z",
            "this run's macro signal", "Three-month change in the 10y breakeven, z-scored against "
            "its history: the inflation input to every view's macro signal.",
            reading="positive: inflation expectations rising"),
        # growth
        Var("cfnai", "growth", "Chicago Fed activity index, 3m avg", "CFNAI", "index",
            "Chicago Fed (FRED CFNAIMA3)", "85 monthly indicators of production, employment, "
            "consumption and sales in one index.",
            reading="0 is trend growth; below −0.7 has marked recessions"),
        Var("indpro_yoy", "growth", "Industrial production, y/y", "Ind. prod.", "pct",
            "Federal Reserve (FRED INDPRO)", "Twelve-month change in industrial output."),
        Var("payrolls_yoy", "growth", "Payrolls, y/y", "Payrolls", "pct", "BLS (FRED PAYEMS)",
            "Twelve-month change in nonfarm employment."),
        Var("unrate", "growth", "Unemployment rate", "Unemployment", "pct", "BLS (FRED UNRATE)",
            "Share of the labour force without a job and looking for one."),
        Var("growth_momentum", "growth", "Growth momentum (scorecard)", "Growth mom.", "z",
            "this run's macro signal", "Minus the three-month change in the Chicago Fed NFCI "
            "(first releases), z-scored: the growth input to every view's macro signal. It reads "
            "financial conditions easing, not output.",
            reading="positive: conditions easing"),
        # conditions
        Var("nfci", "conditions", "Chicago Fed NFCI", "NFCI", "index",
            "Chicago Fed, first releases (ALFRED)", "105 measures of risk, credit and leverage, "
            "scaled to average zero and unit standard deviation since 1971.",
            reading="positive: tighter than average"),
        Var("stlfsi", "conditions", "St. Louis Fed stress index", "StL stress", "index",
            "FRED STLFSI4", "18 weekly rates, spreads and volatilities in one stress index.",
            reading="positive: more stress than average"),
        Var("vix", "conditions", "VIX", "VIX", "index", "Cboe (FRED VIXCLS)",
            "Implied volatility of the S&P 500 over the next 30 days, month-end."),
        Var("hy_oas", "conditions", "High-yield spread (OAS)", "HY OAS", "pct",
            "ICE BofA (FRED BAMLH0A0HYM2)", "Option-adjusted spread of US high yield over "
            "Treasuries. FRED serves only the last three years."),
        # rates
        Var("fed_funds", "rates", "Fed funds rate", "Fed funds", "pct", "FRED DFF",
            "The effective overnight policy rate, month-end."),
        Var("ust_2y", "rates", "2y Treasury yield", "2y", "pct", "FRED DGS2",
            "Constant-maturity 2-year yield."),
        Var("ust_10y", "rates", "10y Treasury yield", "10y", "pct", "FRED DGS10",
            "Constant-maturity 10-year yield."),
        Var("real_10y", "rates", "10y real yield (TIPS)", "10y real", "pct", "FRED DFII10",
            "Yield of the 10-year inflation-protected Treasury."),
        Var("curve_10y3m", "rates", "Curve, 10y − 3m", "10y−3m", "pct",
            "FRED DGS10 less DGS3MO", "The slope of the Treasury curve; inverted (negative) "
            "before most US recessions.", reading="negative: inverted"),
        Var("term_premium", "rates", "ACM 10y term premium", "Term prem.", "pct",
            "New York Fed (Adrian, Crump, Moench)", "The 10y yield in excess of the short rates "
            "expected over the bond's life."),
        # equity
        Var("spx_12m", "equity", "S&P 500, 12-month total return", "S&P 12M", "pct",
            "SPY total return", "Compound total return over the trailing twelve months."),
        Var("spx_drawdown", "equity", "S&P 500 drawdown", "Drawdown", "pct", "SPY total return",
            "Distance below the running peak of the total-return level, month-end."),
        Var("spx_vol", "equity", "S&P 500 realised volatility, 3m", "Realised vol", "pct",
            "SPY daily returns", "Annualised volatility of the last 63 daily returns."),
        Var("cape", "equity", "Shiller CAPE", "CAPE", "x", "Shiller, S&P 500",
            "Price over ten-year average real earnings.", licence="shiller"),
        Var("earnings_yoy", "equity", "S&P 500 earnings, y/y", "EPS y/y", "pct", "Shiller, S&P 500",
            "Twelve-month change in trailing twelve-month reported earnings; Shiller's earnings "
            "run months behind his prices.", licence="shiller"),
    ]


def variables(levels: dict[str, pd.Series], shiller: pd.DataFrame | None,
              spy: pd.Series | None, regime_z: dict[str, pd.Series]) -> list[tuple[Var, pd.Series]]:
    """Every macro variable as (definition, monthly series), from the inputs a
    relative-value run has already read. A series the database does not hold
    comes back empty; history() lists it as missing rather than dropping it
    silently."""
    lv = lambda k: levels.get(k, pd.Series(dtype=float))
    sh = shiller if shiller is not None else pd.DataFrame()
    shc = lambda c: sh[c] if c in sh else pd.Series(dtype=float)

    fred_cpi = not lv("cpi").dropna().empty
    cpi_yoy = mc.yoy(lv("cpi")) if fred_cpi else mc.yoy(shc("cpi"))
    build = {
        "cpi_yoy": cpi_yoy,
        "core_cpi_yoy": mc.yoy(lv("core_cpi")),
        "breakeven_10y": mc.monthly(lv("t10yie")),
        "inflation_momentum": mc.monthly(regime_z.get("inflation")),
        "cfnai": mc.monthly(lv("cfnai")),
        "indpro_yoy": mc.yoy(lv("indpro")),
        "payrolls_yoy": mc.yoy(lv("payems")),
        "unrate": mc.monthly(lv("unrate")),
        "growth_momentum": mc.monthly(regime_z.get("growth")),
        "nfci": mc.monthly(lv("nfci")),
        "stlfsi": mc.monthly(lv("stlfsi")),
        "vix": mc.monthly(lv("vix")),
        "hy_oas": mc.monthly(lv("hy_oas")),
        "fed_funds": mc.monthly(lv("dff")),
        "ust_2y": mc.monthly(lv("dgs2")),
        "ust_10y": mc.monthly(lv("dgs10")),
        "real_10y": mc.monthly(lv("dfii10")),
        "curve_10y3m": (mc.monthly(lv("dgs10")) - mc.monthly(lv("dgs3mo"))).dropna(),
        "term_premium": mc.monthly(lv("acm_tp")),
        "spx_12m": mc.trailing_return(spy, 12),
        "spx_drawdown": mc.drawdown(spy),
        "spx_vol": mc.realised_vol(spy, 63),
        "cape": mc.monthly(shc("cape")),
        "earnings_yoy": mc.yoy(shc("earnings")),
    }
    return [(v, build[v.id]) for v in _var_list(fred_cpi)]


@dataclass
class ViewSeries:
    """One scorecard view's value and carry inputs as the run built them: the raw
    spread and its expanding z, each monthly. None for a signal the view lacks."""
    id: str
    label: str
    long: str
    short: str | None
    value: dict | None = None    # {"label", "how", "unit", "licence", "raw", "z"}
    carry: dict | None = None


def _values(s: pd.Series, months: pd.DatetimeIndex) -> list[float | None]:
    w = mc.monthly(s).reindex(months)
    # Six significant figures: a spread of 0.0123456 keeps its basis points, and
    # the stored run stays a few hundred kilobytes rather than a few megabytes.
    return [None if pd.isna(x) else float(f"{float(x):.6g}") for x in w.to_numpy()]


def history(vars_series: list[tuple[Var, pd.Series]], views: list[ViewSeries],
            end: pd.Timestamp, start: str = START) -> dict:
    """The monthly history the Macro page draws, and the correlations it tabulates.

    Every series is cut to the same month-ends from `start` to `end`, so the
    charts share an axis and a correlation is over months both series had. The
    snapshot of each variable is against that span, not all of its history.
    """
    end = pd.Timestamp(end) + pd.offsets.MonthEnd(0)
    months = pd.date_range(pd.Timestamp(start) + pd.offsets.MonthEnd(0), end, freq="ME")
    cut = lambda s: mc.window(s, months[0], months[-1])

    variables, missing, kept = [], [], []
    for var, s in vars_series:
        w = cut(s)
        if w.dropna().size < 2:
            missing.append(var.label)
            continue
        kept.append((var, w))
        variables.append({**asdict(var), "values": _values(w, months), "now": mc.snapshot(w)})

    rows, out_views = [], []
    for v in views:
        item = {"id": v.id, "label": v.label, "long": v.long, "short": v.short}
        for key in ("value", "carry"):
            sig = getattr(v, key)
            if sig is None or cut(sig["raw"]).dropna().size < 2:
                item[key] = None
                continue
            raw, z = cut(sig["raw"]), cut(sig.get("z"))
            item[key] = {"label": sig.get("label"), "how": sig.get("how"), "unit": sig.get("unit", "pct"),
                         "licence": sig.get("licence"), "raw": _values(raw, months),
                         "z": _values(z, months), "now": mc.snapshot(raw)}
            rows.append((v.id, key, raw))
        out_views.append(item)

    comovement = {}
    for mode, k in (("levels", None), ("changes", mc.CHANGE_MONTHS)):
        cells = [[mc.comove(raw, w, changes=k) for _, w in kept] for _, _, raw in rows]
        comovement[mode] = {
            "rho": [[None if c is None else round(c["rho"], 4) for c in r] for r in cells],
            "band": [[None if c is None else round(c["band"], 4) for c in r] for r in cells],
            "n": [[None if c is None else c["n"] for c in r] for r in cells],
            "n_eff": [[None if c is None else round(c["n_eff"], 1) for c in r] for r in cells],
        }

    return {
        "start": months[0].date().isoformat(),
        "end": months[-1].date().isoformat(),
        "months": [m.date().isoformat() for m in months],
        "themes": [{"id": t, "label": label, "note": note} for t, label, note in THEMES],
        "variables": variables,
        "views": out_views,
        "comovement": {"rows": [{"view": vid, "signal": key} for vid, key, _ in rows],
                       "cols": [var.id for var, _ in kept],
                       "change_months": mc.CHANGE_MONTHS, "min_overlap": mc.MIN_OVERLAP,
                       **comovement},
        "missing": missing,
        "notes": [
            "Monthly, month-end, from " + months[0].strftime("%B %Y") + ". Percentiles and "
            "changes are against this span, not each series' full history.",
            "CPI, core CPI, the activity index, industrial production, payrolls and unemployment "
            "are FRED's revised figures dated by the month they describe, not first releases on "
            "their publication dates. Fine for reading history; nothing in the scores uses them. "
            "A single month a release skipped (October 2025, the federal shutdown) is filled from "
            "its neighbours before a year-on-year change is taken.",
            "Value and carry are the raw inputs the scorecard z-scores: the same series, cut to "
            "this span.",
            "A correlation is shown once two series share " + str(mc.MIN_OVERLAP) + " months. It is "
            "faded inside ±2/√n_eff, where n_eff discounts the months for how slowly both series "
            "move (Bretherton et al. 1999): unrelated series of that persistence land there about "
            "nineteen times in twenty.",
            "Correlation is not a forecast: it says the two have tended to move together over this "
            "span, not that one leads the other.",
        ],
    }
