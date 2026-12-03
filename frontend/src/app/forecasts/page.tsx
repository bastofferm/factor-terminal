"use client";

/**
 * Return Forecasts: the section's overview. Key figures, every class's ten-year
 * expectation with its band, the relative-value views, the macro by region, and
 * the section's pages. Nothing is computed here: GET /api/meta/overview cuts
 * the latest forecast and relative-value runs down to the fields shown.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Board, Kpi, KpiGrid, NAVY, NEG, PageHeader, PageList, dateLabel, signedPct,
} from "@/components/landing/Landing";
import { fz, regimeShort } from "@/components/returns/RelativeValue";
import { fmtLevel, monthLabel } from "@/components/returns/Macro";
import { Overview, api, pct } from "@/lib/api";
import { usePublishSnapshot } from "@/lib/chat-context";

type Row = NonNullable<NonNullable<Overview["relative_value"]>["macro_all"]>[number];

// The macro by region: one column per measure, the variable each region uses.
const MACRO_COLS: readonly [string, Record<string, string>][] = [
  ["Inflation, y/y", { us: "cpi_yoy", eu: "eu_hicp_yoy", jp: "jp_cpi_yoy" }],
  ["Activity, y/y", { us: "indpro_yoy", eu: "eu_gdp_yoy", jp: "jp_ip_yoy", em: "em_gdp_yoy" }],
  ["Unemployment", { us: "unrate", eu: "eu_unrate", jp: "jp_unrate" }],
  ["Policy rate", { us: "fed_funds", eu: "eu_dfr", jp: "jp_call" }],
  ["10y yield", { us: "ust_10y", eu: "eu_10y", jp: "jp_10y", em: "em_bond_yield" }],
  ["Equities, 12M", { us: "spx_12m", eu: "eu_eq_12m", jp: "jp_eq_12m", em: "em_eq_12m" }],
  ["CAPE", { us: "cape", eu: "eu_cape", jp: "jp_cape", em: "em_cape" }],
];
const REGIONS = [["us", "United States"], ["eu", "Euro area"], ["jp", "Japan"], ["em", "Emerging markets"]] as const;

export default function ForecastsOverview() {
  const [ov, setOv] = useState<Overview | null>(null);
  const [reached, setReached] = useState<boolean | null>(null);

  useEffect(() => {
    api.overview().then((o) => { setOv(o); setReached(true); }).catch(() => setReached(false));
  }, []);

  const f = ov?.forecast ?? null;
  const rv = ov?.relative_value ?? null;
  const us = f?.classes.find((c) => c.key === "us_equity");
  const rows = f ? [...f.classes].sort((a, b) => b.expected - a.expected) : [];
  const strongest = rv?.views.filter((v) => v.score !== null)
    .sort((a, b) => Math.abs(b.score!) - Math.abs(a.score!))[0];
  const byId: Record<string, Row> = Object.fromEntries((rv?.macro_all ?? []).map((m) => [m.id, m]));
  const lo = rows.length ? Math.min(...rows.map((r) => r.p5 ?? r.expected)) : 0;
  const hi = rows.length ? Math.max(...rows.map((r) => r.p95 ?? r.expected)) : 1;
  const x = (v: number) => ((v - lo) / (hi - lo || 1)) * 100;

  usePublishSnapshot(ov ? {
    page_is: "the Return Forecasts overview",
    forecast_run: f ? { run_id: f.run_id, as_of: f.as_of, cash: f.cash,
                        classes: rows.map((c) => ({ label: c.label, expected: c.expected, p5: c.p5, p95: c.p95 })) } : null,
    relative_value: rv ? { run_id: rv.run_id, regime: rv.regime?.label ?? null,
                           views: rv.views.map((v) => ({ label: v.label, score: v.score, stance: v.stance })) } : null,
  } : null);

  return (
    <div className="space-y-4">
      <PageHeader title="Return Forecasts" live={reached}
                  right={<>forecast {f ? dateLabel(f.as_of) : "—"} · scores {rv ? dateLabel(rv.created_at) : "—"}</>}
                  subtitle="Ten-year building-block expectations with bands, relative value and timing, and the macro by region." />

      <KpiGrid cols="grid-cols-2 sm:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Cash, 10y expected" value={f ? pct(f.cash, 2) : "—"} sub="10y yield less its term premium" />
        <Kpi label="Expected inflation" value={f?.inflation ? pct(f.inflation.value, 2) : "—"}
             sub={f?.inflation ? `10y breakeven, ${f.inflation.as_of}` : undefined} />
        <Kpi label="US equities, 10y" value={us ? signedPct(us.expected) : "—"} negative={!!us && us.expected < 0}
             sub={us ? `5-95% ${pct(us.p5, 1)} to ${pct(us.p95, 1)}` : undefined} />
        <Kpi label="Highest class, 10y" value={rows[0] ? signedPct(rows[0].expected) : "—"}
             sub={rows[0] ? `${rows[0].label}${rows[0].etf ? ` (${rows[0].etf})` : ""}` : undefined} />
        <Kpi label="Growth / inflation" value={rv ? regimeShort(rv.regime) : "—"} size="text"
             sub={rv ? `z ${fz(rv.growth_z)} / ${fz(rv.inflation_z)}` : undefined} />
        <Kpi label="Strongest view" value={strongest ? fz(strongest.score) : "—"}
             negative={!!strongest && (strongest.score ?? 0) < 0}
             sub={strongest ? `${strongest.label} · ${strongest.stance}` : undefined} />
      </KpiGrid>

      <div className="grid grid-cols-[minmax(0,1fr)] gap-3 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Board title="Ten-year expected return, a year, USD" href="/returns" link="Ten-Year Forecasts"
               right={f ? <span className="font-mono">run {f.run_id}</span> : undefined}>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead><tr className="border-b border-line">
                <th className="th">Class</th><th className="th">Fund</th><th className="th text-right">Expected</th>
                <th className="th text-right">5%</th><th className="th text-right">95%</th>
                <th className="th text-right">Vol</th><th className="th w-[28%]">Band</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.key} className="border-t border-lineSoft">
                    <td className="cell whitespace-nowrap font-sans text-[12px] text-navy">{r.label}</td>
                    <td className="cell text-muted">{r.etf ?? "—"}</td>
                    <td className="cell text-right text-[12px] font-semibold"
                        style={{ color: f && r.expected < f.cash ? NEG : NAVY }}>{signedPct(r.expected)}</td>
                    <td className="cell text-right text-muted">{pct(r.p5, 1)}</td>
                    <td className="cell text-right text-muted">{pct(r.p95, 1)}</td>
                    <td className="cell text-right text-muted">{pct(r.vol, 1)}</td>
                    <td className="cell"><div className="relative h-2.5">
                      <div className="absolute inset-y-[3px] bg-navy/20"
                           style={{ left: `${x(r.p5 ?? r.expected)}%`, width: `${x(r.p95 ?? r.expected) - x(r.p5 ?? r.expected)}%` }} />
                      {f && <div className="absolute inset-y-0 w-px bg-muted" style={{ left: `${x(f.cash)}%` }} />}
                      <div className="absolute top-0 h-2.5 w-[3px] -translate-x-1/2 bg-navy" style={{ left: `${x(r.expected)}%` }} />
                    </div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {f && <p className="border-t border-lineSoft px-3.5 py-1.5 text-[10.5px] text-muted">
            Red: below cash ({pct(f.cash, 2)}, the grey line in each band). Forecast run of {dateLabel(f.as_of)}.</p>}
        </Board>

        <Board title="Relative value views" href="/returns/relative" link="Relative Value & Timing">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse">
              <thead><tr className="border-b border-line">
                <th className="th">View</th><th className="th text-right">Value</th><th className="th text-right">Carry</th>
                <th className="th text-right">Score</th><th className="th">Stance</th></tr></thead>
              <tbody>
                {(rv?.views ?? []).map((v) => (
                  <tr key={v.id} className="border-t border-lineSoft">
                    <td className="cell font-sans text-[11.5px] text-navy">{v.label}</td>
                    <td className="cell text-right">{fz(v.value_z)}</td>
                    <td className="cell text-right">{fz(v.carry_z)}</td>
                    <td className="cell text-right text-[12px] font-semibold"
                        style={{ color: (v.score ?? 0) < 0 ? NEG : NAVY }}>{fz(v.score)}</td>
                    <td className="cell whitespace-nowrap font-sans text-[11px] text-muted">{v.stance}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Board>
      </div>

      <Board title="Macro by region" href="/returns/macro" link="Macro">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse">
            <thead><tr className="border-b border-line"><th className="th">Region</th>
              {MACRO_COLS.map(([h]) => <th key={h} className="th text-right">{h}</th>)}</tr></thead>
            <tbody>
              {REGIONS.map(([r, label]) => (
                <tr key={r} className="border-t border-lineSoft">
                  <td className="cell whitespace-nowrap font-sans text-[12px] font-medium">
                    <Link href={`/returns/macro${r === "us" ? "" : `#${r}`}`} className="text-navy hover:underline">{label}</Link></td>
                  {MACRO_COLS.map(([h, ids]) => {
                    const m = ids[r] ? byId[ids[r]] : undefined;
                    return (
                      <td key={h} className="cell text-right" title={m ? `${m.label}, ${monthLabel(m.now?.as_of)}` : undefined}>
                        {m?.now ? <><span className="text-[13px] font-semibold text-navy">{fmtLevel(m.now.value, m as any)}</span>
                          <div className="text-[9.5px] text-muted">{monthLabel(m.now.as_of)}</div></> : <span className="text-muted">—</span>}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Board>

      <Board title="Pages"><PageList pages={PAGES} /></Board>
    </div>
  );
}

const PAGES = [
  { href: "/returns", label: "Ten-Year Forecasts", when: "Each class's building blocks, its band, and the historical average beside it." },
  { href: "/returns#implied", label: "Implied vectors", when: "What market and reference portfolios imply, and the blend." },
  { href: "/returns#perspectives", label: "Perspectives", when: "Portfolios scored under every return vector." },
  { href: "/returns#track-record", label: "Track record", when: "The building blocks against the decades that followed." },
  { href: "/returns/relative", label: "Relative Value & Timing", when: "Nine pairs on value, carry, trend and macro; stance, tilt, summary." },
  { href: "/returns/macro", label: "Macro", when: "Macro since 2000 by region, against each view's value and carry." },
] as const;
