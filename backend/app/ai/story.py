"""The AI story of a relative-value run: a macro-strategy note around the most
pronounced signals, written by DeepSeek and held to the numbers it was given.

The summary (summarise.py) reads the scorecard view by view. The story is the
note a strategist writes on top of it for an investment committee: punchlines
first, then the macro environment the views were scored in, the views whose
signals stand out and how to act on them, what the whole set means for a
multi-asset portfolio, and a quantitative appendix.

The division of labour is the summary's. Code decides:

  * which signals are pronounced (`facts`): the views with the largest composite
    scores, every single signal beyond +-NOTABLE_Z, the views whose value and
    trend point opposite ways, the macro indicators at the edge of their range
    since 2000 or moving unusually fast, and the co-movements between a view's
    inputs and the macro indicators that clear their noise band;
  * what a view's stance means for a trade this month (`pipeline_action`):
    establish, add, trim, hold or no position, from the stance and the no-trade
    band, at the pipeline's target tilt;
  * what the tilts add up to (`exposures`). The scorecard sizes each view on its
    own, but a pair's short leg sits at the volatility-neutral weight, and three
    views are short US equities, so their sum is a fund-level position no single
    view shows. The tracking error is given twice - views independent (the
    scorecard's figure) and perfectly correlated - which brackets the true one.

The model writes the prose: the title, the punchlines, the environment, each
lead view's story and how to act on it within the pipeline's action, the
portfolio implications and the quant notes. Its recommendations implement the
pipeline's actions; it may say how (funding leg, currency hedge, staging, what
to watch) and is told never to reverse or enlarge one.

Numbers are checked as in summarise.py: every number in the reply is looked up
in the payload, a reply quoting one that is not there is sent back once with the
offending numbers named, and refused if the second still has one. Barclays'
CAPE levels stay out of the payload; their percentiles go in.

The reply's shape is checked before its numbers. JSON mode does not hold
deepseek-chat to valid JSON: about one reply in thirteen came back on a single
line with the object that held the regions never closed, so everything after it
nested inside and the reply ended one brace short. The reply is therefore asked
for flat (no list of objects inside an object) and indented, every section is
required, and a reply that does not parse or lacks a section is drawn again from
DATA with a note on what went wrong - never sent back, since shown its own
broken reply the model writes the same structure again.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date

from backend.app.ai import providers
from backend.app.ai import summarise as sm

MAX_TOKENS = 8000         # deepseek-chat's ceiling; replies run 2,600-3,800 tokens
TEMPERATURE = 0.1
TIMEOUT = 300.0           # a long JSON answer from deepseek-chat takes one to two minutes
MAX_CALLS = 3             # a reply that does not parse is drawn again, beside the numbers' one send-back

LEAD_VIEWS = 4            # at most this many views carry a story
NOTABLE_Z = 1.0           # a single signal beyond this is pronounced
CONFLICT_Z = 0.5          # value and trend each beyond this, with opposite signs
EXTREME_PCT = 0.10        # an indicator in the top or bottom decile of its span
CHANGE_Z = 1.5            # a twelve-month change this many standard deviations from its norm
MIN_CHANGES = 36          # twelve-month changes needed before their spread means anything
STALE_MONTHS = 3          # a release older than this, against the run's month, is flagged
MAX_NOTABLE_MACRO = 14
MAX_LINKS = 3             # co-movements kept per lead view
MECHANICAL_RHO = 0.95     # a correlation this close to one is the same series, not a link

SIGNALS = ("value", "carry", "trend", "macro")
REGIONS = {"us": "United States", "eu": "Euro area", "jp": "Japan", "em": "Emerging markets"}

FUNDS = {
    "SPY": ("US equities", "equities"), "VGK": ("European equities", "equities"),
    "EWJ": ("Japanese equities", "equities"), "EEM": ("EM equities", "equities"),
    "VNQ": ("US REITs", "real assets"),
    "IEF": ("US Treasuries 7-10y", "government bonds"), "TLT": ("US Treasuries 20y+", "government bonds"),
    "AGG": ("US aggregate bonds", "government bonds"), "BNDX": ("Global bonds, hedged", "government bonds"),
    "TIP": ("US TIPS", "government bonds"),
    "HYG": ("US high yield", "credit"), "LQD": ("US investment grade", "credit"),
    "EMB": ("EM dollar bonds", "credit"),
    "DBC": ("Commodities", "real assets"), "GLD": ("Gold", "real assets"),
    "FXE": ("Euro (currency hedge)", "currency"), "FXY": ("Yen (currency hedge)", "currency"),
}
BUCKETS = ("equities", "government bonds", "credit", "real assets")


class StoryError(RuntimeError):
    """The model's answer could not be used. `unverified` lists numbers it
    quoted that are not in the data, when that was the reason."""

    def __init__(self, message: str, unverified: list[str] | None = None):
        super().__init__(message)
        self.unverified = unverified or []


def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


# ---------------------------------------------------------------------------
# what code decides
# ---------------------------------------------------------------------------

def pipeline_action(view: dict, assumptions: dict) -> dict:
    """What the stance and the no-trade band mean for a trade this month.

    verb: "establish" (a view with no score last month), "add" (the score moved
    beyond the band away from zero), "trim" (beyond the band towards zero),
    "hold" (inside the band: no rebalancing) or "none" (neutral, or no score)."""
    score, change, tilt = view.get("score"), view.get("change"), view.get("tilt")
    band = assumptions.get("no_trade", 0.25)
    neutral = assumptions.get("neutral", 0.25)
    stance = view.get("stance") or "n/a"
    if not _finite(score) or stance == "n/a":
        return {"verb": "none", "text": "no position: the view has no score this month"}
    if stance == "neutral":
        return {"verb": "none", "text": f"no position: the score {sm._z(score)} is inside "
                                        f"±{neutral:.2f}, so the stance is neutral"}
    legs = f"{view['long']} against {view['short'] or 'cash'}"
    target = f"target tilt {sm._pct(tilt, 2, signed=True)} on {legs}" if _finite(tilt) else legs
    if not _finite(change):
        verb = "establish" if view.get("act") else "hold"
        why = "a new view this month" if verb == "establish" else "no change to read"
    elif not view.get("act"):
        verb = "hold"
        why = (f"the score moved {sm._z(change)} this month, inside the ±{band:.2f} no-trade "
               f"band, so no rebalancing")
    elif _sign(change) == _sign(score):
        verb = "add"
        why = f"the score strengthened by {sm._z(change)}, beyond the ±{band:.2f} band"
    else:
        verb = "trim"
        why = f"the score weakened by {sm._z(change)}, beyond the ±{band:.2f} band"
    return {"verb": verb, "text": f"{verb}: {stance}; {why}; {target}"}


def exposures(run: dict) -> dict:
    """What the tilts add up to, fund by fund.

    A view's tilt a sits on its long leg; its short leg takes -a times the
    volatility-neutral weight, and a hedged long leg sells its currency for a.
    Cash funds whatever the funds do not net out."""
    lines: dict[str, dict] = {}

    def add(fund: str, w: float, view_id: str, role: str) -> None:
        if not _finite(w) or w == 0:
            return
        label, bucket = FUNDS.get(fund, (fund, "other"))
        e = lines.setdefault(fund, {"fund": fund, "label": label, "bucket": bucket,
                                    "weight": 0.0, "from": []})
        e["weight"] += w
        e["from"].append({"view": view_id, "role": role, "weight": w})

    shared: dict[str, list[str]] = {}
    for v in run.get("views", []):
        a = v.get("tilt")
        if not _finite(a) or a == 0:
            continue
        add(v["long"], a, v["id"], "long leg")
        if v.get("hedge"):
            add(v["hedge"], -a, v["id"], "currency hedge")
        if v.get("short"):
            add(v["short"], -a * (v.get("weight_short") or 0.0), v["id"], "short leg")
            shared.setdefault(v["short"], []).append(v["id"])

    funds = sorted(lines.values(), key=lambda e: -abs(e["weight"]))

    # Against the ten-year anchor: each fund's rank by expected excess return per
    # unit of risk, and how much of the gross active weight leans the anchor's
    # way - long a class above the median, short one below it. A class at the
    # median, or without an anchor, counts on neither side.
    classes = [c for c in run.get("classes", []) if _finite(c.get("per_risk"))]
    ranks = {c["fund"]: (i + 1, c["per_risk"]) for i, c in
             enumerate(sorted(classes, key=lambda c: -c["per_risk"]))}
    prs = sorted(c["per_risk"] for c in classes)
    median = (prs[len(prs) // 2] if len(prs) % 2 else (prs[len(prs) // 2 - 1] + prs[len(prs) // 2]) / 2) \
        if prs else None
    agree = against = 0.0
    for e in funds:
        rank = ranks.get(e["fund"])
        e["anchor_rank"], e["anchor_per_risk"] = (rank if rank else (None, None))
        e["anchor"] = None
        if rank is None or median is None or e["bucket"] == "currency" or rank[1] == median:
            continue
        e["anchor"] = "with" if (e["weight"] > 0) == (rank[1] > median) else "against"
        if e["anchor"] == "with":
            agree += abs(e["weight"])
        else:
            against += abs(e["weight"])

    buckets = {b: 0.0 for b in BUCKETS}
    for e in funds:
        if e["bucket"] in buckets:
            buckets[e["bucket"]] += e["weight"]
    invested = sum(e["weight"] for e in funds if e["bucket"] != "currency")
    te = [abs(v["te"]) for v in run.get("views", []) if _finite(v.get("te"))]
    sizing = run.get("sizing") or {}
    te_total, budget = sizing.get("te_total"), sizing.get("te_budget")
    return {
        "funds": funds,
        "buckets": [{"bucket": b, "weight": w} for b, w in buckets.items()],
        "cash": -invested,
        "gross": sum(abs(e["weight"]) for e in funds if e["bucket"] != "currency"),
        "te_independent": te_total,
        "te_correlated": sum(te) if te else None,
        "te_budget": budget,
        "budget_used": te_total / budget if _finite(te_total) and _finite(budget) and budget else None,
        "scale": sizing.get("scale"),
        "shared_legs": [{"fund": f, "label": FUNDS.get(f, (f, ""))[0], "views": ids}
                        for f, ids in shared.items() if len(ids) >= 2],
        "anchor_classes": len(classes),
        "anchor_median_per_risk": median,
        "with_anchor": agree / (agree + against) if agree + against > 0 else None,
    }


def _signals(v: dict) -> dict:
    """Each signal's z, percentile and measure. None for a signal the view does
    not have; z None for one it has but could not score this month (a valuation
    series that stopped more than two months before the run)."""
    out = {}
    for k in SIGNALS:
        s = (v.get("signals") or {}).get(k)
        out[k] = None if not s else {
            "z": s["z"] if _finite(s.get("z")) else None, "pct": s.get("pct"),
            "measure": s.get("label"), "as_of": s.get("as_of")}
    return out


def _unscored(signals: dict) -> list[str]:
    out = []
    for k, s in signals.items():
        if s is None:
            out.append(f"{k}: this view has no {k} measure")
        elif s["z"] is None:
            out.append(f"{k}: not scored this month; its data end {s['as_of']}" if s.get("as_of")
                       else f"{k}: not scored this month")
    return out


def _change_z(values: list, chg: float | None) -> float | None:
    """How unusual the latest twelve-month change is against the span's
    twelve-month changes, in standard deviations from their mean."""
    if not _finite(chg):
        return None
    d = [b - a for a, b in zip(values[:-12], values[12:]) if _finite(a) and _finite(b)]
    if len(d) < MIN_CHANGES:
        return None
    m = sum(d) / len(d)
    sd = math.sqrt(sum((x - m) ** 2 for x in d) / (len(d) - 1))
    return (chg - m) / sd if sd > 0 else None


def _months(a: str, b: str) -> int:
    x, y = date.fromisoformat(a[:10]), date.fromisoformat(b[:10])
    return (y.year - x.year) * 12 + y.month - x.month


def macro_facts(run: dict) -> dict:
    """Every indicator of the run's macro history where it stands now, and the
    ones that stand out: in the top or bottom decile of the span, or a
    twelve-month change beyond CHANGE_Z standard deviations."""
    mh = run.get("macro_history") or {}
    end = mh.get("end") or run.get("data_as_of")
    start_year = (mh.get("start") or "2000")[:4]
    rows = []
    for var in mh.get("variables", []):
        now = var.get("now")
        if not now:
            continue
        lag = _months(now["as_of"], end) if end else 0
        row = {"id": var["id"], "region": var.get("region", "us"), "theme": var["theme"],
               "label": var["label"], "short": var.get("short"), "unit": var["unit"],
               "reading": var.get("reading"), "licence": var.get("licence"),
               "value": now["value"], "as_of": now["as_of"], "chg_3m": now.get("chg_3m"),
               "chg_12m": now.get("chg_12m"), "pct": now.get("pct"), "mean": now.get("mean"),
               "chg_z": _change_z(var.get("values") or [], now.get("chg_12m")),
               "lag_months": lag, "stale": lag > STALE_MONTHS}
        why = []
        p = row["pct"]
        if _finite(p) and p >= 1 - EXTREME_PCT:
            why.append(f"top decile since {start_year}")
        elif _finite(p) and p <= EXTREME_PCT:
            why.append(f"bottom decile since {start_year}")
        if _finite(row["chg_z"]) and abs(row["chg_z"]) >= CHANGE_Z:
            why.append("unusual 12-month change")
        row["why"] = why
        rows.append(row)

    def strength(r):
        p = abs(r["pct"] - 0.5) * 2 if _finite(r["pct"]) else 0.0
        c = min(abs(r["chg_z"]) / 3, 1.0) if _finite(r["chg_z"]) else 0.0
        return max(p, c)

    notable = sorted((r for r in rows if r["why"]), key=strength, reverse=True)[:MAX_NOTABLE_MACRO]
    return {"start": mh.get("start"), "end": end, "indicators": rows,
            "notable": [r["id"] for r in notable], "gaps": mh.get("gaps") or [],
            "missing": mh.get("missing") or []}


def macro_links(run: dict, view_ids: list[str]) -> dict[str, list[dict]]:
    """The co-movements of each view's value and carry inputs with the macro
    indicators that clear the band of backend/core/macro.py, strongest against
    their band first. A correlation near one is the same series on both sides
    (a term premium against the term premium) and is left out."""
    mh = run.get("macro_history") or {}
    cm = mh.get("comovement") or {}
    rows = cm.get("rows") or []
    tables = cm.get("regions") or ({"us": {"cols": cm["cols"], "levels": cm["levels"],
                                           "changes": cm["changes"]}} if cm.get("cols") else {})
    labels = {v["id"]: v["label"] for v in mh.get("variables", [])}
    out: dict[str, list[dict]] = {}
    for vid in view_ids:
        found = []
        for i, r in enumerate(rows):
            if r.get("view") != vid:
                continue
            for region, t in tables.items():
                for mode in ("changes", "levels"):
                    tab = t.get(mode) or {}
                    try:
                        rho_row, band_row = tab["rho"][i], tab["band"][i]
                        neff_row = tab.get("n_eff", [[]] * (i + 1))[i]
                    except (KeyError, IndexError, TypeError):
                        continue
                    for j, col in enumerate(t.get("cols") or []):
                        rho, band = rho_row[j], band_row[j]
                        if not (_finite(rho) and _finite(band)) or abs(rho) <= band:
                            continue
                        if abs(rho) >= MECHANICAL_RHO:
                            continue
                        found.append({"signal": r["signal"], "variable": col,
                                      "label": labels.get(col, col), "region": region, "mode": mode,
                                      "rho": rho, "band": band,
                                      "n_eff": neff_row[j] if j < len(neff_row or []) else None})
        found.sort(key=lambda x: -abs(x["rho"]) / x["band"])
        out[vid] = found[:MAX_LINKS]
    return out


def facts(run: dict) -> dict:
    """Everything the story is built around, computed from the run: the page
    shows these beside the model's prose, and the payload formats them."""
    a = run.get("assumptions") or {}
    neutral = a.get("neutral", 0.25)
    scored = [v for v in run.get("views", []) if _finite(v.get("score"))]
    ranked = sorted(scored, key=lambda v: -abs(v["score"]))
    lead = [v for v in ranked if abs(v["score"]) >= neutral][:LEAD_VIEWS] or ranked[:2]
    links = macro_links(run, [v["id"] for v in lead])

    notable = []
    conflicts = []
    for v in run.get("views", []):
        sig = _signals(v)
        for k, s in sig.items():
            if s and s["z"] is not None and abs(s["z"]) >= NOTABLE_Z:
                notable.append({"view": v["id"], "label": v["label"], "signal": k, **s})
        val, tr = sig["value"], sig["trend"]
        if val and tr and val["z"] is not None and tr["z"] is not None \
                and abs(val["z"]) >= CONFLICT_Z and abs(tr["z"]) >= CONFLICT_Z \
                and _sign(val["z"]) != _sign(tr["z"]):
            conflicts.append({"view": v["id"], "label": v["label"],
                              "value_z": val["z"], "trend_z": tr["z"]})
    notable.sort(key=lambda s: -abs(s["z"]))

    def lead_row(v):
        anchor = v.get("anchor") or {}
        return {"id": v["id"], "label": v["label"], "long": v["long"], "short": v.get("short"),
                "hedge": v.get("hedge"), "stance": v["stance"], "score": v["score"],
                "change": v.get("change"), "act": bool(v.get("act")), "tilt": v.get("tilt"),
                "te": v.get("te"), "anchor_excess": anchor.get("pair_excess"),
                "anchor_per_risk": anchor.get("per_risk"), "signals": _signals(v),
                "action": pipeline_action(v, a), "links": links.get(v["id"], [])}

    macro = run.get("macro") or {}
    return {
        "lead": [lead_row(v) for v in lead],
        "notable_signals": notable,
        "conflicts": conflicts,
        "exposures": exposures(run),
        "macro": macro_facts(run),
        "regime": macro.get("regime") if isinstance(macro.get("regime"), dict) else None,
    }


# ---------------------------------------------------------------------------
# the payload: the facts as the page prints them
# ---------------------------------------------------------------------------

def _pct_digits(row: dict) -> int:
    return 2 if row["theme"] == "rates" or row["id"] in ("hy_oas", "breakeven_10y") else 1


def _level(x, row: dict) -> str | None:
    if not _finite(x):
        return None
    if row["unit"] == "pct":
        return f"{x * 100:.{_pct_digits(row)}f}%"
    if row["unit"] == "z":
        return sm._z(x)
    if row["unit"] == "x":
        return f"{x:.1f}x"
    return f"{x:.{1 if row['id'] == 'vix' else 2}f}"


def _change(x, row: dict) -> str | None:
    if not _finite(x):
        return None
    if row["unit"] == "pct":
        return f"{x * 100:+.{_pct_digits(row)}f} pp"
    if row["unit"] == "x":
        return f"{x:+.1f}"
    return f"{x:+.{1 if row['id'] == 'vix' else 2}f}"


def _indicator(row: dict, start_year: str) -> dict:
    """One indicator for the model. A Barclays level, and its changes, stay out."""
    licensed = row.get("licence") == "barclays"
    item = {
        "indicator": row["label"],
        "value": None if licensed else _level(row["value"], row),
        "month": row["as_of"][:7],
        "chg_3m": None if licensed else _change(row["chg_3m"], row),
        "chg_12m": None if licensed else _change(row["chg_12m"], row),
        f"percentile_since_{start_year}": sm._ordinal(row["pct"]),
        "chg_12m_z": None if licensed else sm._z(row["chg_z"]),
        "reading": row.get("reading"),
        "lag_months": str(row["lag_months"]) if row["stale"] else None,
    }
    return {k: x for k, x in item.items() if x is not None}


def _gains_when(view: dict) -> str | None:
    """Which way the view's position makes money, in words, so the model need
    not work out the sign of an underweight against a pair."""
    tilt, score = view.get("tilt"), view.get("score")
    side = tilt if _finite(tilt) and tilt != 0 else score
    if not _finite(side) or side == 0:
        return None
    long = f"{view['long']} (currency hedged)" if view.get("hedge") else view["long"]
    against = view.get("short") or "cash"
    return f"gains when {long} {'outperforms' if side > 0 else 'underperforms'} {against}"


def _fund_gains_when(x: dict) -> str:
    if x["bucket"] == "currency":
        return "currency hedge of a long leg: offsets that currency's moves against the dollar"
    return f"gains when {x['label']} {'rise' if x['weight'] > 0 else 'fall'} against cash"


def _regime_text(macro: dict) -> dict:
    """The scorecard's regime, each axis spelled out against its band, so a
    steady axis is never read as above or below it."""
    r = macro.get("regime") if isinstance(macro.get("regime"), dict) else None
    band = r["band"] if r and _finite(r.get("band")) else None

    def axis(key: str) -> str | None:
        z = (macro.get(key) or {}).get("z")
        if not _finite(z):
            return None
        if band is None or r is None:
            return f"z {sm._z(z)}"
        if abs(z) < band:
            return f"{r[key]}: z {sm._z(z)} is inside the ±{band:.2f} band"
        return f"{r[key]}: z {sm._z(z)} is {'above' if z > 0 else 'below'} {sm._z(band if z > 0 else -band)}"

    vix = macro.get("vix") or {}
    out = {"regime": r.get("label") if r else None,
           "growth_momentum": axis("growth"), "inflation_momentum": axis("inflation"),
           "vix": None if not _finite(vix.get("level")) else f"{vix['level']:.1f}",
           "vix_z": sm._z(vix.get("z"))}
    return {k: x for k, x in out.items() if x is not None}


def _link(x: dict) -> str:
    mode = "12-month changes" if x["mode"] == "changes" else "levels"
    return (f"{x['signal']} with {REGIONS.get(x['region'], x['region'])} {x['label']}: "
            f"rho {x['rho']:+.2f} in {mode}, noise band ±{x['band']:.2f}")


def payload(run: dict, f: dict | None = None) -> dict:
    """What the model is shown: the summary's extract of the run, with the lead
    views, the portfolio arithmetic and the macro environment added, every figure
    formatted as the page prints it."""
    f = f or facts(run)
    base = sm.payload(run)
    by_id = {v["id"]: v for v in base["views"]}
    lead_ids = [v["id"] for v in f["lead"]]

    lead = []
    for lv in f["lead"]:
        item = dict(by_id.get(lv["id"], {"id": lv["id"], "label": lv["label"]}))
        item["tilt"] = sm._pct(lv["tilt"], 2, signed=True)
        item["position"] = _gains_when(lv)
        item["action"] = lv["action"]["verb"]
        item["pipeline_action"] = lv["action"]["text"]
        if unscored := _unscored(lv["signals"]):
            item["signals_not_in_score"] = unscored
        if lv["links"]:
            item["macro_links"] = [_link(x) for x in lv["links"]]
        lead.append({k: x for k, x in item.items() if x is not None})
    raw_views = {v["id"]: v for v in run.get("views", [])}
    assumptions = run.get("assumptions") or {}
    others = []
    for v in base["views"]:
        if v["id"] in lead_ids:
            continue
        item = {k: v[k] for k in ("id", "label", "stance", "score", "band") if v.get(k) is not None}
        rv_ = raw_views.get(v["id"], {})
        if _finite(rv_.get("tilt")):
            item["tilt"] = sm._pct(rv_["tilt"], 2, signed=True)
        if rv_:
            action = pipeline_action(rv_, assumptions)
            item["action"], item["pipeline_action"] = action["verb"], action["text"]
            if action["verb"] != "none" and (gw := _gains_when(rv_)):
                item["position"] = gw
        others.append(item)

    e = f["exposures"]
    n_cls = e.get("anchor_classes")

    def weight_row(x):
        row = {"fund": x["fund"], "name": x["label"], "net": sm._pct(x["weight"], 2, signed=True),
               "position": _fund_gains_when(x),
               "from": [f"{c['view']} ({c['role']}) {sm._pct(c['weight'], 2, signed=True)}"
                        for c in x["from"]]}
        if x.get("anchor_rank"):
            row["ten_year_rank"] = f"{x['anchor_rank']} of {n_cls}"
            row["ten_year_per_risk"] = sm._z(x["anchor_per_risk"])
        if x.get("anchor"):
            row["leans"] = f"{x['anchor']} the ten-year anchor"
        return row

    portfolio = {
        "net_active_weights": [weight_row(x) for x in e["funds"] if abs(x["weight"]) >= 5e-5],
        "net_by_bucket": {b["bucket"]: sm._pct(b["weight"], 2, signed=True) for b in e["buckets"]},
        "cash_funding": sm._pct(e["cash"], 2, signed=True),
        "gross_active": sm._pct(e["gross"], 2),
        "short_leg_of_several_views": [f"{s['fund']} ({s['label']}): " + ", ".join(s["views"])
                                       for s in e["shared_legs"]],
        "tracking_error_views_independent": sm._pct(e["te_independent"], 2),
        "tracking_error_views_perfectly_correlated": sm._pct(e["te_correlated"], 2),
        "tracking_error_budget": sm._pct(e["te_budget"], 1),
        "share_of_budget_used": sm._pct(e["budget_used"], 0),
        "share_of_gross_weight_leaning_with_ten_year_anchor": sm._pct(e.get("with_anchor"), 0),
        "ten_year_anchor_median_per_risk": sm._z(e.get("anchor_median_per_risk")),
    }

    m = f["macro"]
    start_year = (m.get("start") or "2000")[:4]
    rows = {r["id"]: r for r in m["indicators"]}
    environment: dict[str, dict] = {}
    for r in m["indicators"]:
        reg = environment.setdefault(r["region"], {"region": REGIONS.get(r["region"], r["region"])})
        reg.setdefault(r["theme"], []).append(_indicator(r, start_year))
    notable_macro = []
    for i in m["notable"]:
        r = rows[i]
        notable_macro.append({"region": REGIONS.get(r["region"], r["region"]), "indicator": r["label"],
                              "why": ", ".join(r["why"]),
                              **{k: x for k, x in _indicator(r, start_year).items()
                                 if k not in ("indicator", "reading")}})

    def signal_row(s):
        return {"view": s["view"], "signal": s["signal"], "z": sm._z(s["z"]),
                **({"percentile": sm._ordinal(s["pct"])} if _finite(s.get("pct")) else {}),
                **({"measure": s["measure"]} if s.get("measure") else {})}

    return {
        "data_as_of": base["data_as_of"],
        "ten_year_anchor_run": base["ten_year_anchor_run"],
        "macro": _regime_text(run.get("macro") or {}),
        "lead_views": lead,
        "other_views": others,
        "notable_signals": [signal_row(s) for s in f["notable_signals"]],
        "value_trend_conflicts": [{"view": c["view"], "value_z": sm._z(c["value_z"]),
                                   "trend_z": sm._z(c["trend_z"])} for c in f["conflicts"]],
        "portfolio": portfolio,
        "ten_year_anchor": {"most_attractive": base["most_attractive_10y"],
                            "least_attractive": base["least_attractive_10y"]},
        "credit": base["credit"],
        "macro_environment": {"span_from": m.get("start"), "through": m.get("end"),
                              "regions": list(environment.values())},
        "macro_notable": notable_macro,
        "data_gaps": [g["note"] for g in m["gaps"]],
        "caveats": base["caveats"],
    }


# ---------------------------------------------------------------------------
# the prompt
# ---------------------------------------------------------------------------

SYSTEM = """\
You write the AI story on the Relative Value & Timing page of a multi-asset
factor terminal: a short macro-strategy note that an investment committee of
economists and professional investors reads before it sets the month's tilts.

You are given DATA, a JSON object computed by the terminal's pipeline:
- lead_views: the views with the most pronounced composite scores. Each has its
  four standardised signals (value, carry, trend, macro; z-scores clipped at
  +-3, positive when they favour the long leg), the stance the pipeline
  assigned, the month's change in the score against the no-trade band, the
  target tilt, the ten-year building-block anchor, pipeline_action (what the
  stance and the band mean for a trade this month), macro_links (macro
  indicators the view's value or carry input has moved with) and, where it
  applies, signals_not_in_score: signals the view lacks or could not score
  this month, so its composite rests on the others.
- other_views: the rest of the scorecard, briefly, each with its own
  pipeline_action.
- notable_signals and value_trend_conflicts: single signals beyond +-1, and
  views whose value and trend point opposite ways.
- portfolio: what the tilts add up to - the net active weight per fund (a pair's
  short leg sits at its volatility-neutral weight, so several views can load on
  the same fund) and per bucket, the cash that funds them, the funds that are
  the short leg of several views, and the tracking error two ways: views
  independent (the scorecard's figure) and perfectly correlated (an upper bound).
  Each fund also carries its ten-year rank by excess return per unit of risk
  and whether its net weight leans with or against the ten-year anchor (long a
  class above the median, short one below it); the share of the gross active
  weight that leans with the anchor sums this up.
- ten_year_anchor and credit: the classes with the most and least ten-year
  excess return per unit of risk, and the credit break-even arithmetic.
- macro: the scorecard's own regime proxy - growth from the change in financial
  conditions (Chicago Fed NFCI), inflation from the change in the 10-year
  breakeven: market momentum, not releases.
- macro_environment: inflation, growth, financial conditions, rates and equity
  indicators for the United States, the euro area, Japan and emerging markets,
  each with its latest value, the month it describes, its 3- and 12-month
  change, its percentile since the span start and how unusual the 12-month
  change is (chg_12m_z, in standard deviations). macro_notable lists the
  indicators at the edge of their range or moving unusually fast.
- data_gaps and caveats.

THE NUMERIC CONTRACT - this matters more than anything else below
- Quote figures exactly as they appear in DATA, character for character,
  including their units. Never compute, round, rescale, convert, net or combine
  numbers. If you want a figure DATA does not hold, say it in words.
- Every number you write is checked against DATA by a program. A story that
  contains a number not in DATA is discarded.

THE DECISION CONTRACT
- The stance, the target tilt and pipeline_action of every view are the
  pipeline's. A recommendation implements them. You may say how - which leg
  funds it, whether to hedge the currency, staging the entry, which release or
  level would argue for adding or cutting at the next review - but never the
  opposite direction, never a larger size, and never a trade for a view whose
  action is hold or none. Hold means keep the position and do not rebalance
  this month.
- Attribute views to the model ("the scorecard leans ...", "the composite
  is ..."). These are signals from a model, not forecasts: write as a strategist
  explaining a model's reading, not as one making a call of your own.
- macro_links are co-movements over the span that clear a noise band. Say a
  spread "has tended to move with" an indicator; never that the indicator
  drives or predicts it.
- Check the direction of every claim against the position before you write
  it. Every view and every net weight carries "position", saying when it gains:
  what makes it gain supports it, what works the other way pressures it. A
  short or an underweight gains when its leg falls.

THE MACRO READING
- Characterise the environment from macro_environment, region by region:
  inflation against its range, activity and labour, financial conditions, the
  policy rate and the curve, equity drawdowns and volatility.
- The releases (consumer prices, activity, labour, GDP) are revised figures
  dated by the month they describe. Say so when one is several months old
  (lag_months).
- The scorecard's regime is a market proxy. Describe it in DATA's words
  (macro.growth_momentum and macro.inflation_momentum): growth slowing, steady
  or accelerating; inflation falling, steady or rising; or "no clear regime".
  An axis inside its band is steady - never call it above or below the band.
  Never label the environment a recession, stagflation, reflation or
  goldilocks.
- Read an indicator with its "reading" where DATA gives one (a negative NFCI
  is looser than its long-run average, whatever its percentile since 2000). A
  curve with a positive value slopes upward; only a negative one is inverted.
- A hedged view has its currency hedged: a currency move reaches it only
  through the local economy, not through translation.

THE FOCUS
The portfolio is the point. Spend most of the words on what the valuations
(ten-year anchor), the views (tilts) and the macro environment together mean for
a multi-asset portfolio: where the tactical tilts agree or disagree with the
ten-year anchor, what the tilts net to once shared legs are added up, how much
of the risk budget they use, and which macro developments support them and
which argue against them.

WHAT TO WRITE - one JSON object with exactly these eight top-level keys, in
this order, indented two spaces with one key per line
- title: a headline for the story, at most twelve words, no numbers.
- punchlines: three to five strings, one sentence each, at most 25 words: the
  points a chief investment officer would repeat. At least one is about the
  portfolio as a whole and one about the macro backdrop.
- environment: a string, two or three sentences on the macro backdrop across
  regions.
- regions: [{"region": "us" | "eu" | "jp" | "em", "read": one or two
  sentences}] for every region in DATA.
- stories: one entry per lead view, in DATA's order, each with all four keys:
  {"id": ..., "story": two or three sentences on the macro story behind the
  signal - which signals drive it and how the environment supports or
  contradicts it, "action": one or two sentences on how to act, consistent with
  pipeline_action, "watch": one sentence on what would change the reading}.
- portfolio: {"thesis": two or three sentences, the portfolio implication in
  brief; "valuation": two or three sentences on the ten-year anchor against the
  tilts; "positioning": two or three sentences on the net exposures, the shared
  legs and the risk budget; "macro_fit": two or three sentences on how the
  macro environment supports or challenges the positioning; "actions": a JSON
  array of three to five strings, each a single imperative sentence a
  portfolio manager can act on}.
- quant: {"signals": three or four sentences for a quantitative reader on the
  signal decomposition - which z-scores, percentiles and conflicts drive the
  composites; "macro": three or four sentences on the indicator readings, their
  percentiles and the unusual changes; "links": one to three sentences on the
  co-movement evidence and its limits; "limits": one to three sentences on what
  the numbers cannot tell}.
- risks: two to four strings, one sentence each: what would change the story.

Plain English for an economist: precise and unhyped, no marketing language. No
markdown, no headings, no bullet characters inside strings.\
"""


# ---------------------------------------------------------------------------
# validation and the call
# ---------------------------------------------------------------------------

_SENTENCE = re.compile(r"(?<=[.!?])(?<!e\.g\.)(?<!i\.e\.)\s+(?=[A-Z])")


def _items(x, n: int, limit: int) -> list[str]:
    """A list of short strings. A model that packs the list into one string of
    several sentences gets it split back into one item a sentence."""
    xs = x if isinstance(x, list) else ([x] if x else [])
    if len(xs) == 1 and isinstance(xs[0], str):
        xs = _SENTENCE.split(xs[0].strip())
    return [t for t in (sm._text(s, limit) for s in xs[:n]) if t]


def parse(content: str):
    """The reply as JSON, or a StoryError that says what is wrong with it in words
    the model can act on - the parser's "line 1 column 11326" is not."""
    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        if exc.pos >= len(content.rstrip()):
            raise StoryError("it is not valid JSON: it ends before every object and list "
                             "it opened is closed") from None
        near = re.sub(r"\s+", " ", content[max(0, exc.pos - 60):exc.pos + 20])
        raise StoryError(f"it is not valid JSON: {exc.msg} at character {exc.pos + 1} of "
                         f"{len(content)}, here: «{near}»") from None


PORTFOLIO_TEXTS = ("thesis", "valuation", "positioning", "macro_fit")
QUANT_TEXTS = ("signals", "macro", "links", "limits")


def validate(obj, lead_ids: list[str], regions: list[str]) -> dict:
    """The model's JSON in the page's shape: stories in the lead views' order,
    regions in the page's order, unknown ids dropped, every string capped.
    `regions` are those DATA describes; with none, any the reply reads are kept.

    Every section the page shows is required. A reply that parses but nests
    its sections in the wrong place - the shape a reply one brace short takes
    once the brace is supplied - is refused here, not shown with empty
    sections."""
    if not isinstance(obj, dict):
        raise StoryError("it is not a JSON object")
    # The reply's environment is a string beside a top-level "regions" list. The
    # nested {"overview", "regions"} an earlier prompt asked for is read too.
    env = obj.get("environment")
    if isinstance(env, dict):
        overview, region_list = env.get("overview"), env.get("regions")
    else:
        overview, region_list = env, obj.get("regions")
    reads = {r.get("region"): sm._text(r.get("read"), 640)
             for r in region_list or [] if isinstance(r, dict)}
    stories = {}
    for s in obj.get("stories") or []:
        if isinstance(s, dict) and s.get("id") in lead_ids:
            stories[s["id"]] = {"id": s["id"], "story": sm._text(s.get("story"), 900),
                                "action": sm._text(s.get("action"), 520),
                                "watch": sm._text(s.get("watch"), 340)}
    pf = obj.get("portfolio") if isinstance(obj.get("portfolio"), dict) else {}
    qt = obj.get("quant") if isinstance(obj.get("quant"), dict) else {}
    out = {
        "title": sm._text(obj.get("title"), 140),
        "punchlines": _items(obj.get("punchlines"), 5, 280),
        "environment": {"overview": sm._text(overview, 900),
                        "regions": [{"region": r, "read": reads[r]} for r in regions or REGIONS
                                    if reads.get(r)]},
        "stories": [stories[i] for i in lead_ids if i in stories and stories[i]["story"]],
        "portfolio": {k: sm._text(pf.get(k), 900) for k in PORTFOLIO_TEXTS}
                     | {"actions": _items(pf.get("actions"), 5, 340)},
        "quant": {k: sm._text(qt.get(k), 1200) for k in QUANT_TEXTS},
        "risks": _items(obj.get("risks"), 4, 300),
    }
    if missing := _missing(out, lead_ids, regions):
        raise StoryError("it lacks " + ", ".join(missing))
    return out


def _missing(story: dict, lead_ids: list[str], regions: list[str]) -> list[str]:
    """The sections of a validated story that are empty, named as the prompt names them."""
    out = []
    if not story["title"]:
        out.append("the title")
    if len(story["punchlines"]) < 2:
        out.append("at least two punchlines")
    if not story["environment"]["overview"]:
        out.append("the environment")
    have = {r["region"] for r in story["environment"]["regions"]}
    out += [f"the read of region {r}" for r in regions if r not in have]
    told = {s["id"]: s for s in story["stories"]}
    for i in lead_ids:
        if i not in told:
            out.append(f"the story of {i}")
        else:
            out += [f"the {k} of {i}" for k in ("action", "watch") if not told[i][k]]
    out += [f"portfolio.{k}" for k in PORTFOLIO_TEXTS if not story["portfolio"][k]]
    if not story["portfolio"]["actions"]:
        out.append("portfolio.actions")
    out += [f"quant.{k}" for k in QUANT_TEXTS if not story["quant"][k]]
    if not story["risks"]:
        out.append("the risks")
    return out


def _strings(x) -> list[str]:
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for k, v in x.items() if k not in ("id", "region") for s in _strings(v)]
    if isinstance(x, list):
        return [s for v in x for s in _strings(v)]
    return []


def unverified(story: dict, allowed: set[str]) -> list[str]:
    """The numbers in a story that the payload does not contain, in order."""
    seen: list[str] = []
    for text in _strings(story):
        for n in sm.numbers(text):
            if n not in allowed and n not in seen:
                seen.append(n)
    return seen


async def write(run: dict, model: str | None = None) -> dict:
    """Ask DeepSeek for the story of one run, check it, and return it with the
    facts it was built on and the usage.

    A reply that does not parse or lacks a section is drawn again from DATA, with
    a note on what was wrong; a reply quoting a number DATA does not hold is sent
    back once. Raises StoryError when the numbers fail twice or MAX_CALLS replies
    could not be used, and providers.LLMError when the call itself fails."""
    model = model or providers.DEFAULT_MODEL
    f = facts(run)
    data = payload(run, f)
    lead_ids = [v["id"] for v in f["lead"]]
    regions = [r for r in REGIONS if any(x["region"] == r for x in f["macro"]["indicators"])]
    allowed = sm.allowed_numbers(data)
    messages = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": "DATA\n```json\n"
                                    + json.dumps(data, indent=1, ensure_ascii=False) + "\n```"},
    ]
    usage = providers.Usage()
    problem, bad, invented = "", [], []
    after: list[dict] = []          # what follows DATA on the next call
    number_rounds = 0
    for attempt in range(1, MAX_CALLS + 1):
        content, finish, u = await providers.complete(messages + after, model=model,
                                                      max_tokens=MAX_TOKENS,
                                                      temperature=TEMPERATURE, timeout=TIMEOUT,
                                                      json_mode=True)
        usage.prompt_tokens += u.prompt_tokens
        usage.completion_tokens += u.completion_tokens
        usage.cached_tokens += u.cached_tokens
        content = providers.sanitize(content or "").strip()
        if not content:
            raise StoryError(
                "The model returned no text"
                + (" - it ran out of output budget, which the reasoning tiers do; set "
                   "DEEPSEEK_MODEL to a non-reasoning model." if finish == "length" else "."))
        if finish == "length":
            raise StoryError("The story ran past the output budget and was cut off; regenerate it.")
        try:
            story = validate(parse(content), lead_ids, regions)
        except StoryError as exc:
            # Drawn again, not sent back: shown its own reply one brace short and
            # told where the parser stopped, deepseek-chat wrote the same
            # structure six times in six. The note says what went wrong instead.
            problem, bad = f"The reply could not be used: {exc}.", []
            after = [{"role": "user", "content": _redraw_note(str(exc), invented)}]
            continue
        bad = unverified(story, allowed)
        if not bad:
            return {"content": story, "facts": f, "attempts": attempt, "model": model,
                    "payload_sha": sm.payload_sha(data),
                    "usage": {"prompt_tokens": usage.prompt_tokens,
                              "cached_tokens": usage.cached_tokens,
                              "completion_tokens": usage.completion_tokens}}
        problem = ("These numbers in the reply are not in DATA: " + ", ".join(bad)
                   + ". Every number must be quoted from DATA verbatim.")
        invented += [n for n in bad if n not in invented]
        number_rounds += 1
        if number_rounds == 2:
            break
        after = [{"role": "assistant", "content": content},
                 {"role": "user", "content": problem + " Write the JSON object again, quoting "
                  "only numbers that appear in DATA, or leaving them out."}]
    raise StoryError(f"Refused after {attempt} attempts. {problem}", bad)


def _redraw_note(problem: str, invented: list[str]) -> str:
    note = (f"An earlier reply to this DATA could not be used: {problem}. Write the whole "
            "JSON object again: the eight keys of WHAT TO WRITE at the top level, every one "
            "present, indented two spaces with one key per line, every object and list closed.")
    if invented:
        note += (" An earlier reply also quoted numbers that are not in DATA ("
                 + ", ".join(invented) + "); quote only numbers that appear in DATA.")
    return note


def sha(run: dict) -> str:
    """The hash of what the model would be shown for this run."""
    return sm.payload_sha(payload(run))
