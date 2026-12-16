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


JSDA_PRICES = ("The Japan Securities Dealers Association's Reference Statistical Prices for OTC bond "
               "transactions: each business day, the average of dealers' 3 p.m. quotes for every listed "
               "bond, published as a CSV file dated the next business day, from August 2002; fetched "
               "directly from JSDA. JSDA gives inflation-indexed JGBs' (JGBi) prices but not their yields. "
               "The JGBi coupons and maturities, issues #24 to #31, are from the Ministry of Finance's "
               "issue notices and auction pages.")
JGBI_REAL = ("At each month-end, the file carrying that day's quotes (dated the next business day) gives "
             "the average price P of the longest JGBi whose coupon the page has, per 100 of indexed "
             "principal. Its real yield y solves P + (c/2) x a = sum over the coupon dates i = 0..N of "
             "(c/2 + 100 at maturity) / (1 + y/2)^(f + i), with c the coupon in percent a year, coupons on "
             "10 March and 10 September, a the share of the current coupon period already run (accrued "
             "interest) and f = 1 - a the share still to run. Check: on 31 March 2026 JGBi #30 (coupon "
             "0.005%, maturing 10 March 2035) stood at 95.55, which solves to 0.515%; the Ministry of "
             "Finance's Debt Management Report 2026 gives 0.514%. The series starts in May 2019, the "
             "first month-end at which issue #24, the oldest coupon on file, was the longest JGBi.")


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
    "eu_infl_exp_lt": (
        "published",
        "The ECB's Survey of Professional Forecasters: each quarter, forecasters in the EU give their "
        "expectation of euro-area HICP inflation, and the long-term horizon is about five years ahead. "
        "The average point forecast, quarterly from 1999-Q1, fetched directly from the ECB Data Portal "
        "(SPF/Q.U2.HICP.POINT.LT.Q.AVG). A survey: the euro area has no free market breakeven with "
        "history, so this stands in its own row and is not one.",
        "The quarter's figure as published. " + QUARTER_HELD),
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
    "eu_vstoxx": (
        "published",
        "STOXX's VSTOXX (V2TX): the implied volatility of EURO STOXX 50 options at 30 days, worked out "
        "from the options' prices across strikes, the euro area's counterpart of the VIX. Daily from "
        "January 1999, fetched directly from STOXX's daily history file (h_v2tx.txt).",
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
    "eu_real_10y": (
        "published",
        "The Bundesbank's expected real interest rate on German Federal bonds with ten years to "
        "maturity (BBSEI.M.ERZ.GVB.DE._Z.R10XX): the average yield of listed Federal securities with "
        "ten years to run, less the inflation expected over the same ten years in the Consensus "
        "Economics survey, weighted by the Bundesbank. Monthly from October 1989, fetched directly "
        "from the Bundesbank's API. An expected real yield from a survey, not a traded one like TIPS "
        "or Japan's JGBi.",
        AS_PUBLISHED),
    "eu_term_premium": (
        "constructed",
        "The ECB's daily yield curve for AAA-rated euro-area central government bonds, as the "
        "parameters of its Svensson curve (b0 to b3, t1, t2), from September 2004, fetched directly "
        "from the ECB Data Portal (YC dataset). No term premium for the euro area is published, so "
        "the page estimates one by the method of the New York Fed's US series.",
        "The month-end parameters give zero-coupon yields at 1 to 120 months. On those, the "
        "regressions of Adrian, Crump and Moench (2013): the first five principal components of the "
        "3- to 120-month yields are the pricing factors; a VAR(1) on them; the one-month excess "
        "returns of 6-, 18-, 24-, 36-, 48-, 60-, 84- and 120-month bonds regressed on the factors' "
        "innovations and their lagged values give the prices of risk; bond loadings follow by "
        "recursion, once with those prices and once with none. Term premium = fitted 10-year yield "
        "less risk-neutral 10-year yield. Re-estimated on the whole sample each night, so its history "
        "revises. Check: the same code on the Federal Reserve's US curve (Gurkaynak, Sack and Wright) "
        "from June 1961 tracks the New York Fed's published 10-year ACM premium with a correlation of "
        "1.000 over 786 months and a near-constant gap (mean -0.18 percentage points, at most 0.35). "
        "The level depends on the window: on US data from 1990 instead of 1961 the same code reads "
        "about 0.7 points higher on average, and this window starts in 2004, so read its changes more "
        "than its level."),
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
    "jp_breakeven_10y": (
        "constructed",
        JSDA_PRICES + " Japan publishes no breakeven series; the Ministry of Finance prints one only "
        "in its reports.",
        "Breakeven = y_JGB - y_real. y_real is the JGBi's real yield (see the 10y real yield tile for "
        "how it is solved); y_JGB is JSDA's average compound yield, from the same file, of the 10-year "
        "JGB maturing nearest the JGBi, which is the Ministry of Finance's own pairing (JGBi #30 and "
        "JGB #378 both mature in March 2035, ten days apart). If no 10-year JGB matures within three "
        "months of the JGBi, the Ministry of Finance's par yield at the JGBi's remaining maturity "
        "stands in. Checks: 31 March 2026, 2.253% - 0.515% = 1.738% (Ministry of Finance 1.740%); 31 "
        "March 2025, JGB #374 at 1.387% less JGBi #29 at -0.145% = 1.532% (1.530%). The breakeven "
        "carries risk and liquidity premia: JGBi are about 1% of JGBs. From May 2019."),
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
    "jp_bbb_spread": (
        "constructed",
        "The JSDA's rating matrix, published with its daily reference prices from August 2002: for "
        "each rating agency, each remaining maturity from 1 to 20 years and each rating, the average "
        "compound yield of the bonds rated and how many there are. JGB par yields from the Ministry "
        "of Finance (jgbcme.csv). There is no yen high-yield market to read: the matrix's BB rows hold "
        "one issue or none, so BBB, the lowest grade with a market, stands in.",
        "Spread = sum over m of n_m x (y_m - p_m) / sum over m of n_m, for remaining maturities m = 1 "
        "to 5 years, with y_m the average compound yield of the BBB bonds Rating and Investment "
        "Information (R&I) rates in bucket m, n_m their number, and p_m the Ministry of Finance's JGB "
        "par yield at m years on the same day; a month with fewer than five such bonds is left out. "
        "Example, 15 December 2026: 26, 17, 4, 9 and 1 bonds at spreads of 0.98, 1.05, 0.95, 0.88 and "
        "0.74 points weigh to 0.98 points over 57 bonds. Thin, so its make-up moves; R&I has the most "
        "BBB issues of the four agencies. An average, not a median: in 2009 a few distressed BBB "
        "issuers pulled it to 7.7 points (August); since 2014 it has stayed between about 0.4 and 1.3."),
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
    "jp_real_10y": (
        "constructed",
        JSDA_PRICES,
        JGBI_REAL),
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
    "em_bus_conf": (
        "constructed",
        "The OECD's composite business confidence indicators, amplitude-adjusted: each country's "
        "survey balance rescaled so its long-run average is 100 and its swings compare across "
        "countries; monthly, fetched directly from the OECD's SDMX API (DF_CLI). Seven emerging "
        "markets: China, India, Brazil, Indonesia, Mexico, Turkey and South Africa. India's series "
        "stopped in May 2026. No EM purchasing managers' index is free to use, so this survey stands "
        "in for activity.",
        "The median of the seven indices in each month, shown once at least six have reported; a "
        "recent month with fewer is left out until the rest report. No weights. From May 2000."),
    "em_cons_conf": (
        "constructed",
        "The OECD's composite consumer confidence indicators, amplitude-adjusted: each country's "
        "survey balance rescaled so its long-run average is 100 and its swings compare across "
        "countries; monthly, fetched directly from the OECD's SDMX API (DF_CLI). The same seven "
        "emerging markets: China, India, Brazil, Indonesia, Mexico, Turkey and South Africa. India's "
        "series starts in August 2012.",
        "The median of the seven indices in each month, shown once at least six have reported; a "
        "recent month with fewer is left out until the rest report. No weights. From January 2004."),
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
