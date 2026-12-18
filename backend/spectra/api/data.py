"""Ingest jobs triggered from the desktop app. Run in a single background worker
(one at a time, so a 6 GB laptop never runs two heavy ingests together)."""
from __future__ import annotations

import threading
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .. import persist
from ..store import SceneMeta, cache
from ..config import settings

router = APIRouter(prefix="/api/ingest", tags=["data"])
_pool = ThreadPoolExecutor(max_workers=1)
_jobs: dict[str, dict] = {}
_lock = threading.Lock()


class IngestIn(BaseModel):
    source: str = Field(pattern="^(sentinel2|emit_l2a|emit_l1b)$")
    bbox: list[float] = Field(min_length=4, max_length=4)
    start: str
    end: str
    n: int = Field(1, ge=1, le=12)
    max_cloud: float = 20
    cleanup_raw: bool = True


def _set(jid, **kw):
    with _lock:
        _jobs[jid].update(kw)


def _work(jid: str, req: IngestIn):
    try:
        done = []
        if req.source == "sentinel2":
            from ..ingest import sentinel2, worldcover

            items = sentinel2.covering(sentinel2.search(req.bbox, req.start, req.end, req.max_cloud, limit=40), req.bbox)
            if not items:
                raise RuntimeError("no single Sentinel-2 tile fully covers this bbox")
            seen = set()
            for it in items:
                if it.datetime.date() in seen:
                    continue
                seen.add(it.datetime.date())
                _set(jid, status="running", message=f"reading {it.id}")
                sid = sentinel2.ingest_item(it, tuple(req.bbox))
                worldcover.attach(sid)
                done.append(sid)
                if len(done) >= req.n:
                    break
        else:
            import numpy as np

            from ..ingest import emit

            emit.login()
            short = "EMITL2ARFL" if req.source == "emit_l2a" else "EMITL1BRAD"
            res = emit.search(short, tuple(req.bbox), req.start, req.end)
            if not res:
                raise RuntimeError("no EMIT granules for this bbox/dates")
            for r in res[: req.n]:
                _set(jid, status="running", message=f"downloading {r['umm']['GranuleUR']}")
                files = emit.download([r])
                main = next(p for p in files if "_MASK_" not in p.name and "_OBS_" not in p.name and "UNC" not in p.name and p.suffix == ".nc")
                mask = next((p for p in files if "_MASK_" in p.name), None)
                unc = next((p for p in files if "UNC" in p.name and p.suffix == ".nc"), None)
                _set(jid, message=f"orthorectifying {main.name}")
                var = "reflectance" if short == "EMITL2ARFL" else "radiance"
                sid = emit.orthorectify(main, var, bbox=tuple(req.bbox) if var == "reflectance" else None,
                                        mask_path=mask, dtype=np.float16 if var == "reflectance" else np.float32)
                if var == "reflectance" and unc is not None:
                    import json as _json

                    _set(jid, message="orthorectifying per-band uncertainty")
                    crop = _json.loads((settings.scenes_dir / sid / "crop.json").read_text())
                    emit.ortho_uncertainty(unc, sid, tuple(crop))
                if var == "radiance":
                    import re as _re

                    ts = _re.search(r"_(\d{8}T\d{6})", main.name).group(1)
                    _set(jid, message="fetching NASA L2B CH4 enhancement, uncertainty, sensitivity")
                    _set(jid, ch4_reference=emit.attach_ch4_reference(sid, ts))
                if var == "reflectance":
                    from ..ingest import layers, worldcover

                    layers.write_rgb_cog(sid)
                    layers.write_mission_indices(sid)
                    worldcover.attach(sid)
                if req.cleanup_raw:
                    for p in files:
                        if var == "reflectance" or p != main:  # keep L1B for the methane filter
                            p.unlink(missing_ok=True)
                done.append(sid)
        for sid in done:
            persist.upsert_scene(SceneMeta.load(settings.scenes_dir / sid / "meta.json"))
        _set(jid, status="completed", scenes=done, message=f"{len(done)} scene(s) ready")
    except Exception as e:
        _set(jid, status="failed", message=str(e), trace=traceback.format_exc()[-2000:])


@router.post("")
def start(req: IngestIn):
    jid = str(uuid.uuid4())[:8]
    _jobs[jid] = {"id": jid, "status": "queued", "request": req.model_dump(), "message": "queued", "scenes": []}
    _pool.submit(_work, jid, req)
    return _jobs[jid]


@router.get("")
def jobs():
    return list(_jobs.values())[::-1]


@router.get("/{jid}")
def job(jid: str):
    if jid not in _jobs:
        raise HTTPException(404)
    return _jobs[jid]


@router.get("/disk/usage")
def disk():
    import shutil

    total = sum(f.stat().st_size for f in settings.spectra_data_dir.rglob("*") if f.is_file())
    free = shutil.disk_usage(settings.spectra_data_dir).free
    return {"data_dir": str(settings.spectra_data_dir.resolve()), "used_mb": round(total / 2**20, 1), "free_gb": round(free / 2**30, 1),
            "scenes": len(cache.list())}
