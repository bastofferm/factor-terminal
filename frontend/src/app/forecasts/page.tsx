"use client";

/**
 * Return Forecasts: the section's front door.
 *
 * Three screens sit behind it - the ten-year building blocks, relative value and
 * timing, and the macro the views were scored in - and they answer different
 * questions at different horizons. This page says which is which before a
 * reader opens one: what each class should earn over a decade and how wide the
 * band is, what the shorter-horizon signals lean towards today, and where the
 * economy stands, each figure quoted from the latest stored runs.
 *
 * It is the most animated page in the app, because it is a cover: the bands
 * open out of their points, a highlight walks the classes and reads out each
 * band, the figure cards turn over to a second and third reading, and every
 * small chart draws itself. None of it carries a number the text does not, and
 * all of it stops under prefers-reduced-motion.
 *
 * Nothing here is computed but one difference - real cash, shown beside both of
 * its terms: GET /api/meta/overview cuts the latest forecast and relative-value
 * runs down to the fields shown, the small charts included.
 */

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  FlipCard, INK, Masthead, Pipeline, SERIF, Spark, WayIn, WayInPage, Watermark,
  useDocumentHidden, useReducedMotion,
} from "@/components/landing/Landing";
import { fz, regimeShort } from "@/components/returns/RelativeValue";
import { THEME_COLOUR, fmtChange, fmtLevel, monthLabel } from "@/components/returns/Macro";
import { useCountUp } from "@/hooks/useCountUp";
import { Overview, RvSignalKey, api, pct } from "@/lib/api";
import { usePublishSnapshot } from "@/lib/chat-context";

type Forecast = NonNullable<Overview["forecast"]>;
type Relative = NonNullable<Overview["relative_value"]>;
type View = Relative["views"][number];

const NAVY = "#2F4D73";
const COPPER = "#C2703D";

export default function ForecastsOverview() {
  const [ov, setOv] = useState<Overview | null>(null);
  const [reached, setReached] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.overview()
      .then((o) => { setOv(o); setReached(true); })
      .catch((e) => { setError(String(e.message ?? e)); setReached(false); });
  }, []);

  const f = ov?.forecast ?? null;
  const rv = ov?.relative_value ?? null;
  const ranked = useMemo(() => (rv?.views ?? []).filter((v) => v.score !== null)
    .sort((a, b) => Math.abs(b.score!) - Math.abs(a.score!)), [rv]);

  usePublishSnapshot(ov ? {
    page_is: "the Return Forecasts overview: the section's landing page",
    forecast_run: f ? { run_id: f.run_id, as_of: f.as_of, cash: f.cash, inflation: f.inflation?.value ?? null,
                        classes: f.classes.map((c) => ({ label: c.label, expected: c.expected,
                                                         band_p5: c.p5, band_p95: c.p95 })) } : null,
    relative_value_run: rv ? { run_id: rv.run_id, data_as_of: rv.data_as_of, regime: rv.regime?.label ?? null,
                               views: rv.views.map((v) => ({ label: v.label, score: v.score, stance: v.stance })) }
      : null,
    macro_now: rv?.macro.map((m) => ({ label: m.label, value: m.now?.value ?? null, as_of: m.now?.as_of ?? null })),
  } : null);

  return (
    <div className="space-y-4">
      <Masthead
        label="Return forecasts"
        title={<>What each class should earn over a decade,<br className="hidden sm:inline" /> and when to lean on it</>}
        live={reached}
        asOf={rv?.data_as_of ?? ov?.as_of}
        watermark={<ReturnMath />}
        footer={<ClassRanges forecast={f} />}
      >
        <p>
          {f ? <b className="text-navy">{f.classes.length} asset classes</b> : "Asset classes"} forecast
          from blocks observable today - income, real growth, inflation and the change in valuation -
          each with its source, a band rather than a point, and a record against the decades that
          followed. Beside them, {rv ? <b className="text-navy">{rv.views.length} relative-value pairs</b>
            : "relative-value pairs"} scored on value, carry, trend and macro, and the economy those
          scores were read in.
        </p>
      </Masthead>

      {error && (
        <p className="rounded border border-fail/30 bg-fail/5 p-3 text-[12px] text-fail">
          Could not reach the API: {error}. The description above still applies; the figures do not.
        </p>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <FlipCard index={0} faces={cashFaces(f)} />
        <FlipCard index={1} faces={inflationFaces(f, rv)} />
        <FlipCard index={2} faces={momentumFaces(rv)} />
        <FlipCard index={3} faces={viewFaces(ranked)} />
      </div>

      {rv && rv.macro.length > 0 && <MacroNow rv={rv} />}

      <Pipeline title="How a forecast gets here"
                subtitle="Six stages, from the long histories to the signals; each is a page or a stored run."
                link={{ href: "/returns", label: "Run it" }} steps={PIPELINE} />

      <WayIn pages={PAGES} />
    </div>
  );
}

// --- the watermark ------------------------------------------------------------

/**
 * The two sentences the section is built on, turning over behind the masthead:
 * the building-block identity of a ten-year return, and the composite score of
 * a relative-value view.
 */
function ReturnMath() {
  const v = "#2F4D73";
  return (
    <Watermark width="50%">
      <svg viewBox="0 0 640 260" className="h-full w-full" preserveAspectRatio="xMidYMid meet">
        <g className="apt-a" fill={v} stroke="none">
          <g fontSize="34" {...SERIF}>
            <text x="20" y="146">
              E<tspan fontStyle="normal">[</tspan>R<tspan fontSize="20" dy="8">10y</tspan>
              <tspan dy="-8" fontStyle="normal">] ≈ </tspan>
              y<tspan fontStyle="normal"> + </tspan>g<tspan fontStyle="normal"> + </tspan>π
              <tspan fontStyle="normal"> + </tspan>Δ<tspan>v</tspan>
            </text>
          </g>
          <g fontSize="15" fontFamily="Inter, sans-serif" fill={v}>
            <text x="186" y="188">income</text>
            <text x="268" y="188">growth</text>
            <text x="338" y="188">inflation</text>
            <text x="430" y="188">valuation</text>
          </g>
        </g>
        <g className="apt-b" fill={v} stroke="none" transform="translate(60,0)">
          <g fontSize="34" {...SERIF}>
            <text x="40" y="150">S<tspan fontStyle="normal"> = </tspan></text>
          </g>
          <path d="M130 140 H420" stroke={v} strokeWidth="2" />
          <text x="150" y="122" fontSize="46" fontFamily="'Times New Roman', serif">Σ</text>
          <g fontSize="30" {...SERIF}>
            <text x="190" y="120">w<tspan fontSize="18" dy="8">k</tspan><tspan dy="-8"> z</tspan>
              <tspan fontSize="18" dy="8">k</tspan></text>
          </g>
          <text x="210" y="196" fontSize="46" fontFamily="'Times New Roman', serif">Σ</text>
          <g fontSize="30" {...SERIF}>
            <text x="250" y="194">w<tspan fontSize="18" dy="8">k</tspan></text>
          </g>
          <g fontSize="15" fontFamily="Inter, sans-serif">
            <text x="300" y="120">k ∈ value, carry,</text>
            <text x="300" y="98">trend, macro</text>
          </g>
        </g>
      </svg>
    </Watermark>
  );
}

// --- the classes, as ranges ------------------------------------------------------

/** How long the highlight rests on a class before moving to the next. */
const SPOT_MS = 3_200;

/**
 * Every class's ten-year expected return with its 5-95% band, sorted, cash as
 * a dashed line through them. The one picture the section exists to draw.
 *
 * Cash drops in first, then each point lands and its band opens out of it. Once
 * they have, a highlight walks the classes in order and reads out each band's
 * ends, the one figure the picture leaves to the eye. Pointing at a class takes
 * the highlight there and holds it; the walk resumes from it on leaving.
 */
function ClassRanges({ forecast }: { forecast: Overview["forecast"] }) {
  const calm = useReducedMotion();
  const hidden = useDocumentHidden();
  // -1 until the bands have opened: the walk starts after the entrance.
  const [spot, setSpot] = useState(-1);
  const [held, setHeld] = useState<number | null>(null);
  const rows = useMemo(() => [...(forecast?.classes ?? [])].sort((a, b) => b.expected - a.expected),
                       [forecast]);

  useEffect(() => {
    if (calm || hidden || held !== null || rows.length === 0) return;
    const t = window.setTimeout(() => setSpot((s) => (s + 1) % rows.length),
                                spot < 0 ? 2_400 : SPOT_MS);
    return () => window.clearTimeout(t);
  }, [calm, hidden, held, spot, rows.length]);

  if (!forecast || !rows.length) {
    return <div className="text-[12px]" style={{ color: INK }}>No ten-year forecast has been run yet.{" "}
      <Link href="/returns" className="text-navy2 underline">Run one</Link>; it takes about ten seconds.</div>;
  }
  const lit = held ?? (calm ? null : spot);
  const lo = Math.min(forecast.cash, ...rows.map((r) => r.p5 ?? r.expected)) - 0.01;
  const hi = Math.max(forecast.cash, ...rows.map((r) => r.p95 ?? r.expected)) + 0.01;
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100;
  const half = Math.ceil(rows.length / 2);
  const col = (part: typeof rows, offset: number) => (
    <div className="relative space-y-[5px]">
      <div className="line-drop pointer-events-none absolute inset-y-0 border-l border-dashed"
           style={{ left: `calc(158px + (100% - 208px) * ${x(forecast.cash) / 100})`, borderColor: "#6F7890",
                    animationDelay: "260ms" }} />
      {part.map((r, i) => (
        <RangeRow key={r.key} r={r} order={offset + i} x={x} cash={forecast.cash}
                  lit={lit === offset + i} onEnter={() => setHeld(offset + i)} />
      ))}
    </div>
  );
  return (
    <div>
      {/* Room above the first row for the highlight's read-out. */}
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
        <div className="text-[12.5px] text-navy">
          <b className="font-semibold">Ten-year expected return</b> by class, a year, in USD, with the 5-95% band
        </div>
        <div className="font-mono text-[10px]" style={{ color: INK }}>
          forecast run {forecast.run_id} of {forecast.as_of} · dashed: cash {pct(forecast.cash, 2)} ·
          copper: below cash
        </div>
      </div>
      <div className="grid gap-x-10 gap-y-[5px] lg:grid-cols-2"
           onMouseLeave={() => { if (held !== null) setSpot(held); setHeld(null); }}>
        {col(rows.slice(0, half), 0)}
        {col(rows.slice(half), half)}
      </div>
    </div>
  );
}

function RangeRow({ r, order, x, cash, lit, onEnter }: {
  r: Forecast["classes"][number];
  order: number;
  x: (v: number) => number;
  cash: number;
  lit: boolean;
  onEnter: () => void;
}) {
  const shown = useCountUp(r.expected, 900);
  const lo = r.p5 ?? r.expected;
  const hi = r.p95 ?? r.expected;
  // The band grows out of the point, so its origin is where the point sits in it.
  const origin = hi > lo ? ((r.expected - lo) / (hi - lo)) * 100 : 50;
  const at = 440 + order * 55;
  return (
    <div className={`rise relative -mx-1.5 flex items-center gap-2 rounded px-1.5 transition-colors duration-500
                     ${lit ? "bg-white/55" : ""}`}
         style={{ animationDelay: `${360 + order * 40}ms` }}
         onMouseEnter={onEnter}
         title={`${r.label}: ${pct(r.expected, 1)} a year, 5-95% band ${pct(r.p5, 1)} to ${pct(r.p95, 1)}`}>
      <div className="w-[150px] shrink-0 truncate text-[11px] text-navy">{r.label}</div>
      <div className="relative h-[10px] flex-1">
        <div className="band-open absolute inset-y-[3px] rounded-full transition-colors duration-500"
             style={{ left: `${x(lo)}%`, width: `${x(hi) - x(lo)}%`, transformOrigin: `${origin}% 50%`,
                      background: lit ? "rgba(47,77,115,0.42)" : "rgba(47,77,115,0.22)",
                      animationDelay: `${at}ms` }} />
        <div className="dot-pop absolute top-0 -ml-[5px] h-[10px] w-[10px] rounded-full border-2 border-[#EDECE9]"
             style={{ left: `${x(r.expected)}%`, background: r.expected >= cash ? NAVY : COPPER,
                      animationDelay: `${at - 140}ms` }} />
        {r.p5 !== null && r.p95 !== null && (
          <div aria-hidden
               className={`pointer-events-none absolute bottom-[calc(100%+2px)] z-10 -translate-x-1/2 whitespace-nowrap
                           rounded border border-line bg-white/95 px-1.5 font-mono text-[9px] leading-[12px] text-navy
                           shadow-[0_2px_6px_rgba(42,47,58,0.12)] transition-all duration-300
                           ${lit ? "translate-y-0 opacity-100" : "translate-y-1 opacity-0"}`}
               style={{ left: `${x(r.expected)}%` }}>
            5-95%: {pct(lo, 1)} to {pct(hi, 1)}
          </div>
        )}
      </div>
      <div className="w-[42px] shrink-0 text-right font-mono text-[10.5px] text-navy">
        {shown === null ? "—" : pct(shown, 1)}</div>
    </div>
  );
}

// --- the figure cards ----------------------------------------------------------------

type FaceSpec = { key: string; title: string; node: React.ReactNode };

/** One face of a figure card: a label, the figure, a line on where it is from, and a chart. */
function Face({ label, value, hint, children }: {
  label: string;
  value: React.ReactNode;
  hint?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="min-w-0">
      {/* Clear of the dots in the corner. */}
      <div className="truncate pr-12 text-2xs uppercase tracking-label text-muted">{label}</div>
      <div className="hero-number mt-0.5 font-sans text-[26px] font-semibold text-navy">{value}</div>
      {hint && <div className="mt-0.5 text-[10px] leading-tight text-muted">{hint}</div>}
      {children && <div className="mt-2.5">{children}</div>}
    </div>
  );
}

/** A figure counting up from zero each time its face arrives. */
function Count({ value, format }: { value: number | null | undefined; format: (v: number) => string }) {
  const shown = useCountUp(value ?? null);
  return <>{shown === null ? "—" : format(shown)}</>;
}

function Caption({ left, right }: { left?: React.ReactNode; right?: React.ReactNode }) {
  return (
    <div className="mt-1 flex items-baseline justify-between gap-2 font-mono text-[9.5px] text-muted">
      <span className="truncate">{left}</span>
      {right && <span className="shrink-0">{right}</span>}
    </div>
  );
}

/** The last month a series has a value for, and that value. */
function lastOf(values: (number | null)[], months: string[]): { value: number; month: string } | null {
  for (let i = values.length - 1; i >= 0; i--) {
    const v = values[i];
    if (v !== null && isFinite(v)) return { value: v, month: months[i] };
  }
  return null;
}

/** Rounded to the figure shown, so a difference of two shown figures adds up by hand. */
const shown2 = (v: number) => Math.round(v * 1e4) / 1e4;

function cashFaces(f: Forecast | null): FaceSpec[] {
  if (!f) return [{ key: "cash", title: "Cash, next ten years", node: <Face label="Cash, next ten years" value="—" /> }];
  const above = f.classes.filter((c) => c.expected >= f.cash).length;
  const xs = f.classes.map((c) => c.expected);
  const faces: FaceSpec[] = [{
    key: "cash", title: "Cash, next ten years",
    node: (
      <Face label="Cash, next ten years" value={<Count value={f.cash} format={(v) => pct(v, 2)} />}
            hint="The 10y yield less its term premium: the short rates the curve expects">
        <ClassStrip forecast={f} />
        <Caption left={`${above} of ${f.classes.length} classes expected above it`}
                 right={`${pct(Math.min(...xs), 1)} to ${pct(Math.max(...xs), 1)}`} />
      </Face>
    ),
  }];
  if (f.inflation) {
    const c = shown2(f.cash);
    const b = shown2(f.inflation.value);
    faces.push({
      key: "real", title: "Real cash, next ten years",
      node: (
        <Face label="Real cash, next ten years" value={<Count value={c - b} format={(v) => pct(v, 2)} />}
              hint={`${pct(c, 2)} cash less ${pct(b, 2)} breakeven inflation`}>
          <RealSplit cash={c} breakeven={b} />
        </Face>
      ),
    });
  }
  return faces;
}

/** Every class's expected return as a tick, leaving the cash line for its place. */
function ClassStrip({ forecast }: { forecast: Forecast }) {
  const xs = forecast.classes.map((c) => c.expected);
  const lo = Math.min(forecast.cash, ...xs);
  const hi = Math.max(forecast.cash, ...xs);
  const pad = (hi - lo) * 0.05 || 0.01;
  const x = (v: number) => ((v - lo + pad) / (hi - lo + 2 * pad)) * 100;
  return (
    <div className="relative h-[18px]">
      <div className="absolute inset-x-0 top-1/2 h-px bg-line" />
      <div className="line-drop absolute inset-y-0 border-l border-dashed"
           style={{ left: `${x(forecast.cash)}%`, borderColor: INK }} />
      {forecast.classes.map((c, i) => (
        <span key={c.key} title={`${c.label}: ${pct(c.expected, 1)}`}
              className="from-cash absolute top-[3px] -ml-px h-[12px] w-[2px] rounded-full"
              style={{ left: `${x(c.expected)}%`, background: c.expected >= forecast.cash ? NAVY : COPPER,
                       opacity: 0.8, ["--from" as string]: `${x(forecast.cash)}%`,
                       animationDelay: `${300 + i * 45}ms` } as React.CSSProperties} />
      ))}
    </div>
  );
}

/** Cash split into the inflation it expects and what is left over, end to end. */
function RealSplit({ cash, breakeven }: { cash: number; breakeven: number }) {
  const real = cash - breakeven;
  // Two parts of one bar only read when both are positive.
  if (cash <= 0 || breakeven < 0 || real < 0) return null;
  return (
    <div>
      <div className="sweep flex h-[10px] overflow-hidden rounded-sm" style={{ animationDelay: "200ms" }}>
        <div style={{ width: `${(breakeven / cash) * 100}%`, background: COPPER, opacity: 0.75 }} />
        <div className="flex-1" style={{ background: NAVY }} />
      </div>
      <Caption left={<>breakeven {pct(breakeven, 2)}</>} right={<>real {pct(real, 2)}</>} />
    </div>
  );
}

function inflationFaces(f: Forecast | null, rv: Relative | null): FaceSpec[] {
  const months = rv?.spark?.months ?? [];
  const be = rv?.spark?.series.breakeven_10y ?? null;
  const cpi = rv?.spark?.series.cpi_yoy ?? null;
  const cpiNow = rv?.macro.find((m) => m.id === "cpi_yoy") ?? null;
  const expected = f?.inflation?.value ?? null;
  const beLast = be ? lastOf(be, months) : null;
  const faces: FaceSpec[] = [{
    key: "breakeven", title: "Expected inflation",
    node: (
      <Face label="Expected inflation" value={<Count value={expected} format={(v) => pct(v, 2)} />}
            hint={f?.inflation ? `${f.inflation.source.replace("FRED:", "")} breakeven, ${f.inflation.as_of}: the forecast's input`
              : undefined}>
        {be && (
          <>
            <Spark values={be} colour={THEME_COLOUR.inflation} level={expected} height={28} delay={200} />
            <Caption left={`10y breakeven since ${monthLabel(months[0])}`}
                     right={beLast ? `${monthLabel(beLast.month)} ${pct(beLast.value, 2)}` : undefined} />
          </>
        )}
      </Face>
    ),
  }];
  if (cpiNow?.now) {
    const now = cpiNow.now;
    faces.push({
      key: "cpi", title: "CPI inflation",
      node: (
        <Face label="CPI inflation, y/y" value={<Count value={now.value} format={(v) => fmtLevel(v, cpiNow)} />}
              hint={`${fmtChange(now.chg_12m, cpiNow)} in 12 months · ${monthLabel(now.as_of)}`}>
          {cpi && (
            <>
              <Spark values={cpi} colour={THEME_COLOUR.inflation} level={expected} height={28} delay={200} />
              <Caption left={`since ${monthLabel(months[0])}`}
                       right={expected !== null ? `dashed: expected ${pct(expected, 2)}` : undefined} />
            </>
          )}
        </Face>
      ),
    });
  }
  return faces;
}

function momentumFaces(rv: Relative | null): FaceSpec[] {
  if (!rv) return [{ key: "regime", title: "Growth / inflation momentum",
                     node: <Face label="Growth / inflation momentum" value="—" /> }];
  const months = rv.spark?.months ?? [];
  const g = rv.spark?.series.growth_momentum ?? null;
  const inf = rv.spark?.series.inflation_momentum ?? null;
  const band = rv.regime?.band ?? 0.5;
  const faces: FaceSpec[] = [{
    key: "regime", title: "Growth / inflation momentum",
    node: (
      <Face label="Growth / inflation momentum"
            value={<span className="text-[20px]">{regimeShort(rv.regime)}</span>}
            hint={`growth z ${fz(rv.growth_z)} · inflation z ${fz(rv.inflation_z)}`}>
        {g && inf && (
          <>
            <Compass g={g} inf={inf} band={band} />
            <Caption left="the last twelve months" right={`shaded: within ±${band}`} />
          </>
        )}
      </Face>
    ),
  }];
  const axis = (key: "growth" | "inflation", z: number | null, how: string | null,
                path: (number | null)[] | null, reading: string | undefined) => ({
    key, title: `${key === "growth" ? "Growth" : "Inflation"} momentum`,
    node: (
      <Face label={`${key === "growth" ? "Growth" : "Inflation"} momentum, z`}
            value={<Count value={z} format={(v) => fz(v)} />} hint={how ?? undefined}>
        {path && (
          <>
            <Spark values={path} colour={THEME_COLOUR[key]} band={[-band, band]} zero height={28} delay={200} />
            <Caption left={`since ${monthLabel(months[0])}`} right={reading ? `read as ${reading}` : undefined} />
          </>
        )}
      </Face>
    ),
  });
  faces.push(axis("growth", rv.growth_z, rv.growth_how, g, rv.regime?.growth));
  faces.push(axis("inflation", rv.inflation_z, rv.inflation_how, inf, rv.regime?.inflation));
  return faces;
}

/**
 * The growth x inflation plane, and the last year's path through it: growth
 * momentum across, inflation momentum up, the dead zone the regime labels as
 * steady shaded in the middle. The path draws itself and lands on today.
 */
function Compass({ g, inf, band }: { g: (number | null)[]; inf: (number | null)[]; band: number }) {
  const pts: [number, number][] = [];
  for (let k = Math.max(0, g.length - 12); k < g.length; k++) {
    const a = g[k];
    const b = inf[k];
    if (a !== null && b !== null && isFinite(a) && isFinite(b)) pts.push([a, b]);
  }
  if (pts.length < 2) return null;
  // Wide enough for the dead zone and the path, so a quiet year still reads as a path.
  const m = Math.max(band * 1.5, ...pts.flatMap(([a, b]) => [Math.abs(a), Math.abs(b)])) * 1.15;
  const W = 240;
  const H = 60;
  const sx = (v: number) => W / 2 + (v / m) * (W / 2 - 4);
  const sy = (v: number) => H / 2 - (v / m) * (H / 2 - 4);
  const d = pts.map(([a, b], k) => `${k ? "L" : "M"}${sx(a).toFixed(1)} ${sy(b).toFixed(1)}`).join(" ");
  const [ga, ib] = pts[pts.length - 1];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-[60px] w-full overflow-visible" aria-hidden>
      <rect x={sx(-band)} y={sy(band)} width={sx(band) - sx(-band)} height={sy(-band) - sy(band)}
            fill={NAVY} opacity={0.07} rx={2} />
      <line x1={0} x2={W} y1={H / 2} y2={H / 2} stroke="#C9C5BC" />
      <line x1={W / 2} x2={W / 2} y1={0} y2={H} stroke="#C9C5BC" />
      <text x={W - 1} y={H / 2 - 4} textAnchor="end" fontSize={8.5} fill={INK}>growth →</text>
      <text x={W / 2 + 4} y={8} fontSize={8.5} fill={INK}>inflation ↑</text>
      <path d={d} pathLength={1} className="trail-draw" fill="none" stroke={NAVY} strokeOpacity={0.5}
            strokeWidth={1.4} strokeLinejoin="round" strokeLinecap="round" style={{ animationDelay: "250ms" }} />
      {pts.slice(0, -1).map(([a, b], k) => (
        <circle key={k} cx={sx(a)} cy={sy(b)} r={1.7} fill={NAVY} opacity={0.2 + (0.45 * k) / pts.length} />
      ))}
      <circle className="rv-ping" cx={sx(ga)} cy={sy(ib)} r={4} fill="none" stroke={NAVY} strokeWidth={1.2}
              style={{ animationDelay: "1.6s" }} />
      <circle className="dot-pop" cx={sx(ga)} cy={sy(ib)} r={4} fill={NAVY} stroke="#FFFFFF" strokeWidth={1.2}
              style={{ transformBox: "fill-box", transformOrigin: "center", animationDelay: "1.35s" }} />
    </svg>
  );
}

const ORDINAL = ["Strongest view today", "Second strongest view", "Third strongest view"];

function viewFaces(ranked: View[]): FaceSpec[] {
  if (!ranked.length) return [{ key: "view", title: ORDINAL[0], node: <Face label={ORDINAL[0]} value="—" /> }];
  return ranked.slice(0, 3).map((v, r) => ({
    key: v.id, title: ORDINAL[r],
    node: (
      <Face label={ORDINAL[r]} value={<Count value={v.score} format={(x) => fz(x)} />}
            hint={`${v.label} · ${v.stance}`}>
        {v.history?.score && (
          <>
            <Spark values={v.history.score} colour={(v.score ?? 0) >= 0 ? NAVY : COPPER} zero height={24}
                   delay={200} />
            <Caption left={`composite since ${monthLabel(v.history.from)}`} />
          </>
        )}
        <SignalRow v={v} />
      </Face>
    ),
  }));
}

const SIGNALS: readonly RvSignalKey[] = ["value", "carry", "trend", "macro"];

/**
 * The four signals behind a view, each a bar either side of zero (to ±2.5). A
 * signal the pair is not scored on is listed faded, with no bar: its weight is
 * zero, not its reading.
 */
function SignalRow({ v }: { v: View }) {
  const z: Record<RvSignalKey, number | null> = {
    value: v.value_z, carry: v.carry_z, trend: v.trend_z, macro: v.macro_z,
  };
  return (
    <div className="mt-2 grid grid-cols-4 gap-2">
      {SIGNALS.map((k, j) => {
        const val = z[k];
        const w = v.weights?.[k];
        const used = w !== undefined && val !== null;
        const len = used ? (Math.min(Math.abs(val!), 2.5) / 2.5) * 50 : 0;
        return (
          <div key={k} className="min-w-0"
               title={used ? `${k}: z ${fz(val)}, weight ${w!.toFixed(2)}` : `${k}: not scored for this pair`}>
            <div className={`text-[8.5px] uppercase tracking-label ${used ? "text-muted" : "text-muted/40"}`}>{k}</div>
            <div className="relative mt-0.5 h-[4px] rounded-full bg-line/60">
              <div className="absolute -inset-y-[2px] left-1/2 w-px bg-[#C9C5BC]" />
              {used && (
                <div className="sweep absolute inset-y-0 rounded-full"
                     style={{ left: val! >= 0 ? "50%" : `${50 - len}%`, width: `${len}%`,
                              background: val! >= 0 ? NAVY : COPPER,
                              transformOrigin: val! >= 0 ? "left center" : "right center",
                              animationDelay: `${650 + j * 90}ms` }} />
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

// --- the macro now -----------------------------------------------------------------

function MacroNow({ rv }: { rv: Relative }) {
  const months = rv.spark?.months ?? [];
  return (
    <section className="enter rounded border border-line bg-panel px-4 py-3.5" style={{ animationDelay: "140ms" }}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h2 className="label">
          The macro the views were scored in
          {months.length > 0 && (
            <span className="ml-2 normal-case tracking-normal text-muted">
              · charts monthly since {monthLabel(months[0])}</span>
          )}
        </h2>
        <Link href="/returns/macro" className="text-[11px] text-navy2 transition hover:text-navy">
          {rv.macro_variables} series since 2000 for the US, euro area, Japan and EMs →</Link>
      </div>
      <div className="mt-2.5 grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-4 xl:grid-cols-8">
        {rv.macro.map((m, i) => (
          <MacroTile key={m.id} m={m} index={i} values={rv.spark?.series[m.id] ?? null} />
        ))}
      </div>
    </section>
  );
}

function MacroTile({ m, index, values }: {
  m: Relative["macro"][number];
  index: number;
  values: (number | null)[] | null;
}) {
  const counted = useCountUp(m.now?.value ?? null, 900);
  return (
    <div className="min-w-0 rounded-r border-l-2 py-0.5 pl-2 pr-1 transition-colors duration-200 hover:bg-white/70"
         style={{ borderColor: THEME_COLOUR[m.theme] }} title={m.label}>
      <div className="truncate text-2xs uppercase tracking-label text-muted">{m.short}</div>
      <div className="font-sans text-[17px] font-semibold tabular-nums text-navy">
        {counted === null ? "—" : fmtLevel(counted, m)}</div>
      {values && (
        <div className="my-1">
          <Spark values={values} colour={THEME_COLOUR[m.theme]} height={22} delay={320 + index * 90} />
        </div>
      )}
      <div className="truncate font-mono text-[10px] text-muted">
        {fmtChange(m.now?.chg_12m, m)} 12M · {monthLabel(m.now?.as_of)}</div>
    </div>
  );
}

// --- how a forecast gets here ---------------------------------------------------------

const PIPELINE = [
  { step: "Ingest",
    body: "Shiller's monthly data from 1871, country CAPEs, the JST macrohistory panel, FRED yields, spreads and macro releases, fund prices." },
  { step: "Building blocks",
    body: "Income + real growth + inflation + valuation change per class, each block with its source and date." },
  { step: "Band and covariance",
    body: "A strategic covariance from monthly fund returns since 2000, and a simulated band around every expected return." },
  { step: "Implied vectors",
    body: "What market and reference portfolios imply, blended with the blocks at weights you set." },
  { step: "Relative value",
    body: "Nine pairs scored on value, carry, trend and macro, each a z against its own history; a stance, a tilt, a no-trade band." },
  { step: "Macro and record",
    body: "The economy the views were read in, and the blocks' record against the decades that followed." },
] as const;

// --- where to look ----------------------------------------------------------------------

const PAGES: readonly WayInPage[] = [
  { href: "/returns", label: "Ten-Year Forecasts", glyph: "blocks",
    when: "Each class's building blocks, its band, and the rear-view mirror beside it." },
  { href: "/returns#implied", label: "Implied vectors", glyph: "vectors",
    when: "What market and reference portfolios imply, and the blend of them." },
  { href: "/returns#perspectives", label: "Perspectives", glyph: "target",
    when: "Portfolios scored under every return vector: where the views disagree." },
  { href: "/returns#track-record", label: "Track record", glyph: "track",
    when: "The building blocks against the decades that followed: the US since 1901, and a panel of countries." },
  { href: "/returns/relative", label: "Relative Value & Timing", glyph: "pairs",
    when: "Nine pairs on value, carry, trend and macro: stance, tilt and a checked DeepSeek summary." },
  { href: "/returns/macro", label: "Macro", glyph: "compass",
    when: "Inflation, growth, conditions, rates and equities since 2000 for the US, euro area, Japan and EMs, against each view's value and carry." },
];
