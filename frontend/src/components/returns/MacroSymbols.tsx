/**
 * The small marks of the Macro page's selection panel: a flag for each region
 * and a symbol for each theme.
 *
 * Both are inline SVG. Windows draws flag emoji as two letters, and the page
 * loads nothing from an image host, so the flags are drawn here: simplified to
 * what reads at eighteen pixels (no stars on the US canton, dots for the euro
 * area's twelve). Emerging markets are not a territory with a flag, so they get
 * a globe, in the text colour like the theme symbols.
 */

import { CSSProperties } from "react";
import { MacroRegion, MacroTheme } from "@/lib/api";

/** A five-pointed star's polygon, for the euro area's ring. */
function star(cx: number, cy: number, r: number): string {
  const pts: string[] = [];
  for (let k = 0; k < 10; k++) {
    const a = -Math.PI / 2 + (k * Math.PI) / 5;
    const rr = k % 2 ? r * 0.4 : r;
    pts.push(`${(cx + rr * Math.cos(a)).toFixed(2)},${(cy + rr * Math.sin(a)).toFixed(2)}`);
  }
  return pts.join(" ");
}

const EU_STARS = Array.from({ length: 12 }, (_, k) => {
  const a = (k * Math.PI) / 6;
  return star(12 + 5.2 * Math.cos(a), 8 + 5.2 * Math.sin(a), 1.15);
});

function FlagArt({ region }: { region: Exclude<MacroRegion, "em"> }) {
  if (region === "us") {
    return (
      <>
        <rect width={24} height={16} fill="#fff" />
        {[0, 2, 4, 6, 8, 10, 12].map((i) => (
          <rect key={i} y={(i * 16) / 13} width={24} height={16 / 13} fill="#B22234" />
        ))}
        <rect width={9.6} height={(7 * 16) / 13} fill="#3C3B6E" />
      </>
    );
  }
  if (region === "eu") {
    return (
      <>
        <rect width={24} height={16} fill="#003399" />
        {EU_STARS.map((p, i) => <polygon key={i} points={p} fill="#FFCC00" />)}
      </>
    );
  }
  return (
    <>
      <rect width={24} height={16} fill="#fff" />
      <circle cx={12} cy={8} r={4.8} fill="#BC002D" />
    </>
  );
}

/** A region's flag, 18 by 12, or a globe for emerging markets. On a dark
 *  ground (the selected tab) its hairline edge turns light, so the euro area's
 *  blue does not sink into the navy. */
export function RegionFlag({
  region, className = "", onDark = false,
}: {
  region: MacroRegion;
  className?: string;
  onDark?: boolean;
}) {
  if (region === "em") {
    return (
      <svg width={18} height={12} viewBox="0 0 24 16" aria-hidden="true"
           className={"inline-block shrink-0 " + className} fill="none" stroke="currentColor"
           strokeWidth={1.3}>
        <circle cx={12} cy={8} r={6.6} />
        <ellipse cx={12} cy={8} rx={2.9} ry={6.6} />
        <path d="M5.4 8h13.2M6.4 4.6h11.2M6.4 11.4h11.2" strokeWidth={1} />
      </svg>
    );
  }
  return (
    <span aria-hidden="true"
          className={"inline-flex shrink-0 overflow-hidden rounded-[2px] "
            + (onDark ? "shadow-[0_0_0_1px_rgba(255,255,255,0.75)] " : "shadow-[0_0_0_0.75px_rgba(42,47,58,0.28)] ")
            + className}>
      <svg width={18} height={12} viewBox="0 0 24 16" className="block">
        <FlagArt region={region} />
      </svg>
    </span>
  );
}

/**
 * A theme's symbol, drawn in the current text colour: a price tag for
 * inflation, rising bars for growth, a gauge for financial conditions, a
 * per-cent sign for interest rates, a market line for equities.
 */
export function ThemeIcon({
  theme, className = "", style,
}: {
  theme: MacroTheme;
  className?: string;
  style?: CSSProperties;
}) {
  const common = {
    width: 14, height: 14, viewBox: "0 0 16 16", fill: "none", stroke: "currentColor",
    strokeWidth: 1.5, strokeLinecap: "round" as const, strokeLinejoin: "round" as const,
    "aria-hidden": true, className: "inline-block shrink-0 " + className, style,
  };
  switch (theme) {
    case "inflation":
      return (
        <svg {...common}>
          <path d="M2.5 2.5h5.8l5.7 5.7-5.8 5.8-5.7-5.7z" />
          <circle cx={5.6} cy={5.6} r={1.1} />
        </svg>
      );
    case "growth":
      return (
        <svg {...common}>
          <path d="M1.5 14.5h13" strokeWidth={1.2} />
          <path d="M3.8 12.5v-3M8 12.5v-6M12.2 12.5v-9" strokeWidth={2.4} strokeLinecap="butt" />
        </svg>
      );
    case "conditions":
      return (
        <svg {...common}>
          <path d="M2 12a6 6 0 0 1 12 0" />
          <path d="M8 12l3-4.2" />
          <circle cx={8} cy={12} r={0.9} fill="currentColor" />
        </svg>
      );
    case "rates":
      return (
        <svg {...common}>
          <path d="M12.5 3.5l-9 9" />
          <circle cx={4.6} cy={4.6} r={1.7} />
          <circle cx={11.4} cy={11.4} r={1.7} />
        </svg>
      );
    case "equity":
      return (
        <svg {...common}>
          <path d="M1.5 12.5l4-4 3 2.5 5.5-6" />
          <path d="M10.5 5h3.5v3.5" />
        </svg>
      );
  }
}
