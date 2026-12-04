/**
 * What every number on the Relative Value & Timing page means and how it is
 * computed.
 *
 * Same shape and rule as metrics.ts and returnMetrics.ts: one definition per
 * quantity. Transcribed from backend/core/relative_value.py and
 * backend/pipeline/relative_value.py.
 */

import { Metric } from "@/lib/metrics";

export const RV_METRICS: Record<string, Metric> = {
  value: {
    title: "Value signal",
    what: "How cheap the long leg is against the short leg, compared with the pair's own "
        + "history, as a z-score.",
    how: "Each view's valuation spread, oriented so that higher means the long leg is cheaper: "
       + "US equities vs TIPS use Shiller's excess CAPE yield; the regional pairs the gap "
       + "between CAPE earnings yields (Barclays) or distribution yields (EM); high yield vs "
       + "investment grade the HYG-LQD distribution-yield gap; TIPS the breakeven, inverted; "
       + "duration the ACM term premium. z against every month up to the current one, "
       + "clipped at ±3; at least 60 months of history.",
    formula: String.raw`z_t = \operatorname{clip}\!\left(\frac{x_t - \bar x_{\le t}}{s_{\le t}},\ \pm 3\right)`,
    read: "Value sets the level of a long-run return, not its date: over one year it explains "
        + "next to nothing. A large z is a reason to look, and a weak reason to act now. The "
        + "percentile beside it says how unusual the level is without assuming normality.",
  },
  carry: {
    title: "Carry signal",
    what: "What the pair earns if prices do not move, against its own history.",
    how: "Each leg's carry over cash: equities, REITs and credit funds their trailing "
       + "distribution yield; Treasury funds the curve yield at their maturity plus roll-down; "
       + "TIPS the real yield plus three-month CPI inflation; gold minus the cash rate. A "
       + "hedged leg is measured over its own currency's short rate. Pair carry = long − w × "
       + "short at the volatility-neutral weight w, then z-scored like value.",
    formula: String.raw`c_{\text{pair}} = c_{\text{long}} - w\,c_{\text{short}}, \quad w = \sigma_{\text{long}}/\sigma_{\text{short}}`,
    read: "Carry is earned only while prices hold still. A high-carry pair with a falling "
        + "trend is the classic setup for a carry crash. No carry is shown for commodities "
        + "(no futures curve) or for EM vs US (the yield gap is already the value signal).",
  },
  trend: {
    title: "Trend signal",
    what: "The pair's return from twelve months ago to one month ago, over its volatility.",
    how: "Daily log excess returns of a volatility-neutral pair (the short leg scaled to the "
       + "long leg's trailing one-year volatility, the weight lagged a day). With no drift the "
       + "ratio is standard normal, so it needs no history. Clipped at ±3.",
    formula: String.raw`z_t = \frac{\ln P_{t-1} - \ln P_{t-12}}{\sigma_t\sqrt{11/12}}`,
    read: "Trend is here to keep a value view out of a value trap, not to forecast. The tick "
        + "beside it says whether the pair's total-return level is above its ten-month "
        + "average (Faber 2007).",
    ref: "Moskowitz, Ooi and Pedersen (2012); Faber (2007).",
  },
  macro: {
    title: "Macro signal",
    what: "Growth and inflation momentum, signed by which way the pair gains in each.",
    how: "Growth: minus the three-month change in the Chicago Fed NFCI (first releases on "
       + "their publication dates). Inflation: the three-month change in the 10-year "
       + "breakeven. Each z-scored against its history, then (s_g z_g + s_π z_π) / (|s_g| + |s_π|) "
       + "with the pair's signs from the growth × inflation quadrants.",
    read: "Both inputs are market proxies; no activity or CPI release is in the database. The "
        + "signs are set by hand, not estimated. The regional equity pairs have none, so they "
        + "carry no macro signal rather than a neutral one.",
  },
  score: {
    title: "Composite score",
    what: "The weighted average of the signals a view has.",
    how: "S = Σ w_k z_k / Σ w_k over the available signals, equal weights by default. A "
       + "missing signal is left out rather than counted as zero, which would read as "
       + "'fairly valued'.",
    formula: String.raw`S = \frac{\sum_k w_k z_k}{\sum_{k\,\text{available}} w_k}`,
    read: "Stance: |S| < 0.25 neutral, up to 0.75 a lean, beyond it a full over- or "
        + "underweight (editable). The sparkline is the score month by month over three years, "
        + "each month using only what was known then.",
  },
  level: {
    title: "Level now",
    what: "The plain number behind each leg, the one a reader would quote: a P/E for equities, "
        + "a yield for bonds and credit, the cash rate against cash. Long leg left of the slash, "
        + "short leg right, as in the Legs column.",
    how: "The US CAPE is Shiller's S&P 500 CAPE on every row, at its latest month - the same "
       + "number the ten-year forecasts use (the trailing P/E and the TIPS real yield are in the "
       + "US row's detail). Europe and Japan: Barclays' CAPE, the only long country series in "
       + "the database. EM: trailing distribution yields - there is no "
       + "emerging-market P/E in the database. High yield and investment grade: the effective "
       + "yield of the ICE BofA index (FRED), with its OAS in the detail. TIPS: the 10-year real "
       + "yield; IEF: the Treasury curve at 8.5 years; cash: fed funds.",
    read: "The z-scores say how unusual these levels are against each pair's history; the "
        + "levels say what they are. No forward earnings are in the database, so no forward "
        + "P/E. Hover a cell for each number's source and date.",
  },
  spread: {
    title: "Spread",
    what: "The valuation spread between the two legs that the Value z-score ranks, quoted as "
        + "a reader would: the row reads level, spread, z.",
    how: "US equities vs TIPS: Shiller's excess CAPE yield. High yield vs investment grade: "
       + "the HYG less LQD distribution-yield gap. Europe and Japan vs the US: the gap between "
       + "the two CAPE earnings yields (Barclays for the region, Shiller for the US). EM vs US: "
       + "the distribution-yield gap. TIPS vs nominals: the 10-year breakeven. Duration: the ACM "
       + "term premium. Commodities and gold have no valuation measure.",
    read: "Hover a spread for its formula, the same formula with this month's numbers, each "
        + "input with its source and date, and how it squares with the Level column. Where the "
        + "spread is not simply the gap of the two levels beside it, it is because the z needs a "
        + "long history the obvious measure does not have (FRED's ICE effective yields start in "
        + "December 2023). The breakeven is shown as quoted: a high one makes TIPS dear, so its "
        + "z is negative.",
  },
  history: {
    title: "The score over the last 36 months",
    what: "The composite score at each of the last 36 month-ends, recomputed as it would have "
        + "read at the time. The dot at the right end is this month, the score in the Score column.",
    how: "For every month-end the four signals are taken as they stood then: value and carry "
       + "z-scored against only the months up to it (an expanding window), trend from the 12-1 "
       + "month return to that month, macro from the growth and inflation proxies of that month. "
       + "They are averaged at the run's weights, a missing signal's weight spread over the rest. "
       + "No later data enters an earlier month, so the line is free of hindsight. Navy when this "
       + "month's score is positive, copper when negative; the dashed hairline is zero.",
    read: "It says whether today's score is a level the view has held for a while or a jump "
        + "of the last month or two, which is what the no-trade band acts on. Rest the pointer on "
        + "the line for the full chart: the neutral band and the full-stance thresholds, and "
        + "each month's four signal z's.",
  },
  change: {
    title: "One-month change and the no-trade band",
    what: "How far the score moved since the previous month-end, and whether that is enough "
        + "to act.",
    how: "Act when |S_t − S_{t−1}| exceeds the band (0.25 by default); otherwise hold.",
    read: "The band keeps a noisy score from turning the portfolio over. 'Hold' does not mean "
        + "the view is weak; it means it has not changed.",
  },
  tilt: {
    title: "Suggested tilt and its tracking error",
    what: "The active weight on the long leg the score maps to, with the short leg at the "
        + "volatility-neutral weight.",
    how: "a = clip(k S, ±a_max), k = 2 pp per unit of score and a_max = 5 pp by default. TE = "
       + "|a| × the pair's volatility. When the total, √Σ TE², exceeds the budget, every tilt "
       + "is scaled by the same factor.",
    read: "A heuristic, not an optimisation. The total treats the views as independent; three "
        + "of them are against US equities, so the true tracking error is higher.",
  },
  anchor: {
    title: "Ten-year anchor",
    what: "The building blocks' expected excess return of the pair over the next decade, and "
        + "per unit of the pair's volatility.",
    how: "From the latest Ten-Year Forecasts run: long excess − w × short excess. TIPS, high "
       + "yield and investment grade are not classes there; they get the bond building block "
       + "with the yield unchanged - real yield + the forecast's inflation, and the ICE BofA "
       + "index's effective yield − PD × LGD.",
    read: "The anchor is the slow view the signals sit beside. Where it and the score point "
        + "opposite ways, the disagreement is the information.",
  },
  per_risk: {
    title: "Excess return per unit of risk",
    what: "Ten-year expected excess return over cash divided by volatility: a Sharpe ratio of "
        + "the building blocks.",
    how: "Expected compound return − expected cash, over the strategic (monthly) volatility "
       + "of the run, or the fund's own monthly volatility for the three extra legs.",
    read: "A ranking device. The expected return under it is a ten-year central value with a "
        + "wide band (Ten-Year Forecasts).",
  },
  regime: {
    title: "Macro regime (momentum)",
    what: "Which way growth and inflation momentum point, and the growth × inflation "
        + "quadrant when both clearly point somewhere.",
    how: "Growth: minus the three-month change in the Chicago Fed NFCI. Inflation: the "
       + "three-month change in the 10-year breakeven. Each is z-scored against its own "
       + "history. Inside ±band (0.5 by default, editable) an axis is steady; outside it "
       + "growth is accelerating or slowing, inflation rising or falling. A quadrant is named "
       + "only when both axes clear the band.",
    read: "Directions, not levels. Growth slowing means financial conditions tightened faster "
        + "than usual over three months, not that output is shrinking: in 2019 growth was "
        + "positive while this proxy pointed down for six months, Treasuries rallied and no "
        + "recession followed. So no quadrant is called recession or stagflation. In most "
        + "months at least one axis is steady, which is what these proxies honestly say. The "
        + "label is for reading only: the macro signal in the scores uses the z's themselves.",
  },
  credit: {
    title: "Credit after expected losses",
    what: "What an OAS pays after expected defaults, the default rate that would eat it, and "
        + "the widening over a year that would.",
    how: "EL = PD × LGD; excess = s − EL; PD* = s / LGD; cushion = (s − EL) / spread duration; "
       + "cover = PD* / PD.",
    read: "Moody's speculative-grade default rate counts issuers and includes loans, so it "
        + "overstates a high-yield bond index; the second line shows the same arithmetic at a "
        + "lower default rate. The OAS on FRED starts in May 2023, too short for a norm.",
  },
};
