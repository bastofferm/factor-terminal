"use client";

/**
 * Factor Risk: the section's overview, between the section tab and its working
 * screens. Key figures, the nine blocks, how a number is made, and which page
 * answers which question. Nothing here is computed: counts and spans over what
 * /api/meta/* returns.
 */

import { useEffect, useMemo, useState } from "react";
import { Board, Kpi, KpiGrid, MethodList, PageHeader, PageList, dateLabel } from "@/components/landing/Landing";
import { Block, FactorMeta, Instrument, api, num } from "@/lib/api";
import { blockStyle } from "@/lib/blocks";
import { usePublishSnapshot } from "@/lib/chat-context";

interface Health { status: string; as_of: string; active_factors: number }

export default function FactorRiskOverview() {
  const [health, setHealth] = useState<Health | null>(null);
  const [reached, setReached] = useState<boolean | null>(null);
  const [blocks, setBlocks] = useState<Block[]>([]);
  const [factors, setFactors] = useState<FactorMeta[]>([]);
  const [inputs, setInputs] = useState<Instrument[]>([]);

  useEffect(() => {
    Promise.all([
      api.health().catch(() => null),
      api.blocks().catch(() => []),
      api.factors().catch(() => []),
      api.instruments("factor_input").catch(() => []),
    ]).then(([h, b, f, i]) => {
      setHealth(h as Health | null);
      setReached(!!h);
      setBlocks(b as Block[]);
      setFactors(f as FactorMeta[]);
      setInputs(i as Instrument[]);
    });
  }, []);

  const p = useMemo(() => summarise(factors), [factors]);
  const shown = blocks.filter((b) => (b.n_factors ?? 0) > 0);
  const total = shown.reduce((a, b) => a + b.n_factors, 0) || 1;

  usePublishSnapshot(factors.length ? {
    page_is: "the Factor Risk overview",
    as_of: health?.as_of ?? null, active_factors: health?.active_factors ?? factors.length,
    blocks: blocks.map((b) => ({ id: b.block_id, name: b.name, n_factors: b.n_factors })),
    panel_first_date: p.first, panel_last_date: p.last, longest_factor_observations: p.maxObs,
    factor_inputs_tracked: inputs.length, verdicts: p.verdicts,
  } : null);

  return (
    <div className="space-y-4">
      <PageHeader title="Factor Risk" live={reached}
                  subtitle="Daily return-based factors in nine blocks, residualised down a hierarchy, one shrunk covariance, backtested." />

      <KpiGrid cols="grid-cols-2 sm:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Active factors" value={health ? String(health.active_factors) : "—"} sub={`${shown.length} blocks`} />
        <Kpi label="Years of history" value={p.years ? num(p.years, 1) : "—"}
             sub={p.first && p.last ? `${p.first} to ${p.last}` : undefined} />
        <Kpi label="Days, longest factor" value={p.maxObs ? p.maxObs.toLocaleString("en-US") : "—"}
             sub="trading days, orthogonalised panel" />
        <Kpi label="Inputs tracked" value={inputs.length ? String(inputs.length) : "—"} sub="priced instruments" />
        <Kpi label="Stationarity pass" value={factors.length ? String(p.verdicts.pass ?? 0) : "—"}
             sub={factors.length ? `warn ${p.verdicts.warn ?? 0} · fail ${p.verdicts.fail ?? 0}` : undefined} />
        <Kpi label="Data as of" value={dateLabel(health?.as_of)} size="text" />
      </KpiGrid>

      <Board title="Blocks, in the order they are residualised" href="/factors" link="Factor Explorer">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse">
            <thead><tr className="border-b border-line">
              <th className="th">Block</th><th className="th text-right">Factors</th>
              <th className="th w-[30%]">Share</th><th className="th">Description</th></tr></thead>
            <tbody>
              {shown.map((b) => (
                <tr key={b.block_id} className="border-t border-lineSoft">
                  <td className="cell whitespace-nowrap font-sans text-[12px] font-medium text-navy">
                    <span className="mr-2 inline-block h-2.5 w-2.5 align-middle"
                          style={{ background: blockStyle(b.block_id).colour }} />{b.name}</td>
                  <td className="cell text-right text-[12px]">{b.n_factors}</td>
                  <td className="cell"><div className="h-2 bg-lineSoft">
                    <div className="h-full" style={{ width: `${(b.n_factors / total) * 100}%`,
                                                     background: blockStyle(b.block_id).colour }} /></div></td>
                  <td className="cell font-sans text-[11.5px] text-muted">{b.description}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Board>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-3 xl:grid-cols-2">
        <Board title="How a number is made" href="/ops" link="Operations"><MethodList steps={METHOD} /></Board>
        <Board title="Pages"><PageList pages={PAGES} /></Board>
      </div>
    </div>
  );
}

const METHOD = [
  { step: "Ingest", body: "Prices and quoted levels from Yahoo, FRED and the central-bank feeds, each from its own watermark." },
  { step: "Make stationary", body: "Prices to log total returns, yields to duration-scaled bond returns, levels differenced." },
  { step: "Build factors", body: "Stored construction rules over named instruments, so a formula cannot drift from its series." },
  { step: "Orthogonalise", body: "Each factor residualised on the blocks above it, over a trailing window ending the day before." },
  { step: "Covariance", body: "Shrunk toward a structured target; condition number and shrinkage intensity reported." },
  { step: "Loadings and risk", body: "Betas for a security, predicted volatility from them, checked against realised." },
] as const;

const PAGES = [
  { href: "/factors", label: "Factor Explorer", when: "What a factor is, how it is built, whether its series behaves." },
  { href: "/raw", label: "Raw Explorer", when: "The input series before the model touches them." },
  { href: "/matrix", label: "Covariance & PCA", when: "Correlation structure, block risk budget, conditioning." },
  { href: "/loadings", label: "Loadings Lab", when: "A security's betas, chosen by the model agent, and their stability." },
  { href: "/risk", label: "Risk Lens", when: "The forecast tested: bias, Mincer-Zarnowitz, VaR coverage." },
  { href: "/risk#portfolio", label: "Portfolio risk", when: "A portfolio's forecast, backtest and risk by block." },
] as const;

function summarise(factors: FactorMeta[]) {
  const dated = factors.filter((f) => f.first_date && f.last_date);
  const verdicts: Record<string, number> = {};
  for (const f of factors) verdicts[f.verdict ?? "none"] = (verdicts[f.verdict ?? "none"] ?? 0) + 1;
  const first = dated.length ? dated.reduce((a, f) => (f.first_date! < a ? f.first_date! : a), dated[0].first_date!) : null;
  const last = dated.length ? dated.reduce((a, f) => (f.last_date! > a ? f.last_date! : a), dated[0].last_date!) : null;
  return {
    first, last, verdicts,
    maxObs: factors.length ? Math.max(...factors.map((f) => f.n_obs ?? 0)) || null : null,
    years: first && last ? (new Date(last).getTime() - new Date(first).getTime()) / (365.25 * 86_400_000) : null,
  };
}
