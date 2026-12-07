"use client";

/**
 * The pieces of the Relative Value & Timing page: the scorecard, the class
 * table, the credit and macro panels, and the DeepSeek summary.
 *
 * Colour on a z-score is direction, not verdict. A negative value z says the
 * long leg is dear, which is not a failure of anything, so the scorecard does
 * not borrow verdict.ts's green and red (those claim "the model wants this").
 * Positive is the navy of the charts, negative their copper, and the tint
 * deepens with |z| up to 2.
 */

import { Fragment, useState } from "react";
import { InfoTip } from "@/components/InfoTip";
import { Panel } from "@/components/Chart";
import { RangeNote, ScoreHistory, SignalHistogram } from "@/components/returns/RvCharts";
import { SpreadCell, SpreadExplain } from "@/components/returns/RvSpread";
import {
  RelativeValueRun, RvClassRow, RvCreditLeg, RvLevel, RvRegime, RvSignal, RvSignalKey, RvSummary, RvView,
  pct,
} from "@/lib/api";
import { RV_METRICS as M } from "@/lib/relativeValueMetrics";
import { signedPct } from "@/components/returns/shared";

const NAVY = "47,77,115";
const COPPER = "194,112,61";

/** Background tint for a signed score: navy for the long leg, copper against it. */
export function zTint(z: number | null | undefined): React.CSSProperties {
  if (z === null || z === undefined || !isFinite(z)) return {};
  const a = Math.min(Math.abs(z) / 2, 1) * 0.3;
  return { backgroundColor: `rgba(${z > 0 ? NAVY : COPPER},${a.toFixed(3)})` };
}

/** A share of history as an ordinal percentile ("83rd"), floored at the 1st. */
export function ordinal(p: number | null | undefined): string {
  if (p === null || p === undefined || !isFinite(p)) return "—";
  const n = Math.max(1, Math.min(100, Math.round(p * 100)));
  const suffix = n % 100 >= 10 && n % 100 <= 20 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" } as Record<number, string>)[n % 10] ?? "th";
  return `${n}${suffix}`;
}

/** "+1.25" or "−0.62"; a dash when there is no value. */
export function fz(z: number | null | undefined, digits = 2): string {
  if (z === null || z === undefined || !isFinite(z)) return "—";
  const s = Math.abs(z).toFixed(digits);
  return z > 0 ? `+${s}` : z < 0 ? `−${s}` : s;
}

const SIGNALS: readonly (readonly [RvSignalKey, string])[] = [
  ["value", "Value"], ["carry", "Carry"], ["trend", "Trend"], ["macro", "Macro"],
];

function stanceClass(s: string): string {
  if (s === "overweight") return "font-semibold text-navy";
  if (s === "underweight") return "font-semibold text-[#A14E3A]";
  if (s.startsWith("lean over")) return "text-navy";
  if (s.startsWith("lean under")) return "text-[#A14E3A]";
  return "text-muted";
}

function legs(v: RvView): string {
  const long = v.hedge ? `${v.long} (hedged)` : v.long;
  return v.short ? `${long} / ${v.short}` : `${long} / cash`;
}

/** The run's signal weights as shares of their sum: what each signal is worth in
 *  a view that has all four. A view missing some spreads their share over the
 *  rest (v.weights_used). */
function nominalWeights(run: RelativeValueRun): Record<RvSignalKey, number> {
  const a = run.assumptions;
  const w = { value: a.w_value ?? 0, carry: a.w_carry ?? 0, trend: a.w_trend ?? 0, macro: a.w_macro ?? 0 };
  const total = w.value + w.carry + w.trend + w.macro || 1;
  return { value: w.value / total, carry: w.carry / total, trend: w.trend / total, macro: w.macro / total };
}

const share = (w: number) => `${Math.round(w * 100)}%`;

/** A level in its unit: a multiple to one decimal, a rate to two, a spread in bp. */
function levelValue(x: RvLevel): string {
  if (x.unit === "x") return x.value.toFixed(1);
  if (x.unit === "bp") return `${Math.round(x.value * 1e4)} bp`;
  return pct(x.value, 2);
}

/** The scorecard cell: each leg's first level, long / short, as the Legs column
 *  reads. One label when both legs share it ("CAPE 22.3 / 40.7"). */
function levelCell(levels: RvLevel[] | undefined): string {
  if (!levels?.length) return "—";
  const l = levels.find((x) => x.leg === "long");
  const s = levels.find((x) => x.leg === "short");
  if (l && s && l.label === s.label) return `${l.label} ${levelValue(l)} / ${levelValue(s)}`;
  const side = (x: RvLevel | undefined) => (x ? `${x.label} ${levelValue(x)}` : "—");
  return `${side(l)} / ${side(s)}`;
}

/** Every level of a view, with what it is and where it is from. */
function levelLine(x: RvLevel, withSource = true): string {
  const who = x.fund ? `${x.fund} ` : "";
  const src = withSource ? ` - ${x.source}${x.as_of ? `, ${x.as_of}` : ""}${x.note ? `; ${x.note}` : ""}` : "";
  return `${who}${x.label} ${levelValue(x)}${src}`;
}

// ---------------------------------------------------------------------------
// scorecard
// ---------------------------------------------------------------------------

export function Scorecard({ run, reads }: { run: RelativeValueRun; reads: Record<string, string> }) {
  const [open, setOpen] = useState<string | null>(null);
  const cols = 17;
  const nominal = nominalWeights(run);
  const neutral = Number(run.assumptions.neutral ?? 0.25);
  const strong = Number(run.assumptions.strong ?? 0.75);
  return (
    <Panel
      title="Scorecard: four signals per view, the score, and what it implies"
      caption={<>Every signal is a z-score against the pair&apos;s own history, clipped at ±3 and
        positive when it favours the long leg; navy favours the long leg, copper the short. The
        score is the weighted average of the signals a view has, at the weight under each heading;
        a view missing a signal spreads its weight over the rest. Tilts are on the long leg, scaled
        into a {pct(run.sizing.te_budget, 1)} tracking-error budget. The 36-month line is the score
        at each month-end as it stood then; rest the pointer on it for a readable chart. Click a row
        for the inputs and where each signal sits in its own history.</>}
    >
      <div className="overflow-x-auto">
        <table className="w-full border-collapse">
          <thead>
            <tr>
              <th className="th">View</th>
              <th className="th">Legs</th>
              <th className="th">Level<InfoTip metric={M.level} />
                <div className="font-mono font-normal normal-case tracking-normal text-navy3">long / short</div></th>
              <th className="th text-right">Spread<InfoTip metric={M.spread} />
                <div className="font-mono font-normal normal-case tracking-normal text-navy3">value input</div></th>
              {SIGNALS.map(([k, label]) => (
                <th key={k} className="th text-right">{label}<InfoTip metric={M[k]} />
                  <div className="font-mono font-normal normal-case tracking-normal text-navy3"
                       title={`${label} is ${share(nominal[k])} of the composite in a view with all four signals`}>
                    w {share(nominal[k])}</div></th>
              ))}
              <th className="th text-right">Score<InfoTip metric={M.score} /></th>
              <th className="th text-right">Δ 1M<InfoTip metric={M.change} /></th>
              <th className="th">Band</th>
              <th className="th">Stance</th>
              <th className="th text-right">Tilt<InfoTip metric={M.tilt} /></th>
              <th className="th text-right">TE</th>
              <th className="th text-right">10y excess<InfoTip metric={M.anchor} /></th>
              <th className="th text-right">/ risk</th>
              <th className="th">36 months<InfoTip metric={M.history} /></th>
            </tr>
          </thead>
          <tbody>
            {run.views.map((v) => {
              return (
                <Fragment key={v.id}>
                  <tr onClick={() => setOpen(open === v.id ? null : v.id)}
                      className={"cursor-pointer border-t border-lineSoft hover:bg-white "
                        + (open === v.id ? "bg-white" : "")}>
                    <td className="cell whitespace-nowrap font-sans text-[11.5px]">
                      <span className="mr-1 inline-block w-2 text-muted">{open === v.id ? "▾" : "▸"}</span>
                      {v.label}</td>
                    <td className="cell whitespace-nowrap text-muted">{legs(v)}</td>
                    <td className="cell whitespace-nowrap text-navy"
                        title={(v.levels ?? []).map((x) => levelLine(x)).join("\n") || undefined}>
                      {levelCell(v.levels)}</td>
                    <td className="cell whitespace-nowrap text-right"><SpreadCell s={v.spread} /></td>
                    {SIGNALS.map(([k]) => {
                      const z = v.signals[k]?.z ?? null;
                      return <td key={k} className="cell text-right" style={zTint(z)}>{fz(z)}</td>;
                    })}
                    <td className="cell text-right font-semibold" style={zTint(v.score)}>{fz(v.score)}</td>
                    <td className="cell text-right text-muted">{fz(v.change)}</td>
                    <td className={"cell font-sans text-[11px] " + (v.act ? "text-navy" : "text-muted")}>
                      {v.score === null ? "—" : v.act ? "act" : "hold"}</td>
                    <td className={"cell whitespace-nowrap font-sans text-[11px] " + stanceClass(v.stance)}>
                      {v.stance}</td>
                    <td className="cell text-right">{signedPct(v.tilt, 1)}</td>
                    <td className="cell text-right text-muted">{pct(v.te, 2)}</td>
                    <td className="cell text-right">{signedPct(v.anchor?.pair_excess, 1)}</td>
                    <td className="cell text-right" style={zTint(v.anchor?.per_risk)}>
                      {fz(v.anchor?.per_risk)}</td>
                    <td className="cell py-0">
                      <ScoreHistory history={v.history} label={v.label} longLeg={v.long}
                                    shortLeg={v.short ?? "cash"} neutral={neutral} strong={strong}
                                    fmt={(x) => fz(x)} />
                    </td>
                  </tr>
                  {reads[v.id] && (
                    <tr className="border-t border-dashed border-lineSoft">
                      <td colSpan={cols} className="px-2 pb-1.5 pt-0.5 pl-[22px] text-[10.5px] leading-snug text-muted">
                        <span className="mr-1.5 rounded-sm bg-lineSoft px-1 text-[9px] font-semibold uppercase tracking-wide text-navy3">
                          DeepSeek</span>{reads[v.id]}</td>
                    </tr>
                  )}
                  {open === v.id && (
                    <tr className="bg-white">
                      <td colSpan={cols} className="px-3 pb-3 pt-1">
                        <ViewDetail v={v} macro={run.macro} /></td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function rawText(s: RvSignal): string {
  return s.unit === "pct" ? pct(s.raw, 2) : fz(s.raw, 3);
}

/** Histogram axis labels: a spread in percent, or a z. */
const pctTick = (x: number) => `${x < 0 ? "−" : ""}${Math.abs(x * 100).toFixed(1)}%`;
const zTick = (x: number) => fz(x, 1);
const pctNote = (x: number) => `${x < 0 ? "−" : ""}${Math.abs(x * 100).toFixed(2)}%`;

/** How the pair's macro z was put together from the two regime proxies. */
function macroSum(s: RvSignal, macro: RelativeValueRun["macro"]): string {
  const terms: string[] = [];
  if (s.s_growth) terms.push(`growth ${fz(macro.growth.z)} × ${fz(s.s_growth, 0)}`);
  if (s.s_inflation) terms.push(`inflation ${fz(macro.inflation.z)} × ${fz(s.s_inflation, 0)}`);
  const n = Math.abs(s.s_growth ?? 0) + Math.abs(s.s_inflation ?? 0);
  return n > 1 ? `(${terms.join(" + ")}) / ${n}` : terms.join("");
}

function ViewDetail({ v, macro }: { v: RvView; macro: RelativeValueRun["macro"] }) {
  const d = v.detail ?? {};
  const used = SIGNALS.filter(([k]) => v.weights_used[k] !== undefined && v.signals[k]?.z != null);
  const spread = used.length > 0 && used.length < SIGNALS.length;
  return (
    <div className="space-y-2 text-[11px] leading-snug">
      <div className="text-muted">{v.note}. Pair: {legs(v)}
        {v.short && <>, short leg at {v.weight_short.toFixed(2)}× for equal volatility</>}
        ; pair volatility {pct(v.pair_vol, 1)}, history from {v.pair_from ?? "—"}.</div>
      {!!v.levels?.length && (
        <div>
          <span className="text-muted">Levels now: </span>
          {v.levels.map((x, i) => (
            <span key={i}>{i > 0 && <span className="text-muted"> · </span>}
              <span className="font-mono text-navy">{levelLine(x, false)}</span>
              <span className="text-muted"> ({x.source}{x.as_of ? `, ${x.as_of}` : ""}{x.note ? `; ${x.note}` : ""})</span>
            </span>
          ))}
        </div>
      )}
      {v.spread && (
        <div>
          <span className="text-muted">Spread: </span>
          <span className="font-mono text-navy">{v.spread.label} {signedPct(v.spread.value, 2)}</span>
          {v.spread.tex?.length
            ? <div className="mt-1.5 max-w-[820px] rounded border border-lineSoft bg-panel px-3 py-2.5">
                <SpreadExplain s={v.spread} /></div>
            : v.spread.note && <span className="text-muted"> - {v.spread.note}</span>}
        </div>
      )}
      {used.length > 0 && (
        <div className="font-mono">
          <span className="text-muted">Score = </span>
          {used.map(([k], i) => (
            <span key={k}>{i > 0 && " + "}{share(v.weights_used[k])} × {k} {fz(v.signals[k]!.z)}</span>
          ))}
          <span> = <b>{fz(v.score)}</b></span>
          {spread && <span className="font-sans text-muted"> - the weights are spread over the {used.length}{" "}
            signals this view has</span>}
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-4">
        {SIGNALS.map(([k, label]) => {
          const s = v.signals[k];
          const w = v.weights_used[k];
          const scored = s?.z != null && w !== undefined;
          return (
            <div key={k} className="rounded border border-lineSoft bg-panel px-2.5 py-2">
              <div className="mb-0.5 flex items-baseline justify-between gap-2">
                <div className="label">{label} <span className="font-mono normal-case tracking-normal">
                  {fz(s?.z ?? null)}</span></div>
                <div className="font-mono text-[10px] text-navy3"
                     title={scored ? `${share(w)} of the composite: ${fz(w * s!.z!)} of the ${fz(v.score)} score`
                       : "Not in this view's score"}>
                  {scored ? <>w {share(w)} → <span className="text-navy">{fz(w * s!.z!)}</span></> : "w 0%"}
                </div>
              </div>
              {!s ? <div className="text-muted">No {k} signal for this view; its weight goes to the
                others.</div> : (
                <>
                  {s.label && <div className="text-navy">{s.label}</div>}
                  {s.raw !== undefined && s.raw !== null && (
                    <div className="font-mono">now {rawText(s)} · mean {s.unit === "pct" ? pct(s.mean, 2)
                      : fz(s.mean, 3)} · {ordinal(s.pct)} percentile</div>
                  )}
                  {k === "trend" && (
                    <div className="font-mono">12-1M {signedPct(s.ret, 1)} · vol {pct(s.vol, 1)}
                      {s.above_sma !== null && s.above_sma !== undefined &&
                        <> · {s.above_sma ? "above" : "below"} 10M avg</>}</div>
                  )}
                  {k === "macro" && (
                    <div className="font-mono">{macroSum(s, macro)} = {fz(s.z)}</div>
                  )}
                  {s.dist && s.unit === "z" && (
                    <div className="font-mono">now {fz(s.dist.current)} · mean {fz(s.dist.mean)} ·{" "}
                      {ordinal(s.dist.pct)} percentile</div>
                  )}
                  {s.dist && (
                    <>
                      <SignalHistogram dist={s.dist} fmt={s.unit === "pct" ? pctTick : zTick}
                                       pctLabel={ordinal(s.dist.pct)} label={`${v.label}, ${k}`} />
                      <RangeNote dist={s.dist} fmt={s.unit === "pct" ? pctNote : (x) => fz(x)} />
                      <div className="text-muted">{s.dist.n} months, {s.dist.from} to {s.dist.to}
                        {s.unit === "z" ? <>, of this {k} z</> : null}; shaded: the outer 2.5% each side</div>
                    </>
                  )}
                  {!s.dist && s.n ? <div className="text-muted">{s.n} months from {s.from}, to {s.as_of}</div> : null}
                  {s.how && <div className="mt-0.5 text-muted">{s.how}</div>}
                  {k === "macro" && (
                    <div className="mt-0.5 text-muted">Growth here is {macro.growth.how}: financial
                      conditions, not output. Inflation is the {macro.inflation.how}.</div>
                  )}
                </>
              )}
            </div>
          );
        })}
      </div>
      {SIGNALS.some(([k]) => v.signals[k] && !v.signals[k]!.dist) && (
        <div className="text-muted">This run was stored before the histograms were added; run the scores
          again to see where each signal sits in its history.</div>
      )}
      {v.id === "us_eq_vs_tips" && d.cape !== undefined && (
        <div className="font-mono text-muted">Shiller CAPE {Number(d.cape).toFixed(1)} ({d.cape_as_of}) ·
          TIPS real {pct(d.tips_real as number, 2)} · excess CAPE yield on TIPS{" "}
          {pct(d.ecy_tips as number, 2)} · on Shiller&apos;s real rate {pct(d.ecy_shiller as number, 2)}</div>
      )}
      {v.id === "tips_vs_nominal" && d.breakeven !== undefined && (
        <div className="font-mono text-muted">Breakeven {pct(d.breakeven as number, 2)} ({d.breakeven_as_of}) ·
          CPI, 3 months annualised {pct(d.cpi_3m as number, 1)} ({d.cpi_as_of}) · TIPS real{" "}
          {pct(d.tips_real as number, 2)}. TIPS accrue CPI, which runs above the Fed&apos;s PCE target.</div>
      )}
      {v.id === "duration" && d.term_premium !== undefined && (
        <div className="font-mono text-muted">ACM term premium {pct(d.term_premium as number, 2)} ·
          10y {pct(d.dgs10 as number, 2)} · fed funds {pct(d.cash as number, 2)}</div>
      )}
      {v.anchor && (
        <div className="font-mono text-muted">Ten-year anchor: long {signedPct(v.anchor.long_excess, 2)}
          {v.anchor.short_excess !== null && <>, short {signedPct(v.anchor.short_excess, 2)}</>} over cash
          → pair {signedPct(v.anchor.pair_excess, 2)}, {fz(v.anchor.per_risk)} per unit of risk.</div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// classes
// ---------------------------------------------------------------------------

export function ClassesTable({ rows }: { rows: RvClassRow[] }) {
  const max = Math.max(0.01, ...rows.map((r) => Math.abs(r.per_risk ?? 0)));
  return (
    <Panel title="Ten-year attractiveness beside each class's own trend"
           caption="Ranked by expected excess return over cash per unit of volatility, from the latest
             Ten-Year Forecasts run; TIPS, high yield and investment grade from their yields. The trend
             columns are each fund's own excess return.">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse">
          <thead>
            <tr>
              <th className="th">#</th>
              <th className="th">Class</th>
              <th className="th">Fund</th>
              <th className="th text-right">10y exp.</th>
              <th className="th text-right">Excess</th>
              <th className="th text-right">Vol</th>
              <th className="th text-right">/ risk<InfoTip metric={M.per_risk} /></th>
              <th className="th w-28" />
              <th className="th text-right">Trend<InfoTip metric={M.trend} /></th>
              <th className="th text-right">12-1M</th>
              <th className="th">10M avg</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const w = r.per_risk === null ? 0 : (Math.abs(r.per_risk) / max) * 50;
              return (
                <tr key={r.fund} className="border-t border-lineSoft" title={r.source}>
                  <td className="cell text-muted">{r.rank}</td>
                  <td className="cell whitespace-nowrap font-sans text-[11.5px]">{r.label}</td>
                  <td className="cell text-muted">{r.fund}</td>
                  <td className="cell text-right">{pct(r.expected, 1)}</td>
                  <td className="cell text-right">{signedPct(r.excess, 1)}</td>
                  <td className="cell text-right text-muted">{pct(r.vol, 1)}</td>
                  <td className="cell text-right font-semibold">{fz(r.per_risk)}</td>
                  <td className="cell">
                    <div className="relative h-2.5 w-28">
                      <div className="absolute left-1/2 top-0 h-full w-px bg-line" />
                      {r.per_risk !== null && (
                        <div className="absolute top-0 h-full rounded-sm"
                             style={{ width: `${w}%`, left: r.per_risk >= 0 ? "50%" : `${50 - w}%`,
                                      background: r.per_risk >= 0 ? "#2F4D73" : "#C2703D" }} />
                      )}
                    </div>
                  </td>
                  <td className="cell text-right" style={zTint(r.trend_z)}>{fz(r.trend_z)}</td>
                  <td className="cell text-right">{signedPct(r.ret_12_1, 1)}</td>
                  <td className="cell font-sans text-[11px] text-muted">
                    {r.above_sma === null ? "—" : r.above_sma ? "above" : "below"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------------------
// credit and macro
// ---------------------------------------------------------------------------

export function CreditPanel({ credit }: { credit: NonNullable<RelativeValueRun["credit"]> }) {
  const bp = (x: number | null | undefined) =>
    x === null || x === undefined || !isFinite(x) ? "—" : `${Math.round(x * 1e4)}`;
  const row = (name: string, l: RvCreditLeg) => (
    <tr className="border-t border-lineSoft">
      <td className="cell whitespace-nowrap font-sans text-[11.5px]">{name}</td>
      <td className="cell text-right">{bp(l.spread)}</td>
      <td className="cell text-right">{pct(l.pd, 1)}</td>
      <td className="cell text-right">{bp(l.el)}</td>
      <td className="cell text-right font-semibold">{bp(l.excess)}</td>
      <td className="cell text-right">{pct(l.pd_star, 1)}</td>
      <td className="cell text-right">{l.cover === null ? "—" : `${l.cover.toFixed(1)}×`}</td>
      <td className="cell text-right">{bp(l.cushion)}</td>
    </tr>
  );
  return (
    <Panel title="Credit after expected losses"
           caption={<>ICE BofA OAS on {credit.as_of}; LGD {pct(credit.hy.lgd, 0)}, spread duration
             HY {credit.hy.spread_duration}, IG {credit.ig.spread_duration}. HY OAS{" "}
             {signedPct(credit.hy_oas_change_3m, 0)} in three months; CCC {Math.round((credit.ccc_oas ?? 0) * 1e4)} bp,
             BBB {Math.round((credit.bbb_oas ?? 0) * 1e4)} bp. The OAS history starts on {credit.oas_from}.</>}
           actions={<InfoTip metric={M.credit} />}>
      <table className="w-full border-collapse">
        <thead>
          <tr>
            <th className="th" />
            <th className="th text-right">OAS bp</th>
            <th className="th text-right">PD</th>
            <th className="th text-right">EL bp</th>
            <th className="th text-right">Excess bp</th>
            <th className="th text-right">PD*</th>
            <th className="th text-right">Cover</th>
            <th className="th text-right">Cushion bp</th>
          </tr>
        </thead>
        <tbody>
          {row("High yield", credit.hy)}
          {row("High yield, lower PD", credit.hy_low_pd)}
          {row("Investment grade", credit.ig)}
        </tbody>
      </table>
    </Panel>
  );
}

/** The four quadrants by direction, inflation rising on the top row and growth
 *  accelerating in the right column, with what tends to do well in each. */
const QUADRANTS: readonly (readonly [RvRegime["growth"], RvRegime["inflation"], string, string])[] = [
  ["slowing", "rising", "Growth slowing, inflation rising", "cash, TIPS, gold"],
  ["accelerating", "rising", "Growth accelerating, inflation rising", "commodities, value"],
  ["slowing", "falling", "Growth slowing, inflation falling", "government bonds"],
  ["accelerating", "falling", "Growth accelerating, inflation falling", "equities, credit"],
];

/** The regime of a run, or null for one stored with the old sign-only names. */
export function regimeOf(macro: RelativeValueRun["macro"]): RvRegime | null {
  return macro.regime && typeof macro.regime === "object" ? macro.regime : null;
}

/** The regime as the metric card shows it: short, growth first. */
export function regimeShort(r: RvRegime | null): string {
  if (!r) return "—";
  return r.quadrant === null && r.growth === "steady" && r.inflation === "steady"
    ? "no clear regime" : `${r.growth} / ${r.inflation}`;
}

export function MacroPanel({ macro }: { macro: RelativeValueRun["macro"] }) {
  const r = regimeOf(macro);
  // A quadrant both axes point to is filled; with one axis clear, its row or
  // column is outlined, since the other axis does not choose between the two.
  const state = (g: string, i: string): "on" | "half" | "off" => {
    if (!r) return "off";
    if (r.quadrant === `${g}_${i}`) return "on";
    if (r.quadrant === null && ((r.growth === "steady" && r.inflation === i)
      || (r.inflation === "steady" && r.growth === g))) return "half";
    return "off";
  };
  const band = r ? `±${r.band.toFixed(1)}` : "";
  return (
    <Panel title="Macro regime: which way growth and inflation are moving" actions={<InfoTip metric={M.regime} />}
           caption={<>Growth {fz(macro.growth.z)}: {macro.growth.how}. Inflation {fz(macro.inflation.z)}:{" "}
             {macro.inflation.how}. Both are momentum against their own history, not the level of
             output or prices; inside {band || "the band"} an axis counts as steady.
             {macro.vix && <> VIX {macro.vix.level.toFixed(1)}, z {fz(macro.vix.z)},{" "}
               {ordinal(macro.vix.pct)} percentile since 2000.</>}</>}>
      <div className="mb-1.5 text-[12px] font-medium text-navy">
        {r ? (r.quadrant === null && r.growth === "steady" && r.inflation === "steady"
          ? <>No clear regime: growth {fz(macro.growth.z)} and inflation {fz(macro.inflation.z)} are both
              inside {band}</>
          : <>{r.label[0].toUpperCase() + r.label.slice(1)}</>)
          : <span className="font-normal text-muted">This run was stored with the old sign-only quadrant
              names; run the scores again for the directional reading.</span>}
      </div>
      <div className="grid grid-cols-2 gap-1 text-[11px]">
        {QUADRANTS.map(([g, i, name, what]) => {
          const s = state(g, i);
          return (
            <div key={`${g}_${i}`} className={"rounded border px-2 py-1.5 " + (s === "on"
              ? "border-navy bg-navy text-white" : s === "half" ? "border-navy2 bg-navy/5 text-navy"
              : "border-lineSoft bg-white text-muted")}>
              <div className="font-medium">{name}</div>
              <div className={s === "on" ? "text-white/80" : ""}>tends to favour {what}</div>
            </div>
          );
        })}
      </div>
      <div className="mt-1 flex justify-between text-[10px] text-muted">
        <span>↑ inflation rising, top row</span><span>growth accelerating →, right column</span>
      </div>
    </Panel>
  );
}

// ---------------------------------------------------------------------------
// the summary
// ---------------------------------------------------------------------------

export function SummaryPanel({
  summary, configured, model, busy, onSummarise, error, unverified, runId,
}: {
  summary: RvSummary | null;
  configured: boolean;
  model: string;
  busy: { elapsed: number } | null;
  onSummarise: (force: boolean) => void;
  error: string | null;
  unverified: string[];
  runId: string | undefined;
}) {
  const action = !configured ? null : (
    <button className="btn-ghost" disabled={!!busy || !runId} onClick={() => onSummarise(!!summary)}>
      {busy ? `Writing… ${Math.round(busy.elapsed)}s` : summary ? "Regenerate" : "Summarise with DeepSeek"}
    </button>
  );
  const c = summary?.content;
  return (
    <Panel title="Summary" actions={action}
           caption={c ? <>DeepSeek {summary!.model}, {summary!.created_at.slice(0, 16).replace("T", " ")},{" "}
             {summary!.attempts === 1 ? "first attempt" : `${summary!.attempts} attempts`}. It reads the
             scorecard; every number in it was checked against this run&apos;s data, and the stances
             are the pipeline&apos;s.</>
             : configured ? <>DeepSeek ({model}) reads this run&apos;s scorecard. Every number it writes
               is checked against the data; a summary that quotes a figure the run does not contain is
               refused.</>
             : <>No DeepSeek key is configured on the server (DEEPSEEK_API_KEY); the scores below do not
               depend on it.</>}>
      {error && (
        <div className="mb-2 rounded border border-fail/30 bg-fail/5 p-2 text-[11.5px] text-fail">
          {error}{unverified.length > 0 && <> Numbers not in the data: {unverified.join(", ")}.</>}</div>
      )}
      {c ? (
        <div className="space-y-2">
          <p className="text-[13px] font-medium leading-snug text-navy">{c.headline}</p>
          <div className="grid gap-3 text-[11.5px] leading-snug md:grid-cols-2">
            <div><div className="label mb-0.5">Timing</div>{c.timing}</div>
            <div><div className="label mb-0.5">Ten-year anchor</div>{c.classes}</div>
            {c.risks.length > 0 && (
              <div><div className="label mb-0.5">What would change it</div>
                <ul className="list-disc space-y-0.5 pl-4">{c.risks.map((r, i) => <li key={i}>{r}</li>)}</ul></div>
            )}
            {c.caveats.length > 0 && (
              <div><div className="label mb-0.5">Read with care</div>
                <ul className="list-disc space-y-0.5 pl-4 text-muted">
                  {c.caveats.map((r, i) => <li key={i}>{r}</li>)}</ul></div>
            )}
          </div>
        </div>
      ) : !error && configured && (
        <p className="text-[11.5px] text-muted">No summary of this run yet.</p>
      )}
    </Panel>
  );
}
