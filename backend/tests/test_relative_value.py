"""Relative value and timing on inputs whose answer is known, and one live run
against the database (integration)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from backend.core import relative_value as rv
from backend.pipeline import relative_value as prv


# ---------------------------------------------------------------------------
# standardising
# ---------------------------------------------------------------------------

def _monthly(values, start="2000-01-31"):
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="ME"), dtype=float)


def test_expanding_z_is_causal():
    rng = np.random.default_rng(1)
    x = _monthly(rng.normal(size=200))
    z_short = rv.expanding_z(x.iloc[:120], min_obs=24)
    z_long = rv.expanding_z(x, min_obs=24)
    # Later observations never change an earlier z.
    pd.testing.assert_series_equal(z_short.dropna(), z_long.dropna().iloc[:z_short.dropna().size])
    assert z_long.iloc[:23].isna().all() and np.isfinite(z_long.iloc[23])


def test_expanding_z_matches_the_definition_and_clips():
    x = _monthly(np.r_[np.zeros(30), np.ones(30), [100.0]])
    z = rv.expanding_z(x, min_obs=24, clip=3.0)
    last = (100.0 - x.mean()) / x.std(ddof=1)
    assert last > 3 and z.iloc[-1] == 3.0
    assert z.iloc[-2] == pytest.approx((1 - x.iloc[:60].mean()) / x.iloc[:60].std(ddof=1))


def test_describe_last():
    x = _monthly(np.arange(1.0, 101.0))
    d = rv.describe_last(x, min_obs=60)
    assert d["value"] == 100.0 and d["pct"] == 1.0 and d["n"] == 100
    assert d["z_raw"] == pytest.approx((100 - 50.5) / x.std(ddof=1))
    assert rv.describe_last(x.iloc[:30], min_obs=60) is None


def test_distribution_counts_every_month_and_ranks_like_describe_last():
    rng = np.random.default_rng(3)
    x = _monthly(rng.normal(size=300))
    d = rv.distribution(x, bins=20)
    assert sum(d["counts"]) == 300 and len(d["counts"]) == 20
    assert d["lo"] == x.min() and d["hi"] == x.max() and d["current"] == x.iloc[-1]
    # The dot and the printed percentile are one number.
    assert d["pct"] == rv.describe_last(x, min_obs=60)["pct"]
    assert d["mean"] == pytest.approx(x.mean())


def test_distribution_marks_the_central_95_percent():
    x = _monthly(np.arange(1.0, 1001.0))
    d = rv.distribution(x)
    # 2.5% of the months below p025 and 2.5% above p975, by the history's own
    # quantiles rather than a normal band.
    assert (x < d["p025"]).mean() == pytest.approx(0.025, abs=0.001)
    assert (x > d["p975"]).mean() == pytest.approx(0.025, abs=0.001)
    skewed = _monthly(np.r_[np.zeros(950), np.linspace(5, 50, 50)])
    s = rv.distribution(skewed)
    assert s["p025"] == 0.0 and s["p975"] == pytest.approx(np.quantile(skewed, 0.975))
    # A normal band would put the upper cutoff far from where the tail really is.
    assert abs(s["p975"] - (skewed.mean() + 1.96 * skewed.std())) > 5


def test_distribution_stretches_to_a_value_outside_its_history():
    x = _monthly(np.arange(1.0, 101.0))
    d = rv.distribution(x, current=250.0, bins=10)
    assert d["hi"] == 250.0 and d["pct"] == 1.0 and sum(d["counts"]) == 100
    assert rv.distribution(_monthly([1.0, 1.0, 1.0])) is None      # no spread, no shape
    assert rv.distribution(_monthly([1.0])) is None


# ---------------------------------------------------------------------------
# trend
# ---------------------------------------------------------------------------

def _daily(values, start="2005-01-03"):
    return pd.Series(values, index=pd.bdate_range(start, periods=len(values)), dtype=float)


def test_trend_z_is_standard_normal_without_drift():
    rng = np.random.default_rng(7)
    r = _daily(rng.normal(0, 0.01, 252 * 40))
    z = rv.trend(r, clip=None)["z"].dropna()
    # Overlapping windows, so the moments are loose; the scale is what matters.
    assert abs(z.mean()) < 0.25
    assert 0.8 < z.std() < 1.2


def test_trend_return_and_scaling_are_exact_on_a_known_path():
    # 0.1% a day with a tiny alternating wobble: the 12-1 return is the sum of
    # the daily returns between the two month-ends, the vol is the wobble's.
    n = 252 * 3
    wobble = np.where(np.arange(n) % 2 == 0, 0.002, -0.002)
    r = _daily(0.001 + wobble)
    tr = rv.trend(r, clip=None)
    lp = r.cumsum().resample("ME").last()
    t = tr.index[-1]
    assert tr.loc[t, "ret"] == pytest.approx(lp.shift(1)[t] - lp.shift(12)[t])
    vol = r.iloc[-252:].std(ddof=1) * np.sqrt(252)
    assert tr.loc[t, "z"] == pytest.approx(tr.loc[t, "ret"] / (vol * np.sqrt(11 / 12)), rel=1e-6)
    assert tr.loc[t, "above_sma"] == 1.0          # a rising level sits above its average


def test_vol_neutral_pair_equalises_volatility():
    rng = np.random.default_rng(3)
    common = rng.normal(0, 0.01, 2000)
    a = _daily(common + rng.normal(0, 0.005, 2000))
    b = _daily(0.4 * common + rng.normal(0, 0.002, 2000))
    pair, w = rv.vol_neutral_pair(a, b)
    # The short leg is scaled up to the long leg's volatility ...
    assert w.dropna().iloc[-1] == pytest.approx(a.iloc[-252:].std() / b.iloc[-252:].std(), rel=0.05)
    # ... and the weight is lagged, so it never uses the day it applies to.
    first = w.first_valid_index()
    assert first > a.index[int(252 * 0.8) - 1]
    solo, w0 = rv.vol_neutral_pair(a, None)
    pd.testing.assert_series_equal(solo, a)
    assert (w0 == 0).all()


# ---------------------------------------------------------------------------
# macro and the score
# ---------------------------------------------------------------------------

def test_macro_signal_signs_and_averages():
    assert rv.macro_signal(1.0, 2.0, 1.0, -1.0) == pytest.approx((1.0 - 2.0) / 2)
    assert rv.macro_signal(1.0, 2.0, 0.0, 1.0) == pytest.approx(2.0)
    assert rv.macro_signal(1.0, 2.0, 0.0, 0.0) is None
    s = rv.macro_signal(_monthly([1.0, -5.0]), _monthly([0.0, 0.0]), 1.0, 0.0)
    assert list(s) == [1.0, -3.0]


def test_regime_names_directions_not_levels():
    r = rv.regime(-1, 1)
    assert (r["growth"], r["inflation"], r["quadrant"]) == ("slowing", "rising", "slowing_rising")
    assert r["label"] == "growth slowing, inflation rising"
    assert rv.regime(1, -1)["quadrant"] == "accelerating_falling"
    assert rv.regime(-1, -1)["quadrant"] == "slowing_falling"
    assert rv.regime(1, 1)["quadrant"] == "accelerating_rising"
    words = {w for z in ((1, 1), (1, -1), (-1, 1), (-1, -1)) for w in rv.regime(*z)["label"].split()}
    assert not words & {"recession", "stagflation", "reflation", "goldilocks"}
    assert rv.regime(None, 1) is None and rv.regime(float("nan"), 1) is None


def test_regime_band_keeps_noise_out_of_the_quadrant():
    # The run of 2026-10: growth -0.14, inflation +0.22. By sign alone that was
    # "stagflation"; both are months like most months.
    r = rv.regime(-0.14, 0.22)
    assert r["quadrant"] is None and r["label"] == "no clear regime"
    assert (r["growth"], r["inflation"]) == ("steady", "steady")
    one = rv.regime(-0.14, 0.9)
    assert one["quadrant"] is None and one["label"] == "growth steady, inflation rising"
    assert rv.regime(-0.14, 0.22, band=0.1)["quadrant"] == "slowing_rising"
    assert rv.regime(-0.5, 0.5)["quadrant"] == "slowing_rising"        # the band's edge counts


def test_composite_renormalises_over_available_signals():
    w = {"value": 0.25, "carry": 0.25, "trend": 0.25, "macro": 0.25}
    s, used = rv.composite({"value": None, "carry": None, "trend": 1.0, "macro": -0.5}, w)
    assert s == pytest.approx(0.25)
    assert used == {"trend": 0.5, "macro": 0.5}
    assert rv.composite({"value": None}, w) == (None, {})
    frame = pd.DataFrame({"value": [np.nan, 1.0], "carry": [np.nan, 1.0],
                          "trend": [1.0, -1.0], "macro": [-0.5, np.nan]})
    out = rv.composite_frame(frame, w)
    assert out.iloc[0] == pytest.approx(0.25)
    assert out.iloc[1] == pytest.approx(1.0 / 3)


def test_the_deck_scorecard_reproduces():
    # Relative_Value_Asset_Klassen, slide 17: equal weights over four sub-scores.
    w = {k: 0.25 for k in rv.SIGNALS}
    rows = {"us_vs_tips": ([-1.5, -0.5, -0.5, -0.5], -0.75), "hy_vs_ig": ([-1.0, 0.5, -1.5, -0.5], -0.625),
            "eu_vs_us": ([1.5, 0.5, 0.0, -0.5], 0.375), "tips_vs_nom": ([0.5, 0.0, 0.0, 0.5], 0.25)}
    for vals, expected in rows.values():
        s, _ = rv.composite(dict(zip(rv.SIGNALS, vals)), w)
        assert s == pytest.approx(expected)


def test_stance_thresholds():
    assert rv.stance(0.1) == "neutral"
    assert rv.stance(0.3) == "lean overweight"
    assert rv.stance(-0.8) == "underweight"
    assert rv.stance(None) == "n/a"


def test_band_holds_small_moves():
    assert rv.band_decision(0.5, 0.4, 0.25) == {"change": pytest.approx(0.1), "act": False}
    assert rv.band_decision(0.5, 0.1, 0.25)["act"] is True
    assert rv.band_decision(0.5, None, 0.25) == {"change": None, "act": True}
    assert rv.band_decision(None, 0.1, 0.25)["act"] is False


def test_tilts_clip_and_scale_into_the_budget():
    out = rv.tilts({"a": 1.0, "b": -5.0, "c": None}, {"a": 0.10, "b": 0.10, "c": 0.10},
                   k=0.02, a_max=0.05, te_budget=1.0)
    assert out["tilts"]["a"]["a"] == pytest.approx(0.02)
    assert out["tilts"]["b"]["a"] == pytest.approx(-0.05)      # capped
    assert out["tilts"]["c"] == {"a": None, "te": None}
    assert out["scale"] == 1.0
    tight = rv.tilts({"a": 1.0, "b": -5.0}, {"a": 0.10, "b": 0.10}, k=0.02, a_max=0.05,
                     te_budget=0.002)
    assert tight["te_total"] == pytest.approx(0.002)
    # Scaling keeps the ratio between the views.
    assert tight["tilts"]["b"]["a"] / tight["tilts"]["a"]["a"] == pytest.approx(-2.5)


def test_credit_breakeven_reproduces_the_deck():
    # Slide 15: HY OAS 334 bp, Moody's PD 3.7%, LGD 60%, spread duration 3.5.
    c = rv.credit_breakeven(0.0334, 0.037, 0.60, 3.5)
    assert c["el"] == pytest.approx(0.0222)
    assert c["excess"] == pytest.approx(0.0112)
    assert c["pd_star"] == pytest.approx(0.0334 / 0.6)
    assert c["cushion"] == pytest.approx(0.0032, abs=1e-5)
    low = rv.credit_breakeven(0.0334, 0.020, 0.60, 3.5)
    assert low["excess"] == pytest.approx(0.0214)


# ---------------------------------------------------------------------------
# pipeline pieces
# ---------------------------------------------------------------------------

def test_assumptions_round_trip_and_refuse_nonsense():
    a = prv.Assumptions.from_dict({"w_value": 0.5, "min_history_months": 48})
    assert a.w_value == 0.5 and a.min_history_months == 48 and isinstance(a.min_history_months, int)
    assert prv.Assumptions.from_dict(a.as_dict()) == a
    for bad in ({"nonsense": 1}, {"w_trend": -1}, {"neutral": 1.0, "strong": 0.5},
                {"min_history_months": 6}, {"regime_band": -0.1}):
        with pytest.raises(ValueError):
            prv.Assumptions.from_dict(bad)


def test_stored_assumptions_are_read_by_todays_code():
    # A run stored before regime_band existed, with a setting since removed.
    old = {k: v for k, v in prv.Assumptions(w_value=0.4).as_dict().items() if k != "regime_band"}
    a = prv.Assumptions.from_stored({**old, "retired_setting": 1.0})
    assert a.w_value == 0.4 and a.regime_band == prv.Assumptions().regime_band
    assert prv.Assumptions.from_stored(None) == prv.Assumptions()


def test_every_view_names_funds_the_pipeline_reads():
    for v in prv.VIEWS:
        assert v.long in prv.FUNDS
        assert v.short is None or v.short in prv.FUNDS
        assert v.hedge_long is None or v.hedge_long in prv.FUNDS
    assert len({v.id for v in prv.VIEWS}) == len(prv.VIEWS)


def test_anchor_is_the_volatility_weighted_excess():
    legs = {"SPY": {"expected": 0.05}, "TIP": {"expected": 0.05}, "IEF": {"expected": 0.045}}
    view = {"long": "SPY", "short": "TIP", "weight_short": 2.0, "pair_vol": 0.10}
    a = prv.anchor(view, legs, cash=0.04)
    assert a["pair_excess"] == pytest.approx(0.01 - 2.0 * 0.01)
    assert a["per_risk"] == pytest.approx(-0.1)
    cash_view = {"long": "IEF", "short": None, "weight_short": 0.0, "pair_vol": 0.05}
    assert prv.anchor(cash_view, legs, 0.04)["pair_excess"] == pytest.approx(0.005)
    assert prv.anchor({**view, "short": "XYZ"}, legs, 0.04) is None


def _inputs(levels: dict) -> prv.Inputs:
    lv = {k: pd.Series(dtype=float) for k in prv.LEVELS}
    lv.update(levels)
    return prv.Inputs(ret={}, income={}, levels=lv, us_curve=pd.DataFrame(), cape={},
                      shiller=pd.DataFrame(), forecast=None, licences=[])


def test_credit_legs_take_the_index_effective_yield():
    idx = pd.to_datetime(["2026-11-27", "2026-11-30"])
    levels = {"hy_ey": pd.Series([0.0810, 0.0842], idx), "ig_ey": pd.Series([0.0590, 0.0598], idx),
              "hy_oas": pd.Series([0.0340, 0.0351], idx), "ig_oas": pd.Series([0.0094, 0.0095], idx)}
    a = prv.Assumptions()
    legs = prv.leg_expectations(_inputs(levels), a)
    # The index's own yield less expected defaults: no Treasury yield at a typed-in maturity.
    assert legs["HYG"]["expected"] == pytest.approx(0.0842 - a.hy_pd * a.lgd)
    assert legs["LQD"]["expected"] == pytest.approx(0.0598 - a.ig_pd * a.lgd)
    assert "effective yield" in legs["HYG"]["source"]
    # The level column quotes the same yield, with the OAS beside it.
    lv = prv.view_levels(prv.BY_ID["hy_vs_ig"], _inputs(levels))
    assert [(x["leg"], x["label"]) for x in lv] == [("long", "yield"), ("long", "OAS"),
                                                    ("short", "yield"), ("short", "OAS")]
    assert lv[0]["value"] == 0.0842 and lv[2]["value"] == 0.0598 and lv[0]["as_of"] == "2026-11-30"


def test_a_credit_leg_without_its_effective_yield_has_no_anchor_and_says_so():
    from datetime import date
    idx = pd.to_datetime(["2026-11-30"])
    inp = _inputs({"ig_ey": pd.Series([0.0598], idx), "hy_oas": pd.Series([0.0351], idx)})
    legs = prv.leg_expectations(inp, prv.Assumptions())
    assert "HYG" not in legs and "LQD" in legs
    notes = prv.caveats(inp, {"data_as_of": "2026-11-30", "forecast_run": None, "credit": None},
                        date(2026, 12, 2))
    assert any("effective yield is stored for HYG" in c for c in notes)


def test_shiller_ecy_construction():
    months = pd.date_range("1900-01-31", periods=240, freq="ME")
    sh = pd.DataFrame({"cpi": 100 * 1.02 ** (np.arange(240) / 12), "gs10": 5.0, "cape": 20.0},
                      index=months)
    ecy = prv._shiller_ecy(sh)
    # 1/20 - (5% - 2%) = 2%, once ten years of CPI exist.
    assert ecy.index[0] == months[120]
    assert ecy.iloc[-1] == pytest.approx(0.02, abs=1e-9)


# ---------------------------------------------------------------------------
# against the live database
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def live():
    try:
        return prv.run(persist=False)
    except Exception as exc:                     # no database, or inputs missing
        pytest.skip(f"live run unavailable: {exc}")


@pytest.mark.integration
def test_live_run_scores_every_view(live):
    assert [v["id"] for v in live["views"]] == [v.id for v in prv.VIEWS]
    for v in live["views"]:
        assert v["score"] is None or -3 <= v["score"] <= 3
        assert v["stance"] in {"neutral", "lean overweight", "lean underweight", "overweight",
                               "underweight", "n/a"}
        # Trend is defined for every pair with a year of history.
        assert v["signals"]["trend"] is not None
        if v["score"] is not None:
            assert abs(sum(v["weights_used"].values()) - 1.0) < 1e-9


@pytest.mark.integration
def test_live_run_histograms_agree_with_the_signals(live):
    for v in live["views"]:
        for k, s in v["signals"].items():
            if s is None or s.get("dist") is None:
                continue
            d = s["dist"]
            assert sum(d["counts"]) == d["n"] and d["lo"] <= d["current"] <= d["hi"]
            assert d["lo"] <= d["p025"] <= d["p975"] <= d["hi"]
            assert s["pct"] == d["pct"]
            if k in ("value", "carry"):
                assert d["current"] == s["raw"]
        # The last month of the history is today's score, and its signals average to it.
        h = v["history"][-1]
        if v["score"] is not None:
            assert h["score"] == pytest.approx(v["score"])
            assert sum(w * h[k] for k, w in v["weights_used"].items()) == pytest.approx(v["score"])


@pytest.mark.integration
def test_live_run_quotes_the_plain_levels(live):
    lv = {v["id"]: v["levels"] for v in live["views"]}
    first = {vid: {x["leg"]: x for x in reversed(items)} for vid, items in lv.items()}
    # Equities lead with a P/E multiple, bonds and credit with a yield.
    assert first["us_eq_vs_tips"]["long"]["label"] == "CAPE" and 10 < first["us_eq_vs_tips"]["long"]["value"] < 80
    assert first["us_eq_vs_tips"]["short"]["label"] == "real yield"
    for vid in ("eu_vs_us_eq", "jp_vs_us_eq"):
        assert first[vid]["long"]["label"] == first[vid]["short"]["label"] == "CAPE"
    hy, ig = first["hy_vs_ig"]["long"], first["hy_vs_ig"]["short"]
    assert hy["label"] == ig["label"] == "yield" and hy["value"] > ig["value"] > 0
    assert "effective yield" in hy["source"] and "effective yield" in ig["source"]
    assert first["duration"]["short"]["label"] == "cash"
    # The TIPS real yield and the breakeven add up to about the nominal 10y.
    t = {x["label"]: x["value"] for x in lv["tips_vs_nominal"]}
    assert t["real yield"] + t["breakeven"] == pytest.approx(t["10y yield"], abs=0.003)
    for items in lv.values():
        for x in items:
            assert x["unit"] in ("x", "pct", "bp") and x["source"] and np.isfinite(x["value"])


@pytest.mark.integration
def test_live_run_spread_is_what_the_value_z_ranks(live):
    for v in live["views"]:
        val, sp = v["signals"]["value"], v["spread"]
        if val is None:
            assert sp is None                     # commodities, gold: no valuation measure
            continue
        # The breakeven is shown as quoted; the value z is of its negative.
        sign = -1 if v["id"] == "tips_vs_nominal" else 1
        assert sp["value"] == pytest.approx(sign * val["raw"]) and sp["label"] and sp["note"]
    # The regional spreads are the two CAPEs beside them, as earnings yields.
    eu = next(v for v in live["views"] if v["id"] == "eu_vs_us_eq")
    cape = {x["leg"]: x["value"] for x in eu["levels"]}
    assert eu["spread"]["value"] == pytest.approx(1 / cape["long"] - 1 / cape["short"], abs=5e-4)


@pytest.mark.integration
def test_live_run_stays_inside_the_te_budget(live):
    s = live["sizing"]
    assert s["te_total"] <= s["te_budget"] + 1e-12
    for v in live["views"]:
        if v["tilt"] is not None:
            assert abs(v["tilt"]) <= live["assumptions"]["a_max"] + 1e-12


@pytest.mark.integration
def test_live_run_names_its_caveats_and_licences(live):
    assert any("out-of-sample record" in c for c in live["caveats"])
    assert {l["source"] for l in live["licences"]} <= {"shiller", "barclays"}


# ---------------------------------------------------------------------------
# one US CAPE, and the spread worked out
# ---------------------------------------------------------------------------

def _monthly_inputs(months: int = 240) -> prv.Inputs:
    """Shiller and Barclays series on one month-end index; Barclays' own US CAPE
    deliberately absent, as load_inputs no longer reads it."""
    idx = pd.date_range("2006-01-31", periods=months, freq="ME")
    sh = pd.DataFrame({"cape": np.linspace(25.0, 40.58, months), "gs10": 5.24,
                       "cpi": 100 * 1.03 ** (np.arange(months) / 12),
                       "price": 1.0, "earnings": 1.0}, index=idx)
    cape = {"Europe": pd.Series(np.linspace(15.0, 22.34, months), idx),
            "Japan": pd.Series(np.linspace(20.0, 29.94, months), idx)}
    lv = {k: pd.Series(dtype=float) for k in prv.LEVELS}
    return prv.Inputs(ret={}, income={}, levels=lv, us_curve=pd.DataFrame(), cape=cape,
                      shiller=sh, forecast=None, licences=[])


def test_the_us_cape_is_shillers_on_every_row():
    inp = _monthly_inputs()
    us = inp.shiller["cape"].iloc[-1]
    # The regional value spread takes Shiller's US CAPE, not Barclays'.
    x, meta = prv._value(prv.BY_ID["eu_vs_us_eq"], inp)
    assert x.iloc[-1] == pytest.approx(1 / 22.34 - 1 / us)
    assert "Shiller" in meta["how"] and meta["licence"] == "barclays"
    # The Level column quotes one US number wherever SPY is a leg.
    inp.income.update({"EEM": pd.Series([0.0196], [inp.shiller.index[-1]]),
                       "SPY": pd.Series([0.0108], [inp.shiller.index[-1]])})
    for vid, leg in (("us_eq_vs_tips", "long"), ("eu_vs_us_eq", "short"),
                     ("jp_vs_us_eq", "short"), ("em_vs_us_eq", "short")):
        spy = [l for l in prv.view_levels(prv.BY_ID[vid], inp)
               if l["leg"] == leg and l["label"] == "CAPE"]
        assert len(spy) == 1 and spy[0]["value"] == us and spy[0]["source"] == "Shiller, S&P 500", vid


def _value_now(x: pd.Series, z: float | None = 0.5) -> dict:
    x = x.dropna()
    return {"raw": float(x.iloc[-1]), "as_of": x.index[-1].date().isoformat(),
            "from": x.index[0].date().isoformat(), "z": z}


def test_regional_spread_closes_on_the_cell_and_says_when_it_is_unscored():
    inp = _monthly_inputs()
    v = prv.BY_ID["eu_vs_us_eq"]
    x, _ = prv._value(v, inp)
    s = prv.view_spread(v, _value_now(x, z=None), prv.view_levels(v, inp), inp)
    assert s["label"] == "EY gap" and s["value"] == pytest.approx(1 / 22.34 - 1 / 40.58)
    # Two decimals would print 4.48% - 2.46% = +2.01%; three close it.
    assert s["calc"][0].endswith(r"= 4.476\% - 2.464\% = +2.01\%")
    assert [t["source"] for t in s["terms"]] == ["Barclays, Europe", "Shiller"]
    assert "left out of this month's score" in s["why"]["text"]
    assert "left out" not in prv.view_spread(v, _value_now(x), prv.view_levels(v, inp), inp)["why"]["text"]


def test_ecy_spread_shows_the_inputs_the_z_ranks():
    inp = _monthly_inputs()
    v = prv.BY_ID["us_eq_vs_tips"]
    x, _ = prv._value(v, inp)
    s = prv.view_spread(v, _value_now(x), prv.view_levels(v, inp), inp)
    t = {term["plain"]: term["value"] for term in s["terms"]}
    assert 1 / t["CAPE"] - (t["y10"] - t["pi10"]) == pytest.approx(s["value"])
    assert t["pi10"] == pytest.approx((t["CPI_t"] / t["CPI_t-120"]) ** 0.1 - 1)
    assert s["calc"][-1].endswith(f"= {s['value'] * 100:+.2f}" + r"\%")


def test_credit_spread_explains_the_gap_to_the_index_yields():
    inp = _monthly_inputs()
    day = pd.Timestamp("2026-12-01")
    inp.income.update({"HYG": pd.Series([0.0607], [day]), "LQD": pd.Series([0.0478], [day])})
    eom = pd.date_range("2023-12-31", "2026-12-31", freq="ME")
    inp.levels.update({"hy_ey": pd.Series(0.0842, eom), "ig_ey": pd.Series(0.0598, eom),
                       "hy_oas": pd.Series(0.0351, eom), "ig_oas": pd.Series(0.0095, eom)})
    v = prv.BY_ID["hy_vs_ig"]
    value = {"raw": 0.0607 - 0.0478, "as_of": "2026-12-31", "from": "2008-04-30", "z": -1.16}
    s = prv.view_spread(v, value, prv.view_levels(v, inp), inp, min_months=60)
    assert s["label"] == "dist. yield gap" and s["as_of"] == "2026-12-01"
    assert s["calc"] == [r"\Delta DY = 6.07\% - 4.78\% = +1.29\%"]
    why = s["why"]["text"]
    assert "8.42% - 5.98% = +2.44%" in why and "256 bp" in why
    assert "shrinks from 2.44% to 1.29%" in why and "37 months against the 60" in why


def test_breakeven_spread_names_a_newer_print():
    inp = _monthly_inputs()
    d1, d2 = pd.Timestamp("2026-12-01"), pd.Timestamp("2026-12-02")
    inp.levels.update({"t10yie": pd.Series([0.0218, 0.0216], [d1, d2]),
                       "dgs10": pd.Series([0.0506], [d1]), "dfii10": pd.Series([0.0288], [d1])})
    v = prv.BY_ID["tips_vs_nominal"]
    value = {"raw": -0.0216, "as_of": "2026-12-31", "from": "2003-01-31", "z": -0.12}
    s = prv.view_spread(v, value, prv.view_levels(v, inp), inp)
    assert s["value"] == pytest.approx(0.0216)
    assert s["calc"][1].startswith(r"y_{10} - r_{10} = 5.06\% - 2.88\% = 2.18\%")
    assert "newer than the last pair of yields" in s["why"]["text"]
    # On a day with all three, one line: the breakeven is the subtraction.
    inp.levels["t10yie"] = pd.Series([0.0218], [d1])
    s = prv.view_spread(v, {**value, "raw": -0.0218}, prv.view_levels(v, inp), inp)
    assert s["calc"] == [r"\pi^{\mathrm{BE}}_{10} = 5.06\% - 2.88\% = 2.18\%"]


def test_spread_without_inputs_keeps_its_note():
    v = prv.BY_ID["duration"]
    value = {"raw": 0.0094, "as_of": "2026-10-31", "from": "2000-01-31", "z": 0.9, "how": "ACM"}
    s = prv.view_spread(v, value, [])
    assert s == {"label": "term premium", "value": 0.0094, "note": "ACM"}
