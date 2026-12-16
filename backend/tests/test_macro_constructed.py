"""The Macro page's constructed series: each step on data shaped like its source,
and the Japanese breakeven against the Ministry of Finance's published figures."""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from backend.core import term_premium as tp
from backend.pipeline import macro as mh
from backend.pipeline import macro_constructed as mcon

# Rows as JSDA published them (S260401.csv, S250401.csv; the quotes of the
# previous business day), decoded from cp932.
S_2026_03_31 = "\r\n".join([
    '20260401,02,003780067,"長期国債 378",20350320,1.4,2.253,93.10,0.01,"03/09","20",0,0,0,2.330,93.10,'
    '2.330,93.10,2.330," ",9,2.253,0.01,2.253,0.01,2.253,2.330,93.10,0.01',
    '20260401,02,000040037,"長期国債 WI-04",20360320,99.999,2.360,999.99,999.99,"-----","--",0,0,0,'
    '999.999,999.99,999.999,999.99,999.999," ",5,2.360,999.99,2.360,999.99,2.360,999.999,999.99,999.99',
    '20260401,02,000010058,"GX長期国債1",20331220,0.7,2.130,89.86,0.01,"06/12","20",0,0,0,2.240,89.86,'
    '2.240,89.86,2.240," ",9,2.130,0.00,2.130,0.07,2.130,2.240,89.86,0.01',
    '20260401,05,000300083,"物価連動国債 30",20350310,99.999,999.999,95.55,-0.20,"03/09","10",0,0,0,'
    '999.999,95.55,999.999,95.55,999.999," ",5,999.999,-0.20,999.999,-0.20,999.999,999.999,95.55,-0.20',
]) + "\r\n"
S_2025_03_31 = "\r\n".join([
    '20250401,02,003740067,"長期国債 374",20340320,0.8,1.387,95.06,0.49,"03/09","20",0,0,0,1.420,95.06,'
    '1.420,95.06,1.420," ",9,1.387,0.49,1.387,0.49,1.387,1.420,95.06,0.49',
    '20250401,05,000290083,"物価連動国債 29",20340310,99.999,999.999,101.35,0.50,"03/09","10",0,0,0,'
    '999.999,101.35,999.999,101.35,999.999," ",5,999.999,0.50,999.999,0.50,999.999,999.999,101.35,0.50',
]) + "\r\n"


def test_quote_date_is_the_weekday_before_the_file_date():
    assert mcon.quote_date(date(2026, 4, 1)) == date(2026, 3, 31)     # Wednesday -> Tuesday
    assert mcon.quote_date(date(2026, 12, 14)) == date(2026, 12, 11)  # Monday -> Friday


def test_month_end_files_take_each_months_last_quotes():
    html = " ".join(f'<a href="./files/2026/{m:02d}/S{f}.csv">' for m, f in (
        (2, "260227"), (3, "260302"), (3, "260331"), (4, "260401"), (4, "260402")))
    picked = mcon.month_end_files(mcon.jsda_links(html), "S")
    # The 1 April file carries 31 March's quotes, so it is March's month-end.
    assert picked[date(2026, 3, 1)] == (date(2026, 3, 31), "files/2026/04/S260401.csv")
    assert picked[date(2026, 2, 1)] == (date(2026, 2, 27), "files/2026/03/S260302.csv")
    assert picked[date(2026, 4, 1)][0] == date(2026, 4, 1)
    assert mcon.month_end_files(mcon.jsda_links(html), "S", since=date(2026, 4, 1)).keys() == {date(2026, 4, 1)}


def test_the_price_file_gives_jgbi_prices_and_plain_10y_yields_only():
    jgbi, jgb10 = mcon.parse_jsda_prices(S_2026_03_31)
    assert jgbi == {30: 95.55}
    # The when-issued and GX lines are not 10y JGBs of a March cohort.
    assert jgb10 == {date(2035, 3, 20): 2.253}


@pytest.mark.parametrize("text, settle, mof_real, mof_bei", [
    (S_2026_03_31, date(2026, 3, 31), 0.514, 1.740),
    (S_2025_03_31, date(2025, 3, 31), None, 1.530),
])
def test_japan_real_yield_and_breakeven_match_the_ministry_of_finance(text, settle, mof_real, mof_bei):
    """The MoF's Debt Management Reports (data Japan Bond Trading) give 0.514%
    real and 1.740% breakeven for 31 March 2026, 1.530% breakeven for 31 March
    2025. Built from JSDA prices, within half a basis point."""
    prices, jgb10 = mcon.parse_jsda_prices(text)
    real, bei, issue, nominal = mcon.jp_real_and_breakeven(prices, jgb10, settle)
    assert nominal.startswith("10y JGB maturing")
    if mof_real is not None:
        assert real == pytest.approx(mof_real, abs=0.005)
    assert bei == pytest.approx(mof_bei, abs=0.005)


def test_without_a_matching_10y_jgb_the_par_curve_stands_in():
    prices, _ = mcon.parse_jsda_prices(S_2026_03_31)
    par = pd.Series({8: 2.139, 9: 2.257, 10: 2.366})
    real, bei, issue, nominal = mcon.jp_real_and_breakeven(prices, {}, date(2026, 3, 31), par)
    assert issue == 30 and nominal.startswith("MoF par")
    assert bei == pytest.approx(2.139 + 0.94 * 0.118 - real, abs=0.002)
    assert mcon.jp_real_and_breakeven(prices, {}, date(2026, 3, 31)) is None


def test_the_longest_jgbi_with_a_known_coupon_is_read_and_newer_ones_reported():
    prices = {29: 101.0, 30: 96.0, 99: 100.0}
    real, _, issue, _ = mcon.jp_real_and_breakeven(prices, {date(2035, 3, 20): 2.2}, date(2026, 3, 31))
    assert issue == 30
    assert mcon.unknown_jgbi(prices) == [99]
    assert mcon.jp_real_and_breakeven({17: 100.0}, {}, date(2016, 3, 31)) is None


def test_a_real_yield_at_par_is_the_coupon():
    y = mcon.jgbi_real_yield(100.0, 0.6, date(2026, 3, 10), date(2036, 3, 10))
    assert y == pytest.approx(0.6, abs=1e-6)


RATING_ROWS = "\r".join([
    '20261215,1,"格付投資情報センター",01,"AAA   ",1.941,0.114,20,112,"AA    ",2.000,0.168,344,1944,'
    '"A     ",2.134,0.247,399,2251,"BBB   ",2.702,0.513,26,138,"BB    ",,,,,"B     ",,,,,"      ",,,,',
    '20261215,1,"格付投資情報センター",02,"AAA   ",2.090,0.046,7,37,"AA    ",2.175,0.118,192,1073,'
    '"A     ",2.326,0.177,238,1303,"BBB   ",2.866,0.543,17,88,"BB    ",,,,,"B     ",,,,,"      ",,,,',
    '20261215,3,"日本格付研究所",01,"AAA   ",1.901,0.134,68,372,"AA    ",2.078,0.203,404,2306,'
    '"A     ",2.305,0.445,246,1343,"BBB   ",2.992,0.392,20,104,"BB    ",8.630,1.205,1,6,"B     ",,,,,"      ",,,,',
]) + "\r"


def test_bbb_spread_is_issue_weighted_over_the_par_curve_for_one_agency():
    matrix = mcon.parse_rating_matrix(RATING_ROWS)
    assert {r["agency"] for r in matrix} == {"1", "3"}
    par = pd.Series({1: 1.72, 2: 1.80, 3: 1.88})
    spread, issues = mcon.bbb_spread(matrix, par)
    assert issues == 43
    assert spread == pytest.approx(((2.702 - 1.72) * 26 + (2.866 - 1.80) * 17) / 43)
    assert mcon.bbb_spread(matrix, par, min_issues=50) is None


def test_the_older_rating_matrix_layout_reads_the_same():
    """Before about 2016 each row runs to 54 fields and the agency is '001'."""
    old = ('20100104,001,"格付投資情報センター                    ",01,"AAA   ",0.335,0.024,2,11,'
           '"AA    ",0.356,0.349,141,769,"A     ",1.26,1.263,165,706,"BBB   ",3.376,4.606,56,195,'
           '"BB    ",98.923,40.946,1,3,"B     ",,,,,"CCC   ",,,,' + "," * 20 + "\r")
    matrix = mcon.parse_rating_matrix(old)
    bbb = [r for r in matrix if r["rating"] == "BBB"]
    assert bbb == [{"agency": "1", "years": 1, "rating": "BBB", "yield": 3.376, "issues": 56}]
    assert mcon.bbb_spread(matrix, pd.Series({1: 0.15}))[0] == pytest.approx(3.226)


def test_em_median_needs_six_of_seven_members():
    idx = pd.to_datetime(["2026-08-01", "2026-09-01", "2026-10-01"])
    p = pd.DataFrame({c: [100.0 + k, 100.0 + k, 100.0 + k] for k, c in enumerate(mcon.EM_OECD)}, index=idx)
    p.loc["2026-10-01", ["IND", "BRA", "ZAF"]] = np.nan          # only four reported
    p.loc["2026-09-01", "IND"] = np.nan                         # six reported
    out = dict(mcon.em_median(p))
    assert out[date(2026, 8, 1)] == 103.0
    assert date(2026, 9, 1) in out and date(2026, 10, 1) not in out


def test_bundesbank_and_stoxx_files():
    bbk = ('"",BBSEI.M.ERZ.GVB.DE._Z.R10XX,BBSEI.M.ERZ.GVB.DE._Z.R10XX_FLAGS\n'
           'unit,%,\nlast update,2026-11-17 10:26:56,\n2026-10,1.272,\n2026-11,1.164,\n2026-12,.,\n')
    assert mcon.parse_bbk_csv(bbk) == [(date(2026, 10, 1), 1.272), (date(2026, 11, 1), 1.164)]
    stoxx = "Date;Symbol;Indexvalue\n14.12.2026;V2TX;18.4201\n15.12.2026;V2TX;20.0007\n"
    assert mcon.parse_stoxx(stoxx) == [(date(2026, 12, 14), 18.4201), (date(2026, 12, 15), 20.0007)]
    with pytest.raises(ValueError):
        mcon.parse_stoxx("Date;Symbol;Indexvalue\n")


def test_mof_par_file_and_the_curve_on_a_day():
    text = ("Interest Rate,,,,,,,,,,,,,,,(Unit : %)\n"
            "Date,1Y,2Y,3Y,4Y,5Y,6Y,7Y,8Y,9Y,10Y,15Y,20Y,25Y,30Y,40Y\n"
            "2026/12/14,0.9,1.0,1.1,1.2,1.3,1.4,1.5,1.6,1.7,1.8,2.5,2.8,3.0,3.1,3.2\n"
            "2026/12/15,0.95,1.05,-,1.25,1.35,1.45,1.55,1.65,1.75,1.85,2.5,2.8,3.0,3.1,3.2\n")
    par = mcon.parse_mof_par(text)
    row = mcon.par_on(par, date(2026, 12, 16))            # the last day on or before
    assert row[1] == 0.95 and np.isnan(row[3])
    assert mcon.par_at(row, 2.5) == pytest.approx(1.05 + 0.25 * (1.25 - 1.05))   # skips the missing 3y


def test_term_premium_fits_the_curve_it_was_estimated_on():
    """On a curve that moves through time, the model's fitted 10y yield stays
    within a few basis points of the observed one, and the premium is the
    fitted less the risk-neutral yield."""
    rng = np.random.default_rng(0)
    n = 240
    level = 3 + np.cumsum(rng.normal(0, 0.15, n))
    slope = -1.5 + np.cumsum(rng.normal(0, 0.1, n)) * 0.5
    curv = np.cumsum(rng.normal(0, 0.1, n)) * 0.3
    params = pd.DataFrame({"b0": level, "b1": slope, "b2": curv, "b3": 0.5 * curv,
                           "t1": 1.5, "t2": 8.0},
                          index=pd.period_range("2005-01", periods=n, freq="M"))
    out = tp.estimate(tp.curve(params))
    assert (out.fitted - out.observed).abs().max() < 0.05
    assert np.allclose(out.term_premium, out.fitted - out.risk_neutral)
    with pytest.raises(ValueError):
        tp.estimate(tp.curve(params.iloc[:24]))


def test_constructed_tiles_say_so_and_name_their_parts():
    """The popout marks each built series constructed and gives its formula;
    surveys standing in for a market measure are published and say they are
    surveys."""
    from backend.pipeline import macro_docs as md
    by_id = {v.id: v for v in mh._var_list(True)}
    built = {"jp_breakeven_10y", "jp_real_10y", "jp_bbb_spread", "eu_term_premium", "em_bus_conf",
             "em_cons_conf"}
    for var_id in built:
        assert md.DOCS[var_id][0] == "constructed", var_id
        assert "constructed" in by_id[var_id].label and by_id[var_id].source.startswith("Constructed:")
    for var_id in ("eu_infl_exp_lt", "eu_real_10y"):
        kind, about, _ = md.DOCS[var_id]
        assert kind == "published" and "survey" in about.lower(), var_id
    # The worked checks in the text are the code's own numbers.
    real = mcon.jgbi_real_yield(95.55, 0.005, date(2026, 3, 31), date(2035, 3, 10))
    assert f"{real:.3f}%" in md.JGBI_REAL and f"{2.253 - real:.3f}%" in md.DOCS["jp_breakeven_10y"][2]
    real29 = mcon.jgbi_real_yield(101.35, 0.005, date(2025, 3, 31), date(2034, 3, 10))
    assert f"{real29:.3f}%" in md.DOCS["jp_breakeven_10y"][2]
    assert f"{1.387 - real29:.3f}%" in md.DOCS["jp_breakeven_10y"][2]
    spreads, n = [0.98, 1.05, 0.95, 0.88, 0.74], [26, 17, 4, 9, 1]
    assert f"{sum(s * k for s, k in zip(spreads, n)) / sum(n):.2f} points over {sum(n)}" in md.DOCS["jp_bbb_spread"][2]
