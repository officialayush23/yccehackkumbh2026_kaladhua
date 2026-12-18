"""Answers for people, not pixels.

Each sector gets the facts its roles ask about, computed from the same arrays that
draw the map. The app picks which facts to lead with for each role; the analyst
may only phrase these numbers, never invent them.

Units: a Sentinel-2 pixel here is 20 m x 20 m = 0.04 ha.
"""
from __future__ import annotations

import json
from functools import lru_cache

import numpy as np
from scipy import ndimage

from .config import settings
from .science import temporal
from .store import cache

HA_PER_PX = 0.04

# Named water bodies inside the Nagpur study area, matched to detected water by distance (<= 700 m).
# A detected body with no name nearby is shown as "Water body near <lon, lat>" rather than guessed.
LAKES = [
    {"name": "Ambazari Lake", "lon": 79.038, "lat": 21.129},
    {"name": "Futala Lake", "lon": 79.042, "lat": 21.154},
    {"name": "Gandhisagar Lake", "lon": 79.099, "lat": 21.146},
    {"name": "Sonegaon Lake", "lon": 79.052, "lat": 21.100},
]


def _s2_ids(scene_id: str | None = None) -> list[str]:
    """Sentinel-2 dates, oldest first. With a scene id: only the dates on that scene's grid (one analysis area)."""
    if scene_id:
        return list(temporal.stack_key(scene_id))
    metas = sorted([m for m in cache.list() if m.instrument == "Sentinel-2"], key=lambda m: m.acquired)
    return [m.scene_id for m in metas]


def _date(sid: str) -> str:
    return cache.get(sid).meta.acquired[:10]


def _ha(n) -> float:
    return round(float(n) * HA_PER_PX, 1)


# ---------------------------------------------------------------- crops

def _grid_name(r: int, c: int, shape, n: int = 6) -> str:
    """A 6 x 6 grid of ~2 km sectors: rows A-F north to south, columns 1-6 west to east."""
    rr = min(n - 1, int(r / shape[0] * n))
    cc = min(n - 1, int(c / shape[1] * n))
    return f"{'ABCDEF'[rr]}{cc + 1}"


@lru_cache(maxsize=16)
def _severity_counts(scene_id: str) -> dict:
    s = temporal.severity_map(scene_id)
    sev = s["severity"]
    return {"date": _date(scene_id), "assessed_ha": _ha((sev > 0).sum()),
            **{k: _ha((sev == v).sum()) for k, v in (("healthy", 1), ("watch", 2), ("moderate", 3), ("severe", 4))}}


def crops_area(scene_id: str) -> dict:
    """For officers, departments and researchers: how much cropland is under stress, where, and is it rising."""
    s = temporal.severity_map(scene_id)
    sev = s["severity"]
    sc = cache.get(scene_id)
    shape = sev.shape
    # sectors to visit: moderate + severe area per ~2 km cell
    bad = sev >= 3
    cells: dict[str, dict] = {}
    n = 6
    rr = np.minimum(n - 1, (np.arange(shape[0]) / shape[0] * n).astype(int))
    cc = np.minimum(n - 1, (np.arange(shape[1]) / shape[1] * n).astype(int))
    cell_id = rr[:, None] * n + cc[None, :]
    for k in range(n * n):
        m = cell_id == k
        assessed = int((sev[m] > 0).sum())
        if not assessed:
            continue
        nb = int(bad[m].sum())
        ys, xs = np.nonzero(m)
        lon, lat = sc.rc_to_lonlat(int(ys.mean()), int(xs.mean()))
        name = f"{'ABCDEF'[k // n]}{k % n + 1}"
        cells[name] = {"sector": name, "lon": round(lon, 5), "lat": round(lat, 5), "crop_ha": _ha(assessed),
                       "stressed_ha": _ha(nb), "stressed_pct": round(100 * nb / assessed, 1)}
    visit = sorted(cells.values(), key=lambda x: (-x["stressed_ha"], -x["stressed_pct"]))[:6]
    ids = _s2_ids(scene_id)
    trend = [_severity_counts(i) for i in ids]
    now = _severity_counts(scene_id)
    i = ids.index(scene_id) if scene_id in ids else len(ids) - 1
    prev = trend[i - 1] if i > 0 else None
    stressed_now = now["moderate"] + now["severe"]
    stressed_prev = (prev["moderate"] + prev["severe"]) if prev else None
    return {
        "sector": "crops", "scene_id": scene_id, "date": now["date"], "counts": now,
        "stressed_ha": round(stressed_now, 1), "stressed_prev_ha": stressed_prev,
        "prev_date": prev["date"] if prev else None,
        "direction": None if prev is None else ("rising" if stressed_now > stressed_prev * 1.1 else "falling" if stressed_now < stressed_prev * 0.9 else "steady"),
        "visit_first": visit, "trend": trend, "grid": "6 x 6 sectors of about 2 km; rows A-F north to south, columns 1-6 west to east",
        "method": "Each pixel's red-edge index is compared with the same pixel's own history (robust z over every date); "
                  "clouds, shadows, water, roofs, bare soil and fallow are removed before scoring.",
    }


def _phenology(rows: list[dict]) -> dict:
    clear = [r for r in rows if r.get("quality") == "clear" and r.get("ndvi") is not None]
    if len(clear) < 3:
        return {}
    nd = [r["ndvi"] for r in clear]
    peak_i = int(np.argmax(nd))
    green = next((clear[i]["date"] for i in range(1, len(clear)) if nd[i] >= 0.3 and nd[i - 1] < 0.3), None)
    harvest = next((clear[i]["date"] for i in range(peak_i + 1, len(clear)) if nd[peak_i] - nd[i] >= 0.2), None)
    return {"green_up": green, "peak": clear[peak_i]["date"], "peak_ndvi": round(nd[peak_i], 2), "harvest_or_drop": harvest}


def crops_field(lon: float, lat: float, scene_id: str | None = None) -> dict:
    """For a farmer: how is my field doing, which part is behind, water or chlorophyll."""
    ser = temporal.pixel_series(lon, lat)
    rows = ser["series"]
    if not rows:
        return {"inside": False, "message": "That point is outside the satellite photos we hold (central Nagpur)."}
    sid = scene_id or rows[-1]["scene_id"]
    cur = next((r for r in rows if r["scene_id"] == sid), rows[-1])
    out: dict = {"inside": True, "lon": lon, "lat": lat, "date": cur["date"], "quality": cur.get("quality"),
                 "status": cur.get("severity", "not assessed"), "ndvi": cur.get("ndvi"), "ndre": cur.get("ndre"),
                 "ndmi": cur.get("ndmi"), "z_ndre": cur.get("z_ndre"), "temporal": ser.get("temporal_differencing"),
                 "lead_time": ser.get("lead_time"), "phenology": _phenology(rows)}
    # the field: 7 x 7 pixels (140 m) around the point
    sc = cache.get(sid)
    rc = sc.lonlat_to_rc(lon, lat)
    if rc:
        sev = temporal.severity_map(sid)["severity"]
        r, c = rc
        win = sev[max(0, r - 3): r + 4, max(0, c - 3): c + 4]
        assessed = int((win > 0).sum())
        out["field"] = {"size_ha": _ha(win.size), "assessed_ha": _ha(assessed),
                        "behind_ha": _ha((win >= 3).sum()), "watch_ha": _ha((win == 2).sum()),
                        "share_behind_pct": round(100 * (win >= 3).sum() / assessed, 1) if assessed else None}
    # water or chlorophyll: compare this date with the field's own median over clear dates
    clear = [x for x in rows if x.get("quality") == "clear" and x.get("ndmi") is not None and x.get("ndre") is not None]
    if len(clear) >= 4 and cur.get("ndmi") is not None:
        m_ndmi = float(np.median([x["ndmi"] for x in clear]))
        m_ndre = float(np.median([x["ndre"] for x in clear]))
        d_ndmi, d_ndre = cur["ndmi"] - m_ndmi, cur["ndre"] - m_ndre
        if d_ndmi < -0.05 and d_ndre < -0.03:
            hint = "water"
        elif d_ndre < -0.03:
            hint = "chlorophyll"
        elif d_ndmi < -0.05:
            hint = "water-early"
        else:
            hint = "normal"
        out["likely_cause"] = {"hint": hint, "ndmi_vs_own_median": round(d_ndmi, 3), "ndre_vs_own_median": round(d_ndre, 3),
                               "note": "A pattern, not a diagnosis: falling moisture (NDMI) with falling chlorophyll (NDRE) points to "
                                       "water shortage; falling chlorophyll with normal moisture points to nutrients, pests or disease."}
    out["series"] = [{"date": x["date"], "ndvi": x.get("ndvi"), "ndre": x.get("ndre"), "ndmi": x.get("ndmi"),
                      "quality": x.get("quality"), "severity": x.get("severity")} for x in rows]
    return out


# ---------------------------------------------------------------- water

NDCI_CLASSES = [(-9, 0.0, "low"), (0.0, 0.1, "moderate"), (0.1, 0.2, "high"), (0.2, 9, "bloom-risk")]


@lru_cache(maxsize=2)
def _lake_footprints(stack: tuple) -> list[dict]:
    """Every water body's largest extent over all dates, named where a known lake lies within 700 m."""
    # a lake is water on at least 40% of the dates it was seen clearly; one wet date (a waterlogged field) is not a lake
    wet = seen = None
    for sid in stack:
        a = temporal.scene_arrays(sid)
        cloud = (a["q"] & (temporal.Q_CLOUD | temporal.Q_CIRRUS | temporal.Q_SHADOW | temporal.Q_NODATA)) > 0
        w = (((a["q"] & temporal.Q_WATER) > 0) | ((a["mndwi"] > 0.1) & (a["ndvi"] < 0.2))) & ~cloud
        wet = w.astype(np.int16) if wet is None else wet + w
        seen = (~cloud).astype(np.int16) if seen is None else seen + ~cloud
    union = (wet >= np.maximum(2, 0.4 * seen))
    union = ndimage.binary_opening(union, iterations=1)
    # floating weed covers the water and must stay inside the lake outline: fill the holes it leaves
    union = ndimage.binary_fill_holes(union)
    lab, n = ndimage.label(union)
    sc = cache.get(stack[-1])
    out = []
    for k in range(1, n + 1):
        m = lab == k
        if m.sum() < 50:  # under 2 ha: too small to judge reliably at 20 m
            continue
        r, c = ndimage.center_of_mass(m)
        lon, lat = sc.rc_to_lonlat(int(r), int(c))
        best, dist = None, 1e9
        for L in LAKES:
            d = ((L["lon"] - lon) * 104_000) ** 2 + ((L["lat"] - lat) * 111_000) ** 2
            if d < dist:
                best, dist = L, d
        name = best["name"] if best and dist ** 0.5 <= 700 else f"Water body near {lon:.3f}, {lat:.3f}"
        out.append({"id": k, "name": name, "named": name == (best or {}).get("name"), "lon": round(lon, 5),
                    "lat": round(lat, 5), "mask": m, "max_extent_ha": _ha(m.sum())})
    return sorted(out, key=lambda x: -x["max_extent_ha"])


def _lake_date(lake: dict, sid: str) -> dict:
    a = temporal.scene_arrays(sid)
    m = lake["mask"]
    cloud = ((a["q"] & (temporal.Q_CLOUD | temporal.Q_CIRRUS | temporal.Q_SHADOW)) > 0) & m
    seen = m & ~cloud
    if seen.sum() < 0.6 * m.sum():
        return {"date": _date(sid), "usable": False, "cloud_pct": round(100 * cloud.sum() / m.sum(), 1)}
    # weed only away from the shore: a 20 m pixel on the bank mixes water and land and looks green
    interior = ndimage.binary_erosion(m, iterations=1)
    weed = seen & interior & (a["ndvi"] > 0.3)
    open_w = seen & ~weed & ((a["mndwi"] > 0) | ((a["q"] & temporal.Q_WATER) > 0))
    ndci = a["ndci"][open_w]
    ndti = a["ndti"][open_w] if "ndti" in a else np.array([])
    cls = {name: round(100 * float(((ndci >= lo) & (ndci < hi)).sum()) / max(1, ndci.size), 1) for lo, hi, name in NDCI_CLASSES}
    return {"date": _date(sid), "usable": True, "open_water_ha": _ha(open_w.sum()), "weed_ha": _ha(weed.sum()),
            "weed_pct": round(100 * weed.sum() / seen.sum(), 1), "ndci_median": round(float(np.nanmedian(ndci)), 3) if ndci.size else None,
            "ndti_median": round(float(np.nanmedian(ndti)), 3) if ndti.size else None, "algae_classes_pct": cls}


def _algae_label(v: float | None) -> str:
    if v is None:
        return "unknown"
    for lo, hi, name in NDCI_CLASSES:
        if lo <= v < hi:
            return name
    return "unknown"


def water(scene_id: str) -> dict:
    """For lake managers, pollution boards, farmers and residents: each lake's state now and how it has changed."""
    stack = tuple(_s2_ids(scene_id))
    lakes = _lake_footprints(stack)
    out = []
    for L in lakes:
        hist = [_lake_date(L, sid) for sid in stack]
        usable = [h for h in hist if h["usable"]]
        now = next((h for h in hist if h["date"] == _date(scene_id) and h["usable"]), usable[-1] if usable else None)
        if not now:
            continue
        first = usable[0]
        algae = _algae_label(now["ndci_median"])
        score = {"low": 0, "moderate": 1, "high": 2, "bloom-risk": 3}.get(algae, 0) + now["weed_pct"] / 25
        out.append({
            "name": L["name"], "named": L["named"], "lon": L["lon"], "lat": L["lat"], "max_extent_ha": L["max_extent_ha"],
            "now": now, "algae": algae, "first_date": first["date"],
            "open_water_change_pct": round(100 * (now["open_water_ha"] - first["open_water_ha"]) / first["open_water_ha"], 1) if first["open_water_ha"] else None,
            "weed_change_pts": round(now["weed_pct"] - first["weed_pct"], 1),
            "ndci_change": None if now["ndci_median"] is None or first["ndci_median"] is None else round(now["ndci_median"] - first["ndci_median"], 3),
            "ndti_change": None if now["ndti_median"] is None or first["ndti_median"] is None else round(now["ndti_median"] - first["ndti_median"], 3),
            "history": [{k: h.get(k) for k in ("date", "usable", "open_water_ha", "weed_pct", "ndci_median", "ndti_median")} for h in hist],
            "priority": round(score, 2),
        })
    out.sort(key=lambda x: -x["priority"])
    return {"sector": "water", "scene_id": scene_id, "date": _date(scene_id), "lakes": out,
            "method": "A lake is land that is water on at least 40% of the dates it was seen clearly (one wet date, such as a waterlogged field, is not a lake). On each date: open water = water pixels; "
                      "weed = green vegetation (NDVI > 0.3) inside the outline; algae from NDCI on open water; muddiness from NDTI. "
                      "Dates with over 40% of the lake under cloud are skipped.",
            "limits": "NDCI and NDTI are relative indices, not lab concentrations; species and toxins need a water sample."}


# ---------------------------------------------------------------- methane

def methane() -> dict:
    """For pollution boards and landfill operators: what the methane check can and cannot say today."""
    d = settings.spectra_data_dir
    ev = json.loads((d / "methane_eval.json").read_text()) if (d / "methane_eval.json").exists() else None
    diag = json.loads((d / "mapl_diagnosis.json").read_text()) if (d / "mapl_diagnosis.json").exists() else None
    cons = json.loads((d / "methane_consensus.json").read_text()) if (d / "methane_consensus.json").exists() else None
    emit = [m for m in cache.list() if m.instrument != "Sentinel-2"]
    return {
        "sector": "methane", "evaluation": ev, "mapl": diag, "consensus": cons,
        "nagpur_emit_scenes": [{"scene_id": m.scene_id, "date": (m.acquired or "")[:10], "product": m.product} for m in emit],
        "sites": [
            {"name": "Bhandewadi dumpsite (NMC)", "kind": "landfill", "lon": 79.142, "lat": 21.140,
             "note": "City dumpsite in east Nagpur (location approximate), just outside the Sentinel-2 crop; a sanitary landfill is planned there."},
        ],
        "what_it_can_say": "Whether a methane plume was visible over a site on the days NASA's EMIT passed over, how strong, and whether two independent detectors agree.",
        "what_it_cannot_say": "Continuous emissions or a legal emission rate: EMIT passes are occasional and a single pass is a snapshot.",
    }
