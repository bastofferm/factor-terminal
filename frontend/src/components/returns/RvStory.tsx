"use client";

/**
 * The AI story of a relative-value run, opened from the screener's "AI story"
 * button: a macro-strategy note around the most pronounced signals.
 *
 * Two hands write it, and the page keeps them apart. The prose - title,
 * punchlines, environment, the views' stories and how to act, the portfolio
 * implications, the quant notes - is DeepSeek's, and every number in it was
 * found in the data it was shown (backend/app/ai/story.py). Everything set
 * beside the prose - the key figures, the net exposures, the pipeline's action
 * per view, the signal and indicator tables, the co-movements - is computed by
 * the pipeline's code from the run, so a reader can check each claim against it.
 *
 * Order follows the audience: the executive summary first, then the portfolio
 * implications (the point of the note), the views, the macro environment, and
 * the quantitative appendix last.
 */

import { ReactNode, useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import {
  MacroRegion, RvSignalKey, RvStory, RvStoryExposure, RvStoryIndicator, RvStoryLead, RvStoryVerb, pct,
} from "@/lib/api";
import { fz, ordinal, zTint } from "@/components/returns/RelativeValue";
import { fmtChange, fmtLevel, monthLabel } from "@/components/returns/Macro";
import { signedPct } from "@/components/returns/shared";

const REGIONS: readonly (readonly [MacroRegion, string])[] = [
  ["us", "United States"], ["eu", "Euro area"], ["jp", "Japan"], ["em", "Emerging markets"],
];
const THEME: Record<string, string> = {
  inflation: "Inflation", growth: "Growth", conditions: "Conditions", rates: "Rates", equity: "Equity",
};
const SIGNALS: readonly (readonly [RvSignalKey, string])[] = [
  ["value", "Value"], ["carry", "Carry"], ["trend", "Trend"], ["macro", "Macro"],
];
const NAVY = "47,77,115";
const COPPER = "194,112,61";

const VERB: Record<RvStoryVerb, { label: string; cls: string }> = {
  establish: { label: "Establish", cls: "border-navy bg-navy text-white" },
  add: { label: "Add", cls: "border-navy bg-navy text-white" },
  trim: { label: "Trim", cls: "border-[#A14E3A] bg-[#A14E3A] text-white" },
  hold: { label: "Hold", cls: "border-navy2 bg-white text-navy" },
  none: { label: "No position", cls: "border-line bg-white text-muted" },
};

function signedTone(x: number | null | undefined): string {
  if (x === null || x === undefined || !isFinite(x) || x === 0) return "";
  return x > 0 ? "text-navy" : "text-[#A14E3A]";
}

// ---------------------------------------------------------------------------
// the reader
// ---------------------------------------------------------------------------

export function StoryReader({
  open, onClose, story, loading, busy, error, unverified, configured, model, onRegenerate,
  viewLabels, caveats,
}: {
  open: boolean;
  onClose: () => void;
  story: RvStory | null;
  loading: boolean;
  busy: { elapsed: number } | null;
  error: string | null;
  unverified: string[];
  configured: boolean;
  model: string;
  onRegenerate: () => void;
  viewLabels: Record<string, string>;
  caveats: string[];
}) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open || typeof document === "undefined") return null;
  const c = story?.content;

  const copy = async () => {
    if (!story) return;
    const text = storyText(story, viewLabels);
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      // No clipboard permission (an embedded browser, plain http): the old way.
      const area = document.createElement("textarea");
      area.value = text;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      try { ok = document.execCommand("copy"); } catch { ok = false; }
      area.remove();
    }
    setCopied(ok);
    if (ok) setTimeout(() => setCopied(false), 1500);
  };

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/25 p-4 backdrop-blur-[1px] md:p-6"
         onClick={onClose} role="dialog" aria-modal="true" aria-label="AI story">
      <div className="enter flex max-h-[94vh] w-full max-w-[1040px] flex-col overflow-hidden rounded border
                      border-line bg-panel shadow-xl"
           onClick={(e) => e.stopPropagation()}>
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line bg-panel px-6 py-4">
          <div className="min-w-[280px] flex-1">
            <div className="label">AI story · relative value</div>
            <h1 className="mt-1 text-[21px] font-semibold leading-tight text-navy">
              {c?.title ?? (busy ? "Writing the story…" : "AI story")}
            </h1>
            {story && (
              <div className="mt-1 text-[11px] text-muted">
                Run {story.run_id} · data to {story.data_as_of ?? "—"} · DeepSeek {story.model},{" "}
                {story.created_at.slice(0, 16).replace("T", " ")} ·{" "}
                {story.attempts === 1 ? "first attempt" : `${story.attempts} attempts`}
              </div>
            )}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {story && <button className="btn-ghost" onClick={copy}>{copied ? "Copied" : "Copy text"}</button>}
            {configured && (
              <button className="btn-ghost" onClick={onRegenerate} disabled={!!busy || loading}>
                {busy ? `Writing… ${Math.round(busy.elapsed)}s` : story ? "Regenerate" : "Write story"}
              </button>
            )}
            <button className="btn-ghost" onClick={onClose}>Close</button>
          </div>
        </header>

        <div className="overflow-y-auto px-6 py-5">
          {!configured && !story && (
            <p className="text-[12px] text-muted">No DeepSeek key is configured on the server
              (DEEPSEEK_API_KEY), so no story can be written. The scores do not depend on it.</p>
          )}
          {error && (
            <div className="mb-4 rounded border border-fail/30 bg-fail/5 p-3 text-[12px] text-fail">
              {error}{unverified.length > 0 && <> Numbers not in the data: {unverified.join(", ")}.</>}
            </div>
          )}
          {(busy || (loading && !story)) && <Writing busy={busy} model={model} />}
          {story && !story.current && !busy && (
            <div className="mb-4 rounded border border-warn/40 bg-warn/5 p-2 text-[11.5px] text-warn">
              Written from an earlier extract of this run; the figures beside the prose are today&apos;s.
              Regenerate for a story that reads the same extract.
            </div>
          )}
          {story && c && (
            <div className={"space-y-8 " + (busy ? "opacity-50" : "")}>
              <Executive story={story} />
              <Portfolio story={story} viewLabels={viewLabels} />
              <Views story={story} />
              <Environment story={story} />
              <Quant story={story} viewLabels={viewLabels} />
              <Risks story={story} caveats={caveats} />
              <p className="border-t border-line pt-3 text-[10.5px] leading-snug text-muted">
                The prose is DeepSeek&apos;s; every number in it was checked against this run&apos;s data, and a
                story quoting a figure the data does not contain is refused. The stances, tilts and actions are
                the pipeline&apos;s, as are all tables and key figures. The scores are a structured reading of
                the data, not a tested strategy and not investment advice.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>,
    document.body,
  );
}

function Writing({ busy, model }: { busy: { elapsed: number } | null; model: string }) {
  return (
    <div className="mb-5 rounded border border-line bg-white p-4">
      <div className="flex items-center gap-3">
        <span className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-navy2" />
        <span className="text-[12.5px] text-navy">
          {busy ? `DeepSeek (${model}) is writing the story · ${Math.round(busy.elapsed)}s`
                : "Looking for a stored story…"}
        </span>
      </div>
      {busy && (
        <p className="mt-2 text-[11.5px] leading-snug text-muted">
          It reads the scorecard, what the tilts net to across funds and every regional macro indicator of
          this run, then writes the executive summary, the portfolio implications and the appendix. Usually
          under a minute; every number it writes is then checked against the data.
        </p>
      )}
    </div>
  );
}

function Section({ n, title, sub, children, accent = false }: {
  n: number; title: string; sub?: ReactNode; children: ReactNode; accent?: boolean;
}) {
  return (
    <section className={accent ? "rounded border border-navy/25 bg-white px-5 py-4" : ""}>
      <div className="mb-3 flex items-baseline gap-3 border-b border-line pb-1.5">
        <span className="font-mono text-[11px] text-navy3">{String(n).padStart(2, "0")}</span>
        <h2 className="text-[11px] font-semibold uppercase tracking-label text-navy">{title}</h2>
        {sub && <span className="text-[11px] text-muted">{sub}</span>}
      </div>
      {children}
    </section>
  );
}

function Para({ label, children }: { label: string; children: ReactNode }) {
  if (!children) return null;
  return (
    <div>
      <div className="label mb-1">{label}</div>
      <p className="text-[12.5px] leading-relaxed">{children}</p>
    </div>
  );
}

// ---------------------------------------------------------------------------
// 1 executive summary
// ---------------------------------------------------------------------------

function Executive({ story }: { story: RvStory }) {
  const { content: c, facts: f } = story;
  const e = f.exposures;
  const largest = e.funds.filter((x) => x.bucket !== "currency")[0];
  const equities = e.buckets.find((b) => b.bucket === "equities");
  return (
    <Section n={1} title="Executive summary">
      <div className="grid gap-6 lg:grid-cols-[1fr_280px]">
        <ol className="space-y-3">
          {c.punchlines.map((p, i) => (
            <li key={i} className="flex gap-3">
              <span className="mt-[1px] font-mono text-[15px] font-semibold text-navy2">{i + 1}</span>
              <span className="text-[14px] leading-snug text-[#2A2F3A]">{p}</span>
            </li>
          ))}
        </ol>
        <div className="grid grid-cols-2 gap-px self-start overflow-hidden rounded border border-line bg-line lg:grid-cols-1">
          {largest && (
            <KeyFigure label={`Net ${largest.label}`} value={signedPct(largest.weight, 2)}
                       tone={signedTone(largest.weight)}
                       sub={largest.from.length > 1 ? `from ${largest.from.length} views` : "largest net position"} />
          )}
          {equities && (
            <KeyFigure label="Net equities" value={signedPct(equities.weight, 2)} tone={signedTone(equities.weight)}
                       sub={`cash ${signedPct(e.cash, 2)} · gross ${pct(e.gross, 1)}`} />
          )}
          <KeyFigure label="With the ten-year anchor" value={pct(e.with_anchor, 0)}
                     sub="of gross active weight" />
          <KeyFigure label="Tracking error"
                     value={e.te_correlated !== null && e.te_independent !== null
                       ? `${pct(e.te_independent, 2)}–${pct(e.te_correlated, 2)}` : pct(e.te_independent, 2)}
                     sub={`independent to fully correlated · budget ${pct(e.te_budget, 1)}`} />
        </div>
      </div>
    </Section>
  );
}

function KeyFigure({ label, value, sub, tone = "" }: { label: string; value: string; sub?: string; tone?: string }) {
  return (
    <div className="bg-panel px-3 py-2.5">
      <div className="label">{label}</div>
      <div className={"mt-0.5 font-mono text-[22px] font-semibold tabular-nums leading-tight " + (tone || "text-navy")}>
        {value}
      </div>
      {sub && <div className="text-[10.5px] text-muted">{sub}</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// 2 portfolio implications
// ---------------------------------------------------------------------------

function Portfolio({ story, viewLabels }: { story: RvStory; viewLabels: Record<string, string> }) {
  const { content: c, facts: f } = story;
  const e = f.exposures;
  const max = Math.max(...e.funds.map((x) => Math.abs(x.weight)), 1e-9);
  return (
    <Section n={2} title="Portfolio implications" accent
             sub="valuations, views and the macro backdrop, netted across the scorecard">
      <p className="mb-4 text-[13.5px] font-medium leading-snug text-navy">{c.portfolio.thesis}</p>

      <div className="grid gap-5 lg:grid-cols-[1.15fr_1fr]">
        <div>
          <div className="label mb-1">What the tilts net to</div>
          <table className="w-full border-collapse text-[11.5px]">
            <thead>
              <tr className="border-b border-line text-left">
                <th className="py-1 pr-2 text-2xs font-semibold uppercase tracking-label text-muted">Fund</th>
                <th className="py-1 pr-2 text-right text-2xs font-semibold uppercase tracking-label text-muted">Net active</th>
                <th className="w-[30%] py-1 pr-2" />
                <th className="py-1 pr-2 text-right text-2xs font-semibold uppercase tracking-label text-muted"
                    title="Rank by ten-year expected excess return per unit of risk">10y rank</th>
                <th className="py-1 text-2xs font-semibold uppercase tracking-label text-muted">Leans</th>
              </tr>
            </thead>
            <tbody>
              {e.funds.map((x) => <ExposureRow key={x.fund} x={x} max={max} n={e.anchor_classes}
                                               viewLabels={viewLabels} />)}
            </tbody>
          </table>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px]">
            {e.buckets.map((b) => (
              <span key={b.bucket}><span className="text-muted">{b.bucket}</span>{" "}
                <span className={"font-mono " + signedTone(b.weight)}>{signedPct(b.weight, 2)}</span></span>
            ))}
            <span><span className="text-muted">cash</span>{" "}
              <span className={"font-mono " + signedTone(e.cash)}>{signedPct(e.cash, 2)}</span></span>
          </div>
          {e.shared_legs.map((s) => (
            <p key={s.fund} className="mt-2 rounded bg-canvas px-2 py-1.5 text-[11px] leading-snug text-muted">
              <span className="font-medium text-navy">{s.fund}</span> is the short leg of {s.views.length} views
              ({s.views.map((v) => viewLabels[v] ?? v).join(", ")}). The scorecard sizes each on its own; together
              they are one position, so the tracking error lies between {pct(e.te_independent, 2)} (views
              independent) and {pct(e.te_correlated, 2)} (perfectly correlated).
            </p>
          ))}
        </div>

        <div className="space-y-4">
          <Para label="Against the ten-year anchor">{c.portfolio.valuation}</Para>
          <Para label="Positioning and risk budget">{c.portfolio.positioning}</Para>
          <Para label="Macro fit">{c.portfolio.macro_fit}</Para>
        </div>
      </div>

      {c.portfolio.actions.length > 0 && (
        <div className="mt-5 rounded border-l-[3px] border-navy bg-canvas px-4 py-3">
          <div className="label mb-1.5">What to do</div>
          <ol className="space-y-1.5">
            {c.portfolio.actions.map((a, i) => (
              <li key={i} className="flex gap-2.5 text-[12.5px] leading-snug">
                <span className="font-mono text-navy2">{i + 1}.</span><span>{a}</span>
              </li>
            ))}
          </ol>
        </div>
      )}
    </Section>
  );
}

function ExposureRow({ x, max, n, viewLabels }: {
  x: RvStoryExposure; max: number; n: number; viewLabels: Record<string, string>;
}) {
  const hedge = x.bucket === "currency";
  const w = Math.min(Math.abs(x.weight) / max, 1) * 50;
  const from = x.from.map((c) => `${viewLabels[c.view] ?? c.view}: ${c.role} ${signedPct(c.weight, 2)}`).join("\n");
  return (
    <tr className={"border-b border-lineSoft " + (hedge ? "text-muted" : "")} title={from}>
      <td className="py-1 pr-2">
        <span className="font-mono text-[11px]">{x.fund}</span>{" "}
        <span className="text-[11px] text-muted">{x.label}</span>
        {x.from.length > 1 && <span className="ml-1 text-[10px] text-navy3">×{x.from.length}</span>}
      </td>
      <td className={"py-1 pr-2 text-right font-mono tabular-nums " + (hedge ? "" : signedTone(x.weight))}>
        {signedPct(x.weight, 2)}
      </td>
      <td className="py-1 pr-2">
        <div className="relative h-2.5 w-full">
          <div className="absolute left-1/2 top-0 h-full w-px bg-line" />
          <div className="absolute top-0 h-full rounded-sm"
               style={{ width: `${w}%`, left: x.weight >= 0 ? "50%" : `${50 - w}%`,
                        backgroundColor: `rgba(${x.weight >= 0 ? NAVY : COPPER},${hedge ? 0.25 : 0.7})` }} />
        </div>
      </td>
      <td className="py-1 pr-2 text-right font-mono text-[11px] tabular-nums text-muted">
        {x.anchor_rank ? `${x.anchor_rank}/${n}` : ""}
      </td>
      <td className="py-1 text-[11px]">
        {x.anchor === "with" && <span className="text-navy">with</span>}
        {x.anchor === "against" && <span className="text-[#A14E3A]">against</span>}
        {hedge && <span>hedge</span>}
      </td>
    </tr>
  );
}

// ---------------------------------------------------------------------------
// 3 the views
// ---------------------------------------------------------------------------

function Views({ story }: { story: RvStory }) {
  const { content: c, facts: f } = story;
  const by = Object.fromEntries(c.stories.map((s) => [s.id, s]));
  return (
    <Section n={3} title="The signals that matter" sub="the views with the most pronounced composite scores">
      <div className="grid gap-4 md:grid-cols-2">
        {f.lead.map((v) => <ViewCard key={v.id} v={v} s={by[v.id]} />)}
      </div>
    </Section>
  );
}

function legsOf(v: RvStoryLead): string {
  const long = v.hedge ? `${v.long} (hedged)` : v.long;
  return `${long} / ${v.short ?? "cash"}`;
}

function ViewCard({ v, s }: { v: RvStoryLead; s?: { story: string; action: string; watch: string } }) {
  const verb = VERB[v.action.verb] ?? VERB.none;
  return (
    <article className="flex flex-col rounded border border-line bg-white px-4 py-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-[13.5px] font-semibold leading-tight text-navy">{v.label}</div>
          <div className="mt-0.5 text-[11px] text-muted">{legsOf(v)} · {v.stance}</div>
        </div>
        <div className="text-right">
          <div className={"font-mono text-[22px] font-semibold leading-none tabular-nums " + signedTone(v.score)}>
            {fz(v.score)}</div>
          <div className="label mt-1">composite</div>
        </div>
      </div>

      <div className="mt-3 grid grid-cols-4 gap-1">
        {SIGNALS.map(([k, name]) => {
          const sig = v.signals[k];
          return (
            <div key={k} className="rounded px-1.5 py-1 text-center" style={sig?.z != null ? zTint(sig.z) : {}}>
              <div className="text-[9.5px] uppercase tracking-label text-muted">{name}</div>
              <div className="font-mono text-[12px] tabular-nums">
                {sig === null ? <span className="text-muted">n/a</span>
                  : sig.z === null ? <span className="text-[10.5px] text-warn" title={`data end ${sig.as_of}`}>stale</span>
                  : fz(sig.z)}
              </div>
              <div className="text-[9.5px] text-muted">{sig?.pct != null && sig.z !== null ? ordinal(sig.pct) : " "}</div>
            </div>
          );
        })}
      </div>

      {s && <p className="mt-3 text-[12px] leading-relaxed">{s.story}</p>}

      <div className="mt-3 rounded border-l-[3px] border-navy bg-canvas px-3 py-2">
        <div className="flex items-center gap-2">
          <span className="label">How to act</span>
          <span className={"rounded border px-1.5 py-[1px] text-[10px] font-semibold uppercase tracking-label " + verb.cls}>
            {verb.label}</span>
          {v.tilt !== null && v.action.verb !== "none" && (
            <span className="font-mono text-[11px] text-muted">target {signedPct(v.tilt, 2)} on {v.long}</span>
          )}
        </div>
        {s?.action && <p className="mt-1 text-[12px] leading-snug">{s.action}</p>}
        <p className="mt-1 text-[10.5px] leading-snug text-muted">Pipeline: {v.action.text}</p>
      </div>

      {s?.watch && (
        <p className="mt-2 text-[11.5px] leading-snug"><span className="label mr-1.5">Watch</span>{s.watch}</p>
      )}
      {v.anchor_excess !== null && (
        <p className="mt-auto pt-2 text-[10.5px] text-muted">
          Ten-year anchor: {signedPct(v.anchor_excess, 1)} excess a year for the pair, {fz(v.anchor_per_risk)} per
          unit of risk.</p>
      )}
    </article>
  );
}

// ---------------------------------------------------------------------------
// 4 the macro environment
// ---------------------------------------------------------------------------

function Environment({ story }: { story: RvStory }) {
  const { content: c, facts: f } = story;
  const reads = Object.fromEntries(c.environment.regions.map((r) => [r.region, r.read]));
  const notable = new Set(f.macro.notable);
  const r = f.regime;
  return (
    <Section n={4} title="Macro environment"
             sub={r ? <>scorecard momentum: {r.label}</> : undefined}>
      <p className="mb-4 text-[12.5px] leading-relaxed">{c.environment.overview}</p>
      <div className="grid gap-3 md:grid-cols-2">
        {REGIONS.map(([id, name]) => {
          const rows = f.macro.indicators.filter((x) => x.region === id);
          if (!rows.length && !reads[id]) return null;
          const stand = rows.filter((x) => notable.has(x.id)).slice(0, 4);
          return (
            <div key={id} className="rounded border border-line bg-white px-3.5 py-2.5">
              <div className="text-[12px] font-semibold text-navy">{name}</div>
              {reads[id] && <p className="mt-1 text-[12px] leading-snug">{reads[id]}</p>}
              {stand.length > 0 && (
                <ul className="mt-2 space-y-0.5 border-t border-lineSoft pt-1.5">
                  {stand.map((x) => (
                    <li key={x.id} className="flex items-baseline justify-between gap-2 text-[11px]">
                      <span className="truncate text-muted">{x.label}</span>
                      <span className="shrink-0 font-mono tabular-nums">
                        {x.licence === "barclays" ? "" : fmtLevel(x.value, x)}{" "}
                        <span className="text-muted">{ordinal(x.pct)} pct</span>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          );
        })}
      </div>
    </Section>
  );
}

// ---------------------------------------------------------------------------
// 5 the quantitative appendix
// ---------------------------------------------------------------------------

function Quant({ story, viewLabels }: { story: RvStory; viewLabels: Record<string, string> }) {
  const { content: c, facts: f } = story;
  const lead = new Set(f.lead.map((v) => v.id));
  const others = f.notable_signals.filter((s) => !lead.has(s.view));
  return (
    <Section n={5} title="Quantitative appendix" sub="the indicators and statistics behind the story">
      <div className="grid gap-4 md:grid-cols-2">
        <Para label="Signals">{c.quant.signals}</Para>
        <Para label="Macro indicators">{c.quant.macro}</Para>
        <Para label="Co-movement">{c.quant.links}</Para>
        <Para label="Limits">{c.quant.limits}</Para>
      </div>

      <h3 className="label mb-1 mt-6">A · Signal decomposition of the lead views</h3>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-[11.5px]">
          <thead>
            <tr className="border-b border-line text-left">
              <Th>View</Th>
              {SIGNALS.map(([k, n]) => <Th key={k} right>{n} z · pctile</Th>)}
              <Th right>Score</Th><Th right>Δ 1m</Th><Th>Band</Th><Th right>Tilt</Th>
            </tr>
          </thead>
          <tbody>
            {f.lead.map((v) => (
              <tr key={v.id} className="border-b border-lineSoft">
                <td className="py-1 pr-2">{v.label}</td>
                {SIGNALS.map(([k]) => {
                  const s = v.signals[k];
                  return (
                    <td key={k} className="py-1 pr-2 text-right font-mono tabular-nums" style={s?.z != null ? zTint(s.z) : {}}>
                      {s === null ? <span className="text-muted">—</span>
                        : s.z === null ? <span className="text-warn">stale to {s.as_of?.slice(0, 7)}</span>
                        : <>{fz(s.z)}{s.pct != null && <span className="text-muted"> · {ordinal(s.pct)}</span>}</>}
                    </td>
                  );
                })}
                <td className={"py-1 pr-2 text-right font-mono font-semibold tabular-nums " + signedTone(v.score)}>{fz(v.score)}</td>
                <td className="py-1 pr-2 text-right font-mono tabular-nums">{fz(v.change)}</td>
                <td className="py-1 pr-2">{v.act ? "act" : "hold"}</td>
                <td className="py-1 text-right font-mono tabular-nums">{signedPct(v.tilt, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(others.length > 0 || f.conflicts.length > 0) && (
        <div className="mt-2 grid gap-3 text-[11.5px] md:grid-cols-2">
          {others.length > 0 && (
            <div>
              <div className="label mb-0.5">Other single signals beyond ±1</div>
              <ul className="space-y-0.5">
                {others.map((s) => (
                  <li key={`${s.view}-${s.signal}`}>
                    {s.label}: {s.signal} <span className={"font-mono " + signedTone(s.z)}>{fz(s.z)}</span>
                    {s.pct != null && <span className="text-muted"> ({ordinal(s.pct)} percentile)</span>}
                  </li>
                ))}
              </ul>
            </div>
          )}
          {f.conflicts.length > 0 && (
            <div>
              <div className="label mb-0.5">Value against trend</div>
              <ul className="space-y-0.5">
                {f.conflicts.map((x) => (
                  <li key={x.view}>{x.label}: value <span className="font-mono">{fz(x.value_z)}</span>, trend{" "}
                    <span className="font-mono">{fz(x.trend_z)}</span></li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      <h3 className="label mb-1 mt-6">B · Macro indicators</h3>
      <Indicators story={story} />

      {f.lead.some((v) => v.links.length > 0) && (
        <>
          <h3 className="label mb-1 mt-6">C · Co-movement of the lead views&apos; inputs with the macro indicators</h3>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-[11.5px]">
              <thead>
                <tr className="border-b border-line text-left">
                  <Th>View</Th><Th>Input</Th><Th>Indicator</Th><Th>Measured in</Th>
                  <Th right><span className="normal-case tracking-normal">ρ</span></Th><Th right>Band ±</Th>
                  <Th right>n eff</Th>
                </tr>
              </thead>
              <tbody>
                {f.lead.flatMap((v) => v.links.map((l, i) => (
                  <tr key={`${v.id}-${i}`} className="border-b border-lineSoft">
                    <td className="py-1 pr-2">{i === 0 ? (viewLabels[v.id] ?? v.label) : ""}</td>
                    <td className="py-1 pr-2 text-muted">{l.signal}</td>
                    <td className="py-1 pr-2">{l.label} <span className="text-muted">({l.region.toUpperCase()})</span></td>
                    <td className="py-1 pr-2 text-muted">{l.mode === "changes" ? "12-month changes" : "levels"}</td>
                    <td className={"py-1 pr-2 text-right font-mono tabular-nums " + signedTone(l.rho)}>{fz(l.rho)}</td>
                    <td className="py-1 pr-2 text-right font-mono tabular-nums text-muted">{l.band.toFixed(2)}</td>
                    <td className="py-1 text-right font-mono tabular-nums text-muted">
                      {l.n_eff !== null ? Math.round(l.n_eff) : "—"}</td>
                  </tr>
                )))}
              </tbody>
            </table>
          </div>
          <p className="mt-1 text-[10.5px] text-muted">Correlations that clear ±2/√n_eff, the band two unrelated series of
            the same persistence stay inside about nineteen times in twenty; a correlation near one (the same series on
            both sides) is left out. Co-movement over the span, not a forecast.</p>
        </>
      )}
    </Section>
  );
}

function Th({ children, right = false }: { children?: ReactNode; right?: boolean }) {
  return (
    <th className={"py-1 pr-2 text-2xs font-semibold uppercase tracking-label text-muted " + (right ? "text-right" : "")}>
      {children}
    </th>
  );
}

function Indicators({ story }: { story: RvStory }) {
  const f = story.facts.macro;
  const present = REGIONS.filter(([id]) => f.indicators.some((x) => x.region === id));
  const [region, setRegion] = useState<MacroRegion>(present[0]?.[0] ?? "us");
  const rows = useMemo(() => f.indicators.filter((x) => x.region === region), [f, region]);
  const gaps = f.gaps.filter((g) => g.region === region);
  const since = (f.start ?? "2000").slice(0, 4);
  if (!present.length) return <p className="text-[11.5px] text-muted">This run stores no macro history.</p>;
  return (
    <div>
      <div className="mb-1.5 flex gap-1">
        {present.map(([id, name]) => (
          <button key={id} onClick={() => setRegion(id)}
                  className={"rounded border px-2 py-0.5 text-[11px] " + (region === id
                    ? "border-navy bg-navy text-white" : "border-line bg-white text-navy hover:border-navy2")}>
            {name}</button>
        ))}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-[11.5px]">
          <thead>
            <tr className="border-b border-line text-left">
              <Th>Theme</Th><Th>Indicator</Th><Th right>Latest</Th><Th>Month</Th><Th right>3m</Th>
              <Th right>12m</Th><Th right>Pctile since {since}</Th><Th right>12m change z</Th><Th>Stands out</Th>
            </tr>
          </thead>
          <tbody>
            {rows.map((x, i) => <IndicatorRow key={x.id} x={x} first={i === 0 || rows[i - 1].theme !== x.theme} />)}
          </tbody>
        </table>
      </div>
      {gaps.map((g) => <p key={g.theme} className="mt-1 text-[10.5px] text-muted">{THEME[g.theme]}: {g.note}</p>)}
      <p className="mt-1 text-[10.5px] text-muted">Releases are revised figures dated by the month they describe; a month
        shown in amber is more than three months before the run. Barclays CAPE levels are shown on the Macro page only.
        The change z compares the latest twelve-month change with every twelve-month change since {since}.</p>
    </div>
  );
}

function IndicatorRow({ x, first }: { x: RvStoryIndicator; first: boolean }) {
  const licensed = x.licence === "barclays";
  const hot = x.why.length > 0;
  return (
    <tr className={"border-b border-lineSoft " + (hot ? "bg-navy/[0.04]" : "")}>
      <td className="py-1 pr-2 text-[10.5px] uppercase tracking-label text-muted">{first ? THEME[x.theme] : ""}</td>
      <td className="py-1 pr-2" title={x.reading ?? undefined}>{x.label}</td>
      <td className="py-1 pr-2 text-right font-mono tabular-nums">{licensed ? "—" : fmtLevel(x.value, x)}</td>
      <td className={"py-1 pr-2 text-[11px] " + (x.stale ? "text-warn" : "text-muted")}>{monthLabel(x.as_of)}</td>
      <td className="py-1 pr-2 text-right font-mono tabular-nums text-muted">{licensed ? "—" : fmtChange(x.chg_3m, x)}</td>
      <td className="py-1 pr-2 text-right font-mono tabular-nums">{licensed ? "—" : fmtChange(x.chg_12m, x)}</td>
      <td className="py-1 pr-2 text-right font-mono tabular-nums">{ordinal(x.pct)}</td>
      <td className="py-1 pr-2 text-right font-mono tabular-nums"
          style={x.chg_z !== null && !licensed ? zTint(x.chg_z) : {}}>
        {licensed ? "—" : fz(x.chg_z)}</td>
      <td className="py-1 text-[10.5px] text-navy">{x.why.join(", ")}</td>
    </tr>
  );
}

// ---------------------------------------------------------------------------
// 6 risks and caveats
// ---------------------------------------------------------------------------

function Risks({ story, caveats }: { story: RvStory; caveats: string[] }) {
  const c = story.content;
  return (
    <Section n={6} title="Risks and caveats">
      <div className="grid gap-5 md:grid-cols-2">
        {c.risks.length > 0 && (
          <div>
            <div className="label mb-1">What would change the story</div>
            <ul className="list-disc space-y-1 pl-4 text-[12px] leading-snug">
              {c.risks.map((r, i) => <li key={i}>{r}</li>)}
            </ul>
          </div>
        )}
        <div>
          <div className="label mb-1">Read with care</div>
          <ul className="list-disc space-y-1 pl-4 text-[11px] leading-snug text-muted">
            {caveats.map((r, i) => <li key={i}>{r}</li>)}
          </ul>
        </div>
      </div>
    </Section>
  );
}

// ---------------------------------------------------------------------------
// plain text, for pasting into a note
// ---------------------------------------------------------------------------

export function storyText(story: RvStory, viewLabels: Record<string, string>): string {
  const c = story.content;
  const f = story.facts;
  const by = Object.fromEntries(c.stories.map((s) => [s.id, s]));
  const regionName = Object.fromEntries(REGIONS);
  const out: string[] = [
    c.title.toUpperCase(),
    `Relative value run ${story.run_id}, data to ${story.data_as_of ?? "-"}. Written by DeepSeek ${story.model}; `
      + "figures checked against the run.",
    "",
    "EXECUTIVE SUMMARY",
    ...c.punchlines.map((p, i) => `${i + 1}. ${p}`),
    "",
    "PORTFOLIO IMPLICATIONS",
    c.portfolio.thesis,
    "",
    `Against the ten-year anchor: ${c.portfolio.valuation}`,
    `Positioning and risk budget: ${c.portfolio.positioning}`,
    `Macro fit: ${c.portfolio.macro_fit}`,
    "",
    "Net active weights:",
    ...f.exposures.funds.map((x) => `  ${x.fund.padEnd(4)} ${signedPct(x.weight, 2).padStart(8)}  ${x.label}`),
    `  Cash ${signedPct(f.exposures.cash, 2)}; tracking error ${pct(f.exposures.te_independent, 2)} (independent) to `
      + `${pct(f.exposures.te_correlated, 2)} (perfectly correlated) against a ${pct(f.exposures.te_budget, 1)} budget.`,
    "",
    "What to do:",
    ...c.portfolio.actions.map((a, i) => `  ${i + 1}. ${a}`),
    "",
    "THE SIGNALS THAT MATTER",
  ];
  for (const v of f.lead) {
    const s = by[v.id];
    out.push(`${viewLabels[v.id] ?? v.label} (${legsOf(v)}): ${v.stance}, composite ${fz(v.score)}`);
    if (s) {
      out.push(`  ${s.story}`, `  How to act: ${s.action}`, `  Watch: ${s.watch}`);
    }
    out.push(`  Pipeline: ${v.action.text}`, "");
  }
  out.push("MACRO ENVIRONMENT", c.environment.overview,
           ...c.environment.regions.map((r) => `  ${regionName[r.region] ?? r.region}: ${r.read}`), "",
           "QUANTITATIVE NOTES", `Signals: ${c.quant.signals}`, `Macro: ${c.quant.macro}`,
           `Co-movement: ${c.quant.links}`, `Limits: ${c.quant.limits}`, "",
           "RISKS", ...c.risks.map((r) => `  - ${r}`));
  return out.join("\n").replace(/−/g, "-");
}
