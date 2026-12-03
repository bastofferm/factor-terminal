"use client";

/**
 * The parts the three landing pages share: the terminal's front door, and the
 * Factor Risk and Return Forecasts overviews that sit between a section tab and
 * its working screens.
 *
 * They are the only screens in the app that move. Everywhere else a chart draws
 * and stops, because an analyst reading a volatility series does not want it
 * animating under them. On a landing page the motion is the argument: a pipeline
 * that runs through its stages explains itself faster than six paragraphs about
 * it. All of it stops under prefers-reduced-motion, and none of it carries
 * information the text beside it does not.
 */

import Link from "next/link";
import { useEffect, useState } from "react";
import { BLOCK_ORDER, blockStyle } from "@/lib/blocks";

export const INK = "#5A6275";

/**
 * Whether the reader has asked for less motion.
 *
 * The CSS animations are handled by a media query in globals.css, but the
 * pipeline walk and the cycling captions are timers in JavaScript, and no
 * stylesheet can switch those off.
 */
export function useReducedMotion(): boolean {
  const [calm, setCalm] = useState(false);
  useEffect(() => {
    const q = window.matchMedia("(prefers-reduced-motion: reduce)");
    setCalm(q.matches);
    const on = () => setCalm(q.matches);
    q.addEventListener("change", on);
    return () => q.removeEventListener("change", on);
  }, []);
  return calm;
}

// ---------------------------------------------------------------------------
// the masthead
// ---------------------------------------------------------------------------

/**
 * A landing page's masthead.
 *
 * Grey rather than paper so a landing page reads as a cover and the working
 * screens behind it read as working screens. The blue is the same navy the rest
 * of the app uses for anything that matters - the card changes the ground, not
 * the voice. The hairline across the top is in the nine block colours: the hues
 * that key every chart in the app, introduced before they mean anything.
 */
export function Masthead({
  label, title, children, live, asOf, watermark, footer,
}: {
  label: string;
  title: React.ReactNode;
  children: React.ReactNode;
  live: boolean | null;
  asOf: string | null | undefined;
  /** Decoration behind the copy, hidden below the lg breakpoint. */
  watermark?: React.ReactNode;
  /** Under a rule at the bottom of the card. */
  footer?: React.ReactNode;
}) {
  return (
    <section
      className="enter relative overflow-hidden rounded border px-6 py-7
                 shadow-[0_1px_3px_rgba(42,47,58,0.07)] sm:px-9 sm:py-9"
      style={{
        // A warm grey, so it sits with the paper palette rather than cutting a
        // cold rectangle out of it.
        background: "linear-gradient(152deg, #EDECE9 0%, #E4E2DE 58%, #DBD9D4 100%)",
        borderColor: "#D2CFC8",
      }}
    >
      {watermark}

      <div className="absolute inset-x-0 top-0 flex h-[3px]">
        {BLOCK_ORDER.map((id, i) => (
          <div key={id} className="sweep flex-1"
               style={{ background: blockStyle(id).colour, opacity: 0.6,
                        animationDelay: `${120 + i * 55}ms` }} />
        ))}
      </div>

      <div className="relative flex flex-wrap items-start justify-between gap-x-8 gap-y-3">
        <div className="max-w-[780px]">
          <div className="rise label" style={{ animationDelay: "40ms" }}>{label}</div>
          <h1 className="rise mt-2 text-[30px] font-semibold leading-[1.12] tracking-tight text-navy
                         sm:text-[38px]"
              style={{ animationDelay: "90ms" }}>
            {title}
          </h1>
          <div className="rise mt-3.5 max-w-[680px] text-[13.5px] leading-relaxed"
               style={{ animationDelay: "150ms", color: INK }}>
            {children}
          </div>
        </div>

        <div className="rise shrink-0 text-right" style={{ animationDelay: "200ms" }}>
          <div className="flex items-center justify-end gap-1.5">
            <span className={`inline-block h-1.5 w-1.5 rounded-full ${live ? "pulse bg-pass" : "bg-muted"}`} />
            <span className="text-2xs uppercase tracking-label" style={{ color: INK }}>
              {live === null ? "connecting" : live ? "API live" : "API unreachable"}
            </span>
          </div>
          <div className="mt-1 font-mono text-[12px] text-navy">{asOf ? `as of ${asOf}` : "—"}</div>
        </div>
      </div>

      {footer && (
        <div className="rise relative mt-6 border-t pt-4"
             style={{ animationDelay: "280ms", borderColor: "#D2CFC8" }}>
          {footer}
        </div>
      )}
    </section>
  );
}

/** A watermark layer: absolutely placed, faint, never in the way of the copy. */
export function Watermark({ children, width = "54%" }: { children: React.ReactNode; width?: string }) {
  return (
    <div aria-hidden="true"
         className="pointer-events-none absolute inset-y-0 right-0 hidden select-none lg:block"
         style={{ opacity: 0.095, width }}>
      {children}
    </div>
  );
}

export const SERIF = { fontFamily: "'Times New Roman', Times, serif", fontStyle: "italic" as const };

// ---------------------------------------------------------------------------
// figures
// ---------------------------------------------------------------------------

export function FigureCard({ children, index }: { children: React.ReactNode; index: number }) {
  return (
    <div className="enter rounded border border-line bg-panel px-4 py-3
                    shadow-[0_1px_2px_rgba(42,47,58,0.04)]"
         style={{ animationDelay: `${index * 45}ms` }}>
      {children}
    </div>
  );
}

// ---------------------------------------------------------------------------
// how a number gets here
// ---------------------------------------------------------------------------

const STEP_MS = 1900;

/**
 * The pipeline, running.
 *
 * A rail with its stops, walked one at a time on a loop. The animation is the
 * explanation: data moving through stages in order is the whole shape of the
 * thing, and a reader gets it from watching once without reading the captions.
 *
 * Hovering takes the wheel - pointing at a stage holds it, because someone who
 * has reached for a stage wants to read it, not to watch it hand over. The loop
 * resumes on leaving. Under prefers-reduced-motion nothing cycles and every
 * stage renders at full strength, which is also how it prints.
 */
export function Pipeline({
  title, subtitle, link, steps, index = 0,
}: {
  title: string;
  subtitle: string;
  link?: { href: string; label: string };
  steps: readonly { step: string; body: string }[];
  index?: number;
}) {
  const calm = useReducedMotion();
  const [active, setActive] = useState(0);
  const [held, setHeld] = useState<number | null>(null);
  const n = steps.length;

  useEffect(() => {
    if (calm || held !== null) return;
    const t = setInterval(() => setActive((i) => (i + 1) % n), STEP_MS);
    return () => clearInterval(t);
  }, [calm, held, n]);

  const current = held ?? active;
  // With motion off there is no "current" stage, so none is dimmed.
  const isOn = (i: number) => calm || i <= current;
  const filled = calm ? 100 : (current / (n - 1)) * 100;
  const cols = n === 6 ? "sm:grid-cols-3 xl:grid-cols-6" : n === 5 ? "sm:grid-cols-3 xl:grid-cols-5"
    : "sm:grid-cols-2 xl:grid-cols-4";

  return (
    <section
      className="enter relative overflow-hidden rounded border px-5 py-5
                 shadow-[0_1px_2px_rgba(42,47,58,0.05)] sm:px-7 sm:py-6"
      style={{ background: "linear-gradient(160deg, #F2F1EE 0%, #EAE8E4 100%)",
               borderColor: "#D8D5CE", animationDelay: `${180 + index * 45}ms` }}
    >
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="label">{title}</h2>
        {link && (
          <Link href={link.href} className="text-[11px] text-navy2 transition hover:text-navy">
            {link.label} →</Link>
        )}
      </div>
      <p className="mt-1 text-[11px]" style={{ color: INK }}>
        {subtitle}{!calm && " Hover a stage to hold it."}
      </p>

      <ol className={`relative mt-6 grid gap-y-7 ${cols}`} onMouseLeave={() => setHeld(null)}>
        {/* The rail, and the progress along it. Drawn only when the stages
            really are one row; it stops at the last circle, because a rail
            running past it suggests a stage that does not exist. */}
        <div className="pointer-events-none absolute left-[13px] top-[13px] hidden h-px xl:block"
             style={{ background: "#CFCBC2", right: `calc(100% / ${n} - 13px)` }}>
          <div className="h-full transition-[width] ease-out"
               style={{ width: `${filled}%`, background: "#2F4D73",
                        transitionDuration: `${STEP_MS * 0.55}ms` }} />
        </div>

        {steps.map((s, i) => (
          <li key={s.step} className="rise relative pr-4"
              style={{ animationDelay: `${300 + i * 70}ms` }}
              onMouseEnter={() => setHeld(i)}>
            <div className="relative z-10 flex h-[26px] w-[26px] items-center justify-center rounded-full
                            border font-mono text-[11px] font-semibold transition-all duration-300"
                 style={{
                   background: isOn(i) ? "#2F4D73" : "#FBFAF7",
                   borderColor: isOn(i) ? "#2F4D73" : "#CFCBC2",
                   color: isOn(i) ? "#FFFFFF" : "#8A8FA0",
                   transform: !calm && i === current ? "scale(1.14)" : "scale(1)",
                   boxShadow: !calm && i === current ? "0 0 0 4px rgba(47,77,115,0.13)" : "none",
                 }}>
              {i + 1}
            </div>
            <div className="mt-2.5 text-[12.5px] font-semibold leading-tight transition-colors duration-300"
                 style={{ color: isOn(i) ? "#2F4D73" : "#8A8FA0" }}>
              {s.step}
            </div>
            {/* The body does not dim with the walk: a reader who arrives
                mid-cycle should not find most stages greyed out. */}
            <p className="mt-1 text-[11px] leading-snug" style={{ color: INK }}>{s.body}</p>
          </li>
        ))}
      </ol>
    </section>
  );
}

// ---------------------------------------------------------------------------
// where to look
// ---------------------------------------------------------------------------

export interface WayInPage {
  href: string;
  label: string;
  glyph: GlyphName;
  when: string;
}

/** A row of tiles, each a way into one screen. */
export function WayIn({
  title = "Where to look", pages, cols = "sm:grid-cols-3 xl:grid-cols-6",
}: {
  title?: string;
  pages: readonly WayInPage[];
  cols?: string;
}) {
  return (
    <div>
      <h2 className="label mb-2 px-0.5">{title}</h2>
      <div className={`grid grid-cols-2 gap-2 ${cols}`}>
        {pages.map((p, i) => (
          <Link
            key={p.href}
            href={p.href}
            title={p.when}
            className="enter group relative overflow-hidden rounded border border-line bg-panel
                       px-3 pb-3 pt-3.5 transition-all duration-200 hover:-translate-y-0.5
                       hover:border-navy2 hover:bg-white hover:shadow-[0_4px_14px_rgba(42,47,58,0.10)]"
            style={{
              animationDelay: `${240 + i * 45}ms`,
              // Read by the stylesheet so each mark draws in the order its tile
              // arrived, rather than all at once.
              ["--draw-delay" as string]: `${420 + i * 55}ms`,
            } as React.CSSProperties}
          >
            {/* An accent that draws itself across the top on hover. */}
            <span className="absolute inset-x-0 top-0 h-[2px] origin-left scale-x-0 bg-navy
                             transition-transform duration-300 group-hover:scale-x-100" />
            {/* A light that passes over the tile once, on the way in. */}
            <span className="sheen pointer-events-none absolute inset-y-0 w-1/3 -skew-x-12"
                  style={{ animationDelay: `${560 + i * 55}ms` }} />
            <div className="relative flex items-start justify-between">
              <Glyph name={p.glyph} />
              <span className="text-[12px] leading-none text-navy3 transition-transform duration-200
                               group-hover:translate-x-1 group-hover:text-navy2">→</span>
            </div>
            <div className="mt-2 text-[12px] font-semibold leading-tight text-navy">{p.label}</div>
            <p className="mt-1 text-[10.5px] leading-snug text-muted">{p.when}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}

export type GlyphName =
  | "line" | "bars" | "grid" | "beta" | "horizon" | "bell" | "refresh" | "pulse"
  | "blocks" | "pairs" | "compass" | "target" | "track" | "vectors" | "lens" | "agent" | "chat"
  | "risk" | "doc";

/**
 * A mark per tile.
 *
 * Abstract on purpose. Each one echoes the shape of what the page draws - a
 * series, a matrix, a distribution - without standing for any particular
 * figure, because a glyph that looked like data would be data nobody computed.
 */
export function Glyph({ name, size = 20 }: { name: GlyphName; size?: number }) {
  const common = {
    width: size, height: size, viewBox: "0 0 20 20", fill: "none",
    stroke: "currentColor", strokeWidth: 1.4,
    strokeLinecap: "round" as const, strokeLinejoin: "round" as const,
  };
  return (
    <span className="glyph block text-navy3 transition-[color,transform] duration-200
                     group-hover:scale-110 group-hover:text-navy"
          style={{ transformOrigin: "left center" }}>
      <svg {...common} aria-hidden="true">
        {name === "line" && <path d="M2 14 L6 8 L9 11 L13 4 L18 9" />}
        {name === "bars" && (
          <><path d="M3 17 V11" /><path d="M7.5 17 V6" /><path d="M12 17 V13" /><path d="M16.5 17 V8" /></>
        )}
        {name === "grid" && (
          <>
            <rect x="2.5" y="2.5" width="15" height="15" rx="1.5" />
            <path d="M7.5 2.5 V17.5" /><path d="M12.5 2.5 V17.5" />
            <path d="M2.5 7.5 H17.5" /><path d="M2.5 12.5 H17.5" />
          </>
        )}
        {name === "beta" && <><path d="M3 5 H15" /><path d="M3 10 H10" /><path d="M3 15 H17" /></>}
        {name === "horizon" && (
          <><path d="M2 15 H18" /><path d="M4 12 L8 9 L11 10.5 L16 5" /><path d="M13 5 H16 V8" /></>
        )}
        {name === "bell" && <><path d="M2 16 C6 16 6 5 10 5 C14 5 14 16 18 16" /><path d="M2 16 H18" /></>}
        {name === "refresh" && <><path d="M16.5 10 A6.5 6.5 0 1 1 14 5" /><path d="M14 1.5 V5.5 H10" /></>}
        {name === "pulse" && <path d="M2 10 H6 L8 5 L11 15 L13 10 H18" />}
        {/* income + growth + inflation + valuation: stacked blocks */}
        {name === "blocks" && (
          <><rect x="3" y="12" width="14" height="5" rx="1" /><rect x="3" y="7" width="10" height="5" rx="1" />
            <rect x="3" y="2.5" width="6" height="4.5" rx="1" /></>
        )}
        {/* a pair: one leg against the other */}
        {name === "pairs" && (
          <><path d="M3 14 L8 9 L12 11 L17 5" /><path d="M3 6 L8 10 L12 8 L17 14" /></>
        )}
        {/* the growth x inflation plane, and a path through it */}
        {name === "compass" && (
          <><path d="M10 2.5 V17.5" /><path d="M2.5 10 H17.5" /><path d="M5 14 L8 11 L12 12 L14.5 6.5" /></>
        )}
        {name === "target" && (
          <><circle cx="10" cy="10" r="7" /><circle cx="10" cy="10" r="3.5" /><path d="M10 10 L17 3" /></>
        )}
        {/* forecast against realised: two lines that meet and part */}
        {name === "track" && (
          <><path d="M2 13 C6 13 7 7 10 7 C13 7 14 11 18 10" />
            <path d="M2 15 L6 12 L10 9 L14 9 L18 7" /></>
        )}
        {name === "vectors" && (
          <><path d="M3 17 L9 5" /><path d="M3 17 L16 9" /><path d="M3 17 L13 15" /></>
        )}
        {name === "lens" && <><circle cx="8.5" cy="8.5" r="5.5" /><path d="M12.5 12.5 L17.5 17.5" /></>}
        {name === "agent" && (
          <><rect x="4" y="6" width="12" height="10" rx="2" /><path d="M10 3 V6" />
            <path d="M7.5 11 H7.6" /><path d="M12.4 11 H12.5" /></>
        )}
        {name === "chat" && (
          <><path d="M3 4.5 H17 V13 H9 L5 16.5 V13 H3 Z" /><path d="M6.5 8.5 H13.5" /></>
        )}
        {name === "risk" && (
          <><path d="M2 17 C5 17 6 8 10 8 C14 8 15 17 18 17" /><path d="M10 3 V8" /><path d="M7.5 5 L10 3 L12.5 5" /></>
        )}
        {name === "doc" && (
          <><path d="M5 2.5 H12 L15.5 6 V17.5 H5 Z" /><path d="M7.5 9.5 H13" /><path d="M7.5 12.5 H13" /></>
        )}
      </svg>
    </span>
  );
}
