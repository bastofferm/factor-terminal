"use client";

/**
 * Overview: the terminal's front door.
 *
 * Every other page answers a question you already have. This one is for the
 * reader who does not have one yet - a colleague sent them a link, or they are
 * deciding whether the terminal is worth their afternoon. It began as the risk
 * model's landing page; the terminal has since grown a return side, relative
 * value, the macro behind it and the agents that choose and summarise, and that
 * page now opens the Factor Risk section instead.
 *
 * So this one is a map. The four sections in the order the work happens -
 * inputs, the risk model, the return forecasts, the portfolios built from both -
 * each with the state it is in today and a way into every page; the capabilities
 * that cut across them; and a line of what the terminal reads today.
 *
 * Nothing shown is computed that is not on another page. Figures come from
 * /api/health, /api/meta/factors and /api/meta/overview, which cuts the stored
 * runs down to the fields quoted here.
 */

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Glyph, GlyphName, Masthead, SERIF, Watermark, useReducedMotion,
} from "@/components/landing/Landing";
import { fmtChange, fmtLevel, monthLabel } from "@/components/returns/Macro";
import { fz, regimeShort } from "@/components/returns/RelativeValue";
import { FactorMeta, Overview, api, num, pct } from "@/lib/api";
import { useChat, usePublishSnapshot } from "@/lib/chat-context";

interface Health {
  status: string;
  as_of: string;
  active_factors: number;
}

export default function TerminalOverview() {
  const [health, setHealth] = useState<Health | null>(null);
  const [ov, setOv] = useState<Overview | null>(null);
  const [factors, setFactors] = useState<FactorMeta[]>([]);
  const [reached, setReached] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // Failures are tolerated part by part: the map is the point of this page and
    // does not depend on any of them.
    Promise.all([
      api.health().catch(() => null),
      api.overview().catch((e) => { setError(String(e.message ?? e)); return null; }),
      api.factors().catch(() => []),
    ]).then(([h, o, f]) => {
      setHealth(h as Health | null);
      setReached(!!h);
      setOv(o as Overview | null);
      setFactors(f as FactorMeta[]);
    });
  }, []);

  const span = useMemo(() => historySpan(factors), [factors]);
  const f = ov?.forecast ?? null;
  const rv = ov?.relative_value ?? null;
  const us = f?.classes.find((c) => c.key === "us_equity");
  const strongest = rv?.views.filter((v) => v.score !== null)
    .sort((a, b) => Math.abs(b.score!) - Math.abs(a.score!))[0];

  usePublishSnapshot(ov ? {
    page_is: "the terminal overview: the landing page, a map of the four sections",
    as_of: ov.as_of,
    data: ov.data,
    factor_risk: { active_factors: health?.active_factors ?? null, history_from: span.first,
                   history_to: span.last, model_agent: ov.agent },
    return_forecasts: f ? { run: f.run_id, as_of: f.as_of, cash: f.cash, classes: f.classes.length,
                            us_equity_10y: us?.expected ?? null } : null,
    relative_value: rv ? { run: rv.run_id, regime: rv.regime?.label ?? null,
                           strongest_view: strongest ? { label: strongest.label, score: strongest.score,
                                                         stance: strongest.stance } : null } : null,
    portfolio_optimization: "planned; nothing computed yet",
  } : null);

  return (
    <div className="space-y-4">
      <Masthead
        label="Multi-asset research terminal"
        title="Risk, expected returns and relative value"
        live={reached === null ? null : health?.status === "ok"}
        asOf={health?.as_of}
        watermark={<TerminalMath />}
        footer={<Today health={health} ov={ov} span={span} />}
      >
        <p>
          A daily factor model for risk, ten-year building-block forecasts for returns, relative-value and
          timing signals with the macro they were read in; portfolio construction on both comes next.
          Every number traces to a stored run and the series behind it, and every model is judged on data
          it did not see.
        </p>
      </Masthead>

      {error && (
        <p className="rounded border border-fail/30 bg-fail/5 p-3 text-[12px] text-fail">
          Could not reach the API: {error}. The map below still applies; the figures do not.
        </p>
      )}

      <SectionMap health={health} ov={ov} span={span} />
      <Across ov={ov} />
    </div>
  );
}

// --- the watermark --------------------------------------------------------------

/** The risk model's equation and the return side's identity, turning over. */
function TerminalMath() {
  const v = "#2F4D73";
  return (
    <Watermark width="50%">
      <svg viewBox="0 0 640 260" className="h-full w-full" preserveAspectRatio="xMidYMid meet">
        <g className="apt-a" fill={v} stroke="none" transform="translate(80,0)">
          <g fontSize="34" {...SERIF}>
            <text x="14" y="148">
              r<tspan fontSize="20" dy="8">i,t</tspan>
              <tspan dy="-8" fontStyle="normal"> = </tspan>
              α<tspan fontSize="20" dy="8">i</tspan>
              <tspan dy="-8" fontStyle="normal"> + </tspan>
            </text>
          </g>
          <text x="232" y="158" fontSize="56" fontFamily="'Times New Roman', serif">Σ</text>
          <text x="238" y="104" fontSize="18" {...SERIF}>K</text>
          <text x="228" y="192" fontSize="18" {...SERIF}>k=1</text>
          <g fontSize="34" {...SERIF}>
            <text x="288" y="148">
              β<tspan fontSize="20" dy="8">i,k</tspan>
              <tspan dy="-8"> f</tspan>
              <tspan fontSize="20" dy="8">k,t</tspan>
              <tspan dy="-8" fontStyle="normal"> + </tspan>
              ε<tspan fontSize="20" dy="8">i,t</tspan>
            </text>
          </g>
        </g>
        <g className="apt-b" fill={v} stroke="none">
          <g fontSize="34" {...SERIF}>
            <text x="40" y="146">
              E<tspan fontStyle="normal">[</tspan>R<tspan fontSize="20" dy="8">10y</tspan>
              <tspan dy="-8" fontStyle="normal">] ≈ </tspan>
              y<tspan fontStyle="normal"> + </tspan>g<tspan fontStyle="normal"> + </tspan>π
              <tspan fontStyle="normal"> + </tspan>Δv
            </text>
          </g>
        </g>
      </svg>
    </Watermark>
  );
}

// --- today, in five chips ---------------------------------------------------------------

/** One reading a chip shows: what it is, the figure, and a line of context. */
interface Fact { label: string; value: string; hint?: string }

type ForecastClass = NonNullable<Overview["forecast"]>["classes"][number];

/** A chip per section, each with the readings it turns through. */
interface ChipSpec { section: string; href: string; facts: Fact[] }

const FLIP_MS = 10_000;

function signed(x: number | null | undefined, digits = 1): string {
  if (x === null || x === undefined || !isFinite(x)) return "—";
  const s = Math.abs(x * 100).toFixed(digits);
  return `${x > 0 ? "+" : x < 0 ? "−" : ""}${s}%`;
}

function todayChips(health: Health | null, ov: Overview | null, span: Span): ChipSpec[] {
  const d = ov?.data;
  const f = ov?.forecast ?? null;
  const rv = ov?.relative_value ?? null;
  const agent = ov?.agent;

  const data: Fact[] = [
    { label: "Data to", value: ov?.as_of ?? health?.as_of ?? "—",
      hint: d ? `${d.live_inputs} live inputs, ${d.behind} behind` : undefined },
  ];
  if (d) {
    data.push({ label: "Level series", value: `${d.level_series}`, hint: `${d.macro_series} of them macro releases` });
    if (d.last_run) {
      data.push({ label: "Last refresh", value: d.last_run.status,
                  hint: `${d.last_run.job.replace(/_/g, " ")}, ${d.last_run.started_at.slice(0, 10)}` });
    }
  }

  const risk: Fact[] = [
    { label: "Risk model", value: health ? `${health.active_factors} factors` : "—",
      hint: span.years ? `${num(span.years, 1)} years of daily history` : undefined },
  ];
  if (span.first) risk.push({ label: "History from", value: span.first.slice(0, 4), hint: `daily, to ${span.last}` });
  risk.push({ label: "Structure", value: "nine blocks", hint: "residualised down a hierarchy, one covariance" });
  if (agent) {
    risk.push({ label: "Model agent", value: `${agent.runs} runs`,
               hint: `on ${agent.securities} securities, ${agent.passed} passed held-out` });
  }

  const fc: Fact[] = [];
  if (f) {
    const byKey = (k: string) => f.classes.find((c) => c.key === k);
    const ranked = [...f.classes].sort((a, b) => b.expected - a.expected);
    const band = (c: ForecastClass) =>
      c.p5 !== null && c.p95 !== null ? `a year; 90% band ${pct(c.p5, 1)} to ${pct(c.p95, 1)}` : "a year";
    const us = byKey("us_equity");
    if (us) fc.push({ label: "US equities, 10y", value: pct(us.expected, 1), hint: `a year; cash ${pct(f.cash, 1)}` });
    const top = ranked[0], low = ranked[ranked.length - 1];
    if (top) fc.push({ label: `Highest, 10y`, value: pct(top.expected, 1), hint: `${top.label}, ${band(top)}` });
    if (low && low !== top) fc.push({ label: `Lowest, 10y`, value: pct(low.expected, 1), hint: `${low.label}, ${band(low)}` });
    fc.push({ label: "Cash, 10y", value: pct(f.cash, 1),
              hint: f.inflation ? `inflation ${pct(f.inflation.value, 1)} a year` : "a year" });
    fc.push({ label: "Classes forecast", value: `${f.classes.length}`, hint: `ten-year building blocks, ${f.as_of}` });
  }
  if (!fc.length) fc.push({ label: "US equities, 10y", value: "—" });

  const macro: Fact[] = [];
  if (rv) {
    const cpi = rv.macro.find((m) => m.id === "cpi_yoy");
    macro.push({ label: "Growth / inflation", value: regimeShort(rv.regime),
                 hint: cpi?.now ? `CPI ${pct(cpi.now.value, 1)} y/y` : "the scorecard's macro regime" });
    for (const m of rv.macro) {
      if (!m.now) continue;
      macro.push({ label: m.label, value: fmtLevel(m.now.value, m),
                   hint: `${fmtChange(m.now.chg_12m, m)} in 12M · ${monthLabel(m.now.as_of)}` });
    }
  } else {
    macro.push({ label: "Growth / inflation", value: "—" });
  }

  const views: Fact[] = [];
  if (rv) {
    const scored = rv.views.filter((v) => v.score !== null)
      .sort((a, b) => Math.abs(b.score!) - Math.abs(a.score!));
    scored.slice(0, 5).forEach((v, i) => views.push({
      label: i === 0 ? "Strongest view" : `View, #${i + 1} by size`, value: fz(v.score),
      hint: `${v.label} · ${v.stance}` }));
    views.push({ label: "To act on", value: `${rv.views.filter((v) => v.act).length} of ${rv.views.length}`,
                 hint: "outside the no-trade band this month" });
    if (rv.te_total !== null) {
      views.push({ label: "Tracking error", value: pct(rv.te_total, 2), hint: "of the scorecard's tilts together" });
    }
  }
  if (!views.length) views.push({ label: "Strongest view", value: "—" });

  return [
    { section: "Data", href: "/health", facts: data },
    { section: "Factor risk", href: "/factor-risk", facts: risk },
    { section: "Ten-year forecasts", href: "/returns", facts: fc },
    { section: "Macro", href: "/returns/macro", facts: macro },
    { section: "Relative value", href: "/returns/relative", facts: views },
  ];
}

/**
 * The latest stored runs in five chips, one per section. Every ten seconds each
 * chip rolls to its next reading, one after the other, so the strip shows more
 * than five numbers without growing. Each chip opens its section.
 *
 * The motion: the strip wipes in left to right and each chip's text rises as
 * the wipe reaches it; a hairline along the bottom of each chip fills over the
 * ten seconds, so the next change is never a surprise; the old reading leaves
 * upwards as the new one comes up from below. Pointing at the strip, focusing
 * a chip or leaving the tab holds the clock, and the hairlines stop where they
 * are. A reader who asked for less motion gets the readings changing in place,
 * with no hairline.
 */
function Today({ health, ov, span }: { health: Health | null; ov: Overview | null; span: Span }) {
  const chips = useMemo(() => todayChips(health, ov, span), [health, ov, span]);
  const [tick, setTick] = useState(0);
  const [held, setHeld] = useState(false);
  const [hidden, setHidden] = useState(false);
  const calm = useReducedMotion();
  const paused = held || hidden;

  // What the hairlines are drawing against: a change in how many readings each
  // chip has (the API answering) starts the cycle over, bars included.
  const sig = chips.map((c) => c.facts.length).join(",");
  const left = useRef(FLIP_MS);
  const lastSig = useRef(sig);

  useEffect(() => {
    const on = () => setHidden(document.visibilityState !== "visible");
    on();
    document.addEventListener("visibilitychange", on);
    return () => document.removeEventListener("visibilitychange", on);
  }, []);

  // One clock for the strip. Holding it keeps the time already run, so on
  // release it finishes the cycle rather than starting a new one - which is
  // what the paused hairlines show.
  useEffect(() => {
    if (lastSig.current !== sig) { lastSig.current = sig; left.current = FLIP_MS; }
    if (paused) return;
    const start = performance.now();
    let fired = false;
    const id = window.setTimeout(() => {
      fired = true;
      left.current = FLIP_MS;
      setTick((t) => t + 1);
    }, left.current);
    return () => {
      window.clearTimeout(id);
      if (!fired) left.current = Math.max(0, left.current - (performance.now() - start));
    };
  }, [paused, tick, sig]);

  return (
    <div onMouseEnter={() => setHeld(true)} onMouseLeave={() => setHeld(false)}
         onFocus={() => setHeld(true)} onBlur={() => setHeld(false)}>
      <div className="mb-2 text-[12.5px] text-navy"><b className="font-semibold">Today</b>, from the latest stored runs</div>
      {/* One strip in a muted slate blue, the chips joined by hairlines: the
          grid's own background shows through the one-pixel gaps. The last chip
          spans what a short last row leaves, so no gap shows as a block. */}
      <div className="strip-wipe grid grid-cols-2 gap-px overflow-hidden rounded-md bg-[#6A82A1]
                      shadow-[0_1px_2px_rgba(42,47,58,0.10)] sm:grid-cols-3 lg:grid-cols-5"
           style={{ animationDelay: "320ms" }}>
        {chips.map((c, i) => (
          <TodayChip key={c.section} c={c} i={i} tick={tick} sig={sig} paused={paused} calm={calm} />
        ))}
      </div>
    </div>
  );
}

function TodayChip({ c, i, tick, sig, paused, calm }: {
  c: ChipSpec; i: number; tick: number; sig: string; paused: boolean; calm: boolean;
}) {
  const n = c.facts.length;
  const k = tick % n;
  const cycles = n > 1;
  const rolling = cycles && !calm && tick > 0;
  // Each chip turns a beat after the one before it, so the strip reads left to right.
  const beat = `${i * 110}ms`;

  return (
    <Link href={c.href}
          className="group relative flex min-w-0 flex-col overflow-hidden bg-[#4B6587] px-4 pb-3 pt-3
                     text-white transition-colors duration-200 last:col-span-2 hover:bg-[#536F92]
                     lg:last:col-span-1">
      {/* An accent that draws itself across the top on hover. */}
      <span aria-hidden="true"
            className="pointer-events-none absolute inset-x-0 top-0 h-[2px] origin-left scale-x-0 bg-white/60
                       transition-transform duration-300 group-hover:scale-x-100" />

      <div className="rise flex flex-1 flex-col" style={{ animationDelay: `${420 + i * 80}ms` }}>
        {/* The reading. Clipped, so the roll happens inside the chip. */}
        <div className="relative overflow-hidden">
          {rolling && (
            <div key={`out-${tick}`} aria-hidden="true" className="chip-out absolute inset-x-0 top-0"
                 style={{ animationDelay: beat }}>
              <Reading fact={c.facts[(tick - 1) % n]} section={c.section} />
            </div>
          )}
          <div key={`in-${tick}`} className={rolling ? "chip-in" : ""} style={{ animationDelay: beat }}>
            <Reading fact={c.facts[k]} section={c.section} />
          </div>
        </div>

        {/* Where the chip goes, and which reading is up. Outside the roll, so
            they stay put while the reading turns. */}
        <div className="mt-auto flex items-center justify-between gap-2 pt-2">
          <span className="text-[10px] font-semibold uppercase tracking-[0.08em] text-white/85 transition-colors
                           group-hover:text-white">
            {c.section}{" "}
            <span className="inline-block transition-transform duration-200 group-hover:translate-x-1">→</span>
          </span>
          {cycles && (
            <span aria-hidden="true" className="flex shrink-0 items-center gap-[3px]">
              {c.facts.map((_, j) => (
                <span key={j} style={{ transitionDelay: beat }}
                      className={"h-[4px] rounded-full transition-all duration-300 "
                        + (j === k ? "w-[10px] bg-white" : "w-[4px] bg-white/30")} />
              ))}
            </span>
          )}
        </div>
      </div>

      {/* Time to the next reading. */}
      {cycles && !calm && (
        <span key={`${tick}-${sig}`} aria-hidden="true"
              className="chip-timer pointer-events-none absolute inset-x-0 bottom-0 h-[2px] bg-white/35"
              style={{ animationDuration: `${FLIP_MS}ms`, animationPlayState: paused ? "paused" : "running" }} />
      )}
    </Link>
  );
}

function Reading({ fact, section }: { fact: Fact; section: string }) {
  return (
    <>
      <div className="truncate text-2xs font-medium uppercase tracking-label text-[#C3D0E0]">{fact.label}</div>
      <div className="mt-0.5 truncate text-[17px] font-semibold tabular-nums">{fact.value}</div>
      <div className="truncate text-[10.5px] text-[#E4EAF2]" title={fact.hint}>{fact.hint ?? section}</div>
    </>
  );
}

// --- the four sections ------------------------------------------------------------------

interface Section {
  n: string;
  title: string;
  href: string;
  glyph: GlyphName;
  tagline: string;
  figures: [string, string][];
  pages: { href: string; label: string }[];
  planned?: boolean;
}

/**
 * The four sections, left to right in the order the work happens, joined by the
 * arrows data actually flows along: inputs feed both models, both models feed
 * the portfolios. Each card is a way in - its pages, and its overview.
 */
function SectionMap({ health, ov, span }: { health: Health | null; ov: Overview | null; span: Span }) {
  const d = ov?.data;
  const f = ov?.forecast ?? null;
  const rv = ov?.relative_value ?? null;
  const agent = ov?.agent;
  const top = f ? [...f.classes].sort((a, b) => b.expected - a.expected)[0] : undefined;
  const lastRun = d?.last_run
    ? `${d.last_run.job.replace(/_/g, " ")} ${d.last_run.status}, ${d.last_run.started_at.slice(0, 10)}` : "—";

  const sections: Section[] = [
    {
      n: "01", title: "Data", href: "/health", glyph: "pulse",
      tagline: "Prices, yields, spreads, valuations and macro releases, each resuming from its own watermark.",
      figures: [
        ["Live inputs", d ? `${d.live_inputs}${d.behind ? `, ${d.behind} behind` : ", none behind"}` : "—"],
        ["Level series", d ? `${d.level_series}, ${d.macro_series} of them macro` : "—"],
        ["Last run", lastRun],
      ],
      pages: [{ href: "/health", label: "Data Health" }, { href: "/ops", label: "Operations" }],
    },
    {
      n: "02", title: "Factor Risk", href: "/factor-risk", glyph: "grid",
      tagline: "Daily factors in nine blocks, residualised down a hierarchy, shrunk into one covariance, backtested.",
      figures: [
        ["Factors", health ? `${health.active_factors} in nine blocks` : "—"],
        ["History", span.years ? `${num(span.years, 1)} years, from ${span.first?.slice(0, 4)}` : "—"],
        ["Model agent", agent ? `${agent.runs} runs on ${agent.securities} securities, ${agent.passed} passed` : "—"],
      ],
      pages: [
        { href: "/factors", label: "Factor Explorer" }, { href: "/raw", label: "Raw Explorer" },
        { href: "/matrix", label: "Covariance & PCA" }, { href: "/loadings", label: "Loadings Lab" },
        { href: "/risk", label: "Risk Lens" },
      ],
    },
    {
      n: "03", title: "Return Forecasts", href: "/forecasts", glyph: "horizon",
      tagline: "Ten-year building blocks with bands and a track record; relative value and timing; the macro beside them.",
      figures: [
        ["Classes", f ? `${f.classes.length}, highest ${top ? `${top.label} ${pct(top.expected, 1)}` : "—"}` : "—"],
        ["Cash, 10y", f ? `${pct(f.cash, 2)}, inflation ${pct(f.inflation?.value, 2)}` : "—"],
        ["Views", rv ? `${rv.views.length} pairs, ${rv.views.filter((v) => v.act).length} to act on` : "—"],
      ],
      pages: [
        { href: "/returns", label: "Ten-Year Forecasts" },
        { href: "/returns/relative", label: "Relative Value & Timing" },
        { href: "/returns/macro", label: "Macro" },
      ],
    },
    {
      n: "04", title: "Portfolio Optimization", href: "/portfolio", glyph: "target", planned: true,
      tagline: "Portfolios built from the risk model and the forecasts, judged out of sample on what they produce.",
      figures: [
        ["Risk side", "factor covariance, specific risk, betas"],
        ["Return side", "ten-year vectors and their bands"],
        ["Status", "planned; nothing computed yet"],
      ],
      pages: [{ href: "/portfolio", label: "Roadmap" }],
    },
  ];

  return (
    <div>
      <h2 className="label mb-2 px-0.5">Four sections, in the order the work happens</h2>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {sections.map((s, i) => (
          <div key={s.n} className="relative">
            <SectionCard s={s} index={i} />
            {/* The flow to the next section, between the cards on a wide screen. */}
            {i < sections.length - 1 && (
              <div aria-hidden="true"
                   className="pointer-events-none absolute -right-[13px] top-[38px] z-10 hidden h-[14px] w-[14px]
                              items-center justify-center rounded-full border border-line bg-bg text-[9px]
                              text-navy3 xl:flex">→</div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}

function SectionCard({ s, index }: { s: Section; index: number }) {
  return (
    <section
      className={"enter group flex h-full flex-col rounded border px-4 pb-3.5 pt-4 transition-all duration-200 "
        + "hover:shadow-[0_4px_14px_rgba(42,47,58,0.08)] "
        + (s.planned ? "border-dashed border-line bg-panel/60" : "border-line bg-panel hover:border-navy2")}
      style={{ animationDelay: `${120 + index * 60}ms`,
               ["--draw-delay" as string]: `${380 + index * 80}ms` } as React.CSSProperties}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-[11px] text-navy3">{s.n}</span>
          <Glyph name={s.glyph} />
        </div>
        {s.planned && (
          <span className="rounded-sm bg-lineSoft px-1.5 py-0.5 text-[9px] font-semibold uppercase tracking-wide
                           text-navy3">soon</span>
        )}
      </div>
      <Link href={s.href} className="mt-2 text-[16px] font-semibold leading-tight text-navy hover:underline">
        {s.title}</Link>
      <p className="mt-1 text-[11.5px] leading-snug text-muted">{s.tagline}</p>

      <dl className="mt-3 space-y-1.5 border-t border-lineSoft pt-2.5">
        {s.figures.map(([k, v]) => (
          <div key={k} className="flex items-baseline gap-2">
            <dt className="w-[86px] shrink-0 text-2xs uppercase tracking-label text-muted">{k}</dt>
            <dd className={"min-w-0 text-[11.5px] " + (s.planned ? "text-muted" : "font-mono text-navy")}>{v}</dd>
          </div>
        ))}
      </dl>

      <ul className="mt-3 flex flex-wrap gap-1.5 border-t border-lineSoft pt-2.5">
        {s.pages.map((p) => (
          <li key={p.href}>
            <Link href={p.href}
                  className="inline-block rounded border border-line bg-white px-2 py-0.5 text-[11px] text-navy
                             transition hover:border-navy2 hover:text-navy2">
              {p.label}</Link>
          </li>
        ))}
      </ul>
      <Link href={s.href}
            className="mt-auto pt-3 text-[11px] font-medium text-navy2 transition hover:text-navy">
        {s.planned ? "What it will build on →" : `Open ${s.title} →`}</Link>
    </section>
  );
}

// --- across the sections ------------------------------------------------------------------

/**
 * What every section shares: an assistant that reads what the pages drew, the
 * agents that choose and summarise, and the provenance that lets a reader check
 * either.
 */
function Across({ ov }: { ov: Overview | null }) {
  const { setOpen } = useChat();
  const tiles: { glyph: GlyphName; title: string; body: string; href?: string; action?: () => void;
                 cta: string }[] = [
    { glyph: "chat", title: "Ask", cta: "Open the assistant",
      action: () => setOpen(true),
      body: "Every page publishes the figures it has drawn. The assistant answers from those, says which "
          + "page and when, and quotes nothing it was not given." },
    { glyph: "agent", title: "Model agent", href: "/loadings", cta: "Loadings Lab",
      body: `A DeepSeek agent proposes estimation and risk specifications; code fits and scores them on a `
          + `validation span; one held-out test gives the verdict.${ov?.agent ? ` ${ov.agent.runs} runs so far.` : ""}` },
    { glyph: "doc", title: "Checked summaries", href: "/returns/relative", cta: "Relative Value",
      body: "DeepSeek reads the relative-value scorecard and writes the summary; a summary quoting any number "
          + "the run does not contain is refused." },
    { glyph: "refresh", title: "Refresh and provenance", href: "/ops", cta: "Operations",
      body: "One refresh runs the chain stage by stage. Every run is stored with its inputs and assumptions, "
          + "and Data Health says what went stale." },
  ];
  return (
    <div>
      <h2 className="label mb-2 px-0.5">Across the sections</h2>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-4">
        {tiles.map((t, i) => {
          const inner = (
            <>
              <span className="sheen pointer-events-none absolute inset-y-0 w-1/3 -skew-x-12"
                    style={{ animationDelay: `${700 + i * 55}ms` }} />
              <div className="relative flex items-center gap-2">
                <Glyph name={t.glyph} />
                <span className="text-[12.5px] font-semibold text-navy">{t.title}</span>
              </div>
              <p className="relative mt-1.5 text-[11px] leading-snug text-muted">{t.body}</p>
              <span className="relative mt-2 inline-block text-[11px] text-navy2 transition
                               group-hover:translate-x-0.5 group-hover:text-navy">{t.cta} →</span>
            </>
          );
          const cls = "enter group relative block overflow-hidden rounded border border-line bg-panel px-3.5 py-3 "
            + "text-left transition-all duration-200 hover:-translate-y-0.5 hover:border-navy2 hover:bg-white "
            + "hover:shadow-[0_4px_14px_rgba(42,47,58,0.10)]";
          const style = { animationDelay: `${420 + i * 45}ms`,
                          ["--draw-delay" as string]: `${620 + i * 55}ms` } as React.CSSProperties;
          return t.href
            ? <Link key={t.title} href={t.href} className={cls} style={style}>{inner}</Link>
            : <button key={t.title} onClick={t.action} className={cls} style={style}>{inner}</button>;
        })}
      </div>
    </div>
  );
}

// --- shared ------------------------------------------------------------------------------

interface Span { first: string | null; last: string | null; years: number | null }

function historySpan(factors: FactorMeta[]): Span {
  const dated = factors.filter((f) => f.first_date && f.last_date);
  if (!dated.length) return { first: null, last: null, years: null };
  const first = dated.reduce((a, f) => (f.first_date! < a ? f.first_date! : a), dated[0].first_date!);
  const last = dated.reduce((a, f) => (f.last_date! > a ? f.last_date! : a), dated[0].last_date!);
  return { first, last,
           years: (new Date(last).getTime() - new Date(first).getTime()) / (365.25 * 24 * 3600 * 1000) };
}
