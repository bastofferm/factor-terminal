"""Reference data and data-health endpoints."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from backend.app import db, runs as rundetail

router = APIRouter()


@router.get("/blocks")
async def blocks() -> list[dict]:
    return await db.fetch(
        """
        SELECT b.block_id, b.name, b.sort_order, b.description,
               count(f.factor_id) FILTER (WHERE f.is_active) AS n_factors
        FROM ref_factor_block b
        LEFT JOIN ref_factor f USING (block_id)
        WHERE b.block_id <> 'sector'
        GROUP BY b.block_id, b.name, b.sort_order, b.description
        ORDER BY b.sort_order
        """
    )


@router.get("/factors")
async def factors(role: str = "core") -> list[dict]:
    """Every active factor with its construction, coverage and latest verdict.

    `role` 'core' (the default) is the forty-factor model; 'sector' the sector
    factors a single stock may add; 'all' both.
    """
    return await db.fetch(
        """
        SELECT f.factor_id, f.block_id, f.name, f.hierarchy_level, f.version,
               f.orthogonalize_against, f.construction, f.role,
               c.first_date, c.last_date, c.n_obs,
               round((c.sd_ann * 100)::numeric, 2) AS vol_pct,
               d.verdict, d.verdict_reason, d.flags
        FROM ref_factor f
        LEFT JOIN (
            -- Orthogonalised, matching the Factor Explorer. The raw figure is on
            -- the /raw page and in each factor's profile.
            SELECT factor_id, min(date) AS first_date, max(date) AS last_date,
                   count(*) AS n_obs,
                   stddev_samp(ret_orth) * sqrt(252) AS sd_ann
            FROM fact_factor_return WHERE ret_orth IS NOT NULL GROUP BY 1
        ) c USING (factor_id)
        LEFT JOIN (
            SELECT DISTINCT ON (series_key) series_key, verdict, verdict_reason, flags
            FROM fact_series_diagnostics
            WHERE series_type = 'factor' AND window_days = 0
            ORDER BY series_key, as_of_date DESC
        ) d ON d.series_key = f.factor_id
        WHERE f.is_active AND ($1 = 'all' OR f.role = $1)
        ORDER BY f.hierarchy_level, f.block_id, f.factor_id
        """, role
    )


@router.get("/factor-sparklines")
async def factor_sparklines(points: int = 60, basis: str = "orth") -> dict:
    """A downsampled cumulative path per factor, for the sidebar sparklines.

    One query for all forty factors rather than forty requests: `ntile` buckets each
    factor's history into equal counts, the returns are summed within a bucket, and
    the running total gives the shape. Measured at about 150 ms for the full panel.

    Defaults to the orthogonalised series, matching the Factor Explorer it sits
    beside. The raw explorer asks for basis=excess, so its sidebar shows the series
    its charts show; a sparkline drawn from the other column would quietly disagree
    with everything it links to.
    """
    col = {"excess": "ret_excess", "orth": "ret_orth"}.get(basis)
    if col is None:
        raise HTTPException(400, f"basis must be 'excess' or 'orth', not {basis!r}")
    n = max(10, min(points, 200))
    rows = await db.fetch(
        f"""
        WITH bucketed AS (
            SELECT factor_id, {col} AS ret,
                   ntile($1) OVER (PARTITION BY factor_id ORDER BY date) AS bucket
            FROM fact_factor_return
            WHERE {col} IS NOT NULL
        ),
        summed AS (
            SELECT factor_id, bucket, sum(ret) AS r
            FROM bucketed GROUP BY 1, 2
        )
        SELECT factor_id,
               array_agg(cum ORDER BY bucket) AS path
        FROM (
            SELECT factor_id, bucket,
                   sum(r) OVER (PARTITION BY factor_id ORDER BY bucket) AS cum
            FROM summed
        ) c
        GROUP BY factor_id
        """,
        n,
    )
    return {
        "points": n,
        "series": {r["factor_id"]: [round(float(v), 5) for v in r["path"]]
                   for r in rows},
    }


@router.get("/instruments")
async def instruments(role: str | None = None, live_only: bool = True) -> list[dict]:
    return await db.fetch(
        """
        SELECT instrument_id, source_ticker, asset_class, currency, role,
               is_total_return, is_live, first_obs, last_obs, n_obs, notes
        FROM ref_instrument
        WHERE ($1::text IS NULL OR role = $1 OR role = 'both')
          AND (NOT $2::boolean OR is_live)
        ORDER BY instrument_id
        """,
        role, live_only,
    )


@router.get("/specs")
async def specs(instrument: str | None = None) -> list[dict]:
    """Every stored specification, newest first.

    `instrument` adds `covers_instrument`, which is what a page actually needs to
    pick a sensible default: the newest spec is frequently one estimated for some
    other security, and offering it for this one produces an empty result and an
    error message where a working page was expected.
    """
    return await db.fetch(
        """
        SELECT s.*,
               count(DISTINCT l.instrument_id) AS n_instruments,
               bool_or(l.instrument_id IS NOT DISTINCT FROM $1) AS covers_instrument
        FROM dim_model_spec s
        LEFT JOIN fact_loading l USING (spec_id)
        GROUP BY s.spec_id
        ORDER BY s.created_at DESC
        """,
        instrument,
    )


@router.get("/data-health")
async def data_health() -> dict:
    """The as-of banner: how current is the model, and what is broken.

    Staleness is measured against the newest observation anywhere in the panel
    rather than today's date, so a weekend or holiday does not make everything look
    stale.
    """
    as_of = await db.fetchval("SELECT max(date) FROM fact_input_return")

    instruments = await db.fetch(
        """
        SELECT instrument_id, source_ticker, asset_class, role, is_live,
               is_total_return, last_obs, n_obs,
               (SELECT max(date) FROM fact_input_return) - last_obs AS days_behind,
               notes
        FROM ref_instrument
        WHERE role IN ('factor_input', 'both')
        ORDER BY last_obs NULLS FIRST, instrument_id
        """
    )
    levels = await db.fetch(
        """
        SELECT r.series_id, r.name, r.category, r.transform, r.is_active,
               l.last_obs, l.n_obs
        FROM ref_level_series r
        LEFT JOIN (SELECT series_id, max(date) AS last_obs, count(*) AS n_obs
                   FROM fact_input_level GROUP BY 1) l USING (series_id)
        WHERE r.is_active
        ORDER BY l.last_obs NULLS FIRST, r.series_id
        """
    )
    # `scope` comes back with the list so a row can carry a one-line summary of what
    # made this run different from the one above it, without a second request per
    # row. The detail endpoint resolves the spec behind it.
    runs = await db.fetch(
        """
        SELECT run_id, job, mode, status, scope, started_at, finished_at,
               rows_in, rows_out, n_failed, error,
               -- Cast, do not leave as numeric: asyncpg renders PostgreSQL
               -- numeric as a JSON string, and the browser then has a "12.4" where
               -- it expects a number.
               EXTRACT(EPOCH FROM (COALESCE(finished_at, now()) - started_at))
                   ::double precision AS duration_seconds
        FROM etl_run ORDER BY started_at DESC LIMIT 25
        """
    )
    failures = await db.fetch(
        """
        SELECT job, item_key, status, error, finished_at
        FROM etl_item_state WHERE status = 'failed'
        ORDER BY finished_at DESC NULLS LAST LIMIT 50
        """
    )
    verdicts = await db.fetch(
        """
        SELECT series_type, window_days, verdict, count(*) AS n
        FROM (
            SELECT DISTINCT ON (series_key, series_type, window_days)
                   series_key, series_type, window_days, verdict
            FROM fact_series_diagnostics
            ORDER BY series_key, series_type, window_days, as_of_date DESC
        ) latest
        GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
        """
    )
    return {
        "as_of": as_of,
        "instruments": instruments,
        "level_series": levels,
        "runs": runs,
        "failures": failures,
        "diagnostic_summary": verdicts,
        "dead_instruments": [i for i in instruments if not i["is_live"]],
    }


def _jsonb(x):
    return json.loads(x) if isinstance(x, str) else x


# The macro reads the landing pages quote, in this order: one per theme of the
# Macro page, the ones a reader would ask about first.
OVERVIEW_MACRO = ("cpi_yoy", "gdp_yoy", "cfnai", "nfci", "ust_10y", "curve_10y3m", "cape", "vix")

# The monthly paths the Return Forecasts overview draws as small charts: the reads
# above, the two momentum z-scores the regime is labelled from, and the breakeven.
# Five years each, cut from the run's macro history; the Macro page has the rest.
OVERVIEW_SPARK = OVERVIEW_MACRO + ("growth_momentum", "inflation_momentum", "breakeven_10y")
SPARK_MONTHS = 60


def _spark(months: list | None, values: dict | None) -> dict | None:
    """The last SPARK_MONTHS of each overview series, on one shared month axis.

    Trailing months no series has reached yet are dropped, so the axis ends at the
    newest observation rather than at a run's empty month-ends. A series keeps its
    own gaps as nulls: a chart draws them as gaps, never as a line through them.
    """
    if not months or not values:
        return None
    last = max((i for v in values.values() for i, x in enumerate(v or []) if x is not None), default=-1)
    if last < 0:
        return None
    lo = max(0, last + 1 - SPARK_MONTHS)
    return {"months": months[lo:last + 1],
            "series": {k: (v or [])[lo:last + 1] for k, v in values.items()}}


@router.get("/overview")
async def overview() -> dict:
    """What the three landing pages quote about each section, in one light read.

    Every figure here is on another page, and each part is cut down in SQL to the
    few fields the landing pages show: the stored runs are hundreds of kilobytes,
    and none of that belongs on a front door. A part is null before its section
    has produced anything.
    """
    as_of = await db.fetchval("SELECT max(date) FROM fact_input_return")
    data = await db.fetchrow(
        """
        SELECT count(*) FILTER (WHERE role IN ('factor_input', 'both') AND is_live) AS live_inputs,
               count(*) FILTER (WHERE role IN ('factor_input', 'both') AND NOT is_live) AS dead_inputs,
               count(*) FILTER (WHERE role IN ('factor_input', 'both') AND is_live
                                  AND $1::date - last_obs > 3) AS behind,
               (SELECT count(*) FROM ref_level_series WHERE is_active) AS level_series,
               (SELECT count(*) FROM ref_level_series WHERE is_active AND category = 'macro')
                   AS macro_series
        FROM ref_instrument
        """, as_of)
    last_run = await db.fetchrow(
        "SELECT job, status, started_at, finished_at FROM etl_run ORDER BY started_at DESC LIMIT 1")

    agent = await db.fetchrow(
        """
        SELECT count(*) FILTER (WHERE status = 'succeeded') AS runs,
               count(DISTINCT instrument_id) FILTER (WHERE status = 'succeeded') AS securities,
               count(*) FILTER (WHERE verdict LIKE 'PASS%') AS passed,
               max(started_at) AS last
        FROM agent_run
        """)

    fc = await db.fetchrow(
        """
        SELECT run_id, created_at, result->>'as_of' AS as_of, result->'horizon' AS horizon,
               result->'cash'->'total' AS cash, result->'meta'->'inflation' AS inflation,
               result->'classes' AS classes,
               (SELECT jsonb_agg(jsonb_build_object('key', b->'key', 'total', b->'total',
                                                    'band', b->'band', 'vol', b->'vol'))
                FROM jsonb_array_elements(result->'blocks') b) AS blocks
        FROM return_forecast_run ORDER BY created_at DESC LIMIT 1
        """)
    forecast = None
    if fc:
        label = {c["key"]: c for c in _jsonb(fc["classes"]) or []}
        forecast = {
            "run_id": fc["run_id"], "created_at": fc["created_at"].isoformat(), "as_of": fc["as_of"],
            "horizon": _jsonb(fc["horizon"]), "cash": _jsonb(fc["cash"]),
            "inflation": _jsonb(fc["inflation"]),
            "classes": [{"key": b["key"], "label": label.get(b["key"], {}).get("label", b["key"]),
                         "etf": label.get(b["key"], {}).get("etf"),
                         "kind": label.get(b["key"], {}).get("kind"),
                         "expected": b["total"], "vol": b.get("vol"),
                         "p5": (b.get("band") or {}).get("p5"),
                         "p95": (b.get("band") or {}).get("p95")}
                        for b in _jsonb(fc["blocks"]) or []],
        }

    rv = await db.fetchrow(
        """
        SELECT run_id, created_at, data_as_of, result->'macro' AS macro,
               result->'sizing'->'te_total' AS te_total,
               (SELECT jsonb_agg(jsonb_build_object(
                    'id', v->'id', 'label', v->'label', 'long', v->'long', 'short', v->'short',
                    'score', v->'score', 'stance', v->'stance', 'act', v->'act',
                    'value_z', v->'signals'->'value'->'z', 'carry_z', v->'signals'->'carry'->'z',
                    'trend_z', v->'signals'->'trend'->'z', 'macro_z', v->'signals'->'macro'->'z',
                    'weights', v->'weights_used',
                    -- The composite's monthly path, oldest first, as the run stored it.
                    'history', (SELECT jsonb_build_object(
                                    'from', min(h->>'month'), 'to', max(h->>'month'),
                                    'score', jsonb_agg(h->'score' ORDER BY o))
                                FROM jsonb_array_elements(CASE WHEN jsonb_typeof(v->'history') = 'array'
                                                            THEN v->'history' ELSE '[]'::jsonb END)
                                     WITH ORDINALITY AS t(h, o))))
                FROM jsonb_array_elements(result->'views') v) AS views,
               (SELECT jsonb_agg(jsonb_build_object(
                    'id', m->'id', 'label', m->'label', 'short', m->'short', 'theme', m->'theme',
                    'unit', m->'unit', 'now', m->'now'))
                FROM jsonb_array_elements(result->'macro_history'->'variables') m) AS macro_now,
               (SELECT jsonb_object_agg(m->>'id', m->'values')
                FROM jsonb_array_elements(result->'macro_history'->'variables') m
                WHERE m->>'id' = ANY($1::text[])) AS spark_values,
               result->'macro_history'->'months' AS spark_months
        FROM relative_value_run ORDER BY created_at DESC LIMIT 1
        """, list(OVERVIEW_SPARK))
    relative = None
    if rv:
        macro = _jsonb(rv["macro"]) or {}
        now = {m["id"]: m for m in (_jsonb(rv["macro_now"]) or [])}
        relative = {
            "run_id": rv["run_id"], "created_at": rv["created_at"].isoformat(),
            "data_as_of": rv["data_as_of"].isoformat() if rv["data_as_of"] else None,
            "regime": macro.get("regime") if isinstance(macro.get("regime"), dict) else None,
            "growth_z": (macro.get("growth") or {}).get("z"),
            "inflation_z": (macro.get("inflation") or {}).get("z"),
            "growth_how": (macro.get("growth") or {}).get("how"),
            "inflation_how": (macro.get("inflation") or {}).get("how"),
            "vix": macro.get("vix"),
            "te_total": _jsonb(rv["te_total"]),
            "views": _jsonb(rv["views"]) or [],
            "macro": [now[k] for k in OVERVIEW_MACRO if k in now],
            "macro_variables": len(now),
            "spark": _spark(_jsonb(rv["spark_months"]), _jsonb(rv["spark_values"])),
        }

    return {
        "as_of": as_of,
        "data": {**(data or {}), "last_run": last_run},
        "agent": agent,
        "forecast": forecast,
        "relative_value": relative,
    }


@router.get("/securities")
async def securities(q: str = "", types: str = "equity,etf",
                     limit: int = 40) -> dict:
    """Search everything the warehouse can price, not only what is mirrored.

    ref_instrument holds the 198 series with returns already stored, almost all of
    them factor inputs. This searches ref_security: 5,376 US equities, 3,878
    Japanese ones and 107 funds, any of which the estimator can pull on demand. The
    catalogue is refreshed by the nightly sync, because deriving it means
    aggregating two price tables of fifteen million rows apiece.

    `mirrored` says whether the history is already local. It is not a filter — a
    security that has never been pulled is perfectly estimable, it just costs a sync
    first — but it is worth showing, because those come back instantly.

    Ranked so an exact ticker wins: typing AAPL should not return AAP and AAPD
    above it.
    """
    wanted = [t.strip() for t in types.split(",") if t.strip()]
    term = q.strip()
    like = term.lower() + "%"
    contains = "%" + term.lower() + "%"

    rows = await db.fetch(
        """
        SELECT s.instrument_id, s.ticker, s.name, s.security_type, s.jurisdiction,
               s.exchange, s.sector, s.currency, s.first_date, s.last_date, s.n_obs,
               (i.instrument_id IS NOT NULL) AS mirrored
        FROM ref_security s
        LEFT JOIN ref_instrument i ON i.instrument_id = s.instrument_id
        WHERE ($1::text[] IS NULL OR s.security_type = ANY($1))
          AND ($2 = ''
               OR lower(s.ticker) LIKE $3
               OR lower(s.name) LIKE $4
               OR lower(s.instrument_id) LIKE $3)
        ORDER BY
            -- exact ticker first, then a ticker prefix, then a name match; within
            -- each, the longest history, which is the one worth estimating.
            (lower(s.ticker) = $2) DESC,
            (lower(s.ticker) LIKE $3) DESC,
            s.n_obs DESC NULLS LAST,
            s.ticker
        LIMIT $5
        """,
        wanted or None, term.lower(), like, contains, max(1, min(limit, 200)),
    )

    total = await db.fetchval(
        "SELECT count(*) FROM ref_security WHERE $1::text[] IS NULL "
        "OR security_type = ANY($1)",
        wanted or None,
    )
    return {"query": term, "types": wanted, "total": total,
            "shown": len(rows), "results": rows}


@router.get("/runs/{run_id}")
async def run_detail(run_id: str) -> dict:
    """Everything one pipeline run did, and the parameters it did it under.

    The run row alone is a job name and a JSONB scope. What an analyst wants to know
    looking at two runs of run_risk an hour apart is which one scored the raw panel
    — and that is not in scope at all, it is behind the spec_id. So the spec is
    resolved and unpacked into chips here rather than left as an opaque hash.

    Items are summarised by status and then listed failures-first: a run that
    processed 249 securities has nothing to say about the 249 that worked, and
    everything to say about the one that did not.
    """
    run = await db.fetchrow(
        """
        SELECT run_id, job, mode, status, scope, started_at, finished_at,
               rows_in, rows_out, n_failed, error,
               -- Cast, do not leave as numeric: asyncpg renders PostgreSQL
               -- numeric as a JSON string, and the browser then has a "12.4" where
               -- it expects a number.
               EXTRACT(EPOCH FROM (COALESCE(finished_at, now()) - started_at))
                   ::double precision AS duration_seconds
        FROM etl_run WHERE run_id = $1::uuid
        """,
        run_id,
    )
    if not run:
        raise HTTPException(404, f"no such run: {run_id!r}")

    scope = run["scope"]
    if isinstance(scope, str):
        scope = json.loads(scope or "{}")
    scope = scope or {}

    spec = None
    if scope.get("spec_id"):
        spec = await db.fetchrow(
            """
            SELECT spec_id, name, estimator, window_days, step_days, weighting,
                   ewma_halflife, hac_lags, ridge_lambda, dimson_lags,
                   orthogonalized, winsor_lo, winsor_hi, min_obs, base_ccy,
                   created_at,
                   jsonb_array_length(factor_set) AS n_factors
            FROM dim_model_spec WHERE spec_id = $1
            """,
            scope["spec_id"],
        )

    counts = await db.fetch(
        "SELECT status, count(*) AS n FROM etl_item_state WHERE run_id = $1::uuid "
        "GROUP BY status",
        run_id,
    )
    items = {c["status"]: int(c["n"]) for c in counts}

    span = await db.fetchrow(
        "SELECT min(min_date) AS first_date, max(max_date) AS last_date "
        "FROM etl_item_state WHERE run_id = $1::uuid",
        run_id,
    )

    # Failures first, then the largest contributors: those are the two things worth
    # looking at, and neither is visible from a count.
    item_rows = await db.fetch(
        """
        SELECT item_key, status, rows_out, min_date, max_date, error
        FROM etl_item_state WHERE run_id = $1::uuid
        ORDER BY (status = 'failed') DESC, rows_out DESC NULLS LAST, item_key
        LIMIT 60
        """,
        run_id,
    )

    return {
        **dict(run),
        "scope": scope,
        "spec": dict(spec) if spec else None,
        "describes": rundetail.describe(run["job"]),
        "chips": rundetail.chips(run["job"], run["mode"], scope,
                                 dict(spec) if spec else None),
        "outcome": rundetail.outcome({**dict(run), "scope": scope}, items),
        "item_counts": items,
        "covers": dict(span) if span else None,
        "items": item_rows,
    }

@router.get("/calendar")
async def calendar(limit: int = 400) -> list[dict]:
    return await db.fetch(
        "SELECT date, n_live_instruments FROM ref_calendar "
        "ORDER BY date DESC LIMIT $1",
        limit,
    )
