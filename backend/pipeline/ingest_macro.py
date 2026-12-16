"""Macro page series fetched from their publishers, none of which needs a key.

The Macro page read its euro-area, Japanese and emerging-market series from the
AI_Analyst warehouse, which is only as current as its last run. Three of the
warehouse's loaders had also stopped on their own (audit of 2026-12-15):

  - euro-area real GDP: the warehouse reads the ECB's key for the euro area of
    20 (I9), which the ECB stopped at 2026-Q1 when Bulgaria joined. The key for
    the euro area of 21 (I10) is current and back-calculated to 1996;
  - Japanese CPI: the warehouse's Statistics Bureau job (via DBnomics) last ran
    in June 2026, while DBnomics itself is current;
  - Japan's coincident index: the warehouse reads the Cabinet Office's file names
    as month and year, but they are release dates, so it kept reading May's file.

Emerging markets had no consumer prices at all. This module fetches those
series directly, as ingest_fred does for FRED:

  dgei      Federal Reserve Bank of Dallas, Database of Global Economic
            Indicators. One workbook per indicator at a fixed address, each with
            aggregates for the world, the advanced and the emerging economies and
            the US. This module reads the emerging aggregate with PPP GDP weights,
            the weights of the EM GDP the page already showed. Exports use nominal
            GDP weights, like FRED's DALINTEXP63, which the page read before.
            Prices, output and exports are stored as the workbook's index
            (2005 = 100), and the page takes year-on-year changes itself, as it
            does for US CPI. The workbooks' own y/y block for IP and exports is a
            three-month average. Rates are stored as published, in percent.
  ecb       ECB Data Portal, CSV. Euro-area real GDP growth and unemployment, for
            the euro area of 21 (fixed composition, back-calculated).
  dbnomics  DBnomics' mirror of the Statistics Bureau of Japan: CPI for all items,
            and less fresh food and energy. These are the series the warehouse
            copied, now fetched directly under the same ids.
  esri      Cabinet Office (ESRI). The coincident composite index, 2020 = 100,
            from the workbook its landing page links to that month.

Every series is fetched whole and upserted. They are all small, and their
sources revise. Each is dated by the first day of the period it describes (a
quarter by its first month), as FRED dates its series. These are revised
figures, not first releases: descriptive only, like the rest of
seed.MACRO_LEVELS. Nothing in the scores reads them.

    python -m backend.pipeline.ingest_macro [--source dgei|ecb|dbnomics|esri] [--series ID]
"""

from __future__ import annotations

import argparse
import csv
import io
import re
import sys
from dataclasses import dataclass
from datetime import date
from typing import Callable
from urllib.parse import urljoin

import httpx
import pandas as pd

from backend.pipeline.dbsync import (
    bulk_insert, connect, etl_run, mark_item_done, mark_items, prune_items, run_failed,
)
from backend.pipeline.ingest_yahoo import with_backoff

JOB = "ingest_macro"

UPSERT = """
INSERT INTO fact_input_level (series_id, date, value, source)
VALUES %s
ON CONFLICT (series_id, date) DO UPDATE SET
    value = EXCLUDED.value, source = EXCLUDED.source
"""

DGEI_URL = "https://www.dallasfed.org/-/media/Documents/research/international/dgei/{}.xlsx"
ECB_URL = "https://data-api.ecb.europa.eu/service/data/{}?format=csvdata"
DBNOMICS_URL = "https://api.db.nomics.world/v22/series/{}?observations=1"
ESRI_LANDING = "https://www.esri.cao.go.jp/en/stat/di/di-e.html"

# A plain client name. Some of these sites refuse a request without one.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; factor-terminal macro ingest)"}

PPP = "PPP GDP Weights"
NOMINAL = "Nominal GDP Weights"


@dataclass(frozen=True)
class Spec:
    """One series. Its name and unit are registered in seed.MACRO_LEVELS."""
    series_id: str
    source: str           # dgei | ecb | dbnomics | esri
    ref: str              # workbook, flow/key, or provider/dataset/series
    sheet: str = PPP      # dgei: the weighting scheme
    block: str = "Index"  # dgei: the block's units label, "Index" or "Percent"


SERIES: tuple[Spec, ...] = (
    # Emerging markets: the Dallas Fed's aggregates.
    Spec("DGEI:EM_CPI", "dgei", "cpi"),
    Spec("DGEI:EM_CORE_CPI", "dgei", "core"),
    Spec("DGEI:EM_PPI", "dgei", "ppi"),
    Spec("DGEI:EM_IP", "dgei", "ip"),
    Spec("DGEI:EM_GDP", "dgei", "gdp"),
    Spec("DGEI:EM_EXPORTS", "dgei", "exp", sheet=NOMINAL),
    Spec("DGEI:EM_UNRATE", "dgei", "unemp", block="Percent"),
    Spec("DGEI:EM_POLICY_RATE", "dgei", "policy", block="Percent"),
    Spec("DGEI:EM_LT_RATE", "dgei", "ltrates", block="Percent"),
    # The euro area as it is now: 21 members, back-calculated.
    Spec("ECB:REAL_GDP_YOY_EA21", "ecb", "MNA/Q.Y.I10.W2.S1.S1.B.B1GQ._Z._Z._Z.EUR.LR.GY"),
    Spec("ECB:UNRATE_EA21", "ecb", "LFSI/M.I10.S.UNEHRT.TOTAL0.15_74.T"),
    # Japan.
    Spec("STATJP:CPI_ALL", "dbnomics", "STATJP/CPIm/001"),
    Spec("STATJP:CPI_EX_FRESH_ENERGY", "dbnomics", "STATJP/CPIm/740"),
    Spec("ESRI:CI_COINCIDENT", "esri", ""),
)

SOURCES = ("dgei", "ecb", "dbnomics", "esri")


# ---------------------------------------------------------------------------
# parsers: bytes or text in, (date, value) out. No network, so each is tested
# on a frame shaped like its source.
# ---------------------------------------------------------------------------

def _first_of_month(ts) -> date:
    t = pd.Timestamp(ts)
    return date(t.year, t.month, 1)


def parse_dgei(raw: bytes | pd.DataFrame, sheet: str, block: str,
               column: str = "Emerging") -> list[tuple[date, float]]:
    """One aggregate from a DGEI workbook.

    Each sheet is one weighting scheme. A header row starting "Date" opens one
    or more side-by-side blocks, and the row above names each block's units:
    "Percent Change, Year/Year", "3MMA, Percent Change, Year/Year",
    "Index, 2005 = 100", or "Percent" for rates. `block` picks the block by
    that label, "Index" or "Percent", and `column` picks the aggregate in it.
    """
    df = raw if isinstance(raw, pd.DataFrame) else pd.read_excel(
        io.BytesIO(raw), sheet_name=sheet, header=None, engine="openpyxl")
    hr = next((i for i in range(min(30, len(df)))
               if str(df.iat[i, 0]).strip() == "Date"), None)
    if hr is None or hr == 0:
        raise ValueError(f"DGEI sheet {sheet!r}: no 'Date' header row")
    starts = [j for j in range(df.shape[1]) if str(df.iat[hr, j]).strip() == "Date"]
    picked = None
    for k, j in enumerate(starts):
        units = str(df.iat[hr - 1, j]).strip()
        if units == block or units.startswith(block + ","):
            picked = (j, starts[k + 1] if k + 1 < len(starts) else df.shape[1])
            break
    if picked is None:
        labels = [str(df.iat[hr - 1, j]).strip() for j in starts]
        raise ValueError(f"DGEI sheet {sheet!r}: no {block!r} block among {labels}")
    j0, j1 = picked
    cols = [j for j in range(j0, j1) if str(df.iat[hr, j]).strip() == column]
    if not cols:
        raise ValueError(f"DGEI sheet {sheet!r}: no {column!r} column in the {block!r} block")
    body = df.iloc[hr + 1:]
    dates = pd.to_datetime(body.iloc[:, j0], errors="coerce")
    vals = pd.to_numeric(body.iloc[:, cols[0]], errors="coerce")
    return [(_first_of_month(d), float(v)) for d, v in zip(dates, vals)
            if pd.notna(d) and pd.notna(v)]


_QUARTER = re.compile(r"^(\d{4})-Q([1-4])$")
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")


def _period(p: str) -> date:
    """'2026-Q3' -> 2026-07-01, '2026-10' -> 2026-10-01."""
    p = p.strip()
    if m := _QUARTER.match(p):
        return date(int(m[1]), 3 * int(m[2]) - 2, 1)
    if m := _MONTH.match(p):
        return date(int(m[1]), int(m[2]), 1)
    raise ValueError(f"unrecognised period {p!r}")


def parse_ecb_csv(text: str) -> list[tuple[date, float]]:
    """The ECB Data Portal's csvdata: one row per observation."""
    out = []
    for row in csv.DictReader(io.StringIO(text)):
        v = (row.get("OBS_VALUE") or "").strip()
        if v in ("", "NaN"):
            continue
        out.append((_period(row["TIME_PERIOD"]), float(v)))
    if not out:
        raise ValueError("ECB: no observations in the response")
    return sorted(out)


def parse_dbnomics(doc: dict) -> list[tuple[date, float]]:
    """DBnomics series JSON: parallel `period` and `value` lists, 'NA' for none."""
    docs = (doc.get("series") or {}).get("docs") or []
    if not docs:
        raise ValueError("DBnomics: no series in the response")
    s = docs[0]
    out = [(_period(p), float(v)) for p, v in zip(s.get("period", []), s.get("value", []))
           if v not in (None, "NA") and not (isinstance(v, float) and v != v)]
    if not out:
        raise ValueError("DBnomics: the series has no values")
    return out


_ESRI_FILE = re.compile(r'href="([^"]*?\d{4}ci\.xlsx)"', re.IGNORECASE)


def esri_workbook_url(html: str, landing: str = ESRI_LANDING) -> str:
    """The composite-index workbook the landing page links this month.

    Its name is the release date, MMDD ('1207ci.xlsx' was released on 7
    December), so the link is read, never built: a name read as month and year
    is how the warehouse came to keep May's file. Only 'MMDDci.xlsx' itself; the
    'ci1', 'ci2' and '_cont' files beside it hold other tables.
    """
    found = list(dict.fromkeys(_ESRI_FILE.findall(html)))
    if not found:
        raise ValueError("ESRI: no 'MMDDci.xlsx' link on the landing page")
    if len(found) > 1:
        raise ValueError(f"ESRI: several composite-index workbooks linked: {found}")
    return urljoin(landing, found[0])


def parse_esri_ci(raw: bytes | pd.DataFrame) -> list[tuple[date, float]]:
    """The coincident composite index from the ESRI workbook's first sheet.

    The header is bilingual and stacked: a group row ("Composite Indexes",
    "(for reference) no outlier replacement Composite Indexes", "Diffusion
    Indexes") above a label row ("Calendar year", "Month", "Coincident
    Index", ...). "Coincident Index" appears under each group; the one wanted
    is under "Composite Indexes" exactly.
    """
    df = raw if isinstance(raw, pd.DataFrame) else pd.read_excel(
        io.BytesIO(raw), sheet_name=0, header=None, engine="openpyxl")
    cell = lambda i, j: str(df.iat[i, j]).strip()
    lab = next((i for i in range(min(20, len(df)))
                if any(cell(i, j) == "Coincident Index" for j in range(df.shape[1]))), None)
    if lab is None:
        raise ValueError("ESRI: no 'Coincident Index' header")
    grp = next((i for i in range(lab - 1, max(-1, lab - 4), -1)
                if any(cell(i, j) == "Composite Indexes" for j in range(df.shape[1]))), None)
    if grp is None:
        raise ValueError("ESRI: no 'Composite Indexes' group above the labels")
    try:
        col = next(j for j in range(df.shape[1])
                   if cell(lab, j) == "Coincident Index" and cell(grp, j) == "Composite Indexes")
        ycol = next(j for j in range(df.shape[1]) if cell(lab, j) == "Calendar year")
        mcol = next(j for j in range(df.shape[1]) if cell(lab, j) == "Month")
    except StopIteration:
        raise ValueError("ESRI: the year, month or coincident-index column is missing") from None
    body = df.iloc[lab + 1:]
    y = pd.to_numeric(body.iloc[:, ycol], errors="coerce")
    m = pd.to_numeric(body.iloc[:, mcol], errors="coerce")
    v = pd.to_numeric(body.iloc[:, col], errors="coerce")
    out = [(date(int(a), int(b), 1), float(c)) for a, b, c in zip(y, m, v)
           if pd.notna(a) and pd.notna(b) and pd.notna(c) and 1 <= b <= 12]
    if not out:
        raise ValueError("ESRI: no coincident-index values")
    return out


# ---------------------------------------------------------------------------
# fetching
# ---------------------------------------------------------------------------

def _get(client: httpx.Client, url: str) -> httpx.Response:
    resp = client.get(url)
    resp.raise_for_status()
    return resp


def _fetcher(client: httpx.Client) -> Callable[[Spec], list[tuple[date, float]]]:
    """One function per run that fetches a spec's observations. A DGEI workbook
    holds one series per spec here, but is downloaded once."""
    books: dict[str, bytes] = {}

    def fetch(spec: Spec) -> list[tuple[date, float]]:
        if spec.source == "dgei":
            if spec.ref not in books:
                books[spec.ref] = with_backoff(
                    lambda: _get(client, DGEI_URL.format(spec.ref)).content)
            return parse_dgei(books[spec.ref], spec.sheet, spec.block)
        if spec.source == "ecb":
            return parse_ecb_csv(with_backoff(lambda: _get(client, ECB_URL.format(spec.ref)).text))
        if spec.source == "dbnomics":
            return parse_dbnomics(with_backoff(lambda: _get(client, DBNOMICS_URL.format(spec.ref)).json()))
        if spec.source == "esri":
            url = esri_workbook_url(with_backoff(lambda: _get(client, ESRI_LANDING).text))
            return parse_esri_ci(with_backoff(lambda: _get(client, url).content))
        raise ValueError(f"unknown source {spec.source!r}")

    return fetch


def fetch(source: str | None = None, only: str | None = None) -> int:
    """Fetch every series (or one source's, or one series) and upsert it whole.
    Returns the number of series that failed."""
    specs = [s for s in SERIES if (source is None or s.source == source)
             and (only is None or s.series_id == only)]
    if not specs:
        print(f"no such series: {only or source}", file=sys.stderr)
        return 1
    if source is None and only is None:
        prune_items(JOB, [s.series_id for s in SERIES])

    with etl_run(JOB, mode="full", scope={"source": source, "series": only}) as run_id:
        mark_items(run_id, JOB, [s.series_id for s in specs])
        with httpx.Client(timeout=90, headers=HEADERS, follow_redirects=True) as client:
            get = _fetcher(client)
            for spec in specs:
                try:
                    obs = get(spec)
                    rows = [(spec.series_id, d, v, spec.source) for d, v in obs]
                    with connect() as conn, conn.cursor() as cur:
                        n = bulk_insert(cur, UPSERT, rows)
                    mark_item_done(run_id, JOB, spec.series_id, "succeeded", rows_in=len(obs),
                                   rows_out=n, min_date=obs[0][0], max_date=obs[-1][0])
                    print(f"  {spec.series_id:28s} {n:>6,} rows  {obs[0][0]} .. {obs[-1][0]}")
                except Exception as exc:  # noqa: BLE001 - one source failing must not stop the rest
                    mark_item_done(run_id, JOB, spec.series_id, "failed", error=str(exc))
                    print(f"  {spec.series_id:28s} FAILED: {exc}", file=sys.stderr)

    failed = run_failed(run_id)
    if failed:
        print(f"{failed} series failed", file=sys.stderr)
    return failed


def main() -> int:
    ap = argparse.ArgumentParser(description="Fetch the Macro page's non-FRED series")
    ap.add_argument("--source", choices=SOURCES)
    ap.add_argument("--series", help="one series id, e.g. DGEI:EM_CPI")
    args = ap.parse_args()
    return 1 if fetch(source=args.source, only=args.series) else 0


if __name__ == "__main__":
    raise SystemExit(main())
