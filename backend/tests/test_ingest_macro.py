"""The Macro page's direct fetches: each parser on a frame shaped like its source,
and the series list kept in step with the registry and the page."""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest

from backend.pipeline import ingest_macro as im
from backend.pipeline import macro as mh
from backend.pipeline import seed


def _dgei_sheet(n: int = 30) -> pd.DataFrame:
    """A DGEI sheet: title rows, a units row, a 'Date' header row opening two or
    three side-by-side blocks, then monthly rows dated the 1st."""
    width = 24
    rows = [[None] * width for _ in range(8 + n)]
    rows[0][0] = "Database of Global Economic Indicators"
    rows[1][0] = "Industrial Production (IP)"
    rows[3][0] = "Last Updated December 2026"
    heads = ["Date", "World (ex. U.S.)", "Advanced (ex. U.S.)", "Emerging", "US"]
    for start, units in ((0, "3MMA, Percent Change, Year/Year"), (8, "Index, 2005 = 100"),
                         (16, "Percent Change, Year/Year")):
        rows[6][start] = units
        for k, h in enumerate(heads):
            rows[7][start + k] = h
    dates = pd.date_range("2024-01-01", periods=n, freq="MS")
    for i, d in enumerate(dates):
        r = rows[8 + i]
        r[0], r[8], r[16] = d, d, d
        r[3] = 3.0 + i / 100          # 3MMA y/y
        r[11] = 100.0 + i             # index
        r[19] = 4.0 + i / 100         # monthly y/y
        r[12] = 50.0                  # US index, beside it
    rows[8][11] = None                # a month the aggregate lacks
    return pd.DataFrame(rows)


def test_dgei_takes_the_index_block_and_the_emerging_column():
    obs = im.parse_dgei(_dgei_sheet(), im.PPP, "Index")
    assert obs[0] == (date(2024, 2, 1), 101.0)          # the empty first month is skipped
    assert obs[-1] == (date(2026, 6, 1), 129.0)
    assert all(d.day == 1 for d, _ in obs)


def test_dgei_percent_means_a_block_labelled_percent_only():
    """A rates workbook has one block labelled 'Percent'. 'Percent Change,
    Year/Year' is a different block and must not be taken for it."""
    sheet = _dgei_sheet()
    with pytest.raises(ValueError, match="no 'Percent' block"):
        im.parse_dgei(sheet, im.PPP, "Percent")
    sheet.iat[6, 16] = "Percent"
    obs = im.parse_dgei(sheet, im.PPP, "Percent")
    assert obs[0] == (date(2024, 1, 1), 4.0)


def test_dgei_refuses_a_sheet_without_its_header_or_column():
    sheet = _dgei_sheet()
    sheet.iat[7, 11] = "Emerging Asia"
    with pytest.raises(ValueError, match="no 'Emerging' column"):
        im.parse_dgei(sheet, im.PPP, "Index")
    with pytest.raises(ValueError, match="no 'Date' header"):
        im.parse_dgei(pd.DataFrame([["x", 1], ["y", 2]]), im.PPP, "Index")


def test_ecb_periods_are_dated_by_their_first_month():
    text = ("KEY,FREQ,TIME_PERIOD,OBS_VALUE,TITLE\n"
            "MNA.Q.Y.I10,Q,2026-Q3,1.2860818578718458,Real GDP\n"
            "MNA.Q.Y.I10,Q,2026-Q1,0.49,Real GDP\n"
            "MNA.Q.Y.I10,Q,2026-Q2,,Real GDP\n")
    assert im.parse_ecb_csv(text) == [(date(2026, 1, 1), 0.49),
                                      (date(2026, 7, 1), pytest.approx(1.2860818578718458))]
    monthly = "TIME_PERIOD,OBS_VALUE\n2026-10,6.6\n"
    assert im.parse_ecb_csv(monthly) == [(date(2026, 10, 1), 6.6)]
    with pytest.raises(ValueError):
        im.parse_ecb_csv("TIME_PERIOD,OBS_VALUE\n")


def test_dbnomics_skips_missing_values():
    doc = {"series": {"docs": [{"period": ["2026-08", "2026-09", "2026-10"],
                                "value": [114.3, "NA", 115.6]}]}}
    assert im.parse_dbnomics(doc) == [(date(2026, 8, 1), 114.3), (date(2026, 10, 1), 115.6)]
    with pytest.raises(ValueError):
        im.parse_dbnomics({"series": {"docs": []}})


def test_esri_link_is_read_from_the_page_never_built():
    html = ('<a href="../../../jp/stat/di/1207ci.xlsx">CI</a>'
            '<a href="../../../jp/stat/di/1207ci1.xlsx">x</a>'
            '<a href="../../../jp/stat/di/1207ci_cont1.xlsx">y</a>'
            '<a href="1207assessments.xlsx">z</a>')
    assert im.esri_workbook_url(html) == "https://www.esri.cao.go.jp/jp/stat/di/1207ci.xlsx"
    with pytest.raises(ValueError, match="no 'MMDDci.xlsx' link"):
        im.esri_workbook_url('<a href="1207ci1.xlsx">x</a>')
    with pytest.raises(ValueError, match="several"):
        im.esri_workbook_url('<a href="1007ci.xlsx">a</a><a href="1207ci.xlsx">b</a>')


def _esri_sheet() -> pd.DataFrame:
    """The ESRI workbook's stacked bilingual header, then year and month rows.
    'Coincident Index' appears under three groups; only the first is the index."""
    groups = [None, None, None] + ["Composite Indexes"] * 3 \
        + ["(for reference) no outlier replacement Composite Indexes"] * 3 + ["Diffusion Indexes"] * 3
    labels = ["Time (Monthly) Code", "Calendar year", "Month"] \
        + ["Leading Index", "Coincident Index", "Lagging Index"] * 3
    rows = [[None] * 12, groups, [None] * 12, labels, [None] * 12, [None] * 12]
    rows.append([1980000101, 1980, 1] + [None] * 6 + [54.5, 75.0, 83.3])     # DI only in 1980
    rows.append([2026000909, 2026, 9, 117.0, 118.8, 113.9, 114.6, 116.4, 112.0, 50.0, 60.0, 70.0])
    rows.append([2026001010, 2026, 10, 117.3, 119.2, 112.0, 115.4, 116.8, 113.0, 40.0, 60.0, 70.0])
    return pd.DataFrame(rows)


def test_esri_takes_the_coincident_composite_index():
    assert im.parse_esri_ci(_esri_sheet()) == [(date(2026, 9, 1), 118.8), (date(2026, 10, 1), 119.2)]


def test_esri_refuses_a_sheet_whose_header_moved():
    sheet = _esri_sheet()
    sheet.iat[1, 4] = "Composite Index"
    with pytest.raises(ValueError):
        im.parse_esri_ci(sheet)


def test_every_series_is_registered_and_read():
    """The ingest, the registry and the page name the same series: one fetched
    and not registered is never synced or shown on the data page, and one the
    page reads but nothing fetches stays empty."""
    registered = {sid: unit for sid, _, unit in seed.MACRO_LEVELS}
    fetched = {s.series_id for s in im.SERIES}
    assert fetched <= set(registered)
    assert len(fetched) == len(im.SERIES)
    read = {sid for sid, _ in mh.SERIES.values()}
    assert fetched <= read
    direct = {sid for sid in read if sid.split(":")[0] in ("DGEI", "ESRI")
              or sid.endswith("_EA21")}
    assert direct <= fetched
    # Rates are stored in percent; indices as published.
    pct = {sid for sid, p in mh.SERIES.values() if p}
    for sid in fetched:
        assert (registered[sid] == "percent") == (sid in pct), sid
    assert {s.source for s in im.SERIES} == set(im.SOURCES)


def test_the_stale_warehouse_ids_are_retired():
    """The page no longer reads the warehouse copies that stopped (audit of
    2026-12-15), and they are no longer registered for the page."""
    registered = {sid for sid, _, _ in seed.MACRO_LEVELS}
    read = {sid for sid, _ in mh.SERIES.values()}
    for gone in ("ECB:MNA_REAL_GDP_YOY", "ECB:UNEMPLOYMENT", "CAO_JP:CI_COIN", "CAO_JP:CONS_CONF",
                 "FRED:DALINTGDP29", "FRED:DALINTEXP63"):
        assert gone not in registered and gone not in read
