"""Analysis areas and the district-wide context layer.

An analysis area is one Sentinel-2 grid (a bbox) with its stack of dates. The map shows the whole
district as live Sentinel-2 true colour from Planetary Computer; SPECTRA's own layers (stress,
algae, clouds) exist only inside areas whose cubes have been ingested. A person or the agent adds
an area, and the engine downloads its dates in the background.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from datetime import date, timedelta

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from ..config import settings
from ..store import cache
from . import data as ingest_api

router = APIRouter(prefix="/api", tags=["areas"])

# Nagpur district (OpenStreetMap boundary, rounded outwards); the app also draws the outline
DISTRICT_BBOX = (78.24, 20.58, 79.66, 21.73)
# one area is at most ~0.25 deg a side (~27 km): about 45 MB per date at 20 m, safe on a 6 GB laptop
MAX_SIDE_DEG = 0.25

_lock = threading.Lock()


def _registry_path():
    return settings.spectra_data_dir / "areas.json"


def _registry() -> list[dict]:
    p = _registry_path()
    return json.loads(p.read_text()) if p.exists() else []


def _save_registry(items: list[dict]) -> None:
    _registry_path().write_text(json.dumps(items, indent=1))


def _key(bbox) -> str:
    return hashlib.sha1(",".join(f"{v:.3f}" for v in bbox).encode()).hexdigest()[:10]


def _named(bbox) -> str | None:
    k = _key(bbox)
    return next((a["name"] for a in _registry() if a["id"] == k), None)


@router.get("/areas")
def areas():
    """Every analysis area on disk: its bbox, dates and scenes, newest date last."""
    groups: dict[str, dict] = {}
    for m in sorted(cache.list(), key=lambda m: m.acquired):
        bbox = [round(float(v), 5) for v in m.bbox]
        k = _key(bbox) + ("" if m.instrument == "Sentinel-2" else "-emit")
        g = groups.setdefault(k, {"id": k, "bbox": bbox, "instrument": m.instrument, "scene_ids": [], "dates": []})
        g["scene_ids"].append(m.scene_id)
        g["dates"].append((m.acquired or "")[:10])
    out = []
    for g in groups.values():
        name = _named(g["bbox"])
        if not name and g["instrument"] == "Sentinel-2" and abs(g["bbox"][0] - 79.0) < 1e-3 and abs(g["bbox"][1] - 21.05) < 1e-3:
            name = "Nagpur city and Ambazari"
        if not name and g["instrument"] != "Sentinel-2":
            name = f"{g['instrument']} hyperspectral scene, {g['dates'][-1]}"
        g["name"] = name or f"Area at {(g['bbox'][0] + g['bbox'][2]) / 2:.3f} E, {(g['bbox'][1] + g['bbox'][3]) / 2:.3f} N"
        g["latest"] = g["scene_ids"][-1]
        out.append(g)
    pending = [a for a in _registry() if a.get("job") and not any(o["id"] == a["id"] for o in out)]
    for a in pending:
        job = ingest_api._jobs.get(a["job"])
        if job is None:  # the engine restarted while this download ran: the job is gone, say so plainly
            job = {"status": "failed", "message": "the download stopped when the engine restarted; add the place again"}
        out.append({"id": a["id"], "bbox": a["bbox"], "instrument": "Sentinel-2", "scene_ids": [], "dates": [], "name": a["name"],
                    "latest": None, "pending": True, "job": a["job"], "status": job.get("status", "unknown"), "message": job.get("message")})
    return out


class AreaIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    bbox: list[float] = Field(min_length=4, max_length=4)
    dates: int = Field(6, ge=2, le=12)
    days: int = Field(90, ge=20, le=200)
    max_cloud: float = Field(30, ge=0, le=80)


@router.post("/areas")
def add_area(a: AreaIn):
    """Register an area and download its Sentinel-2 dates in the background (one ingest at a time)."""
    x0, y0, x1, y1 = a.bbox
    if not (x1 > x0 and y1 > y0):
        raise HTTPException(422, "bbox must be [west, south, east, north]")
    if x1 - x0 > MAX_SIDE_DEG or y1 - y0 > MAX_SIDE_DEG:
        raise HTTPException(422, f"area too large: keep each side under {MAX_SIDE_DEG} degrees (about 27 km)")
    if x1 - x0 < 0.005 or y1 - y0 < 0.005:
        raise HTTPException(422, "area too small: make each side at least 0.005 degrees (about 500 m)")
    bbox = [round(v, 4) for v in a.bbox]
    end = date.today()
    start = end - timedelta(days=a.days)
    req = ingest_api.IngestIn(source="sentinel2", bbox=bbox, start=start.isoformat(), end=end.isoformat(), n=a.dates, max_cloud=a.max_cloud)
    job = ingest_api.start(req)
    with _lock:
        reg = [r for r in _registry() if r["id"] != _key(bbox)]
        reg.append({"id": _key(bbox), "name": a.name.strip(), "bbox": bbox, "job": job["id"], "created": time.time()})
        _save_registry(reg)
    return {"id": _key(bbox), "job": job["id"], "bbox": bbox, "name": a.name.strip(), "status": job["status"]}


# ---------------------------------------------------------------- district context layer

_mosaic: dict = {}


@router.get("/context/basemap")
def basemap():
    """XYZ tiles of the clearest recent Sentinel-2 L2A passes over the whole district (Planetary Computer, keyless)."""
    now = time.time()
    if _mosaic.get("expires", 0) > now:
        return _mosaic["value"]
    x0, y0, x1, y1 = DISTRICT_BBOX
    end = date.today()
    start = end - timedelta(days=60)
    body = {
        "collections": ["sentinel-2-l2a"], "filter-lang": "cql2-json",
        "filter": {"op": "and", "args": [
            {"op": "s_intersects", "args": [{"property": "geometry"}, {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}]},
            {"op": "anyinteracts", "args": [{"property": "datetime"}, {"interval": [f"{start}T00:00:00Z", f"{end}T23:59:59Z"]}]},
            {"op": "<=", "args": [{"property": "eo:cloud_cover"}, 10]}]},
        "sortby": [{"field": "eo:cloud_cover", "direction": "asc"}],
    }
    try:
        r = httpx.post("https://planetarycomputer.microsoft.com/api/data/v1/mosaic/register", json=body, timeout=20)
        r.raise_for_status()
        sid = r.json()["searchid"]
    except Exception as e:
        raise HTTPException(503, f"Planetary Computer mosaic unavailable: {e}")
    q = "collection=sentinel-2-l2a&assets=B04&assets=B03&assets=B02&nodata=0&color_formula=Gamma+RGB+3.2+Saturation+0.8+Sigmoidal+RGB+25+0.35"
    value = {
        "tiles": f"https://planetarycomputer.microsoft.com/api/data/v1/mosaic/{sid}/tiles/WebMercatorQuad/{{z}}/{{x}}/{{y}}@1x.png?{q}",
        "source": "ESA Sentinel-2 L2A, clearest passes (cloud <= 10%) " + f"{start} to {end}, via Microsoft Planetary Computer",
        "district_bbox": list(DISTRICT_BBOX), "minzoom": 8, "id": str(uuid.uuid5(uuid.NAMESPACE_URL, sid)),
    }
    _mosaic.update(value=value, expires=now + 6 * 3600)
    return value


# Planetary Computer takes 1-5 s per mosaic tile; the engine keeps each tile on disk so a demo never waits twice
_TILE_DIR = lambda: settings.spectra_data_dir / ".cache" / "basemap"  # noqa: E731


def _fetch_tile(z: int, x: int, y: int) -> bytes | None:
    p = _TILE_DIR() / f"{z}_{x}_{y}.png"
    if p.exists():
        return p.read_bytes()
    url = basemap()["tiles"].replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y))
    r = httpx.get(url, timeout=40)
    if r.status_code == 204 or not r.content:
        return None
    r.raise_for_status()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".part")
    tmp.write_bytes(r.content)
    tmp.replace(p)
    return r.content


@router.get("/context/tiles/{z}/{x}/{y}.png")
def context_tile(z: int, x: int, y: int):
    from fastapi import Response

    try:
        data = _fetch_tile(z, x, y)
    except Exception as e:  # the district layer is context only: a missing tile shows the street map underneath
        import logging

        logging.getLogger("spectra").warning("context tile %s/%s/%s failed: %s", z, x, y, e)
        return Response(status_code=204)
    if data is None:
        return Response(status_code=204)
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


def _tiles_for(bbox, z):
    import math

    def t(lon, lat):
        n = 2 ** z
        la = math.radians(lat)
        return int((lon + 180) / 360 * n), int((1 - math.log(math.tan(la) + 1 / math.cos(la)) / math.pi) / 2 * n)

    (x0, y1), (x1, y0) = t(bbox[0], bbox[1]), t(bbox[2], bbox[3])
    return [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def prewarm_basemap(max_zoom: int = 11) -> None:
    """Fetch the district view (zoom 8 to 11, about 130 tiles) in the background when the engine starts."""
    import logging
    from concurrent.futures import ThreadPoolExecutor

    try:
        jobs = [t for z in range(8, max_zoom + 1) for t in _tiles_for(DISTRICT_BBOX, z)]
        with ThreadPoolExecutor(6) as ex:
            list(ex.map(lambda t: _safe(*t), jobs))
    except Exception as e:
        logging.getLogger("spectra").warning("basemap prewarm stopped: %s", e)


def _safe(z, x, y):
    try:
        _fetch_tile(z, x, y)
    except Exception:
        pass


# ---------------------------------------------------------------- continuous monitoring

@router.get("/monitor")
def monitor_status():
    """What the background monitor is doing: per-area latest pass, pending downloads, email set up or not."""
    from .. import monitor
    return monitor.status()


@router.post("/monitor/run")
def monitor_run():
    """Run one monitoring round now, on a background thread (returns at once)."""
    from .. import monitor
    threading.Thread(target=monitor.run_once, daemon=True, name="monitor-now").start()
    return {"started": True}


@router.get("/monitor/alerts")
def monitor_alerts():
    from .. import monitor
    return monitor.alerts()


@router.post("/monitor/test-email")
def monitor_test_email():
    """Send one test alert to the configured address."""
    from .. import monitor
    a = {"title": "Test alert", "detail": "If you can read this, SPECTRA's email alerts work.", "area": "test", "date": date.today().isoformat()}
    return {"result": monitor._email(a)}
