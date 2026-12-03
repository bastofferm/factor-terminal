"use client";

/**
 * Overview: the terminal's front page.
 *
 * Laid out like an institutional portal's home screen: the figures a reader
 * checks first in one strip, then each section as a panel with its own key
 * figures and its pages, then when each stored run was made and whether it is
 * due again.
 *
 * Nothing shown is computed here. Figures come from /api/health,
 * /api/meta/factors and /api/meta/overview, which cuts the stored runs down to
 * the fields quoted.
 */

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { fz, regimeShort } from "@/components/returns/RelativeValue";
import {
  Board, Kpi, KpiGrid, NAVY, PageHeader, WARN, ageDays, dateLabel, dateTimeLabel, signedPct,
} from "@/components/landing/Landing";
import { FactorMeta, Overview, api, num, pct } from "@/lib/api";
import { usePublishSnapshot } from "@/lib/chat-context";

interface Health {
  status: string;
  as_of: string;
  active_factors: number;
}

// A run older than this is flagged: the data should refresh daily, the
// relative-value scores follow it, and the ten-year forecast's own caveat asks
// for a re-run after a month.
const DUE_DAYS = { data: 3, forecast: 31, relative: 7 };

export default function TerminalOverview() {
  const [health, setHealth] = useState<Health | null>(null);
  const [ov, setOv] = useState<Overview | null>(null);
  const [factors, setFactors] = useState<FactorMeta[]>([]);
  const [reached, setReached] = useState<boolean | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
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
    page_is: "the terminal overview: key figures, the four sections and the latest runs",
    as_of: ov.as_of,
    data: ov.data,
    factor_risk: { active_factors: health?.active_factors ?? null, history_from: span.first,
                   history_to: span.last, model_agent: ov.agent },
    return_forecasts: f ? { run: f.run_id, as_of: f.as_of, cash: f.cash, classes: f.classes.length,
                            us_equity_10y: us?.expected ?? null } : null,
    relative_value: rv ? { run: rv.run_id, regime: rv.regime?.label ?? null, summary_at: rv.summary_at,
                           strongest_view: strongest ? { label: strongest.label, score: strongest.score,
                                                         stance: strongest.stance } : null } : null,
    portfolio_optimization: "planned; nothing computed yet",
  } : null);

  return (
    <div className="space-y-4">
      <PageHeader title="Overview" live={reached}
                  subtitle="Multi-asset factor risk, ten-year return forecasts, relative value and macro." />

      {error && (
        <p className="rounded border border-fail/30 bg-fail/5 p-3 text-[12px] text-fail">
          Could not reach the API: {error}.
        </p>
      )}

      <KpiGrid cols="grid-cols-2 sm:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Data as of" value={dateLabel(ov?.as_of ?? health?.as_of)} size="text"
             sub={ov ? `${ov.data.live_inputs} live inputs, ${ov.data.behind || "none"} behind` : undefined} />
        <Kpi label="Active factors" value={health ? String(health.active_factors) : "—"}
             sub={span.years ? `9 blocks · ${num(span.years, 1)} years of daily history` : undefined} />
        <Kpi label="Cash, 10y expected" value={f ? pct(f.cash, 2) : "—"}
             sub={f?.inflation ? `breakeven inflation ${pct(f.inflation.value, 2)}` : undefined} />
        <Kpi label="US equities, 10y expected" value={us ? signedPct(us.expected) : "—"} negative={!!us && us.expected < 0}
             sub={us ? `a year in USD · 5-95% ${pct(us.p5, 1)} to ${pct(us.p95, 1)}` : undefined} />
        <Kpi label="Growth / inflation momentum" value={rv ? regimeShort(rv.regime) : "—"} size="text"
             sub={rv ? `z ${fz(rv.growth_z)} / ${fz(rv.inflation_z)}` : undefined} />
        <Kpi label="Strongest relative-value view" value={strongest ? fz(strongest.score) : "—"}
             negative={!!strongest && (strongest.score ?? 0) < 0}
             sub={strongest ? `${strongest.label} · ${strongest.stance}` : undefined} />
      </KpiGrid>

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <Section title="Data" href="/health"
                 kpis={[
                   ["Live inputs", ov ? String(ov.data.live_inputs) : "—", "priced instruments"],
                   ["Behind", ov ? String(ov.data.behind) : "—", "more than 3 days", (ov?.data.behind ?? 0) > 0],
                   ["Level series", ov ? String(ov.data.level_series) : "—",
                    ov ? `${ov.data.macro_series} macro` : undefined],
                 ]}
                 pages={[["/health", "Data Health"], ["/ops", "Operations"]]} />
        <Section title="Factor Risk" href="/factor-risk" link="Overview"
                 kpis={[
                   ["Factors", health ? String(health.active_factors) : "—", "9 blocks"],
                   ["History", span.years ? `${num(span.years, 1)}y` : "—",
                    span.first ? `since ${span.first.slice(0, 4)}` : undefined],
                   ["Agent passed", ov?.agent ? `${ov.agent.passed}/${ov.agent.runs}` : "—",
                    ov?.agent ? `${ov.agent.securities} securities` : undefined],
                 ]}
                 pages={[["/factors", "Factor Explorer"], ["/raw", "Raw Explorer"],
                         ["/matrix", "Covariance & PCA"], ["/loadings", "Loadings Lab"], ["/risk", "Risk Lens"]]} />
        <Section title="Return Forecasts" href="/forecasts" link="Overview"
                 kpis={[
                   ["Asset classes", f ? String(f.classes.length) : "—", topClass(f)],
                   ["Cash, 10y", f ? pct(f.cash, 2) : "—", f?.inflation ? `inflation ${pct(f.inflation.value, 2)}` : undefined],
                   ["RV views", rv ? String(rv.views.length) : "—",
                    rv ? `${rv.views.filter((v) => v.act).length} to act on` : undefined],
                 ]}
                 pages={[["/returns", "Ten-Year Forecasts"], ["/returns/relative", "Relative Value & Timing"],
                         ["/returns/macro", "Macro"]]} />
        <Section title="Portfolio Optimization" href="/portfolio" planned
                 note="Not built yet. It will combine the factor covariance, specific risk and betas with the
                       ten-year return vectors and their bands, and be judged out of sample."
                 pages={[["/portfolio", "Roadmap"]]} />
      </div>

      <Runs ov={ov} />
    </div>
  );
}

// --- the parts --------------------------------------------------------------------

function Section({
  title, href, link, kpis, pages, planned = false, note,
}: {
  title: string;
  href: string;
  /** The header's link, to the section's own overview; none where it has none. */
  link?: string;
  kpis?: [string, string, string | undefined, boolean?][];
  pages: [string, string][];
  planned?: boolean;
  note?: string;
}) {
  return (
    <Board title={title} href={href} link={planned ? undefined : link}
           right={planned ? <span className="text-[10px] font-semibold uppercase tracking-[0.08em]">Planned</span>
             : undefined}>
      {kpis && (
        <div className="grid grid-cols-3 gap-px border-b border-line bg-lineSoft">
          {kpis.map(([label, value, sub, warn]) => (
            <div key={label} className="min-w-0 bg-panel px-3 py-2.5">
              <div className="truncate text-[10px] font-semibold uppercase tracking-[0.08em] text-muted">{label}</div>
              <div className="mt-1 truncate text-[24px] font-semibold leading-none tabular-nums"
                   style={{ color: warn ? WARN : NAVY }}>{value}</div>
              {sub && <div className="mt-1 line-clamp-2 text-[10.5px] leading-snug text-muted" title={sub}>{sub}</div>}
            </div>
          ))}
        </div>
      )}
      {note && <p className="border-b border-line px-3.5 py-3 text-[12px] leading-snug text-muted">{note}</p>}

      <ul className="flex-1 divide-y divide-lineSoft">
        {pages.map(([to, label]) => (
          <li key={to}>
            <Link href={to}
                  className="flex items-center justify-between px-3.5 py-1.5 text-[12px] text-navy transition
                             hover:bg-white">
              {label}<span className="text-navy3">›</span>
            </Link>
          </li>
        ))}
      </ul>
    </Board>
  );
}

/**
 * When each stored result was made, how old it is, and what it holds. A run
 * past its due age is flagged in amber, with the page that renews it.
 */
function Runs({ ov }: { ov: Overview | null }) {
  const d = ov?.data.last_run ?? null;
  const f = ov?.forecast ?? null;
  const rv = ov?.relative_value ?? null;
  const ag = ov?.agent ?? null;
  const rows: { process: string; run: string; at: string | null; due: number | null; result: string;
                href: string; page: string }[] = [
    { process: "Data refresh", run: d ? d.job.replace(/_/g, " ") : "—", at: d?.finished_at ?? d?.started_at ?? null,
      due: DUE_DAYS.data, result: d?.status ?? "—", href: "/ops", page: "Operations" },
    { process: "Ten-year forecast", run: f?.run_id ?? "—", at: f?.created_at ?? null, due: DUE_DAYS.forecast,
      result: f ? `${f.classes.length} classes, cash ${pct(f.cash, 2)}` : "no run yet",
      href: "/returns", page: "Ten-Year Forecasts" },
    { process: "Relative value", run: rv?.run_id ?? "—", at: rv?.created_at ?? null, due: DUE_DAYS.relative,
      result: rv ? `${rv.views.length} views, ${rv.views.filter((v) => v.act).length} to act on · `
        + (rv.summary_at ? `summary ${dateLabel(rv.summary_at)}` : "no summary") : "no run yet",
      href: "/returns/relative", page: "Relative Value" },
    { process: "Model agent", run: ag ? `${ag.runs} runs` : "—", at: ag?.last ?? null, due: null,
      result: ag ? `${ag.passed} of ${ag.runs} passed, ${ag.securities} securities` : "—",
      href: "/loadings", page: "Loadings Lab" },
  ];
  return (
    <Board title="Latest runs">
      <div className="overflow-x-auto">
        <table className="w-full border-collapse">
          <thead>
            <tr className="border-b border-line">
              <th className="th">Process</th>
              <th className="th">Run</th>
              <th className="th">Completed</th>
              <th className="th text-right">Age</th>
              <th className="th">Result</th>
              <th className="th" />
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const days = ageDays(r.at);
              const late = r.due !== null && days !== null && days > r.due;
              return (
                <tr key={r.process} className="border-t border-lineSoft">
                  <td className="cell whitespace-nowrap font-sans text-[12px] font-medium text-navy">{r.process}</td>
                  <td className="cell whitespace-nowrap text-muted">{r.run}</td>
                  <td className="cell whitespace-nowrap">{dateTimeLabel(r.at)}</td>
                  <td className={"cell whitespace-nowrap text-right " + (late ? "font-semibold text-warn" : "")}>
                    {days === null ? "—" : `${days} d`}{late && " · due"}</td>
                  <td className="cell whitespace-nowrap font-sans text-[11.5px]">{r.result}</td>
                  <td className="cell whitespace-nowrap text-right font-sans text-[11.5px]">
                    <Link href={r.href} className="text-navy2 hover:text-navy hover:underline">{r.page} ›</Link>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Board>
  );
}

// --- shared -------------------------------------------------------------------------

function topClass(f: Overview["forecast"]): string | undefined {
  if (!f?.classes.length) return undefined;
  const t = [...f.classes].sort((a, b) => b.expected - a.expected)[0];
  return `highest: ${t.etf ?? t.label} ${pct(t.expected, 1)}`;
}

interface Span { first: string | null; last: string | null; years: number | null }

function historySpan(factors: FactorMeta[]): Span {
  const dated = factors.filter((f) => f.first_date && f.last_date);
  if (!dated.length) return { first: null, last: null, years: null };
  const first = dated.reduce((a, f) => (f.first_date! < a ? f.first_date! : a), dated[0].first_date!);
  const last = dated.reduce((a, f) => (f.last_date! > a ? f.last_date! : a), dated[0].last_date!);
  return { first, last,
           years: (new Date(last).getTime() - new Date(first).getTime()) / (365.25 * 24 * 3600 * 1000) };
}
