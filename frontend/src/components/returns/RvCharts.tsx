"use client";

/**
 * The two small charts on the Relative Value scorecard: a signal's history as a
 * histogram with today marked on it, and the score's last three years at a size
 * that can be read.
 *
 * Inline SVG, like Sparkline and for the same reason: nine rows of four
 * histograms and a hover chart are cheap as paths and expensive as Plotly
 * instances. Neither imports the scorecard's formatters; the caller passes them,
 * so this file does not import the module that imports it.
 */

import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { RvDist, RvHistoryPoint, RvSignalKey } from "@/lib/api";
import { Sparkline } from "@/components/Sparkline";

const NAVY = "#2F4D73";
const COPPER = "#C2703D";
const RED = "#DC2626";
const GRID = "#DDD8CD";
const SOFT = "#EEECE5";
const MUTED = "#6F7890";

// ---------------------------------------------------------------------------
// a signal's history, and today in it
// ---------------------------------------------------------------------------

/**
 * Bars at or below today's bin are drawn darker, so the dark share of the area
 * is the percentile the red dot is labelled with. The dot comes in from the
 * left edge of the history to where today sits, then keeps a slow ping going:
 * the one moving thing in the card is the one number that is today's.
 */
export function SignalHistogram({
  dist, fmt, pctLabel, label,
}: {
  dist: RvDist;
  /** Axis labels in the signal's own unit. */
  fmt: (v: number) => string;
  /** "13th", already ordinal. */
  pctLabel: string;
  label: string;
}) {
  const W = 260, padX = 6, top = 15, base = 46, H = 58;
  const n = dist.counts.length;
  const span = dist.hi - dist.lo || 1;
  const max = Math.max(1, ...dist.counts);
  const plotW = W - 2 * padX;
  const bw = plotW / n;
  const x = (v: number) => padX + ((v - dist.lo) / span) * plotW;
  const cx = x(dist.current);
  const curBin = Math.min(n - 1, Math.max(0, Math.floor(((dist.current - dist.lo) / span) * n)));
  const tagX = Math.min(W - padX - 22, Math.max(padX + 22, cx));
  const meanX = x(dist.mean);
  const showMean = meanX - padX > 44 && W - padX - meanX > 44;
  // The outer 2.5% of months on each side, tinted, with a dashed cutoff: a dot
  // in the tint is a level the history has rarely seen.
  const has95 = dist.p025 !== undefined && dist.p975 !== undefined;
  const x025 = has95 ? x(dist.p025!) : padX;
  const x975 = has95 ? x(dist.p975!) : W - padX;

  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" className="mt-1 block overflow-visible" role="img"
         aria-label={`${label}: histogram of ${dist.n} months from ${dist.from}; today ${fmt(dist.current)}, `
           + `the ${pctLabel} percentile`
           + (has95 ? `; 95% of months between ${fmt(dist.p025!)} and ${fmt(dist.p975!)}` : "")}>
      {has95 && (
        <g>
          <rect x={padX} y={top - 3} width={Math.max(0, x025 - padX)} height={base - top + 3}
                fill={RED} opacity={0.08} />
          <rect x={x975} y={top - 3} width={Math.max(0, W - padX - x975)} height={base - top + 3}
                fill={RED} opacity={0.08} />
          {[x025, x975].map((xx, i) => (
            <line key={i} x1={xx} x2={xx} y1={top - 3} y2={base} stroke={RED} strokeWidth={0.8}
                  strokeDasharray="2 1.5" opacity={0.55} />
          ))}
        </g>
      )}
      {dist.counts.map((c, i) => {
        const h = (c / max) * (base - top);
        return c > 0 && (
          <rect key={i} x={padX + i * bw + 0.4} y={base - h} width={Math.max(bw - 0.8, 0.6)} height={h}
                fill={NAVY} opacity={i <= curBin ? 0.5 : 0.16} />
        );
      })}
      <line x1={padX} x2={W - padX} y1={base} y2={base} stroke={GRID} strokeWidth={0.8} />
      <line x1={meanX} x2={meanX} y1={top - 2} y2={base} stroke={MUTED} strokeWidth={0.7}
            strokeDasharray="2 2" />
      <line x1={cx} x2={cx} y1={11} y2={base} stroke={RED} strokeWidth={0.7} opacity={0.45} />
      <text x={tagX} y={8.5} textAnchor="middle" fontSize={8.5} fontWeight={600} fill={RED}
            fontFamily="Consolas, ui-monospace, monospace">{pctLabel} pct</text>

      <g className="rv-dot" style={{ ["--dx" as any]: `${padX - cx}px` }}>
        <circle className="rv-ping" cx={cx} cy={base} r={3.4} fill={RED} />
        <circle cx={cx} cy={base} r={3.4} fill={RED} stroke="#FFFFFF" strokeWidth={1} />
      </g>

      <g fontSize={8} fill={MUTED} fontFamily="Consolas, ui-monospace, monospace">
        <text x={padX} y={H - 1}>{fmt(dist.lo)}</text>
        <text x={W - padX} y={H - 1} textAnchor="end">{fmt(dist.hi)}</text>
        {showMean && <text x={meanX} y={H - 1} textAnchor="middle">mean {fmt(dist.mean)}</text>}
      </g>
    </svg>
  );
}

/** Where today sits against the central 95%, in words: the line under a
 *  histogram that says at a glance whether the level is extreme. */
export function RangeNote({ dist, fmt }: { dist: RvDist; fmt: (v: number) => string }) {
  if (dist.p025 === undefined || dist.p975 === undefined) return null;
  const below = dist.current < dist.p025;
  const above = dist.current > dist.p975;
  return (
    <div className={below || above ? "font-medium text-fail" : "text-muted"}>
      95% of months {fmt(dist.p025)} to {fmt(dist.p975)}:{" "}
      {below ? "today is below it, in the lowest 2.5% - extreme"
        : above ? "today is above it, in the highest 2.5% - extreme"
        : "today is inside it"}
    </div>
  );
}

// ---------------------------------------------------------------------------
// three years of the score, small in the row and large on hover
// ---------------------------------------------------------------------------

const POP_W = 470;
const POP_H = 300;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function monthLabel(iso: string, long = false): string {
  const [y, m] = iso.split("-");
  return `${MONTHS[Number(m) - 1]} ${long ? y : y.slice(2)}`;
}

/**
 * The row's sparkline, which opens the readable chart when the pointer rests on
 * it (or it takes focus). The chart is rendered into document.body at the
 * sparkline's screen position, to its left: the column is the table's last and
 * the table scrolls sideways inside its panel, which would cut a positioned
 * child off. The chart stays open while the pointer is on it, so its months can
 * be hovered.
 */
export function ScoreHistory({
  history, label, longLeg, shortLeg, neutral, strong, fmt,
}: {
  history: RvHistoryPoint[];
  label: string;
  longLeg: string;
  shortLeg: string;
  neutral: number;
  strong: number;
  fmt: (v: number | null | undefined) => string;
}) {
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const ref = useRef<HTMLSpanElement>(null);
  const hideT = useRef<ReturnType<typeof setTimeout> | null>(null);
  const values = history.map((h) => h.score);
  const last = values.length ? values[values.length - 1] : 0;

  const show = () => {
    if (hideT.current) clearTimeout(hideT.current);
    const r = ref.current?.getBoundingClientRect();
    if (!r || values.length < 2) return;
    let x = r.left - POP_W - 12;
    if (x < 8) x = Math.min(r.right + 12, window.innerWidth - POP_W - 8);
    const y = Math.max(8, Math.min(r.top + r.height / 2 - POP_H / 2, window.innerHeight - POP_H - 8));
    setPos({ x, y });
  };
  const hideSoon = () => {
    if (hideT.current) clearTimeout(hideT.current);
    hideT.current = setTimeout(() => setPos(null), 140);
  };

  useEffect(() => {
    if (!pos) return;
    const close = () => setPos(null);
    window.addEventListener("scroll", close, true);
    return () => window.removeEventListener("scroll", close, true);
  }, [pos]);
  useEffect(() => () => { if (hideT.current) clearTimeout(hideT.current); }, []);

  return (
    <>
      <span ref={ref} tabIndex={0} onMouseEnter={show} onMouseLeave={hideSoon} onFocus={show}
            onBlur={() => setPos(null)}
            aria-label={`${label}: the score over the last ${values.length} months; hover for the chart`}
            className="inline-block cursor-zoom-in rounded-sm px-0.5 py-1 outline-none
                       hover:bg-lineSoft focus-visible:ring-1 focus-visible:ring-navy2">
        <Sparkline values={values} width={64} colour={last >= 0 ? NAVY : COPPER} />
      </span>
      {pos && typeof document !== "undefined" && createPortal(
        <div role="tooltip" style={{ left: pos.x, top: pos.y, width: POP_W }}
             onMouseEnter={() => { if (hideT.current) clearTimeout(hideT.current); }}
             onMouseLeave={hideSoon}
             onClick={(e) => e.stopPropagation()}
             className="enter fixed z-[60] rounded border border-line bg-panel p-3 text-left
                        text-[11px] font-normal normal-case leading-snug tracking-normal shadow-lg">
          <div className="text-[12px] font-semibold text-navy">{label}</div>
          <div className="mb-1 text-muted">Composite score at each of the last {history.length} month-ends,{" "}
            {monthLabel(history[0].month, true)} to {monthLabel(history[history.length - 1].month, true)}</div>
          <ScoreChart history={history} neutral={neutral} strong={strong} fmt={fmt} />
          <p className="mt-1.5 text-[10.5px] text-muted">
            Each month is scored as it would have been at the time: value and carry against only the months
            before it, trend and macro as they stood. Navy above zero favours {longLeg}, copper below
            favours {shortLeg}. Shaded: neutral (|score| &lt; {neutral}); dashed: a full stance from
            ±{strong}.</p>
        </div>,
        document.body,
      )}
    </>
  );
}

const SIGNAL_NAMES: readonly RvSignalKey[] = ["value", "carry", "trend", "macro"];

function ScoreChart({
  history, neutral, strong, fmt,
}: {
  history: RvHistoryPoint[];
  neutral: number;
  strong: number;
  fmt: (v: number | null | undefined) => string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const W = POP_W - 24, H = 176, ml = 30, mr = 40, mt = 8, mb = 20;
  const n = history.length;
  const s = history.map((h) => h.score);
  let lo = Math.min(-strong - 0.15, ...s);
  let hi = Math.max(strong + 0.15, ...s);
  const padY = (hi - lo) * 0.05;
  lo -= padY; hi += padY;
  const x = (i: number) => ml + (i / Math.max(1, n - 1)) * (W - ml - mr);
  const y = (v: number) => mt + (1 - (v - lo) / (hi - lo)) * (H - mt - mb);
  const step = hi - lo > 4 ? 1 : 0.5;
  const ticks: number[] = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi + 1e-9; t += step) ticks.push(Math.round(t * 100) / 100);

  const line = s.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  const area = `${line}L${x(n - 1).toFixed(1)},${y(0).toFixed(1)}L${x(0).toFixed(1)},${y(0).toFixed(1)}Z`;
  const y0 = y(0);

  // Month labels: the first and last month, and every January not crowding them.
  const xLabels = history.map((h, i) => ({ i, m: h.month })).filter(({ i, m }) =>
    i === 0 || i === n - 1 || (m.slice(5, 7) === "01" && i > 3 && i < n - 4));

  const onMove = (e: React.MouseEvent) => {
    const r = svgRef.current?.getBoundingClientRect();
    if (!r) return;
    const mx = ((e.clientX - r.left) / r.width) * W;
    const i = Math.round(((mx - ml) / (W - ml - mr)) * (n - 1));
    setHover(Math.max(0, Math.min(n - 1, i)));
  };
  const at = hover ?? n - 1;
  const p = history[at];

  return (
    <div>
      <div className="flex flex-wrap items-baseline gap-x-3 font-mono text-[10.5px]">
        <span className="text-navy">{monthLabel(p.month, true)}</span>
        <span>score <b className={p.score >= 0 ? "text-navy" : "text-[#A14E3A]"}>{fmt(p.score)}</b></span>
        {SIGNAL_NAMES.some((k) => k in p) && SIGNAL_NAMES.map((k) => (
          <span key={k} className="text-muted">{k} {fmt(p[k])}</span>
        ))}
      </div>
      <svg ref={svgRef} viewBox={`0 0 ${W} ${H}`} width="100%" className="mt-1 block"
           onMouseMove={onMove} onMouseLeave={() => setHover(null)} role="img"
           aria-label={`Score from ${history[0].month} to ${history[n - 1].month}`}>
        <defs>
          <clipPath id="rv-above"><rect x={0} y={0} width={W} height={y0} /></clipPath>
          <clipPath id="rv-below"><rect x={0} y={y0} width={W} height={H - y0} /></clipPath>
        </defs>

        <rect x={ml} width={W - ml - mr} y={y(neutral)} height={y(-neutral) - y(neutral)} fill={SOFT} />
        {ticks.map((t) => (
          <g key={t}>
            <line x1={ml} x2={W - mr} y1={y(t)} y2={y(t)} stroke={t === 0 ? "#BDB6A6" : GRID}
                  strokeWidth={t === 0 ? 0.9 : 0.5} />
            <text x={ml - 4} y={y(t) + 3} textAnchor="end" fontSize={9} fill={MUTED}
                  fontFamily="Consolas, ui-monospace, monospace">
              {t === 0 ? "0" : `${t > 0 ? "+" : "−"}${Math.abs(t)}`}</text>
          </g>
        ))}
        {[strong, -strong].map((t) => (
          <line key={t} x1={ml} x2={W - mr} y1={y(t)} y2={y(t)} stroke={MUTED} strokeWidth={0.7}
                strokeDasharray="4 3" />
        ))}
        {/* A paper halo, so a line crossing a label leaves it legible. */}
        <g fontSize={8.5} fill={MUTED} stroke="#FBFAF7" strokeWidth={3} paintOrder="stroke"
           strokeLinejoin="round">
          <text x={W - mr - 3} y={y(strong) - 3} textAnchor="end">overweight</text>
          <text x={W - mr - 3} y={y(-strong) + 10} textAnchor="end">underweight</text>
          <text x={ml + 3} y={y(neutral) + 9}>neutral</text>
        </g>

        <path d={area} fill={NAVY} opacity={0.1} clipPath="url(#rv-above)" />
        <path d={area} fill={COPPER} opacity={0.14} clipPath="url(#rv-below)" />
        <path d={line} fill="none" stroke={NAVY} strokeWidth={1.7} strokeLinejoin="round"
              clipPath="url(#rv-above)" />
        <path d={line} fill="none" stroke={COPPER} strokeWidth={1.7} strokeLinejoin="round"
              clipPath="url(#rv-below)" />
        {s.map((v, i) => (
          <circle key={i} cx={x(i)} cy={y(v)} r={i === n - 1 ? 3.2 : 1.6} fill={v >= 0 ? NAVY : COPPER} />
        ))}
        <text x={x(n - 1) + 6} y={y(s[n - 1]) + 3} fontSize={10} fontWeight={600}
              fill={s[n - 1] >= 0 ? NAVY : COPPER}
              fontFamily="Consolas, ui-monospace, monospace">{fmt(s[n - 1])}</text>

        {hover !== null && (
          <g pointerEvents="none">
            <line x1={x(hover)} x2={x(hover)} y1={mt} y2={H - mb} stroke={MUTED} strokeWidth={0.6} />
            <circle cx={x(hover)} cy={y(s[hover])} r={3.6} fill="none" stroke={NAVY} strokeWidth={1.2} />
          </g>
        )}

        {xLabels.map(({ i, m }) => (
          <g key={i}>
            <line x1={x(i)} x2={x(i)} y1={H - mb} y2={H - mb + 3} stroke={GRID} />
            <text x={x(i)} y={H - 6} fontSize={9} fill={MUTED}
                  textAnchor={i === 0 ? "start" : i === n - 1 ? "end" : "middle"}>{monthLabel(m)}</text>
          </g>
        ))}
        <rect x={ml} y={mt} width={W - ml - mr} height={H - mt - mb} fill="transparent" />
      </svg>
    </div>
  );
}
