/**
 * Typed client for the factor-model API.
 *
 * Requests go to a same-origin /api path, which next.config.js rewrites to the
 * FastAPI host, so the browser never deals with CORS in development.
 */

const BASE = "";

// `object` rather than Record<string, unknown>: the typed query interfaces below
// have no index signature, and giving them one to satisfy this would throw away
// the checking they exist for.
async function get<T>(path: string, params?: object): Promise<T> {
  const qs = params
    ? "?" +
      Object.entries(params)
        .filter(([, v]) => v !== undefined && v !== null && v !== "")
        .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(String(v))}`)
        .join("&")
    : "";
  const res = await fetch(`${BASE}${path}${qs}`, { cache: "no-store" });
  if (!res.ok) throw new Error(await describeError(res, path));
  return res.json() as Promise<T>;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!res.ok) throw new Error(await describeError(res, path));
  return res.json() as Promise<T>;
}

/**
 * Surface the API's own explanation rather than a bare status code.
 *
 * The API answers errors as JSON with a `detail`, so anything that is not JSON did
 * not come from the API at all — it came from the proxy in front of it. That is
 * worth saying, because the two failures need opposite responses: a `detail` is
 * something the request got wrong, whereas a bare `Internal Server Error` after a
 * long wait means the computation was abandoned in flight and is probably still
 * running. Reporting the second as "500 Internal Server Error" sent a real
 * debugging session looking for a bug in an endpoint that had worked fine.
 */
async function describeError(res: Response, path: string): Promise<string> {
  let raw = "";
  try {
    raw = await res.text();
    const body = JSON.parse(raw);
    if (body?.detail) return String(body.detail);
  } catch {
    /* not JSON: it did not come from the API */
  }

  if (res.status === 504 || /^internal server error\s*$/i.test(raw)) {
    return (
      `The request to ${path} was cut off before it finished. Long estimations ` +
      `can outlast the proxy timeout — a shorter history, a longer roll-forward ` +
      `step or a smaller factor set will get there, and the run itself may well ` +
      `have completed, so trying again often returns it from the cache.`
    );
  }
  return `${res.status} ${res.statusText} — ${path}`;
}

// --- types ---------------------------------------------------------------

export type Verdict = "pass" | "warn" | "fail";

/**
 * Which stored series a factor request is about.
 *
 * "excess" is the factor itself — a log excess return over cash. "orth" is that
 * series after block-hierarchy orthogonalisation, which is what the regression
 * consumes. They are far apart: eq_us returns 12.9% a year at 17.3% volatility,
 * its residual -0.2% at 4.2%.
 */
export type Basis = "excess" | "orth";

export interface FactorQuery {
  start?: string;
  end?: string;
  basis?: Basis;
}

export interface SeriesStats {
  n_obs: number;
  mean_ann?: number;
  vol_ann?: number;
  sharpe?: number | null;
  skew?: number;
  excess_kurtosis?: number;
  max_drawdown?: number;
  total_compounded?: number;
}

/**
 * One factor measured on both panels over exactly the same days.
 *
 * `removed` is f - f~: the part of the raw factor the hierarchy attributes to the
 * blocks above it. For a level-0 factor there is nothing above it, `identical` is
 * true, and the two series are the same numbers.
 */
/**
 * One stored series a factor is built from, exactly as stored: an instrument's
 * adjusted close, a macro level, an exchange rate. `unit` is per series because a
 * factor can mix a price in dollars with a rate in percent, and a chart that puts
 * those on one axis is lying about scale. `missing` means the construction names
 * an identifier nothing is stored under — reported rather than dropped.
 */
export interface FactorInput {
  id: string;
  kind: "instrument" | "level" | "fx" | "missing";
  label: string;
  unit: string | null;
  dates: string[];
  values: number[];
}

export interface FactorComparison {
  factor_id: string;
  name: string;
  block_id: string | null;
  hierarchy_level: number | null;
  identical: boolean;
  dates: string[];
  cumulative: { raw: number[]; orth: number[]; removed: number[] };
  stats: { raw: SeriesStats; orth: SeriesStats; removed: SeriesStats };
  alignment: {
    n_obs: number;
    first_date: string;
    last_date: string;
    correlation: number | null;
    variance_removed: number | null;
    tracking_vol_ann: number;
  };
  targets: Array<{
    factor_id: string; name: string; n_common: number;
    corr_raw: number | null; corr_orth: number | null;
  }>;
  implied_betas: Array<{
    factor_id: string; average_beta: number; r2: number | null; n_obs: number;
  }>;
}

export interface FactorMeta {
  factor_id: string;
  block_id: string;
  name: string;
  hierarchy_level: number;
  version: number;
  orthogonalize_against: string[];
  construction: { method: string; inputs: Record<string, unknown>; note?: string };
  first_date: string | null;
  last_date: string | null;
  n_obs: number | null;
  vol_pct: number | null;
  verdict: Verdict | null;
  verdict_reason: string | null;
  flags: string[] | null;
}

/**
 * One pipeline run, with the parameterisation it ran under.
 *
 * `chips` and `describes` are composed server-side rather than in the browser:
 * unpacking a spec_id into "raw panel, 252-day window, monthly step" needs a join
 * the frontend has no business doing, and the assistant quotes the same strings.
 */
export interface RunDetail {
  run_id: string;
  job: string;
  mode: string | null;
  status: "running" | "succeeded" | "failed" | "partial";
  scope: Record<string, unknown>;
  spec: Record<string, unknown> | null;
  started_at: string;
  finished_at: string | null;
  duration_seconds: number | null;   // numeric on the wire; coerce before formatting
  rows_in: number;
  rows_out: number;
  n_failed: number;
  error: string | null;
  describes: string;
  outcome: string;
  chips: Array<{
    label: string; value: string; hint: string | null; emphasis: boolean;
  }>;
  item_counts: Record<string, number>;
  covers: { first_date: string | null; last_date: string | null } | null;
  items: Array<{
    item_key: string; status: string; rows_out: number | null;
    min_date: string | null; max_date: string | null; error: string | null;
  }>;
}

export interface Block {
  block_id: string;
  name: string;
  sort_order: number;
  description: string;
  n_factors: number;
}

/**
 * One row of the security catalogue: what the warehouse can price, whether or not
 * its history has been mirrored locally yet.
 */
export interface Security {
  instrument_id: string;
  ticker: string;
  name: string | null;
  security_type: "equity" | "etf" | "index" | "futures" | "fx" | "crypto";
  jurisdiction: string | null;
  exchange: string | null;
  sector: string | null;
  currency: string | null;
  first_date: string | null;
  last_date: string | null;
  n_obs: number | null;
  /** Already in fact_input_return; if false, estimating it syncs it first. */
  mirrored: boolean;
}

export interface Instrument {
  instrument_id: string;
  source_ticker: string;
  asset_class: string | null;
  currency: string;
  role: string;
  is_total_return: boolean;
  is_live: boolean;
  first_obs: string | null;
  last_obs: string | null;
  n_obs: number | null;
  notes: string | null;
}

export interface Spec {
  spec_id: string;
  name: string;
  window_days: number;
  step_days: number;
  estimator: string;
  weighting: string;
  n_instruments: number;
  /** Only present when specs() was called with an instrument. */
  covers_instrument?: boolean | null;
  created_at: string;
}

/**
 * Block risk budgeting: what each block of the covariance costs a security, and
 * what each block looks like inside.
 *
 * The two halves take different inputs and it matters. `share`, `standalone`,
 * `block_correlation` and `regimes` are statements about a held exposure and
 * move with the security. `pc1_share`, `centrality` and `pc1_loading` are
 * properties of the covariance and do not move at all.
 */
export interface BlockFactor {
  factor_id: string;
  beta: number;
  ctr: number;
  share_of_block: number;
  share_of_total: number;
  vol: number | null;
  pc1_loading: number | null;
  centrality: number | null;
}

export interface BlockRow {
  block_id: string;
  name: string;
  n_factors: number;
  ctr: number;
  share: number;
  standalone: number;
  own_variance_share: number;
  cross_variance_share: number;
  pc1_share: number | null;
  factors: BlockFactor[];
}

export interface RegimeSide {
  sigma: number;
  blocks: string[];
  share: number[];
  block_correlation: number[][];
  mean_cross_correlation: number;
}

export interface BlockResult {
  instrument_id: string | null;
  basis: Basis;
  method: string;
  n_obs: number;
  n_factors: number;
  excluded_factors: string[];
  start: string;
  end: string;
  sigma: number;
  undiversified: number;
  diversification: number;
  fit: {
    spec_id: string; spec_name?: string | null; window_end: string; r2: number | null;
    adj_r2: number | null; resid_vol_ann: number | null; n_obs: number;
  } | null;
  blocks: BlockRow[];
  block_order: string[];
  block_names: string[];
  block_correlation: number[][];
  variance_share: number[][];
  /**
   * Factor variance by block, plus specific, adding to the total.
   *
   * Volatilities do not add, so the arithmetic is in variance and the
   * volatilities sit beside it. `coherent` is false when the betas and the
   * covariance came from different windows, in which case the total is a sum
   * of two numbers that do not belong to the same panel.
   */
  decomposition: {
    blocks: {
      block_id: string; name: string;
      vol_ctr: number; variance: number; share_of_total: number;
    }[];
    factor_variance: number; factor_vol: number; factor_share: number;
    specific_variance: number | null; specific_vol: number | null;
    specific_share: number | null;
    total_variance: number; total_vol: number;
    implied_r2: number; fit_r2: number | null; coherent: boolean;
  };
  proxies: {
    instrument_id: string; asset_class: string; label: string; note: string;
    /** From `ref_security` where the catalogue has the security, else `label`. */
    name: string;
    named_from: "catalogue" | "label";
  }[];
  regimes?: {
    available: boolean; reason?: string; quantile?: number;
    n_stress?: number; n_calm?: number; method?: string;
    calm?: RegimeSide; stress?: RegimeSide;
  };
}

export interface MatrixResult {
  names: string[];
  blocks: (string | null)[];
  method: string;
  n_obs: number;
  start: string;
  end: string;
  covariance: number[][];
  correlation: number[][];
  volatilities: number[];
  /** Active factors before the coverage rule; `names` is what survived it. */
  n_available?: number;
  /** Factors the coverage rule excluded, with why. Never silently dropped. */
  dropped?: { factor_id: string; coverage: number; first_date: string }[];
  /** Earliest start at which every factor has data from day one. */
  earliest_start_for_all?: string | null;
  diagnostics: {
    shrink_intensity: number | null;
    blend_weight: number | null;
    min_eigenvalue: number;
    max_eigenvalue: number;
    condition_number: number;
    is_psd: boolean;
    psd_repaired: boolean;
    pc1_share: number;
    pc3_share: number;
  };
}

export interface LoadingResult {
  spec_id: string;
  spec: Record<string, unknown> | null;
  instrument_id: string;
  from_cache: boolean;
  window_ends: string[];
  factors: string[];
  betas: Record<string, (number | null)[]>;
  standard_errors: Record<string, (number | null)[]>;
  t_stats: Record<string, (number | null)[]>;
  diagnostics: Array<Record<string, number | string | null>>;
  latest: {
    window_end: string;
    loadings: Array<{
      factor_id: string;
      beta: number;
      se: number | null;
      t_stat: number | null;
      p_value: number | null;
      vif: number | null;
    }>;
  };
}

export interface RiskResult {
  instrument_id: string;
  spec_id: string;
  horizon_days: number;
  cov_method: string;
  n_forecasts: number;
  n_unreliable: number;
  interpretation: string[];
  forecasts: Array<{
    as_of_date: string;
    sigma_pred_ann: number;
    sigma_factor_ann: number;
    sigma_specific_ann: number;
    factor_risk_share: number | null;
    sigma_realized_ann: number | null;
    /** The day the one-day forecast is for: the trading day after as_of. */
    next_date?: string | null;
    /** Realised volatility of the five days centred on next_date. */
    realized_centred_ann?: number | null;
    bias_ratio: number | null;
    var95_pred: number;
    var99_pred: number;
    condition_number: number | null;
    max_vif: number | null;
    is_reliable: boolean;
    unreliable_reason: string | null;
    /** The h-day forecast, per day annualised; differs from sigma_pred_ann only
     *  with a lead-lag adjustment, mean reversion or a Dimson model, and only on
     *  grid dates. */
    sigma_horizon_ann?: number | null;
  }>;
  backtest: Record<string, number | string | null> | null;
  backtest_test?: Record<string, number | string | null> | null;
}

/** One gate of the agent's verdict: the rule, its outcome and the number behind it. */
export interface AgentGate {
  name: string;
  kind: "correctness" | "value" | "calibration";
  status: "pass" | "fail" | "flag";
  detail: string;
}

export interface AgentCandidate {
  candidate_id: string;
  round: number;
  origin: "seed" | "llm" | "critic" | "pool";
  estimation: Record<string, any>;
  risk: Record<string, any>;
  metrics: Record<string, number | null> | null;
  complexity: number | null;
  in_mcs: boolean | null;
  mcs_p: number | null;
  status: string;
  note: string | null;
  /** Where it stood when the model was chosen (see backend/agent/explain.py). */
  stage?: "chosen" | "eligible" | "uncalibrated" | "outside" | "failed" | null;
  stage_label?: string | null;
  /** Passed the calibration screen on the validation span. */
  calibrated?: boolean | null;
}

/** How many candidates survived each step of the selection. */
export interface AgentFunnel {
  tried: number;
  scored: number;
  in_set: number;
  calibrated: number;
  chosen: string | null;
  screen_applied: boolean;
  /** What the confidence set was computed on. */
  objective?: AgentObjective;
}

export type AgentObjective = "daily" | "horizon" | "both";

/** One candidate in full, for its card. */
export interface AgentCandidateDetail {
  candidate: AgentCandidate;
  stage: { stage: string; label: string; text: string; calibration_failures?: string[] };
  funnel: AgentFunnel;
  rule_note: string | null;
  chosen: string | null;
  factors: Array<{ factor_id: string; name: string; block_id: string | null }>;
  parsimony: number | null;
  effective: {
    regression: number;
    regression_window: number;
    covariance: {
      method: string;
      effective?: number;
      effective_ewma?: number;
      effective_long?: number;
      ewma_weight?: number;
    };
    specific: number;
  };
  run: {
    run_id: string;
    instrument_id: string;
    horizon_days: number;
    validation_start: string | null;
    validation_end: string | null;
    test_start: string | null;
    template: string | null;
    sector_factor: string | null;
    asynchronous_close: boolean | null;
  };
}

export interface AgentRunDetail {
  run: {
    run_id: string;
    instrument_id: string;
    horizon_days: number;
    status: "running" | "succeeded" | "failed";
    started_at: string;
    budget?: Record<string, any> | null;
    finished_at: string | null;
    profile: Record<string, any> | null;
    validation_start: string | null;
    validation_end: string | null;
    test_start: string | null;
    test_end: string | null;
    chosen_candidate: string | null;
    spec_id: string | null;
    cov_method: string | null;
    risk_spec: { estimation: Record<string, any>; risk: Record<string, any> } | null;
    verdict: string | null;
    gates: AgentGate[] | null;
    test_metrics: Record<string, number | string | null> | null;
    llm_model: string | null;
    error: string | null;
  };
  steps: Array<{ seq: number; node: string; message: string; at: string }>;
  candidates: AgentCandidate[];
  selection?: { funnel: AgentFunnel; rule_note: string | null };
}

// --- portfolio risk --------------------------------------------------------

export interface PortfolioHolding {
  instrument_id: string;
  weight: number;
  name?: string | null;
}

export interface PortfolioPreset {
  id: string;
  group: "predefined" | "sector" | "funds";
  name: string;
  holdings: PortfolioHolding[];
  benchmark: string | null;
  note?: string;
}

export interface Fund {
  instrument_id: string;
  name: string;
  group: string;
  group_label: string;
  template: string;
  /** Stands for a whole market or asset class. */
  broad: boolean;
  /** Factors built from this fund; non-empty means its fit is partly circular. */
  factor_inputs: string[];
  first_obs: string | null;
  last_obs: string | null;
  n_obs: number | null;
}

export interface PortfolioDecomposition {
  vol: number;
  systematic_vol: number;
  specific_vol: number;
  systematic_share: number | null;
  by_block: Record<string, number>;
  factors: Array<{ factor_id: string; name: string; block_id: string | null;
                   exposure: number; share: number }>;
}

export interface PortfolioResult {
  as_of: string;
  start: string;
  horizon: number;
  /** null: the calibrated multi-speed covariance. */
  cov_halflife: number | null;
  /** The factor covariance in words, e.g. "0.8 x 5-day + 0.1 x 63-day + ... EWMA". */
  covariance: string;
  n_holdings: number;
  net_weight: number;
  gross_weight: number;
  forecast: PortfolioDecomposition & {
    /** The h-day forecast, annualised: the daily one reverted toward the long run. */
    vol_horizon: number | null;
    var_95: number; var_99: number; var_95_t: number | null; var_99_t: number | null;
    t_df: number | null;
  };
  active: (Omit<PortfolioDecomposition, "vol" | "systematic_vol" | "specific_vol"> & {
    benchmark: string; benchmark_name: string; benchmark_vol: number;
    tracking_error: number; tracking_error_horizon: number | null;
  }) | null;
  holdings: Array<{
    instrument_id: string; name: string | null; kind: "stock" | "fund";
    group: string | null; template: string; n_factors: number; spec_id: string;
    weight: number; standalone_vol: number; contribution: number | null;
    beta_to_portfolio: number | null; factor_inputs: string[] | null;
  }>;
  backtest: Record<string, Record<string, number | boolean | null>>;
  /** Two like-for-like pairs on one date axis. Daily: the next-day forecast for
   *  dates[i] (made the day before) and the realised volatility of the five days
   *  centred on dates[i]. h-day: the h-day forecast made on dates[i] and the
   *  realised volatility of the h days after it. */
  series: Record<string, { dates: string[];
                           predicted: (number | null)[];
                           realised_centred: (number | null)[];
                           predicted_horizon: (number | null)[];
                           realised_forward: (number | null)[] }>;
  model: Record<string, unknown>;
  warnings: string[];
}

export interface PortfolioJob {
  job_id: string;
  status: "running" | "succeeded" | "failed";
  elapsed: number;
  messages: string[];
  result: PortfolioResult | null;
  error: string | null;
}

// --- return forecasts ----------------------------------------------------

/** Where one block's number comes from, and when it was last observed. */
export interface ReturnSource {
  block: string;
  source: string;
  as_of: string | null;
  note: string | null;
}

/** Percentiles of the simulated ten-year compound annual return. */
export interface ReturnBand {
  mean: number; p5: number; p25: number; p50: number; p75: number; p95: number;
}

export interface NaiveHistory {
  geo: number | null; start: string | null; years: number | null;
}

export interface ReturnBlockRow {
  key: string;
  income: number; buyback: number; real_growth: number; inflation: number;
  valuation: number; other: number; total: number;
  arithmetic: number;
  vol: number;
  vol_factor: number | null;
  vol_quarterly: number | null;
  band: ReturnBand;
  history: { full?: NaiveHistory; trailing10?: NaiveHistory };
  sources: ReturnSource[];
  check: Record<string, any>;
}

export interface ReturnClass { key: string; label: string; etf: string | null; kind: string }

export interface ReturnVector {
  label: string;
  group: "conviction" | "concern" | "reference" | "blend";
  /** Arithmetic annual excess returns over cash, in RISKY class order. */
  values: number[];
  /** Effective weight in the blend; null for vectors outside it. */
  weight: number | null;
}

export interface ReturnPortfolio {
  id: string; name: string; kind: "preset" | "reference" | "optimal";
  weights: Record<string, number>;
  band: ReturnBand;
}

export interface PerspectiveCell {
  portfolio: string; vector: string;
  excess: number; risk: number; sharpe: number | null; gap: number | null;
}

export interface DataLicence {
  source: string; name: string; licence: string; attribution: string;
  url: string | null; accessed_on: string | null; restriction: string | null;
}

export interface ReturnForecast {
  run_id?: string;
  created_at?: string;
  as_of: string;
  horizon: number;
  assumptions: Record<string, any>;
  classes: ReturnClass[];
  cash: { total: number; sources: ReturnSource[] };
  blocks: ReturnBlockRow[];
  meta: {
    real_growth: { value: number; se: number; used: number; se_used: number; decades?: number;
                   from?: number; to?: string };
    inflation: { value: number; source: string; as_of: string };
    yield_change_sd: number;
    cash: number;
  };
  covariance: {
    keys: string[]; matrix: number[][]; basis: string;
    start: Record<string, string | null>; months: Record<string, number>; repaired: boolean;
  };
  composites: Record<string, Record<string, number>>;
  lambda: { value: number; basis: string };
  vectors: Record<string, ReturnVector>;
  vector_order: string[];
  portfolio_order: string[];
  portfolios: ReturnPortfolio[];
  frontiers: Record<string, { risk: number[]; ret: number[] }>;
  matrix: PerspectiveCell[];
  licences: DataLicence[];
}

export interface ReturnJob {
  job_id: string;
  status: "running" | "succeeded" | "failed";
  elapsed: number;
  messages: string[];
  result: ReturnForecast | null;
  error: string | null;
}

export interface ReturnDefaults {
  assumptions: Record<string, any>;
  classes: ReturnClass[];
  fund_presets: string[];
}

export interface TrackScore {
  n: number;
  corr?: number | null; mean_error?: number | null; rmse?: number | null;
  rmse_benchmark?: number | null; oos_r2?: number | null;
  dm_t?: number | null; dm_p?: number | null;
  from?: string | number; to?: string | number;
}

export interface PooledScore {
  n: number; decades: number; countries: number;
  oos_r2: number | null; t_stat: number | null; mean_error: number | null;
}

export interface TrackRecord {
  us: {
    periods: TrackScore[];
    nonoverlapping: TrackScore;
    rear_view: TrackScore;
    predictors: { n: number; caey_corr: number; rear_corr: number; from: number; to: number };
    series: { date: string; forecast: number | null; realised: number | null;
              mean: number | null; rear: number | null; cape: number | null }[];
  };
  bonds: {
    shiller: {
      n: number; corr: number; mean_error: number; rmse: number; from: number; to: number;
      nonoverlapping: { n: number; corr: number; mean_error: number };
      series: { date: string; yield: number | null; realised: number | null }[];
    };
    etfs: Record<string, { n: number; corr: number | null; mean_error: number | null;
                           from: string | null; to: string | null; independent_decades: number }>;
  };
  panel: {
    countries: { iso: string; country: string; n: number; corr: number | null;
                 mean_error: number | null; oos_r2: number | null;
                 oos_r2_no_valuation: number | null; from: number; to: number }[];
    pooled_ex_us: PooledScore; pooled_all: PooledScore;
    pooled_ex_us_no_valuation: PooledScore; pooled_all_no_valuation: PooledScore;
  } | null;
  cape_intl: { country: string; n: number; corr: number | null; independent_decades: number;
               from: number; to: number }[];
  licences: DataLicence[];
  settings: { horizon: number; report_lag_months: number; reversion_years: number };
}

export interface ExternalCma {
  source: string;
  as_of: string;
  note: string | null;
  /** Class key -> compound annual return, decimal. */
  values: Record<string, number>;
}

// --- relative value and timing --------------------------------------------

/** One of a view's four signals. Which fields are set depends on the signal. */
export interface RvSignal {
  /** z-score clipped at ±3, positive when the signal favours the long leg. */
  z: number | null;
  how?: string | null;
  /** value and carry: the raw spread today, its history's mean, the latest
   *  value's percentile in that history, and the span. */
  raw?: number | null; mean?: number | null; pct?: number | null;
  n?: number | null; from?: string | null; as_of?: string | null;
  label?: string | null; unit?: string | null; licence?: string | null;
  /** trend: the 12-1 month return, its volatility, the 10-month-average filter. */
  ret?: number | null; vol?: number | null; above_sma?: boolean | null;
  /** macro: the pair's signs in the growth x inflation quadrants. */
  s_growth?: number; s_inflation?: number;
  /** The history the signal is read against, as a histogram; absent on runs
   *  stored before it was added. */
  dist?: RvDist | null;
}

/** An equal-width histogram of a signal's history and where today sits in it.
 *  value and carry: the raw spread in decimals; trend and macro: their z. */
export interface RvDist {
  lo: number; hi: number; counts: number[];
  current: number; pct: number; mean: number; n: number; from: string; to: string;
  /** The central 95% of the history: 2.5% of months below p025, 2.5% above p975.
   *  Absent on runs stored before it was added. */
  p025?: number; p975?: number;
}

/** A plain number behind a view - a P/E, a yield - for one leg or the pair. */
export interface RvLevel {
  leg: "long" | "short" | "pair";
  fund: string | null;
  label: string;
  /** "x" a multiple, "pct" a decimal rate, "bp" a decimal spread shown in bp. */
  value: number; unit: "x" | "pct" | "bp";
  as_of: string | null; source: string; note: string | null;
}

export type RvSignalKey = "value" | "carry" | "trend" | "macro";

/** One month-end of a view's score and the z's it averaged (the z's are absent
 *  on runs stored before they were added). */
export type RvHistoryPoint = { month: string; score: number } & Partial<Record<RvSignalKey, number | null>>;

export interface RvView {
  id: string; label: string; long: string; short: string | null; hedge: string | null;
  note: string;
  signals: Record<RvSignalKey, RvSignal | null>;
  score: number | null;
  weights_used: Record<string, number>;
  stance: string;
  previous: number | null;
  change: number | null;
  /** False when the month's change in the score is inside the no-trade band. */
  act: boolean;
  weight_short: number;
  pair_vol: number | null;
  pair_from: string | null;
  history: RvHistoryPoint[];
  anchor: { long_excess: number; short_excess: number | null; pair_excess: number;
            per_risk: number | null } | null;
  tilt: number | null;
  te: number | null;
  detail?: Record<string, number | string | null>;
  /** The first item per leg is the one the scorecard shows. */
  levels?: RvLevel[];
  /** The spread the value z ranks, as quoted (decimal); null for a view with no
   *  value signal, absent on runs stored before it was added. */
  spread?: RvSpread | null;
}

/** One symbol of a spread's formula. A null value is a model quantity the page
 *  does not hold (the ACM model's own yields). */
export interface RvSpreadTerm {
  tex: string; plain: string; what: string;
  value: number | null;
  /** "x" a multiple, "pct" a decimal rate, "num" an index level. */
  unit: "x" | "pct" | "num";
  as_of: string | null; source: string;
}

/** The spread the value z ranks. Runs stored before the worked formula have
 *  only label, value and note. */
export interface RvSpread {
  label: string; value: number; note: string | null;
  /** The month the inputs were taken: the value signal's latest observation. */
  as_of?: string | null;
  /** The definition, one display line each (LaTeX). */
  tex?: string[];
  /** The same with this month's numbers, ending on the cell's value (LaTeX). */
  calc?: string[];
  plain?: string;
  terms?: RvSpreadTerm[];
  /** How it squares with the Level column: text, and the same with $...$ maths. */
  why?: { text: string; tex: string } | null;
}

export interface RvClassRow {
  fund: string; key: string; label: string;
  expected: number; excess: number | null; vol: number | null; per_risk: number | null;
  trend_z: number | null; ret_12_1: number | null; above_sma: boolean | null;
  source: string; rank: number;
}

export interface RvCreditLeg {
  spread: number; pd: number; lgd: number; spread_duration: number;
  el: number; excess: number; pd_star: number | null; cushion: number | null; cover: number | null;
}

export interface RvSummaryContent {
  headline: string;
  views: { id: string; read: string }[];
  classes: string;
  timing: string;
  risks: string[];
  caveats: string[];
}

export interface RvSummary {
  summary_id: number; run_id: string; created_at: string; model: string;
  content: RvSummaryContent;
  attempts: number;
  usage: { prompt_tokens: number | null; cached_tokens: number | null;
           completion_tokens: number | null };
}

export interface RvMacroLeg { z: number | null; raw: number | null; as_of: string | null; how: string }

/** Which way growth and inflation momentum point. An axis inside ±band is
 *  "steady"; the quadrant is set only when both clear it. */
export interface RvRegime {
  growth: "accelerating" | "steady" | "slowing";
  inflation: "rising" | "steady" | "falling";
  quadrant: string | null;
  label: string;
  band: number;
}

export interface RelativeValueRun {
  run_id?: string;
  created_at?: string;
  as_of: string;
  data_as_of: string;
  forecast_run: { run_id: string; as_of: string; created_at: string; cash: number } | null;
  assumptions: Record<string, any>;
  macro: {
    growth: RvMacroLeg; inflation: RvMacroLeg;
    /** A string on runs stored before the labels became directional: the
     *  quadrant by sign alone ("stagflation"), which the page no longer shows. */
    regime: RvRegime | string | null;
    vix: { level: number; z: number; pct: number; as_of: string } | null;
  };
  views: RvView[];
  sizing: { te_total: number; te_unscaled: number; scale: number; te_budget: number };
  classes: RvClassRow[];
  credit: {
    as_of: string; hy_oas: number; ig_oas: number; ccc_oas: number | null; bbb_oas: number | null;
    hy_oas_change_3m: number | null; oas_from: string;
    hy: RvCreditLeg; hy_low_pd: RvCreditLeg; ig: RvCreditLeg;
  } | null;
  caveats: string[];
  licences: DataLicence[];
  summary: RvSummary | null;
}

interface Job<T> {
  job_id: string;
  status: "running" | "succeeded" | "failed";
  elapsed: number;
  messages: string[];
  result: T | null;
  error: string | null;
}

export type RvJob = Job<RelativeValueRun>;
export type RvSummaryJob = Job<RvSummary | { unverified: string[] }>;

// --- the AI story ------------------------------------------------------------

/** DeepSeek's prose. Every number in it was found in the data it was shown. */
export interface RvStoryContent {
  title: string;
  punchlines: string[];
  environment: { overview: string; regions: { region: MacroRegion; read: string }[] };
  stories: { id: string; story: string; action: string; watch: string }[];
  portfolio: { thesis: string; valuation: string; positioning: string; macro_fit: string;
               actions: string[] };
  quant: { signals: string; macro: string; links: string; limits: string };
  risks: string[];
}

/** A signal of a lead view: z null when the view has it but could not score it
 *  this month (its data stopped more than two months before the run). */
export interface RvStorySignal { z: number | null; pct: number | null; measure: string | null;
                                 as_of: string | null }

/** A view input's co-movement with a macro indicator that clears its noise band. */
export interface RvStoryLink {
  signal: "value" | "carry"; variable: string; label: string; region: MacroRegion;
  mode: "changes" | "levels"; rho: number; band: number; n_eff: number | null;
}

export type RvStoryVerb = "establish" | "add" | "trim" | "hold" | "none";

export interface RvStoryLead {
  id: string; label: string; long: string; short: string | null; hedge: string | null;
  stance: string; score: number; change: number | null; act: boolean;
  tilt: number | null; te: number | null;
  anchor_excess: number | null; anchor_per_risk: number | null;
  signals: Record<RvSignalKey, RvStorySignal | null>;
  /** The pipeline's action this month, from the stance and the no-trade band. */
  action: { verb: RvStoryVerb; text: string };
  links: RvStoryLink[];
}

export interface RvStoryIndicator {
  id: string; region: MacroRegion; theme: MacroTheme; label: string; short: string | null;
  unit: MacroVariable["unit"]; reading: string | null; licence: string | null;
  value: number; as_of: string; chg_3m: number | null; chg_12m: number | null;
  pct: number | null; mean: number | null;
  /** The latest 12-month change in standard deviations of the span's 12-month changes. */
  chg_z: number | null;
  lag_months: number; stale: boolean;
  /** Why it stands out: an extreme decile, an unusual change. Empty when it does not. */
  why: string[];
}

export interface RvStoryExposure {
  fund: string; label: string; bucket: string; weight: number;
  from: { view: string; role: string; weight: number }[];
  anchor_rank: number | null; anchor_per_risk: number | null;
  anchor: "with" | "against" | null;
}

/** What the story is built around, computed from the run by the pipeline's code. */
export interface RvStoryFacts {
  lead: RvStoryLead[];
  notable_signals: ({ view: string; label: string; signal: RvSignalKey } & RvStorySignal)[];
  conflicts: { view: string; label: string; value_z: number; trend_z: number }[];
  exposures: {
    funds: RvStoryExposure[];
    buckets: { bucket: string; weight: number }[];
    cash: number; gross: number;
    te_independent: number | null; te_correlated: number | null; te_budget: number | null;
    budget_used: number | null; scale: number | null;
    shared_legs: { fund: string; label: string; views: string[] }[];
    anchor_classes: number; anchor_median_per_risk: number | null; with_anchor: number | null;
  };
  macro: { start: string | null; end: string | null; indicators: RvStoryIndicator[];
           notable: string[]; gaps: { region: MacroRegion; theme: MacroTheme; note: string }[] };
  regime: RvRegime | null;
}

export interface RvStory {
  story_id: number; run_id: string; created_at: string; model: string;
  content: RvStoryContent;
  attempts: number;
  usage: { prompt_tokens: number | null; cached_tokens: number | null;
           completion_tokens: number | null };
  /** False when the run's extract has changed since the story was written. */
  current: boolean;
  facts: RvStoryFacts;
  data_as_of: string | null;
}

export type RvStoryJob = Job<RvStory | { unverified: string[] }>;

export interface RvDefaults {
  assumptions: Record<string, any>;
  views: { id: string; label: string; long: string; short: string | null; hedge: string | null;
           s_growth: number; s_inflation: number; note: string }[];
  summary: { configured: boolean; model: string };
}

// --- macro (Return Forecasts > Macro) --------------------------------------

export type MacroTheme = "inflation" | "growth" | "conditions" | "rates" | "equity";
export type MacroRegion = "us" | "eu" | "jp" | "em";

/** Where a monthly series stands against the span the page shows. Changes are
 *  in the series' own units (a decimal for a rate). */
export interface MacroNow {
  value: number; as_of: string;
  chg_3m: number | null; chg_12m: number | null;
  pct: number; min: number; max: number; mean: number; n: number; from: string;
}

export interface MacroVariable {
  id: string; theme: MacroTheme; label: string; short: string;
  /** Absent on runs stored before the regions: those are all US. */
  region?: MacroRegion;
  /** "pct" a decimal rate, "index" as published, "x" a multiple, "z" a z-score. */
  unit: "pct" | "index" | "x" | "z";
  source: string; how: string; licence: string | null; reading: string | null;
  /** One value per month of MacroHistory.months; null where the series has none. */
  values: (number | null)[];
  now: MacroNow | null;
  /** The popout's text, from backend/pipeline/macro_docs.py; absent for a
   *  variable that has no entry there yet. "published": the source's own
   *  series at month-end; "derived": one published series through a standard
   *  transformation; "constructed": our own calculation. */
  kind?: "published" | "derived" | "constructed";
  /** Who publishes the data, what it covers, and where the database reads it. */
  about?: string;
  /** The steps from the stored data to the number on the tile. */
  method?: string;
}

export interface MacroSignalSeries {
  label: string | null; how: string | null; unit: string; licence: string | null;
  /** The raw input the scorecard z-scores, and that z, per month. */
  raw: (number | null)[]; z: (number | null)[];
  now: MacroNow | null;
}

export interface MacroTable {
  rho: (number | null)[][]; band: (number | null)[][];
  n: (number | null)[][]; n_eff: (number | null)[][];
}

/** One region's correlation table: every view's value and carry (rows) against
 *  the region's variables (cols). */
export interface MacroRegionTable { cols: string[]; levels: MacroTable; changes: MacroTable }

export interface MacroHistory {
  start: string; end: string; months: string[];
  /** Absent on runs stored before the regions. */
  regions?: { id: MacroRegion; label: string; note: string }[];
  themes: { id: MacroTheme; label: string; note: string }[];
  variables: MacroVariable[];
  views: { id: string; label: string; long: string; short: string | null;
           value: MacroSignalSeries | null; carry: MacroSignalSeries | null }[];
  comovement: {
    rows: { view: string; signal: "value" | "carry" }[];
    change_months: number; min_overlap: number;
    /** One table per region; runs stored before the regions carry a single US
     *  table in cols/levels/changes instead. */
    regions?: Record<MacroRegion, MacroRegionTable>;
    cols?: string[]; levels?: MacroTable; changes?: MacroTable;
  };
  /** Plain labels on runs stored before the regions. */
  missing: ({ region: MacroRegion; label: string } | string)[];
  /** Themes a region has no current series for, and why. */
  gaps?: { region: MacroRegion; theme: MacroTheme; note: string }[];
  notes: string[];
  licences?: DataLicence[];
}

export interface MacroPage {
  run_id: string; created_at: string; data_as_of: string | null;
  assumptions: Record<string, any>;
  macro: RelativeValueRun["macro"];
  views: { id: string; label: string; long: string; short: string | null; hedge: string | null;
           score: number | null; stance: string;
           value_z: number | null; carry_z: number | null;
           trend_z: number | null; macro_z: number | null }[];
  /** Null for a run stored before the macro history was added. */
  history: MacroHistory | null;
}

// --- the landing pages -----------------------------------------------------

export interface Overview {
  as_of: string | null;
  data: {
    live_inputs: number; dead_inputs: number; behind: number;
    level_series: number; macro_series: number;
    last_run: { job: string; status: string; started_at: string; finished_at: string | null } | null;
  };
  agent: { runs: number; securities: number; passed: number; last: string | null } | null;
  forecast: {
    run_id: string; created_at: string; as_of: string; horizon: number;
    cash: number; inflation: { value: number; source: string; as_of: string } | null;
    classes: { key: string; label: string; etf: string | null; kind: string | null;
               expected: number; vol: number | null; p5: number | null; p95: number | null }[];
  } | null;
  relative_value: {
    run_id: string; created_at: string; data_as_of: string | null;
    regime: RvRegime | null; growth_z: number | null; inflation_z: number | null;
    /** How each momentum z is read, as the run states it. */
    growth_how: string | null; inflation_how: string | null;
    vix: { level: number; z: number; pct: number; as_of: string } | null;
    te_total: number | null;
    views: { id: string; label: string; long: string; short: string | null;
             score: number | null; stance: string; act: boolean;
             value_z: number | null; carry_z: number | null;
             trend_z: number | null; macro_z: number | null;
             /** The weights the composite used; a signal with no reading is absent. */
             weights: Partial<Record<RvSignalKey, number>> | null;
             /** The composite's monthly path, oldest first. */
             history: { from: string | null; to: string | null; score: (number | null)[] | null } | null }[];
    macro: { id: string; label: string; short: string; theme: MacroTheme;
             unit: MacroVariable["unit"]; now: MacroNow | null }[];
    macro_variables: number;
    /** The last five years of the macro reads, the two momentum z-scores and the
     *  breakeven, on one month axis. Null on runs stored before the macro history. */
    spark: { months: string[]; series: Record<string, (number | null)[]> } | null;
  } | null;
}

// --- endpoints -----------------------------------------------------------

export const api = {
  overview: () => get<Overview>("/api/meta/overview"),
  health: () => get<{ status: string; as_of: string; active_factors: number }>("/api/health"),

  blocks: () => get<Block[]>("/api/meta/blocks"),
  factors: () => get<FactorMeta[]>("/api/meta/factors"),
  instruments: (role?: string, liveOnly = true) =>
    get<Instrument[]>("/api/meta/instruments", { role, live_only: liveOnly }),
  // The catalogue, not the mirror: 9,400 securities against ref_instrument's 198.
  securities: (q: string, types = "equity,etf", limit = 40) =>
    get<{ query: string; types: string[]; total: number; shown: number;
          results: Security[] }>("/api/meta/securities", { q, types, limit }),
  // `instrument` makes each row say whether it covers that security, which is
  // what lets a page default to a spec that will actually return something.
  specs: (instrument?: string) =>
    get<Spec[]>("/api/meta/specs", { instrument }),
  dataHealth: () => get<any>("/api/meta/data-health"),
  run: (runId: string) => get<RunDetail>(`/api/meta/runs/${runId}`),
  factorSparklines: (basis: Basis = "excess") =>
    get<{ points: number; series: Record<string, number[]> }>(
      "/api/meta/factor-sparklines", { basis }),

  factorSeries: (id: string, p?: FactorQuery) =>
    get<{
      basis: Basis; dates: string[]; returns: number[];
      cumulative: number[]; compounded: number[];
    }>(`/api/factors/${id}/series`, p),
  /** The stored series a factor is built from, as stored — prices and levels. */
  factorInputs: (id: string, p?: { start?: string; end?: string }) =>
    get<{ factor_id: string; series: FactorInput[] }>(
      `/api/factors/${id}/inputs`, p),
  factorStats: (id: string, p?: FactorQuery) =>
    get<any>(`/api/factors/${id}/stats`, p),
  factorRollingRisk: (id: string, windows = "21,63,252", p?: FactorQuery) =>
    get<{ dates: string[]; series: Record<string, (number | null)[]> }>(
      `/api/factors/${id}/rolling-risk`, { windows, ...p }),
  // bins is deliberately optional: omitting it lets the server pick the bin count
  // by the Freedman-Diaconis rule, which is the whole point of computing it there.
  factorHistogram: (id: string, p?: FactorQuery & { bins?: number }) =>
    get<any>(`/api/factors/${id}/histogram`, p),
  factorQQ: (id: string, p?: FactorQuery) => get<any>(`/api/factors/${id}/qq`, p),
  factorACF: (id: string, p?: FactorQuery & { lags?: number }) =>
    get<any>(`/api/factors/${id}/acf`, { lags: 30, ...p }),
  factorDiagnostics: (id: string) => get<any>(`/api/factors/${id}/diagnostics`),
  factorReference: (id: string) => get<any>(`/api/factors/${id}/reference-comparison`),
  // Deliberately takes no basis: the point of the endpoint is to serve both at once,
  // measured on the days where both exist.
  factorComparison: (id: string, p?: { start?: string; end?: string }) =>
    get<FactorComparison>(`/api/factors/${id}/comparison`, p),

  matrix: (body: Record<string, unknown>) => post<MatrixResult>("/api/matrix", body),
  /** Block risk budgeting through a security's betas. */
  matrixBlocks: (body: Record<string, unknown>) =>
    post<BlockResult>("/api/matrix/blocks", body),
  /**
   * Everything the Raw Explorer shows for one series, in one response: the
   * stored price, the returns, the distribution, the QQ points and the
   * stationarity verdict. Shared with that page on purpose, so two screens
   * cannot disagree about the same security.
   */
  rawSeries: (kind: "factor" | "instrument", id: string,
              p?: { start?: string; end?: string }) =>
    get<any>(`/api/raw/${kind}/${encodeURIComponent(id)}`, p),
  pca: (body: Record<string, unknown>) => post<any>("/api/matrix/pca", body),
  rollingCorrelation: (body: Record<string, unknown>) =>
    post<any>("/api/matrix/rolling-correlation", body),

  estimate: (body: Record<string, unknown>) =>
    post<LoadingResult>("/api/loadings/estimate", body),
  stability: (specId: string, instrumentId: string) =>
    get<any>(`/api/loadings/${specId}/${encodeURIComponent(instrumentId)}/stability`),
  loadingsFor: (specId: string, instrumentId: string) =>
    get<LoadingResult>(`/api/loadings/${specId}/${encodeURIComponent(instrumentId)}`),

  agentStatus: () => get<{ llm_available: boolean; model: string }>("/api/agent/status"),
  agentRun: (body: Record<string, unknown>) =>
    post<{ run_id: string; already_running: boolean }>("/api/agent/run", body),
  agentGet: (runId: string, since = 0) =>
    get<AgentRunDetail>(`/api/agent/run/${runId}`, { since }),
  agentLatest: (instrumentId: string) =>
    get<AgentRunDetail>("/api/agent/latest", { instrument_id: instrumentId }),
  portfolioPresets: () => get<PortfolioPreset[]>("/api/portfolio/presets"),
  portfolioFunds: () =>
    get<{ groups: Array<{ key: string; label: string; template: string }>; funds: Fund[] }>(
      "/api/portfolio/funds"),
  portfolioRun: (body: Record<string, unknown>) =>
    post<{ job_id: string }>("/api/portfolio/run", body),
  portfolioGet: (jobId: string) => get<PortfolioJob>(`/api/portfolio/run/${jobId}`),

  returnsDefaults: () => get<ReturnDefaults>("/api/returns/defaults"),
  returnsLatest: () => get<ReturnForecast | null>("/api/returns/latest"),
  returnsRun: (assumptions: Record<string, unknown> | null) =>
    post<{ job_id: string }>("/api/returns/run", { assumptions }),
  returnsGet: (jobId: string) => get<ReturnJob>(`/api/returns/run/${jobId}`),
  returnsTrackRecord: () => get<TrackRecord>("/api/returns/track-record"),
  returnsExternal: () => get<ExternalCma[]>("/api/returns/cma-external"),
  returnsExternalSave: (body: ExternalCma) =>
    post<{ stored: number; complete: boolean }>("/api/returns/cma-external", body),
  returnsExternalRemove: (source: string, as_of: string) =>
    post<{ removed: boolean }>("/api/returns/cma-external/remove", { source, as_of }),

  rvDefaults: () => get<RvDefaults>("/api/returns/relative/defaults"),
  rvLatest: () => get<RelativeValueRun | null>("/api/returns/relative/latest"),
  rvRun: (assumptions: Record<string, unknown> | null) =>
    post<{ job_id: string }>("/api/returns/relative/run", { assumptions }),
  rvGet: (jobId: string) => get<RvJob>(`/api/returns/relative/run/${jobId}`),
  /** A stored summary of the same data comes back at once; otherwise a job to poll. */
  rvSummarise: (runId: string | null, force = false) =>
    post<{ summary?: RvSummary; job_id?: string }>("/api/returns/relative/summary",
                                                   { run_id: runId, force }),
  rvSummaryGet: (jobId: string) => get<RvSummaryJob>(`/api/returns/relative/summary/${jobId}`),
  /** The latest stored story of a run, or null; never calls the model. */
  rvStoryLatest: (runId: string | null) =>
    get<RvStory | null>(`/api/returns/relative/story${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`),
  /** A stored story of the same extract comes back at once; otherwise a job to poll. */
  rvStory: (runId: string | null, force = false) =>
    post<{ story?: RvStory; job_id?: string }>("/api/returns/relative/story", { run_id: runId, force }),
  rvStoryGet: (jobId: string) => get<RvStoryJob>(`/api/returns/relative/story/${jobId}`),
  rvMacro: () => get<MacroPage | null>("/api/returns/relative/macro"),
  agentCandidate: (runId: string, candidateId: string) =>
    get<AgentCandidateDetail>(`/api/agent/run/${runId}/candidate/${candidateId}`),

  securityRisk: (body: Record<string, unknown>) => post<RiskResult>("/api/risk/security", body),
  standardized: (specId: string, instrumentId: string, p?: Record<string, unknown>) =>
    get<any>(`/api/risk/standardized/${specId}/${encodeURIComponent(instrumentId)}`, p),
  decomposition: (specId: string, instrumentId: string) =>
    get<any>(`/api/risk/decomposition/${specId}/${encodeURIComponent(instrumentId)}`),

  opsStatus: () => get<OpsStatus>("/api/ops/status"),
  opsRefresh: () => get<RefreshRun>("/api/ops/refresh"),
  opsStartRefresh: (full = false) =>
    post<RefreshRun>(`/api/ops/refresh?full=${full}`, {}),
  opsCancelRefresh: () => post<{ cancelled: string }>("/api/ops/refresh/cancel", {}),
};

// --- operations ----------------------------------------------------------

export interface RefreshStage {
  key: string;
  label: string;
  detail: string;
  state: "pending" | "running" | "ok" | "failed";
  seconds: number | null;
  note: string | null;
  /**
   * What the row expands to. Optional throughout: the server owns this copy, and
   * a page served against an older build should render the stage list rather than
   * throw on a missing paragraph.
   */
  body?: string[];
  reads?: string;
  writes?: string;
  command?: string;
  /** False for an advisory stage, whose failure does not stop the chain. */
  fatal?: boolean;
}

export interface RefreshRun {
  run_id?: string;
  full?: boolean;
  status: "idle" | "running" | "ok" | "failed";
  returncode?: number | null;
  started_at?: string;
  finished_at?: string | null;
  elapsed_seconds?: number;
  stages: RefreshStage[];
  log: string[];
}

export interface OpsStatus {
  as_of: string;
  layers: {
    layer: string; nightly: boolean; last_date: string | null;
    n_rows: number; n_series: number;
  }[];
  jobs: {
    job: string; mode: string; status: string;
    started_at: string; finished_at: string | null;
    rows_out: number | null; n_failed: number | null; error: string | null;
    duration_seconds: number;
  }[];
  stale_instruments: {
    instrument_id: string; source_ticker: string;
    last_obs: string; is_live: boolean; days_behind: number;
  }[];
  refresh: RefreshRun | null;
}

// --- formatting ----------------------------------------------------------

export const pct = (v: number | null | undefined, digits = 1) =>
  v === null || v === undefined || !isFinite(v) ? "—" : `${(v * 100).toFixed(digits)}%`;

export const num = (v: number | null | undefined, digits = 2) =>
  v === null || v === undefined || !isFinite(v) ? "—" : v.toFixed(digits);

/** p-values below 0.001 read better as a bound than as 0.00. */
export const pval = (v: number | null | undefined) =>
  v === null || v === undefined || !isFinite(v)
    ? "—"
    : v < 0.001
    ? "<0.001"
    : v.toFixed(3);
