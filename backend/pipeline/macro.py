"""Return Forecasts > Macro: the macro variables, by region, and the history a
relative-value run stores beside its scores.

Four regions - the United States, the euro area, Japan, emerging markets - each
read in the same five themes, as far as the data reaches:

  inflation    consumer prices year on year (headline and core), producer prices
               where a source has them, the US breakeven and the scorecard's
               inflation momentum
  growth       activity and labour: the Chicago Fed index, industrial production,
               payrolls, unemployment, real GDP, Japan's coincident index and
               consumer confidence, EM exports
  conditions   stress and the currency: the NFCI, the St. Louis Fed index and the
               VIX, the ECB's CISS, a Japanese stress index, each currency's
               twelve-month move against the dollar, EM dollar-bond returns
  rates        the policy rate, the 2y and 10y yield and the curve between them;
               the US real yield and term premium; the EM policy rate, long-term
               yield and dollar-bond yield
  equity       the regional fund's twelve-month return, drawdown and realised
               volatility, and its valuation (Shiller's or Barclays' CAPE)

Beside them, each scorecard view's value and carry inputs - the same series the
run z-scored - and the correlation of every one with every variable of each
region, in levels and in twelve-month changes, with the band of
backend/core/macro.py.

Where the data stops, the page says so rather than substituting (GAPS, and
each tile's own last month). Emerging markets are the Dallas Fed's aggregates
(Database of Global Economic Indicators), PPP GDP weighted like the EM GDP: FRED
carries only its GDP and exports, and FRED's OECD and China price feeds stopped
in 2024-25.

Timing. The macro releases (seed.MACRO_LEVELS) are stored revised and dated by
the period they describe, so a CPI print sits in the month it measures, not the
one it was published in. That suits a page that describes history; it would
leak hindsight into anything that traded on it, and nothing does: the
scorecard's macro signal keeps the NFCI first releases and the breakeven. FRED's
series come through ingest_fred. The Dallas Fed's, the ECB's euro-area GDP and
unemployment, Japanese CPI and the coincident index come from their publishers
through ingest_macro. The rest of the euro-area and Japanese series (the ECB's
curve, CISS and deposit rate; the BOJ's and the Ministry of Finance's rates; the
Japanese stress index) are the AI_Analyst warehouse's and are only as current as
its last run. Each tile shows its own last month.

Built inside relative_value.run, so the page shows the same run - the same
assumptions, the same month - as the scorecard.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from backend.core import macro as mc

START = "2000-01-31"

# Level series this module reads beyond the scorecard's own, merged into
# relative_value.LEVELS so one load reads both. name -> (series, stored in percent)
SERIES: dict[str, tuple[str, bool]] = {
    # United States
    "dgs2": ("FRED:DGS2", True), "dgs3mo": ("FRED:DGS3MO", True),
    "stlfsi": ("FRED:STLFSI4", False),
    "cpi": ("FRED:CPIAUCSL", False), "core_cpi": ("FRED:CPILFESL", False),
    "cfnai": ("FRED:CFNAIMA3", False), "indpro": ("FRED:INDPRO", False),
    "payems": ("FRED:PAYEMS", False), "unrate": ("FRED:UNRATE", True),
    "us_gdp": ("FRED:GDPC1", False),
    # Euro area
    "ea_hicp": ("FRED:CP0000EZCCM086NEST", False),
    "ea_core_hicp": ("FRED:00XEFDEZCCM086NEST", False),
    "ea_unrate": ("ECB:UNRATE_EA21", True),
    "ea_gdp_yoy": ("ECB:REAL_GDP_YOY_EA21", True),
    "ciss": ("ECB:CISS_EA_NEW", False),
    "bund2": ("ECB:BUND_2Y", True), "bund10": ("ECB:BUND_10Y", True),
    "usd_per_eur": ("FRED:DEXUSEU", False),
    # Japan
    "jp_cpi": ("STATJP:CPI_ALL", False),
    "jp_core_cpi": ("STATJP:CPI_EX_FRESH_ENERGY", False),
    "jp_cgpi": ("BOJ:CGPI_ALL", False),
    "jp_unrate": ("FRED:LRHUTTTTJPM156S", True),
    "jp_ip_yoy": ("FRED:JPNPRINTO01GYSAM", True),
    "jp_gdp": ("FRED:JPNRGDPEXP", False),
    "jp_ci": ("ESRI:CI_COINCIDENT", False),
    "jp_conf": ("FRED:CSCICP02JPM460S", False),
    "jp_fsi": ("COMPUTE:JP_FSI", False),
    "jgb2": ("MOF_JP:JGB_2Y", True), "jgb10": ("MOF_JP:JGB_10Y", True),
    "jpy_per_usd": ("FRED:DEXJPUS", False),
    # Emerging markets
    "em_usd": ("FRED:DTWEXEMEGS", False),
    "em_gdp": ("DGEI:EM_GDP", False),
    "em_exports": ("DGEI:EM_EXPORTS", False),
    "em_cpi": ("DGEI:EM_CPI", False),
    "em_core_cpi": ("DGEI:EM_CORE_CPI", False),
    "em_ppi": ("DGEI:EM_PPI", False),
    "em_ip": ("DGEI:EM_IP", False),
    "em_unrate": ("DGEI:EM_UNRATE", True),
    "em_policy": ("DGEI:EM_POLICY_RATE", True),
    "em_lt": ("DGEI:EM_LT_RATE", True),
    # Stand-ins and constructions for gaps (ingest_macro, macro_constructed).
    "ea_spf_lt": ("ECB:SPF_HICP_LT", True),
    "de_real_exp": ("BBK:DE_REAL_10Y_EXP", True),
    "v2tx": ("STOXX:V2TX", False),
    "em_cci": ("OECD:EM_CCI_MEDIAN", False),
    "em_bci": ("OECD:EM_BCI_MEDIAN", False),
    "jp_real10": ("JSDA:JGBI_REAL_10Y", True),
    "jp_bei10": ("JSDA:JP_BEI_10Y", True),
    "jp_bbb": ("JSDA:JP_BBB_SPREAD", True),
    "ea_tp10": ("ACM:EA_AAA_TP10", True),
}

# The emerging markets with a Barclays CAPE since 2004, the six whose median is
# the EM valuation: a constant set, so the median does not jump when a market
# joins (Brazil's starts in 2011, and Russia's stops in 2022).
EM_CAPE = ("China", "India", "Korea", "Taiwan", "Mexico", "South Africa")

REGIONS: tuple[tuple[str, str, str], ...] = (
    ("us", "United States", "FRED, Shiller and the scorecard's own macro inputs"),
    ("eu", "Euro area", "Eurostat via FRED and the ECB Data Portal, the ECB via the warehouse, the "
                        "Bundesbank, STOXX, VGK, Barclays"),
    ("jp", "Japan", "Statistics Bureau (DBnomics), Cabinet Office, BOJ and Ministry of Finance via the "
                    "warehouse, JSDA, FRED, EWJ, Barclays"),
    ("em", "Emerging markets", "Dallas Fed DGEI, the OECD, the Fed's EM dollar index via FRED, EEM, EMB, "
                               "Barclays"),
)

THEMES: tuple[tuple[str, str, str], ...] = (
    ("inflation", "Inflation", "Consumer and producer prices, and what markets expect"),
    ("growth", "Growth", "Output, labour and activity"),
    ("conditions", "Financial conditions", "Stress, funding and the currency"),
    ("rates", "Interest rates", "The policy rate, the curve and its premium"),
    ("equity", "Equity market", "The regional index: return, drawdown, volatility, valuation"),
)

# Themes a region has no current series for, and why. Shown only while the theme
# has no variable at all; none is empty since the Dallas Fed's EM prices (2026-12).
GAPS: dict[tuple[str, str], str] = {}


@dataclass(frozen=True)
class Var:
    id: str
    region: str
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
    warehouse = " (AI_Analyst warehouse)"
    dgei = "Dallas Fed DGEI, PPP GDP weights"
    return [
        # --- United States ---------------------------------------------------
        Var("cpi_yoy", "us", "inflation", "CPI inflation, y/y", "CPI y/y", "pct", cpi_src,
            "Twelve-month change in the consumer price index."),
        Var("core_cpi_yoy", "us", "inflation", "Core CPI inflation, y/y", "Core CPI", "pct",
            "BLS CPI less food and energy (FRED CPILFESL)",
            "Twelve-month change in CPI excluding food and energy."),
        Var("breakeven_10y", "us", "inflation", "10y breakeven inflation", "Breakeven", "pct",
            "FRED T10YIE", "The nominal 10y Treasury yield less the 10y TIPS real yield: the "
            "inflation the bond market prices, plus a risk premium."),
        Var("inflation_momentum", "us", "inflation", "Inflation momentum (scorecard)", "Infl. mom.", "z",
            "this run's macro signal", "Three-month change in the 10y breakeven, z-scored against "
            "its history: the inflation input to every view's macro signal.",
            reading="positive: inflation expectations rising"),
        # Real GDP leads each region's growth theme, as it does for the euro area
        # and EM, so the regime chart reads the same measure in every region.
        Var("gdp_yoy", "us", "growth", "Real GDP, y/y", "GDP y/y", "pct", "BEA (FRED GDPC1)",
            "Quarterly real GDP against the same quarter a year earlier, held through the quarter."),
        Var("cfnai", "us", "growth", "Chicago Fed activity index, 3m avg", "CFNAI", "index",
            "Chicago Fed (FRED CFNAIMA3)", "85 monthly indicators of production, employment, "
            "consumption and sales in one index.",
            reading="0 is trend growth; below −0.7 has marked recessions"),
        Var("indpro_yoy", "us", "growth", "Industrial production, y/y", "Ind. prod.", "pct",
            "Federal Reserve (FRED INDPRO)", "Twelve-month change in industrial output."),
        Var("payrolls_yoy", "us", "growth", "Payrolls, y/y", "Payrolls", "pct", "BLS (FRED PAYEMS)",
            "Twelve-month change in nonfarm employment."),
        Var("unrate", "us", "growth", "Unemployment rate", "Unemployment", "pct", "BLS (FRED UNRATE)",
            "Share of the labour force without a job and looking for one."),
        Var("growth_momentum", "us", "growth", "Growth momentum (scorecard)", "Growth mom.", "z",
            "this run's macro signal", "Minus the three-month change in the Chicago Fed NFCI "
            "(first releases), z-scored: the growth input to every view's macro signal. It reads "
            "financial conditions easing, not output.",
            reading="positive: conditions easing"),
        Var("nfci", "us", "conditions", "Chicago Fed NFCI", "NFCI", "index",
            "Chicago Fed, first releases (ALFRED)", "105 measures of risk, credit and leverage, "
            "scaled to average zero and unit standard deviation since 1971.",
            reading="positive: tighter than average"),
        Var("stlfsi", "us", "conditions", "St. Louis Fed stress index", "StL stress", "index",
            "FRED STLFSI4", "18 weekly rates, spreads and volatilities in one stress index.",
            reading="positive: more stress than average"),
        Var("vix", "us", "conditions", "VIX", "VIX", "index", "Cboe (FRED VIXCLS)",
            "Implied volatility of the S&P 500 over the next 30 days, month-end."),
        Var("hy_oas", "us", "conditions", "High-yield spread (OAS)", "HY OAS", "pct",
            "ICE BofA (FRED BAMLH0A0HYM2)", "Option-adjusted spread of US high yield over "
            "Treasuries. FRED serves only the last three years."),
        Var("fed_funds", "us", "rates", "Fed funds rate", "Fed funds", "pct", "FRED DFF",
            "The effective overnight policy rate, month-end."),
        Var("ust_2y", "us", "rates", "2y Treasury yield", "2y", "pct", "FRED DGS2",
            "Constant-maturity 2-year yield."),
        Var("ust_10y", "us", "rates", "10y Treasury yield", "10y", "pct", "FRED DGS10",
            "Constant-maturity 10-year yield."),
        Var("real_10y", "us", "rates", "10y real yield (TIPS)", "10y real", "pct", "FRED DFII10",
            "Yield of the 10-year inflation-protected Treasury."),
        Var("curve_10y3m", "us", "rates", "Curve, 10y − 3m", "10y−3m", "pct",
            "FRED DGS10 less DGS3MO", "The slope of the Treasury curve; inverted (negative) "
            "before most US recessions.", reading="negative: inverted"),
        Var("term_premium", "us", "rates", "ACM 10y term premium", "Term prem.", "pct",
            "New York Fed (Adrian, Crump, Moench)", "The 10y yield in excess of the short rates "
            "expected over the bond's life."),
        Var("spx_12m", "us", "equity", "S&P 500, 12-month total return", "S&P 12M", "pct",
            "SPY total return", "Compound total return over the trailing twelve months."),
        Var("spx_drawdown", "us", "equity", "S&P 500 drawdown", "Drawdown", "pct", "SPY total return",
            "Distance below the running peak of the total-return level, month-end."),
        Var("spx_vol", "us", "equity", "S&P 500 realised volatility, 3m", "Realised vol", "pct",
            "SPY daily returns", "Annualised volatility of the last 63 daily returns."),
        Var("cape", "us", "equity", "Shiller CAPE", "CAPE", "x", "Shiller, S&P 500",
            "Price over ten-year average real earnings.", licence="shiller"),
        Var("earnings_yoy", "us", "equity", "S&P 500 earnings, y/y", "EPS y/y", "pct", "Shiller, S&P 500",
            "Twelve-month change in trailing twelve-month reported earnings; Shiller's earnings "
            "run months behind his prices.", licence="shiller"),

        # --- Euro area -----------------------------------------------------------
        Var("eu_hicp_yoy", "eu", "inflation", "HICP inflation, y/y", "HICP y/y", "pct",
            "Eurostat HICP, euro area as it was each month (FRED CP0000EZCCM086NEST)",
            "Twelve-month change in the harmonised consumer price index."),
        Var("eu_core_hicp_yoy", "eu", "inflation", "Core HICP inflation, y/y", "Core HICP", "pct",
            "Eurostat (FRED 00XEFDEZCCM086NEST)",
            "Twelve-month change in HICP excluding energy, food, alcohol and tobacco."),
        Var("eu_infl_exp_lt", "eu", "inflation", "Long-term inflation expectations (ECB SPF)", "SPF long-term",
            "pct", "ECB Survey of Professional Forecasters (ECB Data Portal SPF/Q.U2.HICP.POINT.LT.Q.AVG)",
            "Forecasters' average expectation of euro-area HICP inflation about five years ahead, "
            "quarterly, held through the quarter. A survey: the euro area has no free market breakeven "
            "with history, so this stands beside the US breakeven and is not one."),
        Var("eu_gdp_yoy", "eu", "growth", "Real GDP, y/y", "GDP y/y", "pct",
            "Eurostat via the ECB Data Portal (euro area of 21)",
            "Quarterly real GDP against the same quarter a year earlier, held through the quarter; "
            "the euro area as it is now, back-calculated to 1996."),
        Var("eu_unrate", "eu", "growth", "Unemployment rate", "Unemployment", "pct",
            "Eurostat via the ECB Data Portal (euro area of 21)",
            "Euro-area unemployment rate, aged 15 to 74, seasonally adjusted."),
        Var("eu_ciss", "eu", "conditions", "ECB CISS (systemic stress)", "CISS", "index",
            "ECB" + warehouse, "Composite indicator of stress across money, bond, equity and FX "
            "markets and financial intermediaries, month-end.",
            reading="0 calm, 1 crisis; above 0.3 has marked stress episodes"),
        Var("eu_eurusd_12m", "eu", "conditions", "Euro against the dollar, 12-month change",
            "EUR/USD 12M", "pct", "Federal Reserve H.10 (FRED DEXUSEU)",
            "Twelve-month change in dollars per euro.", reading="positive: euro stronger"),
        Var("eu_vstoxx", "eu", "conditions", "VSTOXX", "VSTOXX", "index", "STOXX (VSTOXX daily history)",
            "Implied volatility of the EURO STOXX 50 over the next 30 days, month-end: the euro "
            "area's VIX."),
        Var("eu_dfr", "eu", "rates", "ECB deposit facility rate", "ECB depo", "pct",
            "ECB" + warehouse, "The ECB's policy rate since 2019's corridor, held between decisions."),
        Var("eu_2y", "eu", "rates", "AAA 2y yield", "2y AAA", "pct", "ECB AAA curve" + warehouse,
            "The ECB's fitted yield of AAA-rated euro-area government bonds at two years."),
        Var("eu_10y", "eu", "rates", "AAA 10y yield", "10y AAA", "pct", "ECB AAA curve" + warehouse,
            "The ECB's fitted AAA euro-area government yield at ten years."),
        Var("eu_curve", "eu", "rates", "Curve, 10y − 2y", "10y−2y", "pct", "ECB AAA curve" + warehouse,
            "Slope of the AAA curve.", reading="negative: inverted"),
        Var("eu_real_10y", "eu", "rates", "10y expected real yield, Germany (Bundesbank)", "10y real (exp.)",
            "pct", "Deutsche Bundesbank (BBSEI.M.ERZ.GVB.DE._Z.R10XX)",
            "The yield on 10-year Bunds less the Consensus Economics forecast of German inflation over "
            "the same ten years, as the Bundesbank computes it: an expected real yield from a survey, "
            "not a traded one like TIPS."),
        Var("eu_term_premium", "eu", "rates", "10y term premium (ACM method, constructed)", "Term prem.", "pct",
            "Constructed: the Adrian-Crump-Moench model of the New York Fed's US premium, estimated here "
            "on the ECB's AAA curve (Svensson parameters) from September 2004",
            "The AAA 10y yield in excess of the short rates the model expects over the bond's life. "
            "The level depends on the window the model is estimated over (on US data a 1990 start "
            "instead of 1961 reads about 0.7pp higher); its changes are robust."),
        Var("eu_eq_12m", "eu", "equity", "European equities, 12-month return (USD)", "VGK 12M", "pct",
            "VGK total return", "Compound total return of the FTSE Europe fund over twelve months, "
            "in dollars."),
        Var("eu_eq_drawdown", "eu", "equity", "European equities, drawdown", "Drawdown", "pct",
            "VGK total return", "Distance below the running peak, month-end."),
        Var("eu_eq_vol", "eu", "equity", "European equities, realised volatility, 3m", "Realised vol",
            "pct", "VGK daily returns", "Annualised volatility of the last 63 daily returns."),
        Var("eu_cape", "eu", "equity", "CAPE, Europe", "CAPE", "x", "Barclays, Europe",
            "Price over ten-year average real earnings.", licence="barclays"),

        # --- Japan --------------------------------------------------------------
        Var("jp_cpi_yoy", "jp", "inflation", "CPI inflation, y/y", "CPI y/y", "pct",
            "Statistics Bureau of Japan (via DBnomics)", "Twelve-month change in the national CPI."),
        Var("jp_core_cpi_yoy", "jp", "inflation", "CPI ex fresh food and energy, y/y", "Core CPI", "pct",
            "Statistics Bureau of Japan (via DBnomics)",
            "Twelve-month change in CPI excluding fresh food and energy (the BOJ's 'core-core')."),
        Var("jp_cgpi_yoy", "jp", "inflation", "Corporate goods prices, y/y", "CGPI y/y", "pct",
            "Bank of Japan" + warehouse, "Twelve-month change in the BOJ's producer price index."),
        Var("jp_breakeven_10y", "jp", "inflation", "10y breakeven inflation (constructed)", "Breakeven", "pct",
            "Constructed: the yield of the 10y JGB maturing nearest the longest inflation-indexed JGB, "
            "less that bond's real yield, both from the same day's JSDA prices (MoF coupons)",
            "The inflation the JGB market prices over about nine to ten years, plus risk and liquidity "
            "premia: inflation-indexed JGBs are about 1% of JGBs. The pairing is the Ministry of "
            "Finance's own. From 2019, the first issue whose coupon is in the data."),
        Var("jp_gdp_yoy", "jp", "growth", "Real GDP, y/y", "GDP y/y", "pct",
            "Cabinet Office (FRED JPNRGDPEXP)",
            "Quarterly real GDP against the same quarter a year earlier, held through the quarter."),
        Var("jp_ip_yoy", "jp", "growth", "Industrial production, y/y", "Ind. prod.", "pct",
            "OECD (FRED JPNPRINTO01GYSAM)", "Industrial output against the same month a year earlier."),
        Var("jp_unrate", "jp", "growth", "Unemployment rate", "Unemployment", "pct",
            "OECD (FRED LRHUTTTTJPM156S)", "Japan's unemployment rate, seasonally adjusted."),
        Var("jp_ci", "jp", "growth", "Coincident composite index", "CI coinc.", "index",
            "Cabinet Office (ESRI)", "The Cabinet Office's coincident business-cycle index, "
            "2020 = 100."),
        Var("jp_conf", "jp", "growth", "Consumer confidence", "Confidence", "index",
            "Cabinet Office via the OECD (FRED CSCICP02JPM460S)",
            "Consumer confidence index; 50 is neutral."),
        Var("jp_fsi", "jp", "conditions", "Japan financial stress index", "Stress", "index",
            "computed in the AI_Analyst warehouse", "Market stress across Japanese rates, equities "
            "and the yen, in standard units.", reading="positive: more stress than average"),
        Var("jp_usdjpy_12m", "jp", "conditions", "Yen per dollar, 12-month change", "USD/JPY 12M",
            "pct", "Federal Reserve H.10 (FRED DEXJPUS)", "Twelve-month change in yen per dollar.",
            reading="positive: yen weaker"),
        Var("jp_bbb_spread", "jp", "conditions", "Yen BBB corporate spread, 1–5y (constructed)", "BBB spread",
            "pct", "Constructed: JSDA rating matrix, R&I-rated BBB average compound yield at 1 to 5 years "
            "remaining, issue-weighted, less the Ministry of Finance's JGB par yield at each",
            "The lowest grade with a market in yen; there is no yen high-yield market to measure (one "
            "BB issue). Thin, a few dozen issues, so its make-up moves."),
        Var("jp_call", "jp", "rates", "BOJ overnight call rate", "Call rate", "pct",
            "Bank of Japan" + warehouse, "Uncollateralised overnight call rate, month-end."),
        Var("jp_2y", "jp", "rates", "JGB 2y yield", "JGB 2y", "pct", "Ministry of Finance" + warehouse,
            "Constant-maturity 2-year JGB yield."),
        Var("jp_10y", "jp", "rates", "JGB 10y yield", "JGB 10y", "pct", "Ministry of Finance" + warehouse,
            "Constant-maturity 10-year JGB yield."),
        Var("jp_curve", "jp", "rates", "Curve, 10y − 2y", "10y−2y", "pct",
            "Ministry of Finance" + warehouse, "Slope of the JGB curve.", reading="negative: inverted"),
        Var("jp_real_10y", "jp", "rates", "10y real yield (JGBi, constructed)", "10y real", "pct",
            "Constructed: real compound yield of the longest inflation-indexed JGB from its JSDA average "
            "price and its Ministry of Finance coupon",
            "A traded real yield, like TIPS, at the bond's own maturity of about nine to ten years. "
            "From 2019."),
        Var("jp_eq_12m", "jp", "equity", "Japanese equities, 12-month return (USD)", "EWJ 12M", "pct",
            "EWJ total return", "Compound total return of the MSCI Japan fund over twelve months, "
            "in dollars."),
        Var("jp_eq_drawdown", "jp", "equity", "Japanese equities, drawdown", "Drawdown", "pct",
            "EWJ total return", "Distance below the running peak, month-end."),
        Var("jp_eq_vol", "jp", "equity", "Japanese equities, realised volatility, 3m", "Realised vol",
            "pct", "EWJ daily returns", "Annualised volatility of the last 63 daily returns."),
        Var("jp_cape", "jp", "equity", "CAPE, Japan", "CAPE", "x", "Barclays, Japan",
            "Price over ten-year average real earnings.", licence="barclays"),

        # --- Emerging markets -----------------------------------------------------
        # The Dallas Fed's aggregates over the emerging economies of its 40, with
        # PPP GDP weights unless said: an average, so a few high-inflation or
        # high-rate economies move it more than a median would.
        Var("em_cpi_yoy", "em", "inflation", "CPI inflation, y/y", "CPI y/y", "pct",
            dgei, "Twelve-month change in emerging-market consumer prices, aggregated with PPP GDP "
            "weights."),
        Var("em_core_cpi_yoy", "em", "inflation", "Core CPI inflation, y/y", "Core CPI",
            "pct", dgei, "Twelve-month change in emerging-market consumer prices excluding food and "
            "energy, PPP GDP weights. From 2006."),
        Var("em_ppi_yoy", "em", "inflation", "Producer prices, y/y", "PPI y/y", "pct",
            dgei, "Twelve-month change in producer or wholesale prices, as each country publishes "
            "them, PPP GDP weights."),
        Var("em_gdp_yoy", "em", "growth", "Real GDP, y/y", "GDP y/y", "pct",
            dgei, "Emerging-market real GDP aggregated with PPP GDP weights, against the same quarter "
            "a year earlier, held through the quarter."),
        Var("em_ip_yoy", "em", "growth", "Industrial production, y/y", "Ind. prod.", "pct",
            dgei, "Twelve-month change in emerging-market industrial output, PPP GDP weights."),
        Var("em_unrate", "em", "growth", "Unemployment rate", "Unemployment", "pct",
            dgei, "Unemployment rates as each country defines them, aggregated with PPP GDP weights. "
            "India's monthly rate before its monthly survey is the Dallas Fed's estimate. From 2004."),
        Var("em_exports_yoy", "em", "growth", "Real merchandise exports, y/y", "Exports y/y", "pct",
            "Dallas Fed DGEI, nominal GDP weights", "Emerging-market merchandise exports in US dollars "
            "deflated by the US CPI, aggregated with nominal GDP weights, against a year earlier."),
        Var("em_bus_conf", "em", "growth", "Business confidence, median of seven EMs (constructed)",
            "Bus. conf.", "index", "Constructed: median of the OECD's amplitude-adjusted business "
            "confidence for China, India, Brazil, Indonesia, Mexico, Turkey and South Africa",
            "Manufacturers' survey balances, each scaled by the OECD to its own long-run average of "
            "100 so that countries compare. A month is shown once six of the seven have reported. A "
            "survey, not a measure of output.",
            reading="above 100: better than each country's long-run average"),
        Var("em_cons_conf", "em", "growth", "Consumer confidence, median of seven EMs (constructed)",
            "Confidence", "index", "Constructed: median of the OECD's amplitude-adjusted consumer "
            "confidence for China, India, Brazil, Indonesia, Mexico, Turkey and South Africa",
            "Households' survey balances, each scaled by the OECD to its own long-run average of 100. "
            "A month is shown once six of the seven have reported.",
            reading="above 100: better than each country's long-run average"),
        Var("em_usd_12m", "em", "conditions", "Dollar against EM currencies, 12-month change",
            "USD vs EM", "pct", "Federal Reserve (FRED DTWEXEMEGS)",
            "Twelve-month change in the Fed's nominal EM-economies dollar index.",
            reading="positive: dollar stronger, EM currencies weaker"),
        Var("em_bond_12m", "em", "conditions", "EM dollar bonds, 12-month return", "EMB 12M", "pct",
            "EMB total return", "Compound total return of the EM dollar sovereign bond fund over "
            "twelve months: spread moves and Treasury moves together."),
        Var("em_policy", "em", "rates", "Policy rate", "Policy rate", "pct", dgei,
            "Central-bank policy rates, month-end, aggregated with PPP GDP weights."),
        Var("em_10y", "em", "rates", "Long-term government yield", "Long yield", "pct",
            dgei, "Local-currency long-term government bond yields, aggregated with PPP GDP weights. "
            "From 2006."),
        Var("em_bond_yield", "em", "rates", "EM dollar-bond distribution yield", "EMB yield", "pct",
            "EMB distributions", "Trailing twelve-month distributions over price; no EM sovereign "
            "yield index older than three years is in the database."),
        Var("em_eq_12m", "em", "equity", "EM equities, 12-month return (USD)", "EEM 12M", "pct",
            "EEM total return", "Compound total return of the MSCI EM fund over twelve months."),
        Var("em_eq_drawdown", "em", "equity", "EM equities, drawdown", "Drawdown", "pct",
            "EEM total return", "Distance below the running peak, month-end."),
        Var("em_eq_vol", "em", "equity", "EM equities, realised volatility, 3m", "Realised vol", "pct",
            "EEM daily returns", "Annualised volatility of the last 63 daily returns."),
        Var("em_dist_yield", "em", "equity", "EM equity distribution yield", "EEM yield", "pct",
            "EEM distributions", "Trailing twelve-month distributions over price: the EM valuation "
            "the scorecard ranks."),
        Var("em_cape", "em", "equity", "CAPE, median of six EMs", "CAPE", "x",
            "Barclays: " + ", ".join(EM_CAPE), "The median of six markets' CAPEs, a constant set "
            "since 2004.", licence="barclays"),
    ]


def _step(s: pd.Series | None, today: pd.Timestamp | None = None) -> pd.Series:
    """A policy rate stored only on the days it changed, as a month-end series:
    each month to the current one holds the last rate set, so a month without a
    decision is not a gap. history() cuts it to the page's span."""
    if s is None:
        return pd.Series(dtype=float)
    s = pd.Series(s, dtype=float).dropna()
    if s.empty:
        return s
    m = mc.monthly(s)
    to = (today or pd.Timestamp.today()).normalize() + pd.offsets.MonthEnd(0)
    return m.reindex(pd.date_range(m.index[0], max(to, m.index[-1]), freq="ME")).ffill()


def _quarterly(s: pd.Series) -> pd.Series:
    """A quarterly reading held for the two months after it, so it draws as a line.
    The latest quarter too: its index is carried two months past the reading, or
    the newest GDP would stand in its quarter's first month only and the regime
    map would end there, two months short of the quarter it describes."""
    m = mc.monthly(s)
    if m.empty:
        return m
    m = m.reindex(pd.date_range(m.index[0], m.index[-1] + pd.offsets.MonthEnd(2), freq="ME"))
    return m.ffill(limit=2).dropna()


def _cape_median(cape: dict[str, pd.Series]) -> pd.Series:
    cols = {c: mc.monthly(cape.get(c)) for c in EM_CAPE}
    if any(v.empty for v in cols.values()):
        return pd.Series(dtype=float)
    return pd.concat(cols, axis=1).dropna().median(axis=1)


def variables(levels: dict[str, pd.Series], shiller: pd.DataFrame | None,
              rets: dict[str, pd.Series] | pd.Series | None, regime_z: dict[str, pd.Series],
              income: dict[str, pd.Series] | None = None,
              cape: dict[str, pd.Series] | None = None) -> list[tuple[Var, pd.Series]]:
    """Every macro variable as (definition, monthly series), from the inputs a
    relative-value run has already read. A series the database does not hold
    comes back empty; history() lists it as missing rather than dropping it
    silently.

    `rets` is the run's daily log total returns by fund; a bare series is read
    as SPY's, as before the regions."""
    lv = lambda k: levels.get(k, pd.Series(dtype=float))
    sh = shiller if shiller is not None else pd.DataFrame()
    shc = lambda c: sh[c] if c in sh else pd.Series(dtype=float)
    if isinstance(rets, pd.Series):
        rets = {"SPY": rets}
    rets = rets or {}
    income = income or {}
    cape = cape or {}
    fund = lambda t: rets.get(t)

    fred_cpi = not lv("cpi").dropna().empty
    cpi_yoy = mc.yoy(lv("cpi")) if fred_cpi else mc.yoy(shc("cpi"))
    build = {
        # United States
        "cpi_yoy": cpi_yoy,
        "core_cpi_yoy": mc.yoy(lv("core_cpi")),
        "breakeven_10y": mc.monthly(lv("t10yie")),
        "inflation_momentum": mc.monthly(regime_z.get("inflation")),
        "gdp_yoy": _quarterly(mc.yoy(lv("us_gdp"))),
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
        "spx_12m": mc.trailing_return(fund("SPY"), 12),
        "spx_drawdown": mc.drawdown(fund("SPY")),
        "spx_vol": mc.realised_vol(fund("SPY"), 63),
        "cape": mc.monthly(shc("cape")),
        "earnings_yoy": mc.yoy(shc("earnings")),
        # Euro area
        "eu_hicp_yoy": mc.yoy(lv("ea_hicp")),
        "eu_core_hicp_yoy": mc.yoy(lv("ea_core_hicp")),
        "eu_gdp_yoy": _quarterly(lv("ea_gdp_yoy")),
        "eu_unrate": mc.monthly(lv("ea_unrate")),
        "eu_ciss": mc.monthly(lv("ciss")),
        "eu_eurusd_12m": mc.yoy(lv("usd_per_eur")),
        "eu_dfr": _step(lv("ecb")),
        "eu_2y": mc.monthly(lv("bund2")),
        "eu_10y": mc.monthly(lv("bund10")),
        "eu_curve": (mc.monthly(lv("bund10")) - mc.monthly(lv("bund2"))).dropna(),
        "eu_infl_exp_lt": _quarterly(lv("ea_spf_lt")),
        "eu_vstoxx": mc.monthly(lv("v2tx")),
        "eu_real_10y": mc.monthly(lv("de_real_exp")),
        "eu_term_premium": mc.monthly(lv("ea_tp10")),
        "eu_eq_12m": mc.trailing_return(fund("VGK"), 12),
        "eu_eq_drawdown": mc.drawdown(fund("VGK")),
        "eu_eq_vol": mc.realised_vol(fund("VGK"), 63),
        "eu_cape": mc.monthly(cape.get("Europe")),
        # Japan
        "jp_cpi_yoy": mc.yoy(lv("jp_cpi")),
        "jp_core_cpi_yoy": mc.yoy(lv("jp_core_cpi")),
        "jp_cgpi_yoy": mc.yoy(lv("jp_cgpi")),
        "jp_gdp_yoy": _quarterly(mc.yoy(lv("jp_gdp"))),
        "jp_ip_yoy": mc.monthly(lv("jp_ip_yoy")),
        "jp_unrate": mc.monthly(lv("jp_unrate")),
        "jp_ci": mc.monthly(lv("jp_ci")),
        "jp_conf": mc.monthly(lv("jp_conf")),
        "jp_fsi": mc.monthly(lv("jp_fsi")),
        "jp_usdjpy_12m": mc.yoy(lv("jpy_per_usd")),
        "jp_call": mc.monthly(lv("boj")),
        "jp_2y": mc.monthly(lv("jgb2")),
        "jp_10y": mc.monthly(lv("jgb10")),
        "jp_curve": (mc.monthly(lv("jgb10")) - mc.monthly(lv("jgb2"))).dropna(),
        "jp_breakeven_10y": mc.monthly(lv("jp_bei10")),
        "jp_bbb_spread": mc.monthly(lv("jp_bbb")),
        "jp_real_10y": mc.monthly(lv("jp_real10")),
        "jp_eq_12m": mc.trailing_return(fund("EWJ"), 12),
        "jp_eq_drawdown": mc.drawdown(fund("EWJ")),
        "jp_eq_vol": mc.realised_vol(fund("EWJ"), 63),
        "jp_cape": mc.monthly(cape.get("Japan")),
        # Emerging markets
        "em_cpi_yoy": mc.yoy(lv("em_cpi")),
        "em_core_cpi_yoy": mc.yoy(lv("em_core_cpi")),
        "em_ppi_yoy": mc.yoy(lv("em_ppi")),
        "em_gdp_yoy": _quarterly(mc.yoy(lv("em_gdp"))),
        "em_ip_yoy": mc.yoy(lv("em_ip")),
        "em_unrate": mc.monthly(lv("em_unrate")),
        "em_exports_yoy": mc.yoy(lv("em_exports")),
        "em_bus_conf": mc.monthly(lv("em_bci")),
        "em_cons_conf": mc.monthly(lv("em_cci")),
        "em_policy": mc.monthly(lv("em_policy")),
        "em_10y": mc.monthly(lv("em_lt")),
        "em_usd_12m": mc.yoy(lv("em_usd")),
        "em_bond_12m": mc.trailing_return(fund("EMB"), 12),
        "em_bond_yield": mc.monthly(income.get("EMB")),
        "em_eq_12m": mc.trailing_return(fund("EEM"), 12),
        "em_eq_drawdown": mc.drawdown(fund("EEM")),
        "em_eq_vol": mc.realised_vol(fund("EEM"), 63),
        "em_dist_yield": mc.monthly(income.get("EEM")),
        "em_cape": _cape_median(cape),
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


def _table(rows: list[tuple[str, str, pd.Series]], cols: list[pd.Series]) -> dict:
    out = {}
    for mode, k in (("levels", None), ("changes", mc.CHANGE_MONTHS)):
        cells = [[mc.comove(raw, w, changes=k) for w in cols] for _, _, raw in rows]
        out[mode] = {
            "rho": [[None if c is None else round(c["rho"], 4) for c in r] for r in cells],
            "band": [[None if c is None else round(c["band"], 4) for c in r] for r in cells],
            "n": [[None if c is None else c["n"] for c in r] for r in cells],
            "n_eff": [[None if c is None else round(c["n_eff"], 1) for c in r] for r in cells],
        }
    return out


def history(vars_series: list[tuple[Var, pd.Series]], views: list[ViewSeries],
            end: pd.Timestamp, start: str = START) -> dict:
    """The monthly history the Macro page draws, and the correlations it tabulates.

    Every series is cut to the same month-ends from `start` to `end`, so the
    charts share an axis and a correlation is over months both series had. The
    snapshot of each variable is against that span, not all of its history.
    The correlation table is one per region: every view's value and carry
    against that region's variables.
    """
    end = pd.Timestamp(end) + pd.offsets.MonthEnd(0)
    months = pd.date_range(pd.Timestamp(start) + pd.offsets.MonthEnd(0), end, freq="ME")
    cut = lambda s: mc.window(s, months[0], months[-1])

    variables, missing, kept = [], [], []
    for var, s in vars_series:
        w = cut(s)
        if w.dropna().size < 2:
            missing.append({"region": var.region, "label": var.label})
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

    tables = {}
    for region, _, _ in REGIONS:
        mine = [(var, w) for var, w in kept if var.region == region]
        tables[region] = {"cols": [var.id for var, _ in mine], **_table(rows, [w for _, w in mine])}

    themes_with = {(var.region, var.theme) for var, _ in kept}
    return {
        "start": months[0].date().isoformat(),
        "end": months[-1].date().isoformat(),
        "months": [m.date().isoformat() for m in months],
        "regions": [{"id": r, "label": label, "note": note} for r, label, note in REGIONS],
        "themes": [{"id": t, "label": label, "note": note} for t, label, note in THEMES],
        "variables": variables,
        "views": out_views,
        # The US table is also kept under the keys a page from before the regions
        # reads (cols, levels, changes), so a browser still holding that page
        # draws it instead of failing on a run it does not know.
        "comovement": {"rows": [{"view": vid, "signal": key} for vid, key, _ in rows],
                       "change_months": mc.CHANGE_MONTHS, "min_overlap": mc.MIN_OVERLAP,
                       "regions": tables, **tables["us"]},
        "missing": missing,
        "gaps": [{"region": r, "theme": t, "note": note} for (r, t), note in GAPS.items()
                 if (r, t) not in themes_with],
        "notes": [
            "Monthly, month-end, from " + months[0].strftime("%B %Y") + ". Percentiles and "
            "changes are against this span, not each series' full history.",
            "The macro releases - consumer prices, activity, labour, GDP - are their sources' "
            "revised figures dated by the period they describe, not first releases on their "
            "publication dates. Fine for reading history; nothing in the scores uses them. A single "
            "month a release skipped (US CPI in October 2025, the federal shutdown) is filled from "
            "its neighbours before a year-on-year change is taken.",
            "The ECB's curve, CISS and deposit rate, the BOJ's and Ministry of Finance's rates and the "
            "Japanese stress index come from the AI_Analyst warehouse and are only as current as its last "
            "run; each tile shows its own last month. Quarterly GDP is dated by the quarter's first month "
            "and held through the quarter.",
            "Emerging markets are the Dallas Fed's aggregates (Database of Global Economic Indicators), "
            "with PPP GDP weights like the EM GDP: averages, which a few high-inflation or high-rate "
            "economies move more than a median would.",
            "Regional equity readings are the dollar-listed funds (VGK, EWJ, EEM): returns in "
            "dollars, currency included.",
            "Where nothing published fills a gap, the page builds the series from published parts and "
            "marks it constructed: Japan's real yield and breakeven from inflation-indexed JGB prices, a "
            "yen BBB spread, a euro-area term premium by the New York Fed's method, and EM confidence "
            "as the median of seven OECD indices. Each one's popout gives the formula, and the "
            "published figure it was checked against where one exists. Surveys that stand in for a "
            "market measure (the ECB SPF, the Bundesbank's expected real yield) are named as surveys.",
            "Value and carry are the raw inputs the scorecard z-scores: the same series, cut to "
            "this span. Every view is set against every region's variables; the US momentum inputs "
            "are the scorecard's own for all of them.",
            "A correlation is shown once two series share " + str(mc.MIN_OVERLAP) + " months. It is "
            "faded inside ±2/√n_eff, where n_eff discounts the months for how slowly both series "
            "move (Bretherton et al. 1999; Bartlett 1935): unrelated series of that persistence land "
            "there about nineteen times in twenty.",
            "Correlation is not a forecast: it says the two have tended to move together over this "
            "span, not that one leads the other.",
        ],
    }
