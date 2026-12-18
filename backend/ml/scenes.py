"""Scene access for the model scripts: which folders to process, masks, sun angle.

Only the Nagpur Sentinel-2 grid (meta.json bbox [79.0, 21.05, 79.12, 21.17]) and the
EMIT scene are processed; any other folder (test areas) is skipped.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path

import numpy as np

DATA = Path(__file__).resolve().parents[1] / "data"
SCENES = DATA / "scenes"
NAGPUR_BBOX = [79.0, 21.05, 79.12, 21.17]
EMIT_SCENE = "EMIT_L2A_RFL_002_20251218T072339"

# Sentinel-2 cube band order (see spectra/ingest/sentinel2.py)
S2_IDX = {b: i for i, b in enumerate(["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12"])}
# Inputs used by ESA SNAP's S2 biophysical processor (10 m bands excluded, 20 m bands only)
S2_RETRIEVAL_BANDS = ["B03", "B04", "B05", "B06", "B07", "B8A", "B11", "B12"]
SCL_KEEP = (4, 5)  # vegetation, not vegetated (bare soil)


def meta(scene_id: str) -> dict:
    return json.loads((SCENES / scene_id / "meta.json").read_text())


def acquired(scene_id: str, m: dict | None = None) -> dt.datetime:
    m = m or meta(scene_id)
    s = m.get("acquired") or ""
    if not s:
        import re

        t = re.search(r"_(\d{8}T\d{6})(?:_|$)", scene_id).group(1)
        s = f"{t[:4]}-{t[4:6]}-{t[6:8]}T{t[9:11]}:{t[11:13]}:{t[13:15]}Z"
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def nagpur_s2_scenes() -> list[str]:
    out = []
    for d in sorted(SCENES.iterdir()):
        f = d / "meta.json"
        if not f.exists():
            continue
        m = json.loads(f.read_text())
        if m.get("instrument") != "Sentinel-2":
            continue
        if [round(float(v), 4) for v in m.get("bbox", [])] != NAGPUR_BBOX:
            continue
        out.append(d.name)
    return sorted(out, key=lambda s: acquired(s))


def solar_zenith_deg(when: dt.datetime, lon: float, lat: float) -> float:
    """Solar zenith angle (NOAA general solar position equations, accurate to well under 1 degree)."""
    when = when.astimezone(dt.timezone.utc)
    doy = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60 + when.second / 3600
    g = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    tst = hour * 60 + eqtime + 4 * lon
    ha = math.radians(tst / 4 - 180)
    phi = math.radians(lat)
    cosz = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(ha)
    return math.degrees(math.acos(max(-1.0, min(1.0, cosz))))


def scene_sun_zenith(scene_id: str) -> float:
    m = meta(scene_id)
    b = m["bbox"]
    return solar_zenith_deg(acquired(scene_id, m), (b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def s2_land_mask(scl: np.ndarray, block: np.ndarray) -> np.ndarray:
    """Keep SCL 4 (vegetation) and 5 (bare soil) with finite, positive reflectance in every input band."""
    keep = np.isin(scl, SCL_KEEP)
    with np.errstate(invalid="ignore"):
        keep &= np.all(np.isfinite(block), axis=-1) & np.all(block > 0, axis=-1)
    return keep


def emit_land_mask(block: np.ndarray, wl) -> np.ndarray:
    """EMIT has no SCL here: keep finite pixels that are not water (MNDWI > 0) and not bright cloud (blue > 0.25)."""
    wl = np.asarray(wl)
    i = lambda nm: int(np.argmin(np.abs(wl - nm)))  # noqa: E731
    blue, green, swir1 = block[..., i(470)], block[..., i(560)], block[..., i(1610)]
    with np.errstate(invalid="ignore", divide="ignore"):
        mndwi = (green - swir1) / (green + swir1)
        keep = np.isfinite(blue) & np.isfinite(green) & np.isfinite(swir1)
        keep &= ~(mndwi > 0) & ~(blue > 0.25)
    return keep
