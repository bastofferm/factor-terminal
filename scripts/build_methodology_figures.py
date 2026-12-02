"""Figures for the four methodology documents, drawn from the database.

    Documentation/factor-risk-model.tex          figures/risk-*.pdf
    Documentation/return-forecasts.tex           figures/ret-*.pdf
    Documentation/relative-value-screener.tex    figures/rv-*.pdf
    Documentation/data-process.tex               figures/data-*.pdf

Every chart reads the tables the documents name, read-only, so a rerun after a
refreshed panel or a new forecast run redraws them from what is stored. Nothing
is written to the database.

    python -m scripts.build_methodology_figures            # every figure
    python -m scripts.build_methodology_figures risk rv    # one or more groups
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.ticker import FuncFormatter, PercentFormatter

from backend.core import relative_value as rvc
from backend.pipeline.dbsync import connect

DOCS = Path(__file__).resolve().parents[1] / "Documentation"
FIGS = DOCS / "figures"

NAVY = "#23456B"
BRICK = "#8C3A2E"
RULE = "#C9C4BA"
PAPER = "#F7F5F0"
MOSS = "#4A6B4A"
INK = "#1A1A1A"
MUTED = "#6E6A63"
OCHRE = "#B08A3E"
SLATE = "#7A8C9E"

EPISODES = [("2008-09-01", "2009-03-31"), ("2020-02-19", "2020-04-30"),
            ("2022-01-03", "2022-10-14")]

plt.rcParams.update({
    "font.family": "serif",
    "font.serif": ["Palatino Linotype", "Palatino", "Book Antiqua", "DejaVu Serif"],
    "font.size": 8.5,
    "axes.titlesize": 9,
    "axes.labelsize": 8.5,
    "axes.edgecolor": RULE,
    "axes.linewidth": 0.7,
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": RULE,
    "grid.linewidth": 0.4,
    "grid.alpha": 0.55,
    "legend.frameon": False,
    "legend.fontsize": 7.5,
    "xtick.color": MUTED,
    "ytick.color": MUTED,
    "xtick.labelsize": 7.5,
    "ytick.labelsize": 7.5,
    "figure.facecolor": "white",
    "savefig.bbox": "tight",
    "savefig.pad_inches": 0.02,
})

PCT = FuncFormatter(lambda v, _: f"{v:.0%}")
PCT1 = FuncFormatter(lambda v, _: f"{v:.1%}")


def save(fig, name: str) -> None:
    FIGS.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGS / f"{name}.pdf")
    plt.close(fig)
    print(f"  figures/{name}.pdf")


def shade(ax) -> None:
    for a, b in EPISODES:
        ax.axvspan(pd.Timestamp(a), pd.Timestamp(b), color=RULE, alpha=0.35, lw=0)


def query(sql: str, params=None) -> list[tuple]:
    with connect() as conn, conn.cursor() as cur:
        cur.execute("SET TRANSACTION READ ONLY")
        cur.execute(sql, params)
        return cur.fetchall()


def frame(sql: str, params=None, columns=None) -> pd.DataFrame:
    return pd.DataFrame(query(sql, params), columns=columns)


# ===========================================================================
# risk
# ===========================================================================

BLOCK_REPS = (("eq_global", "Equity market"), ("sty_momentum", "Equity style"),
              ("rt_us_level", "Rates"), ("cr_hy", "Credit"), ("fx_usd", "FX"),
              ("cm_broad", "Commodities"), ("vol_equity", "Volatility"),
              ("liq_risk_off", "Liquidity & stress"), ("arp_trend", "Alt. risk premia"))

# The agent-chosen AAPL model (ridge, 252 days, monthly step, orthogonalised,
# daily refresh); see the document for its specification.
RISK_SPEC = "e2782dda2dc9ef8f78c48b396263d1f7"
RISK_METHOD = "agent:6dbf53b63a"
RISK_INSTRUMENT = "US:AAPL"


def factor_panel(col: str, ids: list[str] | None = None) -> pd.DataFrame:
    where = "WHERE factor_id = ANY(%s)" if ids else ""
    df = frame(f"SELECT factor_id, date, {col} FROM fact_factor_return {where}",
               (ids,) if ids else None, ["f", "date", "v"])
    df["date"] = pd.to_datetime(df["date"])
    return df.pivot(index="date", columns="f", values="v").sort_index()


def risk_factor_panels() -> None:
    ids = [f for f, _ in BLOCK_REPS]
    raw, orth = factor_panel("ret_excess", ids), factor_panel("ret_orth", ids)
    fig, axes = plt.subplots(3, 3, figsize=(6.6, 5.2), sharex=True)
    for ax, (fid, label) in zip(axes.flat, BLOCK_REPS):
        for df, colour, lab in ((raw, BRICK, "raw  $f_t$"), (orth, NAVY, r"orthogonalised  $\tilde f_t$")):
            s = df[fid].dropna()
            ax.plot(s.index, s.cumsum(), color=colour, lw=0.9, label=lab)
        shade(ax)
        ax.set_title(f"{label}: {fid}", fontsize=7.8, color=INK)
        ax.axhline(0, color=MUTED, lw=0.5)
    axes[0, 0].legend(loc="upper left", fontsize=6.5)
    for ax in axes[:, 0]:
        ax.set_ylabel("cum. log excess return", fontsize=7)
    fig.tight_layout(h_pad=0.6, w_pad=0.6)
    save(fig, "risk-factor-panels")


def risk_corr_heatmaps() -> None:
    reg = frame("SELECT factor_id, block_id, hierarchy_level FROM ref_factor "
                "WHERE is_active AND role = 'core'", None, ["f", "b", "lvl"])
    blocks = frame("SELECT block_id, sort_order FROM ref_factor_block", None, ["b", "o"])
    reg = reg.merge(blocks, on="b").sort_values(["o", "lvl", "f"])
    ids = reg["f"].tolist()
    out = []
    for col in ("ret_excess", "ret_orth"):
        P = factor_panel(col, ids)
        P = P[P.index >= "2015-01-01"][ids].dropna(axis=1, thresh=int(0.9 * len(P[P.index >= "2015-01-01"])))
        out.append(P.dropna().corr())
    common = [f for f in ids if f in out[0].columns and f in out[1].columns]
    cmap = LinearSegmentedColormap.from_list("nb", [BRICK, "#FFFFFF", NAVY])
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 3.45))
    for ax, C, title in zip(axes, out, ("Raw panel (ret_excess)", "Orthogonalised panel (ret_orth)")):
        M = C.loc[common, common].to_numpy()
        im = ax.imshow(M, cmap=cmap, vmin=-1, vmax=1, interpolation="nearest")
        ax.set_title(title, fontsize=8.5)
        ax.set_xticks([]); ax.set_yticks([])
        ax.grid(False)
        # block separators
        b = reg.set_index("f").loc[common, "b"].to_numpy()
        edges = [i for i in range(1, len(b)) if b[i] != b[i - 1]]
        for e in edges:
            ax.axhline(e - 0.5, color=INK, lw=0.35)
            ax.axvline(e - 0.5, color=INK, lw=0.35)
        if ax is axes[0]:
            starts = [0, *edges]
            ends = [*edges, len(b)]
            ax.set_yticks([(s + e - 1) / 2 for s, e in zip(starts, ends)])
            ax.set_yticklabels([b[s] for s in starts], fontsize=6.2)
        off = np.abs(M[~np.eye(len(M), dtype=bool)])
        ax.set_xlabel(f"mean |corr| off-diagonal {off.mean():.2f}", fontsize=7.5, color=MUTED)
    cb = fig.colorbar(im, ax=axes, fraction=0.025, pad=0.02)
    cb.ax.tick_params(labelsize=6.5)
    save(fig, "risk-corr-heatmaps")


def risk_forecast() -> None:
    fc = frame("""SELECT as_of_date, sigma_pred_ann, sigma_horizon_ann, sigma_realized_ann,
                         sigma_own_ewma_ann, factor_risk_share, var99_pred
                  FROM fact_risk_forecast
                  WHERE spec_id = %s AND instrument_id = %s AND cov_method = %s
                    AND horizon_days = 21 ORDER BY as_of_date""",
               (RISK_SPEC, RISK_INSTRUMENT, RISK_METHOD),
               ["d", "pred", "pred_h", "real", "own", "share", "var99"])
    if fc.empty:
        print("  (no forecasts for the risk spec; skipped)")
        return
    fc["d"] = pd.to_datetime(fc["d"])
    fc = fc.set_index("d").astype(float)
    fig, axes = plt.subplots(2, 1, figsize=(6.6, 4.0), sharex=True,
                             gridspec_kw={"height_ratios": [2.3, 1]})
    ax = axes[0]
    ax.plot(fc.index, fc["real"], color=RULE, lw=0.8, label="realised, next 21 days")
    ax.plot(fc.index, fc["own"], color=OCHRE, lw=0.7, label="own EWMA (half-life 21d)")
    ax.plot(fc.index, fc["pred"], color=NAVY, lw=0.9, label=r"factor model $\hat\sigma_t$")
    shade(ax)
    ax.yaxis.set_major_formatter(PCT)
    ax.set_ylabel("annualised volatility")
    ax.legend(loc="upper right", ncol=3, fontsize=6.8)
    ax = axes[1]
    ax.fill_between(fc.index, 0, fc["share"], color=NAVY, alpha=0.7, lw=0)
    ax.set_ylim(0, 1)
    ax.yaxis.set_major_formatter(PCT)
    ax.set_ylabel("factor share")
    shade(ax)
    fig.tight_layout(h_pad=0.4)
    save(fig, "risk-forecast")


def risk_betas() -> None:
    L = frame("""SELECT window_end, factor_id, beta FROM fact_loading
                 WHERE spec_id = %s AND instrument_id = %s""", (RISK_SPEC, RISK_INSTRUMENT),
              ["d", "f", "b"])
    if L.empty:
        return
    L["d"] = pd.to_datetime(L["d"])
    W = L.pivot(index="d", columns="f", values="b").sort_index()
    top = W.abs().mean().sort_values(ascending=False).index[:5]
    colours = [NAVY, BRICK, MOSS, OCHRE, SLATE]
    fig, ax = plt.subplots(figsize=(6.6, 2.5))
    for f, c in zip(top, colours):
        ax.plot(W.index, W[f], color=c, lw=1.0, label=f)
    ax.axhline(0, color=MUTED, lw=0.5)
    shade(ax)
    ax.set_ylabel(r"$\hat\beta$ (window end)")
    ax.legend(ncol=5, loc="upper left", fontsize=6.8)
    save(fig, "risk-betas")


def risk_reversion() -> None:
    h = np.arange(1, 253)
    fig, ax = plt.subplots(figsize=(6.6, 2.3))
    for hl, c in ((21, BRICK), (63, NAVY), (126, MOSS), (252, OCHRE)):
        phi = 0.5 ** (1 / hl)
        g = (1 - phi ** h) / (h * (1 - phi))
        ax.plot(h, g, color=c, lw=1.1, label=f"half-life {hl}d")
    ax.axvline(21, color=MUTED, lw=0.5, ls="--")
    ax.axvline(63, color=MUTED, lw=0.5, ls="--")
    ax.set_xlabel("horizon $h$ (trading days)")
    ax.set_ylabel(r"$g(h)$: share of spot–LR gap kept")
    ax.set_ylim(0, 1.02)
    ax.legend(ncol=4, loc="lower left", fontsize=6.8)
    save(fig, "risk-reversion")


def risk_standardised() -> None:
    """Returns over the forecast in force, against N(0,1) and the fitted t."""
    from scipy import stats
    fc = frame("""SELECT as_of_date, sigma_pred_ann, t_df FROM fact_risk_forecast
                  WHERE spec_id = %s AND instrument_id = %s AND cov_method = %s
                    AND horizon_days = 21 ORDER BY as_of_date""",
               (RISK_SPEC, RISK_INSTRUMENT, RISK_METHOD), ["d", "s", "df"])
    r = frame("SELECT date, ret_log FROM fact_input_return WHERE instrument_id = %s ORDER BY date",
              (RISK_INSTRUMENT,), ["d", "r"])
    if fc.empty or r.empty:
        return
    for df in (fc, r):
        df["d"] = pd.to_datetime(df["d"])
    s = fc.set_index("d")["s"].astype(float)
    y = r.set_index("d")["r"].astype(float)
    sig = s.reindex(y.index).shift(1) / np.sqrt(252)
    z = (y / sig).dropna()
    fig, ax = plt.subplots(figsize=(6.6, 2.4))
    bins = np.linspace(-6, 6, 97)
    ax.hist(z.clip(-6, 6), bins=bins, density=True, color=NAVY, alpha=0.75, lw=0)
    x = np.linspace(-6, 6, 400)
    ax.plot(x, stats.norm.pdf(x), color=BRICK, lw=1.0, label="N(0,1)")
    nu = float(np.nanmedian(fc["df"].astype(float))) if fc["df"].notna().any() else 5.0
    sc = np.sqrt((nu - 2) / nu)
    ax.plot(x, stats.t.pdf(x / sc, nu) / sc, color=MOSS, lw=1.0, ls="--",
            label=f"unit-variance $t_{{{nu:.1f}}}$")
    ax.set_xlabel(r"$z_t = r_t / \hat\sigma_{t-1}$")
    ax.set_title(f"sd(z) = {z.std():.3f}, excess kurtosis = {stats.kurtosis(z):.1f}, "
                 f"n = {len(z):,}", fontsize=7.8, color=MUTED)
    ax.legend(fontsize=7)
    save(fig, "risk-standardised")


# ===========================================================================
# return forecasts
# ===========================================================================

def latest_forecast() -> dict:
    row = query("SELECT run_id, created_at, result FROM return_forecast_run "
                "ORDER BY created_at DESC LIMIT 1")
    if not row:
        raise SystemExit("no return_forecast_run; run python -m backend.pipeline.return_forecast")
    res = row[0][2] if isinstance(row[0][2], dict) else json.loads(row[0][2])
    res["run_id"] = row[0][0]
    return res


SHORT = {"us_equity": "US eq.", "europe_equity": "Europe eq.", "japan_equity": "Japan eq.",
         "em_equity": "EM eq.", "us_reit": "US REITs", "ust_intermediate": "UST 7-10y",
         "ust_long": "UST 20y+", "us_aggregate": "US agg.", "intl_bonds_hedged": "Intl bonds (h)",
         "em_bonds": "EM sov.", "commodities": "Commod.", "gold": "Gold"}


def ret_blocks(f: dict) -> None:
    B = pd.DataFrame(f["blocks"]).set_index("key")
    keys = [k for k in SHORT if k in B.index]
    B = B.loc[keys]
    parts = (("income", "income / yield", NAVY), ("real_growth", "real growth", MOSS),
             ("inflation", "inflation", OCHRE), ("valuation", "valuation / price", BRICK),
             ("other", "roll-down, carry, loss", SLATE))
    x = np.arange(len(keys))
    fig, ax = plt.subplots(figsize=(6.6, 3.0))
    pos, neg = np.zeros(len(keys)), np.zeros(len(keys))
    for col, lab, c in parts:
        v = (B[col] + (B["buyback"] if col == "other" else 0)).to_numpy(float)
        bottom = np.where(v >= 0, pos, neg)
        ax.bar(x, v, 0.62, bottom=bottom, color=c, label=lab, lw=0)
        pos += np.where(v >= 0, v, 0)
        neg += np.where(v < 0, v, 0)
    p5 = np.array([b["p5"] for b in B["band"]])
    p95 = np.array([b["p95"] for b in B["band"]])
    tot = B["total"].to_numpy(float)
    ax.errorbar(x + 0.36, tot, yerr=[tot - p5, p95 - tot], fmt="o", ms=3.2, color=INK,
                lw=0.7, capsize=2, label="expected, 5–95% band")
    ax.axhline(0, color=MUTED, lw=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels([SHORT[k] for k in keys], rotation=35, ha="right")
    ax.yaxis.set_major_formatter(PCT)
    ax.set_ylabel("compound annual return, USD")
    ax.legend(ncol=6, fontsize=6.2, loc="lower center", bbox_to_anchor=(0.5, 1.0),
              handlelength=1.2, columnspacing=0.9)
    save(fig, "ret-blocks")


def ret_cape() -> None:
    from backend.core import returns as rt
    sh = frame("SELECT month, cape FROM fact_shiller_us WHERE cape IS NOT NULL ORDER BY month",
               None, ["m", "cape"])
    sh["m"] = pd.to_datetime(sh["m"])
    s = sh.set_index("m")["cape"].astype(float)
    bc = frame("SELECT country, month, cape FROM fact_cape_country WHERE source = 'barclays' "
               "AND country IN ('Europe', 'Japan') AND cape > 0 ORDER BY month", None, ["c", "m", "v"])
    bc["m"] = pd.to_datetime(bc["m"])
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.6), gridspec_kw={"width_ratios": [1.7, 1]})
    ax = axes[0]
    ax.semilogy(s.index, s, color=NAVY, lw=0.8)
    for y, c in ((1881, BRICK), (1950, OCHRE), (1990, MOSS)):
        t = rt.valuation_target(s, "mean_log", f"{y}-01-01")
        ax.axhline(t, color=c, lw=0.8, ls="--", label=f"geo. mean since {y}: {t:.1f}")
    ax.set_title(f"US CAPE (Shiller), last {s.iloc[-1]:.1f}", fontsize=8.2)
    ax.legend(fontsize=6.4, loc="upper left")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    ax = axes[1]
    for c, col in (("Europe", NAVY), ("Japan", BRICK)):
        x = bc[bc.c == c].set_index("m")["v"].astype(float)
        ax.semilogy(x.index, x, color=col, lw=0.8, label=f"{c}, last {x.iloc[-1]:.1f}")
        t = rt.valuation_target(x, "median_log", "1982-01-01")
        ax.axhline(t, color=col, lw=0.7, ls="--")
    ax.set_title("Barclays CAPE, medians since 1982 dashed", fontsize=8.2)
    ax.xaxis.set_major_locator(mdates.YearLocator(10))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    ax.legend(fontsize=6.4, loc="upper right")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}"))
    fig.tight_layout(w_pad=0.8)
    save(fig, "ret-cape")


def ret_track() -> None:
    from backend.pipeline import return_forecast as rf
    from backend.pipeline import return_track_record as trk
    with connect() as conn, conn.cursor() as cur:
        sh = rf._shiller(cur)
    us = trk.us_backtest(sh)
    S = pd.DataFrame(us["series"])
    S["date"] = pd.to_datetime(S["date"])
    S = S.set_index("date")
    b = trk.bond_backtest(sh)
    Bd = pd.DataFrame(b["series"])
    Bd["date"] = pd.to_datetime(Bd["date"])
    Bd = Bd.set_index("date")
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.7), gridspec_kw={"width_ratios": [1.6, 1]})
    ax = axes[0]
    ax.plot(S.index, S["realised"], color=INK, lw=1.0, label="realised next 10y (real)")
    ax.plot(S.index, S["forecast"], color=NAVY, lw=1.0, label="building blocks")
    ax.plot(S.index, S["mean"], color=OCHRE, lw=0.9, ls="--", label="expanding mean")
    ax.plot(S.index, S["rear"], color=RULE, lw=0.8, label="last 10y (rear view)")
    ax.axhline(0, color=MUTED, lw=0.5)
    ax.yaxis.set_major_formatter(PCT)
    p = us["periods"][0]
    ax.set_title(f"US equities, Shiller: OOS $R^2$ {p['oos_r2']:+.2f} from "
                 f"{trk.PERIODS[0][:4]}, corr {p['corr']:.2f}", fontsize=7.8)
    ax.legend(fontsize=6.2, ncol=4, loc="upper center", bbox_to_anchor=(0.75, -0.08),
              handlelength=1.4, columnspacing=0.8)
    ax = axes[1]
    ax.scatter(Bd["yield"], Bd["realised"], s=5, color=NAVY, alpha=0.7, lw=0)
    lim = [min(Bd.min()), max(Bd.max())]
    ax.plot(lim, lim, color=BRICK, lw=0.8, ls="--")
    ax.xaxis.set_major_formatter(PCT)
    ax.yaxis.set_major_formatter(PCT)
    ax.set_xlabel("GS10 at start")
    ax.set_ylabel("next 10y bond return")
    ax.set_title(f"Bonds: corr {b['corr']:.2f}, mean error {b['mean_error']:+.2%}", fontsize=7.8)
    fig.tight_layout(w_pad=0.8)
    save(fig, "ret-track")


def ret_frontier(f: dict) -> None:
    order = [k for k in ("building_blocks", "history", "market", "min_variance", "blend")
             if k in f["frontiers"]]
    colours = {"building_blocks": NAVY, "history": OCHRE, "market": MOSS,
               "min_variance": SLATE, "blend": BRICK}
    fig, ax = plt.subplots(figsize=(6.6, 3.0))
    for k in order:
        fr = f["frontiers"][k]
        ax.plot(fr["risk"], fr["ret"], color=colours[k], lw=1.1,
                label=f["vectors"][k]["label"])
    M = pd.DataFrame(f["matrix"])
    pts = M[(M.vector == "blend")].set_index("portfolio")
    # The fund presets the forecast module scores, the three reference
    # portfolios and the blend's own optimum; short labels so they stay legible.
    shown = {"sixty_forty": "60/40", "global_multi_asset": "multi-asset",
             "all_weather": "all-weather", "global_equity_funds": "global equity",
             "market": "market", "equal": "1/N", "min_variance": "min. var.",
             "opt:blend": "max SR (blend)"}
    # Label offsets in points, chosen so the cluster near 10% volatility stays legible.
    offset = {"all-weather": (-4, 5, "right"), "market": (-4, -9, "right"),
              "multi-asset": (4, -9, "left"), "1/N": (4, 3, "left")}
    for pid, lab in shown.items():
        if pid not in pts.index:
            continue
        r = pts.loc[pid]
        dx, dy, ha = offset.get(lab, (3, -8, "left"))
        ax.scatter(r["risk"], r["excess"], s=14, color=INK, zorder=5)
        ax.annotate(lab, (r["risk"], r["excess"]), fontsize=6.2, xytext=(dx, dy), ha=ha,
                    textcoords="offset points", color=INK)
    ax.xaxis.set_major_formatter(PCT)
    ax.yaxis.set_major_formatter(PCT1)
    ax.set_xlabel("volatility (strategic covariance)")
    ax.set_ylabel("arithmetic excess return")
    ax.legend(fontsize=6.2, ncol=5, loc="lower center", bbox_to_anchor=(0.5, 1.0),
              handlelength=1.4, columnspacing=0.9)
    save(fig, "ret-frontier")


def ret_vectors(f: dict) -> None:
    order = [k for k in ("building_blocks", "history", "market", "equal", "min_variance", "blend")
             if k in f["vectors"]]
    colours = [NAVY, OCHRE, MOSS, SLATE, RULE, BRICK]
    keys = [c["key"] for c in f["classes"] if c["key"] in SHORT]
    x = np.arange(len(keys))
    w = 0.8 / len(order)
    fig, ax = plt.subplots(figsize=(6.6, 2.8))
    for i, k in enumerate(order):
        v = np.array(f["vectors"][k]["values"], dtype=float)[:len(keys)]
        ax.bar(x - 0.4 + (i + 0.5) * w, v, w, color=colours[i], lw=0,
               label=f["vectors"][k]["label"])
    ax.axhline(0, color=MUTED, lw=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels([SHORT[k] for k in keys], rotation=35, ha="right")
    ax.yaxis.set_major_formatter(PCT)
    ax.set_ylabel("arithmetic excess return")
    ax.legend(ncol=3, fontsize=6.2, loc="upper right")
    save(fig, "ret-vectors")


# ===========================================================================
# relative value
# ===========================================================================

def latest_rv() -> dict:
    row = query("SELECT run_id, result FROM relative_value_run ORDER BY created_at DESC LIMIT 1")
    if not row:
        raise SystemExit("no relative_value_run; run python -m backend.pipeline.relative_value")
    res = row[0][1] if isinstance(row[0][1], dict) else json.loads(row[0][1])
    res["run_id"] = row[0][0]
    return res


def rv_scorecard(r: dict) -> None:
    views = r["views"]
    cols = ["value", "carry", "trend", "macro"]
    M = np.array([[((v["signals"].get(c) or {}).get("z")) if v["signals"].get(c) else np.nan
                    for c in cols] + [v["score"] if v["score"] is not None else np.nan]
                  for v in views], dtype=float)
    cmap = LinearSegmentedColormap.from_list("nb", [BRICK, "#FFFFFF", NAVY])
    fig, ax = plt.subplots(figsize=(6.6, 3.2))
    im = ax.imshow(M, cmap=cmap, vmin=-2.5, vmax=2.5, aspect="auto")
    ax.grid(False)
    ax.set_xticks(range(5))
    ax.set_xticklabels([*cols, "score $S$"])
    ax.set_yticks(range(len(views)))
    ax.set_yticklabels([v["label"] for v in views], fontsize=7)
    for i in range(M.shape[0]):
        for j in range(M.shape[1]):
            t = "–" if not np.isfinite(M[i, j]) else f"{M[i, j]:+.2f}"
            ax.text(j, i, t, ha="center", va="center", fontsize=6.8,
                    color="white" if np.isfinite(M[i, j]) and abs(M[i, j]) > 1.4 else INK)
    for i, v in enumerate(views):
        ax.text(5.6, i, v["stance"], va="center", fontsize=6.6, color=MUTED)
    ax.set_xlim(-0.5, 6.8)
    ax.axvline(3.5, color=INK, lw=0.6)
    fig.colorbar(im, ax=ax, fraction=0.03, pad=0.01).ax.tick_params(labelsize=6.5)
    save(fig, "rv-scorecard")


def rv_history(r: dict) -> None:
    views = r["views"]
    fig, axes = plt.subplots(3, 3, figsize=(6.6, 4.6), sharex=True, sharey=True)
    for ax, v in zip(axes.flat, views):
        H = pd.DataFrame(v["history"])
        if H.empty:
            continue
        H["month"] = pd.to_datetime(H["month"])
        H = H.set_index("month")
        ax.axhspan(-0.25, 0.25, color=RULE, alpha=0.35, lw=0)
        for y in (0.75, -0.75):
            ax.axhline(y, color=MUTED, lw=0.5, ls=":")
        ax.plot(H.index, H["score"], color=NAVY, lw=1.1)
        ax.set_title(v["label"], fontsize=6.8)
        ax.axhline(0, color=MUTED, lw=0.4)
    for ax in axes[-1]:
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=(1, 7)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
        ax.tick_params(axis="x", rotation=30, labelsize=6.5)
    fig.tight_layout(h_pad=0.5, w_pad=0.4)
    save(fig, "rv-history")


def rv_inputs():
    from backend.pipeline import relative_value as rvp
    with connect() as conn, conn.cursor() as cur:
        inp = rvp.load_inputs(cur)
    return rvp, inp


def rv_ecy_macro() -> None:
    rvp, inp = rv_inputs()
    a = rvp.Assumptions()
    ecy = rvp._shiller_ecy(inp.shiller)
    m = ecy.expanding(min_periods=60).mean()
    sd = ecy.expanding(min_periods=60).std()
    z = rvc.expanding_z(ecy, 60, 3.0)
    fig, axes = plt.subplots(2, 1, figsize=(6.6, 3.4), sharex=True,
                             gridspec_kw={"height_ratios": [1.6, 1]})
    ax = axes[0]
    ax.fill_between(m.index, m - sd, m + sd, color=RULE, alpha=0.5, lw=0, label=r"expanding mean $\pm 1$ sd")
    ax.plot(ecy.index, ecy, color=NAVY, lw=0.8, label="excess CAPE yield")
    ax.plot(m.index, m, color=OCHRE, lw=0.8)
    ax.yaxis.set_major_formatter(PCT)
    ax.legend(fontsize=6.6, loc="upper right")
    ax.axhline(0, color=MUTED, lw=0.4)
    ax = axes[1]
    ax.plot(z.index, z, color=BRICK, lw=0.8)
    ax.axhline(0, color=MUTED, lw=0.4)
    ax.set_ylabel("value $z$")
    fig.tight_layout(h_pad=0.4)
    save(fig, "rv-ecy")

    _, mz = rvp.macro_state(inp, a)
    g, i = mz["growth"], mz["inflation"]
    fig, axes = plt.subplots(1, 2, figsize=(6.6, 2.7), gridspec_kw={"width_ratios": [1.7, 1]})
    ax = axes[0]
    ax.axhspan(-a.regime_band, a.regime_band, color=RULE, alpha=0.4, lw=0)
    ax.plot(g.index, g, color=NAVY, lw=0.9, label=r"growth $z_g$ ($-\Delta_3$NFCI)")
    ax.plot(i.index, i, color=BRICK, lw=0.9, label=r"inflation $z_\pi$ ($\Delta_3$T10YIE)")
    ax.set_xlim(pd.Timestamp("2006-01-01"), max(g.index[-1], i.index[-1]))
    ax.legend(fontsize=6.4, loc="lower left")
    ax.set_ylabel("expanding $z$")
    ax = axes[1]
    both = pd.concat({"g": g, "i": i}, axis=1).dropna()
    ax.axvspan(-a.regime_band, a.regime_band, color=RULE, alpha=0.35, lw=0)
    ax.axhspan(-a.regime_band, a.regime_band, color=RULE, alpha=0.35, lw=0)
    ax.scatter(both["g"], both["i"], s=4, color=SLATE, alpha=0.6, lw=0)
    ax.scatter(both["g"].iloc[-1:], both["i"].iloc[-1:], s=22, color=BRICK, zorder=5)
    ax.set_xlabel("$z_g$")
    ax.set_ylabel(r"$z_\pi$")
    ax.set_xlim(-3.2, 3.2)
    ax.set_ylim(-3.2, 3.2)
    for (x, y, t) in ((2.0, 2.7, "accelerating,\nrising"), (-2.0, 2.7, "slowing,\nrising"),
                      (2.0, -2.8, "accelerating,\nfalling"), (-2.0, -2.8, "slowing,\nfalling")):
        ax.text(x, y, t, fontsize=5.4, ha="center", va="center", color=MUTED)
    fig.tight_layout(w_pad=0.8)
    save(fig, "rv-macro")


def rv_distribution(r: dict) -> None:
    pick = [("jp_vs_us_eq", "value"), ("duration", "trend"), ("us_eq_vs_tips", "value")]
    by = {v["id"]: v for v in r["views"]}
    fig, axes = plt.subplots(1, 3, figsize=(6.6, 2.0))
    for ax, (vid, sig) in zip(axes, pick):
        s = (by.get(vid, {}).get("signals") or {}).get(sig) or {}
        d = s.get("dist")
        if not d:
            ax.axis("off")
            continue
        edges = np.linspace(d["lo"], d["hi"], len(d["counts"]) + 1)
        ax.bar(edges[:-1], d["counts"], width=np.diff(edges), align="edge", color=NAVY,
               alpha=0.7, lw=0)
        ax.axvspan(d["lo"], d["p025"], color=RULE, alpha=0.5, lw=0)
        ax.axvspan(d["p975"], d["hi"], color=RULE, alpha=0.5, lw=0)
        ax.axvline(d["current"], color=BRICK, lw=1.2)
        ax.set_title(f"{by[vid]['label'].split(',')[0]}: {sig}\npct {d['pct']:.0%}, n={d['n']}",
                     fontsize=6.6)
        ax.tick_params(labelsize=6)
        if s.get("unit") == "pct" or sig in ("value", "carry"):
            ax.xaxis.set_major_formatter(PCT1)
    fig.tight_layout(w_pad=0.5)
    save(fig, "rv-distribution")


def rv_credit(r: dict) -> None:
    c = r.get("credit")
    if not c:
        return
    pd_grid = np.linspace(0, 0.08, 200)
    fig, ax = plt.subplots(figsize=(6.6, 2.3))
    lgd = c["hy"]["lgd"]
    ax.plot(pd_grid, pd_grid * lgd, color=BRICK, lw=1.1, label=r"expected loss $PD\times LGD$")
    ax.axhline(c["hy_oas"], color=NAVY, lw=1.1, label=f"HY OAS {c['hy_oas']:.2%}")
    ax.axvline(c["hy"]["pd_star"], color=NAVY, lw=0.6, ls=":")
    ax.axvline(c["hy"]["pd"], color=MOSS, lw=0.8, ls="--", label=f"baseline PD {c['hy']['pd']:.1%}")
    ax.axvline(c["hy_low_pd"]["pd"], color=OCHRE, lw=0.8, ls="--", label=f"low PD {c['hy_low_pd']['pd']:.1%}")
    ax.annotate(f"$PD^*$ = {c['hy']['pd_star']:.1%}", (c["hy"]["pd_star"], c["hy_oas"] * 0.35),
                fontsize=6.6, xytext=(4, 0), textcoords="offset points")
    ax.xaxis.set_major_formatter(PCT)
    ax.yaxis.set_major_formatter(PCT1)
    ax.set_xlabel("annual default rate")
    ax.set_ylabel("per year")
    ax.legend(fontsize=6.4, loc="upper left")
    save(fig, "rv-credit")


# ===========================================================================
# data
# ===========================================================================

def data_coverage() -> None:
    rows = []
    def add(label, group, sql, params=None):
        r = query(sql, params)
        if r and r[0][0] is not None:
            rows.append((label, group, pd.Timestamp(r[0][0]), pd.Timestamp(r[0][1]), int(r[0][2])))
    add("warehouse cross-asset", "fact_input_return",
        "SELECT min(date), max(date), count(*) FROM fact_input_return WHERE source = 'warehouse'")
    add("Yahoo Finance", "fact_input_return",
        "SELECT min(date), max(date), count(*) FROM fact_input_return WHERE source = 'yahoo'")
    for p, lab in (("FRED", "FRED / ALFRED"), ("ECB", "ECB curves, DFR"), ("MOF_JP", "MoF JGB curve"),
                   ("BOJ", "BoJ policy rate"), ("NYFED", "NY Fed ACM")):
        add(lab, "fact_input_level",
            "SELECT min(date), max(date), count(*) FROM fact_input_level "
            "WHERE split_part(series_id, ':', 1) = %s AND date >= '1990-01-01'", (p,))
    add("warehouse FX", "fact_input_fx", "SELECT min(date), max(date), count(*) FROM fact_input_fx")
    add("Fama-French / AQR (from 1926)", "fact_reference_factor",
        "SELECT min(date), max(date), count(*) FROM fact_reference_factor WHERE date >= '1990-01-01'")
    add("factor panel", "fact_factor_return",
        "SELECT min(date), max(date), count(*) FROM fact_factor_return")
    add("Shiller (from 1871)", "fact_shiller_us",
        "SELECT greatest(min(month), '1990-01-01'), max(month), count(*) FROM fact_shiller_us")
    add("Barclays CAPE (from 1981)", "fact_cape_country",
        "SELECT greatest(min(month), '1990-01-01'), max(month), count(*) FROM fact_cape_country "
        "WHERE source = 'barclays'")
    add("JST R6 (from 1870)", "fact_macrohistory",
        "SELECT make_date(greatest(min(year), 1990), 1, 1), make_date(max(year), 12, 31), count(*) "
        "FROM fact_macrohistory")
    colours = {"fact_input_return": NAVY, "fact_input_level": MOSS, "fact_input_fx": SLATE,
               "fact_reference_factor": OCHRE, "fact_factor_return": BRICK,
               "fact_shiller_us": MUTED, "fact_cape_country": MUTED, "fact_macrohistory": MUTED}
    fig, ax = plt.subplots(figsize=(6.6, 3.2))
    for i, (lab, grp, a, b, n) in enumerate(rows):
        ax.barh(i, (b - a).days, left=a, height=0.6, color=colours[grp], lw=0)
        ax.text(b + pd.Timedelta(days=120), i, f"{n:,} rows  · {grp}", va="center", fontsize=6.2,
                color=INK)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in rows], fontsize=7)
    ax.invert_yaxis()
    ax.set_xlim(pd.Timestamp("1990-01-01"), pd.Timestamp("2044-06-30"))
    ax.set_xticks([pd.Timestamp(f"{y}-01-01") for y in range(1990, 2031, 5)])
    ax.set_xticklabels([str(y) for y in range(1990, 2031, 5)])
    save(fig, "data-coverage")


# ===========================================================================

GROUPS = {
    "risk": lambda: [risk_factor_panels(), risk_corr_heatmaps(), risk_forecast(), risk_betas(),
                     risk_reversion(), risk_standardised()],
    "returns": lambda: (lambda f: [ret_blocks(f), ret_cape(), ret_track(), ret_frontier(f),
                                   ret_vectors(f)])(latest_forecast()),
    "rv": lambda: (lambda r: [rv_scorecard(r), rv_history(r), rv_ecy_macro(), rv_distribution(r),
                              rv_credit(r)])(latest_rv()),
    "data": lambda: [data_coverage()],
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("groups", nargs="*", help=f"any of {', '.join(GROUPS)}; all by default")
    args = ap.parse_args()
    unknown = sorted(set(args.groups) - set(GROUPS))
    if unknown:
        ap.error(f"unknown groups: {unknown}")
    for g in args.groups or GROUPS:
        print(g)
        GROUPS[g]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
