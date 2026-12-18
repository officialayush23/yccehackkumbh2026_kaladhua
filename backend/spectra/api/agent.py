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

from ..agent.graph import build, postgres_checkpointer

router = APIRouter(prefix="/api/investigations", tags=["agent"])
_graph = None
_queues: dict[str, asyncio.Queue] = {}


def graph():
    global _graph
    if _graph is None:
        _graph = build(postgres_checkpointer())
    return _graph


class TaskIn(BaseModel):
    task: str
    plan: dict | None = None
    approved: bool = False


def _run(inv_id: str, payload, loop: asyncio.AbstractEventLoop):
    q = _queues[inv_id]
    cfg = {"configurable": {"thread_id": inv_id}}
    try:
        for chunk in graph().stream(payload, cfg, stream_mode="updates"):
            for node, upd in chunk.items():
                if node == "__interrupt__":
                    msg = {"type": "interrupt", "data": [i.value for i in upd]}
                else:
                    msg = {"type": "step", "node": node, "log": (upd or {}).get("log", [])}
                    if node == "write_report":
                        msg["report"] = upd.get("report")
                loop.call_soon_threadsafe(q.put_nowait, msg)
    except Exception as e:
        loop.call_soon_threadsafe(q.put_nowait, {"type": "error", "error": str(e)})
    loop.call_soon_threadsafe(q.put_nowait, {"type": "end"})


@router.post("")
async def create(t: TaskIn):
    inv_id = str(uuid.uuid4())
    _queues[inv_id] = asyncio.Queue()
    state = {"investigation_id": inv_id, "task": t.task, "approved": t.approved}
    if t.plan:
        state["plan"] = t.plan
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
