"""Macro page series built from published parts, and the published series that
came with them. Pure functions only: ingest_macro fetches, this computes, and
each step is tested on data shaped like its source.

Built here (the page labels each "constructed" and says how):

  Japan, 10y real yield    the real compound yield of the longest inflation-
                           indexed JGB (JGBi), from the Japan Securities Dealers
                           Association's average price (JSDA "Reference
                           Statistical Prices", which publishes no JGBi yield)
                           and the coupon in the Ministry of Finance's notices.
  Japan, 10y breakeven     the compound yield of the 10y JGB maturing nearest the
                           JGBi (the MoF's own pairing: JGBi #30, March 2035,
                           against JGB #378, ten days later), less that real
                           yield, both from the same JSDA file.
                           Checked against the MoF's published figures (Debt
                           Management Reports, data Japan Bond Trading):
                             2026-03-31  real 0.515% (MoF 0.514%); #378 2.253%
                                         (MoF's 10y 2.254%); breakeven 1.738%
                                         (MoF 1.740%)
                             2025-03-31  breakeven 1.532% (MoF 1.530%), #29
                                         against #374
  Japan, BBB spread        there is no yen high-yield market (one BB issue in
                           JSDA's rating matrix), so the lowest grade with a
                           market: R&I-rated BBB, the issue-weighted average
                           compound yield at 1 to 5 years remaining, less the
                           JGB par yield at each.
  EM confidence            the median of the OECD's amplitude-adjusted consumer
                           (and business) confidence indices - built to be
                           comparable across countries, 100 = each one's long-
                           run average - for China, India, Brazil, Indonesia,
                           Mexico, Turkey and South Africa. A month counts once
                           six of the seven have reported.

Published, added with them: the Bundesbank's expected real yield on 10y Bunds,
the ECB SPF's long-term inflation expectation, STOXX's VSTOXX history. The
euro-area term premium is backend/core/term_premium.py on the ECB's AAA curve.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
from scipy.optimize import brentq

# ---------------------------------------------------------------------------
# JSDA files
# ---------------------------------------------------------------------------

JSDA_BASE = "https://market.jsda.or.jp/shijyo/saiken/baibai/baisanchi/"
_JSDA_FILE = re.compile(r'(files/\d{4}/(?:\d{2}/)?([RS])(\d{6})\.csv)')


def _norm(text: str) -> str:
    """JSDA's rating matrix ends its lines with a bare CR; its price files with CRLF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def quote_date(file_date: date) -> date:
    """JSDA dates a file by the next business day: its quotes are the previous
    business day's 3 p.m. levels. Holidays are not known here, so the previous
    weekday; a holiday can put a quote a day late, never in the wrong month
    except at a month's first business day."""
    d = file_date - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def jsda_links(html: str) -> dict[tuple[str, date], str]:
    """{(kind, file date): relative path} for every price (S) and rating-matrix
    (R) CSV an archive or index page links."""
    out = {}
    for path, kind, ymd in _JSDA_FILE.findall(html):
        out[(kind, datetime.strptime(ymd, "%y%m%d").date())] = path
    return out


def month_end_files(links: dict[tuple[str, date], str], kind: str,
                    since: date | None = None) -> dict[date, tuple[date, str]]:
    """{first of month: (quote date, path)}: per month, the file whose quotes are
    the month's last, so a month reads its month-end like every other tile."""
    best: dict[date, tuple[date, str]] = {}
    for (k, fd), path in links.items():
        if k != kind:
            continue
        q = quote_date(fd)
        m = date(q.year, q.month, 1)
        if since is not None and m < since:
            continue
        if m not in best or q > best[m][0]:
            best[m] = (q, path)
    return dict(sorted(best.items()))


# Ten-year inflation-indexed JGBs with the deflation floor whose coupon this module
# has from the Ministry of Finance (issue notices and auction pages), with their
# maturity. A month whose longest JGBi is not here falls back to the longest one
# that is; an issue newer than the table is reported so it can be added.
JGBI: dict[int, tuple[float, date]] = {
    24: (0.1, date(2029, 3, 10)),     # MoF notice No. 58, 2020-03-11
    25: (0.2, date(2030, 3, 10)),     # MoF notice of 2020-09-08
    26: (0.005, date(2031, 3, 10)),   # MoF notice No. 61, 2022-03-09
    27: (0.005, date(2032, 3, 10)),   # MoF auction notice, 2023-02-09
    28: (0.005, date(2033, 3, 10)),   # MoF notice No. 154, 2023-06-08
    29: (0.005, date(2034, 3, 10)),   # MoF auction results, 2024-05-20 and 2025-02-12
    30: (0.005, date(2035, 3, 10)),   # MoF auction results, 2025-05-22 to 2026-02-10
    31: (0.6, date(2036, 3, 10)),     # MoF auction notice, 2026-05-01
}

_JGBI_NAME = re.compile(r"^物価連動国債\s*(\d+)$")
_JGB10_NAME = re.compile(r"^長期国債\s*\d+$")     # 10y JGBs; not when-issued (WI) or GX lines


def parse_jsda_prices(text: str) -> tuple[dict[int, float], dict[date, float]]:
    """From a JSDA price file (columns: date, type, code, name, maturity,
    coupon, average compound yield, average price, ...):
      {JGBi issue number: average price} - JSDA gives no JGBi yield (999.999);
      {10y JGB maturity: average compound yield, %}."""
    jgbi, jgb10 = {}, {}
    for row in csv.reader(io.StringIO(_norm(text))):
        if len(row) < 8:
            continue
        name = row[3].strip()
        try:
            if m := _JGBI_NAME.match(name):
                price = float(row[7])
                if 0 < price < 999:
                    jgbi[int(m[1])] = price
            elif _JGB10_NAME.match(name):
                y = float(row[6])
                if -5 < y < 50:
                    jgb10[datetime.strptime(row[4].strip(), "%Y%m%d").date()] = y
        except ValueError:
            continue
    return jgbi, jgb10


def _coupon_dates(settle: date, maturity: date) -> tuple[date, list[date]]:
    """The coupon date on or before `settle` and every one after it to maturity
    (10 March and 10 September)."""
    pays = []
    d = maturity
    while d > settle:
        pays.append(d)
        d = date(d.year, 3, 10) if d.month == 9 else date(d.year - 1, 9, 10)
    return d, sorted(pays)


def jgbi_real_yield(price: float, coupon: float, settle: date, maturity: date) -> float:
    """Real compound yield (semiannual, % a year) of a JGBi from its clean price
    per 100 of indexed principal and its coupon (% a year). Accrued interest is
    added as actual days over the coupon period."""
    prev, pays = _coupon_dates(settle, maturity)
    period = (pays[0] - prev).days
    dirty = price + coupon / 2 * (settle - prev).days / period
    f0 = (pays[0] - settle).days / period

    def pv(y: float) -> float:
        return sum((coupon / 2 + (100.0 if i == len(pays) - 1 else 0.0)) / (1 + y / 2) ** (f0 + i)
                   for i in range(len(pays))) - dirty

    return 100.0 * brentq(pv, -0.10, 0.30)


def parse_mof_par(text: str) -> pd.DataFrame:
    """The MoF's JGB par yields (jgbcme.csv, jgbcme_all.csv): one row per day,
    columns 1..10 (years), % a year. '-' is a maturity not quoted that day."""
    lines = text.splitlines()
    start = next(i for i, l in enumerate(lines) if l.startswith("Date,"))
    df = pd.read_csv(io.StringIO("\n".join(lines[start:])), na_values=["-", ""])
    df["Date"] = pd.to_datetime(df["Date"], format="%Y/%m/%d", errors="coerce")
    df = df.dropna(subset=["Date"]).set_index("Date")
    cols = {f"{n}Y": n for n in range(1, 11)}
    return df[list(cols)].rename(columns=cols).apply(pd.to_numeric, errors="coerce").sort_index()


def par_on(par: pd.DataFrame, day: date) -> pd.Series:
    """The par curve of `day`, or of the last day before it that has one."""
    upto = par.loc[: pd.Timestamp(day)].dropna(how="all")
    if upto.empty:
        raise ValueError(f"MoF par yields: none on or before {day}")
    return upto.iloc[-1]


def par_at(row: pd.Series, years: float) -> float:
    """Par yield at `years`, linear between whole years, flat outside 1-10."""
    pts = row.dropna()
    return float(np.interp(years, pts.index.astype(float), pts.to_numpy(float)))


def jp_real_and_breakeven(prices: dict[int, float], jgb10: dict[date, float], settle: date,
                          par_row: pd.Series | None = None) -> tuple[float, float, int, str] | None:
    """(real yield, breakeven, issue, nominal used) from the longest JGBi with a
    known coupon, or None when no such JGBi is quoted.

    The nominal leg is the one the Ministry of Finance pairs it with: the 10y
    JGB maturing nearest the JGBi (ten days later, in each March cohort), at
    its JSDA compound yield from the same file. Without one within three
    months, the MoF par yield at the JGBi's remaining maturity."""
    known = [n for n in prices if n in JGBI and JGBI[n][1] > settle]
    if not known:
        return None
    n = max(known, key=lambda k: JGBI[k][1])
    coupon, maturity = JGBI[n]
    real = jgbi_real_yield(prices[n], coupon, settle, maturity)
    near = min(jgb10, key=lambda m: abs((m - maturity).days), default=None)
    if near is not None and abs((near - maturity).days) <= 92:
        return real, jgb10[near] - real, n, f"10y JGB maturing {near}"
    if par_row is None:
        return None
    years = (maturity - settle).days / 365.25
    return real, par_at(par_row, years) - real, n, f"MoF par yield at {years:.2f}y"


def unknown_jgbi(prices: dict[int, float]) -> list[int]:
    """Issues quoted that are newer than every issue in JGBI."""
    top = max(JGBI)
    return sorted(n for n in prices if n > top)


def parse_rating_matrix(text: str) -> list[dict]:
    """JSDA rating matrix: one row per agency and remaining-maturity year, then
    seven (rating, average compound yield, s.d., issues, reports) groups. Files
    before about 2016 pad each row to 54 fields and write the agency as '001';
    the groups sit in the same places."""
    out = []
    for row in csv.reader(io.StringIO(_norm(text))):
        if len(row) < 39 or not row[1].strip().isdigit():
            continue
        agency = str(int(row[1]))
        for g in range(7):
            rating, y, _sd, n, _rep = (x.strip() for x in row[4 + 5 * g: 9 + 5 * g])
            if rating and y and n:
                out.append({"agency": agency, "years": int(row[3]), "rating": rating,
                            "yield": float(y), "issues": int(n)})
    return out


def bbb_spread(matrix: list[dict], par_row: pd.Series, agency: str = "1",
               max_years: int = 5, min_issues: int = 5) -> tuple[float, int] | None:
    """(issue-weighted BBB yield less the JGB par yield, % a year; issues) over
    1 to `max_years` remaining, for one agency (1 = R&I). None if thinner than
    `min_issues`."""
    rows = [r for r in matrix if r["agency"] == agency and r["rating"] == "BBB"
            and 1 <= r["years"] <= max_years]
    w = sum(r["issues"] for r in rows)
    if w < min_issues:
        return None
    spread = sum((r["yield"] - par_at(par_row, r["years"])) * r["issues"] for r in rows) / w
    return spread, w


# ---------------------------------------------------------------------------
# OECD confidence, the EM median
# ---------------------------------------------------------------------------

EM_OECD = ("CHN", "IND", "BRA", "IDN", "MEX", "TUR", "ZAF")
EM_MIN_MEMBERS = 6


def parse_oecd_csv(text: str, measure: str) -> pd.DataFrame:
    """OECD SDMX CSV, one measure: months by country."""
    df = pd.read_csv(io.StringIO(text))
    df = df[df["MEASURE"] == measure]
    if df.empty:
        raise ValueError(f"OECD: no {measure} observations in the response")
    p = df.pivot_table(index="TIME_PERIOD", columns="REF_AREA", values="OBS_VALUE")
    p.index = pd.to_datetime(p.index + "-01")
    return p.sort_index()


def em_median(p: pd.DataFrame, members: tuple[str, ...] = EM_OECD,
              min_n: int = EM_MIN_MEMBERS) -> list[tuple[date, float]]:
    """The median across `members` in each month at least `min_n` reported. A
    recent month with fewer is left out rather than read from a thinner set."""
    sub = p.reindex(columns=list(members))
    n = sub.notna().sum(axis=1)
    med = sub.median(axis=1)[n >= min_n].dropna()
    return [(date(t.year, t.month, 1), float(v)) for t, v in med.items()]


# ---------------------------------------------------------------------------
# Bundesbank, STOXX
# ---------------------------------------------------------------------------

_BBK_ROW = re.compile(r"^(\d{4})-(\d{2}),\s*(-?\d+(?:\.\d+)?)\s*,")


def parse_bbk_csv(text: str) -> list[tuple[date, float]]:
    """The Bundesbank API's English CSV: header lines, then 'YYYY-MM,value,flag'."""
    out = []
    for line in text.splitlines():
        if m := _BBK_ROW.match(line.strip()):
            out.append((date(int(m[1]), int(m[2]), 1), float(m[3])))
    if not out:
        raise ValueError("Bundesbank: no observations in the response")
    return out


def parse_stoxx(text: str, symbol: str = "V2TX") -> list[tuple[date, float]]:
    """STOXX historical file: 'Date;Symbol;Indexvalue', dates dd.mm.yyyy."""
    out = []
    for line in text.splitlines():
        parts = [p.strip() for p in line.split(";")]
        if len(parts) < 3 or parts[1] != symbol:
            continue
        try:
            out.append((datetime.strptime(parts[0], "%d.%m.%Y").date(), float(parts[2])))
        except ValueError:
            continue
    if not out:
        raise ValueError(f"STOXX: no {symbol} values in the file")
    return out


def svensson_params(texts: dict[str, str]) -> pd.DataFrame:
    """Month-end Svensson parameters (b0..b3, t1, t2) from the ECB Data Portal's
    daily csvdata, one text per parameter."""
    cols = {}
    for name, text in texts.items():
        df = pd.read_csv(io.StringIO(text))
        s = pd.Series(pd.to_numeric(df["OBS_VALUE"], errors="coerce").to_numpy(),
                      index=pd.to_datetime(df["TIME_PERIOD"])).dropna()
        cols[name] = s
    p = pd.DataFrame(cols).dropna(subset=["b0", "b1", "b2", "t1"]).sort_index()
    return p.groupby(p.index.to_period("M")).last()
