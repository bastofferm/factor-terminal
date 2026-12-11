"""The AI story of a relative-value run: what code decides (the lead views, the
pipeline's action, the net exposures, the macro readings and links), the
payload the model sees, and the write-check-refuse loop against a scripted
provider.

The live call is marked like test_relative_value_summary.py's and skipped
unless FACTORS_LIVE_LLM=1 is set with a DeepSeek key.
"""

from __future__ import annotations

import json
import os

import pytest

from backend.app.ai import providers, story

A = {"neutral": 0.25, "strong": 0.75, "no_trade": 0.25}


def _view(vid, long, short, score, *, change=0.05, act=False, tilt=0.01, te=0.002, w_short=1.0,
          hedge=None, value=None, carry=None, trend=None, macro=None, stance=None, value_licence=None):
    def sig(z, **kw):
        return None if z is False else {"z": z, **kw}
    return {
        "id": vid, "label": vid.replace("_", " "), "long": long, "short": short, "hedge": hedge,
        "note": "",
        "signals": {
            "value": sig(value, pct=0.86, label="spread", raw=0.01, licence=value_licence,
                         as_of="2026-09-30", **({"from": "1981-12-31"})),
            "carry": sig(carry, pct=0.94),
            "trend": sig(trend, pct=0.6, ret=0.064, above_sma=True),
            "macro": sig(macro),
        },
        "score": score,
        "stance": stance or ("neutral" if abs(score) < 0.25 else
                             ("overweight" if score >= 0.75 else "lean overweight") if score > 0 else
                             ("underweight" if score <= -0.75 else "lean underweight")),
        "change": change, "act": act, "tilt": tilt, "te": te, "weight_short": w_short,
        "pair_vol": 0.1, "anchor": {"pair_excess": 0.05, "per_risk": 0.5},
    }


def _history() -> dict:
    """A macro history in backend/pipeline/macro.py's shape: three indicators,
    one view row with a correlation table."""
    months = [f"{2000 + i // 12}-{i % 12 + 1:02d}-28" for i in range(120)]
    ramp = [0.01 + 0.0001 * i for i in range(120)]
    return {
        "start": "2000-01-31", "end": "2026-12-31", "months": months,
        "variables": [
            {"id": "jp_call", "region": "jp", "theme": "rates", "label": "BOJ overnight call rate",
             "short": "Call rate", "unit": "pct", "reading": None, "licence": None,
             "values": ramp[:-1] + [0.03],
             "now": {"value": 0.0123, "as_of": "2026-10-31", "chg_3m": 0.0025, "chg_12m": 0.0075,
                     "pct": 1.0, "min": 0, "max": 0.0123, "mean": 0.002, "n": 300, "from": "2000-01-31"}},
            {"id": "jp_cpi_yoy", "region": "jp", "theme": "inflation", "label": "CPI inflation, y/y",
             "short": "CPI y/y", "unit": "pct", "reading": None, "licence": None, "values": ramp,
             "now": {"value": 0.0135, "as_of": "2026-04-30", "chg_3m": -0.0018, "chg_12m": -0.0218,
                     "pct": 0.5, "min": 0, "max": 0.04, "mean": 0.01, "n": 300, "from": "2000-01-31"}},
            {"id": "eu_cape", "region": "eu", "theme": "equity", "label": "CAPE, Europe", "short": "CAPE",
             "unit": "x", "reading": None, "licence": "barclays", "values": [20.0] * 120,
             "now": {"value": 22.34, "as_of": "2026-09-30", "chg_3m": -0.97, "chg_12m": 0.93,
                     "pct": 0.76, "min": 10, "max": 30, "mean": 20, "n": 300, "from": "2000-01-31"}},
        ],
        "comovement": {
            "rows": [{"view": "jp_vs_us_eq", "signal": "carry"}],
            "regions": {"jp": {"cols": ["jp_call", "jp_cpi_yoy", "eu_cape"],
                               "changes": {"rho": [[-0.55, 0.10, 0.99]], "band": [[0.30, 0.30, 0.30]],
                                           "n_eff": [[44.0, 44.0, 44.0]]},
                               "levels": {"rho": [[0.2, 0.1, 0.0]], "band": [[0.8, 0.8, 0.8]],
                                          "n_eff": [[6.0, 6.0, 6.0]]}}},
        },
        "gaps": [{"region": "em", "theme": "inflation", "note": "No current source for EM consumer prices."}],
        "missing": [],
    }


def _run() -> dict:
    return {
        "run_id": "abc", "data_as_of": "2026-12-01",
        "forecast_run": {"run_id": "f1", "as_of": "2026-10-27"},
        "assumptions": A,
        "macro": {"regime": {"growth": "steady", "inflation": "falling", "quadrant": None,
                             "label": "growth steady, inflation falling", "band": 0.5},
                  "growth": {"z": -0.28}, "inflation": {"z": -0.68}, "vix": {"level": 19.26, "z": -0.07}},
        "views": [
            _view("jp_vs_us_eq", "EWJ", "SPY", 1.22, hedge="FXY", tilt=0.0245, te=0.0037, w_short=1.45,
                  value=None, carry=1.99, trend=0.46, macro=False, value_licence="barclays"),
            _view("em_vs_us_eq", "EEM", "SPY", 0.63, tilt=0.0126, te=0.0018, w_short=1.91,
                  value=1.21, carry=False, trend=0.05, macro=False),
            _view("gold", "GLD", None, -0.61, change=-0.12, tilt=-0.0122, te=0.0021, w_short=0.0,
                  value=False, carry=-0.89, trend=-0.74, macro=-0.2),
            _view("eu_vs_us_eq", "VGK", "SPY", 0.60, hedge="FXE", change=-0.17, tilt=0.0119, te=0.001,
                  w_short=0.97, value=None, carry=0.52, trend=0.67, macro=False, value_licence="barclays"),
            _view("commodities", "DBC", None, 0.34, change=-0.38, act=True, tilt=0.0069, te=0.0013,
                  w_short=0.0, value=False, carry=False, trend=1.17, macro=-0.48),
            _view("duration", "IEF", None, 0.05, tilt=0.001, te=0.0001, w_short=0.0,
                  value=0.90, carry=-0.25, trend=-0.94, macro=0.48),
        ],
        "classes": [
            {"label": "EM equities", "fund": "EEM", "expected": 0.09, "excess": 0.049, "per_risk": 0.23},
            {"label": "Japanese equities", "fund": "EWJ", "expected": 0.07, "excess": 0.032, "per_risk": 0.20},
            {"label": "European equities", "fund": "VGK", "expected": 0.065, "excess": 0.025, "per_risk": 0.14},
            {"label": "Commodities", "fund": "DBC", "expected": 0.039, "excess": 0.0, "per_risk": 0.0},
            {"label": "US equities", "fund": "SPY", "expected": 0.0, "excess": -0.047, "per_risk": -0.31},
        ],
        "credit": None,
        "sizing": {"te_total": 0.005, "te_budget": 0.02, "scale": 1.0},
        "caveats": ["The signals' out-of-sample record is not measured yet."],
        "macro_history": _history(),
    }


# ---------------------------------------------------------------------------
# what code decides
# ---------------------------------------------------------------------------

def test_lead_views_are_the_largest_scores_above_neutral():
    f = story.facts(_run())
    assert [v["id"] for v in f["lead"]] == ["jp_vs_us_eq", "em_vs_us_eq", "gold", "eu_vs_us_eq"]
    # Commodities is a lean too, but only four views carry a story.
    assert len(f["lead"]) == story.LEAD_VIEWS


def test_with_every_view_neutral_the_two_largest_still_lead():
    run = _run()
    for v in run["views"]:
        v["score"] = v["score"] / 10
    assert [v["id"] for v in story.facts(run)["lead"]] == ["jp_vs_us_eq", "em_vs_us_eq"]


def test_pipeline_action_follows_stance_and_band():
    act = lambda **kw: story.pipeline_action({"long": "EWJ", "short": "SPY", "tilt": 0.0245, **kw}, A)
    hold = act(score=1.22, stance="overweight", change=0.08, act=False)
    assert hold["verb"] == "hold" and "inside the ±0.25 no-trade band" in hold["text"]
    assert "+2.45% on EWJ against SPY" in hold["text"]
    assert act(score=1.22, stance="overweight", change=0.4, act=True)["verb"] == "add"
    assert act(score=0.5, stance="lean overweight", change=-0.4, act=True)["verb"] == "trim"
    assert act(score=0.5, stance="lean overweight", change=None, act=True)["verb"] == "establish"
    assert act(score=0.1, stance="neutral", change=0.3, act=True)["verb"] == "none"
    assert act(score=None, stance="n/a", change=None, act=False)["verb"] == "none"


def test_exposures_net_the_shared_short_leg():
    e = story.exposures(_run())
    by = {x["fund"]: x for x in e["funds"]}
    # SPY is the short leg of three views at their volatility weights.
    spy = -(0.0245 * 1.45 + 0.0126 * 1.91 + 0.0119 * 0.97)
    assert by["SPY"]["weight"] == pytest.approx(spy)
    assert len(by["SPY"]["from"]) == 3
    assert e["shared_legs"] == [{"fund": "SPY", "label": "US equities",
                                 "views": ["jp_vs_us_eq", "em_vs_us_eq", "eu_vs_us_eq"]}]
    # Hedged legs sell their currency; hedges are not invested and do not move cash.
    assert by["FXY"]["weight"] == pytest.approx(-0.0245) and by["FXY"]["bucket"] == "currency"
    invested = sum(x["weight"] for x in e["funds"] if x["bucket"] != "currency")
    assert e["cash"] == pytest.approx(-invested)
    eq = next(b["weight"] for b in e["buckets"] if b["bucket"] == "equities")
    assert eq == pytest.approx(0.0245 + 0.0126 + 0.0119 + spy)
    # Tracking error bracketed: independent (the scorecard's) to perfectly correlated.
    assert e["te_independent"] == 0.005
    assert e["te_correlated"] == pytest.approx(0.0037 + 0.0018 + 0.0021 + 0.001 + 0.0013 + 0.0001)
    assert e["budget_used"] == pytest.approx(0.25)


def test_exposures_say_which_way_the_anchor_leans():
    e = story.exposures(_run())
    by = {x["fund"]: x for x in e["funds"]}
    # Median per unit of risk of the five classes is +0.14 (Europe), which sits on neither side.
    assert e["anchor_median_per_risk"] == pytest.approx(0.14)
    assert by["SPY"]["anchor"] == "with" and by["SPY"]["anchor_rank"] == 5
    assert by["EEM"]["anchor"] == "with" and by["DBC"]["anchor"] == "against"
    assert by["VGK"]["anchor"] is None and by["FXY"]["anchor"] is None
    w = lambda f: abs(by[f]["weight"])
    assert e["with_anchor"] == pytest.approx((w("SPY") + w("EEM") + w("EWJ")) /
                                             (w("SPY") + w("EEM") + w("EWJ") + w("DBC")))


def test_signals_mark_what_was_not_scored():
    f = story.facts(_run())
    jp = f["lead"][0]
    assert jp["signals"]["value"] == {"z": None, "pct": 0.86, "measure": "spread", "as_of": "2026-09-30"}
    assert jp["signals"]["macro"] is None
    assert story._unscored(jp["signals"]) == [
        "value: not scored this month; its data end 2026-09-30", "macro: this view has no macro measure"]
    notable = [(s["view"], s["signal"]) for s in f["notable_signals"]]
    assert notable == [("jp_vs_us_eq", "carry"), ("em_vs_us_eq", "value"), ("commodities", "trend")]
    assert [c["view"] for c in f["conflicts"]] == ["duration"]


def test_macro_facts_flag_extremes_staleness_and_unusual_changes():
    m = story.macro_facts(_run())
    by = {r["id"]: r for r in m["indicators"]}
    assert by["jp_call"]["why"][0] == "top decile since 2000"
    assert "unusual 12-month change" in by["jp_call"]["why"]
    assert by["jp_cpi_yoy"]["stale"] and by["jp_cpi_yoy"]["lag_months"] == 8
    assert m["notable"][0] == "jp_call"


def test_macro_links_keep_what_clears_the_band_and_drop_identities():
    links = story.macro_links(_run(), ["jp_vs_us_eq"])["jp_vs_us_eq"]
    # -0.55 clears ±0.30; 0.10 does not; 0.99 is the same series twice.
    assert [(x["variable"], x["mode"], x["rho"]) for x in links] == [("jp_call", "changes", -0.55)]


# ---------------------------------------------------------------------------
# the payload
# ---------------------------------------------------------------------------

def test_payload_formats_figures_and_keeps_barclays_levels_out():
    p = story.payload(_run())
    text = json.dumps(p, ensure_ascii=False)
    jp = p["lead_views"][0]
    assert jp["tilt"] == "+2.45%" and jp["action"] == "hold"
    assert jp["position"] == "gains when EWJ (currency hedged) outperforms SPY"
    assert p["lead_views"][2]["position"] == "gains when GLD underperforms cash"
    # Views outside the lead carry the pipeline's action too: commodities fell
    # 0.38 beyond the band towards zero, which is a trim.
    com = next(v for v in p["other_views"] if v["id"] == "commodities")
    assert com["action"] == "trim" and com["position"] == "gains when DBC outperforms cash"
    assert next(v for v in p["other_views"] if v["id"] == "duration")["action"] == "none"
    assert jp["signals_not_in_score"][0].startswith("value: not scored")
    assert jp["macro_links"] == ["carry with Japan BOJ overnight call rate: rho -0.55 in 12-month "
                                 "changes, noise band ±0.30"]
    spy = next(x for x in p["portfolio"]["net_active_weights"] if x["fund"] == "SPY")
    assert spy["ten_year_rank"] == "5 of 5" and spy["leans"] == "with the ten-year anchor"
    assert spy["position"] == "gains when US equities fall against cash"
    # Barclays' CAPE: the percentile, never the level or its changes.
    cape = next(x for r in p["macro_environment"]["regions"] for x in r.get("equity", [])
                if x["indicator"] == "CAPE, Europe")
    assert cape == {"indicator": "CAPE, Europe", "month": "2026-09", "percentile_since_2000": "76th"}
    assert "22.3" not in text and "22.34" not in text
    # The regime is spelled out against its band.
    assert p["macro"]["growth_momentum"] == "steady: z -0.28 is inside the ±0.50 band"
    assert p["macro"]["inflation_momentum"] == "falling: z -0.68 is below -0.50"
    assert story.sha(_run()) == story.sm.payload_sha(p)


def test_unverified_reads_every_string_in_the_story():
    allowed = story.sm.allowed_numbers(story.payload(_run()))
    s = {"title": "t", "punchlines": ["Net US equities stand at a shared short."],
         "portfolio": {"thesis": "Carry at +1.99 leads.", "actions": ["Hold the +2.45% tilt."]},
         "quant": {"signals": "The call rate sits in the 100th percentile."}}
    assert story.unverified(s, allowed) == []
    s["portfolio"]["actions"].append("Cut SPY by 4.2%.")
    assert story.unverified(s, allowed) == ["4.2"]


def _complete(**over) -> dict:
    """A reply with every section for lead views jp_vs_us_eq and gold, regions us and jp."""
    reply = {
        "title": "A title", "punchlines": ["One.", "Two."], "environment": "o",
        "regions": [{"region": "jp", "read": "j"}, {"region": "us", "read": "u"}],
        "stories": [{"id": i, "story": "s", "action": "a", "watch": "w"} for i in ("jp_vs_us_eq", "gold")],
        "portfolio": {"thesis": "t", "valuation": "v", "positioning": "p", "macro_fit": "m",
                      "actions": ["Hold."]},
        "quant": {"signals": "s", "macro": "m", "links": "l", "limits": "x"}, "risks": ["r"],
    }
    return {**reply, **over}


def test_validate_shapes_the_reply():
    out = story.validate(_complete(
        punchlines="One point. Two points. Three points.",
        regions=[{"region": "jp", "read": "j"}, {"region": "xx", "read": "?"}, {"region": "us", "read": "u"}],
        stories=[{"id": "gold", "story": "g", "action": "a", "watch": "w"},
                 {"id": "made_up", "story": "x"}, {"id": "jp_vs_us_eq", "story": "j", "action": "a",
                                                    "watch": "w"}],
        portfolio={**_complete()["portfolio"], "actions": ["Keep the tilts, e.g. Japan. Fund from cash."]},
        risks=["r1", "r2", "r3", "r4", "r5"],
    ), ["jp_vs_us_eq", "gold"], ["us", "jp"])
    assert out["punchlines"] == ["One point.", "Two points.", "Three points."]
    assert out["environment"] == {"overview": "o", "regions": [{"region": "us", "read": "u"},
                                                               {"region": "jp", "read": "j"}]}
    assert [s["id"] for s in out["stories"]] == ["jp_vs_us_eq", "gold"]
    assert out["portfolio"]["actions"] == ["Keep the tilts, e.g. Japan.", "Fund from cash."]
    assert len(out["risks"]) == 4
    with pytest.raises(story.StoryError):
        story.validate({"title": "t", "punchlines": ["only one"]}, [], [])


def test_validate_reads_the_nested_environment_of_the_earlier_prompt():
    reply = _complete(environment={"overview": "o", "regions": _complete()["regions"]})
    del reply["regions"]
    out = story.validate(reply, ["jp_vs_us_eq", "gold"], ["us", "jp"])
    assert out["environment"]["overview"] == "o" and len(out["environment"]["regions"]) == 2


def test_validate_requires_every_section_the_page_shows():
    reply = _complete(stories=[_complete()["stories"][0]], regions=[{"region": "us", "read": "u"}],
                      quant={**_complete()["quant"], "limits": ""}, risks=[])
    with pytest.raises(story.StoryError) as exc:
        story.validate(reply, ["jp_vs_us_eq", "gold"], ["us", "jp"])
    assert str(exc.value) == ("it lacks the read of region jp, the story of gold, quant.limits, "
                              "the risks")
    # With no macro history DATA describes no region, so none is required.
    out = story.validate(_complete(regions=[]), ["jp_vs_us_eq", "gold"], [])
    assert out["environment"]["regions"] == []


def _one_brace_short(reply: dict) -> str:
    """A reply as deepseek-chat broke it on run fd8a16c504b1 (3 of 40 replies): on
    one line, with the object holding the regions never closed, so the sections
    after it nest inside and the reply ends one brace short."""
    nested = {k: v for k, v in reply.items() if k != "regions"}
    nested["environment"] = {"overview": reply["environment"], "regions": reply["regions"]}
    order = ["title", "punchlines", "environment", "stories", "portfolio", "quant", "risks"]
    s = json.dumps({k: nested[k] for k in order}, separators=(",", ":"))
    assert s.count(']},"stories"') == 1
    return s.replace(']},"stories"', '],"stories"')


def test_a_reply_one_brace_short_is_named_and_its_mis_nesting_refused():
    broken = _one_brace_short(_complete())
    with pytest.raises(story.StoryError, match="ends before every object and list it opened is closed"):
        story.parse(broken)
    # Supplying the brace parses, but nests the sections inside the environment.
    with pytest.raises(story.StoryError, match="the story of jp_vs_us_eq"):
        story.validate(story.parse(broken + "}"), ["jp_vs_us_eq", "gold"], ["us", "jp"])
    with pytest.raises(story.StoryError, match=r"Expecting ',' delimiter at character 15 of .*«"):
        story.parse('{"title": "a" "punchlines": []}')


# ---------------------------------------------------------------------------
# the call, scripted
# ---------------------------------------------------------------------------

GOOD = {
    "title": "Japan leads as the regional tilts net to a US underweight",
    "punchlines": ["The scorecard is overweight Japan on carry at +1.99.",
                   "The regional tilts share SPY as their short leg."],
    "environment": "Growth steady, inflation falling.",
    "regions": [{"region": "jp", "read": "The call rate is in the 100th percentile."},
                {"region": "eu", "read": "European CAPE sits in the 76th percentile."}],
    "stories": [{"id": "jp_vs_us_eq", "story": "Carry leads.", "action": "Hold the +2.45% tilt.",
                 "watch": "The BOJ."},
                {"id": "em_vs_us_eq", "story": "Value leads.", "action": "Hold.", "watch": "The dollar."},
                {"id": "gold", "story": "Trend and carry lean against gold.", "action": "Hold.",
                 "watch": "Real yields."},
                {"id": "eu_vs_us_eq", "story": "Trend leads.", "action": "Hold.", "watch": "The ECB."}],
    "portfolio": {"thesis": "t", "valuation": "v", "positioning": "p", "macro_fit": "m",
                  "actions": ["Hold.", "Watch SPY."]},
    "quant": {"signals": "s", "macro": "m", "links": "l", "limits": "x"},
    "risks": ["A BOJ surprise."],
}


@pytest.fixture
def scripted(monkeypatch):
    calls: list[list[dict]] = []
    replies: list[tuple[str, str]] = []

    async def fake(messages, model=None, max_tokens=0, temperature=0.0, timeout=0.0, json_mode=False):
        assert json_mode and timeout == story.TIMEOUT
        calls.append([dict(m) for m in messages])
        content, finish = replies.pop(0)
        return content, finish, providers.Usage(prompt_tokens=1000, completion_tokens=500)

    monkeypatch.setattr(providers, "complete", fake)
    return calls, replies


@pytest.mark.asyncio
async def test_a_clean_story_is_accepted_with_its_facts(scripted):
    calls, replies = scripted
    replies.append((json.dumps(GOOD), "stop"))
    out = await story.write(_run(), model="deepseek-chat")
    assert out["attempts"] == 1 and out["content"]["title"].startswith("Japan leads")
    assert [v["id"] for v in out["facts"]["lead"]][:1] == ["jp_vs_us_eq"]
    assert '"tilt": "+2.45%"' in calls[0][1]["content"]
    assert out["payload_sha"] == story.sha(_run())


@pytest.mark.asyncio
async def test_an_invented_number_is_sent_back_then_refused(scripted):
    calls, replies = scripted
    bad = json.dumps({**GOOD, "punchlines": ["US equities are 7.7% too dear.", "Two."]})
    replies += [(bad, "stop"), (bad, "stop")]
    with pytest.raises(story.StoryError, match="Refused after 2 attempts") as exc:
        await story.write(_run())
    assert exc.value.unverified == ["7.7"] and len(calls) == 2
    assert "7.7" in calls[1][-1]["content"]


@pytest.mark.asyncio
async def test_a_cut_off_story_is_refused_at_once(scripted):
    _, replies = scripted
    replies.append(('{"title": "half', "length"))
    with pytest.raises(story.StoryError, match="output budget"):
        await story.write(_run())


@pytest.mark.asyncio
async def test_a_reply_one_brace_short_is_drawn_again_not_sent_back(scripted):
    calls, replies = scripted
    broken = _one_brace_short(GOOD)
    replies += [(broken, "stop"), (json.dumps(GOOD), "stop")]
    out = await story.write(_run())
    assert out["attempts"] == 2 and len(out["content"]["stories"]) == 4
    # Shown its broken reply, the model wrote the same structure again; so the
    # second call is the DATA again with a note, and never the broken reply.
    assert [m["role"] for m in calls[1]] == ["system", "user", "user"]
    assert calls[1][:2] == calls[0]
    assert broken not in json.dumps(calls[1])
    assert "ends before every object and list it opened is closed" in calls[1][2]["content"]


@pytest.mark.asyncio
async def test_replies_that_never_parse_are_refused_after_three_calls(scripted):
    calls, replies = scripted
    replies += [(_one_brace_short(GOOD), "stop")] * story.MAX_CALLS
    with pytest.raises(story.StoryError, match="Refused after 3 attempts. The reply could not be used: "
                                               "it is not valid JSON") as exc:
        await story.write(_run())
    assert len(calls) == story.MAX_CALLS and exc.value.unverified == []


@pytest.mark.asyncio
async def test_a_redraw_after_an_invented_number_still_names_it(scripted):
    calls, replies = scripted
    bad = json.dumps({**GOOD, "punchlines": ["US equities are 7.7% too dear.", "Two."]})
    replies += [(bad, "stop"), (_one_brace_short(GOOD), "stop"), (json.dumps(GOOD), "stop")]
    out = await story.write(_run())
    assert out["attempts"] == 3
    assert [m["role"] for m in calls[1]] == ["system", "user", "assistant", "user"]
    assert [m["role"] for m in calls[2]] == ["system", "user", "user"]
    assert "7.7" in calls[2][2]["content"] and "not valid JSON" in calls[2][2]["content"]


@pytest.mark.asyncio
async def test_a_reply_lacking_a_story_is_drawn_again(scripted):
    calls, replies = scripted
    short = json.dumps({**GOOD, "stories": GOOD["stories"][:3]})
    replies += [(short, "stop"), (json.dumps(GOOD), "stop")]
    out = await story.write(_run())
    assert out["attempts"] == 2
    assert "it lacks the story of eu_vs_us_eq" in calls[1][2]["content"]


live = pytest.mark.skipif(
    os.environ.get("FACTORS_LIVE_LLM") != "1" or not providers.has_api_key(),
    reason="set FACTORS_LIVE_LLM=1 with a DeepSeek key to run the live call",
)


@live
@pytest.mark.asyncio
async def test_live_story_passes_the_number_check():
    out = await story.write(_run())
    assert out["content"]["title"] and len(out["content"]["punchlines"]) >= 2
