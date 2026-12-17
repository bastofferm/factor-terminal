"use client";

/**
 * The pieces of Return Forecasts > Macro: a tile per macro variable, laid out
 * by region (a region's five themes) or by topic (one theme across the four
 * regions), the region's growth and inflation on four quadrants, the table of
 * how each view's value and carry have moved with each variable, and the two
 * charts that open one cell of it.
 *
 * The tiles draw their history as inline SVG, like the scorecard's histograms:
 * two dozen Plotly instances to show a line each would cost more than the rest
 * of the page. Plotly is kept for the charts a reader works with, and for the
 * popout a tile opens: the series on a dated chart, with where its data comes
 * from and how the page builds it (backend/pipeline/macro_docs.py).
 *
 * Colour on a correlation is direction, as on the scorecard: navy when the two
 * move together, copper when they move apart, deeper with size. A correlation
 * inside its noise band is printed but not tinted, because a tint would claim a
 * relationship the sample cannot tell from chance.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Chart, Panel } from "@/components/Chart";
import { InfoTip } from "@/components/InfoTip";
import { Toggle } from "@/components/returns/shared";
import { RegionFlag, ThemeIcon } from "@/components/returns/MacroSymbols";
import { fz, ordinal } from "@/components/returns/RelativeValue";
import {
  MacroHistory, MacroPage, MacroRegion, MacroRegionTable, MacroSignalSeries, MacroTheme, MacroVariable,
  RvRegime,
} from "@/lib/api";
import { EPISODES, episodeLayout } from "@/lib/episodes";
import { MACRO_METRICS as MM } from "@/lib/macroMetrics";

export const THEME_COLOUR: Record<MacroTheme, string> = {
  inflation: "#C2703D",
  growth: "#5B8C5A",
  conditions: "#8B5E83",
  rates: "#2F4D73",
  equity: "#9A8A2F",
};

const NAVY = "47,77,115";
const COPPER = "194,112,61";
const VALUE_COLOUR = "#2F4D73";
const CARRY_COLOUR = "#6B86A8";

export type Mode = "changes" | "levels";
export type SignalKey = "value" | "carry";

// ---------------------------------------------------------------------------
// regions
// ---------------------------------------------------------------------------

/** A run stored before the regions has US variables only, one table, and its
 *  missing series as plain labels; these read either shape. */
export function regionOf(v: Pick<MacroVariable, "region">): MacroRegion {
  return v.region ?? "us";
}

export function regionsOf(h: MacroHistory): { id: MacroRegion; label: string; note: string }[] {
  return h.regions?.length ? h.regions : [{ id: "us", label: "United States", note: "" }];
}

export function regionTable(h: MacroHistory, region: MacroRegion): MacroRegionTable {
  const cm = h.comovement;
  if (cm.regions) return cm.regions[region] ?? emptyTable(cm.rows.length);
  if (region === "us" && cm.cols && cm.levels && cm.changes) {
    return { cols: cm.cols, levels: cm.levels, changes: cm.changes };
  }
  return emptyTable(cm.rows.length);
}

function emptyTable(rows: number): MacroRegionTable {
  const t = { rho: Array.from({ length: rows }, () => []), band: Array.from({ length: rows }, () => []),
              n: Array.from({ length: rows }, () => []), n_eff: Array.from({ length: rows }, () => []) };
  return { cols: [], levels: t, changes: t };
}

export function missingIn(h: MacroHistory, region: MacroRegion): string[] {
  return h.missing.map((m) => (typeof m === "string" ? { region: "us" as MacroRegion, label: m } : m))
    .filter((m) => m.region === region).map((m) => m.label);
}

// ---------------------------------------------------------------------------
// formatting
// ---------------------------------------------------------------------------

/** Rates and spreads to two decimals of a percent, other rates to one. */
function pctDigits(v: Pick<MacroVariable, "id" | "theme">): number {
  return v.theme === "rates" || v.id === "hy_oas" || v.id === "breakeven_10y" ? 2 : 1;
}

export function fmtLevel(x: number | null | undefined, v: Pick<MacroVariable, "id" | "theme" | "unit">): string {
  if (x === null || x === undefined || !isFinite(x)) return "—";
  if (v.unit === "pct") {
    const s = Math.abs(x * 100).toFixed(pctDigits(v));
    return `${x < 0 ? "−" : ""}${s}%`;
  }
  if (v.unit === "z") return fz(x);
  if (v.unit === "x") return x.toFixed(1);
  const d = v.id === "vix" ? 1 : 2;
  return `${x < 0 ? "−" : ""}${Math.abs(x).toFixed(d)}`;
}

/** A change in the variable's own unit: percentage points for a rate. */
export function fmtChange(x: number | null | undefined, v: Pick<MacroVariable, "id" | "theme" | "unit">): string {
  if (x === null || x === undefined || !isFinite(x)) return "—";
  const [k, d] = v.unit === "pct" ? [100, pctDigits(v)] : v.unit === "x" ? [1, 1] : [1, v.id === "vix" ? 1 : 2];
  return signed(x * k, d) + (v.unit === "pct" ? " pp" : "");
}

/** A signed number to `d` decimals; one that rounds to zero carries no sign. */
function signed(x: number, d: number): string {
  const s = Math.abs(x).toFixed(d);
  return (Number(s) === 0 ? "" : x > 0 ? "+" : "−") + s;
}

/** "Oct 2026" from an ISO month-end. */
export function monthLabel(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso + "T00:00:00Z");
  return d.toLocaleDateString("en-US", { month: "short", year: "numeric", timeZone: "UTC" });
}

function rhoText(r: number): string {
  const s = Math.abs(r).toFixed(2).replace(/^0/, "");
  return r < 0 ? `−${s}` : s;
}

/** Twelve-month differences of a monthly array; null where either end is missing. */
export function diff(values: (number | null)[], k: number): (number | null)[] {
  return values.map((x, i) => {
    const y = i >= k ? values[i - k] : null;
    return x === null || y === null ? null : x - y;
  });
}

// ---------------------------------------------------------------------------
// a variable as a tile
// ---------------------------------------------------------------------------

/**
 * The line of one series across the page's months, with the market episodes
 * shaded behind it and a readout under the pointer. Gaps stay gaps.
 */
function MiniSeries({
  months, values, colour, width = 240, height = 46, hover, onHover, scale, synced = false,
}: {
  months: string[];
  values: (number | null)[];
  colour: string;
  width?: number;
  height?: number;
  hover: number | null;
  onHover: (i: number | null) => void;
  /** A range shared with other tiles; by default the line's own. */
  scale?: { lo: number; hi: number };
  /** The pointer is shared with other tiles: mark its month even where this line has none. */
  synced?: boolean;
}) {
  const n = values.length;
  const finite = values.filter((v): v is number => v !== null && isFinite(v));
  if (finite.length < 2) return <div style={{ height }} />;
  const lo = scale?.lo ?? Math.min(...finite), hi = scale?.hi ?? Math.max(...finite);
  const span = hi - lo || 1;
  const pad = 2;
  const x = (i: number) => (i / (n - 1)) * width;
  const y = (v: number) => pad + (1 - (v - lo) / span) * (height - 2 * pad);

  let d = "";
  let pen = false;
  values.forEach((v, i) => {
    if (v === null || !isFinite(v)) { pen = false; return; }
    d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
    pen = true;
  });
  const t0 = new Date(months[0]).getTime(), t1 = new Date(months[n - 1]).getTime();
  const tx = (iso: string) => ((new Date(iso).getTime() - t0) / (t1 - t0 || 1)) * width;
  let last = n - 1;
  while (last > 0 && (values[last] === null || !isFinite(values[last]!))) last--;
  const h = hover !== null && values[hover] !== null ? hover : null;
  const cross = synced ? hover : h;

  return (
    <svg width="100%" height={height} viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none"
         className="block cursor-crosshair overflow-visible" aria-hidden="true"
         onMouseMove={(e) => {
           const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
           const i = Math.round(((e.clientX - r.left) / r.width) * (n - 1));
           onHover(Math.max(0, Math.min(n - 1, i)));
         }}
         onMouseLeave={() => onHover(null)}>
      {EPISODES.map((ep) => {
        const a = Math.max(0, tx(ep.start)), b = Math.min(width, tx(ep.end));
        return b > a ? <rect key={ep.label} x={a} y={0} width={Math.max(b - a, 1)} height={height}
                             fill="#8C3A2E" opacity={0.06} /> : null;
      })}
      {lo < 0 && hi > 0 && (
        <line x1={0} x2={width} y1={y(0)} y2={y(0)} stroke="#DDD8CD" strokeWidth={0.75}
              strokeDasharray="2 2" vectorEffect="non-scaling-stroke" />
      )}
      <path d={d} fill="none" stroke={colour} strokeWidth={1.25} strokeLinejoin="round"
            vectorEffect="non-scaling-stroke" />
      {cross === null
        ? <circle cx={x(last)} cy={y(values[last]!)} r={1.8} fill={colour} />
        : <>
            <line x1={x(cross)} x2={x(cross)} y1={0} y2={height} stroke="#9AA0AB" strokeWidth={0.75}
                  vectorEffect="non-scaling-stroke" />
            {h !== null && <circle cx={x(h)} cy={y(values[h]!)} r={2} fill={colour} />}
          </>}
    </svg>
  );
}

const REGION_NAME: Record<MacroRegion, string> = {
  us: "United States", eu: "Euro area", jp: "Japan", em: "Emerging markets",
};
const THEME_NAME: Record<MacroTheme, string> = {
  inflation: "Inflation", growth: "Growth", conditions: "Financial conditions", rates: "Interest rates",
  equity: "Equity market",
};

/** What each kind of series is, as the popout's tag and its one-line gloss. */
const KIND: Record<NonNullable<MacroVariable["kind"]>, { label: string; note: string; style: string }> = {
  published: { label: "Published", note: "The source's own series, read at month-end.",
               style: "border-line bg-white text-muted" },
  derived: { label: "Derived", note: "One published series through a standard transformation.",
             style: "border-navy3/40 bg-lineSoft/60 text-navy" },
  constructed: { label: "Constructed", note: "Our own calculation: from several series, from fund prices "
                   + "or from a model.",
                 style: "border-[#C2703D]/50 bg-[#C2703D]/10 text-[#8A4A22]" },
};

/** Plotly's number format and suffix for a variable's values on the chart. */
function chartFormat(v: MacroVariable): { scale: number; fmt: string; suffix: string; axis: string } {
  if (v.unit === "pct") {
    return { scale: 100, fmt: `.${pctDigits(v)}f`, suffix: "%", axis: "percent" };
  }
  if (v.unit === "x") return { scale: 1, fmt: ".1f", suffix: "×", axis: "multiple" };
  if (v.unit === "z") return { scale: 1, fmt: ".2f", suffix: "", axis: "z-score" };
  return { scale: 1, fmt: v.id === "vix" ? ".1f" : ".2f", suffix: "", axis: "index" };
}

// ---------------------------------------------------------------------------
// a variable's months as a histogram, and today in it
// ---------------------------------------------------------------------------

/** What the popout's histogram counts: the month-end readings themselves, or
 *  each month's change over twelve months, as a percentage of the earlier
 *  reading or in the series' own unit. */
type HistMode = "level" | "pct" | "abs";
const HIST_MODES = [["level", "Level"], ["pct", "% chg"], ["abs", "Abs chg"]] as const;
/** The horizon of the changes: the tiles' and the figures' 12-month change. */
const CHANGE_K = 12;
const HIST_TITLES: Record<HistMode, string> = {
  level: "The month-end readings themselves.",
  pct: "Each month against the same month a year earlier, as a percentage of the earlier reading: "
     + "x(t) / x(t−12) − 1.",
  abs: "Each month less the same month a year earlier, in the series' own unit (percentage points for "
     + "a rate): x(t) − x(t−12).",
};
/** The last choice, kept while the page is open, so a reader going from tile to
 *  tile keeps the view they picked. */
let lastHistMode: HistMode = "level";

/** Each month's change over k months, the way the latest one is computed
 *  (backend/core/macro.py `snapshot`): against the month k back, or k+1 back
 *  where a release was skipped, no further. As a share of the earlier reading
 *  with `pct`, else a difference. */
function changes(values: (number | null)[], k: number, pct: boolean): (number | null)[] {
  return values.map((x, i) => {
    if (x === null || !isFinite(x)) return null;
    for (const lag of [k, k + 1]) {
      const y = i >= lag ? values[i - lag] : null;
      if (y !== null && isFinite(y)) return pct ? x / y - 1 : x - y;
    }
    return null;
  });
}

/** Why a percentage change is not offered for a series, or null where it is: a
 *  change from a reading at or below zero divides by zero or flips its sign. */
function pctBlocked(v: MacroVariable): string | null {
  if (v.unit === "z") return "A z-score has no zero to measure a percentage from. Use Abs chg.";
  const s = v.values.filter((x): x is number => x !== null && isFinite(x));
  if (!s.length) return null;
  const min = Math.min(...s);
  return min > 0 ? null
    : `Not defined for this series: it reaches ${fmtLevel(min, v)}, and a percentage change from a `
      + "reading at or below zero divides by zero or flips sign. Use Abs chg.";
}

/** A change as a percentage of the earlier reading, signed. */
function fmtPctChange(x: number): string {
  return isFinite(x) ? `${signed(x * 100, 1)}%` : "—";
}

/** The months the popout shows, binned. Same rules as the scorecard's
 *  histograms (backend/core/relative_value.py `distribution`): equal-width bins
 *  over the history's range and today's value both, today's percentile as the
 *  share of months at or below it, quantiles by linear interpolation (numpy's
 *  default). The tails here are the outer 5% on each side, not 2.5%. */
interface Dist {
  lo: number; hi: number; counts: number[];
  cur: number; pct: number; mean: number; n: number;
  p05: number; p95: number;
}

function quantile(sorted: number[], p: number): number {
  const h = (sorted.length - 1) * p;
  const i = Math.floor(h);
  return i + 1 < sorted.length ? sorted[i] + (h - i) * (sorted[i + 1] - sorted[i]) : sorted[i];
}

/** `values` binned, with `current` on it; without one, the last value is today. */
function histDist(values: (number | null)[], current?: number | null, pctKnown?: number | null): Dist | null {
  const s = values.filter((x): x is number => x !== null && isFinite(x));
  if (s.length < 2) return null;
  // The stored months are rounded to six significant figures (pipeline/macro.py
  // `_values`) and the latest reading is not; rounded the same way, the latest
  // month counts as at or below itself. The percentile printed is still the
  // tile's own where the run has one: a month that rounds onto today's value
  // would otherwise count here and not there. A change is computed here from
  // the stored months, so the last one is today's as it stands.
  const cur = current !== null && current !== undefined && isFinite(current)
    ? Number(current.toPrecision(6)) : s[s.length - 1];
  const lo = Math.min(cur, ...s), hi = Math.max(cur, ...s);
  if (!(hi > lo)) return null;
  const n = s.length;
  // About 27 bins for 27 years of months, fewer for a short history so each
  // bar still holds a handful.
  const bins = Math.min(30, Math.max(12, Math.round(Math.sqrt(n) * 1.5)));
  const counts = new Array<number>(bins).fill(0);
  for (const x of s) counts[Math.min(bins - 1, Math.floor(((x - lo) / (hi - lo)) * bins))]++;
  const sorted = [...s].sort((a, b) => a - b);
  return {
    lo, hi, counts, cur, n,
    pct: pctKnown ?? s.filter((x) => x <= cur).length / n,
    mean: s.reduce((a, b) => a + b, 0) / n,
    p05: quantile(sorted, 0.05), p95: quantile(sorted, 0.95),
  };
}

/** Round tick values across [lo, hi]: steps of 1, 2 or 5 times a power of ten. */
function niceTicks(lo: number, hi: number, target = 5): number[] {
  const raw = (hi - lo) / target;
  const mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 5, 10].map((k) => k * mag).find((s) => s >= raw) ?? 10 * mag;
  const out: number[] = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi + step * 1e-9; t += step) out.push(Math.round(t / step) * step);
  return out;
}

/** The element's width in CSS pixels, kept current: the histogram draws at 1:1
 *  so its labels stay the size of the page's text at any popout width. */
function useWidth<T extends HTMLElement>(): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    setW(Math.round(el.getBoundingClientRect().width));
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width)));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

const RED = "#DC2626";
/** Height of the popout's two plots, the dated chart and the histogram. */
const PLOT_H = 236;
/** The row over the histogram that says whether today is extreme; the
 *  histogram is that much shorter, so the two panels end level. */
const NOTE_H = 24;

/** Width of a character of the histogram's 9.5px monospace labels, near enough
 *  to keep two labels apart. */
const CH = 5.4;

/**
 * Every month the popout shows, as a histogram, with today on it: the readings
 * themselves or their twelve-month changes, which `fmt` prints. The outer 5%
 * of months on each side is tinted red behind a dashed cutoff, so a dot in the
 * tint is a value the history has rarely seen; bars at or below today's are
 * drawn darker, so the dark share of the area is the percentile printed above
 * the dot. The bars rise on opening, the dot runs in from the left edge to
 * today, then blinks.
 */
function Histogram({ d, fmt, asOf, label, noun, height }: {
  d: Dist; fmt: (x: number) => string; asOf: string | null | undefined; label: string;
  /** What one count is, for the tooltips: "month", or "12-month change". */
  noun: string;
  height: number;
}) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const H = height, padX = 12, top = 34, base = H - 32;
  const bins = d.counts.length;
  const span = d.hi - d.lo;
  const max = Math.max(1, ...d.counts);
  const plotW = Math.max(1, W - 2 * padX);
  const bw = plotW / bins;
  const x = (val: number) => padX + ((val - d.lo) / span) * plotW;
  const cx = x(d.cur);
  const curBin = Math.min(bins - 1, Math.max(0, Math.floor(((d.cur - d.lo) / span) * bins)));
  const x05 = x(d.p05), x95 = x(d.p95);
  const meanX = x(d.mean);
  // Ticks stay clear of the range's two ends, printed flush with the frame.
  const loEnd = padX + fmt(d.lo).length * CH + 6, hiEnd = W - padX - fmt(d.hi).length * CH - 6;
  const ticks = niceTicks(d.lo, d.hi, Math.max(3, Math.round(plotW / 90)))
    .filter((t) => x(t) - (fmt(t).length * CH) / 2 > loEnd && x(t) + (fmt(t).length * CH) / 2 < hiEnd);
  // Today's tag sits over the dot but inside the frame; the cutoff labels sit
  // under it, each beside its line: both inside the middle 90% where they fit
  // there, else both outside it, else both to one side, whichever first keeps
  // them in the frame, apart, and off the other's line. Failing all four, both
  // go inside and the 95th a row higher. A narrow middle 90% (a series that
  // spikes now and then, like the Chicago Fed index) had them print over each
  // other.
  const l05 = `5th pct ${fmt(d.p05)}`, l95 = `95th pct ${fmt(d.p95)}`;
  const w05 = l05.length * CH, w95 = l95.length * CH;
  type Side = "in" | "out";
  const at05 = (s: Side) => (s === "in" ? [x05 + 4, x05 + 4 + w05] : [x05 - 4 - w05, x05 - 4]);
  const at95 = (s: Side) => (s === "in" ? [x95 - 4 - w95, x95 - 4] : [x95 + 4, x95 + 4 + w95]);
  const sides = ([["in", "in"], ["out", "out"], ["in", "out"], ["out", "in"]] as [Side, Side][]).find(([s05, s95]) => {
    const [a, b] = [at05(s05), at95(s95)];
    return a[0] >= padX && a[1] <= W - padX && b[0] >= padX && b[1] <= W - padX
      && (a[1] + 8 <= b[0] || b[1] + 8 <= a[0]) && !(a[0] < x95 && x95 < a[1]) && !(b[0] < x05 && x05 < b[1]);
  });
  const [s05, s95]: [Side, Side] = sides ?? ["in", "in"];
  const fit = (at: number, w: number, anchor: "start" | "end") =>
    anchor === "start" ? Math.min(at, W - padX - w) : Math.max(at, padX + w);
  const a05 = s05 === "in" ? "start" : "end", a95 = s95 === "in" ? "end" : "start";
  const cutoffs: { xx: number; label: string; tx: number; anchor: "start" | "end"; ty: number }[] = [
    { xx: x05, label: l05, anchor: a05, ty: top + 6, tx: fit(s05 === "in" ? x05 + 4 : x05 - 4, w05, a05) },
    { xx: x95, label: l95, anchor: a95, ty: sides ? top + 6 : top - 7,
      tx: fit(s95 === "in" ? x95 - 4 : x95 + 4, w95, a95) },
  ];
  const tag = `${monthLabel(asOf)}: ${fmt(d.cur)} · ${ordinal(d.pct)} pct`;
  const tagW = tag.length * 6.4;
  const tagX = Math.min(W - padX - tagW / 2, Math.max(padX + tagW / 2, cx));
  const bar = (i: number) => fmt(d.lo + (i / bins) * span) + " to " + fmt(d.lo + ((i + 1) / bins) * span);
  const meanW = (`mean ${fmt(d.mean)}`.length * CH) / 2;

  return (
    <div ref={ref} className="w-full" style={{ height: H }}>
      {W > 0 && (
        <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block overflow-visible" role="img"
             aria-label={`${label}: histogram of ${d.n} ${noun}s; latest ${fmt(d.cur)}, the ${ordinal(d.pct)} `
               + `percentile; 90% between ${fmt(d.p05)} and ${fmt(d.p95)}`}>
          <g className="hist-fade">
            <rect x={padX} y={top - 4} width={Math.max(0, x05 - padX)} height={base - top + 4} fill={RED} opacity={0.07} />
            <rect x={x95} y={top - 4} width={Math.max(0, W - padX - x95)} height={base - top + 4} fill={RED} opacity={0.07} />
            {cutoffs.map((c) => (
              <g key={c.label}>
                <line x1={c.xx} x2={c.xx} y1={top - 4} y2={base} stroke={RED} strokeWidth={1}
                      strokeDasharray="3 2" opacity={0.6} />
                <text x={c.tx} y={c.ty} textAnchor={c.anchor}
                      fontSize={9.5} fill="#A33A2C" fontFamily="Consolas, ui-monospace, monospace">{c.label}</text>
              </g>
            ))}
          </g>

          {d.counts.map((c, i) => {
            const h = (c / max) * (base - top - 14);
            return c > 0 && (
              <rect key={i} className="hist-bar" x={padX + i * bw + 0.6} y={base - h} width={Math.max(bw - 1.2, 0.8)}
                    height={h} fill="#2F4D73" opacity={i <= curBin ? 0.55 : 0.18}
                    style={{ animationDelay: `${120 + i * 18}ms` }}>
                <title>{`${bar(i)}: ${c} ${noun}${c === 1 ? "" : "s"}`}</title>
              </rect>
            );
          })}

          <line x1={padX} x2={W - padX} y1={base} y2={base} stroke="#DDD8CD" strokeWidth={1} />
          <line x1={meanX} x2={meanX} y1={top + 12} y2={base} stroke="#6F7890" strokeWidth={0.8} strokeDasharray="2 2" />

          <g fontSize={9.5} fill="#6F7890" fontFamily="Consolas, ui-monospace, monospace">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={x(t)} x2={x(t)} y1={base} y2={base + 3} stroke="#DDD8CD" />
                <text x={x(t)} y={base + 14} textAnchor="middle">{fmt(t)}</text>
              </g>
            ))}
            <text x={padX} y={base + 14}>{fmt(d.lo)}</text>
            <text x={W - padX} y={base + 14} textAnchor="end">{fmt(d.hi)}</text>
            <text x={Math.min(W - padX - meanW, Math.max(padX + meanW, meanX))} y={base + 27} textAnchor="middle">
              mean {fmt(d.mean)}</text>
          </g>

          <line x1={cx} x2={cx} y1={17} y2={base} stroke={RED} strokeWidth={1} opacity={0.5} />
          <text x={tagX} y={12} textAnchor="middle" fontSize={10.5} fontWeight={600} fill={RED}
                fontFamily="Consolas, ui-monospace, monospace">{tag}</text>
          <g className="rv-dot" style={{ ["--dx" as string]: `${padX - cx}px` }}>
            <circle className="rv-ping" cx={cx} cy={base} r={4.5} fill={RED} />
            <circle className="hist-blink" cx={cx} cy={base} r={4.5} fill={RED} stroke="#FFFFFF" strokeWidth={1.2} />
          </g>
        </svg>
      )}
    </div>
  );
}

/** Whether today is in a tail, in words, as the histogram's headline. */
function ExtremeNote({ d, fmt }: { d: Dist; fmt: (x: number) => string }) {
  const above = d.cur > d.p95, below = d.cur < d.p05;
  return above || below ? (
    <span className="rounded border border-[#DC2626]/40 bg-[#DC2626]/10 px-1.5 py-px text-[10.5px] font-semibold text-[#A33A2C]">
      Extreme: {above ? "above the 95th percentile, in the highest 5%" : "below the 5th percentile, in the lowest 5%"}
    </span>
  ) : (
    <span className="rounded border border-line bg-lineSoft/60 px-1.5 py-px text-[10.5px] font-medium text-navy">
      Not extreme: inside the middle 90%, {fmt(d.p05)} to {fmt(d.p95)}
    </span>
  );
}

/**
 * A tile opened: the series on a full chart with its dates, and what a reader
 * needs to trust the number - who publishes the data, and the steps from the
 * stored data to the tile. The text is backend/pipeline/macro_docs.py's,
 * served with the run; a variable added since without an entry shows its
 * definition and source line only.
 */
function SeriesPopout({ v, months, onClose }: { v: MacroVariable; months: string[]; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const [picked, setPicked] = useState<HistMode>(lastHistMode);
  if (typeof document === "undefined") return null;

  const region = regionOf(v);
  const colour = THEME_COLOUR[v.theme];
  const f = chartFormat(v);
  const now = v.now;
  const kind = v.kind ? KIND[v.kind] : null;
  const first = v.values.findIndex((x) => x !== null);
  // The histogram: the readings, or their twelve-month changes. A percentage
  // change kept from another tile falls back to the change in the unit where
  // this series reaches zero.
  const blocked = pctBlocked(v);
  const mode: HistMode = picked === "pct" && blocked ? "abs" : picked;
  const pick = (m: HistMode) => { lastHistMode = m; setPicked(m); };
  let last = v.values.length - 1;
  while (last >= 0 && v.values[last] === null) last--;
  const series = mode === "level" ? v.values : changes(v.values, CHANGE_K, mode === "pct");
  const noChange = mode !== "level" && last >= 0 && series[last] === null;
  const dist = mode === "level" ? histDist(v.values, now?.value, now?.pct)
    : noChange ? null : histDist(series);
  const hfmt = mode === "level" ? (x: number) => fmtLevel(x, v)
    : mode === "abs" ? (x: number) => fmtChange(x, v) : fmtPctChange;
  const noun = mode === "level" ? "month" : "12-month change";
  const figures: [string, string, string?][] = now ? [
    ["Latest", fmtLevel(now.value, v), monthLabel(now.as_of)],
    ["3-month change", fmtChange(now.chg_3m, v)],
    ["12-month change", fmtChange(now.chg_12m, v)],
    ["Percentile", `${ordinal(now.pct)}`, `of ${now.n} months since ${monthLabel(now.from)}`],
    ["Range shown", `${fmtLevel(now.min, v)} to ${fmtLevel(now.max, v)}`, `average ${fmtLevel(now.mean, v)}`],
  ] : [];

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/25 p-4 backdrop-blur-[1px] md:p-8"
         onClick={onClose} role="dialog" aria-modal="true" aria-label={`${v.label}: source and construction`}>
      <div className="enter flex max-h-[94vh] w-full max-w-[920px] flex-col overflow-hidden rounded border
                      border-line bg-panel shadow-xl"
           onClick={(e) => e.stopPropagation()}>
        <header className="flex items-start justify-between gap-4 border-b border-line px-5 py-3.5"
                style={{ borderTop: `3px solid ${colour}` }}>
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
              <span className="flex items-center gap-1.5"><RegionFlag region={region} />{REGION_NAME[region]}</span>
              <span className="flex items-center gap-1.5" style={{ color: colour }}>
                <ThemeIcon theme={v.theme} />{THEME_NAME[v.theme]}</span>
              {kind && (
                <span className={"rounded border px-1.5 py-px text-[10px] font-medium uppercase tracking-wide "
                                 + kind.style} title={kind.note}>{kind.label}</span>
              )}
            </div>
            <h2 className="mt-1 text-[18px] font-semibold leading-tight text-navy">{v.label}</h2>
            <p className="mt-0.5 text-[12px] leading-snug text-[#3A4152]">{v.how}
              {v.reading && <span className="text-muted"> Reading: {v.reading}.</span>}</p>
          </div>
          <button className="btn-ghost shrink-0" onClick={onClose}>Close</button>
        </header>

        <div className="overflow-y-auto px-5 py-4">
          {figures.length > 0 && (
            <div className="grid grid-cols-2 gap-x-5 gap-y-2 sm:grid-cols-5">
              {figures.map(([k, val, sub]) => (
                <div key={k} className="min-w-0">
                  <div className="label">{k}</div>
                  <div className="font-mono text-[14px] font-semibold tabular-nums text-navy">{val}</div>
                  {sub && <div className="truncate text-[10.5px] text-muted">{sub}</div>}
                </div>
              ))}
            </div>
          )}

          <div className="mt-3 grid gap-3 md:grid-cols-2">
            <div className="min-w-0 rounded border border-lineSoft bg-white">
              <div className="flex h-7 items-center border-b border-lineSoft px-3 text-[10.5px] text-muted">
                <span className="label mr-2">History</span>
                {monthLabel(months[Math.max(first, 0)])} to {monthLabel(months[months.length - 1])}
              </div>
              <Chart height={PLOT_H}
                     data={[{
                       type: "scatter", mode: "lines", x: months, y: v.values.map((x) => (x === null ? null : x * f.scale)),
                       line: { color: colour, width: 1.6 }, connectgaps: false, name: v.short,
                       hovertemplate: `%{x|%b %Y}: %{y:${f.fmt}}${f.suffix}<extra></extra>`,
                     } as Plotly.Data]}
                     layout={{ margin: { l: 52, r: 14, t: 8, b: 30 }, showlegend: false, hovermode: "x",
                               yaxis: { title: { text: f.axis }, zeroline: true, zerolinecolor: "#DDD8CD",
                                        ticksuffix: f.suffix === "%" ? "%" : "" },
                               xaxis: { type: "date", range: [months[Math.max(first, 0)], months[months.length - 1]] } }}
                     episodes={episodeLayout(months[Math.max(first, 0)], months[months.length - 1], { labels: true })} />
            </div>
            <div className="min-w-0 rounded border border-lineSoft bg-white">
              <div className="flex h-7 items-center justify-between gap-2 border-b border-lineSoft px-3 text-[10.5px] text-muted">
                <span className="truncate"><span className="label mr-2">Distribution</span>
                  {dist ? (mode === "level" ? `${dist.n} months` : `${dist.n} 12-month changes`) : ""}</span>
                <Toggle label="Histogram of" value={mode} onChange={pick} options={HIST_MODES} titles={HIST_TITLES}
                        disabled={blocked ? { pct: blocked } : undefined} />
              </div>
              <div className="flex items-center px-3" style={{ height: NOTE_H }}>
                {dist && <ExtremeNote d={dist} fmt={hfmt} />}
              </div>
              <div className="px-1">
                {dist ? <Histogram key={mode} d={dist} fmt={hfmt} asOf={now?.as_of} label={v.label} noun={noun}
                                   height={PLOT_H - NOTE_H} />
                      : <div className="grid place-items-center px-4 text-center text-[11px] text-muted"
                             style={{ height: PLOT_H - NOTE_H }}>
                          {noChange ? "The latest month has no reading twelve months earlier to measure a change from."
                                    : "Too few months for a histogram."}</div>}
              </div>
            </div>
          </div>
          <p className="mt-1 text-[10.5px] leading-snug text-muted">
            Month-end readings as the page stores them; percentile, changes, range and the histogram are against
            the months shown, from {monthLabel(months[Math.max(first, 0)])}. Left, shaded: the market episodes drawn on every chart
            in the terminal (editorial dates, not model output). Right, {mode === "level" ? "the readings" : <>
            each month&apos;s change over twelve months, {mode === "pct" ? "as a percentage of the earlier reading"
            : "in the series' own unit"} (against the month before where a release was skipped, as the 12-month
            change above), so its percentile is today&apos;s change among them, not the level&apos;s</>}; tinted
            red, the lowest and highest 5% of {mode === "level" ? "those months" : "those changes"}, beyond the
            dashed 5th and 95th percentiles; darker bars are the {mode === "level" ? "months" : "changes"} at or
            below the latest one, the red dot.
          </p>

          <div className="mt-4 grid gap-5 md:grid-cols-2">
            <section>
              <h3 className="label">Data source</h3>
              {v.about && <p className="mt-1 text-[12px] leading-relaxed text-[#3A4152]">{v.about}</p>}
              <p className="mt-1.5 text-[11px] leading-snug text-muted">
                <span className="font-medium text-navy">Series:</span> {v.source}</p>
            </section>
            <section>
              <h3 className="label">How the series is built</h3>
              {kind && <p className="mt-1 text-[11px] italic leading-snug text-muted">{kind.label}: {kind.note}</p>}
              <p className="mt-1 text-[12px] leading-relaxed text-[#3A4152]">
                {v.method ?? "No construction note has been written for this series yet; the line above is its "
                  + "definition, and the source line names the data."}</p>
            </section>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}

/**
 * One variable: its name, the reading today (or under the pointer), the change
 * over twelve months, its line, and where today sits among the months shown.
 * A click selects it for the co-movement table and opens its popout.
 *
 * On its own a tile keeps its pointer to itself. Given `hover` and `onHover` it
 * shares one with the tiles beside it, as in a row of the by-topic view: each
 * then reads the same month, and a tile with no reading that month says so
 * rather than falling back to today's.
 */
function VariableTile({
  v, months, selected, onSelect, hover: shared, onHover, scale,
}: {
  v: MacroVariable;
  months: string[];
  selected: boolean;
  onSelect: () => void;
  hover?: number | null;
  onHover?: (i: number | null) => void;
  scale?: { lo: number; hi: number };
}) {
  const [own, setOwn] = useState<number | null>(null);
  const [open, setOpen] = useState(false);
  const synced = onHover !== undefined;
  const hover = synced ? shared ?? null : own;
  const setHover = synced ? onHover : setOwn;
  const at = hover !== null && (synced || v.values[hover] !== null) ? hover : null;
  const colour = THEME_COLOUR[v.theme];
  const now = v.now;
  const shown = at !== null ? v.values[at] : now?.value ?? null;
  const when = at !== null ? months[at] : now?.as_of;
  const tip = [v.label, v.how, v.reading ? `Reading: ${v.reading}.` : null, `Source: ${v.source}.`,
               "Click for the data source and how the series is built."]
    .filter(Boolean).join("\n");
  // The popout sits beside the button, not in it: events inside a portal
  // bubble through the React tree, and a click on its backdrop would reach the
  // tile and open it again.
  return (
    <>
    <button onClick={() => { onSelect(); setOpen(true); }} title={tip} aria-pressed={selected}
            aria-haspopup="dialog"
            className={"group flex min-w-0 flex-col rounded border bg-white px-2.5 pb-1.5 pt-2 text-left "
              + "transition hover:border-navy2 hover:shadow-sm "
              + (selected ? "border-navy ring-1 ring-navy/30" : "border-line")}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="truncate text-[10.5px] font-medium text-navy">{v.short}</span>
        <span className="shrink-0 font-mono text-[9.5px] text-muted">{monthLabel(when)}</span>
      </div>
      <div className="mt-0.5 flex items-baseline justify-between gap-2">
        <span className="font-sans text-[17px] font-semibold tabular-nums leading-tight"
              style={{ color: hover !== null ? "#3A4152" : "#2F4D73" }}>
          {fmtLevel(shown, v)}</span>
        {now && hover === null && (
          <span className="shrink-0 font-mono text-[10px] text-muted" title="Change over twelve months">
            {fmtChange(now.chg_12m, v)} <span className="text-navy3">12M</span></span>
        )}
      </div>
      <div className="mt-1">
        <MiniSeries months={months} values={v.values} colour={colour} hover={hover} onHover={setHover}
                    scale={scale} synced={synced} />
      </div>
      {now && (
        <div className="mt-1 flex items-center gap-1.5" title={`${ordinal(now.pct)} percentile of ${now.n} months since ${monthLabel(now.from)}`}>
          {v.kind === "constructed" && (
            <span className="shrink-0 text-[8.5px] font-medium uppercase tracking-wide text-[#8A4A22]"
                  title="Constructed: our own calculation, not a published series. Click for how.">constr.</span>
          )}
          <div className="relative h-[3px] flex-1 rounded-full bg-lineSoft">
            <div className="absolute top-1/2 h-[7px] w-[7px] -translate-x-1/2 -translate-y-1/2 rounded-full border border-white"
                 style={{ left: `${now.pct * 100}%`, background: colour }} />
          </div>
          <span className="shrink-0 font-mono text-[9.5px] text-muted">{ordinal(now.pct)} pct</span>
        </div>
      )}
    </button>
    {open && <SeriesPopout v={v} months={months} onClose={() => setOpen(false)} />}
    </>
  );
}

/**
 * Five rows, one per theme, each a strip of tiles. The theme's colour runs down
 * its rail and through its lines, so the table and charts below can key a
 * variable back to its theme by colour alone.
 */
export function MacroDashboard({
  history, region, selected, onSelect,
}: {
  history: MacroHistory;
  region: MacroRegion;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const reg = regionsOf(history).find((r) => r.id === region);
  const missing = missingIn(history, region);
  return (
    <Panel title={`${reg?.label ?? "The macro"} since ${history.start.slice(0, 4)}`}
           caption={<>Month-end readings, {monthLabel(history.start)} to {monthLabel(history.end)}
             {reg?.note ? <>; sources: {reg.note}</> : null}. Each tile&apos;s date is its own last reading.
             The dot under each line is where today sits among the months shown; the shaded bands are the
             market episodes drawn on every chart in the terminal (editorial dates, not model output). Rest
             the pointer on a line to read a month; click a tile to open its data source and how the series is
             built, and to set it against the views below. Tiles marked CONSTR. are our own calculation, not a
             published series.</>}>
      <div className="space-y-2.5">
        {history.themes.map((t) => {
          const vars = history.variables.filter((v) => v.theme === t.id && regionOf(v) === region);
          const gap = history.gaps?.find((g) => g.region === region && g.theme === t.id);
          if (!vars.length && !gap) return null;
          return (
            <div key={t.id} className="grid grid-cols-[minmax(0,1fr)] gap-2 lg:grid-cols-[150px_minmax(0,1fr)]">
              <div className="border-l-[3px] pl-2" style={{ borderColor: THEME_COLOUR[t.id] }}>
                <div className="text-[12px] font-semibold text-navy">{t.label}</div>
                <div className="text-[10.5px] leading-snug text-muted">{t.note}</div>
              </div>
              {vars.length ? (
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
                  {vars.map((v) => (
                    <VariableTile key={v.id} v={v} months={history.months} selected={selected === v.id}
                                  onSelect={() => onSelect(v.id)} />
                  ))}
                </div>
              ) : (
                <div className="rounded border border-dashed border-line bg-white/60 px-3 py-2.5 text-[11px]
                                leading-snug text-muted">{gap!.note}</div>
              )}
            </div>
          );
        })}
      </div>
      {missing.length > 0 && (
        <p className="mt-2 text-[10.5px] text-muted">Not in the database yet, so not shown:{" "}
          {missing.join(", ")}. The next data refresh fetches them.</p>
      )}
    </Panel>
  );
}

// ---------------------------------------------------------------------------
// one theme across the regions
// ---------------------------------------------------------------------------

/** One measure across the regions: which variable stands for it in each. */
interface TopicRow {
  id: string;
  label: string;
  /** Where the regions' series differ in definition, scale or sign. */
  note?: string;
  ids: Partial<Record<MacroRegion, string>>;
}

/**
 * The variables of each theme lined up by what they measure, the most widely
 * covered first. A row may join series that differ in detail - each
 * statistician's core, a 10y-3m against a 10y-2y curve - and says so in its
 * note; series with no counterpart elsewhere get a row of their own. Every
 * tile is the variable as stored, unchanged, so a row reads the same numbers
 * as each region's dashboard.
 */
const TOPIC_ROWS: Record<MacroTheme, TopicRow[]> = {
  inflation: [
    { id: "headline", label: "Consumer prices, y/y",
      note: "The CPI in the US and Japan, the HICP in the euro area; EM the Dallas Fed's aggregate, PPP-weighted",
      ids: { us: "cpi_yoy", eu: "eu_hicp_yoy", jp: "jp_cpi_yoy", em: "em_cpi_yoy" } },
    { id: "core", label: "Core consumer prices, y/y",
      note: "Each statistician's own core; a tile's tooltip gives what it leaves out",
      ids: { us: "core_cpi_yoy", eu: "eu_core_hicp_yoy", jp: "jp_core_cpi_yoy", em: "em_core_cpi_yoy" } },
    { id: "producer", label: "Producer prices, y/y",
      note: "Japan's corporate goods prices; EM producer or wholesale prices as each country publishes them",
      ids: { jp: "jp_cgpi_yoy", em: "em_ppi_yoy" } },
    { id: "breakeven", label: "10y breakeven inflation",
      note: "Market breakevens: TIPS for the US; Japan constructed from inflation-indexed JGB prices",
      ids: { us: "breakeven_10y", jp: "jp_breakeven_10y" } },
    { id: "expectations", label: "Long-term inflation expectations (survey)",
      note: "The ECB's survey of professional forecasters, about five years ahead: a survey, not a breakeven",
      ids: { eu: "eu_infl_exp_lt" } },
    { id: "momentum", label: "Inflation momentum (scorecard)", ids: { us: "inflation_momentum" } },
  ],
  growth: [
    { id: "gdp", label: "Real GDP, y/y", note: "Quarterly, held through the quarter; EM aggregated with PPP weights",
      ids: { us: "gdp_yoy", eu: "eu_gdp_yoy", jp: "jp_gdp_yoy", em: "em_gdp_yoy" } },
    { id: "unemployment", label: "Unemployment rate",
      note: "EM each country's own definition, PPP-weighted",
      ids: { us: "unrate", eu: "eu_unrate", jp: "jp_unrate", em: "em_unrate" } },
    { id: "production", label: "Industrial production, y/y",
      ids: { us: "indpro_yoy", jp: "jp_ip_yoy", em: "em_ip_yoy" } },
    { id: "activity", label: "Composite activity index",
      note: "On their own scales: the Chicago Fed's (0 is trend), the Cabinet Office's coincident index "
        + "(2020 = 100); EM business confidence, a survey (median of seven OECD indices, 100 = long-run "
        + "average; constructed)",
      ids: { us: "cfnai", jp: "jp_ci", em: "em_bus_conf" } },
    { id: "payrolls", label: "Payrolls, y/y", ids: { us: "payrolls_yoy" } },
    { id: "exports", label: "Real merchandise exports, y/y", ids: { em: "em_exports_yoy" } },
    { id: "confidence", label: "Consumer confidence",
      note: "Japan's Cabinet Office index (50 neutral); EM the median of seven OECD indices (100 = long-run "
        + "average; constructed)",
      ids: { jp: "jp_conf", em: "em_cons_conf" } },
    { id: "momentum", label: "Growth momentum (scorecard)", ids: { us: "growth_momentum" } },
  ],
  conditions: [
    { id: "stress", label: "Financial stress index",
      note: "Three indices on their own scales: the St. Louis Fed's (0 is average), the ECB's CISS "
        + "(0 calm, 1 crisis), Japan's in standard units",
      ids: { us: "stlfsi", eu: "eu_ciss", jp: "jp_fsi" } },
    { id: "currency", label: "Currency against the dollar, 12-month change",
      note: "As quoted, so the signs differ: EUR/USD up is a stronger euro; USD/JPY and USD vs EM up a "
        + "stronger dollar",
      ids: { eu: "eu_eurusd_12m", jp: "jp_usdjpy_12m", em: "em_usd_12m" } },
    { id: "nfci", label: "Chicago Fed NFCI", ids: { us: "nfci" } },
    { id: "vix", label: "Implied equity volatility", note: "The VIX on the S&P 500, the VSTOXX on the EURO STOXX 50",
      ids: { us: "vix", eu: "eu_vstoxx" } },
    { id: "hy", label: "High-yield spread",
      note: "Japan has no high-yield market: its tile is a BBB spread, the lowest grade with one (constructed)",
      ids: { us: "hy_oas", jp: "jp_bbb_spread" } },
    { id: "emb", label: "EM dollar bonds, 12-month return", ids: { em: "em_bond_12m" } },
  ],
  rates: [
    { id: "policy", label: "Policy rate",
      note: "Effective fed funds, the ECB deposit rate, the BOJ overnight call rate; EM a PPP-weighted average",
      ids: { us: "fed_funds", eu: "eu_dfr", jp: "jp_call", em: "em_policy" } },
    { id: "2y", label: "2y government yield", note: "The euro area's from the ECB's AAA curve",
      ids: { us: "ust_2y", eu: "eu_2y", jp: "jp_2y" } },
    { id: "10y", label: "10y government yield",
      note: "The euro area's from the ECB's AAA curve; EM a PPP-weighted average of long-term yields",
      ids: { us: "ust_10y", eu: "eu_10y", jp: "jp_10y", em: "em_10y" } },
    { id: "curve", label: "Curve slope", note: "The US curve is 10y − 3m; the euro area's and Japan's 10y − 2y",
      ids: { us: "curve_10y3m", eu: "eu_curve", jp: "jp_curve" } },
    { id: "real", label: "10y real yield",
      note: "US TIPS and Japan's inflation-indexed JGB are traded (Japan constructed from prices); the euro "
        + "area's is the Bundesbank's expected real Bund yield, from a survey",
      ids: { us: "real_10y", eu: "eu_real_10y", jp: "jp_real_10y" } },
    { id: "term", label: "10y term premium",
      note: "The New York Fed's ACM for the US; the same model estimated here on the ECB AAA curve "
        + "(constructed, from 2004)",
      ids: { us: "term_premium", eu: "eu_term_premium" } },
    { id: "emb", label: "EM dollar-bond yield", ids: { em: "em_bond_yield" } },
  ],
  equity: [
    { id: "return", label: "12-month total return (USD)", note: "SPY, VGK, EWJ and EEM, all in dollars",
      ids: { us: "spx_12m", eu: "eu_eq_12m", jp: "jp_eq_12m", em: "em_eq_12m" } },
    { id: "drawdown", label: "Drawdown",
      ids: { us: "spx_drawdown", eu: "eu_eq_drawdown", jp: "jp_eq_drawdown", em: "em_eq_drawdown" } },
    { id: "vol", label: "Realised volatility, 3m",
      ids: { us: "spx_vol", eu: "eu_eq_vol", jp: "jp_eq_vol", em: "em_eq_vol" } },
    { id: "cape", label: "CAPE", note: "Shiller's for the S&P 500, Barclays' for the others; EM the median of six",
      ids: { us: "cape", eu: "eu_cape", jp: "jp_cape", em: "em_cape" } },
    { id: "earnings", label: "Earnings, y/y", ids: { us: "earnings_yoy" } },
    { id: "yield", label: "Distribution yield", ids: { em: "em_dist_yield" } },
  ],
};

/** A region named in a sentence: "not available for the euro area". */
const REGION_IN: Record<MacroRegion, string> = {
  us: "the United States", eu: "the euro area", jp: "Japan", em: "emerging markets",
};

export type TopicLine = { row: TopicRow; vars: Partial<Record<MacroRegion, MacroVariable>> };

/** A theme's rows with the variables this run stored. A variable the map does
 *  not name - one added to the backend since - gets a row of its own rather
 *  than going unseen. */
export function topicRows(history: MacroHistory, theme: MacroTheme): TopicLine[] {
  const byId = new Map(history.variables.map((v) => [v.id, v]));
  const used = new Set<string>();
  const out: TopicLine[] = [];
  for (const row of TOPIC_ROWS[theme] ?? []) {
    const vars: TopicLine["vars"] = {};
    for (const [r, id] of Object.entries(row.ids) as [MacroRegion, string][]) {
      const v = byId.get(id);
      if (v && v.theme === theme && regionOf(v) === r) { vars[r] = v; used.add(id); }
    }
    if (Object.keys(vars).length) out.push({ row, vars });
  }
  for (const v of history.variables) {
    if (v.theme !== theme || used.has(v.id)) continue;
    const r = regionOf(v);
    out.push({ row: { id: v.id, label: v.label, ids: { [r]: v.id } }, vars: { [r]: v } });
  }
  return out;
}

type TopicScale = "own" | "row";

/** One range for a row's lines, where they share a unit; indices on their own
 *  scales (the CFNAI and a coincident index) keep their own. */
function rowRange(vars: MacroVariable[]): { lo: number; hi: number } | undefined {
  if (vars.length < 2) return undefined;
  const unit = vars[0].unit;
  if (unit === "index" || vars.some((v) => v.unit !== unit)) return undefined;
  let lo = Infinity, hi = -Infinity;
  for (const v of vars) {
    for (const x of v.values) {
      if (x === null || !isFinite(x)) continue;
      if (x < lo) lo = x;
      if (x > hi) hi = x;
    }
  }
  return isFinite(lo) && isFinite(hi) ? { lo, hi } : undefined;
}

const TOPIC_COLS = "grid grid-cols-2 gap-2 sm:grid-cols-4";
const TOPIC_ROW = "grid grid-cols-[minmax(0,1fr)] gap-2 lg:grid-cols-[150px_minmax(0,1fr)]";

function TopicRowTiles({
  line, regions, theme, months, scale, selected, onSelect, gapNote,
}: {
  line: TopicLine;
  regions: { id: MacroRegion; label: string }[];
  theme: MacroTheme;
  months: string[];
  scale: TopicScale;
  selected: string | null;
  onSelect: (id: string) => void;
  gapNote: (r: MacroRegion) => string | undefined;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const present = regions.map((r) => line.vars[r.id]).filter((v): v is MacroVariable => !!v);
  const range = scale === "row" ? rowRange(present) : undefined;
  return (
    <div className={TOPIC_ROW}>
      <div className="border-l-[3px] pl-2" style={{ borderColor: THEME_COLOUR[theme] }}>
        <div className="text-[12px] font-semibold leading-snug text-navy">{line.row.label}</div>
        {line.row.note && <div className="mt-0.5 text-[10.5px] leading-snug text-muted">{line.row.note}</div>}
        {scale === "row" && !range && present.length > 1 && (
          <div className="mt-0.5 text-[10px] italic text-navy3">each on its own scale</div>
        )}
      </div>
      <div className={TOPIC_COLS}>
        {regions.map((r) => {
          const v = line.vars[r.id];
          return v ? (
            <VariableTile key={r.id} v={v} months={months} selected={selected === v.id}
                          onSelect={() => onSelect(v.id)} hover={hover} onHover={setHover} scale={range} />
          ) : (
            <div key={r.id} title={gapNote(r.id)}
                 className="flex min-h-[64px] items-center justify-center rounded border border-dashed border-line/80
                            px-3 py-2 text-center text-[11px] leading-snug text-muted">
              Not available for {REGION_IN[r.id] ?? r.label}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/**
 * One theme across the regions: a row per measure, a column per region, so a
 * variable is read across the four economies at once. The tiles are the
 * regional dashboard's own, the same readings, dates and percentiles; the
 * pointer is shared along a row, so resting it on one line reads that month in
 * every region.
 */
export function MacroByTopic({
  history, theme, selected, onSelect,
}: {
  history: MacroHistory;
  theme: MacroTheme;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const [scale, setScale] = useState<TopicScale>("own");
  const t = history.themes.find((x) => x.id === theme);
  const regions = regionsOf(history);
  const lines = topicRows(history, theme);
  const gaps = (history.gaps ?? []).filter((g) => g.theme === theme);
  const gapNote = (r: MacroRegion) => gaps.find((g) => g.region === r)?.note;
  const missing = regions.flatMap((r) => missingIn(history, r.id).map((m) => `${m} (${r.label})`));
  return (
    <Panel title={`${t?.label ?? theme} across the regions since ${history.start.slice(0, 4)}`}
           actions={<Toggle label="Scale" value={scale} onChange={setScale}
                            options={[["own", "each its own scale"], ["row", "one scale per row"]] as const} />}
           caption={<>Month-end readings, {monthLabel(history.start)} to {monthLabel(history.end)}: one
             measure a row, one region a column. The tiles are the ones on each region&apos;s view - the same
             readings, dates and percentiles - and each tile&apos;s date is its own last reading. The dot under
             each line is where today sits among that series&apos; months shown; the shaded bands are the market
             episodes drawn on every chart in the terminal. Rest the pointer on a line to read the same month
             across its row; click a tile to open its data source and how the series is built, and to set it
             against the views below, which then follow its region. CONSTR. marks our own calculations.
             One scale per row puts the lines of a row on a common axis where they share a unit.</>}>
      <div className="space-y-2.5">
        <div className={TOPIC_ROW}>
          <div className="hidden items-end lg:flex">
            <span className="flex items-center gap-1.5 text-[11px] font-medium"
                  style={{ color: THEME_COLOUR[theme] }}>
              <ThemeIcon theme={theme} />{t?.label}
            </span>
          </div>
          <div className={TOPIC_COLS}>
            {regions.map((r) => (
              <div key={r.id} className="flex items-center gap-1.5 border-b border-lineSoft px-0.5 pb-1
                                         text-[11.5px] font-semibold text-navy">
                <RegionFlag region={r.id} />{r.label}
              </div>
            ))}
          </div>
        </div>
        {lines.map((line) => (
          <TopicRowTiles key={line.row.id} line={line} regions={regions} theme={theme} months={history.months}
                         scale={scale} selected={selected} onSelect={onSelect} gapNote={gapNote} />
        ))}
      </div>
      {gaps.length > 0 && (
        <p className="mt-2 text-[10.5px] text-muted">
          {gaps.map((g) => <span key={g.region}>{regions.find((r) => r.id === g.region)?.label}: {g.note} </span>)}
        </p>
      )}
      {missing.length > 0 && (
        <p className="mt-1 text-[10.5px] text-muted">Not in the database yet, so not shown:{" "}
          {missing.join(", ")}. The next data refresh fetches them.</p>
      )}
    </Panel>
  );
}

// ---------------------------------------------------------------------------
// the regime's path
// ---------------------------------------------------------------------------

/**
 * Each region's two axes: real GDP against headline consumer prices, both
 * against a year earlier. Emerging markets read the Dallas Fed's aggregates of
 * both, PPP-weighted. A region without one of the two draws no map.
 */
const REGIME_SERIES: Record<MacroRegion, { growth: string; inflation: string | null }> = {
  us: { growth: "gdp_yoy", inflation: "cpi_yoy" },
  eu: { growth: "eu_gdp_yoy", inflation: "eu_hicp_yoy" },
  jp: { growth: "jp_gdp_yoy", inflation: "jp_cpi_yoy" },
  em: { growth: "em_gdp_yoy", inflation: "em_cpi_yoy" },
};

type MapSpan = "12" | "24" | "60" | "120" | "all";
type MapMeasure = "momentum" | "level";
type MapScale = "z" | "actual";
const MAP_SPANS: readonly (readonly [MapSpan, string])[] = [
  ["12", "1y"], ["24", "2y"], ["60", "5y"], ["120", "10y"], ["all", "All"],
];
const MOMENTUM_MONTHS = 3;

const QUAD_TEXT: Record<MapMeasure, readonly [number, number, string][]> = {
  momentum: [
    [-1, 1, "growth slowing<br>inflation rising"],
    [1, 1, "growth accelerating<br>inflation rising"],
    [-1, -1, "growth slowing<br>inflation falling"],
    [1, -1, "growth accelerating<br>inflation falling"],
  ],
  level: [
    [-1, 1, "growth below average<br>inflation above"],
    [1, 1, "growth above average<br>inflation above"],
    [-1, -1, "growth below average<br>inflation below"],
    [1, -1, "growth above average<br>inflation below"],
  ],
};

function meanSd(xs: (number | null)[]): { mean: number; sd: number } | null {
  const v = xs.filter((x): x is number => x !== null && isFinite(x));
  if (v.length < 8) return null;
  const mean = v.reduce((a, b) => a + b, 0) / v.length;
  const sd = Math.sqrt(v.reduce((a, b) => a + (b - mean) ** 2, 0) / (v.length - 1));
  return sd > 0 ? { mean, sd } : null;
}

/** Where a point sits, in words. Inside the band an axis names no direction. */
function regimeWords(zx: number, zy: number, band: number, measure: MapMeasure): string {
  const axis = (z: number, up: string, down: string, mid: string) =>
    Math.abs(z) < band ? mid : z > 0 ? up : down;
  return measure === "momentum"
    ? `growth ${axis(zx, "accelerating", "slowing", "steady")}, inflation ${axis(zy, "rising", "falling", "steady")}`
    : `growth ${axis(zx, "above average", "below average", "near average")}, `
      + `inflation ${axis(zy, "above average", "below average", "near average")}`;
}

/**
 * The region's growth and inflation on four quadrants, month by month: real GDP
 * growth against consumer-price inflation, as momentum (the change over three
 * months) or as levels, in z-scores or in percent, over a span the reader picks.
 * The trail darkens toward the latest month. The dashed box is ±band standard
 * deviations of each axis around its average: inside it an axis names no
 * direction.
 *
 * It follows the page's region. The z is each axis against its whole history on
 * the page (since 2000), so the quadrants are the same in both scales - the
 * actual scale is the z picture with units, centred on the averages. This is the
 * economy, not the scorecard's macro signal, which still reads the NFCI and the
 * breakeven (Relative Value page).
 */
export function RegimePath({
  history, region, regime,
}: {
  history: MacroHistory;
  region: MacroRegion;
  regime: RvRegime | null;
}) {
  const [span, setSpan] = useState<MapSpan>("24");
  const [measure, setMeasure] = useState<MapMeasure>("momentum");
  const [scale, setScale] = useState<MapScale>("z");
  const ids = REGIME_SERIES[region];
  const g = history.variables.find((v) => v.id === ids.growth);
  const p = ids.inflation ? history.variables.find((v) => v.id === ids.inflation) : undefined;
  const band = regime?.band ?? 0.5;
  const regionLabel = regionsOf(history).find((r) => r.id === region)?.label ?? region;

  const map = useMemo(() => {
    if (!g || !p) return null;
    const k = measure === "momentum" ? MOMENTUM_MONTHS : 0;
    const moved = (vals: (number | null)[]) => vals.map((x, i) => {
      if (!k) return x;
      const before = i >= k ? vals[i - k] : null;
      return x !== null && before !== null ? x - before : null;
    });
    const gx = moved(g.values), py = moved(p.values);
    const sx = meanSd(gx), sy = meanSd(py);
    if (!sx || !sy) return null;
    const all: { m: string; x: number; y: number; zx: number; zy: number }[] = [];
    history.months.forEach((m, i) => {
      const x = gx[i], y = py[i];
      if (x !== null && y !== null) all.push({ m, x, y, zx: (x - sx.mean) / sx.sd, zy: (y - sy.mean) / sy.sd });
    });
    return { pts: span === "all" ? all : all.slice(-Number(span)), sx, sy, from: all[0]?.m ?? null };
  }, [g, p, measure, span, history.months]);

  const controls = (
    <div className="mb-2 flex flex-wrap items-center gap-2">
      <Toggle label="History" value={span} onChange={setSpan} options={MAP_SPANS} />
      <Toggle label="Measure" value={measure} onChange={setMeasure}
              options={[["momentum", "Momentum"], ["level", "Level"]]} />
      <Toggle label="Scale" value={scale} onChange={setScale}
              options={[["z", "z-score"], ["actual", "Actual"]]} />
    </div>
  );
  const title = `Growth and inflation: ${regionLabel}`;

  if (!p || !g || !map || map.pts.length < 2) {
    const gap = history.gaps?.find((x) => x.region === region && x.theme === "inflation");
    return (
      <Panel title={title} actions={<InfoTip metric={MM.regime_path} />}>
        <p className="text-[12px] text-muted">
          {!ids.inflation
            ? <>No quadrant for {regionLabel}: there is no inflation axis. {gap?.note ?? ""} Real GDP growth
                is on the dashboard above.</>
            : !g || !p
              ? <>This run&apos;s history has no {!g ? "real GDP" : "consumer-price inflation"} for{" "}
                  {regionLabel}. It arrives with the next stored relative-value run.</>
              : <>Not enough months with both real GDP and {p.label.toLowerCase()} to draw the map.</>}
        </p>
      </Panel>
    );
  }

  const { pts, sx, sy } = map;
  const z = scale === "z";
  const unit = measure === "momentum" ? "pp" : "%";
  const X = pts.map((q) => (z ? q.zx : q.x * 100));
  const Y = pts.map((q) => (z ? q.zy : q.y * 100));
  const cx = z ? 0 : sx.mean * 100, cy = z ? 0 : sy.mean * 100;
  const bx = z ? band : band * sx.sd * 100, by = z ? band : band * sy.sd * 100;
  const half = (vals: number[], c: number, b: number) =>
    (Math.max(b, ...vals.map((v) => Math.abs(v - c))) + (z ? 0.3 : 0.15 * b / band)) * 1.04;
  const hx = z ? Math.max(1.5, half(X, cx, bx), half(Y, cy, by)) : half(X, cx, bx);
  const hy = z ? hx : half(Y, cy, by);
  const last = pts[pts.length - 1];
  const shade = pts.map((_, i) => 0.18 + 0.82 * (i / (pts.length - 1)));
  const inflName = p.label.replace(/, y\/y$/, "");
  const growthName = "real GDP growth";
  const axisTitle = (name: string) => measure === "momentum"
    ? `${name}, change over ${MOMENTUM_MONTHS} months, ${z ? "z" : "pp"}`
    : `${name}, y/y, ${z ? "z" : "%"}`;
  const fmt = (v: number, zz: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(1)}${unit === "pp" ? " pp" : "%"}`
    + ` (z ${zz >= 0 ? "+" : "−"}${Math.abs(zz).toFixed(2)})`;
  const reading = regimeWords(last.zx, last.zy, band, measure);
  const spanText = span === "all" ? `since ${monthLabel(map.from)}` : `the last ${MAP_SPANS.find((s) => s[0] === span)![1]}`;

  return (
    <Panel title={title} actions={<InfoTip metric={MM.regime_path} />}
           caption={<>Real GDP growth ({g.source}) against {inflName} ({p.source}), both against a
             year earlier, {measure === "momentum" ? `each as its change over ${MOMENTUM_MONTHS} months` : "each as it stands"},
             {" "}{z ? `in standard deviations from its average since ${monthLabel(map.from)}`
               : `in ${unit === "pp" ? "percentage points" : "percent"}, crossed at its average since ${monthLabel(map.from)}`};
             {" "}{spanText}. Quarterly GDP is held through its quarter. Inside the dashed box (±{band.toFixed(1)} sd)
             an axis names no direction. Latest, {monthLabel(last.m)}: <b className="text-navy">{reading}</b>.
             {" "}The scorecard&apos;s macro signal still reads the NFCI and the breakeven.</>}>
      {controls}
      <Chart height={300} numericX
             data={[
               { type: "scatter", mode: "lines", x: X, y: Y,
                 line: { color: "#B8C2D1", width: 1 }, hoverinfo: "skip", showlegend: false } as any,
               { type: "scatter", mode: "markers", x: X, y: Y,
                 text: pts.map((q) => `${monthLabel(q.m)}<br>growth ${fmt(q.x, q.zx)}<br>inflation ${fmt(q.y, q.zy)}`),
                 marker: { size: pts.map((_, i) => 5 + 5 * (i / (pts.length - 1))),
                           color: shade.map((a) => `rgba(${NAVY},${a.toFixed(2)})`) },
                 hovertemplate: "%{text}<extra></extra>", showlegend: false } as any,
               { type: "scatter", mode: "markers+text", x: [X[X.length - 1]], y: [Y[Y.length - 1]],
                 text: [monthLabel(last.m)], textposition: "top center",
                 textfont: { size: 10, color: "#A14E3A" },
                 marker: { size: 12, color: "#DC2626", line: { color: "#fff", width: 1.5 } },
                 hoverinfo: "skip", showlegend: false } as any,
             ]}
             layout={{
               hovermode: "closest", margin: { l: 52, r: 12, t: 12, b: 40 },
               xaxis: { title: { text: axisTitle(growthName), font: { size: 10 } }, range: [cx - hx, cx + hx],
                        zeroline: z, ticksuffix: z ? "" : unit === "pp" ? "" : "%" },
               yaxis: { title: { text: axisTitle(inflName), font: { size: 10 } }, range: [cy - hy, cy + hy],
                        zeroline: z, ticksuffix: z ? "" : unit === "pp" ? "" : "%" },
               shapes: [
                 { type: "rect", x0: cx - bx, x1: cx + bx, y0: cy - by, y1: cy + by,
                   line: { color: "#9AA0AB", width: 1, dash: "dash" }, fillcolor: "rgba(0,0,0,0)" },
                 ...(z ? [] : [
                   { type: "line", x0: cx, x1: cx, y0: cy - hy, y1: cy + hy, line: { color: "#C9CED6", width: 1 } },
                   { type: "line", x0: cx - hx, x1: cx + hx, y0: cy, y1: cy, line: { color: "#C9CED6", width: 1 } },
                 ]),
               ],
               annotations: QUAD_TEXT[measure].map(([qx, qy, text]) => ({
                 x: cx + qx * hx * 0.97, y: cy + qy * hy * 0.97, text, showarrow: false,
                 xanchor: qx < 0 ? "left" : "right", yanchor: qy > 0 ? "top" : "bottom",
                 font: { size: 9.5, color: "#9AA0AB" }, align: qx < 0 ? "left" : "right",
               })),
             }} />
    </Panel>
  );
}

// ---------------------------------------------------------------------------
// value and carry against the macro
// ---------------------------------------------------------------------------

function rhoStyle(r: number | null, band: number | null, active: boolean): React.CSSProperties {
  if (r === null) return {};
  const clear = band !== null && Math.abs(r) > band;
  if (!clear) return { color: active ? "#3A4152" : "#A3A9B6" };
  const a = Math.min(Math.abs(r), 1) * 0.42;
  return { backgroundColor: `rgba(${r > 0 ? NAVY : COPPER},${a.toFixed(3)})`,
           color: Math.abs(r) > 0.7 ? "#fff" : "#2A2F3A" };
}

const ZERO_Z_BG = (z: number | null | undefined): React.CSSProperties => {
  if (z === null || z === undefined || !isFinite(z)) return {};
  const a = Math.min(Math.abs(z) / 2, 1) * 0.3;
  return { backgroundColor: `rgba(${z > 0 ? NAVY : COPPER},${a.toFixed(3)})` };
};

export interface Pick_ { view: string; signal: SignalKey; variable: string }

/**
 * Every view's value and carry inputs against every macro variable: one
 * correlation per cell, over the months the two share since the page's start.
 * The first columns repeat the scorecard - the z today - so a row reads as
 * "this signal, where it stands, and what it has moved with".
 */
export function ComovementTable({
  page, history, region, mode, pick, onPick,
}: {
  page: MacroPage;
  history: MacroHistory;
  region: MacroRegion;
  mode: Mode;
  pick: Pick_;
  onPick: (p: Pick_) => void;
}) {
  const cm = history.comovement;
  const rt = regionTable(history, region);
  const table = rt[mode];
  const byId = Object.fromEntries(history.variables.map((v) => [v.id, v]));
  const cols = rt.cols.map((id) => byId[id]).filter(Boolean);
  const groups = history.themes.map((t) => ({ t, n: cols.filter((c) => c.theme === t.id).length }))
    .filter((g) => g.n > 0);
  const views = Object.fromEntries(page.views.map((v) => [v.id, v]));
  const label = Object.fromEntries(history.views.map((v) => [v.id, v.label]));
  return (
    <div className="overflow-x-auto">
      <table className="border-collapse">
        <thead>
          <tr>
            <th className="th" colSpan={3} />
            {groups.map(({ t, n }) => (
              <th key={t.id} colSpan={n} className="th border-l border-white text-center"
                  style={{ color: THEME_COLOUR[t.id] }}>
                <div className="mx-0.5 border-b-2 pb-0.5" style={{ borderColor: THEME_COLOUR[t.id] }}>
                  {t.label}</div>
              </th>
            ))}
          </tr>
          <tr>
            <th className="th align-bottom">View</th>
            <th className="th align-bottom">Signal</th>
            <th className="th text-right align-bottom">z now<InfoTip metric={MM.z_now} /></th>
            {cols.map((c) => (
              <th key={c.id} className="th h-[92px] w-[38px] min-w-[38px] px-0 align-bottom" title={c.label}>
                <button onClick={() => onPick({ ...pick, variable: c.id })}
                        className={"mx-auto block whitespace-nowrap text-[10px] font-medium normal-case "
                          + "tracking-normal hover:text-navy "
                          + (pick.variable === c.id ? "text-navy underline" : "text-muted")}
                        style={{ writingMode: "vertical-rl", transform: "rotate(180deg)" }}>
                  {c.short}</button>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {cm.rows.map((r, i) => {
            const active = r.view === pick.view && r.signal === pick.signal;
            const prevView = i > 0 ? cm.rows[i - 1].view : null;
            const z = r.signal === "value" ? views[r.view]?.value_z : views[r.view]?.carry_z;
            return (
              <tr key={`${r.view}-${r.signal}`}
                  className={(prevView !== r.view ? "border-t border-lineSoft " : "")
                    + (active ? "bg-white" : "hover:bg-white/70")}>
                <td className="cell whitespace-nowrap pr-3 font-sans text-[11.5px]">
                  {prevView !== r.view ? label[r.view] : ""}</td>
                <td className="cell">
                  <button onClick={() => onPick({ ...pick, view: r.view, signal: r.signal })}
                          className={"rounded-sm px-1 text-[10px] font-semibold uppercase tracking-wide "
                            + (active ? "bg-navy text-white" : "bg-lineSoft text-navy3 hover:text-navy")}>
                    {r.signal}</button>
                </td>
                <td className="cell text-right" style={ZERO_Z_BG(z)}>{fz(z)}</td>
                {cols.map((c) => {
                  const jj = rt.cols.indexOf(c.id);
                  const rho = table.rho[i][jj];
                  const band = table.band[i][jj];
                  const same = rho !== null && Math.abs(rho) >= 0.995;
                  const on = active && pick.variable === c.id;
                  return (
                    <td key={c.id}
                        onClick={() => rho !== null && onPick({ view: r.view, signal: r.signal, variable: c.id })}
                        title={rho === null ? `${c.label}: fewer than ${cm.min_overlap} shared months`
                          : `${label[r.view]}, ${r.signal} vs ${c.label}: ρ ${rho.toFixed(2)}`
                            + ` (band ±${band?.toFixed(2)}, ${table.n[i][jj]} months, n_eff ${table.n_eff[i][jj]})`
                            + (same ? " - the same series up to sign" : "")}
                        className={"cursor-pointer border-l border-white px-0 py-1 text-center font-mono "
                          + "text-[10px] tabular-nums "
                          + (on ? "outline outline-2 -outline-offset-2 outline-[#DC2626]" : "")}
                        style={rhoStyle(rho, band, active)}>
                      {rho === null ? <span className="text-lineSoft">·</span> : same ? "≡" : rhoText(rho)}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** The variables of a region a signal has moved with most clearly, largest first. */
export function strongest(history: MacroHistory, region: MacroRegion, mode: Mode, view: string,
                          signal: SignalKey, k = 5) {
  const cm = history.comovement;
  const rt = regionTable(history, region);
  const i = cm.rows.findIndex((r) => r.view === view && r.signal === signal);
  if (i < 0) return [];
  const byId = Object.fromEntries(history.variables.map((v) => [v.id, v]));
  return rt.cols
    .map((id, j) => ({ v: byId[id], rho: rt[mode].rho[i][j], band: rt[mode].band[i][j] }))
    .filter((c) => c.v && c.rho !== null && c.band !== null && Math.abs(c.rho) > c.band
      && Math.abs(c.rho) < 0.995)
    .sort((a, b) => Math.abs(b.rho!) - Math.abs(a.rho!))
    .slice(0, k) as { v: MacroVariable; rho: number; band: number }[];
}

/**
 * One cell opened: the macro variable on top, the view's value and carry below,
 * on one time axis, so a reader sees when they moved together and when they
 * did not - a single correlation hides both.
 *
 * As inputs only the chosen signal is drawn: value and carry are both in
 * percent but not on comparable scales - the TIPS leg's carry carries three-
 * month CPI annualised and swings forty points, which flattens an earnings
 * yield gap to a line. As scorecard z's the two share a scale and both are.
 */
export function SignalAgainstMacro({
  history, view, signal, variable, scale,
}: {
  history: MacroHistory;
  view: MacroHistory["views"][number];
  signal: SignalKey;
  variable: MacroVariable;
  scale: "raw" | "z";
}) {
  const months = history.months;
  const series = (s: MacroSignalSeries | null, key: SignalKey) =>
    !s || (scale === "raw" && key !== signal) ? null : scale === "z" ? s.z : s.raw;
  const val = series(view.value, "value"), car = series(view.carry, "carry");
  const ep = episodeLayout(months[0], months[months.length - 1], { labels: true });
  const pctAxis = variable.unit === "pct" ? ".1%" : undefined;
  const sigAxis = scale === "raw" ? ".1%" : "+.1f";
  const traces: any[] = [
    { type: "scatter", mode: "lines", name: variable.short, x: months, y: variable.values,
      line: { color: THEME_COLOUR[variable.theme], width: 1.6 }, yaxis: "y",
      hovertemplate: `%{y:${variable.unit === "pct" ? ".2%" : ".2f"}}` },
  ];
  if (val) traces.push({
    type: "scatter", mode: "lines", name: `value${view.value?.label ? `: ${view.value.label}` : ""}`,
    x: months, y: val, yaxis: "y2",
    line: { color: VALUE_COLOUR, width: signal === "value" ? 2 : 1 },
    opacity: signal === "value" ? 1 : 0.55,
    hovertemplate: `%{y:${scale === "raw" ? ".2%" : "+.2f"}}` });
  if (car) traces.push({
    type: "scatter", mode: "lines", name: view.carry?.label ?? "carry",
    x: months, y: car, yaxis: "y2",
    line: { color: CARRY_COLOUR, width: signal === "carry" ? 2 : 1, dash: "dot" },
    opacity: signal === "carry" ? 1 : 0.55,
    hovertemplate: `%{y:${scale === "raw" ? ".2%" : "+.2f"}}` });
  const axis = { gridcolor: "#EEECE5", zerolinecolor: "#DDD8CD", linecolor: "#DDD8CD", automargin: true };
  return (
    <Chart height={380} episodes={ep} data={traces}
           layout={{
             margin: { l: 56, r: 16, t: 22, b: 36 },
             legend: { orientation: "h", y: -0.1, x: 0 },
             yaxis: { ...axis, domain: [0.56, 1], tickformat: pctAxis,
                      title: { text: variable.short, font: { size: 10 } } },
             yaxis2: { ...axis, domain: [0, 0.46], anchor: "x", tickformat: sigAxis,
                       title: { text: scale === "raw" ? `${signal} input` : "value / carry z",
                                font: { size: 10 } } },
           }} />
  );
}

/**
 * The same pair as a scatter, in the form the correlation was taken: levels, or
 * twelve-month changes. Older months are paler; today is the red dot.
 */
export function ComoveScatter({
  history, view, signal, variable, mode,
}: {
  history: MacroHistory;
  view: MacroHistory["views"][number];
  signal: SignalKey;
  variable: MacroVariable;
  mode: Mode;
}) {
  const s = view[signal];
  if (!s) return null;
  const k = history.comovement.change_months;
  const xs = mode === "changes" ? diff(variable.values, k) : variable.values;
  const ys = mode === "changes" ? diff(s.raw, k) : s.raw;
  const pts = history.months.map((m, i) => ({ m, x: xs[i], y: ys[i] }))
    .filter((p): p is { m: string; x: number; y: number } => p.x !== null && p.y !== null);
  if (pts.length < 3) return <div className="py-10 text-center text-[11px] text-muted">Too few shared months.</div>;
  const last = pts[pts.length - 1];
  const shade = pts.map((_, i) => 0.12 + 0.75 * (i / (pts.length - 1)));
  const d = variable.id === "vix" || variable.unit === "x" ? 1 : 2;
  const xfmt = variable.unit === "pct" ? (mode === "changes" ? "+.1%" : ".1%")
    : (mode === "changes" ? `+.${d}f` : `.${d}f`);
  return (
    <Chart height={380} numericX
           data={[
             { type: "scatter", mode: "markers", x: pts.map((p) => p.x), y: pts.map((p) => p.y),
               text: pts.map((p) => monthLabel(p.m)),
               marker: { size: 5, color: shade.map((a) => `rgba(${NAVY},${a.toFixed(2)})`) },
               hovertemplate: `%{text}<br>${variable.short} %{x:${xfmt}}<br>${signal} %{y:${mode === "changes" ? "+.2%" : ".2%"}}<extra></extra>`,
               showlegend: false } as any,
             { type: "scatter", mode: "markers", x: [last.x], y: [last.y], text: [monthLabel(last.m)],
               marker: { size: 11, color: "#DC2626", line: { color: "#fff", width: 1.5 } },
               hovertemplate: "%{text} (latest)<extra></extra>", showlegend: false } as any,
           ]}
           layout={{
             hovermode: "closest", margin: { l: 56, r: 12, t: 22, b: 44 },
             xaxis: { tickformat: xfmt, title: { text: `${variable.short}${mode === "changes" ? `, ${k}M change` : ""}`,
                                                  font: { size: 10 } } },
             yaxis: { tickformat: mode === "changes" ? "+.1%" : ".1%",
                      title: { text: `${signal}${mode === "changes" ? `, ${k}M change` : ""}`, font: { size: 10 } } },
           }} />
  );
}
