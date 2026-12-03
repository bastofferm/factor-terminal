"use client";

/**
 * The parts the three overview pages share: the terminal's front page and the
 * Factor Risk and Return Forecasts overviews.
 *
 * Laid out like an institutional portal: a plain header, a strip of key figures
 * large enough to read across a desk, and panels with a header bar holding
 * tables and lists. Figures carry the page. There are no icons, no animation
 * beyond the panels' fade-in, and no prose a number could replace.
 */

import Link from "next/link";

export const NAVY = "#2F4D73";
export const NEG = "#A14E3A";
export const WARN = "#B45309";
const HEAD_BG = "#F1EFEA";

// ---------------------------------------------------------------------------
// the header
// ---------------------------------------------------------------------------

export function PageHeader({
  title, subtitle, live, right,
}: {
  title: string;
  subtitle: string;
  /** null while the first request is in flight. */
  live: boolean | null;
  /** Facts beside the API status: a data date, a run. */
  right?: React.ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-1 border-b border-line pb-2.5">
      <div>
        <h1 className="text-[20px] font-semibold leading-tight text-navy">{title}</h1>
        <p className="mt-0.5 text-[12px] text-muted">{subtitle}</p>
      </div>
      <div className="flex flex-wrap items-center gap-x-2 font-mono text-[11px] text-muted">
        {right}
        {right && <span className="text-line">|</span>}
        <span className={`inline-block h-1.5 w-1.5 rounded-full ${live ? "bg-pass" : "bg-muted"}`} />
        {live === null ? "connecting" : live ? "API live" : "API unreachable"}
      </div>
    </header>
  );
}

// ---------------------------------------------------------------------------
// key figures
// ---------------------------------------------------------------------------

/** Cells on a 1px rule grid: the gaps show the container's line colour. */
export function KpiGrid({ cols, children }: { cols: string; children: React.ReactNode }) {
  return (
    <section className={`enter grid gap-px overflow-hidden rounded border border-line bg-line ${cols}`}>
      {children}
    </section>
  );
}

export function Kpi({
  label, value, sub, negative = false, warn = false, size = "lg",
}: {
  label: string;
  value: string;
  sub?: string;
  negative?: boolean;
  warn?: boolean;
  /** lg: a figure at 28px on one line; md: 24px; text: a word value that may wrap. */
  size?: "lg" | "md" | "text";
}) {
  const colour = warn ? WARN : negative ? NEG : NAVY;
  return (
    <div className="min-w-0 bg-panel px-4 py-3">
      <div className="text-[10.5px] font-semibold uppercase leading-tight tracking-[0.08em] text-muted">{label}</div>
      <div className={"mt-1.5 font-semibold tabular-nums "
                      + (size === "lg" ? "truncate text-[28px] leading-none"
                        : size === "md" ? "truncate text-[24px] leading-none"
                        : "text-[22px] leading-[26px]")}
           style={{ color: colour }}>
        {value}
      </div>
      {sub && <div className="mt-1.5 line-clamp-2 text-[11px] leading-snug text-muted" title={sub}>{sub}</div>}
    </div>
  );
}

// ---------------------------------------------------------------------------
// panels
// ---------------------------------------------------------------------------

/** A panel with a header bar: its title, and a link or a note on the right. */
export function Board({
  title, href, link, right, children, className = "",
}: {
  title: string;
  href?: string;
  link?: string;
  right?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section className={`enter flex flex-col overflow-hidden rounded border border-line bg-panel ${className}`}>
      <header className="flex items-center justify-between gap-3 border-b border-line px-3.5 py-2"
              style={{ background: HEAD_BG }}>
        {href
          ? <Link href={href} className="text-[12px] font-semibold uppercase tracking-[0.06em] text-navy hover:underline">
              {title}</Link>
          : <h2 className="text-[12px] font-semibold uppercase tracking-[0.06em] text-navy">{title}</h2>}
        <div className="flex items-center gap-3 text-[11px] text-muted">
          {right}
          {href && link && <Link href={href} className="text-navy2 hover:text-navy">{link} ›</Link>}
        </div>
      </header>
      {children}
    </section>
  );
}

/** A section's pages as rows: the name, and the question it answers. */
export function PageList({ pages }: { pages: readonly { href: string; label: string; when: string }[] }) {
  return (
    <ul className="divide-y divide-lineSoft">
      {pages.map((p) => (
        <li key={p.href}>
          <Link href={p.href}
                className="grid grid-cols-[minmax(0,170px)_minmax(0,1fr)_auto] items-baseline gap-3 px-3.5 py-2
                           transition hover:bg-white">
            <span className="text-[12.5px] font-medium text-navy">{p.label}</span>
            <span className="text-[11.5px] leading-snug text-muted">{p.when}</span>
            <span className="text-navy3">›</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/** How the section's numbers are made, stage by stage, as a numbered table. */
export function MethodList({ steps }: { steps: readonly { step: string; body: string }[] }) {
  return (
    <ol className="divide-y divide-lineSoft">
      {steps.map((s, i) => (
        <li key={s.step} className="grid grid-cols-[18px_minmax(0,140px)_minmax(0,1fr)] items-baseline gap-2 px-3.5 py-2">
          <span className="font-mono text-[11px] text-navy3">{i + 1}</span>
          <span className="text-[12.5px] font-medium text-navy">{s.step}</span>
          <span className="text-[11.5px] leading-snug text-muted">{s.body}</span>
        </li>
      ))}
    </ol>
  );
}

// ---------------------------------------------------------------------------
// formatting
// ---------------------------------------------------------------------------

export function signedPct(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined || !isFinite(v)) return "—";
  const s = Math.abs(v * 100).toFixed(digits);
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${s}%`;
}

/** "01 Dec 2026"; an ISO date without a time is read as a calendar date. */
export function dateLabel(iso: string | null | undefined): string {
  if (!iso) return "—";
  const plain = iso.length === 10;
  const d = new Date(plain ? iso + "T00:00:00Z" : iso);
  return d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric",
                                         timeZone: plain ? "UTC" : undefined });
}

export function dateTimeLabel(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-GB", { day: "2-digit", month: "short", year: "numeric",
                                                 hour: "2-digit", minute: "2-digit" });
}

export function ageDays(iso: string | null | undefined): number | null {
  if (!iso) return null;
  const t = new Date(iso).getTime();
  return isFinite(t) ? Math.max(0, Math.floor((Date.now() - t) / 86_400_000)) : null;
}
