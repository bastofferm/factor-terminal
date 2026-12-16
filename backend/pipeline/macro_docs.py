"""What each Macro-page series is and how the page builds it: the text of the
popout a tile opens on Return Forecasts > Macro.

One entry per variable of backend/pipeline/macro.py, keyed by its id:

  kind     "published"    the source's own series, only read at month-end
           "derived"      one published series put through a standard
                          transformation (a twelve-month change, a quarter
                          against the same quarter a year earlier)
           "constructed"  our own calculation: from several published series
                          (a curve slope, a median of markets), from fund prices
                          (returns, drawdowns, volatilities, distribution
                          yields) or a model (the scorecard's z-scores)
  about    who publishes the data, what it covers, how often, and where the
           database reads it from
  method   the steps from the stored data to the number on the tile

The text is served with each stored run by GET /api/returns/relative/macro, not
stored in it, so a correction here reaches every run already on disk. The steps
are transcriptions of backend/core/macro.py and backend/pipeline/macro.py; a
change there has to be made here too. tests/test_macro_docs.py checks that every
variable has an entry and that the stock phrases still match the code's
constants.
"""

from __future__ import annotations

from backend.core import macro as mc
from backend.core import relative_value as rv

KINDS = ("published", "derived", "constructed")

# ---------------------------------------------------------------------------
# stock steps
# ---------------------------------------------------------------------------

MONTH_END = "The last reading of each calendar month; nothing else is done to it."
AS_PUBLISHED = "The monthly figure as published, on the month it describes; nothing else is done to it."
YOY = ("Twelve-month percentage change of the monthly index: I_t / I_(t-12) - 1. A single month "
       "missing inside the index is filled log-linearly from the months either side first (as US CPI "
       "was for October 2025, when the federal shutdown cancelled its collection); two or more "
       "missing in a row stay missing.")
FX_12M = ("Twelve-month percentage change of the month-end rate, as quoted: rate_t / rate_(t-12) - 1, "
          "with the rate taken on the last trading day of each month.")
QUARTER_HELD = ("Each quarter's figure is shown in the three months of its quarter, the latest one too, "
                "so it draws as a line and lines up with the monthly series.")
FUND_PRICES = ("Daily closing prices of the {fund} from Yahoo Finance, stored both as quoted and "
               "adjusted for distributions and splits (Yahoo's adjusted close), which makes the adjusted "
               "series a total-return index.")
RETURN_12M = ("From the fund's daily log total returns (the adjusted close): the sum of the last twelve "
              "months' log returns at each month-end, turned into a compound return, exp(sum) - 1. In "
              "dollars, so the currency's move is part of the return.")
DRAWDOWN = ("The total-return level each day against its highest daily level so far, from the first "
            "price in the database, L_t / max(L_s, s <= t) - 1, read at each month-end. Zero at a new "
            "high.")
VOL_3M = ("Standard deviation of the last {days} daily log total returns (at least {min_days} needed), "
          "times the square root of {year} trading days, read at each month-end.").format(
    days=63, min_days=int(63 * 0.8), year=mc.TRADING_DAYS)
DIST_YIELD = ("Trailing twelve-month distributions over price, without a dividend table: over the last "
              "{year} trading days the adjusted (total-return) close gains more than the quoted close by "
              "exactly the reinvested distributions, so yield = exp(log(adj_t / adj_(t-{year})) - "
              "log(close_t / close_(t-{year}))) - 1. Read at month-end. A capital-gains distribution "
              "counts as income, so a year with one reads high.").format(year=mc.TRADING_DAYS)
SCORECARD_Z = ("z-scored against every month up to and including it (expanding mean and standard "
               "deviation, from {n} months of history on), and clipped at +/-{clip:g}: causal, so a later "
               "month never changes an earlier z.").format(n=rv.MIN_HISTORY_MONTHS, clip=rv.Z_CLIP)
WAREHOUSE = (" The database copies it from the AI_Analyst data warehouse, so it is only as current as "
             "the warehouse's last run.")
BARCLAYS = ("Barclays Research's cyclically adjusted P/E: index price over the ten-year average of "
            "inflation-adjusted earnings, monthly, from the Barclays file supplied to the database "
            "(data/external/cape.csv). Licensed: the level is shown here but kept out of anything "
            "sent to an AI model.")


DGEI = ("The Dallas Fed's Database of Global Economic Indicators: an aggregate over the emerging "
        "economies among the 40 it covers, weighted by {weights}. Fetched directly from the Dallas "
        "Fed's workbook ({book}.xlsx).")
DGEI_AVERAGE = (" An average, so a few economies with high inflation or high rates move it more "
                "than a median would.")
DGEI_OWN_CHANGE = (" This is the page's own monthly change; the workbook's own growth block is a "
                   "three-month average, which moves more smoothly.")


def _dgei(book: str, weights: str = "purchasing-power-parity GDP") -> str:
    return DGEI.format(weights=weights, book=book)


def _fund(name: str) -> str:
    return FUND_PRICES.format(fund=name)


SPY = "SPDR S&P 500 ETF (SPY)"
VGK = "Vanguard FTSE Europe ETF (VGK)"
EWJ = "iShares MSCI Japan ETF (EWJ)"
EEM = "iShares MSCI Emerging Markets ETF (EEM)"
EMB = "iShares J.P. Morgan USD Emerging Markets Bond ETF (EMB)"


def _equity_trio(prefix: str, fund: str, region: str) -> dict[str, tuple[str, str, str]]:
    return {
        f"{prefix}_12m": ("constructed", _fund(fund) + f" The fund stands in for {region} equities.",
                          RETURN_12M),
        f"{prefix}_drawdown": ("constructed", _fund(fund), DRAWDOWN),
        f"{prefix}_vol": ("constructed", _fund(fund), VOL_3M),
    }


# ---------------------------------------------------------------------------
# the entries: id -> (kind, about, method)
# ---------------------------------------------------------------------------

DOCS: dict[str, tuple[str, str, str]] = {
    # --- United States -------------------------------------------------------
    "cpi_yoy": (
        "derived",
        "The Bureau of Labor Statistics' consumer price index for all urban consumers (CPI-U), all "
        "items, seasonally adjusted. Monthly, released about two weeks after the month ends; read from "
        "FRED (CPIAUCSL). Before the FRED series was stored the page fell back on Shiller's CPI-U, "
        "which is not seasonally adjusted; the tile's source line says which one it shows.",
        YOY),
    "core_cpi_yoy": (
        "derived",
        "The BLS consumer price index for all urban consumers less food and energy, seasonally "
        "adjusted. Monthly; read from FRED (CPILFESL).",
        YOY),
    "breakeven_10y": (
        "published",
        "The 10-year breakeven inflation rate the St. Louis Fed publishes daily on FRED (T10YIE): the "
        "10-year constant-maturity Treasury yield less the 10-year TIPS real yield, both from the "
        "Federal Reserve's H.15 release. It is the inflation the bond market prices plus an inflation "
        "risk premium and a liquidity premium on TIPS.",
        MONTH_END),
    "inflation_momentum": (
        "constructed",
        "This run's own inflation signal, built from the 10-year breakeven (FRED T10YIE). It is the "
        "inflation input to every view's macro signal on the Relative Value scorecard.",
        "The month-end breakeven, its change over three months (be_t - be_(t-3)), " + SCORECARD_Z),
    "gdp_yoy": (
        "derived",
        "The Bureau of Economic Analysis' real gross domestic product, chained dollars, seasonally "
        "adjusted, quarterly; read from FRED (GDPC1). Revised figures, dated by the quarter they "
        "describe.",
        "Each quarter against the same quarter a year earlier: Q_t / Q_(t-4) - 1. " + QUARTER_HELD),
    "cfnai": (
        "published",
        "The Chicago Fed National Activity Index: a weighted average of 85 monthly indicators of "
        "production and income, employment, personal consumption and housing, and sales, orders and "
        "inventories, scaled so 0 is trend growth. The three-month moving average the Chicago Fed "
        "publishes, read from FRED (CFNAIMA3).",
        AS_PUBLISHED),
    "indpro_yoy": (
        "derived",
        "The Federal Reserve Board's index of industrial production (manufacturing, mining and "
        "utilities), seasonally adjusted, monthly (release G.17); read from FRED (INDPRO).",
        YOY),
    "payrolls_yoy": (
        "derived",
        "Total nonfarm payroll employment from the BLS establishment survey, seasonally adjusted, "
        "monthly; read from FRED (PAYEMS).",
        YOY),
    "unrate": (
        "published",
        "The BLS unemployment rate from the household survey (Current Population Survey), seasonally "
        "adjusted, monthly; read from FRED (UNRATE).",
        AS_PUBLISHED),
    "growth_momentum": (
        "constructed",
        "This run's own growth signal, built from the Chicago Fed's National Financial Conditions "
        "Index as first published (ALFRED vintages, each dated by its publication). It reads financial "
        "conditions easing, not output, and is the growth input to every view's macro signal.",
        "The month-end NFCI, minus its change over three months (-(nfci_t - nfci_(t-3))), so easing "
        "is positive, then " + SCORECARD_Z),
    "nfci": (
        "published",
        "The Chicago Fed National Financial Conditions Index: 105 weekly measures of risk, credit and "
        "leverage, scaled to average zero and unit standard deviation since 1971. Stored as first "
        "releases on their publication dates (ALFRED), so the line shows what was known each week, "
        "before later revisions.",
        MONTH_END),
    "stlfsi": (
        "published",
        "The St. Louis Fed Financial Stress Index (version 4): 18 weekly interest rates, yield spreads "
        "and volatility measures combined by principal components, zero at average stress. Read from "
        "FRED (STLFSI4).",
        MONTH_END),
    "vix": (
        "published",
        "The Cboe Volatility Index: the 30-day volatility implied by S&P 500 option prices, daily "
        "close, in annualised percent; read from FRED (VIXCLS).",
        MONTH_END),
    "hy_oas": (
        "published",
        "The ICE BofA US High Yield Index option-adjusted spread over Treasuries, daily; read from FRED "
        "(BAMLH0A0HYM2). ICE's licence lets FRED serve only the last three years, so the line starts "
        "there.",
        MONTH_END),
    "fed_funds": (
        "published",
        "The effective federal funds rate published daily by the New York Fed: the volume-weighted "
        "median of overnight unsecured loans between banks. Read from FRED (DFF).",
        MONTH_END),
    "ust_2y": (
        "published",
        "The 2-year Treasury constant-maturity yield from the Federal Reserve's H.15 release, daily; "
        "read from FRED (DGS2).",
        MONTH_END),
    "ust_10y": (
        "published",
        "The 10-year Treasury constant-maturity yield from the Federal Reserve's H.15 release, daily; "
        "read from FRED (DGS10).",
        MONTH_END),
    "real_10y": (
        "published",
        "The 10-year Treasury inflation-indexed (TIPS) constant-maturity yield from H.15, daily; read "
        "from FRED (DFII10).",
        MONTH_END),
    "curve_10y3m": (
        "constructed",
        "Two Federal Reserve H.15 constant-maturity Treasury yields, daily: 10 years (FRED DGS10) and "
        "3 months (DGS3MO).",
        "The month-end 10-year yield less the month-end 3-month yield, in percentage points."),
    "term_premium": (
        "published",
        "The New York Fed's 10-year term premium estimate (Adrian, Crump and Moench, 2013): an affine "
        "term-structure model fitted to the whole Treasury curve splits the 10-year yield into the "
        "average short rate expected over ten years and the premium for holding the long bond.",
        MONTH_END),
    "spx_12m": _equity_trio("spx", SPY, "US")["spx_12m"],
    "spx_drawdown": _equity_trio("spx", SPY, "US")["spx_drawdown"],
    "spx_vol": _equity_trio("spx", SPY, "US")["spx_vol"],
    "cape": (
        "published",
        "Robert Shiller's cyclically adjusted P/E for the S&P Composite (Yale, online data): the price "
        "over the ten-year average of inflation-adjusted earnings, monthly. Free for research use with "
        "citation.",
        AS_PUBLISHED),
    "earnings_yoy": (
        "derived",
        "Shiller's S&P Composite earnings: trailing twelve-month reported earnings per share, monthly "
        "(Shiller interpolates the quarterly figures to months). His earnings run some months behind "
        "his prices, so the tile's date trails the other US series.",
        YOY),

    # --- Euro area -------------------------------------------------------------
    "eu_hicp_yoy": (
        "derived",
        "Eurostat's harmonised index of consumer prices for the euro area as it stood each month "
        "(changing composition), all items, not seasonally adjusted; read from FRED "
        "(CP0000EZCCM086NEST).",
        YOY),
    "eu_core_hicp_yoy": (
        "derived",
        "Eurostat's HICP excluding energy, food, alcohol and tobacco, euro area, not seasonally "
        "adjusted; read from FRED (00XEFDEZCCM086NEST).",
        YOY),
    "eu_gdp_yoy": (
        "published",
        "Euro-area real GDP growth against the same quarter a year earlier, as the ECB Data Portal "
        "publishes it from Eurostat's national accounts, for the euro area of 21 at fixed "
        "composition, back-calculated to 1996 (key MNA.Q.Y.I10.W2.S1.S1.B.B1GQ._Z._Z._Z.EUR.LR.GY). "
        "Fetched directly from the ECB; the older euro-area-20 key stopped after 2026-Q1, when "
        "Bulgaria joined.",
        "The published year-on-year rate, unchanged. " + QUARTER_HELD),
    "eu_unrate": (
        "published",
        "The euro-area unemployment rate, ages 15 to 74, seasonally adjusted, monthly: Eurostat's "
        "labour force statistics as the ECB Data Portal publishes them for the euro area of 21 (key "
        "LFSI.M.I10.S.UNEHRT.TOTAL0.15_74.T). Fetched directly from the ECB.",
        AS_PUBLISHED),
    "eu_ciss": (
        "published",
        "The ECB's Composite Indicator of Systemic Stress for the euro area, daily: stress in money, "
        "bond, equity and foreign-exchange markets and in financial intermediaries, combined so that "
        "stress hitting several markets at once counts for more. Between 0 (calm) and 1 (crisis)."
        + WAREHOUSE,
        MONTH_END),
    "eu_eurusd_12m": (
        "derived",
        "The Federal Reserve's H.10 noon buying rates in New York, US dollars per euro, daily; read "
        "from FRED (DEXUSEU).",
        FX_12M),
    "eu_dfr": (
        "published",
        "The ECB's deposit facility rate, stored on the dates the Governing Council changed it. It has "
        "been the ECB's operative policy rate since abundant reserves pushed money-market rates down "
        "to it in the mid-2010s; in March 2024 the ECB confirmed it steers policy through it." + WAREHOUSE,
        "Each month-end holds the last rate set, so a month without a decision is not a gap; the "
        "current month carries the rate in force."),
    "eu_2y": (
        "published",
        "The ECB's daily yield curve for AAA-rated euro-area central government bonds: a Svensson "
        "curve fitted to the bonds' prices, read at the 2-year spot rate." + WAREHOUSE,
        MONTH_END),
    "eu_10y": (
        "published",
        "The ECB's daily yield curve for AAA-rated euro-area central government bonds: a Svensson "
        "curve fitted to the bonds' prices, read at the 10-year spot rate." + WAREHOUSE,
        MONTH_END),
    "eu_curve": (
        "constructed",
        "The ECB's daily AAA euro-area government yield curve at 10 and 2 years (Svensson spot "
        "rates)." + WAREHOUSE,
        "The month-end 10-year spot rate less the month-end 2-year spot rate, in percentage points."),
    "eu_eq_12m": _equity_trio("eu_eq", VGK, "European")["eu_eq_12m"],
    "eu_eq_drawdown": _equity_trio("eu_eq", VGK, "European")["eu_eq_drawdown"],
    "eu_eq_vol": _equity_trio("eu_eq", VGK, "European")["eu_eq_vol"],
    "eu_cape": ("published", BARCLAYS + " This is Barclays' Europe series.", AS_PUBLISHED),

    # --- Japan -----------------------------------------------------------------
    "jp_cpi_yoy": (
        "derived",
        "The Statistics Bureau of Japan's national consumer price index, all items (2020 = 100), "
        "monthly, from DBnomics' mirror of the Bureau's tables (STATJP/CPIm/001), fetched directly.",
        YOY),
    "jp_core_cpi_yoy": (
        "derived",
        "The Statistics Bureau of Japan's national CPI excluding fresh food and energy (the Bank of "
        "Japan's 'core-core'), monthly, from DBnomics' mirror (STATJP/CPIm/740), fetched directly.",
        YOY),
    "jp_cgpi_yoy": (
        "derived",
        "The Bank of Japan's corporate goods price index, all commodities (2020 = 100): Japan's "
        "producer prices for goods traded between companies, monthly, from the BOJ's time-series "
        "API." + WAREHOUSE,
        YOY),
    "jp_gdp_yoy": (
        "derived",
        "Japan's real GDP (expenditure approach), seasonally adjusted, quarterly: the Cabinet Office's "
        "national accounts as republished on FRED (JPNRGDPEXP).",
        "Each quarter against the same quarter a year earlier: Q_t / Q_(t-4) - 1. " + QUARTER_HELD),
    "jp_ip_yoy": (
        "published",
        "Japan's industrial production against the same month a year earlier, seasonally adjusted: "
        "the Ministry of Economy, Trade and Industry's index as the OECD republishes it, read from "
        "FRED (JPNPRINTO01GYSAM).",
        AS_PUBLISHED),
    "jp_unrate": (
        "published",
        "Japan's unemployment rate (Statistics Bureau labour force survey), seasonally adjusted, "
        "monthly, as the OECD republishes it; read from FRED (LRHUTTTTJPM156S).",
        AS_PUBLISHED),
    "jp_ci": (
        "published",
        "The Cabinet Office's composite index of business conditions, coincident series (2020 = 100), "
        "monthly: indicators of production, shipments, labour and sales that move with the cycle. "
        "Fetched directly from the workbook the Economic and Social Research Institute links on its "
        "landing page each month.",
        AS_PUBLISHED),
    "jp_conf": (
        "published",
        "The Cabinet Office's consumer confidence index (Consumer Confidence Survey), monthly: 50 is "
        "neutral. Read from FRED (CSCICP02JPM460S), the OECD's republication of the Cabinet Office's "
        "index.",
        AS_PUBLISHED),
    "jp_fsi": (
        "constructed",
        "A financial stress index for Japan computed in the AI_Analyst data warehouse (series "
        "COMPUTE:JP_FSI) from Japanese interest-rate, equity and yen market data, in standard units "
        "(0 is average stress). It is not a published index; its inputs and weights are defined in "
        "the warehouse, not in this database.",
        MONTH_END + " The page does not recompute it."),
    "jp_usdjpy_12m": (
        "derived",
        "The Federal Reserve's H.10 noon buying rates in New York, yen per US dollar, daily; read from "
        "FRED (DEXJPUS).",
        FX_12M),
    "jp_call": (
        "published",
        "The Bank of Japan's uncollateralised overnight call rate, daily: the rate the BOJ targets, "
        "its operating target again since March 2024 (warehouse series BOJ:IR01_OCRT)." + WAREHOUSE,
        MONTH_END),
    "jp_2y": (
        "published",
        "The Ministry of Finance's daily JGB yields by maturity (the interest-rate file it publishes "
        "for each business day), read at 2 years." + WAREHOUSE,
        MONTH_END),
    "jp_10y": (
        "published",
        "The Ministry of Finance's daily JGB yields by maturity (the interest-rate file it publishes "
        "for each business day), read at 10 years." + WAREHOUSE,
        MONTH_END),
    "jp_curve": (
        "constructed",
        "The Ministry of Finance's daily JGB yields at 10 and 2 years." + WAREHOUSE,
        "The month-end 10-year yield less the month-end 2-year yield, in percentage points."),
    "jp_eq_12m": _equity_trio("jp_eq", EWJ, "Japanese")["jp_eq_12m"],
    "jp_eq_drawdown": _equity_trio("jp_eq", EWJ, "Japanese")["jp_eq_drawdown"],
    "jp_eq_vol": _equity_trio("jp_eq", EWJ, "Japanese")["jp_eq_vol"],
    "jp_cape": ("published", BARCLAYS + " This is Barclays' Japan series.", AS_PUBLISHED),

    # --- Emerging markets ------------------------------------------------------
    "em_gdp_yoy": (
        "derived",
        _dgei("gdp") + " Real GDP, quarterly, as an index (2005 = 100).",
        "Each quarter of the index against the same quarter a year earlier: Q_t / Q_(t-4) - 1. "
        + QUARTER_HELD),
    "em_cpi_yoy": (
        "derived",
        _dgei("cpi") + " Headline consumer prices, monthly, as an index (2005 = 100)." + DGEI_AVERAGE,
        YOY),
    "em_core_cpi_yoy": (
        "derived",
        _dgei("core") + " Consumer prices excluding food and energy, monthly, as an index "
        "(2005 = 100), from 2006." + DGEI_AVERAGE,
        YOY),
    "em_ppi_yoy": (
        "derived",
        _dgei("ppi") + " Producer or wholesale prices, as each country publishes them, monthly, as "
        "an index (2005 = 100)." + DGEI_AVERAGE,
        YOY),
    "em_ip_yoy": (
        "derived",
        _dgei("ip") + " Industrial production, monthly, as an index (2005 = 100).",
        YOY + DGEI_OWN_CHANGE),
    "em_unrate": (
        "published",
        _dgei("unemp") + " Unemployment rates as each country defines them, so the level mixes "
        "definitions; India's monthly rate before its monthly survey began is the Dallas Fed's "
        "estimate. From 2004.",
        AS_PUBLISHED),
    "em_policy": (
        "published",
        _dgei("policy") + " Central-bank policy rates." + DGEI_AVERAGE,
        "The month-end rate as the workbook gives it; nothing else is done to it."),
    "em_10y": (
        "published",
        _dgei("ltrates") + " Local-currency long-term government bond yields, from 2006."
        + DGEI_AVERAGE,
        AS_PUBLISHED),
    "em_exports_yoy": (
        "derived",
        _dgei("exp", "nominal GDP") + " Merchandise exports in US dollars deflated by the US CPI, "
        "so in real terms, monthly, as an index (2005 = 100).",
        YOY + DGEI_OWN_CHANGE),
    "em_usd_12m": (
        "derived",
        "The Federal Reserve's nominal dollar index against the currencies of emerging-market "
        "economies (H.10, trade-weighted), daily; read from FRED (DTWEXEMEGS).",
        FX_12M),
    "em_bond_12m": (
        "constructed",
        _fund(EMB) + " It holds dollar-denominated EM government bonds, so its return carries both "
        "spread and Treasury moves.",
        RETURN_12M),
    "em_bond_yield": (
        "constructed",
        _fund(EMB) + " No EM sovereign yield index with more than three years of history is in the "
        "database, so the fund's distribution yield stands in.",
        DIST_YIELD),
    "em_eq_12m": _equity_trio("em_eq", EEM, "emerging-market")["em_eq_12m"],
    "em_eq_drawdown": _equity_trio("em_eq", EEM, "emerging-market")["em_eq_drawdown"],
    "em_eq_vol": _equity_trio("em_eq", EEM, "emerging-market")["em_eq_vol"],
    "em_dist_yield": (
        "constructed",
        _fund(EEM) + " The scorecard ranks EM equity valuation on this yield.",
        DIST_YIELD),
    "em_cape": (
        "constructed",
        BARCLAYS + " Six markets' series: China, India, Korea, Taiwan, Mexico and South Africa, the "
        "emerging markets with a Barclays CAPE since 2004.",
        "The median of the six CAPEs in each month all six have one. The set is held constant, so the "
        "median does not jump when a market's series starts (Brazil in 2011) or stops (Russia in "
        "2022)."),
}


def doc(var_id: str) -> dict[str, str]:
    """The popout text of one variable, or nothing for a variable added since."""
    entry = DOCS.get(var_id)
    if entry is None:
        return {}
    kind, about, method = entry
    return {"kind": kind, "about": about, "method": method}


def with_docs(history: dict | None) -> dict | None:
    """A stored macro history with each variable's popout text added."""
    if not history or not history.get("variables"):
        return history
    return {**history, "variables": [{**v, **doc(v.get("id", ""))} for v in history["variables"]]}
