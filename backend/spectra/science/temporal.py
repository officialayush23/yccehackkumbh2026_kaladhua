"""Multi-date analysis: per-pixel time series, multi-temporal differencing, severity.

Everything here works on the Sentinel-2 dates already ingested over an area (all computed
from the real cubes on disk). No land-cover label is used to decide anything: WorldCover is
kept as the independent truth for evaluation only.

Multi-temporal differencing (handbook: "SCL/quality masks plus multi-temporal differencing")
  A bright roof, a quarry or bare soil looks the same on every date; a crop field greens up and
  is harvested. Across the dates we have, a pixel is ACTIVE VEGETATION only if
      max NDVI >= 0.5  and  (max NDVI - min NDVI) >= 0.2
  otherwise it is temporally flat (roof / bare soil / fallow / permanent water) and is not
  assessed for crop stress.

Severity (same date, robust): robust z of NDRE against all clear, canopy-covered, temporally
active pixels of that date:  z = (x - median) / (1.4826 * MAD)
      z <= -2.5 severe | <= -1.5 moderate | <= -1.0 watch | otherwise healthy
RGB comparison uses VARI = (G - R) / (G + R - B), the visible-only index, scored the same way.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from ..store import cache

Q_CLOUD, Q_CIRRUS, Q_WATER, Q_SHADOW, Q_NODATA = 1, 2, 4, 32, 128
ALGO_VERSION = "temporal-0.1"
ACTIVE_MAX_NDVI, ACTIVE_AMPLITUDE, CANOPY_NDVI = 0.5, 0.2, 0.3
SEVERITY = [(-2.5, "severe"), (-1.5, "moderate"), (-1.0, "watch")]
BANDS_NM = {"blue": 490, "green": 560, "red": 665, "re705": 705, "re720": 720, "re790": 790, "nir": 865, "swir1": 1610}


def _nd(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        return (a - b) / (a + b)


def _idx(wl, nm):
    return int(np.argmin(np.abs(np.asarray(wl) - nm)))


def indices_from(cube_or_spec, wl) -> dict:
    """Indices from a (..., bands) array: works for one spectrum or a whole scene."""
    g = {k: np.asarray(cube_or_spec[..., _idx(wl, nm)], dtype=np.float32) for k, nm in BANDS_NM.items()}
    with np.errstate(divide="ignore", invalid="ignore"):
        vari = (g["green"] - g["red"]) / (g["green"] + g["red"] - g["blue"])
    return {
        "ndvi": _nd(g["nir"], g["red"]),
        "ndre": _nd(g["re790"], g["re720"]),  # same red-edge pair as the evaluation harness
        "ndmi": _nd(g["nir"], g["swir1"]),
        "ndci": _nd(g["re705"], g["red"]),
        "mndwi": _nd(g["green"], g["swir1"]),
        "vari": vari,
        "ndti": _nd(g["red"], g["green"]),  # turbidity: muddy water reflects more red than green
    }


def severity_label(z) -> str:
    if z is None or not np.isfinite(z):
        return "not assessed"
    for th, name in SEVERITY:
        if z <= th:
            return name
    return "healthy"


def quality_label(q: int | None) -> str | None:
    if q is None:
        return None
    if q & Q_NODATA:
        return "no data"
    if q & (Q_CLOUD | Q_CIRRUS):
        return "cloud"
    if q & Q_SHADOW:
        return "shadow"
    if q & Q_WATER:
        return "water"
    return "clear"


def s2_dates_for(scene_id: str) -> list:
    """All Sentinel-2 scenes on exactly the same grid as scene_id, oldest first."""
    sc = cache.get(scene_id)
    key = (tuple(sc.meta.shape), tuple(np.round(sc.meta.geotransform, 3)), sc.meta.crs)
    out = []
    for m in cache.list():
        if m.instrument != "Sentinel-2":
            continue
        if (tuple(m.shape), tuple(np.round(m.geotransform, 3)), m.crs) == key:
            out.append(m)
    return sorted(out, key=lambda m: m.acquired)


@lru_cache(maxsize=16)
def scene_arrays(scene_id: str) -> dict:
    """Whole-scene indices + clear mask for one date (about 2 MB per index at 20 m over a district)."""
    sc = cache.get(scene_id)
    ind = indices_from(sc.cube, sc.meta.wavelengths)
    q = np.asarray(sc.mask) if sc.mask is not None else np.zeros(ind["ndvi"].shape, np.uint8)
    clear = (q & (Q_CLOUD | Q_CIRRUS | Q_SHADOW | Q_NODATA | Q_WATER)) == 0
    return {**ind, "q": q, "clear": clear & np.isfinite(ind["ndvi"])}


@lru_cache(maxsize=4)
def activity(stack_key: tuple) -> dict:
    """Multi-temporal differencing over all dates of one grid (stack_key = scene ids)."""
    mx = mn = None
    for sid in stack_key:
        a = scene_arrays(sid)
        v = np.where(a["clear"], a["ndvi"], np.nan)
        mx = v if mx is None else np.fmax(mx, v)
        mn = v if mn is None else np.fmin(mn, v)
    amp = mx - mn
    active = (mx >= ACTIVE_MAX_NDVI) & (amp >= ACTIVE_AMPLITUDE)
    return {"max_ndvi": mx, "amplitude": amp, "active": active, "n_dates": len(stack_key)}


def stack_key(scene_id: str) -> tuple:
    return tuple(m.scene_id for m in s2_dates_for(scene_id))


@lru_cache(maxsize=16)
def population(scene_id: str, key: tuple) -> dict:
    """Median/MAD of NDRE and VARI over assessed pixels of one date (clear, canopy, temporally active)."""
    a = scene_arrays(scene_id)
    act = activity(key)["active"] if len(key) >= 3 else np.ones_like(a["clear"])
    assessed = a["clear"] & (a["ndvi"] >= CANOPY_NDVI) & act
    out = {"n_assessed": int(assessed.sum())}
    for k in ("ndre", "vari"):
        v = a[k][assessed]
        v = v[np.isfinite(v)]
        if v.size < 50:
            out[k] = None
            continue
        med = float(np.median(v))
        mad = float(np.median(np.abs(v - med)) * 1.4826)
        out[k] = (med, mad if mad > 1e-4 else None)
    return out


def robust_z(x, stats):
    if stats is None or stats[1] is None or x is None or not np.isfinite(x):
        return None
    return (float(x) - stats[0]) / stats[1]


def severity_map(scene_id: str) -> dict:
    """Per-pixel severity classes for one date (0 not assessed, 1 healthy, 2 watch, 3 moderate, 4 severe)."""
    key = stack_key(scene_id)
    a = scene_arrays(scene_id)
    act = activity(key)
    pop = population(scene_id, key)
    temporal = len(key) >= 3
    assessed = a["clear"] & (a["ndvi"] >= CANOPY_NDVI) & (act["active"] if temporal else True)
    sev = np.zeros(a["ndvi"].shape, np.uint8)
    if pop.get("ndre"):
        med, mad = pop["ndre"]
        z = (a["ndre"] - med) / (mad or np.nan)
        sev[assessed] = 1
        sev[assessed & (z <= -1.0)] = 2
        sev[assessed & (z <= -1.5)] = 3
        sev[assessed & (z <= -2.5)] = 4
    else:
        z = np.full(a["ndvi"].shape, np.nan, np.float32)
    flat = a["clear"] & ~act["active"] if temporal else np.zeros_like(a["clear"])
    return {"severity": sev, "z": z, "assessed": assessed, "temporally_flat": flat, "temporal": temporal,
            "n_dates": len(key), "dates": list(key)}


def pixel_series(lon: float, lat: float, instrument: str = "Sentinel-2") -> dict:
    """Index time series at one point over every ingested date that covers it."""
    metas = sorted([m for m in cache.list() if m.instrument == instrument], key=lambda m: m.acquired)
    rows = []
    for m in metas:
        sc = cache.get(m.scene_id)
        rc = sc.lonlat_to_rc(lon, lat)
        if rc is None:
            continue
        spec = sc.spectrum(*rc)
        ind = {k: float(v) for k, v in indices_from(spec, m.wavelengths).items()}
        q = int(sc.mask[rc]) if sc.mask is not None else None
        key = stack_key(m.scene_id)
        pop = population(m.scene_id, key)
        z_re, z_rgb = robust_z(ind["ndre"], pop.get("ndre")), robust_z(ind["vari"], pop.get("vari"))
        rows.append({"scene_id": m.scene_id, "date": m.acquired[:10], "quality": quality_label(q),
                     **{k: (round(v, 4) if np.isfinite(v) else None) for k, v in ind.items()},
                     "z_ndre": None if z_re is None else round(z_re, 2), "z_vari": None if z_rgb is None else round(z_rgb, 2)})

    clear = [r for r in rows if r["quality"] == "clear" and r["ndvi"] is not None]
    nd = [r["ndvi"] for r in clear]
    temporal = None
    if len(nd) >= 3:
        mx, mn = max(nd), min(nd)
        active = mx >= ACTIVE_MAX_NDVI and (mx - mn) >= ACTIVE_AMPLITUDE
        temporal = {"dates_used": len(nd), "max_ndvi": round(mx, 3), "amplitude": round(mx - mn, 3), "active_vegetation": active,
                    "verdict": "active vegetation: greens up and changes across dates" if active else
                    "temporally flat: same on every date, so roof / bare soil / fallow / permanent surface, not assessed for crop stress"}

    prev = None
    for r in rows:
        assessed = r["quality"] == "clear" and (r["ndvi"] or 0) >= CANOPY_NDVI and (temporal is None or temporal["active_vegetation"])
        r["severity"] = severity_label(r["z_ndre"]) if assessed else "not assessed"
        r["rgb_severity"] = severity_label(r["z_vari"]) if assessed else "not assessed"
        if prev is not None and r["quality"] == "clear":
            r["delta"] = {k: (round(r[k] - prev[k], 4) if r[k] is not None and prev[k] is not None else None) for k in ("ndvi", "ndre", "ndmi", "ndci", "vari")}
            r["delta_vs"] = prev["date"]
        if r["quality"] == "clear":
            prev = r

    def onset(field):
        for i in range(len(clear) - 1):  # flagged on two consecutive clear dates (persistence)
            a, b = clear[i], clear[i + 1]
            if (a[field] or 0) <= -1.5 and (b[field] or 0) <= -1.5:
                return a["date"]
        return None

    lead = None
    if temporal and temporal["active_vegetation"]:
        s, g = onset("z_ndre"), onset("z_vari")
        if s or g:
            import datetime as dt
            days = (dt.date.fromisoformat(g) - dt.date.fromisoformat(s)).days if s and g else None
            lead = {"spectral_onset": s, "rgb_onset": g, "days_earlier_than_rgb": days,
                    "note": "red-edge flagged it but RGB never did in these dates" if s and not g else None}
    return {"lon": lon, "lat": lat, "series": rows, "temporal_differencing": temporal, "lead_time": lead,
            "method": ALGO_VERSION}
