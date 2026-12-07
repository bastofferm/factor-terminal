"use client";

/**
 * The Spread column, worked out: what each spread is, the formula, the same
 * formula with this month's numbers in it, what every symbol stands for and
 * where it comes from, and how the number squares with the Level column beside
 * it - the US-vs-TIPS excess CAPE yield is not 1/CAPE less the TIPS yield, and
 * the credit spread is not the gap of the two index yields.
 *
 * The pipeline writes all of it (relative_value.spread_formula), the LaTeX and
 * the plain text from one description, with the inputs taken from the series the
 * value z ranks, so the arithmetic shown is the arithmetic done. Runs stored
 * before it carry only a note, which the cell keeps as its title.
 *
 * KaTeX loads on the first hover, as with the metric definitions.
 */

import dynamic from "next/dynamic";
import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { RvSpread, RvSpreadTerm, pct } from "@/lib/api";
import { signedPct } from "@/components/returns/shared";

const Equation = dynamic(() => import("@/components/Math").then((m) => m.Equation),
                         { ssr: false, loading: () => null });
const TeX = dynamic(() => import("@/components/Math").then((m) => m.TeX),
                    { ssr: false, loading: () => null });
const Prose = dynamic(() => import("@/components/Math").then((m) => m.Prose),
                      { ssr: false, loading: () => null });

const WIDTH = 580;

function termValue(t: RvSpreadTerm): string {
  if (t.value === null || t.value === undefined) return "model";
  if (t.unit === "pct") return pct(t.value, 2);
  return t.value.toFixed(2);
}

function Head({ children }: { children: React.ReactNode }) {
  return <div className="mb-0.5 text-2xs uppercase tracking-label text-muted">{children}</div>;
}

/** The worked spread: definition, numbers, symbols, and the Level column. */
export function SpreadExplain({ s }: { s: RvSpread }) {
  if (!s.tex?.length) {
    return s.note ? <div className="text-muted">{s.note}</div> : null;
  }
  return (
    <div className="space-y-2.5 text-[11px] leading-snug">
      <div>
        <Head>How it is calculated</Head>
        <Equation latex={s.tex.join("\n\n")} plain={s.plain ?? s.label} />
      </div>
      {!!s.calc?.length && (
        <div>
          <Head>With the numbers{s.as_of ? ` of ${s.as_of}` : ""}</Head>
          <Equation latex={s.calc.join("\n\n")} plain={s.plain ?? s.label} />
        </div>
      )}
      {!!s.terms?.length && (
        <div>
          <Head>Inputs</Head>
          <table className="w-full border-collapse text-[10.5px]">
            <tbody>
              {s.terms.map((t, i) => (
                <tr key={i} className="border-t border-lineSoft">
                  <td className="whitespace-nowrap py-1 pr-2 align-top text-navy">
                    <TeX latex={t.tex} plain={t.plain} /></td>
                  <td className="py-1 pr-2 align-top">{t.what}</td>
                  <td className="whitespace-nowrap py-1 pr-2 text-right align-top font-mono text-navy">
                    {termValue(t)}</td>
                  <td className="whitespace-nowrap py-1 align-top text-muted">
                    {t.source}{t.as_of ? `, ${t.as_of}` : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {s.why && (
        <div>
          <Head>Beside the Level column</Head>
          <p className="text-navy2"><Prose text={s.why.text} tex={s.why.tex} /></p>
        </div>
      )}
    </div>
  );
}

/**
 * The scorecard cell: label and spread, with the worked spread on hover or
 * focus. The popover is rendered into document.body, as InfoTip's is, so the
 * table's scroll box does not cut it off; leaving the cell closes it after a
 * moment, long enough to move the pointer onto it and read.
 */
export function SpreadCell({ s }: { s: RvSpread | null | undefined }) {
  const [pos, setPos] = useState<{ x: number; y: number; above: boolean } | null>(null);
  const ref = useRef<HTMLSpanElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const id = useId();
  const explained = !!s?.tex?.length;

  const cancel = () => { if (timer.current) { clearTimeout(timer.current); timer.current = null; } };
  const show = () => {
    cancel();
    const r = ref.current?.getBoundingClientRect();
    if (!r) return;
    const x = Math.max(8, Math.min(r.left - 16, window.innerWidth - WIDTH - 8));
    const above = r.bottom > window.innerHeight * 0.55;
    setPos({ x, y: above ? r.top - 6 : r.bottom + 6, above });
  };
  const hideSoon = () => { cancel(); timer.current = setTimeout(() => setPos(null), 180); };

  useEffect(() => {
    if (!pos) return;
    const close = () => { cancel(); setPos(null); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    window.addEventListener("scroll", close, true);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("keydown", onKey);
    };
  }, [pos]);
  useEffect(() => cancel, []);

  if (!s) return <>—</>;
  return (
    <>
      <span
        ref={ref}
        tabIndex={explained ? 0 : undefined}
        aria-describedby={pos ? id : undefined}
        title={explained ? undefined : s.note ?? undefined}
        onMouseEnter={explained ? show : undefined}
        onMouseLeave={explained ? hideSoon : undefined}
        onFocus={explained ? show : undefined}
        onBlur={explained ? () => { cancel(); setPos(null); } : undefined}
        className={explained ? "cursor-help border-b border-dotted border-navy3/60 outline-none" : undefined}
      >
        <span className="font-sans text-[10.5px] text-muted">{s.label}</span>{" "}
        <span className="text-navy">{signedPct(s.value, 2)}</span>
      </span>
      {pos && typeof document !== "undefined" && createPortal(
        <div
          id={id}
          role="tooltip"
          style={{ left: pos.x, top: pos.above ? undefined : pos.y,
                   bottom: pos.above ? window.innerHeight - pos.y : undefined, width: WIDTH }}
          className="fixed z-[60] max-h-[72vh] overflow-y-auto rounded border border-line bg-panel
                     p-3 text-left font-sans font-normal normal-case tracking-normal text-navy shadow-lg"
          onMouseEnter={cancel}
          onMouseLeave={hideSoon}
          onClick={(e) => e.stopPropagation()}
        >
          <div className="mb-2 flex items-baseline justify-between gap-3 border-b border-lineSoft pb-1.5">
            <div className="text-[12px] font-semibold text-navy">
              {s.label} <span className="font-mono">{signedPct(s.value, 2)}</span></div>
            <div className="text-2xs uppercase tracking-label text-muted">value input</div>
          </div>
          <SpreadExplain s={s} />
        </div>,
        document.body,
      )}
    </>
  );
}
