"""Methane plume API: regions, scenes, records, overlays and pixel reads.

Everything is served from files written by `python -m scripts.ch4_build`; no model runs on a request.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from ..config import settings

router = APIRouter(prefix="/api/ch4", tags=["methane"])
_NAME = re.compile(r"^[a-z0-9_]+$")
_GRAN = re.compile(r"^\d{8}T\d{6}_\d{7}_\d{3}$")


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
def _index(region: str, mtime: float) -> dict:
    return json.loads((_root() / region / "index.json").read_text())


def index(region: str) -> dict:
    p = _region_dir(region) / "index.json"
    return _index(region, p.stat().st_mtime)


@router.get("/regions")
def regions():
    out = []
    if _root().exists():
        for d in sorted(_root().iterdir()):
            if (d / "index.json").exists():
                idx = index(d.name)
                sc = idx["scenes"]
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
    d = _region_dir(region)
    out = []
    for s in index(region)["scenes"]:
        out += json.loads((d / f"{s['granule']}.records.json").read_text())
    if status:
        out = [r for r in out if r["status"] == status]
    return out


@router.get("/{region}/{granule}/records")
def scene_records(region: str, granule: str):
    _check_gran(granule)
    p = _region_dir(region) / f"{granule}.records.json"
    if not p.exists():
        raise HTTPException(404, "unknown scene")
    return json.loads(p.read_text())


@router.get("/{region}/{granule}/overlay/{kind}.png")
def overlay(region: str, granule: str, kind: str):
    _check_gran(granule)
    if kind not in ("prob", "mf"):
        raise HTTPException(400, "kind must be prob or mf")
    p = _region_dir(region) / f"{granule}.{kind}.png"
    if not p.exists():
        raise HTTPException(404, "no overlay")
    return FileResponse(p, media_type="image/png")


@lru_cache(maxsize=8)
def _pix(path: str, mtime: float) -> dict:
    z = np.load(path)
    return {k: z[k] for k in z.files}


@router.get("/{region}/{granule}/pixel")
def pixel(region: str, granule: str, lon: float, lat: float):
    _check_gran(granule)
    p = _region_dir(region) / f"{granule}.pix.npz"
    if not p.exists():
        raise HTTPException(404, "unknown scene")
    z = _pix(str(p), p.stat().st_mtime)
    a, b, c, d, e, f = [float(v) for v in z["transform"]]
    col, row = int((lon - c) / a), int((lat - f) / e)
    h, w = z["valid"].shape
    if not (0 <= row < h and 0 <= col < w):
        raise HTTPException(404, "outside scene")
    v = bool(z["valid"][row, col])
    num = lambda k: (None if not v or not np.isfinite(z[k][row, col]) else round(float(z[k][row, col]), 4))
    return {"row": row, "col": col, "valid": v, "prob": num("prob"), "mf_ppm_m": num("mf"), "snr": num("snr"),
            "albedo": num("albedo"), "cloud": bool(z["cloud"][row, col]), "water": bool(z["water"][row, col]),
            "inside_nasa_plume": bool(z["label"][row, col])}
