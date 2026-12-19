"""The LangGraph investigation tree.

parse_task(LLM) -> validate_plan -> approval_gate(interrupt) -> discover -> quality_gate
  -> [agriculture | water | methane] (fan-out by plan) -> confounders -> temporal
  -> evidence -> write_report(LLM)

The LLM appears in exactly two nodes. Everything between them is deterministic.
"""
from __future__ import annotations

import time
from typing import Any

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt
from pydantic import ValidationError

from . import llm, tools
from .state import ALLOWED_TOOLS, AgentState, Plan

INDIA = (68.0, 6.0, 98.0, 37.5)


def _step(node: str, status: str, detail: Any, t0: float):
    return {"node": node, "status": status, "detail": detail, "ms": round((time.perf_counter() - t0) * 1000, 1)}


def parse_task(state: AgentState):
    t0 = time.perf_counter()
    if state.get("plan"):  # caller supplied a structured plan: skip the LLM
        return {"log": [_step("parse_task", "skipped", "plan provided", t0)]}
    p = llm.plan(state["task"])
    return {"plan": p, "log": [_step("parse_task", "completed", p, t0)]}


def validate_plan(state: AgentState):
    t0 = time.perf_counter()
    errs = []
    try:
        p = Plan(**state["plan"])
    except ValidationError as e:
        return {"plan_errors": [str(e)], "log": [_step("validate_plan", "failed", str(e), t0)]}
    bad = [s for s in p.steps if s not in ALLOWED_TOOLS]
    if bad:
        errs.append(f"disallowed steps: {bad}")
    x0, y0, x1, y1 = p.bbox
    if not (x0 < x1 and y0 < y1):
        errs.append("bbox malformed")
    if not (INDIA[0] <= x0 and x1 <= INDIA[2] and INDIA[1] <= y0 and y1 <= INDIA[3]):
        errs.append("bbox outside India")
    if (x1 - x0) * (y1 - y0) > 4.0:
        errs.append("area too large (>4 sq deg); narrow the region")
    if p.date_start > p.date_end:
        errs.append("date range reversed")
    clean = p.model_dump() | {"steps": [s for s in p.steps if s in ALLOWED_TOOLS]}
    return {"plan": clean, "plan_errors": errs, "log": [_step("validate_plan", "failed" if errs else "completed", errs or "ok", t0)]}


def after_validate(state: AgentState):
    return END if state.get("plan_errors") else "approval_gate"


def approval_gate(state: AgentState):
    """Human-in-the-loop: pause before any remote discovery/download."""
    t0 = time.perf_counter()
    if state.get("approved"):
        return {"log": [_step("approval_gate", "skipped", "pre-approved", t0)]}
    decision = interrupt({"question": "Approve this plan?", "plan": state["plan"]})
    return {"approved": bool(decision), "log": [_step("approval_gate", "completed", {"approved": bool(decision)}, t0)]}


def discover(state: AgentState):
    t0 = time.perf_counter()
    p = state["plan"]
    r = tools.discover_scenes(p["bbox"], p["date_start"], p["date_end"], remote=False)
    log = []
    needs_s2 = any(m in ("agriculture", "water") for m in p.get("missions", []))
    has_s2 = any((s.get("product") or "").startswith("L2A") or "MSIL2A" in s.get("scene_id", "") for s in r["local"])
    if needs_s2 and not has_s2:
        # nothing on disk for this area and these dates: download it (the plan was approved before this step)
        dl = tools.download_area(p["bbox"], p["date_start"], p["date_end"], name=p.get("district") or "Investigation area")
        log.append(_step("download", "completed" if dl["status"] == "done" else "failed", dl, t0))
        r = tools.discover_scenes(p["bbox"], p["date_start"], p["date_end"], remote=False)
    log.append(_step("discover", "completed", {"local": len(r["local"])}, t0))
    return {"scenes": r["local"], "log": log}


def quality_gate(state: AgentState):
    t0 = time.perf_counter()
    q = [tools.jsonable(tools.check_scene_quality(s["scene_id"])) for s in state.get("scenes", [])]
    usable = [s for s, qq in zip(state.get("scenes", []), q) if qq["usable"]]
    return {"scenes": usable, "log": [_step("quality_gate", "completed", q, t0)]}


def fan_out(state: AgentState):
    p = state["plan"]
    sends = []
    for m in p["missions"]:
        if m == "methane":
            sends.append(Send("run_methane", {"bbox": p["bbox"], "date_start": p.get("date_start"), "date_end": p.get("date_end")}))
            continue
        for s in state.get("scenes", []):
            sends.append(Send(f"run_{m}", {"scene_id": s["scene_id"]}))
    return sends or "evidence"


def run_methane_records(payload: dict):
    """Methane: read the plume records written by the MAPL-EMIT pipeline for this area (no model runs here)."""
    t0 = time.perf_counter()
    try:
        r = tools.jsonable(tools.methane_records(payload["bbox"], payload.get("date_start"), payload.get("date_end")))
        detail = {k: r.get(k) for k in ("passes_scored", "confirmed", "candidates", "status")}
        return {"results": [r], "log": [_step("run_methane", "completed", detail, t0)]}
    except Exception as e:
        return {"log": [_step("run_methane", "failed", str(e), t0)]}


def _engine(name):
    fn = tools.REGISTRY[f"run_{name}"]

    def node(payload: dict):
        t0 = time.perf_counter()
        try:
            r = tools.jsonable(fn(payload["scene_id"]))
            return {"results": [r], "log": [_step(f"run_{name}", "completed", {"scene_id": payload["scene_id"]}, t0)]}
        except Exception as e:
            return {"log": [_step(f"run_{name}", "failed", str(e), t0)]}

    return node


def confounders(state: AgentState):
    t0 = time.perf_counter()
    out = {}
    for m in state["plan"]["missions"]:
        for s in state.get("scenes", [])[:2]:
            if "RAD" in s.get("product", "") and m != "methane":
                continue
            out[f"{m}:{s['scene_id']}"] = tools.jsonable(tools.check_confounders(s["scene_id"], m, n=1500))
    return {"confounders": out, "log": [_step("confounders", "completed", list(out), t0)]}


def temporal(state: AgentState):
    t0 = time.perf_counter()
    ids = [s["scene_id"] for s in state.get("scenes", []) if "RFL" in s.get("product", "") or "L2A" in s.get("product", "")]
    r = tools.jsonable(tools.compare_dates(ids))
    return {"temporal": r, "log": [_step("temporal", "completed", r.get("status", "ok"), t0)]}


def evidence(state: AgentState):
    t0 = time.perf_counter()
    ev = {
        "plan": state.get("plan"),
        "scenes": [{k: s.get(k) for k in ("scene_id", "granule_id", "acquired", "product")} for s in state.get("scenes", [])],
        "results": state.get("results", []),
        "confounders": state.get("confounders", {}),
        "temporal": state.get("temporal", {}),
    }
    status = "completed" if ev["scenes"] or ev["results"] else "inconclusive"
    return {"evidence": ev, "log": [_step("evidence", status, {"n_results": len(ev["results"])}, t0)]}


def write_report(state: AgentState):
    t0 = time.perf_counter()
    facts = state["evidence"]
    if not facts["scenes"] and not facts["results"]:
        text = "Inconclusive: no usable ingested scenes cover this region and date range."
    else:
        try:
            text = llm.write_report(state["task"], facts)
        except Exception as e:
            text = f"(report writer unavailable: {e})"
    return {"report": {"facts": facts, "narrative": text}, "log": [_step("write_report", "completed", None, t0)]}


def build(checkpointer=None):
    g = StateGraph(AgentState)
    g.add_node("parse_task", parse_task)
    g.add_node("validate_plan", validate_plan)
    g.add_node("approval_gate", approval_gate)
    g.add_node("discover", discover)
    g.add_node("quality_gate", quality_gate)
    for m in ("agriculture", "water"):
        g.add_node(f"run_{m}", _engine(m))
    g.add_node("run_methane", run_methane_records)
    g.add_node("confounders", confounders)
    g.add_node("temporal", temporal)
    g.add_node("evidence", evidence)
    g.add_node("write_report", write_report)

    g.add_edge(START, "parse_task")
    g.add_edge("parse_task", "validate_plan")
    g.add_conditional_edges("validate_plan", after_validate, ["approval_gate", END])
    g.add_edge("approval_gate", "discover")
    g.add_edge("discover", "quality_gate")
    g.add_conditional_edges("quality_gate", fan_out, ["run_agriculture", "run_water", "run_methane", "evidence"])
    for m in ("agriculture", "water", "methane"):
        g.add_edge(f"run_{m}", "confounders")
    g.add_edge("confounders", "temporal")
    g.add_edge("temporal", "evidence")
    g.add_edge("evidence", "write_report")
    g.add_edge("write_report", END)
    return g.compile(checkpointer=checkpointer or MemorySaver())


def postgres_checkpointer():
    """Supabase-backed checkpoints so investigations survive restarts."""
    from langgraph.checkpoint.postgres import PostgresSaver

    from ..config import settings

    if not settings.supabase_db_url:
        return None
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    # Supabase's pooler drops idle connections: a pool that checks each connection before use
    # replaces the single long-lived one that failed with "the connection is closed"
    pool = ConnectionPool(settings.supabase_db_url, min_size=1, max_size=4, open=True, check=ConnectionPool.check_connection,
                          kwargs={"autocommit": True, "prepare_threshold": None if settings.supabase_transaction_mode else 0, "row_factory": dict_row})
    saver = PostgresSaver(pool)
    saver.setup()
    return saver


def _old_postgres_checkpointer():
    from langgraph.checkpoint.postgres import PostgresSaver

    from ..config import settings

    cm = PostgresSaver.from_conn_string(settings.supabase_db_url)
    saver = cm.__enter__()
    saver.setup()
    return saver
