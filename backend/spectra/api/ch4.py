"""Methane plume API: regions, scenes, records, overlays and pixel reads.

Everything is served from files written by `python -m scripts.ch4_build`; no model runs on a request.
Only scenes listed in a region's index.json are served, so leftovers from older builds are never returned.
"""
from __future__ import annotations

import json
import logging
import math
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..config import settings

router = APIRouter(prefix="/api/ch4", tags=["methane"])
log = logging.getLogger("spectra.ch4")
_NAME = re.compile(r"^[a-z0-9_]+$")
_GRAN = re.compile(r"^\d{8}T\d{6}_\d{7}_\d{3}$")
STATUSES = ("confirmed", "candidate")


def _root() -> Path:
    return settings.spectra_data_dir / "ch4" / "out"


def _region_dir(region: str) -> Path:
    if not _NAME.match(region):
        raise HTTPException(400, "bad region")
    d = _root() / region
    if not (d / "index.json").exists():
        raise HTTPException(404, f"no methane results for {region}")
    return d


def _check_gran(granule: str):
    if not _GRAN.match(granule):
        raise HTTPException(400, "bad granule id")


@lru_cache(maxsize=16)
def _index(path: str, mtime: float) -> dict:
    idx = json.loads(Path(path).read_text())
    if not isinstance(idx, dict) or not isinstance(idx.get("scenes"), list):
        raise ValueError("index.json has no scenes list")
    return idx


def index(region: str) -> dict:
    p = _region_dir(region) / "index.json"
    try:
        return _index(str(p), p.stat().st_mtime)
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"methane index for {region} is unreadable ({e}); rebuild with scripts.ch4_build")


def _scene_file(region: str, granule: str, suffix: str) -> Path:
    """Path of one scene's output file; 404 unless the scene is in the index and the file exists."""
    _check_gran(granule)
    d = _region_dir(region)
    if granule not in {s["granule"] for s in index(region)["scenes"]}:
        raise HTTPException(404, "unknown scene")
    p = d / f"{granule}.{suffix}"
    if not p.exists():
        raise HTTPException(404, "no overlay" if suffix.endswith(".png") else "unknown scene")
    return p


def _read_json(p: Path):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"{p.name} is unreadable ({e}); rebuild with scripts.ch4_build")


BENCHMARK = Path(__file__).resolve().parents[3] / "docs" / "ch4" / "benchmark.json"


@router.get("/benchmark")
def benchmark():
    """Every methane method scored against NASA plumes on the same passes (written by scripts.ch4_benchmark)."""
    if not BENCHMARK.exists():
        raise HTTPException(404, "methane benchmark not run yet (python -m scripts.ch4_benchmark)")
    b = json.loads(BENCHMARK.read_text())
    keep = ("granules", "events", "events_touched", "touch_false_alerts", "touch_false_alerts_per_granule", "tp", "precision", "recall", "f1")
    regions = {}
    for name, r in (b.get("regions") or {}).items():
        rows = r.get("0.1") or {}
        regions[name] = [{"method": m, "ours": "(ours)" in m, **{k: v.get(k) for k in keep}} for m, v in rows.items()]
    return {"matching": b.get("matching"), "iou": 0.1, "vetting_rule": b.get("vetting_rule"), "regions": regions,
            "found_means": "a NASA plume event touched by at least one alert", "false_means": "an alert touching no NASA plume (NASA's list is incomplete, so some may be real)"}


@router.get("/regions")
def regions():
    out = []
    if _root().exists():
        for d in sorted(_root().iterdir()):
            if not (d.is_dir() and _NAME.match(d.name) and (d / "index.json").exists()):
                continue
            try:
                sc = index(d.name)["scenes"]
            except HTTPException as e:
                log.warning("skipping methane region %s: %s", d.name, e.detail)
                continue
            out.append({"region": d.name, "scenes": len(sc), "records": sum(s["records"] for s in sc),
                        "confirmed": sum(s["confirmed"] for s in sc),
                        "bounds": [min(s["bounds"][0] for s in sc), min(s["bounds"][1] for s in sc),
                                   max(s["bounds"][2] for s in sc), max(s["bounds"][3] for s in sc)] if sc else None})
    return out


@router.get("/{region}/scenes")
def scenes(region: str):
    idx = index(region)
    return {"region": region, "model": idx["model"], "scenes": idx["scenes"]}


@router.get("/{region}/records")
def region_records(region: str, status: str | None = None):
    if status is not None and status not in STATUSES:
        raise HTTPException(400, f"status must be one of {list(STATUSES)}")
    d = _region_dir(region)
    out = []
    for s in index(region)["scenes"]:
        p = d / f"{s['granule']}.records.json"
        if not p.exists():
            raise HTTPException(500, f"records for {s['granule']} are missing; rebuild with scripts.ch4_build")
        out += _read_json(p)
    if status:
        out = [r for r in out if r["status"] == status]
    return out


@router.get("/{region}/{granule}/records")
def scene_records(region: str, granule: str):
    return _read_json(_scene_file(region, granule, "records.json"))


@router.get("/{region}/{granule}/overlay/{kind}.png")
def overlay(region: str, granule: str, kind: str):
    _check_gran(granule)
    if kind not in ("prob", "mf"):
        raise HTTPException(400, "kind must be prob or mf")
    p = _scene_file(region, granule, f"{kind}.png")
    return FileResponse(p, media_type="image/png")


@lru_cache(maxsize=8)
def _pix(path: str, mtime: float) -> dict:
    with np.load(path) as z:   # load fully and close, so a rebuild can replace the file
        return {k: z[k] for k in z.files}


@router.get("/{region}/{granule}/pixel")
def pixel(region: str, granule: str, lon: float, lat: float):
    if not (math.isfinite(lon) and math.isfinite(lat)):
        raise HTTPException(400, "lon and lat must be finite numbers")
    p = _scene_file(region, granule, "pix.npz")
    try:
        z = _pix(str(p), p.stat().st_mtime)
    except (OSError, ValueError) as e:
        raise HTTPException(500, f"{p.name} is unreadable ({e}); rebuild with scripts.ch4_build")
    a, b, c, d, e, f = [float(v) for v in z["transform"]]
    col, row = math.floor((lon - c) / a), math.floor((lat - f) / e)   # floor: just west/north of the grid is outside
    h, w = z["valid"].shape
    if not (0 <= row < h and 0 <= col < w):
        raise HTTPException(404, "outside scene")
    v = bool(z["valid"][row, col])
    num = lambda k: (None if not v or not np.isfinite(z[k][row, col]) else round(float(z[k][row, col]), 4))
    return {"row": row, "col": col, "valid": v, "prob": num("prob"), "mf_ppm_m": num("mf"), "snr": num("snr"),
            "albedo": num("albedo"), "cloud": bool(z["cloud"][row, col]), "water": bool(z["water"][row, col]),
            "inside_nasa_plume": bool(z["label"][row, col])}
