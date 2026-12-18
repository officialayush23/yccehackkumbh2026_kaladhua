"""What a map layer says, in hectares and places: for the legend and the stats card beside the map.

Every layer gets: its colour classes with a plain meaning, the hectares in each class on this date,
the 2 km sectors where it is highest and lowest, and the same numbers on every other date of the area
(so a clear day can point to the cloudy day). Computed from the same arrays that draw the map.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from .science import temporal
from .store import cache

HA = 0.04  # one 20 m Sentinel-2 pixel
N = 6      # 6 x 6 sectors, rows A-F north to south

# colour classes per layer: (low, high, colour, label, meaning). The tile colour maps use the same breaks.
LEGENDS = {
    "ndre": {"title": "Chlorophyll (red-edge, NDRE)", "unit": "index", "mask": "vegetation",
             "classes": [(-1, 0.10, "#C62828", "very low", "little or no green leaf: harvested, bare or badly stressed"),
                         (0.10, 0.20, "#F57C00", "low", "thin or pale crop; check against the field's own history"),
                         (0.20, 0.30, "#FDD835", "medium", "a normal growing crop"),
                         (0.30, 1, "#2E7D32", "high", "dense green canopy, plenty of chlorophyll")]},
    "ndmi": {"title": "Leaf and soil moisture (NDMI)", "unit": "index", "mask": "land",
             "classes": [(-1, -0.10, "#8D6E63", "dry", "dry soil or a thirsty crop"),
                         (-0.10, 0.10, "#FDD835", "moderate", "some water in leaves or soil"),
                         (0.10, 0.30, "#66BB6A", "moist", "well-watered crop"),
                         (0.30, 1, "#1565C0", "wet", "very moist: irrigated, flooded or dense canopy")]},
    "ndvi": {"title": "Greenness (NDVI)", "unit": "index", "mask": "land",
             "classes": [(-1, 0.20, "#BDBDBD", "none", "bare soil, roofs, roads or water"),
                         (0.20, 0.40, "#FDD835", "sparse", "young or thin vegetation"),
                         (0.40, 0.60, "#9CCC65", "moderate", "growing crop or grass"),
                         (0.60, 1, "#2E7D32", "dense", "dense crop or trees")]},
    "severity": {"title": "Crop stress (vs each field's own history)", "unit": "class", "mask": "crop",
                 "classes": [(1, 1, "#2E7D32", "healthy", "normal for this field"), (2, 2, "#FDD835", "watch", "slightly below usual"),
                             (3, 3, "#F57C00", "moderate", "clearly below usual: visit this week"), (4, 4, "#C62828", "severe", "far below usual: visit first")]},
    "quality": {"title": "Clouds and data quality (ESA scene classification)", "unit": "class", "mask": "all",
                "classes": [(1, 1, "#00C8FF", "cloud", "thick cloud: the ground is hidden"), (2, 2, "#A0EBFF", "thin cloud", "cirrus haze: values unreliable"),
                            (32, 32, "#823CC8", "cloud shadow", "darkened by a cloud: looks like stress, never scored"),
                            (4, 4, "#003C96", "water", "open water")]},
    "algae": {"title": "Algae in lakes (NDCI)", "unit": "index", "mask": "lake",
              "classes": [(-9, 0.0, "#2E7D32", "low", "little algae"), (0.0, 0.1, "#FDD835", "moderate", "some algae: normal for urban lakes"),
                          (0.1, 0.2, "#F57C00", "high", "a lot of algae: watch"), (0.2, 9, "#C62828", "bloom risk", "possible bloom: take a water sample")]},
    "mud": {"title": "Muddiness in lakes (NDTI)", "unit": "index", "mask": "lake",
            "classes": [(-9, 0.0, "#0277BD", "clear", "clear water"), (0.0, 0.1, "#D7B478", "slightly muddy", "some silt or sediment"),
                        (0.1, 9, "#795548", "muddy", "a lot of silt: runoff, dredging or sewage inflow")]},
    "weed": {"title": "Floating weed on lakes", "unit": "class", "mask": "lake",
             "classes": [(1, 1, "#76FF03", "weed", "floating plants such as water hyacinth"), (0, 0, "#0277BD", "open water", "no weed")]},
    "mndwi": {"title": "Water extent (MNDWI)", "unit": "index", "mask": "all",
              "classes": [(-1, 0.0, "#BDBDBD", "land", "not water"), (0.0, 1, "#0277BD", "water", "open water")]},
}


def _cells(shape):
    rr = np.minimum(N - 1, (np.arange(shape[0]) / shape[0] * N).astype(int))
    cc = np.minimum(N - 1, (np.arange(shape[1]) / shape[1] * N).astype(int))
    return rr[:, None] * N + cc[None, :]


def _values(scene_id: str, layer: str):
    """(values, mask of pixels the layer is about) for one date."""
    a = temporal.scene_arrays(scene_id)
    q, clear = a["q"], a["clear"]
    if layer == "severity":
        v = temporal.severity_map(scene_id)["severity"].astype(np.float32)
        return v, v > 0
    if layer == "quality":
        v = np.zeros(q.shape, np.float32)
        for bit in (4, 32, 2, 1):
            v[(q & bit) > 0] = bit
        return v, np.ones(q.shape, bool)
    if layer in ("algae", "mud", "weed"):
        from . import answers

        lakes = answers._lake_footprints(tuple(answers._s2_ids(scene_id)))
        inside = np.zeros(q.shape, bool)
        for L in lakes:
            inside |= L["mask"]
        ok = inside & ((q & (temporal.Q_CLOUD | temporal.Q_CIRRUS | temporal.Q_SHADOW)) == 0)
        if layer == "weed":
            return (a["ndvi"] > 0.3).astype(np.float32), ok
        src = a["ndci"] if layer == "algae" else a["ndti"]
        return src, ok & (a["ndvi"] <= 0.3)
    v = a[layer]
    m = LEGENDS[layer]["mask"]
    keep = clear & np.isfinite(v)
    if m == "vegetation":
        keep &= a["ndvi"] >= temporal.CANOPY_NDVI
    return v, keep


def _classes(layer, v, keep):
    out = []
    for lo, hi, col, lab, mean in LEGENDS[layer]["classes"]:
        sel = keep & ((v == lo) if lo == hi else (v >= lo) & (v < hi))
        out.append({"label": lab, "color": col, "meaning": mean, "ha": round(float(sel.sum()) * HA, 1)})
    return out


@lru_cache(maxsize=64)
def stats(scene_id: str, layer: str) -> dict:
    if layer not in LEGENDS:
        return {"layer": layer, "legend": None}
    sc = cache.get(scene_id)
    v, keep = _values(scene_id, layer)
    total = float(keep.sum())
    out = {"layer": layer, "scene_id": scene_id, "date": sc.meta.acquired[:10], "title": LEGENDS[layer]["title"],
           "assessed_ha": round(total * HA, 1), "classes": _classes(layer, v, keep)}
    if LEGENDS[layer]["unit"] == "index" and total:
        vals = v[keep]
        out["median"] = round(float(np.median(vals)), 3)
        cid = _cells(v.shape)
        cells = []
        for k in range(N * N):
            m = keep & (cid == k)
            if m.sum() < 25:  # under 1 ha of usable pixels: too little to rank
                continue
            ys, xs = np.nonzero(m)
            lon, lat = sc.rc_to_lonlat(int(ys.mean()), int(xs.mean()))
            cells.append({"sector": f"{'ABCDEF'[k // N]}{k % N + 1}", "lon": round(lon, 5), "lat": round(lat, 5),
                          "median": round(float(np.median(v[m])), 3), "ha": round(float(m.sum()) * HA, 1)})
        cells.sort(key=lambda c: c["median"])
        out["lowest"], out["highest"] = cells[:3], cells[::-1][:3]
    if layer == "quality":
        q = temporal.scene_arrays(scene_id)["q"]
        n = q.size
        out["cloud_pct"] = round(100 * float(((q & (temporal.Q_CLOUD | temporal.Q_CIRRUS)) > 0).sum()) / n, 1)
        out["shadow_pct"] = round(100 * float(((q & temporal.Q_SHADOW) > 0).sum()) / n, 1)
        per = []
        for sid in temporal.stack_key(scene_id):
            qq = temporal.scene_arrays(sid)["q"]
            per.append({"scene_id": sid, "date": cache.get(sid).meta.acquired[:10],
                        "cloud_pct": round(100 * float(((qq & (temporal.Q_CLOUD | temporal.Q_CIRRUS)) > 0).sum()) / qq.size, 1),
                        "shadow_pct": round(100 * float(((qq & temporal.Q_SHADOW) > 0).sum()) / qq.size, 1)})
        out["per_date"] = per
        out["cloudiest"] = sorted(per, key=lambda x: -(x["cloud_pct"] + x["shadow_pct"]))[:3]
    return out
