"""Relative value and timing: scored views beside the ten-year anchor, and their
DeepSeek summary and AI story.

A run reads a few dozen series and rebuilds every signal month by month, a few
seconds' work, so it runs in a background thread and is polled, like a forecast
run, and is stored (relative_value_run). The summary is a DeepSeek call of ten to
thirty seconds; it runs as a task on the event loop, is polled the same way, and
is stored only once every number in it has been found in the data it was given
(backend/app/ai/summarise.py). A stored summary is reused for the same run and
model unless a new one is asked for.

The AI story (backend/app/ai/story.py) is the longer note - executive summary,
macro environment, the most pronounced views and how to act on them, portfolio
implications, a quantitative appendix - written and checked the same way and
stored in relative_value_story. The figures the page sets beside it (net
exposures, indicators, co-movements) are computed from the run when served.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.app import db
from backend.app.ai import providers, story as ai_story, summarise
from backend.pipeline import macro_docs

router = APIRouter()

_JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()
_KEEP_SECONDS = 3600
_TASKS: set[asyncio.Task] = set()       # held so a running summary is not collected


class RunRequest(BaseModel):
    assumptions: dict[str, Any] | None = None


class SummaryRequest(BaseModel):
    run_id: str | None = None
    force: bool = False


class StoryRequest(BaseModel):
    run_id: str | None = None
    force: bool = False


def _prune() -> None:
    cutoff = time.time() - _KEEP_SECONDS
    for k in [k for k, j in _JOBS.items() if j["started"] < cutoff]:
        _JOBS.pop(k, None)


def _new_job(kind: str) -> str:
    with _LOCK:
        _prune()
        job_id = str(uuid.uuid4())
        _JOBS[job_id] = {"kind": kind, "status": "running", "started": time.time(),
                         "messages": [], "result": None, "error": None}
    return job_id


def _job(job_id: str, kind: str) -> dict:
    with _LOCK:
        job = _JOBS.get(job_id)
        if job is None or job["kind"] != kind:
            raise HTTPException(404, "no such job (jobs are kept for an hour; results are stored)")
        return {"job_id": job_id, "status": job["status"],
                "elapsed": round(time.time() - job["started"], 1),
                "messages": list(job["messages"]), "result": job["result"], "error": job["error"]}


def _json(x):
    return json.loads(x) if isinstance(x, str) else x


def _summary_row(r: dict | None) -> dict | None:
    if r is None:
        return None
    return {"summary_id": r["summary_id"], "run_id": r["run_id"],
            "created_at": r["created_at"].isoformat(), "model": r["model"],
            "content": _json(r["content"]), "attempts": r["attempts"],
            "usage": {"prompt_tokens": r["prompt_tokens"], "cached_tokens": r["cached_tokens"],
                      "completion_tokens": r["completion_tokens"]}}


async def _latest_summary(run_id: str, model: str | None = None,
                          payload_sha: str | None = None) -> dict | None:
    q = ("SELECT summary_id, run_id, created_at, model, content, attempts, prompt_tokens, "
         "cached_tokens, completion_tokens FROM relative_value_summary WHERE run_id = $1")
    args: list = [run_id]
    if model:
        args.append(model)
        q += f" AND model = ${len(args)}"
    if payload_sha:
        args.append(payload_sha)
        q += f" AND payload_sha = ${len(args)}"
    return _summary_row(await db.fetchrow(q + " ORDER BY created_at DESC LIMIT 1", *args))


async def _run_row(run_id: str | None, history: bool = False) -> dict | None:
    """A stored run. Its macro history - a few hundred kilobytes of monthly series
    for the Macro page - is left in the database unless asked for, so the
    scorecard, the summary and the overview do not carry it."""
    result = "result" if history else "result - 'macro_history' AS result"
    if run_id:
        row = await db.fetchrow(f"SELECT run_id, created_at, {result} FROM relative_value_run "
                                "WHERE run_id = $1", run_id)
    else:
        row = await db.fetchrow(f"SELECT run_id, created_at, {result} FROM relative_value_run "
                                "ORDER BY created_at DESC LIMIT 1")
    if row is None:
        return None
    return {**_json(row["result"]), "run_id": row["run_id"],
            "created_at": row["created_at"].isoformat()}


# ---------------------------------------------------------------------------
# runs
# ---------------------------------------------------------------------------

@router.get("/defaults")
async def defaults() -> dict:
    """The default assumptions, the views, and whether a summary can be asked for."""
    from backend.pipeline import relative_value as prv
    return {"assumptions": prv.Assumptions().as_dict(),
            "views": [{"id": v.id, "label": v.label, "long": v.long, "short": v.short,
                       "hedge": v.hedge_long, "s_growth": v.s_growth,
                       "s_inflation": v.s_inflation, "note": v.note} for v in prv.VIEWS],
            "summary": {"configured": providers.has_api_key(), "model": providers.DEFAULT_MODEL}}


@router.get("/latest")
async def latest() -> dict | None:
    """The most recent stored run with its latest summary, or null before the first run."""
    run = await _run_row(None)
    if run is None:
        return None
    run["summary"] = await _latest_summary(run["run_id"])
    return run


@router.get("/macro")
async def macro() -> dict | None:
    """Return Forecasts > Macro: the latest run's macro history, with the parts of
    the scorecard the page sets beside it. Null before the first run; `history`
    is null for a run stored before the history was added. Each variable comes
    with its popout text (source and construction) from macro_docs, added here
    rather than stored, so a correction reaches runs already on disk."""
    run = await _run_row(None, history=True)
    if run is None:
        return None
    return {
        "run_id": run["run_id"], "created_at": run["created_at"],
        "data_as_of": run.get("data_as_of"), "assumptions": run.get("assumptions"),
        "macro": run.get("macro"),
        "views": [{"id": v["id"], "label": v["label"], "long": v["long"], "short": v["short"],
                   "hedge": v.get("hedge"), "score": v.get("score"), "stance": v.get("stance"),
                   "value_z": (v["signals"].get("value") or {}).get("z"),
                   "carry_z": (v["signals"].get("carry") or {}).get("z"),
                   "trend_z": (v["signals"].get("trend") or {}).get("z"),
                   "macro_z": (v["signals"].get("macro") or {}).get("z")}
                  for v in run.get("views", [])],
        "history": macro_docs.with_docs(run.get("macro_history")),
    }


@router.get("/runs")
async def runs(limit: int = 20) -> list[dict]:
    rows = await db.fetch("SELECT run_id, created_at, as_of, data_as_of, forecast_run_id, assumptions "
                          "FROM relative_value_run ORDER BY created_at DESC LIMIT $1",
                          max(1, min(limit, 100)))
    return [{"run_id": r["run_id"], "created_at": r["created_at"].isoformat(),
             "as_of": r["as_of"].isoformat() if r["as_of"] else None,
             "data_as_of": r["data_as_of"].isoformat() if r["data_as_of"] else None,
             "forecast_run_id": r["forecast_run_id"], "assumptions": _json(r["assumptions"])}
            for r in rows]


@router.get("/runs/{run_id}")
async def run_by_id(run_id: str) -> dict:
    run = await _run_row(run_id)
    if run is None:
        raise HTTPException(404, f"no stored run {run_id}")
    run["summary"] = await _latest_summary(run_id)
    return run


def _work(job_id: str, req: RunRequest) -> None:
    from backend.pipeline import relative_value as prv

    def say(msg: str) -> None:
        with _LOCK:
            _JOBS[job_id]["messages"].append(msg)

    try:
        result = prv.run(req.assumptions, progress=say, persist=True)
        result.pop("macro_history", None)      # stored; GET /macro serves it
        with _LOCK:
            _JOBS[job_id].update(status="succeeded", result={**result, "summary": None})
    except Exception as exc:
        with _LOCK:
            _JOBS[job_id].update(status="failed", error=f"{type(exc).__name__}: {exc}")


@router.post("/run")
async def start(req: RunRequest) -> dict:
    from backend.pipeline import relative_value as prv
    try:
        prv.Assumptions.from_dict(req.assumptions)
    except (ValueError, TypeError) as exc:
        raise HTTPException(422, str(exc))
    job_id = _new_job("run")
    threading.Thread(target=_work, args=(job_id, req), daemon=True,
                     name=f"relative-{job_id[:8]}").start()
    return {"job_id": job_id}


@router.get("/run/{job_id}")
async def status(job_id: str) -> dict:
    return _job(job_id, "run")


# ---------------------------------------------------------------------------
# the summary
# ---------------------------------------------------------------------------

async def _summarise(job_id: str, run: dict) -> None:
    try:
        out = await summarise.summarise(run)
        u = out["usage"]
        row = await db.fetchrow(
            "INSERT INTO relative_value_summary (run_id, model, payload_sha, content, attempts, "
            "prompt_tokens, cached_tokens, completion_tokens) "
            "VALUES ($1, $2, $3, $4::jsonb, $5, $6, $7, $8) "
            "RETURNING summary_id, run_id, created_at, model, content, attempts, prompt_tokens, "
            "cached_tokens, completion_tokens",
            run["run_id"], out["model"], out["payload_sha"], json.dumps(out["content"]),
            out["attempts"], u["prompt_tokens"], u["cached_tokens"], u["completion_tokens"])
        with _LOCK:
            _JOBS[job_id].update(status="succeeded", result=_summary_row(row))
    except summarise.SummaryError as exc:
        with _LOCK:
            _JOBS[job_id].update(status="failed", error=str(exc),
                                 result={"unverified": exc.unverified})
    except providers.LLMError as exc:
        with _LOCK:
            _JOBS[job_id].update(status="failed", error=str(exc))
    except Exception as exc:  # noqa: BLE001 - a failed summary must end its job, not hang it
        with _LOCK:
            _JOBS[job_id].update(status="failed", error=f"{type(exc).__name__}: {exc}")


@router.post("/summary")
async def summary(req: SummaryRequest) -> dict:
    """The stored summary of a run, or a job that writes one.

    Returns {"summary": ...} when a summary of the same data by the same model is
    stored and no new one was asked for, otherwise {"job_id": ...} to poll."""
    if not providers.has_api_key():
        raise HTTPException(503, "No DeepSeek API key is configured on the server "
                                 "(set DEEPSEEK_API_KEY).")
    run = await _run_row(req.run_id)
    if run is None:
        raise HTTPException(404, "no relative-value run to summarise; run the scores first")
    if not req.force:
        sha = summarise.payload_sha(summarise.payload(run))
        cached = await _latest_summary(run["run_id"], providers.DEFAULT_MODEL, sha)
        if cached:
            return {"summary": cached}
    job_id = _new_job("summary")
    task = asyncio.create_task(_summarise(job_id, run))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return {"job_id": job_id}


@router.get("/summary/{job_id}")
async def summary_status(job_id: str) -> dict:
    return _job(job_id, "summary")


# ---------------------------------------------------------------------------
# the AI story
# ---------------------------------------------------------------------------

_STORY_COLS = ("story_id, run_id, created_at, model, payload_sha, content, attempts, prompt_tokens, "
               "cached_tokens, completion_tokens")


def _story_row(r: dict, run: dict, facts: dict | None = None, sha: str | None = None) -> dict:
    """A stored story with the facts it was built on, recomputed from its run.
    `current` is false when today's extract of the run differs from the one the
    story was written from (the run is the same; the code that reads it moved)."""
    return {"story_id": r["story_id"], "run_id": r["run_id"],
            "created_at": r["created_at"].isoformat(), "model": r["model"],
            "content": _json(r["content"]), "attempts": r["attempts"],
            "usage": {"prompt_tokens": r["prompt_tokens"], "cached_tokens": r["cached_tokens"],
                      "completion_tokens": r["completion_tokens"]},
            "current": r["payload_sha"] == (sha or ai_story.sha(run)),
            "facts": facts or ai_story.facts(run),
            "data_as_of": run.get("data_as_of")}


async def _latest_story(run_id: str, model: str | None = None,
                        payload_sha: str | None = None) -> dict | None:
    q = f"SELECT {_STORY_COLS} FROM relative_value_story WHERE run_id = $1"
    args: list = [run_id]
    if model:
        args.append(model)
        q += f" AND model = ${len(args)}"
    if payload_sha:
        args.append(payload_sha)
        q += f" AND payload_sha = ${len(args)}"
    return await db.fetchrow(q + " ORDER BY created_at DESC LIMIT 1", *args)


async def _write_story(job_id: str, run: dict) -> None:
    def say(msg: str) -> None:
        with _LOCK:
            _JOBS[job_id]["messages"].append(msg)
    try:
        say("DeepSeek is writing the story")
        out = await ai_story.write(run)
        u = out["usage"]
        row = await db.fetchrow(
            "INSERT INTO relative_value_story (run_id, model, payload_sha, content, attempts, "
            "prompt_tokens, cached_tokens, completion_tokens) "
            "VALUES ($1, $2, $3, $4::jsonb, $5, $6, $7, $8) "
            f"RETURNING {_STORY_COLS}",
            run["run_id"], out["model"], out["payload_sha"], json.dumps(out["content"]),
            out["attempts"], u["prompt_tokens"], u["cached_tokens"], u["completion_tokens"])
        with _LOCK:
            _JOBS[job_id].update(status="succeeded",
                                 result=_story_row(row, run, out["facts"], out["payload_sha"]))
    except ai_story.StoryError as exc:
        with _LOCK:
            _JOBS[job_id].update(status="failed", error=str(exc),
                                 result={"unverified": exc.unverified})
    except providers.LLMError as exc:
        with _LOCK:
            _JOBS[job_id].update(status="failed", error=str(exc))
    except Exception as exc:  # noqa: BLE001 - a failed story must end its job, not hang it
        with _LOCK:
            _JOBS[job_id].update(status="failed", error=f"{type(exc).__name__}: {exc}")


@router.get("/story")
async def story_latest(run_id: str | None = None) -> dict | None:
    """The latest stored story of a run (the latest run by default), whatever
    extract it was written from, or null. Never calls the model."""
    run = await _run_row(run_id, history=True)
    if run is None:
        return None
    row = await _latest_story(run["run_id"])
    return None if row is None else _story_row(row, run)


@router.post("/story")
async def story(req: StoryRequest) -> dict:
    """The stored story of a run, or a job that writes one.

    Returns {"story": ...} when a story of the same extract by the same model is
    stored and no new one was asked for, otherwise {"job_id": ...} to poll."""
    if not providers.has_api_key():
        raise HTTPException(503, "No DeepSeek API key is configured on the server "
                                 "(set DEEPSEEK_API_KEY).")
    run = await _run_row(req.run_id, history=True)
    if run is None:
        raise HTTPException(404, "no relative-value run to write about; run the scores first")
    if not req.force:
        sha = ai_story.sha(run)
        cached = await _latest_story(run["run_id"], providers.DEFAULT_MODEL, sha)
        if cached:
            return {"story": _story_row(cached, run, sha=sha)}
    job_id = _new_job("story")
    task = asyncio.create_task(_write_story(job_id, run))
    _TASKS.add(task)
    task.add_done_callback(_TASKS.discard)
    return {"job_id": job_id}


@router.get("/story/{job_id}")
async def story_status(job_id: str) -> dict:
    return _job(job_id, "story")
