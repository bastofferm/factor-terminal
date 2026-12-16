"""The popout text of the Macro page: one entry per variable, served with every
stored run."""

from backend.core import macro as mc
from backend.core import relative_value as rv
from backend.pipeline import macro as mh
from backend.pipeline import macro_docs as md


def _ids(fred_cpi: bool) -> list[str]:
    return [v.id for v in mh._var_list(fred_cpi)]


def test_every_variable_has_its_popout_text_and_nothing_else_does():
    for fred_cpi in (True, False):
        ids = _ids(fred_cpi)
        assert [i for i in ids if i not in md.DOCS] == [], "a new variable needs an entry in macro_docs.DOCS"
    assert [k for k in md.DOCS if k not in _ids(True)] == [], "an entry for a variable that no longer exists"


def test_entries_are_complete_sentences_of_a_known_kind():
    for var_id, (kind, about, method) in md.DOCS.items():
        assert kind in md.KINDS, var_id
        for text in (about, method):
            assert text and text.strip() == text, var_id
            assert text.endswith("."), (var_id, text[-40:])
            assert "  " not in text, (var_id, text)


def test_series_built_from_fund_prices_or_several_series_are_marked_constructed():
    by_id = {v.id: v for v in mh._var_list(True)}
    for var_id, v in by_id.items():
        built = any(s in v.source for s in ("total return", "daily returns", "distributions", "DGS10 less",
                                             "this run's macro signal", "computed in"))
        if built or var_id.endswith("_curve") or var_id == "em_cape":
            assert md.DOCS[var_id][0] == "constructed", var_id


def test_stock_steps_quote_the_code_constants():
    assert f"{mc.TRADING_DAYS} trading days" in md.VOL_3M
    assert "63 daily" in md.VOL_3M
    assert f"{rv.MIN_HISTORY_MONTHS} months" in md.SCORECARD_Z
    assert f"+/-{rv.Z_CLIP:g}" in md.SCORECARD_Z
    assert f"adj_(t-{mc.TRADING_DAYS})" in md.DIST_YIELD
    assert all(c in md.DOCS["em_cape"][1] for c in mh.EM_CAPE)


def test_with_docs_adds_the_text_without_touching_the_stored_history():
    stored = {"months": ["2026-11-30"], "variables": [
        {"id": "cpi_yoy", "label": "CPI inflation, y/y", "values": [0.03]},
        {"id": "added_since", "label": "A series without an entry", "values": [1.0]},
    ]}
    out = md.with_docs(stored)
    cpi, new = out["variables"]
    assert cpi["kind"] == "derived" and cpi["about"].startswith("The Bureau of Labor Statistics")
    assert cpi["method"] == md.YOY and cpi["values"] == [0.03]
    assert "kind" not in new and new["label"] == "A series without an entry"
    assert "kind" not in stored["variables"][0]          # the stored run is not changed
    assert md.with_docs(None) is None
    assert md.with_docs({"variables": []}) == {"variables": []}
