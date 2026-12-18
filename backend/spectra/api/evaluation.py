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


@router.get("/methane")
def methane():
    """Methane validation vs NASA L2B (scripts/eval_methane.py), incl. MAPL-EMIT when it has run."""
    p: Path = settings.spectra_data_dir / "methane_eval.json"
    if not p.exists():
        raise HTTPException(404, "methane validation not run yet")
    return json.loads(p.read_text())


@router.get("/models")
def models():
    """Results of the trained or pretrained models (PROSAIL retrieval, MDN, methane segmentation), when they exist."""
    d = settings.spectra_data_dir
    out = {}
    for k, name in (("retrievals", "ml_eval.json"), ("methane_model", "methane_model_eval.json")):
        p = d / name
        if p.exists():
            out[k] = json.loads(p.read_text())
    return out


@router.post("/run")
async def run():
    r = await run_in_threadpool(evaluation.run, str(RESULTS()))
    return jsonable(r)
