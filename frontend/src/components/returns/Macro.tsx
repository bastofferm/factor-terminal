"use client";

/**
 * The pieces of Return Forecasts > Macro: a tile per macro variable, the path of
 * the scorecard's growth and inflation momentum, the table of how each view's
 * value and carry have moved with each variable, and the two charts that open
 * one cell of it.
 *
 * The tiles draw their history as inline SVG, like the scorecard's histograms:
 * two dozen Plotly instances to show a line each would cost more than the rest
 * of the page. Plotly is kept for the three charts a reader works with.
 *
 * Colour on a correlation is direction, as on the scorecard: navy when the two
 * move together, copper when they move apart, deeper with size. A correlation
 * inside its noise band is printed but not tinted, because a tint would claim a
 * relationship the sample cannot tell from chance.
 */

import { useMemo, useState } from "react";
import { Chart, Panel } from "@/components/Chart";
import { InfoTip } from "@/components/InfoTip";
import { Toggle } from "@/components/returns/shared";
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
  const sign = x > 0 ? "+" : x < 0 ? "−" : "";
  if (v.unit === "pct") return `${sign}${Math.abs(x * 100).toFixed(pctDigits(v))} pp`;
  if (v.unit === "x") return `${sign}${Math.abs(x).toFixed(1)}`;
  const d = v.id === "vix" ? 1 : 2;
  return `${sign}${Math.abs(x).toFixed(d)}`;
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
  months, values, colour, width = 240, height = 46, hover, onHover,
}: {
  months: string[];
  values: (number | null)[];
  colour: string;
  width?: number;
  height?: number;
  hover: number | null;
  onHover: (i: number | null) => void;
}) {
  const n = values.length;
  const finite = values.filter((v): v is number => v !== null && isFinite(v));
  if (finite.length < 2) return <div style={{ height }} />;
  const lo = Math.min(...finite), hi = Math.max(...finite);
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
      {h === null
        ? <circle cx={x(last)} cy={y(values[last]!)} r={1.8} fill={colour} />
        : <>
            <line x1={x(h)} x2={x(h)} y1={0} y2={height} stroke="#9AA0AB" strokeWidth={0.75}
                  vectorEffect="non-scaling-stroke" />
            <circle cx={x(h)} cy={y(values[h]!)} r={2} fill={colour} />
          </>}
    </svg>
  );
}

function VariableTile({
  v, months, selected, onSelect,
}: {
  v: MacroVariable;
  months: string[];
  selected: boolean;
  onSelect: () => void;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const colour = THEME_COLOUR[v.theme];
  const now = v.now;
  const shown = hover !== null && v.values[hover] !== null ? v.values[hover] : now?.value ?? null;
  const when = hover !== null && v.values[hover] !== null ? months[hover] : now?.as_of;
  const tip = [v.label, v.how, v.reading ? `Reading: ${v.reading}.` : null, `Source: ${v.source}.`]
    .filter(Boolean).join("\n");
  return (
    <button onClick={onSelect} title={tip} aria-pressed={selected}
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
        <MiniSeries months={months} values={v.values} colour={colour} hover={hover} onHover={setHover} />
      </div>
      {now && (
        <div className="mt-1 flex items-center gap-1.5" title={`${ordinal(now.pct)} percentile of ${now.n} months since ${monthLabel(now.from)}`}>
          <div className="relative h-[3px] flex-1 rounded-full bg-lineSoft">
            <div className="absolute top-1/2 h-[7px] w-[7px] -translate-x-1/2 -translate-y-1/2 rounded-full border border-white"
                 style={{ left: `${now.pct * 100}%`, background: colour }} />
          </div>
          <span className="shrink-0 font-mono text-[9.5px] text-muted">{ordinal(now.pct)} pct</span>
        </div>
      )}
    </button>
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
             the pointer on a line to read a month; click a tile to set it against the views below.</>}>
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
// the regime's path
// ---------------------------------------------------------------------------

const QUAD_TEXT: readonly [number, number, string][] = [
  [-1, 1, "growth slowing<br>inflation rising"],
  [1, 1, "growth accelerating<br>inflation rising"],
  [-1, -1, "growth slowing<br>inflation falling"],
  [1, -1, "growth accelerating<br>inflation falling"],
];

/**
 * Where the scorecard's two macro inputs have been, month by month: the last
 * two years as a trail that darkens toward today. The dashed square is the band
 * inside which an axis counts as steady and names no direction.
 */
export function RegimePath({
  history, regime, months = 24,
}: {
  history: MacroHistory;
  regime: RvRegime | null;
  months?: number;
}) {
  const g = history.variables.find((v) => v.id === "growth_momentum");
  const inf = history.variables.find((v) => v.id === "inflation_momentum");
  const band = regime?.band ?? 0.5;
  const pts = useMemo(() => {
    if (!g || !inf) return [];
    const out: { m: string; x: number; y: number }[] = [];
    history.months.forEach((m, i) => {
      const x = g.values[i], y = inf.values[i];
      if (x !== null && y !== null) out.push({ m, x, y });
    });
    return out.slice(-months);
  }, [g, inf, history.months, months]);
  if (!g || !inf || pts.length < 2) {
    return (
      <Panel title="Growth and inflation momentum">
        <p className="text-[12px] text-muted">The scorecard&apos;s growth and inflation inputs are not in
          this run&apos;s history.</p>
      </Panel>
    );
  }
  const last = pts[pts.length - 1];
  const lim = Math.max(1.5, ...pts.map((p) => Math.abs(p.x)), ...pts.map((p) => Math.abs(p.y))) + 0.3;
  const shade = pts.map((_, i) => 0.18 + 0.82 * (i / (pts.length - 1)));
  return (
    <Panel title="Growth and inflation momentum: the last two years"
           actions={<InfoTip metric={MM.regime_path} />}
           caption={<>The scorecard&apos;s macro inputs month by month: growth is minus the three-month change
             in the NFCI, inflation the three-month change in the 10y breakeven, each a z against its own
             history. Inside the dashed square (±{band.toFixed(1)}) an axis counts as steady. Today:{" "}
             <b className="text-navy">{regime?.label ?? "—"}</b>.</>}>
      <Chart height={300} numericX
             data={[
               { type: "scatter", mode: "lines", x: pts.map((p) => p.x), y: pts.map((p) => p.y),
                 line: { color: "#B8C2D1", width: 1 }, hoverinfo: "skip", showlegend: false } as any,
               { type: "scatter", mode: "markers", x: pts.map((p) => p.x), y: pts.map((p) => p.y),
                 text: pts.map((p) => monthLabel(p.m)),
                 marker: { size: pts.map((_, i) => 5 + 5 * (i / (pts.length - 1))),
                           color: shade.map((a) => `rgba(${NAVY},${a.toFixed(2)})`) },
                 hovertemplate: "%{text}<br>growth %{x:+.2f}<br>inflation %{y:+.2f}<extra></extra>",
                 showlegend: false } as any,
               { type: "scatter", mode: "markers+text", x: [last.x], y: [last.y],
                 text: [monthLabel(last.m)], textposition: "top center",
                 textfont: { size: 10, color: "#A14E3A" },
                 marker: { size: 12, color: "#DC2626", line: { color: "#fff", width: 1.5 } },
                 hoverinfo: "skip", showlegend: false } as any,
             ]}
             layout={{
               hovermode: "closest", margin: { l: 48, r: 12, t: 12, b: 40 },
               xaxis: { title: { text: "growth momentum, z", font: { size: 10 } }, range: [-lim, lim],
                        zeroline: true },
               yaxis: { title: { text: "inflation momentum, z", font: { size: 10 } }, range: [-lim, lim],
                        zeroline: true },
               shapes: [{ type: "rect", x0: -band, x1: band, y0: -band, y1: band,
                          line: { color: "#9AA0AB", width: 1, dash: "dash" }, fillcolor: "rgba(0,0,0,0)" }],
               annotations: QUAD_TEXT.map(([sx, sy, text]) => ({
                 x: sx * (lim - 0.1), y: sy * (lim - 0.1), text, showarrow: false,
                 xanchor: sx < 0 ? "left" : "right", yanchor: sy > 0 ? "top" : "bottom",
                 font: { size: 9.5, color: "#9AA0AB" }, align: sx < 0 ? "left" : "right",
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
