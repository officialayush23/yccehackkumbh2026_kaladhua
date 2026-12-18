"""Methane plume records: the one output that screens, briefs and agents read.

Input: per-scene feature files (services/ch4 `prep`) and the final model bundle (model.json + weights).
Output, per region:
    data/ch4/out/<region>/index.json            scenes with date, bounds, valid share, record counts
    data/ch4/out/<region>/<granule>.records.json  one record per detected patch (schema in docs/PLAN-v2.md)
    data/ch4/out/<region>/<granule>.prob.png     model probability overlay (transparent below 0.5)
    data/ch4/out/<region>/<granule>.mf.png       our matched-filter enhancement overlay
    data/ch4/out/<region>/<granule>.pix.npz      compact arrays for pixel clicks (prob, mf, snr, albedo, valid)

Deterministic: CPU inference, fixed weights, fixed thresholds from model.json. Same inputs -> same bytes.
Inputs are validated before use (InputError says which file and why). Every output file is written to a
temporary name and renamed, so a crash never leaves a half-written file; index.json is written last.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import ch4_model

RECORD_VERSION = "ch4rec-2"
SNR_MIN = 3.0          # strongest pixel in a patch must be >= 3 column-noise units
VALID_MIN = 0.2        # scenes with < 20% usable AOI pixels give insufficient_data
NEAR_PX = 2            # baseline patch within 2 px counts as agreement
NASA_MATCH_KM = 10.0   # NASA plume metadata attached only if its peak lies within 10 km of the record

# Band order written by the prep stage (services/ch4/core.py FEATURES); x[0] = mf, x[8] = cloud, x[9] = water.
FEATURES = ["mf", "mf_snr", "albedo", "log_r", "log_g", "log_b", "log_nir", "log_swir1", "cloud", "water"]
GRANULE_RE = re.compile(r"^\d{8}T\d{6}_\d{7}_\d{3}$")   # e.g. 20260222T055246_2605304_013
REGION_RE = re.compile(r"^[a-z0-9_]+$")                # same rule the API applies to region names
TRANSFORM_TOL = 1e-9                                   # degrees; feature and detector grids must agree exactly


class InputError(ValueError):
    """An input file is missing, unreadable or inconsistent. The message names the file and the problem."""


def check_granule(g: str) -> str:
    if not GRANULE_RE.match(g or ""):
        raise InputError(f"bad granule id {g!r}: expected YYYYMMDDTHHMMSS_ORBIT7_SCENE3, e.g. 20260222T055246_2605304_013")
    try:
        datetime.strptime(g[:15], "%Y%m%dT%H%M%S")
    except ValueError as e:
        raise InputError(f"bad granule id {g!r}: date part is not a valid date/time") from e
    return g


def check_region(region: str) -> str:
    if not REGION_RE.match(region or ""):
        raise InputError(f"bad region name {region!r}: use lower-case letters, digits and '_' only")
    return region


def _num(v, nd: int):
    """Rounded float, or None when not finite (JSON has no NaN/Infinity)."""
    v = float(v)
    return round(v, nd) if math.isfinite(v) else None


def atomic_write(path: Path, data: bytes | str) -> None:
    """Write to a temporary file in the same folder, then rename over the target."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, str):
        data = data.encode("utf-8")
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(10):   # Windows: a reader may hold the old file open for a moment
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 9:
                    raise
                time.sleep(0.1)
    finally:
        if tmp.exists():
            tmp.unlink()


def json_bytes(obj) -> bytes:
    return json.dumps(obj, indent=1, allow_nan=False).encode("utf-8")


def npz_bytes(**arrays) -> bytes:
    import io

    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays)
    return buf.getvalue()


def check_transform(t, where: str):
    """6 finite numbers of a north-up, unrotated grid (a > 0, b = d = 0, e < 0) -> Affine."""
    from affine import Affine

    t = np.asarray(t, dtype=np.float64).ravel()
    if t.size < 6 or not np.all(np.isfinite(t[:6])):
        raise InputError(f"{where}: transform must hold 6 finite numbers, got {t.tolist()}")
    a, b, c, d, e, f = (float(v) for v in t[:6])
    if not (a > 0 and e < 0 and b == 0 and d == 0):
        raise InputError(f"{where}: transform {t[:6].tolist()} is not a north-up unrotated grid (need a>0, b=d=0, e<0)")
    return Affine(a, b, c, d, e, f)


def load_features(npz: Path) -> dict:
    """Read and validate one prep feature file. Returns its arrays plus 'g' (granule id) and 'tr' (Affine)."""
    npz = Path(npz)
    g = npz.stem
    try:
        check_granule(g)
    except InputError as e:
        raise InputError(f"{npz}: file name is not a granule id ({e})") from None
    if not npz.is_file():
        raise InputError(f"{npz}: feature file not found (run the prep and pull steps)")
    try:
        with np.load(npz) as z:
            d = {k: z[k] for k in z.files}
    except Exception as e:
        raise InputError(f"{npz}: cannot read feature file ({type(e).__name__}: {e}); delete it and pull again") from e
    miss = [k for k in ("x", "valid", "transform") if k not in d]
    if miss:
        raise InputError(f"{npz}: feature file lacks {miss} (has {sorted(d)})")
    x = d["x"]
    if x.ndim != 3 or x.shape[0] != len(FEATURES):
        raise InputError(f"{npz}: x must be [{len(FEATURES)}, H, W], got {list(x.shape)}")
    if x.shape[1] == 0 or x.shape[2] == 0:
        raise InputError(f"{npz}: empty scene, grid is {x.shape[1]} x {x.shape[2]} px")
    if "features" in d and [str(s) for s in d["features"]] != FEATURES:
        raise InputError(f"{npz}: feature order {[str(s) for s in d['features']]} differs from expected {FEATURES}")
    hw = tuple(x.shape[1:])
    for k in ("valid", "label"):
        if k in d and tuple(d[k].shape) != hw:
            raise InputError(f"{npz}: {k} is {list(d[k].shape)} but x grid is {list(hw)}")
    d["tr"] = check_transform(d["transform"], f"{npz}")
    valid = d["valid"].astype(bool)
    if valid.any() and not np.isfinite(x[0][valid]).any():
        raise InputError(f"{npz}: matched filter (x[0]) is NaN/inf at every valid pixel")
    d["g"] = g
    return d


def _km(lon1, lat1, lon2, lat2) -> float:
    k = np.cos(np.radians((lat1 + lat2) / 2))
    return float(np.hypot((lon1 - lon2) * 111.32 * k, (lat1 - lat2) * 110.57))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def _commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=Path(__file__).parent, timeout=5).stdout.strip() or None
    except Exception:
        return None


def _date(granule: str) -> str:
    return datetime.strptime(granule[:15], "%Y%m%dT%H%M%S").replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def _png(arr: np.ndarray, valid: np.ndarray, lo: float, hi: float, cmap: str, alpha_below: float | None) -> bytes:
    import io

    from PIL import Image

    t = np.clip((np.nan_to_num(arr, nan=lo) - lo) / (hi - lo), 0, 1)
    if cmap == "prob":   # yellow -> red
        r = np.full_like(t, 255); g = (220 * (1 - t)).astype(np.float32); b = np.zeros_like(t)
    else:                # magma-like ramp for enhancement
        r = 255 * np.clip(1.6 * t, 0, 1); g = 255 * np.clip(1.6 * t - 0.6, 0, 1); b = 255 * np.clip(0.6 + 0.4 * t - 1.2 * (t > 0.5) * (t - 0.5), 0, 1)
    a = np.where(valid, 200, 0).astype(np.float32)
    if alpha_below is not None:
        a = np.where(np.nan_to_num(arr, nan=-1e9) >= alpha_below, a, 0)
    img = np.stack([r, g, b, a], -1).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(img, "RGBA").save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _polygons(mask: np.ndarray, transform) -> dict:
    from rasterio.features import shapes
    from shapely.geometry import mapping, shape
    from shapely.ops import unary_union

    geoms = [shape(g) for g, v in shapes(mask.astype(np.uint8), mask=mask, transform=transform) if v == 1]
    u = unary_union(geoms)
    return mapping(u.simplify(0.0002, preserve_topology=True))


def load_bundle(bundle_dir: Path) -> dict:
    bundle_dir = Path(bundle_dir)
    p = bundle_dir / "model.json"
    if not p.is_file():
        raise InputError(f"{p}: model bundle not found (pass --bundle with model.json + weights)")
    cfg = json.loads(p.read_text())
    miss = [k for k in ("weights", "threshold", "min_px", "baseline_sigma", "baseline_min_px", "feature_version") if k not in cfg]
    if miss:
        raise InputError(f"{p}: lacks {miss}")
    gone = [w for w in cfg["weights"] if not (bundle_dir / w).is_file()]
    if not cfg["weights"] or gone:
        raise InputError(f"{p}: weight files missing: {gone or 'none listed'}")
    return cfg


def write_scene_files(out_dir: Path, g: str, records: list, prob_png: bytes, mf_png: bytes, pix: dict) -> None:
    """Overlays and pixel arrays first, records last; each file lands whole or not at all."""
    out_dir = Path(out_dir)
    atomic_write(out_dir / f"{g}.prob.png", prob_png)
    atomic_write(out_dir / f"{g}.mf.png", mf_png)
    atomic_write(out_dir / f"{g}.pix.npz", npz_bytes(**pix))
    atomic_write(out_dir / f"{g}.records.json", json_bytes(records))


def write_index(region: str, out: Path, model: dict, scenes: list, errors: list) -> dict:
    """index.json is written last, only after every scene's files are complete."""
    if errors and not scenes:
        raise InputError(f"{region}: every scene failed, index.json left unchanged:\n  " +
                         "\n  ".join(f"{e['granule']}: {e['error']}" for e in errors))
    idx = {"region": region, "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
           "model": model, "scenes": scenes}
    if errors:
        idx["errors"] = errors   # scenes skipped because their inputs failed validation
    atomic_write(Path(out) / "index.json", json_bytes(idx))
    return idx


def build_scene(npz: Path, bundle_dir: Path, out_dir: Path, nasa_meta: dict | None = None) -> dict:
    from scipy import ndimage

    cfg = load_bundle(bundle_dir)
    weights = [bundle_dir / w for w in cfg["weights"]]
    core = ch4_model.load(str(weights[0]))[1]
    z = load_features(npz)
    g = z["g"]
    x_raw = z["x"].astype(np.float32)
    valid = z["valid"].astype(bool)
    tr = z["tr"]
    xn = core.norm(z["x"])
    prob = np.mean([core.predict(ch4_model.load(str(w))[0], xn) for w in weights], axis=0).astype(np.float32)
    mf, snr, albedo = x_raw[0], x_raw[1], x_raw[2]
    cloud, water = x_raw[8] > 0.5, x_raw[9] > 0.5
    s = {"raw_mf": mf, "valid": valid, "cloud": cloud, "water": water}
    base = core.mf_mask(s, cfg["baseline_sigma"])
    base_lab, _ = core.components(base, cfg["baseline_min_px"])
    base_near = ndimage.binary_dilation(base_lab > 0, iterations=NEAR_PX)
    det = (prob > cfg["threshold"]) & valid & ~cloud
    lab, n = core.components(det, cfg["min_px"])
    label = z["label"].astype(bool) if "label" in z else None
    valid_share = float(valid.mean())
    h, w = valid.shape
    bounds = [tr.c, tr.f + tr.e * h, tr.c + tr.a * w, tr.f]  # west, south, east, north
    px_km2 = abs(tr.a * tr.e) * (111.32 ** 2) * np.cos(np.radians((bounds[1] + bounds[3]) / 2))
    prov = {"granule": f"EMIT_L1B_RAD_001_{g}", "mask_granule": f"EMIT_L2A_MASK_001_{g}",
            "feature_version": cfg["feature_version"], "record_version": RECORD_VERSION,
            "model": {"weights": {w.name: _sha(w) for w in weights}, "threshold": cfg["threshold"], "min_px": cfg["min_px"]},
            "code_commit": _commit()}
    records = []
    for i in (np.unique(lab[lab > 0]) if n else []):
        m = lab == i
        rr, cc = np.where(m)
        lon, lat = tr * (cc.mean() + 0.5, rr.mean() + 0.5)
        pk = int(np.nanargmax(np.where(m, mf, -np.inf)))
        pr, pc = np.unravel_index(pk, mf.shape)
        plon, plat = tr * (pc + 0.5, pr + 0.5)
        max_snr = float(np.nanmax(np.where(m, snr, -np.inf)))
        checks = [
            {"name": "clear_scene", "passed": valid_share >= VALID_MIN, "value": round(valid_share, 3), "rule": f">= {VALID_MIN}"},
            {"name": "not_cloud", "passed": not bool((cloud & m).any()), "rule": "no EMIT cloud/cirrus flag in patch"},
            {"name": "not_water", "passed": float((water & m).mean()) < 0.5, "value": round(float((water & m).mean()), 3), "rule": "< 50% water"},
            {"name": "signal_strength", "passed": bool(max_snr >= SNR_MIN), "value": _num(max_snr, 2), "rule": f"max matched filter / column noise >= {SNR_MIN}"},
            {"name": "size", "passed": int(m.sum()) >= cfg["min_px"], "value": int(m.sum()), "rule": f">= {cfg['min_px']} px"},
            {"name": "two_detectors_agree", "passed": bool((base_near & m).any()),
             "rule": f"matched filter alone (>{cfg['baseline_sigma']} sigma) also flags this place"},
        ]
        ok = all(c["passed"] for c in checks)
        rec = {
            "id": f"ch4-{g}-{int(i):03d}", "mission": "methane", "status": "confirmed" if ok else "candidate",
            "date_utc": _date(g), "geometry": _polygons(m, tr),
            "centroid": [round(float(lon), 5), round(float(lat), 5)], "peak": [round(float(plon), 5), round(float(plat), 5)],
            "score": _num(prob[m].mean(), 4), "severity": None,
            "measurements": {"area_px": int(m.sum()), "area_km2": round(float(m.sum() * px_km2), 3),
                             "max_ppm_m": _num(np.nanmax(np.where(m, mf, -np.inf)), 1),
                             "mean_ppm_m": _num(np.nanmean(mf[m]) if np.isfinite(mf[m]).any() else np.nan, 1),
                             "max_snr": _num(max_snr, 2), "max_prob": _num(prob[m].max(), 4)},
            "checks": checks,
            "reasons": [c["name"] for c in checks if not c["passed"]],
            "reference": None,
            "provenance": prov,
        }
        mx = rec["measurements"]["max_ppm_m"] or 0.0
        rec["severity"] = "high" if mx >= 1500 else "moderate" if mx >= 800 else "low"
        if label is not None:
            rec["reference"] = {"source": "NASA EMIT L2B CH4PLM v002", "overlaps_nasa_plume": bool((label & m).any())}
            if nasa_meta and rec["reference"]["overlaps_nasa_plume"]:
                near = [q for q in nasa_meta.get("plumes", []) if q.get("lat") is not None and q.get("lon") is not None
                        and _km(q["lon"], q["lat"], float(lon), float(lat)) <= NASA_MATCH_KM]
                if near:
                    rec["reference"]["nasa"] = {"plumes": sorted(near, key=lambda q: _km(q["lon"], q["lat"], float(lon), float(lat)))}
        records.append(rec)
    scene_status = "ok" if valid_share >= VALID_MIN else "insufficient_data"
    write_scene_files(out_dir, g, records,
                      _png(prob, valid, 0.5, 1.0, "prob", 0.5), _png(mf, valid & ~cloud, 0.0, 2000.0, "mf", 300.0),
                      dict(prob=prob.astype(np.float16), mf=mf.astype(np.float32),
                           snr=snr.astype(np.float16), albedo=albedo.astype(np.float16), valid=valid,
                           cloud=cloud, water=water, label=label if label is not None else np.zeros_like(valid),
                           transform=np.array(list(tr)[:6])))
    return {"granule": g, "date_utc": _date(g), "bounds": [round(b, 5) for b in bounds], "shape": [h, w],
            "valid_share": round(valid_share, 3), "status": scene_status,
            "records": len(records), "confirmed": sum(r["status"] == "confirmed" for r in records),
            "nasa_plume_px": int(label.sum()) if label is not None else None}


def build_region(region: str, feat_dir: Path, bundle_dir: Path, out_root: Path, nasa_meta_by_day: dict | None = None) -> dict:
    check_region(region)
    feat_dir, bundle_dir = Path(feat_dir), Path(bundle_dir)
    if not feat_dir.is_dir():
        raise InputError(f"{feat_dir}: feature folder not found")
    cfg = load_bundle(bundle_dir)
    out = Path(out_root) / region
    scenes, errors = [], []
    for npz in sorted(feat_dir.glob("*.npz")):
        meta = (nasa_meta_by_day or {}).get(npz.stem[:8])
        try:
            scenes.append(build_scene(npz, bundle_dir, out, meta))
        except InputError as e:
            print(f"  skip {npz.name}: {e}")
            errors.append({"granule": npz.stem, "error": str(e)})
    return write_index(region, out, cfg, scenes, errors)
