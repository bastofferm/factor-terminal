/**
 * What the numbers on Return Forecasts > Macro mean and how they are computed.
 *
 * Same shape and rule as metrics.ts and relativeValueMetrics.ts: one definition
 * per quantity. Transcribed from backend/core/macro.py and
 * backend/pipeline/macro.py.
 */

import { Metric } from "@/lib/metrics";

export const MACRO_METRICS: Record<string, Metric> = {
  comovement: {
    title: "Co-movement",
    what: "The correlation between a view's value or carry input and a macro variable, month by "
        + "month over the span the page shows.",
    how: "Pearson correlation over the months both series have, once they share at least 36. "
       + "Levels correlate the series as they stand; 12-month changes correlate their changes over "
       + "a year, which removes slow trends the two may share by accident. The inputs are the raw "
       + "spreads the scorecard z-scores, not the z's.",
    formula: String.raw`\rho = \operatorname{corr}(x_t, m_t) \quad\text{or}\quad \operatorname{corr}(x_t - x_{t-12},\ m_t - m_{t-12})`,
    read: "Navy: the input has tended to be high (or to rise) when the macro variable was high (or "
        + "rose); copper: the opposite. A pale, untinted number is inside its noise band. Correlation "
        + "says the two moved together over this span, not that one leads the other, and not that it "
        + "will continue. ≡ marks a variable that is the input itself, up to sign.",
  },
  band: {
    title: "Noise band",
    what: "How large a correlation two unrelated series of the same persistence produce by chance.",
    how: "±2/√n_eff, where n_eff discounts the months for how slowly both series move: the smaller "
       + "of the AR(1) form n (1 − r₁r₂)/(1 + r₁r₂) and Bartlett's n / (1 + 2 Σ r_a(k) r_b(k)) over "
       + "24 lags. Simulated on unrelated series, 95–98% of correlations land inside it.",
    formula: String.raw`n_{\text{eff}} = \min\!\left(n\,\frac{1 - r_1 r_2}{1 + r_1 r_2},\ \frac{n}{1 + 2\sum_{k=1}^{24} r_a(k)\, r_b(k)}\right)`,
    read: "Levels of slow series have few independent observations - twenty-five years of a "
        + "valuation spread and an interest rate may be worth fewer than ten - so a level correlation "
        + "needs to be large to mean anything. Twelve-month changes keep more.",
    ref: "Bretherton, Widmann, Dymnikov, Wallace and Bladé (1999), J. Climate; Bartlett (1935).",
  },
  z_now: {
    title: "z now",
    what: "The view's value or carry signal today, as on the Relative Value scorecard.",
    how: "The raw input against every month of its own history up to today, clipped at ±3, positive "
       + "when it favours the long leg.",
    read: "The same number as the scorecard's Value or Carry column, repeated here so a row reads as "
        + "where the signal stands and what it has moved with.",
  },
  regime_path: {
    title: "Growth and inflation on four quadrants",
    what: "The selected region's real GDP growth against its consumer-price inflation, month by "
        + "month: the United States (BEA GDP, CPI), the euro area (Eurostat GDP, HICP) and Japan "
        + "(Cabinet Office GDP, CPI), and emerging markets (the Dallas Fed's GDP and CPI aggregates, "
        + "PPP-weighted).",
    how: "Both are twelve-month changes; quarterly GDP is held through its quarter. Momentum is "
       + "each one's change over three months, level is each as it stands. The z-score is each "
       + "axis against its average and standard deviation since 2000; the actual scale shows the "
       + "same points in percent or percentage points, crossed at those averages. The dashed box "
       + "is the regime band (±0.5 sd by default): inside it an axis names no direction.",
    formula: String.raw`z_t = \frac{x_t - \bar{x}}{s_x}, \qquad x_t = g_t - g_{t-3} \text{ (momentum) or } g_t \text{ (level)}`,
    read: "Momentum asks which way the economy is moving, level where it stands against its own "
        + "past. The z uses the whole history, so it is a description, not a signal known at the "
        + "time; the scorecard's macro signal is a different measure - minus the NFCI's "
        + "three-month change and the breakeven's - and is on the Relative Value page.",
  },
};
