import json
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool

from .. import evaluation
from ..agent.tools import jsonable
from ..config import settings

router = APIRouter(prefix="/api/eval", tags=["eval"])
RESULTS = lambda: settings.spectra_data_dir / "eval_results.json"  # noqa: E731


@router.get("")
def latest():
    p: Path = RESULTS()
    if not p.exists():
        raise HTTPException(404, "evaluation not run yet")
    return json.loads(p.read_text())


@router.post("/run")
async def run():
    r = await run_in_threadpool(evaluation.run, str(RESULTS()))
    return jsonable(r)
