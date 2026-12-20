"""Deterministic tools the agent may call. All numbers come from here.

Tools work on scenes already in the pixel store, and read them in row blocks so
memory stays bounded. Remote discovery only lists granules; downloads need human
approval (see graph.approval_gate).
"""
from __future__ import annotations

import numpy as np

from ..science import confounders as cf
from ..science.spectral import band, nd
from ..store import cache

BLOCK = 128


def jsonable(o):
    """Plain Python types only, so checkpoints and SSE can serialise results."""
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, np.generic):
        o = o.item()
    if isinstance(o, float) and not np.isfinite(o):
        return None
    return o


def _overlaps(a, b):
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def discover_scenes(bbox, date_start, date_end, remote: bool = False) -> dict:
    local = [
        m.__dict__ | {"source": "local"}
        for m in cache.list()
        if m.bbox and _overlaps(m.bbox, bbox) and (not m.acquired or date_start <= m.acquired[:10] <= date_end)
    ]
    remote_hits = []
    if remote:
        try:
            from ..ingest.emit import login, search

            login()
            for sn in ("EMITL2ARFL", "EMITL1BRAD", "EMITL2BCH4PLM"):
                for g in search(sn, tuple(bbox), date_start, date_end, limit=10):
                    remote_hits.append({"short_name": sn, "granule": g["umm"]["GranuleUR"], "size_mb": g.size()})
        except Exception as e:  # discovery failure is reported, not hidden
            remote_hits.append({"error": str(e)})
    keep = ("scene_id", "product", "granule_id", "acquired", "bbox", "layers", "units")
    return {"local": [{k: s[k] for k in keep} for s in local], "remote": remote_hits}


def download_area(bbox, date_start, date_end, name: str = "Investigation area", passes: int = 6, wait_s: int = 1800) -> dict:
    """Download Sentinel-2 passes for an area that has none on disk, register it as a watched area, and wait.

    The area is clamped to the size the area tool allows (about 1 to 27 km a side), around the plan's centre.
    """
    import time as _t

    from ..api import areas as areas_api
    from ..api import data as ingest_api

    x0, y0, x1, y1 = bbox
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hx = min(max((x1 - x0) / 2, 0.005), areas_api.MAX_SIDE_DEG / 2)
    hy = min(max((y1 - y0) / 2, 0.005), areas_api.MAX_SIDE_DEG / 2)
    b = [round(cx - hx, 4), round(cy - hy, 4), round(cx + hx, 4), round(cy + hy, 4)]
    req = ingest_api.IngestIn(source="sentinel2", bbox=b, start=str(date_start)[:10], end=str(date_end)[:10], n=passes, max_cloud=30)
    job = ingest_api.start(req)
    with areas_api._lock:
        reg = [r for r in areas_api._registry() if r["id"] != areas_api._key(b)]
        reg.append({"id": areas_api._key(b), "name": name[:80], "bbox": b, "job": job["id"], "created": _t.time()})
        areas_api._save_registry(reg)
    t0 = _t.time()
    while _t.time() - t0 < wait_s:
        st = ingest_api._jobs.get(job["id"], {})
        if st.get("status") in ("completed", "failed"):
            break
        _t.sleep(5)
    st = ingest_api._jobs.get(job["id"], {})
    return {"bbox": b, "job": job["id"], "status": "done" if st.get("status") == "completed" else (st.get("status") or "timeout"),
            "message": st.get("message"), "passes": len(st.get("scenes") or []), "minutes": round((_t.time() - t0) / 60, 1)}


def _iter_blocks(scene_id: str, stride: int = 2):
    sc = cache.get(scene_id)
    rows = sc.cube.shape[0]
    for r0 in range(0, rows, BLOCK):
        blk = np.asarray(sc.cube[r0 : r0 + BLOCK : stride, ::stride, :], dtype=np.float32)
        yield r0, blk, sc


def check_scene_quality(scene_id: str) -> dict:
    sc = cache.get(scene_id)
    total = valid = cloud = 0
    for _, blk, _ in _iter_blocks(scene_id, stride=4):
        finite = np.isfinite(blk).any(-1)
        total += finite.size
        valid += int(finite.sum())
    if sc.mask is not None:
        m = np.asarray(sc.mask[::4, ::4])
        cloud = int(((m & (cf.Q_CLOUD | cf.Q_DILATED | cf.Q_CIRRUS)) > 0).sum())
    return {
        "scene_id": scene_id,
        "valid_fraction": round(valid / max(total, 1), 3),
        "cloud_fraction": round(cloud / max(valid, 1), 3) if sc.mask is not None else None,
        "usable": valid / max(total, 1) > 0.2,
    }


def _spread_samples(sc, rc: list, vals: list, lowest: bool, n: int = 50, cell_px: int = 50) -> list:
    """The n most extreme pixels, at most one per cell (cell_px x cell_px pixels, 1 km at 20 m), so hotspots come
    from the whole area instead of the first rows read."""
    if not rc:
        return []
    order = np.argsort(vals)
    if not lowest:
        order = order[::-1]
    seen, out = set(), []
    for i in order:
        r, c = rc[i]
        key = (r // cell_px, c // cell_px)
        if key in seen:
            continue
        seen.add(key)
        out.append(sc.rc_to_lonlat(int(r), int(c)) + (round(vals[i], 4),))
        if len(out) >= n:
            break
    return out


def run_agriculture(scene_id: str, ndre_stress: float = 0.25) -> dict:
    """Single-date screen: vegetated pixels with low red-edge chlorophyll response.
    Multi-date baselines (robust z) run in compare_dates when >1 scene exists."""
    wl = cache.get(scene_id).meta.wavelengths
    veg = flagged = 0
    pts, vals, ndre_all = [], [], []
    for r0, blk, sc in _iter_blocks(scene_id):
        ndvi = nd(band(blk, wl, 860), band(blk, wl, 665))
        ndre = nd(band(blk, wl, 790), band(blk, wl, 720))
        v = ndvi > 0.3
        f = v & (ndre < ndre_stress)
        veg += int(v.sum())
        flagged += int(f.sum())
        ndre_all.append(ndre[v])
        rr, cc = np.where(f)
        pts += [(r0 + r * 2, c * 2) for r, c in zip(rr, cc)]
        vals += [float(x) for x in ndre[rr, cc]]
    sc = cache.get(scene_id)
    hot = _spread_samples(sc, pts, vals, lowest=True)
    na = np.concatenate(ndre_all) if ndre_all else np.array([])
    na = na[np.isfinite(na)]
    return {"engine": "agriculture", "scene_id": scene_id, "vegetated_px": veg, "flagged_px": flagged,
            "flagged_fraction": round(flagged / max(veg, 1), 4), "ndre_threshold": ndre_stress,
            "ndre_median_vegetated": round(float(np.median(na)), 4) if na.size else None,
            "samples": hot, "sampling": "every 2nd pixel; samples are the 50 lowest-NDRE flagged pixels, at most one per 1 km cell"}


def run_water(scene_id: str) -> dict:
    wl = cache.get(scene_id).meta.wavelengths
    n = 0
    vals = []
    hot = []
    for r0, blk, sc in _iter_blocks(scene_id):
        mndwi = nd(band(blk, wl, 560), band(blk, wl, 1610))
        w = mndwi > 0
        ndci = nd(band(blk, wl, 705), band(blk, wl, 665))
        n += int(w.sum())
        vals.append(ndci[w])
        rr, cc = np.where(w & (ndci > 0.2))
        hot += [(r0 + r * 2, c * 2, float(ndci[r, c])) for r, c in zip(rr, cc)]
    v = np.concatenate(vals) if vals else np.array([])
    v = v[np.isfinite(v)]
    samples = _spread_samples(cache.get(scene_id), [(a, b) for a, b, _ in hot], [x for _, _, x in hot], lowest=False)
    return {"engine": "water", "scene_id": scene_id, "water_px": n,
            "ndci_p50": float(np.median(v)) if v.size else None, "ndci_p95": float(np.percentile(v, 95)) if v.size else None,
            "bloom_risk_px": int((v > 0.2).sum()), "samples": samples, "calibration": "uncalibrated-relative"}


def run_methane(scene_id: str) -> dict:
    """Uses a precomputed enhancement layer (ch4.npy) from science.methane.run_swath."""
    from ..config import settings
    from ..science.methane import segment_plumes

    p = settings.scenes_dir / scene_id / "ch4.npy"
    if not p.exists():
        return {"engine": "methane", "scene_id": scene_id, "status": "no_enhancement_layer",
                "hint": "run scripts/run_methane.py on the L1B granule"}
    enh = np.load(p, mmap_mode="r")
    root = settings.scenes_dir / scene_id
    unc = np.load(root / "ch4_unc.npy") if (root / "ch4_unc.npy").exists() else None
    sens = np.load(root / "ch4_sens.npy") if (root / "ch4_sens.npy").exists() else None
    _, plumes, stats = segment_plumes(np.asarray(enh), unc=unc, sens=sens)
    stats["uncertainty_aware"] = unc is not None
    sc = cache.get(scene_id)
    for pl in plumes:
        pl["centroid_lonlat"] = sc.rc_to_lonlat(int(pl["centroid_rc"][0]), int(pl["centroid_rc"][1]))
    return {"engine": "methane", "scene_id": scene_id, "plumes": plumes, "threshold": stats, "units": "ppm·m"}


def methane_records(bbox, date_start: str | None = None, date_end: str | None = None, limit: int = 25) -> dict:
    """Methane plume records (frozen MAPL-EMIT v4 + spectral vetting) inside `bbox`, read unchanged from
    the files written by scripts.ch4_build. No model runs here. Confirmed records first."""
    import json

    from ..config import settings

    root = settings.spectra_data_dir / "ch4" / "out"
    lo0, la0, lo1, la1 = bbox
    regions, recs, passes, skipped, outside = [], [], 0, 0, []
    for idx_p in sorted(root.glob("*/index.json")) if root.exists() else []:
        try:
            idx = json.loads(idx_p.read_text())
        except (OSError, ValueError):
            continue
        hit = False
        for s in idx.get("scenes", []):
            b = s.get("bounds")
            d = (s.get("date_utc") or "")[:10]
            if not b or not _overlaps(b, bbox):
                continue
            if (date_start and d < date_start[:10]) or (date_end and d > date_end[:10]):
                outside.append({"region": idx.get("region"), "date": d, "records": s.get("records"), "confirmed": s.get("confirmed")})
                continue
            hit = True
            if s.get("status") != "ok":
                skipped += 1
                continue
            passes += 1
            p = idx_p.parent / f"{s['granule']}.records.json"
            for r in (json.loads(p.read_text()) if p.exists() else []):
                lon, lat = r.get("centroid", [None, None])
                if lon is None or not (lo0 <= lon <= lo1 and la0 <= lat <= la1):
                    continue
                recs.append({
                    "id": r["id"], "status": r["status"], "date": (r.get("date_utc") or "")[:10], "centroid": r["centroid"],
                    "max_ppm_m": r["measurements"].get("max_ppm_m"), "area_km2": r["measurements"].get("area_km2"),
                    "checks_passed": [c["name"] for c in r.get("checks", []) if c.get("passed")],
                    "checks_failed": [c["name"] for c in r.get("checks", []) if not c.get("passed")],
                    "overlaps_nasa_plume": (r.get("reference") or {}).get("overlaps_nasa_plume"),
                    "nasa_estimate": [{"plume_id": q.get("plume_id"), "emission_kg_h": q.get("emission_kg_h"),
                                       "uncertainty_kg_h": q.get("emission_uncertainty_kg_h"), "wind_m_s": q.get("wind_m_s")}
                                      for q in (((r.get("reference") or {}).get("nasa") or {}).get("plumes") or [])] or None,
                    "granule": r["provenance"]["granule"],
                })
        if hit:
            regions.append({"region": idx.get("region"), "model": (idx.get("model") or {}).get("primary")})
    recs.sort(key=lambda r: (r["status"] != "confirmed", -(r["max_ppm_m"] or 0)))
    out = {"engine": "methane", "method": "MAPL-EMIT v4 (frozen) + SPECTRA spectral vetting", "units": "ppm·m",
           "regions": regions, "passes_scored": passes, "passes_cloudy_or_no_data": skipped,
           "confirmed": sum(r["status"] == "confirmed" for r in recs), "candidates": sum(r["status"] == "candidate" for r in recs),
           "records": recs[:limit], "records_total": len(recs),
           "rule": "confirmed = clear scene, not cloud, not water, and the plume's own spectrum shows methane; everything else is a candidate for review",
           "nasa_estimate_note": "nasa_estimate is NASA's own emission rate for an overlapping NASA plume (EMIT L2B CH4PLM v002), not SPECTRA's; NASA writes NA for some plumes"}
    out["passes_outside_dates"] = outside
    if not regions and outside:
        out["status"] = "no_emit_pass_in_dates"
        out["hint"] = ("NASA EMIT passed over this area on " + ", ".join(sorted({o["date"] for o in outside}))
                       + ", outside the dates asked; widen the dates to include it")
    elif not regions:
        out["status"] = "no_methane_results_for_area"
        out["hint"] = "run python -m scripts.ch4_pipeline --region <name> --bbox ... for this area"
    return out


def check_confounders(scene_id: str, mission: str, n: int = 3000, seed: int = 0) -> dict:
    """Naive single-band flag vs SPECTRA on a random pixel sample, per class."""
    sc = cache.get(scene_id)
    wl = sc.meta.wavelengths
    rng = np.random.default_rng(seed)
    rows, cols, _ = sc.cube.shape
    rr, cc = rng.integers(0, rows, n), rng.integers(0, cols, n)
    stats: dict[str, dict] = {}
    for r, c in zip(rr, cc):
        s = sc.spectrum(int(r), int(c))
        q = int(sc.mask[r, c]) if sc.mask is not None else None
        k = cf.classify(s, wl, q)["class"]
        if k == "nodata":
            continue
        d = stats.setdefault(k, {"n": 0, "naive_flagged": 0, "spectra_flagged": 0})
        d["n"] += 1
        naive = cf.naive_threshold_flag(s, wl, mission)
        d["naive_flagged"] += int(naive)
        d["spectra_flagged"] += int(naive and not cf.is_confounder(k, mission))
    conf = [k for k in stats if cf.is_confounder(k, mission)]
    nf = sum(stats[k]["naive_flagged"] for k in conf)
    sf = sum(stats[k]["spectra_flagged"] for k in conf)
    return {"mission": mission, "scene_id": scene_id, "per_class": stats,
            "confounder_false_positives": {"naive": nf, "spectra": sf,
                                           "reduction": round(1 - sf / nf, 3) if nf else None}}


def compare_dates(scene_ids: list[str]) -> dict:
    if len(scene_ids) < 2:
        return {"status": "single_date", "note": "need >=2 scenes of the same area"}
    metas = sorted((cache.get(s).meta for s in scene_ids), key=lambda m: m.acquired)
    out = []
    for m in metas:
        wl = m.wavelengths
        vals = []
        for _, blk, _ in _iter_blocks(m.scene_id, stride=4):
            vals.append(nd(band(blk, wl, 790), band(blk, wl, 720)).ravel())
        v = np.concatenate(vals)
        v = v[np.isfinite(v)]
        out.append({"scene_id": m.scene_id, "acquired": m.acquired, "ndre_median": float(np.median(v)) if v.size else None})
    return {"series": out, "delta_ndre": (out[-1]["ndre_median"] or 0) - (out[0]["ndre_median"] or 0)}


REGISTRY = {
    "discover_scenes": discover_scenes,
    "check_scene_quality": check_scene_quality,
    "run_agriculture": run_agriculture,
    "run_water": run_water,
    "run_methane": run_methane,
    "methane_records": methane_records,
    "check_confounders": check_confounders,
    "compare_dates": compare_dates,
}
