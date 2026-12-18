"""Supabase persistence over a direct Postgres connection (free tier).

The desktop backend writes investigations, step logs, deterministic results and
reports. Failures never break the app: the agent keeps running from local state.
"""
from __future__ import annotations

import json
import logging
from contextlib import contextmanager

from .config import settings

log = logging.getLogger("spectra.persist")


@contextmanager
def _conn():
    import psycopg

    with psycopg.connect(settings.supabase_db_url, connect_timeout=5, autocommit=True) as c:
        yield c


def enabled() -> bool:
    return bool(settings.supabase_db_url)


def _safe(fn):
    def wrap(*a, **k):
        if not enabled():
            return None
        try:
            return fn(*a, **k)
        except Exception as e:  # persistence is best-effort
            log.warning("supabase write failed: %s", e)
            return None

    return wrap


@_safe
def upsert_scene(meta) -> None:
    x0, y0, x1, y1 = meta.bbox
    with _conn() as c:
        c.execute(
            """insert into public.scenes (id, product, instrument, granule_id, acquired, footprint, bands, units, layers, provenance)
               values (%s,%s,%s,%s,%s, ST_MakeEnvelope(%s,%s,%s,%s,4326), %s,%s,%s,%s)
               on conflict (id) do update set layers = excluded.layers""",
            (meta.scene_id, meta.product, meta.instrument, meta.granule_id, meta.acquired or None, x0, y0, x1, y1,
             len(meta.wavelengths), meta.units, meta.layers, json.dumps({"source_urls": meta.source_urls, "crs": meta.crs})),
        )


@_safe
def create_investigation(inv_id: str, task: str) -> None:
    with _conn() as c:
        c.execute("insert into public.investigations (id, task, status) values (%s,%s,'planning')", (inv_id, task))


@_safe
def update_investigation(inv_id: str, status: str, plan: dict | None = None) -> None:
    with _conn() as c:
        if plan is not None:
            bbox = plan.get("bbox") or [None] * 4
            missions = plan.get("missions") or []
            c.execute(
                """update public.investigations set status=%s, plan=%s, mission=%s,
                   region = case when %s::float is null then null else ST_MakeEnvelope(%s,%s,%s,%s,4326) end,
                   date_start=%s, date_end=%s, updated_at=now() where id=%s""",
                (status, json.dumps(plan), missions[0] if len(missions) == 1 else "multi", bbox[0], *bbox,
                 plan.get("date_start"), plan.get("date_end"), inv_id),
            )
        else:
            c.execute("update public.investigations set status=%s, updated_at=now() where id=%s", (status, inv_id))


@_safe
def log_step(inv_id: str, step: dict) -> None:
    with _conn() as c:
        c.execute(
            "insert into public.agent_steps (investigation_id, node, status, output, duration_ms) values (%s,%s,%s,%s,%s)",
            (inv_id, step["node"], step["status"] if step["status"] in ("started", "completed", "failed", "skipped") else "completed",
             json.dumps(step.get("detail"), default=str), int(step.get("ms") or 0)),
        )


@_safe
def save_results(inv_id: str, results: list[dict], algo_versions: dict) -> None:
    with _conn() as c:
        for r in results:
            c.execute(
                """insert into public.analysis_results (investigation_id, scene_id, engine, algorithm, algorithm_version, metrics)
                   values (%s, (select id from public.scenes where id=%s), %s, %s, %s, %s)""",
                (inv_id, r.get("scene_id"), r.get("engine"), r.get("engine"), algo_versions.get(r.get("engine"), "0.1"), json.dumps(r, default=str)),
            )


@_safe
def save_report(inv_id: str, facts: dict, narrative: str, district: str | None, model: str) -> None:
    with _conn() as c:
        c.execute(
            "insert into public.reports (investigation_id, district, facts, narrative, model) values (%s,%s,%s,%s,%s)",
            (inv_id, district, json.dumps(facts, default=str), narrative, model),
        )


def recent_investigations(limit: int = 20) -> list[dict]:
    if not enabled():
        return []
    try:
        with _conn() as c:
            cur = c.execute(
                """select i.id, i.task, i.status, i.mission, i.created_at, r.narrative
                   from public.investigations i left join public.reports r on r.investigation_id = i.id
                   order by i.created_at desc limit %s""", (limit,))
            cols = [d.name for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
    except Exception as e:
        log.warning("supabase read failed: %s", e)
        return []
