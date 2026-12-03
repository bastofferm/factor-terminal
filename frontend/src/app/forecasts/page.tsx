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
 * Nothing here is computed: GET /api/meta/overview cuts the latest forecast and
 * relative-value runs down to the fields shown.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { Stat } from "@/components/Chart";
import {
  FigureCard, INK, Masthead, Pipeline, SERIF, WayIn, WayInPage, Watermark,
} from "@/components/landing/Landing";
import { fz, regimeShort } from "@/components/returns/RelativeValue";
import { THEME_COLOUR, fmtChange, fmtLevel, monthLabel } from "@/components/returns/Macro";
import { Overview, api, pct } from "@/lib/api";
import { usePublishSnapshot } from "@/lib/chat-context";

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
  const strongest = rv?.views.filter((v) => v.score !== null)
    .sort((a, b) => Math.abs(b.score!) - Math.abs(a.score!))[0];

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
        <FigureCard index={0}>
          <Stat label="Cash, next ten years" size="hero" animate={f?.cash ?? null} format={(v) => pct(v, 2)}
                hint="The 10y yield less its term premium: the short rates the curve expects" />
        </FigureCard>
        <FigureCard index={1}>
          <Stat label="Expected inflation" size="hero" animate={f?.inflation?.value ?? null}
                format={(v) => pct(v, 2)}
                hint={f?.inflation ? `${f.inflation.source.replace("FRED:", "")} breakeven, ${f.inflation.as_of}` : undefined} />
        </FigureCard>
        <FigureCard index={2}>
          <Stat label="Growth / inflation momentum" size="hero"
                value={<span className="text-[20px]">{rv ? regimeShort(rv.regime) : "—"}</span>}
                hint={rv ? `growth z ${fz(rv.growth_z)} · inflation z ${fz(rv.inflation_z)}` : undefined} />
        </FigureCard>
        <FigureCard index={3}>
          <Stat label="Strongest view today" size="hero" value={strongest ? fz(strongest.score) : "—"}
                hint={strongest ? `${strongest.label} · ${strongest.stance}` : undefined} />
        </FigureCard>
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

/**
 * Every class's ten-year expected return with its 5-95% band, sorted, cash as
 * a dashed line through them. The one picture the section exists to draw.
 */
function ClassRanges({ forecast }: { forecast: Overview["forecast"] }) {
  if (!forecast || !forecast.classes.length) {
    return <div className="text-[12px]" style={{ color: INK }}>No ten-year forecast has been run yet.{" "}
      <Link href="/returns" className="text-navy2 underline">Run one</Link>; it takes about ten seconds.</div>;
  }
  const rows = [...forecast.classes].sort((a, b) => b.expected - a.expected);
  const lo = Math.min(forecast.cash, ...rows.map((r) => r.p5 ?? r.expected)) - 0.01;
  const hi = Math.max(forecast.cash, ...rows.map((r) => r.p95 ?? r.expected)) + 0.01;
  const x = (v: number) => ((v - lo) / (hi - lo)) * 100;
  const half = Math.ceil(rows.length / 2);
  const col = (part: typeof rows, offset: number) => (
    <div className="relative space-y-[5px]">
      <div className="pointer-events-none absolute inset-y-0 border-l border-dashed"
           style={{ left: `calc(158px + (100% - 208px) * ${x(forecast.cash) / 100})`, borderColor: "#6F7890" }} />
      {part.map((r, i) => (
        <div key={r.key} className="rise flex items-center gap-2"
             style={{ animationDelay: `${360 + (offset + i) * 40}ms` }}
             title={`${r.label}: ${pct(r.expected, 1)} a year, 5-95% band ${pct(r.p5, 1)} to ${pct(r.p95, 1)}`}>
          <div className="w-[150px] shrink-0 truncate text-[11px] text-navy">{r.label}</div>
          <div className="relative h-[10px] flex-1">
            <div className="absolute inset-y-[3px] rounded-full"
                 style={{ left: `${x(r.p5 ?? r.expected)}%`, width: `${x(r.p95 ?? r.expected) - x(r.p5 ?? r.expected)}%`,
                          background: "rgba(47,77,115,0.22)" }} />
            <div className="absolute top-0 h-[10px] w-[10px] -translate-x-1/2 rounded-full border-2 border-[#EDECE9]"
                 style={{ left: `${x(r.expected)}%`, background: r.expected >= forecast.cash ? "#2F4D73" : "#C2703D" }} />
          </div>
          <div className="w-[42px] shrink-0 text-right font-mono text-[10.5px] text-navy">{pct(r.expected, 1)}</div>
        </div>
      ))}
    </div>
  );
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-3">
        <div className="text-[12.5px] text-navy">
          <b className="font-semibold">Ten-year expected return</b> by class, a year, in USD, with the 5-95% band
        </div>
        <div className="font-mono text-[10px]" style={{ color: INK }}>
          forecast run {forecast.run_id} of {forecast.as_of} · dashed: cash {pct(forecast.cash, 2)} ·
          copper: below cash
        </div>
      </div>
      <div className="grid gap-x-10 gap-y-[5px] lg:grid-cols-2">
        {col(rows.slice(0, half), 0)}
        {col(rows.slice(half), half)}
      </div>
    </div>
  );
}

// --- the macro now -----------------------------------------------------------------

function MacroNow({ rv }: { rv: NonNullable<Overview["relative_value"]> }) {
  return (
    <section className="enter rounded border border-line bg-panel px-4 py-3.5" style={{ animationDelay: "140ms" }}>
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="label">The macro the views were scored in</h2>
        <Link href="/returns/macro" className="text-[11px] text-navy2 transition hover:text-navy">
          {rv.macro_variables} series since 2000 for the US, euro area, Japan and EMs →</Link>
      </div>
      <div className="mt-2.5 grid grid-cols-2 gap-x-5 gap-y-3 sm:grid-cols-4 xl:grid-cols-7">
        {rv.macro.map((m) => (
          <div key={m.id} className="min-w-0 border-l-2 pl-2" style={{ borderColor: THEME_COLOUR[m.theme] }}>
            <div className="truncate text-2xs uppercase tracking-label text-muted" title={m.label}>{m.short}</div>
            <div className="font-sans text-[17px] font-semibold tabular-nums text-navy">
              {fmtLevel(m.now?.value, m)}</div>
            <div className="font-mono text-[10px] text-muted">
              {fmtChange(m.now?.chg_12m, m)} 12M · {monthLabel(m.now?.as_of)}</div>
          </div>
        ))}
      </div>
    </section>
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
