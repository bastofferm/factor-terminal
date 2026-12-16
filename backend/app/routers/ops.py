"""Operations: how current the data is, and one button that makes it current.

The nightly chain already exists as `python -m backend.pipeline.scheduler --once`.
What was missing was a way to see, without a terminal, whether last night's run
happened and what it left behind — and a way to run it now when it did not.

The chain runs as a **subprocess**, not inside the API. Two reasons. It is
synchronous, CPU-bound and minutes long, so running it in the event loop would
freeze every other request for its duration. And it is the same command a person
would type, so a refresh started from the browser and one started from a shell are
the same run with the same exit code, rather than two code paths that can disagree.

Only one refresh runs at a time. A second request while one is in flight is
refused with the running job's id rather than queued: two concurrent chains would
race on the same watermarks and the loser would write a partial panel.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException

from backend.app import db

router = APIRouter()

REPO_ROOT = Path(__file__).resolve().parents[3]

# The chain, in the order the scheduler runs it. Held here as well so the interface
# can draw the whole sequence before the first line of log arrives — a progress list
# that materialises stage by stage tells you nothing about how much is left.
#
# `detail` is the line under the label; `body` is what the row expands to. The
# longer text lives here rather than in the page for the same reason the stage list
# does: this is the file that has to change when the chain changes, and a
# description that lives next to the thing it describes is one that gets updated
# with it. `reads` and `writes` are the part people actually come looking for —
# "which table did that stage touch" is the first question a stale number raises.
# `reads` is prose and `writes` is a table list, deliberately: that question is
# only ever asked about what a stage wrote.
STAGES: list[dict[str, Any]] = [
    {"key": "sync_warehouse", "label": "Mirror the warehouse",
     "detail": "Equity, fund and FX prices over postgres_fdw, plus the security "
               "catalogue. Runs first because it seeds the registries the ingests "
               "then refresh.",
     "command": "python -m backend.pipeline.sync",
     "fatal": True,
     "reads": "the xbrl_sec warehouse, schema sec, over postgres_fdw",
     "writes": "ref_instrument · ref_level_series · ref_security · "
               "fact_input_return · fact_input_level · fact_input_fx · "
               "fact_reference_factor · ref_calendar",
     "body": [
         "Nine steps, each one a single INSERT … SELECT across the foreign-data "
         "wrapper, so no row is marshalled through Python. Two seed registries — "
         "the instrument list from the warehouse's cross-asset universe, the "
         "level-series list from its macro catalogue — and the rest move data: "
         "returns, macro levels, FX, and the Fama-French reference datasets.",
         "Every transfer resumes from its own watermark, the newest date already "
         "stored for that table, so a nightly run moves one day and a first run "
         "moves fifteen years.",
         "The 5,376 US and 4,500 JP equity names are deliberately not mirrored. "
         "That is 31M rows for a tool that examines one security at a time, so "
         "single names are pulled on demand instead.",
     ]},
    {"key": "ingest_yahoo", "label": "Fetch the factor universe",
     "detail": "Total-return fund and index prices from Yahoo for every instrument "
               "a factor is built from.",
     "command": "python -m backend.pipeline.ingest_yahoo",
     "fatal": True,
     "reads": "Yahoo Finance",
     "writes": "fact_input_return",
     "body": [
         "Covers what the warehouse does not carry: regional total-return equity "
         "ETFs, where the warehouse holds only price-return index levels, and UK "
         "gilts. A factor built on a price-return index quietly drops the "
         "dividend, which is most of the difference between two regional equity "
         "blocks.",
         "Incremental, but every run re-fetches the last five stored days and "
         "overwrites them, so a day missing from one run or a price that was "
         "still moving is repaired by the next. A bar is stored only once its "
         "exchange's session has closed, and returns are computed from the "
         "stored adjusted closes. Every request is retried with backoff.",
         "A symbol that has stopped publishing shows up here as a failed "
         "download and does not fail the stage. It becomes visible two stages "
         "later, when coverage marks it no longer live.",
     ]},
    {"key": "ingest_fred", "label": "Fetch the level series",
     "detail": "Treasury curves, the ICE BofA spread ladder, policy rates and the "
               "financial-conditions indices from FRED.",
     "command": "python -m backend.pipeline.ingest_fred",
     "fatal": True,
     "reads": "the FRED REST API at stlouisfed.org",
     "writes": "fact_input_level",
     "body": [
         "Levels, not returns: a yield curve and a spread ladder are stored as "
         "the levels they are, and the factor definitions difference them where a "
         "difference is what the factor means.",
         "This is what closes the liquidity and stress gap. TED and LIBOR-OIS are "
         "discontinued, so funding stress has to come from SOFR-based rates and "
         "the Fed and St. Louis financial-conditions indices instead.",
         "Series ids are stored namespaced — FRED:SOFR — matching the warehouse "
         "convention, so the two sources cannot collide on a shared name.",
     ]},
    {"key": "ingest_macro", "label": "Fetch the Macro page series",
     "detail": "Emerging-market aggregates from the Dallas Fed, euro-area GDP and "
               "unemployment from the ECB, Japanese CPI and the coincident index.",
     "command": "python -m backend.pipeline.ingest_macro",
     "fatal": False,
     "reads": "the Dallas Fed's DGEI workbooks, the ECB Data Portal, DBnomics and the "
              "Cabinet Office's ESRI pages",
     "writes": "fact_input_level",
     "body": [
         "Descriptive series for Return Forecasts > Macro. No factor and no score "
         "reads them, so a publisher that is down shows as a warning here and does "
         "not stop the chain.",
         "They used to come from the warehouse, whose copies of euro-area GDP, "
         "Japanese CPI and Japan's coincident index had stopped. Emerging-market "
         "prices, output, unemployment and rates come from the Dallas Fed's "
         "Database of Global Economic Indicators, which FRED carries only in part.",
         "Every series is fetched whole and overwritten, because the sources "
         "revise. They are revised figures dated by the period they describe, not "
         "first releases.",
     ]},
    {"key": "liveness", "label": "Re-check coverage",
     "detail": "Recomputes each instrument's last observation and liveness so the "
               "gate sees what the two ingests just fetched.",
     "command": "python -m backend.pipeline.sync",
     "fatal": True,
     "reads": "the instrument returns, as they now stand",
     "writes": "ref_instrument (first_obs, last_obs, n_obs, is_live) · ref_calendar",
     "body": [
         "The same nine steps as stage 1, run again. The transfers are no-ops the "
         "second time — no watermark has moved — and the point is the last two "
         "steps, which could not see the Yahoo and FRED rows the first time "
         "because those rows did not exist yet.",
         "Coverage recomputes each instrument's first and last observation and "
         "sets it live when its last observation is inside the staleness window. "
         "The calendar is then rebuilt with the count of live instruments per "
         "day.",
         "This is a gate rather than a report. A stale instrument silently "
         "poisons a covariance matrix: it contributes zero variance and zero "
         "correlation, and nothing about the output looks wrong.",
     ]},
    {"key": "build_factors", "label": "Build the forty factors",
     "detail": "Constructs every factor and both bases — raw excess returns and "
               "the block-hierarchy residuals.",
     "command": "python -m backend.pipeline.build_factors",
     "fatal": True,
     "reads": "the instrument returns, macro levels and FX the stages above stored",
     "writes": "ref_factor · fact_factor_return (ret_excess and ret_orth)",
     "body": [
         "Each factor is a formula over named instruments, evaluated on one "
         "shared calendar. They are built in ascending hierarchy order, so a "
         "factor is only ever residualised against factors that already exist.",
         "Two bases are written for every day. ret_excess is the raw excess "
         "return; ret_orth is what is left after projecting out the factors named "
         "in that factor's orth list. Downstream code chooses which one it wants "
         "rather than having the choice made for it here.",
         "The projection runs on a trailing window by default. A full-sample "
         "residualisation would be exactly orthogonal and would put today's "
         "information into a 2016 factor value — flattering the model precisely "
         "where it is being judged.",
     ]},
    {"key": "diagnostics", "label": "Run the stationarity battery",
     "detail": "Advisory, not fatal: a warning on one factor does not stop the run, "
               "and the estimator reads the verdicts itself.",
     "command": "python -m backend.pipeline.run_diagnostics",
     "fatal": False,
     "reads": "the factor returns just built, and the instrument returns",
     "writes": "fact_series_diagnostics",
     "body": [
         "Every factor and every instrument is tested twice: over its full "
         "history, and over the trailing estimation window. A series can be "
         "perfectly well behaved across twenty years and broken over the last six "
         "months, and it is the recent window that governs whether today's risk "
         "number can be trusted.",
         "A battery rather than one test, because ADF alone rejects the unit root "
         "on daily returns essentially always. ADF and KPSS are read jointly; "
         "Zivot-Andrews decides whether a disagreement is a break rather than a "
         "root; variance ratios and Ljung-Box catch stale or smoothed pricing; "
         "ARCH-LM is recorded as an estimator-choice signal rather than a "
         "violation, since a GARCH process is strictly stationary; and the "
         "zero-return share catches illiquidity, which is the cheapest check and "
         "often the most telling.",
         "Nothing here stops the chain. The verdicts are stored and the estimator "
         "reads them, which is the only place a judgement about a series can "
         "actually change a number.",
     ]},
]

# The scheduler logs one line per stage transition. Parsing its own output rather
# than instrumenting it keeps the browser and a terminal looking at the same thing.
_START = re.compile(r"start (\w+)$")
_OK = re.compile(r"(\w+) ok in ([\d.]+)s$")
_FAILED = re.compile(r"(\w+) finished with (\d+) failure")
_RAISED = re.compile(r"(\w+) raised$")

MAX_LOG_LINES = 400


class Refresh:
    """One run of the chain. There is at most one of these alive at a time."""

    def __init__(self, full: bool) -> None:
        self.run_id = uuid.uuid4().hex[:12]
        # A second id, and a real UUID, because this one goes in the database.
        # The short one is the handle the Operations page polls on and is not
        # worth changing; etl_run.run_id is typed uuid and would reject it.
        self.etl_run_id = uuid.uuid4()
        # False once the opening insert has failed, so the closing update does
        # not go looking for a row that was never written.
        self._recorded = True
        self.full = full
        self.started_at = datetime.now(timezone.utc)
        self.started_monotonic = time.monotonic()
        self.finished_at: datetime | None = None
        self.status = "running"
        self.returncode: int | None = None
        self.log: list[str] = []
        self.stages = {s["key"]: {"state": "pending", "seconds": None, "note": None}
                       for s in STAGES}
        self._proc: asyncio.subprocess.Process | None = None

    # -- state ----------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        elapsed = ((self.finished_at - self.started_at).total_seconds()
                   if self.finished_at else time.monotonic() - self.started_monotonic)
        return {
            "run_id": self.run_id,
            "full": self.full,
            "status": self.status,
            "returncode": self.returncode,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "elapsed_seconds": round(elapsed, 1),
            "stages": [{**s, **self.stages[s["key"]]} for s in STAGES],
            "log": self.log[-MAX_LOG_LINES:],
        }

    # -- execution ------------------------------------------------------------

    async def run(self) -> None:
        await self._record_start()
        try:
            cmd = [sys.executable, "-m", "backend.pipeline.scheduler", "--once"]
            if self.full:
                cmd.append("--full")
            try:
                self._proc = await asyncio.create_subprocess_exec(
                    *cmd, cwd=str(REPO_ROOT),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                )
            except Exception as exc:                              # pragma: no cover
                self._finish("failed", None, f"could not start the refresh: {exc}")
                return

            assert self._proc.stdout is not None
            async for raw in self._proc.stdout:
                self._consume(raw.decode("utf-8", "replace").rstrip())

            rc = await self._proc.wait()
            # Any stage still marked running when the process exits died with it.
            for state in self.stages.values():
                if state["state"] == "running":
                    state["state"] = "failed"
            self._finish("ok" if rc == 0 else "failed", rc)
        finally:
            # In a finally so the row closes on the paths that do not reach the
            # bottom: a subprocess that would not start, a cancel, a raise.
            # A refresh left at 'running' for ever is worse than no row at all,
            # because Data Health would go on reporting it as in progress.
            await self._record_finish()

    def _consume(self, line: str) -> None:
        if not line:
            return
        self.log.append(line)
        if len(self.log) > MAX_LOG_LINES * 2:
            del self.log[:-MAX_LOG_LINES]

        if m := _START.search(line):
            self._set(m.group(1), state="running")
        elif m := _OK.search(line):
            self._set(m.group(1), state="ok", seconds=round(float(m.group(2)), 1))
        elif m := _FAILED.search(line):
            self._set(m.group(1), state="failed",
                      note=f"{m.group(2)} item(s) failed")
        elif m := _RAISED.search(line):
            self._set(m.group(1), state="failed", note="the stage raised")

    def _set(self, key: str, **fields: Any) -> None:
        if key in self.stages:
            self.stages[key].update(fields)

    # -- the run's own row ----------------------------------------------------

    async def _record_start(self) -> None:
        """Open a row for the refresh itself.

        Each of the seven stages already writes one, which is why Data Health has
        always been able to say what a refresh *did*. What it could not say is
        that a refresh happened: the seven arrive as seven unrelated jobs,
        indistinguishable from the nightly chain or from someone running one
        stage by hand, and a refresh that fell over before its first stage left
        no trace whatsoever.

        Recording it cannot be allowed to stop it. A refresh that runs and is
        not written down is a worse outcome than a missing row, so a failure
        here goes to the log the operator is already watching and the chain
        carries on.
        """
        try:
            await db.execute(
                "INSERT INTO etl_run (run_id, job, mode, scope, started_at) "
                "VALUES ($1, 'refresh', $2, $3, $4)",
                self.etl_run_id, "full" if self.full else "incremental",
                json.dumps({"source": "operations",
                            "stages": [s["key"] for s in STAGES]}),
                self.started_at)
        except Exception as exc:                                  # pragma: no cover
            self._recorded = False
            self.log.append(f"note: this run could not be recorded in etl_run "
                            f"({exc}); its stages will still appear.")

    async def _record_finish(self) -> None:
        """Close it, with what each stage came to.

        `partial` is the case worth keeping: the chain can exit zero with an
        advisory stage failed, and calling that a success would hide exactly
        the failures that were designed not to stop the run.
        """
        if not self._recorded:
            return
        states = {s["key"]: self.stages[s["key"]]["state"] for s in STAGES}
        failed = [k for k, v in states.items() if v == "failed"]
        status = ("failed" if self.status == "failed"
                  else "partial" if failed else "succeeded")
        error = None
        if failed:
            error = f"stage(s) failed: {', '.join(failed)}"
        try:
            await db.execute(
                "UPDATE etl_run SET status=$2, finished_at=$3, n_failed=$4, "
                "error=$5, scope=$6 WHERE run_id=$1",
                self.etl_run_id, status,
                self.finished_at or datetime.now(timezone.utc), len(failed),
                error,
                json.dumps({"source": "operations",
                            "full": self.full,
                            "returncode": self.returncode,
                            "stages": states}))
        except Exception as exc:                                  # pragma: no cover
            self.log.append(f"note: this run's row could not be closed ({exc}).")

    def _finish(self, status: str, rc: int | None, note: str | None = None) -> None:
        self.status = status
        self.returncode = rc
        self.finished_at = datetime.now(timezone.utc)
        if note:
            self.log.append(note)

    def cancel(self) -> bool:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            return True
        return False


_current: Refresh | None = None
_task: asyncio.Task | None = None


# ---------------------------------------------------------------------------
# freshness
# ---------------------------------------------------------------------------

@router.get("/status")
async def status() -> dict:
    """How current each layer of the model is, and what last night's run did.

    Age is measured in calendar days against the newest observation anywhere in the
    panel, not against today, so a Sunday does not paint the whole page stale.
    """
    as_of = await db.fetchval("SELECT max(date) FROM fact_input_return")

    # `nightly` separates the layers the chain is responsible for from the ones it
    # is not. Securities are pulled the first time somebody estimates one and are
    # never refreshed on a schedule, so their age is a fact about who has been
    # using the Loadings Lab — not a symptom. Scoring them as stale would put a red
    # number on a page whose whole job is to say whether anything is wrong.
    layers = await db.fetch(
        """
        SELECT 'Instrument returns' AS layer, true AS nightly,
               max(date) AS last_date, count(*) AS n_rows,
               count(DISTINCT instrument_id) AS n_series
          FROM fact_input_return
         WHERE instrument_id IN (SELECT instrument_id FROM ref_instrument
                                  WHERE role IN ('factor_input', 'both'))
        UNION ALL
        SELECT 'Level series', true, max(date), count(*), count(DISTINCT series_id)
          FROM fact_input_level
        UNION ALL
        SELECT 'Factor returns', true, max(date), count(*), count(DISTINCT factor_id)
          FROM fact_factor_return
        UNION ALL
        SELECT 'Securities (on demand)', false, max(date), count(*),
               count(DISTINCT instrument_id)
          FROM fact_input_return
         WHERE instrument_id IN (SELECT instrument_id FROM ref_instrument
                                  WHERE role = 'analysis')
        """
    )

    # One row per job: when it last finished, how it went, how long it took. The
    # DISTINCT ON picks the newest run of each job rather than the newest 25 runs
    # overall, which is what a freshness panel actually needs.
    jobs = await db.fetch(
        """
        SELECT DISTINCT ON (job)
               job, mode, status, started_at, finished_at, rows_out, n_failed, error,
               EXTRACT(EPOCH FROM (COALESCE(finished_at, now()) - started_at))
                   ::double precision AS duration_seconds
          FROM etl_run
         ORDER BY job, started_at DESC
        """
    )

    stale = await db.fetch(
        """
        SELECT instrument_id, source_ticker, last_obs, is_live,
               (SELECT max(date) FROM fact_input_return) - last_obs AS days_behind
          FROM ref_instrument
         WHERE role IN ('factor_input', 'both')
           AND is_live
           AND last_obs < (SELECT max(date) FROM fact_input_return) - 5
         ORDER BY last_obs
         LIMIT 25
        """
    )

    return {
        "as_of": as_of,
        "layers": layers,
        "jobs": jobs,
        "stale_instruments": stale,
        "stages": STAGES,
        "refresh": _current.snapshot() if _current else None,
    }


# ---------------------------------------------------------------------------
# refresh
# ---------------------------------------------------------------------------

@router.post("/refresh")
async def start_refresh(full: bool = False) -> dict:
    """Run the nightly chain now.

    `full` ignores the watermarks and re-fetches every history from the start. It
    is minutes rather than seconds and is only needed after a schema change or a
    vendor restatement; the daily path is the default.
    """
    global _current, _task

    if _current and _current.status == "running":
        raise HTTPException(
            status_code=409,
            detail=f"a refresh is already running (run {_current.run_id})",
        )

    _current = Refresh(full=full)
    _task = asyncio.create_task(_current.run())
    return _current.snapshot()


@router.get("/refresh")
async def refresh_status() -> dict:
    """Progress of the current or most recent refresh."""
    if not _current:
        return {"status": "idle", "stages": [{**s, "state": "pending",
                                              "seconds": None, "note": None}
                                             for s in STAGES], "log": []}
    return _current.snapshot()


@router.post("/refresh/cancel")
async def cancel_refresh() -> dict:
    """Stop a running refresh.

    The chain stops between stages rather than mid-write: each stage commits its own
    transaction, so a cancelled run leaves the stages that finished intact and the
    rest untouched. That is why cancelling is safe and why the next run picks up
    from the watermarks rather than starting over.
    """
    if not _current or _current.status != "running":
        raise HTTPException(status_code=409, detail="no refresh is running")
    if not _current.cancel():
        raise HTTPException(status_code=409, detail="the refresh already finished")
    return {"cancelled": _current.run_id}
