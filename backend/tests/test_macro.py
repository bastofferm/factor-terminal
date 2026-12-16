"""Return Forecasts > Macro: the monthly transforms, the snapshot, the
correlation band, and the history a relative-value run stores."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.core import macro as mc
from backend.pipeline import macro as mh


def _monthly(values, start="2000-01-31"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="ME"), dtype=float)


def _ar1(n, phi, rng):
    x = np.zeros(n)
    e = rng.standard_normal(n)
    for t in range(1, n):
        x[t] = phi * x[t - 1] + e[t]
    return x


# ---------------------------------------------------------------------------
# transforms
# ---------------------------------------------------------------------------

def test_monthly_keeps_a_missing_month_as_a_gap():
    # FRED dates a monthly release on the first; October 2025 had no CPI.
    idx = pd.to_datetime(["2025-08-01", "2025-09-01", "2025-11-01", "2025-12-01"])
    m = mc.monthly(pd.Series([1.0, 2.0, 4.0, 5.0], idx))
    assert list(m.index.strftime("%Y-%m-%d")) == ["2025-08-31", "2025-09-30", "2025-10-31",
                                                 "2025-11-30", "2025-12-31"]
    assert np.isnan(m.iloc[2])


def test_yoy_is_twelve_calendar_months_not_twelve_observations():
    level = _monthly(100 * 1.03 ** (np.arange(48) / 12))
    level.iloc[20] = np.nan                      # a skipped release: filled from its neighbours
    level.iloc[[30, 31]] = np.nan                # two in a row: left missing
    y = mc.yoy(level)
    assert y.index[0] == level.index[12]
    assert y.to_numpy() == pytest.approx(0.03, abs=1e-12)
    assert level.index[20] in y.index and level.index[32] in y.index
    # The two-month gap removes its months and the ones a year later, and shifts nothing.
    for i in (30, 31, 42, 43):
        assert level.index[i] not in y.index


def test_trailing_return_drawdown_and_vol_on_a_known_path():
    days = pd.bdate_range("2010-01-01", "2012-12-31")
    r = pd.Series(np.log(1.10) / 252, index=days)        # 10% a year, no noise
    tr = mc.trailing_return(r, 12)
    # A year of business days is ~261, not 252, so the year's return is a bit over 10%.
    assert tr.iloc[-1] == pytest.approx(1.10 ** (261 / 252) - 1, rel=0.02)
    assert (mc.drawdown(r) == 0).all()
    r2 = r.copy()
    r2.iloc[300] = np.log(0.8)                            # one 20% fall
    dd = mc.drawdown(r2)
    assert dd.min() == pytest.approx(-0.2, abs=0.01)
    assert mc.realised_vol(r, 63).max() == pytest.approx(0.0, abs=1e-12)


def test_snapshot_changes_percentile_and_the_month_before_a_gap():
    s = _monthly(np.arange(1.0, 25.0))                    # 1..24
    snap = mc.snapshot(s)
    assert snap["value"] == 24 and snap["chg_3m"] == 3 and snap["chg_12m"] == 12
    assert snap["pct"] == 1.0 and snap["n"] == 24
    s.iloc[-13] = np.nan                                  # twelve months back is missing
    assert mc.snapshot(s)["chg_12m"] == 13                # the month before it, no further
    s.iloc[-14] = np.nan
    assert mc.snapshot(s)["chg_12m"] is None


# ---------------------------------------------------------------------------
# the correlation band
# ---------------------------------------------------------------------------

def test_effective_n_shrinks_with_persistence_and_never_grows():
    assert mc.effective_n(300, 0.0, 0.9) == 300
    assert mc.effective_n(300, 0.9, 0.9) == pytest.approx(300 * 0.19 / 1.81)
    assert mc.effective_n(300, -0.5, 0.5) == 300          # capped at n
    assert mc.effective_n(300, 0.999, 0.999) == 2.0       # floored
    assert mc.effective_n(50, float("nan"), 0.5) == 50


def test_comove_recovers_a_known_correlation():
    rng = np.random.default_rng(0)
    a = rng.standard_normal(400)
    b = 0.6 * a + 0.8 * rng.standard_normal(400)
    c = mc.comove(_monthly(a), _monthly(b))
    assert c["rho"] == pytest.approx(0.6, abs=0.08)
    assert c["n"] == 400 and c["n_eff"] > 300 and c["clear"]


@pytest.mark.parametrize("phi, changes", [(0.97, None), (0.97, 12), (0.0, 12)])
def test_unrelated_series_mostly_stay_inside_the_band(phi, changes):
    # Two independent AR(1) series at 0.97 a month correlate widely by chance, and
    # so do twelve-month changes of plain noise, whose overlap sits at lag twelve.
    # The band should hold about 95% of those draws.
    rng = np.random.default_rng(1)
    inside = naive = 0
    trials = 200
    for _ in range(trials):
        a, b = _ar1(300, phi, rng), _ar1(300, phi, rng)
        c = mc.comove(_monthly(a), _monthly(b), changes=changes)
        inside += not c["clear"]
        naive += abs(c["rho"]) <= 2 / np.sqrt(c["n"])
    assert inside / trials > 0.91
    if phi > 0.9 and changes is None:
        assert naive / trials < 0.5              # what 2/sqrt(n) would have claimed


def test_comove_needs_overlap_and_variation():
    a = _monthly(np.arange(30.0))
    assert mc.comove(a, a) is None                        # 30 < 36 months
    b = _monthly(np.ones(60))
    assert mc.comove(_monthly(np.arange(60.0)), b) is None
    late = _monthly(np.arange(60.0), start="2010-01-31")
    early = _monthly(np.arange(60.0), start="2000-01-31")
    assert mc.comove(early, late) is None                 # no shared months


def test_changes_mode_differences_before_correlating():
    rng = np.random.default_rng(2)
    t = np.arange(240.0)
    trend_a = t + rng.standard_normal(240)
    trend_b = t + rng.standard_normal(240)
    lv = mc.comove(_monthly(trend_a), _monthly(trend_b))
    ch = mc.comove(_monthly(trend_a), _monthly(trend_b), changes=12)
    assert lv["rho"] > 0.99                               # two trends
    assert abs(ch["rho"]) < 0.3                           # with nothing in common
    assert ch["n"] == 240 - 12


# ---------------------------------------------------------------------------
# the stored history
# ---------------------------------------------------------------------------

def _levels(months: pd.DatetimeIndex, rng) -> dict[str, pd.Series]:
    first = months - pd.offsets.MonthBegin(1)             # FRED dates by the first
    n = len(months)
    lv = {
        "cpi": pd.Series(100 * 1.025 ** (np.arange(n) / 12), first),
        "t10yie": pd.Series(0.02 + 0.002 * rng.standard_normal(n), months),
        "dff": pd.Series(np.linspace(0.05, 0.01, n), months),
        "dgs10": pd.Series(0.04 + 0.003 * rng.standard_normal(n), months),
        "dgs3mo": pd.Series(np.linspace(0.05, 0.01, n), months),
    }
    return lv


def test_history_lines_everything_up_on_one_month_axis():
    rng = np.random.default_rng(3)
    months = pd.date_range("2000-01-31", "2012-12-31", freq="ME")
    lv = _levels(months, rng)
    vars_series = mh.variables(lv, None, None, {"growth": pd.Series(dtype=float),
                                                 "inflation": _monthly(rng.standard_normal(len(months)))})
    value = pd.Series(0.03 + 0.01 * rng.standard_normal(len(months)), months)
    views = [mh.ViewSeries("duration", "Treasuries 7-10y vs cash", "IEF", None,
                           value={"label": "term premium", "how": "ACM", "unit": "pct",
                                  "raw": value, "z": (value - value.mean()) / value.std()},
                           carry=None),
             mh.ViewSeries("commodities", "Commodities vs cash", "DBC", None)]
    h = mh.history(vars_series, views, months[-1] + pd.Timedelta(days=3))
    assert h["start"] == "2000-01-31" and h["end"] == "2013-01-31"
    n = len(h["months"])
    for v in h["variables"]:
        assert len(v["values"]) == n
    ids = [v["id"] for v in h["variables"]]
    assert ids[:4] == ["cpi_yoy", "breakeven_10y", "inflation_momentum", "fed_funds"]
    assert "curve_10y3m" in ids
    # Every variable the database does not hold is named, with its region, not
    # dropped silently.
    missing = {(m["region"], m["label"]) for m in h["missing"]}
    assert ("us", "Core CPI inflation, y/y") in missing and ("us", "Shiller CAPE") in missing
    assert ("jp", "CPI inflation, y/y") in missing
    cpi = next(v for v in h["variables"] if v["id"] == "cpi_yoy")
    assert cpi["values"][0] is None and cpi["values"][12] == pytest.approx(0.025, rel=1e-4)
    assert "FRED CPIAUCSL" in cpi["source"] and cpi["region"] == "us"
    # A view with no value or carry keeps its row in the list but adds no correlation row.
    assert [v["id"] for v in h["views"]] == ["duration", "commodities"]
    cm = h["comovement"]
    assert cm["rows"] == [{"view": "duration", "signal": "value"}]
    # One table per region, each over that region's variables only.
    assert [r["id"] for r in h["regions"]] == ["us", "eu", "jp", "em"]
    us = cm["regions"]["us"]
    assert us["cols"] == ids
    assert len(us["levels"]["rho"][0]) == len(us["cols"])
    assert cm["regions"]["eu"]["cols"] == [] and cm["regions"]["eu"]["changes"]["rho"] == [[]]
    assert cm["cols"] == us["cols"] and cm["changes"] == us["changes"]     # what older pages read
    assert len(h["views"][0]["value"]["raw"]) == n
    # Every theme of every region has a source now, so no gap is stated.
    assert h["gaps"] == []


def test_a_stated_gap_shows_only_while_its_theme_is_empty(monkeypatch):
    monkeypatch.setattr(mh, "GAPS", {("em", "inflation"): "no source"})
    months = pd.date_range("2000-01-31", "2012-12-31", freq="ME")
    first = months - pd.offsets.MonthBegin(1)
    end = months[-1]
    without = mh.history(mh.variables({}, None, None, {}), [], end)
    assert without["gaps"] == [{"region": "em", "theme": "inflation", "note": "no source"}]
    em_cpi = pd.Series(100 * 1.04 ** (np.arange(len(months)) / 12), first)
    with_cpi = mh.history(mh.variables({"em_cpi": em_cpi}, None, None, {}), [], end)
    assert with_cpi["gaps"] == []


def test_regional_variables_from_their_own_inputs():
    months = pd.date_range("2000-01-31", "2012-12-31", freq="ME")
    n = len(months)
    days = pd.bdate_range("2000-01-03", "2012-12-31")
    # The ECB rate is stored only on the days it changed. Quarterly GDP growth is
    # dated by the quarter's first month, as FRED dates the US and Japan's.
    ecb = pd.Series([0.03, 0.02], pd.to_datetime(["2003-06-11", "2009-05-13"]))
    ci = pd.Series(np.linspace(90, 110, n), months - pd.offsets.MonthBegin(1))
    quarters = pd.date_range("2000-01-01", periods=n // 3, freq="QS")
    ea_gdp = pd.Series(np.linspace(0.01, 0.02, n // 3), quarters)
    lv = {"ecb": ecb, "jp_ci": ci,
          "ea_gdp_yoy": ea_gdp,
          "usd_per_eur": pd.Series(1.1 * 1.02 ** (np.arange(n) / 12), months)}
    cape = {c: pd.Series(float(10 + i), months[60:]) for i, c in enumerate(mh.EM_CAPE)}
    rets = {"VGK": pd.Series(np.log(1.08) / 252, days)}
    out = {v.id: (v, s) for v, s in mh.variables(lv, None, rets, {}, cape=cape)}

    dfr = out["eu_dfr"][1]
    assert dfr.index[0] == pd.Timestamp("2003-06-30")                     # from the first decision
    assert dfr.loc["2005-01-31"] == 0.03 and dfr.loc["2012-12-31"] == 0.02   # held between decisions
    assert out["jp_ci"][1].iloc[0] == 90 and out["jp_ci"][1].index[0] == months[0]
    # The euro area's quarter is drawn over the same months as the US's: Q1 in
    # January to March, not March to May.
    gdp = out["eu_gdp_yoy"][1]
    assert gdp.index[0] == pd.Timestamp("2000-01-31")
    assert gdp.loc["2000-01-31"] == gdp.loc["2000-03-31"]                 # held through the quarter
    assert gdp.loc["2000-04-30"] > gdp.loc["2000-03-31"]                  # until the next one
    assert out["eu_eurusd_12m"][1].iloc[-1] == pytest.approx(0.02, rel=1e-6)
    assert out["eu_eq_12m"][1].dropna().iloc[-1] > 0.07
    assert out["em_cape"][1].iloc[-1] == pytest.approx(12.5)              # median of 10..15
    assert out["em_cape"][0].licence == "barclays" and out["eu_cape"][0].region == "eu"
    assert out["em_cape"][1].index[0] == months[60]                       # only once all six exist


def test_real_gdp_leads_growth_in_every_region_it_exists():
    """The regime map reads real GDP against prices in each region, so GDP is
    each region's growth headline, built the same way from a quarterly level."""
    quarters = pd.date_range("2000-01-01", "2012-10-01", freq="QS")
    level = pd.Series(100 * 1.02 ** (np.arange(len(quarters)) / 4), quarters)
    out = {v.id: (v, s) for v, s in mh.variables({"us_gdp": level, "jp_gdp": level, "em_gdp": level},
                                                  None, {}, {})}
    for vid, region in (("gdp_yoy", "us"), ("jp_gdp_yoy", "jp"), ("em_gdp_yoy", "em")):
        v, s = out[vid]
        assert v.region == region and v.theme == "growth" and v.unit == "pct"
        assert s.iloc[-1] == pytest.approx(0.02, rel=1e-9)               # 2% a year, quarter on quarter
        assert s.loc["2012-07-31"] == s.loc["2012-09-30"]                 # held through the quarter
        assert s.index[-1] == pd.Timestamp("2012-12-31")                  # the latest quarter too
    first = {}
    for v in mh._var_list(True):
        if v.theme == "growth":
            first.setdefault(v.region, v.id)
    assert first == {"us": "gdp_yoy", "eu": "eu_gdp_yoy", "jp": "jp_gdp_yoy", "em": "em_gdp_yoy"}


def test_cpi_falls_back_to_shiller_and_says_so():
    months = pd.date_range("1990-01-31", "2005-12-31", freq="ME")
    sh = pd.DataFrame({"cpi": 100 * 1.03 ** (np.arange(len(months)) / 12),
                       "cape": 25.0, "earnings": 50.0}, index=months)
    vars_series = dict((v.id, (v, s)) for v, s in mh.variables({}, sh, None, {}))
    var, s = vars_series["cpi_yoy"]
    assert "Shiller" in var.source
    assert s.dropna().iloc[-1] == pytest.approx(0.03, abs=1e-9)
    assert vars_series["cape"][0].licence == "shiller"


def test_emerging_markets_read_the_dallas_fed_aggregates():
    """Prices, output and exports arrive as the Dallas Fed's indices (2005 = 100)
    and become year-on-year changes here, as US CPI does; rates arrive in percent
    and are read as decimals. Each lands in its own theme, the CPI first."""
    months = pd.date_range("2000-01-31", "2012-12-31", freq="ME")
    first = months - pd.offsets.MonthBegin(1)
    n = len(months)
    idx = lambda g: pd.Series(100 * (1 + g) ** (np.arange(n) / 12), first)
    lv = {"em_cpi": idx(0.05), "em_core_cpi": idx(0.04), "em_ppi": idx(0.06),
          "em_ip": idx(0.03), "em_exports": idx(0.08),
          "em_unrate": pd.Series(0.055, first), "em_policy": pd.Series(0.07, first),
          "em_lt": pd.Series(0.068, first)}
    out = {v.id: (v, s) for v, s in mh.variables(lv, None, {}, {})}
    for vid, g in (("em_cpi_yoy", 0.05), ("em_core_cpi_yoy", 0.04), ("em_ppi_yoy", 0.06),
                   ("em_ip_yoy", 0.03), ("em_exports_yoy", 0.08)):
        v, s = out[vid]
        assert v.region == "em" and v.unit == "pct" and "Dallas Fed" in v.source
        assert s.dropna().iloc[-1] == pytest.approx(g, rel=1e-9)
        assert s.dropna().index[0] == months[12]                          # a year of history first
    assert out["em_unrate"][1].iloc[-1] == pytest.approx(0.055)
    assert out["em_policy"][0].theme == out["em_10y"][0].theme == "rates"
    assert out["em_10y"][1].iloc[-1] == pytest.approx(0.068)
    heads = {}
    for v in mh._var_list(True):
        if v.region == "em":
            heads.setdefault(v.theme, v.id)
    assert heads["inflation"] == "em_cpi_yoy" and heads["rates"] == "em_policy"
    assert all(v.region != "em" or not v.source.startswith("Dallas Fed (FRED") for v in mh._var_list(True))
