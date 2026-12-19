"""Investigation endpoints. Runs the graph in a worker thread and streams each
node's log entry to the UI over Server-Sent Events."""
from __future__ import annotations

import asyncio
import json
import threading
import uuid

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel

from .. import persist
from ..agent.graph import build, postgres_checkpointer
from ..config import settings

router = APIRouter(prefix="/api/investigations", tags=["agent"])
_graph = None
# Every message of an investigation, in order. Each SSE connection replays from
# its own offset, so a reconnect, a second tab or the stream opened after the
# approval step never loses or steals messages.
_events: dict[str, list[dict]] = {}
_restore_lock = threading.Lock()
_reports: dict[str, dict] = {}
ALGO = {"agriculture": "agri-0.1", "water": "water-0.1", "methane": "mapl-emit-v4+vet"}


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


def _run(inv_id: str, payload):
    log = _events[inv_id]
    interrupted = False
    cfg = {"configurable": {"thread_id": inv_id}}
    try:
        for chunk in graph().stream(payload, cfg, stream_mode="updates"):
            for node, upd in chunk.items():
                if node == "__interrupt__":
                    msg = {"type": "interrupt", "data": [i.value for i in upd]}
                    interrupted = True
                    print(f"[investigation {inv_id[:8]}] waiting for your approval in the app", flush=True)
                    persist.update_investigation(inv_id, "awaiting_approval")
                else:
                    upd = upd or {}
                    msg = {"type": "step", "node": node, "log": upd.get("log", [])}
                    for st in msg["log"]:
                        persist.log_step(inv_id, st)
                        print(f"[investigation {inv_id[:8]}] {st.get('node')}: {st.get('status')} in {st.get('ms', 0):.0f} ms", flush=True)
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
                log.append(msg)
    except Exception as e:
        persist.update_investigation(inv_id, "failed")
        log.append({"type": "error", "error": str(e)})
        interrupted = False
    # final=False: the graph paused for approval and will continue after /approve
    log.append({"type": "end", "final": not interrupted})


def _restore(inv_id: str) -> bool:
    """Rebuild an investigation's event log from its Postgres checkpoint after an
    engine restart. Paused for approval: replay up to the approval question.
    Finished: replay with the report. Cut off mid-run by the restart: resume it."""
    with _restore_lock:
        if inv_id in _events:
            return True
        try:
            snap = graph().get_state({"configurable": {"thread_id": inv_id}})
        except Exception:
            return False
        v = snap.values or {}
        if not v:
            return False
        log: list[dict] = [{"type": "step", "node": "restored", "log": v.get("log", [])}]
        waiting = [i.value for t in (snap.tasks or ()) for i in (getattr(t, "interrupts", None) or ())]
        _events[inv_id] = log
        if waiting:
            log.append({"type": "interrupt", "data": waiting})
            log.append({"type": "end", "final": False})
        elif v.get("report"):
            _reports[inv_id] = v["report"]
            log.append({"type": "step", "node": "write_report", "log": [], "report": v["report"]})
            log.append({"type": "end", "final": True})
        elif snap.next:
            # None as input resumes the graph from its last saved step
            threading.Thread(target=_run, args=(inv_id, None), daemon=True).start()
        else:
            log.append({"type": "end", "final": True})
        return True


@router.post("")
async def create(t: TaskIn):
    inv_id = str(uuid.uuid4())
    _events[inv_id] = []
    state = {"investigation_id": inv_id, "task": t.task, "approved": t.approved}
    if t.plan:
        state["plan"] = t.plan
    persist.create_investigation(inv_id, t.task, t.session_id)
    threading.Thread(target=_run, args=(inv_id, state), daemon=True).start()
    return {"id": inv_id}


@router.post("/{inv_id}/approve")
async def approve(inv_id: str, approved: bool = True):
    if inv_id not in _events and not await asyncio.to_thread(_restore, inv_id):
        raise HTTPException(404)
    threading.Thread(target=_run, args=(inv_id, Command(resume=approved)), daemon=True).start()
    return {"ok": True}


@router.get("/{inv_id}/events")
async def events(inv_id: str, request: Request, since: int = 0):
    """Replay messages from `since`, then follow live ones. The stream closes
    after an `end` message that nothing has followed yet: either the final end,
    or the pause for approval (open a new stream with `since` after approving)."""
    if inv_id not in _events and not await asyncio.to_thread(_restore, inv_id):
        raise HTTPException(404, "no such investigation")
    log = _events[inv_id]

    async def gen():
        i, idle = max(0, since), 0
        while True:
            if i < len(log):
                msg = log[i]
                i += 1
                idle = 0
                yield f"id: {i}\ndata: {json.dumps(dict(msg, seq=i), default=str)}\n\n"
                if msg["type"] == "end" and i >= len(log):
                    break
                continue
            if await request.is_disconnected():
                break
            idle += 1
            if idle % 60 == 0:
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.25)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("")
def recent(session_id: str | None = None):
    return persist.recent_investigations(session_id=session_id)


@router.get("/{inv_id}/report.md")
def report_md(inv_id: str):
    from fastapi.responses import PlainTextResponse

    from ..reports import render_markdown

    if inv_id not in _reports:
        _restore(inv_id)
    rep = _reports.get(inv_id)
    if not rep:
        raise HTTPException(404, "no report yet")
    return PlainTextResponse(render_markdown(inv_id, rep), media_type="text/markdown",
                             headers={"Content-Disposition": f'attachment; filename="SPECTRA_brief_{inv_id[:8]}.md"'})


@router.get("/{inv_id}/report.html")
def report_html(inv_id: str):
    from fastapi.responses import HTMLResponse

    from ..reports import render_html

    if inv_id not in _reports:
        _restore(inv_id)
    rep = _reports.get(inv_id)
    if not rep:
        raise HTTPException(404, "no report yet")
    return HTMLResponse(render_html(inv_id, rep))
