"use client";

/**
 * Factor Risk: the section's front door.
 *
 * Until the terminal grew a return side this was the whole app's landing page,
 * and it still does that job for the risk model: what the model is, the state it
 * is in today, the nine blocks, the pipeline end to end, and the screen that
 * answers each kind of question. It sits between the Factor Risk tab and the
 * working screens, so a reader who arrives at the section without a question
 * yet gets a map before the instruments.
 *
 * Nothing shown is computed that is not on another page. The figures are counts
 * and spans over what `/api/meta/*` returns, and each says which.
 */

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { Stat } from "@/components/Chart";
import {
  FigureCard, Masthead, Pipeline, SERIF, WayIn, WayInPage, Watermark, INK, useReducedMotion,
} from "@/components/landing/Landing";
import { Block, FactorMeta, Instrument, api, num } from "@/lib/api";
import { blockStyle } from "@/lib/blocks";
import { EPISODES } from "@/lib/episodes";
import { usePublishSnapshot } from "@/lib/chat-context";

interface Health {
  status: string;
  as_of: string;
  active_factors: number;
}

export default function FactorRiskOverview() {
  const [health, setHealth] = useState<Health | null>(null);
  const [reached, setReached] = useState<boolean | null>(null);
  const [blocks, setBlocks] = useState<Block[]>([]);
  const [factors, setFactors] = useState<FactorMeta[]>([]);
  const [inputs, setInputs] = useState<Instrument[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    // One round of cheap reference reads. Failures are tolerated individually:
    // the prose is the point of this page and does not depend on any of them.
    Promise.all([
      api.health().catch(() => null),
      api.blocks().catch(() => []),
      api.factors().catch(() => []),
      api.instruments("factor_input").catch(() => []),
    ])
      .then(([h, b, f, i]) => {
        setHealth(h as Health | null);
        setReached(!!h);
        setBlocks(b as Block[]);
        setFactors(f as FactorMeta[]);
        setInputs(i as Instrument[]);
      })
      .catch((e) => setError(String(e.message ?? e)));
  }, []);

  const panel = useMemo(() => summarise(factors), [factors]);
  const k = health?.active_factors ?? factors.length;

  usePublishSnapshot(
    factors.length
      ? {
          page_is: "the Factor Risk overview: the section's landing page",
          as_of: health?.as_of ?? null,
          active_factors: health?.active_factors ?? factors.length,
          blocks: blocks.map((b) => ({ id: b.block_id, name: b.name, n_factors: b.n_factors })),
          panel_first_date: panel.first,
          panel_last_date: panel.last,
          longest_factor_observations: panel.maxObs,
          factor_inputs_tracked: inputs.length,
          verdicts: panel.verdicts,
        }
      : null
  );

  return (
    <div className="space-y-4">
      <Masthead
        label="Factor risk model"
        title={<>Return-based risk, built from series<br className="hidden sm:inline" /> you can open and check</>}
        live={reached === null ? null : health?.status === "ok"}
        asOf={health?.as_of}
        watermark={<RiskMath />}
        footer={<HeroSpan panel={panel} />}
      >
        <p>
          {k ? <b className="text-navy">{k} daily factors</b> : "Daily factors"} across nine blocks,
          each one an excess return rather than a score; residualised down a hierarchy so their
          loadings mean something individually; shrunk into a single covariance matrix; and measured
          against what actually happened.
        </p>
      </Masthead>

      {error && (
        <p className="rounded border border-fail/30 bg-fail/5 p-3 text-[12px] text-fail">
          Could not reach the API: {error}. The description above still applies; the figures do not.
        </p>
      )}

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <FigureCard index={0}>
          <Stat label="Active factors" size="hero" animate={health?.active_factors ?? null}
                format={(v) => String(Math.round(v))} hint="Across nine blocks, every one an excess return" />
        </FigureCard>
        <FigureCard index={1}>
          <Stat label="Years of history" size="hero" animate={spanYears(panel)} format={(v) => num(v, 1)}
                hint={panel.first && panel.last ? `${panel.first} → ${panel.last}` : undefined} />
        </FigureCard>
        <FigureCard index={2}>
          <Stat label="Days, longest factor" size="hero" animate={panel.maxObs}
                format={(v) => Math.round(v).toLocaleString("en-US")}
                hint="Trading days on the orthogonalised panel" />
        </FigureCard>
        <FigureCard index={3}>
          <Stat label="Inputs tracked" size="hero" animate={inputs.length || null}
                format={(v) => String(Math.round(v))} hint="Priced instruments feeding factor construction" />
        </FigureCard>
      </div>

      <BlockStrip blocks={blocks} />

      <Pipeline title="How a number gets here" subtitle="Six stages, each runnable and inspectable on its own."
                link={{ href: "/ops", label: "Run it" }} steps={PIPELINE} />

      <WayIn pages={PAGES} />
    </div>
  );
}

// --- the watermark ----------------------------------------------------------

/**
 * The model, written out behind the masthead.
 *
 * It cycles between the two objects the risk model is built on - the exposure
 * vector and the covariance matrix on one side, the pricing equation that
 * relates them on the other. Anyone who reads it learns what the thing is
 * before reading a word of prose; anyone who does not is looking at texture.
 *
 * Drawn as SVG text rather than typeset with KaTeX: at this opacity the
 * difference is invisible, and the page would otherwise pay a few hundred
 * kilobytes for a decoration.
 */
function RiskMath() {
  const v = "#2F4D73";
  return (
    <Watermark>
      <svg viewBox="0 0 640 260" className="h-full w-full" preserveAspectRatio="xMidYMid meet">
        <g className="apt-a" fill={v} stroke={v}>
          <text x="8" y="140" fontSize="34" {...SERIF} stroke="none">β</text>
          <text x="38" y="140" fontSize="30" stroke="none">=</text>
          <path d="M84 52 H70 V212 H84" strokeWidth="2.5" fill="none" />
          <path d="M146 52 H160 V212 H146" strokeWidth="2.5" fill="none" />
          <g fontSize="25" {...SERIF} stroke="none" textAnchor="middle">
            <text x="115" y="88">β<tspan fontSize="16" dy="6">1</tspan></text>
            <text x="115" y="130">β<tspan fontSize="16" dy="6">2</tspan></text>
            <text x="115" y="170" fontStyle="normal">⋮</text>
            <text x="115" y="205">β<tspan fontSize="16" dy="6">K</tspan></text>
          </g>
          <text x="196" y="140" fontSize="34" {...SERIF} stroke="none">Σ</text>
          <text x="228" y="140" fontSize="30" stroke="none">=</text>
          <path d="M276 52 H262 V212 H276" strokeWidth="2.5" fill="none" />
          <path d="M618 52 H632 V212 H618" strokeWidth="2.5" fill="none" />
          <g fontSize="23" {...SERIF} stroke="none" textAnchor="middle">
            {[
              ["11", "12", "⋯", "1K"],
              ["21", "22", "⋯", "2K"],
              ["⋮", "⋮", "⋱", "⋮"],
              ["K1", "K2", "⋯", "KK"],
            ].map((row, r) =>
              row.map((cell, c) => {
                const plain = cell.length === 1;
                return (
                  <text key={`${r}-${c}`} x={318 + c * 96} y={88 + r * 39}
                        fontStyle={plain ? "normal" : "italic"}>
                    {plain ? cell : <>σ<tspan fontSize="15" dy="6">{cell}</tspan></>}
                  </text>
                );
              })
            )}
          </g>
        </g>
        {/* Shifted to sit under the middle of the layer: the equation is
            narrower than the matrix it alternates with. */}
        <g className="apt-b" fill={v} stroke="none" transform="translate(99,0)">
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
      </svg>
    </Watermark>
  );
}

/**
 * The span, and the regimes inside it.
 *
 * How long the history is and what it has been through, as one bar. The bands
 * are the conventional episode dates - editorial context, not something the
 * model detected, and nothing in the pipeline reads them. The names cycle so a
 * reader notices they are dates on a line rather than decoration.
 */
function HeroSpan({ panel }: { panel: PanelSummary }) {
  const [lit, setLit] = useState(0);
  const calm = useReducedMotion();
  const years = spanYears(panel);

  useEffect(() => {
    if (calm || !panel.first) return;
    const t = setInterval(() => setLit((i) => (i + 1) % EPISODES.length), 2600);
    return () => clearInterval(t);
  }, [calm, panel.first]);

  if (!panel.first || !panel.last || years === null) return null;

  const lo = new Date(panel.first).getTime();
  const hi = new Date(panel.last).getTime();
  const span = hi - lo || 1;
  const at = (iso: string) => ((new Date(iso).getTime() - lo) / span) * 100;

  return (
    <div>
      <div className="flex items-baseline justify-between gap-3">
        <div className="text-[12.5px] text-navy">
          <b className="font-semibold">{num(years, 1)} years</b> of daily history
        </div>
        <div className="font-mono text-[10px]" style={{ color: INK }}>{panel.first} → {panel.last}</div>
      </div>
      <div className="relative mt-2 h-[9px] overflow-hidden rounded-[2px]" style={{ background: "#CFCCC5" }}>
        <div className="sweep h-full w-full" style={{ animationDelay: "360ms" }}>
          {EPISODES.map((ep, i) => {
            const x0 = Math.max(at(ep.start), 0);
            const x1 = Math.min(at(ep.end), 100);
            if (x1 <= x0) return null;
            return (
              <div key={ep.label} className="absolute inset-y-0 transition-opacity duration-500"
                   style={{ left: `${x0}%`, width: `${Math.max(x1 - x0, 0.5)}%`, background: "#8C3A2E",
                            opacity: !calm && i === lit ? 0.9 : 0.38 }}
                   title={`${ep.label} · ${ep.start} → ${ep.end}`} />
            );
          })}
        </div>
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[10px]">
        <span style={{ color: INK }}>Through</span>
        {EPISODES.map((ep, i) => (
          <span key={ep.label} className="transition-colors duration-500"
                style={{ color: !calm && i === lit ? "#2F4D73" : "#7B8194",
                         fontWeight: !calm && i === lit ? 600 : 400 }}>
            {ep.label}
          </span>
        ))}
      </div>
    </div>
  );
}

// --- the nine blocks --------------------------------------------------------

/**
 * The blocks, in the order the hierarchy residualises them, each in the colour
 * that keys it on every chart. Width follows the number of factors, so the
 * strip is also a picture of where the model spends its dimensions.
 */
function BlockStrip({ blocks }: { blocks: Block[] }) {
  const shown = blocks.filter((b) => (b.n_factors ?? 0) > 0);
  if (!shown.length) return null;
  return (
    <section className="enter rounded border border-line bg-panel px-4 py-3.5" style={{ animationDelay: "140ms" }}>
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="label">The nine blocks, in the order they are residualised</h2>
        <Link href="/factors" className="text-[11px] text-navy2 transition hover:text-navy">
          Open the factors →</Link>
      </div>
      <div className="mt-2.5 flex h-2 overflow-hidden rounded-sm">
        {shown.map((b) => (
          <div key={b.block_id} style={{ flex: b.n_factors, background: blockStyle(b.block_id).colour }}
               title={`${b.name}: ${b.n_factors} factors`} />
        ))}
      </div>
      <div className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1.5 sm:grid-cols-3 xl:grid-cols-9">
        {shown.map((b) => (
          <div key={b.block_id} className="min-w-0" title={b.description ?? undefined}>
            <div className="flex items-center gap-1.5">
              <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: blockStyle(b.block_id).colour }} />
              <span className="truncate text-[11.5px] font-medium text-navy">{b.name}</span>
            </div>
            <div className="pl-3.5 font-mono text-[10px] text-muted">
              {b.n_factors} factor{b.n_factors === 1 ? "" : "s"}</div>
          </div>
        ))}
      </div>
    </section>
  );
}

// --- how a number gets here ---------------------------------------------------

const PIPELINE = [
  { step: "Ingest",
    body: "Prices and quoted levels from Yahoo, FRED and the central-bank feeds, each series resuming from its own watermark." },
  { step: "Make stationary",
    body: "Prices to log total returns, yields to duration-scaled bond returns, levels differenced or standardised." },
  { step: "Build factors",
    body: "Forty stored construction rules evaluated over named instruments, so the formula cannot drift from the series." },
  { step: "Orthogonalise",
    body: "Each factor residualised on the ones above it, over a trailing window that ends the day before." },
  { step: "Covariance",
    body: "Shrunk toward a structured target, reported with its condition number and shrinkage intensity." },
  { step: "Loadings and risk",
    body: "Betas for one security, a predicted volatility from them, then a check against the realised one." },
] as const;

// --- where to look --------------------------------------------------------------

const PAGES: readonly WayInPage[] = [
  { href: "/factors", label: "Factor Explorer", glyph: "line",
    when: "What a factor is, how it is built, and whether its series behaves." },
  { href: "/raw", label: "Raw Explorer", glyph: "bars",
    when: "The input series before the model touched it." },
  { href: "/matrix", label: "Covariance & PCA", glyph: "grid",
    when: "Correlation structure, block risk budget, conditioning." },
  { href: "/loadings", label: "Loadings Lab", glyph: "beta",
    when: "One security's betas, chosen by the model agent, and whether they hold still." },
  { href: "/risk", label: "Risk Lens", glyph: "bell",
    when: "The forecast tested: bias, Mincer-Zarnowitz, VaR coverage." },
  { href: "/risk#portfolio", label: "Portfolio risk", glyph: "risk",
    when: "A portfolio of stocks and funds: its forecast, backtest and risk by block." },
];

// --- shared -------------------------------------------------------------------

interface PanelSummary {
  first: string | null;
  last: string | null;
  maxObs: number | null;
  verdicts: Record<string, number>;
}

function summarise(factors: FactorMeta[]): PanelSummary {
  const dated = factors.filter((f) => f.first_date && f.last_date);
  const verdicts: Record<string, number> = {};
  for (const f of factors) {
    const v = f.verdict ?? "none";
    verdicts[v] = (verdicts[v] ?? 0) + 1;
  }
  return {
    first: dated.length
      ? dated.reduce((a, f) => (f.first_date! < a ? f.first_date! : a), dated[0].first_date!)
      : null,
    last: dated.length
      ? dated.reduce((a, f) => (f.last_date! > a ? f.last_date! : a), dated[0].last_date!)
      : null,
    maxObs: factors.length ? Math.max(...factors.map((f) => f.n_obs ?? 0)) || null : null,
    verdicts,
  };
}

function spanYears(panel: PanelSummary): number | null {
  if (!panel.first || !panel.last) return null;
  return (new Date(panel.last).getTime() - new Date(panel.first).getTime()) / (365.25 * 24 * 3600 * 1000);
}
