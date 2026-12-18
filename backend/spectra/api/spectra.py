"""Latency-critical endpoints. No LLM, no agent, no network calls on this path."""
from __future__ import annotations

import numpy as np
from fastapi import APIRouter, HTTPException, Query

from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel

from .. import brief, chat, explain
from ..science import agriculture, temporal, water
from ..science.confounders import classify
from ..science.references import match, scene_references
from ..science.spectral import usable_bands
from ..agent.tools import jsonable
from ..config import settings
from ..store import Timer, cache

router = APIRouter(prefix="/api", tags=["spectra"])


def _clean(a):
    return [None if not np.isfinite(v) else round(float(v), 5) for v in a]


@router.get("/scenes")
def list_scenes():
    return [
        _json_safe(_with_virtual({k: m.__dict__[k] for k in ("scene_id", "product", "instrument", "granule_id", "acquired", "bbox", "layers", "shape", "units")}))
        for m in cache.list()
    ]


def _with_virtual(d: dict) -> dict:
    """Quality and crop-severity overlays exist for every Sentinel-2 date; tiles build them on first use."""
    if d.get("instrument") == "Sentinel-2" and isinstance(d.get("layers"), list):
        d["layers"] = list(d["layers"]) + [x for x in ("quality", "severity", "algae", "mud", "weed") if x not in d["layers"]]
    elif isinstance(d.get("layers"), list) and "quality" not in d["layers"]:
        d["layers"] = list(d["layers"]) + ["quality"]
    return d


def _json_safe(v):
    """JSON has no NaN/Infinity (Sentinel-2 scenes store nodata = NaN): send null instead."""
    if isinstance(v, float) and not np.isfinite(v):
        return None
    if isinstance(v, dict):
        return {k: _json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_safe(x) for x in v]
    return v


@router.get("/scenes/{scene_id}")
def scene_meta(scene_id: str):
    try:
        return _json_safe(_with_virtual(dict(cache.get(scene_id).meta.__dict__)))
    except KeyError:
        raise HTTPException(404, "scene not found")


@router.get("/scenes/{scene_id}/references")
def references(scene_id: str):
    try:
        sc = cache.get(scene_id)
    except KeyError:
        raise HTTPException(404, "scene not found")
    return {"wavelengths": sc.meta.wavelengths, "references": scene_references(sc)}


@router.get("/spectra/pixel")
def pixel(scene_id: str, lon: float = Query(...), lat: float = Query(...), compare: str | None = None):
    t = Timer()
    try:
        sc = cache.get(scene_id)
    except KeyError:
        raise HTTPException(404, "scene not found")
    rc = sc.lonlat_to_rc(lon, lat)
    if rc is None:
        raise HTTPException(422, "point outside scene")
    r, c = rc
    spec = sc.spectrum(r, c)
    t_read = t.ms
    wl = sc.meta.wavelengths
    ok = usable_bands(wl, sc.meta.good_bands)
    shown = np.where(ok, spec, np.nan)
    qflag = int(sc.mask[r, c]) if sc.mask is not None else None
    unc = np.asarray(sc.unc[r, c, :], dtype=np.float32) if sc.unc is not None else None

    out = {
        "scene_id": scene_id,
        "granule_id": sc.meta.granule_id,
        "acquired": sc.meta.acquired,
        "row": r,
        "col": c,
        "pixel_center": sc.rc_to_lonlat(r, c),
        "units": sc.meta.units,
        "wavelengths": sc.meta.wavelengths,
        "values": _clean(shown),
        "masked_bands": int((~ok).sum()),
        "uncertainty": _clean(np.where(ok, unc, np.nan)) if unc is not None else None,
        "uncertainty_source": "EMIT L2A reflectance uncertainty (1σ, per band)" if unc is not None else None,
        "quality_flag": qflag,
    }
    if "reflectance" in sc.meta.units.lower() or sc.meta.product.startswith("EMITL2A") or sc.meta.instrument == "Sentinel-2":
        cls = classify(shown, wl, qflag)
        out["classification"] = cls
        if cls["class"] == "vegetation":
            out["agriculture"] = agriculture.emit_features(shown, wl)
        elif cls["class"] == "water":
            out["water"] = water.emit_features(shown, wl)

    if sc.ch4:
        out["methane"] = {k: (None if not np.isfinite(float(v[r, c])) else round(float(v[r, c]), 2)) for k, v in sc.ch4.items()}
        out["methane"]["units"] = "ppm·m"

    refs = scene_references(sc)
    if refs:
        out["reference_match"] = match(spec, refs, ok)

    if compare:
        try:
            sc2 = cache.get(compare)
            rc2 = sc2.lonlat_to_rc(lon, lat)
            if rc2:
                s2 = sc2.spectrum(*rc2)
                out["compare"] = {"scene_id": compare, "acquired": sc2.meta.acquired, "values": _clean(np.where(ok, s2, np.nan))}
        except KeyError:
            out["compare"] = {"error": "compare scene not found"}

    out["latency_ms"] = {"read": t_read, "total_server": t.ms}
    return jsonable(out)


@router.get("/spectra/series")
def series(lon: float = Query(...), lat: float = Query(...), instrument: str = "Sentinel-2"):
    """Temporal change at one point: indices on every ingested date, deltas, severity, multi-date differencing, lead time vs RGB."""
    t = Timer()
    out = temporal.pixel_series(lon, lat, instrument)
    out["latency_ms"] = t.ms
    return jsonable(out)


def _brief(scene_id: str):
    try:
        return brief.build(scene_id)
    except KeyError:
        raise HTTPException(404, "scene not found")
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/brief/{scene_id}.md", response_class=PlainTextResponse)
def brief_md(scene_id: str):
    return brief.markdown(_brief(scene_id))


@router.get("/brief/{scene_id}.html", response_class=HTMLResponse)
def brief_html(scene_id: str):
    b = _brief(scene_id)
    return brief.to_html(brief.markdown(b), f"SPECTRA district brief {b['date']}")


@router.get("/brief/{scene_id}")
def brief_json(scene_id: str):
    return jsonable(_brief(scene_id))

class ChatIn(BaseModel):
    message: str
    session_id: str | None = None
    context: dict | None = None
    silent: bool = False  # the automatic greeting: not stored as a user message


@router.post("/chat")
def chat_turn(body: ChatIn):
    """Agent-first workspace: route → compute with tools → explain. Numbers come only from tools."""
    return jsonable(chat.handle(body.session_id, body.message, body.context, body.silent))


@router.get("/answers/crops")
def answers_crops(scene_id: str, lon: float | None = None, lat: float | None = None):
    """Crops: the area picture (officers, departments) and, with a point, one field (farmers)."""
    from .. import answers

    out = answers.crops_area(scene_id)
    if lon is not None and lat is not None:
        out["field"] = answers.crops_field(lon, lat, scene_id)
    return jsonable(out)


@router.get("/answers/water")
def answers_water(scene_id: str):
    """Water: every lake ranked by algae and weed, with change since the first date."""
    from .. import answers

    return jsonable(answers.water(scene_id))


@router.get("/answers/methane")
def answers_methane():
    from .. import answers

    return jsonable(answers.methane())


@router.get("/chats")
def chat_list(limit: int = 30):
    """Saved analyst conversations, newest first (Supabase)."""
    from .. import persist

    return jsonable({"enabled": persist.enabled(), "chats": persist.recent_chats(limit)})


@router.get("/chats/{session_id}")
def chat_get(session_id: str):
    """One saved conversation with every message, so the workspace can reopen it."""
    from .. import persist

    saved = persist.load_chat(session_id)
    if not saved:
        raise HTTPException(404, "chat not found")
    return jsonable(saved)


@router.get("/methodology")
def methodology():
    return {"groups": [{"id": g, "title": t, "terms": [{"key": k, **v} for k, v in explain.TERMS.items() if v["group"] == g]}
                       for g, t in explain.GROUPS]}


@router.get("/layers/{scene_id}/{layer}/stats")
def layer_stats_ep(scene_id: str, layer: str):
    """Legend, hectares per colour class, highest and lowest sectors, and (for clouds) every date of the area."""
    from .. import layer_stats

    if scene_id not in {m.scene_id for m in cache.list()}:
        raise HTTPException(404, "unknown scene")
    return _json_safe(layer_stats.stats(scene_id, layer))


@router.get("/methane/examples")
def methane_examples():
    """Test scenes with NASA's plume outlines and the trained model's detections (services/ch4seg build_examples)."""
    p = settings.spectra_data_dir / "methane_examples" / "index.json"
    if not p.exists():
        raise HTTPException(404, "methane examples not built on this machine")
    import json as _json

    return _json_safe(_json.loads(p.read_text().replace("NaN", "null")))


@router.get("/methane/examples/{name}")
def methane_example_file(name: str):
    from fastapi.responses import FileResponse

    import re as _re

    if not _re.fullmatch(r"[a-z]+_\d{8}T\d{6}_\d{7}_\d{3}_(enh|nasa|ours)\.png", name):
        raise HTTPException(404)
    p = settings.spectra_data_dir / "methane_examples" / name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "max-age=86400"})
