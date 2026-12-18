"""Investigation endpoints. Runs the graph in a worker thread and streams each
node's log entry to the UI over Server-Sent Events."""
from __future__ import annotations

import asyncio
import json
import threading
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel

from .. import persist
from ..agent.graph import build, postgres_checkpointer
from ..config import settings

router = APIRouter(prefix="/api/investigations", tags=["agent"])
_graph = None
_queues: dict[str, asyncio.Queue] = {}
_reports: dict[str, dict] = {}
ALGO = {"agriculture": "agri-0.1", "water": "water-0.1", "methane": "ch4-ctmf-0.1"}


def graph():
    global _graph
    if _graph is None:
        _graph = build(postgres_checkpointer())
    return _graph


class TaskIn(BaseModel):
    task: str
    plan: dict | None = None
    approved: bool = False
    session_id: str | None = None  # the session that started it: its task tray lists it


def _run(inv_id: str, payload, loop: asyncio.AbstractEventLoop):
    q = _queues[inv_id]
    cfg = {"configurable": {"thread_id": inv_id}}
    try:
        for chunk in graph().stream(payload, cfg, stream_mode="updates"):
            for node, upd in chunk.items():
                if node == "__interrupt__":
                    msg = {"type": "interrupt", "data": [i.value for i in upd]}
                    persist.update_investigation(inv_id, "awaiting_approval")
                else:
                    upd = upd or {}
                    msg = {"type": "step", "node": node, "log": upd.get("log", [])}
                    for st in msg["log"]:
                        persist.log_step(inv_id, st)
                    if node == "validate_plan":
                        persist.update_investigation(inv_id, "failed" if upd.get("plan_errors") else "running", upd.get("plan"))
                    if node == "write_report":
                        rep = upd.get("report") or {}
                        msg["report"] = rep
                        _reports[inv_id] = rep
                        facts = rep.get("facts") or {}
                        persist.save_results(inv_id, facts.get("results", []), ALGO)
                        persist.save_report(inv_id, facts, rep.get("narrative", ""), (facts.get("plan") or {}).get("district"), settings.llm_model)
                        persist.update_investigation(inv_id, "completed")
                loop.call_soon_threadsafe(q.put_nowait, msg)
    except Exception as e:
        persist.update_investigation(inv_id, "failed")
        loop.call_soon_threadsafe(q.put_nowait, {"type": "error", "error": str(e)})
    loop.call_soon_threadsafe(q.put_nowait, {"type": "end"})


@router.post("")
async def create(t: TaskIn):
    inv_id = str(uuid.uuid4())
    _queues[inv_id] = asyncio.Queue()
    state = {"investigation_id": inv_id, "task": t.task, "approved": t.approved}
    if t.plan:
        state["plan"] = t.plan
    persist.create_investigation(inv_id, t.task, t.session_id)
    threading.Thread(target=_run, args=(inv_id, state, asyncio.get_running_loop()), daemon=True).start()
    return {"id": inv_id}


@router.post("/{inv_id}/approve")
async def approve(inv_id: str, approved: bool = True):
    if inv_id not in _queues:
        raise HTTPException(404)
    threading.Thread(target=_run, args=(inv_id, Command(resume=approved), asyncio.get_running_loop()), daemon=True).start()
    return {"ok": True}


@router.get("/{inv_id}/events")
async def events(inv_id: str):
    if inv_id not in _queues:
        raise HTTPException(404)
    q = _queues[inv_id]

    async def gen():
        while True:
            msg = await q.get()
            yield f"data: {json.dumps(msg, default=str)}\n\n"
            if msg["type"] in ("end",):
                break

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.get("")
def recent(session_id: str | None = None):
    return persist.recent_investigations(session_id=session_id)


@router.get("/{inv_id}/report.md")
def report_md(inv_id: str):
    from fastapi.responses import PlainTextResponse

    from ..reports import render_markdown

    rep = _reports.get(inv_id)
    if not rep:
        raise HTTPException(404, "no report yet")
    return PlainTextResponse(render_markdown(inv_id, rep), media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="SPECTRA_brief_{inv_id[:8]}.md"'})


@router.get("/{inv_id}/report.html")
def report_html(inv_id: str):
    from fastapi.responses import HTMLResponse

    from ..reports import render_html

    rep = _reports.get(inv_id)
    if not rep:
        raise HTTPException(404, "no report yet")
    return HTMLResponse(render_html(inv_id, rep))
