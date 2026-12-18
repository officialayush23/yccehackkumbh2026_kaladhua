"""Methane records from the frozen pretrained detectors (primary: MAPL-EMIT v4 + our spectral vetting).

Same output layout and record schema as ch4_records (index.json, <granule>.records.json, overlays, pix.npz),
so the API and dashboard need no change. Rules below are fixed before evaluation:

  primary detection   = a MAPL-EMIT v4 plume mask (frozen model, its own clustering)
  spectral_fit check  = CH4 fit t >= 2 and fitted enhancement > 0 (our vetting layer), on the plume core
                        (vet.mapl_core) when the detect step wrote one, else on the whole plume (vet.mapl)
  second opinions     = Mag1c-SAS + LinkNet p > 0.3 overlaps (within 2 px); our matched filter overlaps
  confirmed           = clear scene, not cloud, not water, and spectral_fit passes. LinkNet and matched-filter
                        agreement are shown as supporting checks only. Vetting is a check, not a filter: every
                        MAPL plume becomes a record ("candidate" when the spectrum does not confirm it).

Inputs are validated first: the detector file must sit on exactly the feature file's grid (same shape and
transform), otherwise InputError. Outputs are written atomically; no timestamps inside records.
"""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path

import numpy as np
from scipy import ndimage

from .ch4_records import (TRANSFORM_TOL, InputError, _date, _km, _num, _png, _polygons, check_region,
                          check_transform, load_features, write_index, write_scene_files)

RECORD_VERSION = "ch4rec-pre-2"
VET_T = 2.0  # chosen on Mumbai plume passes (core fit: t>=2 found 6/10 sources vs 4/10 at t>=3); Delhi unchanged
VALID_MIN = 0.2
LINKNET_P = "0.3"
NEAR_PX = 2
NASA_MATCH_KM = 10.0
PRE_KEYS = ("mapl_ppm", "mapl_labels", "linknet_prob", "transform")


def _commit():
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                              cwd=Path(__file__).parent, timeout=5).stdout.strip() or None
    except Exception:
        return None


def _mf_mask(mf, valid, cloud, water, sigma):
    v = valid & ~cloud & np.isfinite(mf)
    if v.sum() < 100:
        return np.zeros_like(valid)
    med = np.median(mf[v]); mad = np.median(np.abs(mf[v] - med)) * 1.4826
    return v & ~water & (np.nan_to_num(mf, nan=-1e9) > med + sigma * mad)


def load_detector(pre_dir: Path, g: str, shape: tuple, feat_transform) -> tuple[dict, dict]:
    """Read and validate <g>.npz + <g>.json from the detect step against the feature grid."""
    pre_dir = Path(pre_dir)
    pn, pj = pre_dir / f"{g}.npz", pre_dir / f"{g}.json"
    for f in (pn, pj):
        if not f.is_file():
            raise InputError(f"{f}: detector output not found (run the detect step for {g})")
    try:
        with np.load(pn) as z:
            p = {k: z[k] for k in z.files}
    except Exception as e:
        raise InputError(f"{pn}: cannot read detector file ({type(e).__name__}: {e}); re-run detect") from e
    try:
        info = json.loads(pj.read_text())
    except Exception as e:
        raise InputError(f"{pj}: cannot read detector summary ({type(e).__name__}: {e}); re-run detect") from e
    miss = [k for k in PRE_KEYS if k not in p]
    if miss:
        raise InputError(f"{pn}: detector file lacks {miss} (has {sorted(p)})")
    for k in ("mapl_ppm", "mapl_labels", "linknet_prob"):
        if tuple(p[k].shape) != tuple(shape):
            raise InputError(f"{pn}: grid mismatch, {k} is {list(p[k].shape)} but the feature grid is {list(shape)}")
    tr = check_transform(p["transform"], str(pn))
    diff = max(abs(u - v) for u, v in zip(list(tr)[:6], list(feat_transform)[:6]))
    if diff > TRANSFORM_TOL:
        raise InputError(f"{pn}: transform {list(tr)[:6]} differs from the feature transform "
                         f"{list(feat_transform)[:6]} (max diff {diff:.3g}); re-run detect on the current features")
    if not np.issubdtype(p["mapl_labels"].dtype, np.integer) or (p["mapl_labels"] < 0).any():
        raise InputError(f"{pn}: mapl_labels must be non-negative integers, got {p['mapl_labels'].dtype}")
    if info.get("granule") not in (None, g):
        raise InputError(f"{pj}: summary is for granule {info.get('granule')!r}, expected {g!r}")
    vet = (info.get("vet") or {}).get("mapl")
    if not isinstance(vet, dict):
        raise InputError(f"{pj}: lacks vet.mapl (spectral vetting per MAPL plume)")
    core = info["vet"].get("mapl_core")
    if core is not None and not isinstance(core, dict):
        raise InputError(f"{pj}: vet.mapl_core must map plume id -> fit, got {type(core).__name__}")
    return p, info


def build_scene(feat_npz: Path, pre_dir: Path, out_dir: Path, nasa_meta: dict | None, baseline_sigma: float = 6.0) -> dict:
    z = load_features(feat_npz)
    g = z["g"]
    if "label" not in z:
        raise InputError(f"{feat_npz}: feature file lacks 'label' (NASA plume mask)")
    x = z["x"].astype(np.float32)
    valid = z["valid"].astype(bool)
    tr = z["tr"]
    p, info = load_detector(pre_dir, g, valid.shape, tr)
    mf, snr, albedo = x[0], x[1], x[2]
    cloud, water = x[8] > 0.5, x[9] > 0.5
    label = z["label"].astype(bool)
    mapl_ppm = p["mapl_ppm"].astype(np.float32)
    mlab = p["mapl_labels"].astype(np.int32)
    ln_prob = p["linknet_prob"].astype(np.float32)
    if valid.any():
        for name, arr in (("mapl_ppm", mapl_ppm), ("linknet_prob", ln_prob)):
            if not np.isfinite(arr[valid]).any():
                raise InputError(f"{pre_dir}/{g}.npz: {name} is NaN/inf at every valid pixel; re-run detect")
    ln_near = ndimage.binary_dilation(np.nan_to_num(ln_prob) > float(LINKNET_P), iterations=NEAR_PX)
    mf_near = ndimage.binary_dilation(_mf_mask(mf, valid, cloud, water, baseline_sigma), iterations=NEAR_PX)
    valid_share = float(valid.mean())
    h, w = valid.shape
    bounds = [tr.c, tr.f + tr.e * h, tr.c + tr.a * w, tr.f]
    px_km2 = abs(tr.a * tr.e) * (111.32 ** 2) * np.cos(np.radians((bounds[1] + bounds[3]) / 2))
    prov = {"granule": f"EMIT_L1B_RAD_001_{g}", "mask_granule": f"EMIT_L2A_MASK_001_{g}", "record_version": RECORD_VERSION,
            "model": {"primary": f"MAPL-EMIT v4 (frozen, commit {(info.get('mapl_commit') or '')[:7]})",
                      "unit_factor_ppm_m_per_raw": info.get("unit_factor"),
                      "second_opinion": info.get("linknet"), "vetting": f"CH4 fit t >= {VET_T}"},
            "code_commit": _commit()}
    vet = info["vet"]["mapl"]
    vet_core = info["vet"].get("mapl_core")
    records = []
    for i in [int(v) for v in np.unique(mlab[mlab > 0])]:
        m = (mlab == i) & valid
        if m.sum() == 0:
            continue
        rr, cc = np.where(m)
        lon, lat = tr * (cc.mean() + 0.5, rr.mean() + 0.5)
        pk = int(np.nanargmax(np.where(m, np.nan_to_num(mapl_ppm, nan=-np.inf), -np.inf)))
        pr, pc = np.unravel_index(pk, mapl_ppm.shape)
        plon, plat = tr * (pc + 0.5, pr + 0.5) if np.isfinite(mapl_ppm[m]).any() else (lon, lat)
        v, fit_src = vet.get(str(i)), "whole plume, vet.mapl"
        if vet_core is not None and vet_core.get(str(i)) is not None:
            v, fit_src = vet_core[str(i)], "plume core, vet.mapl_core"
        t_val = None if v is None else _num(v.get("t", math.nan), 2)
        fit_ok = (v is not None and math.isfinite(float(v.get("t", math.nan))) and v["t"] >= VET_T
                  and math.isfinite(float(v.get("fit_ppm_m", math.nan))) and v["fit_ppm_m"] > 0)
        checks = [
            {"name": "clear_scene", "passed": valid_share >= VALID_MIN, "value": round(valid_share, 3), "rule": f">= {VALID_MIN}"},
            {"name": "not_cloud", "passed": not bool((cloud & m).any()), "rule": "no EMIT cloud/cirrus flag in patch"},
            {"name": "not_water", "passed": float((water & m).mean()) < 0.5, "value": round(float((water & m).mean()), 3), "rule": "< 50% water"},
            {"name": "spectral_fit", "passed": bool(fit_ok), "value": t_val,
             "rule": f"methane absorption fit ({fit_src}) t >= {VET_T}, enhancement > 0"},
            {"name": "linknet_agrees", "passed": bool((ln_near & m).any()), "rule": f"Mag1c-SAS + LinkNet p > {LINKNET_P} nearby"},
            {"name": "matched_filter_agrees", "passed": bool((mf_near & m).any()), "rule": f"matched filter > {baseline_sigma} sigma nearby"},
        ]
        # confirmed needs the plume's own spectrum to show methane absorption; the second opinions are shown
        # but not enough on their own (on Mumbai the matched filter sat next to almost every MAPL plume).
        confirmed = all(c["passed"] for c in checks[:4])
        mx = float(np.nanmax(np.where(m, mapl_ppm, -np.inf)))
        mx_r = _num(mx, 1)
        rec = {
            "id": f"ch4-{g}-m{i:03d}", "mission": "methane", "status": "confirmed" if confirmed else "candidate",
            "date_utc": _date(g), "geometry": _polygons(m, tr),
            "centroid": [round(float(lon), 5), round(float(lat), 5)], "peak": [round(float(plon), 5), round(float(plat), 5)],
            "score": t_val,
            "severity": "high" if (mx_r or 0) >= 1500 else "moderate" if (mx_r or 0) >= 800 else "low",
            "measurements": {"area_px": int(m.sum()), "area_km2": round(float(m.sum() * px_km2), 3),
                             "max_ppm_m": mx_r,
                             "mean_ppm_m": _num(np.nanmean(mapl_ppm[m]) if np.isfinite(mapl_ppm[m]).any() else math.nan, 1),
                             "spectral_fit_ppm_m": None if v is None else _num(v.get("fit_ppm_m", math.nan), 1),
                             "spectral_fit_r": None if v is None else _num(v.get("r", math.nan), 3),
                             "max_snr": _num(np.nanmax(np.where(m, snr, -np.inf)), 2),
                             "max_prob": _num(np.nanmax(np.where(m, ln_prob, -np.inf)), 4)},
            "checks": checks, "reasons": [c["name"] for c in checks if not c["passed"]],
            "reference": {"source": "NASA EMIT L2B CH4PLM v002", "overlaps_nasa_plume": bool((label & m).any())},
            "provenance": prov,
        }
        if nasa_meta and rec["reference"]["overlaps_nasa_plume"]:
            near = [q for q in nasa_meta.get("plumes", []) if q.get("lat") is not None and q.get("lon") is not None
                    and _km(q["lon"], q["lat"], float(lon), float(lat)) <= NASA_MATCH_KM]
            if near:
                rec["reference"]["nasa"] = {"plumes": sorted(near, key=lambda q: _km(q["lon"], q["lat"], float(lon), float(lat)))}
        records.append(rec)
    write_scene_files(out_dir, g, records,
                      _png(ln_prob, valid, 0.3, 1.0, "prob", 0.3), _png(mapl_ppm, valid & ~cloud, 0.0, 2000.0, "mf", 100.0),
                      dict(prob=ln_prob.astype(np.float16), mf=mapl_ppm.astype(np.float32),
                           snr=snr.astype(np.float16), albedo=albedo.astype(np.float16), valid=valid, cloud=cloud,
                           water=water, label=label, transform=np.array(list(tr)[:6])))
    return {"granule": g, "date_utc": _date(g), "bounds": [round(b, 5) for b in bounds], "shape": [h, w],
            "valid_share": round(valid_share, 3), "status": "ok" if valid_share >= VALID_MIN else "insufficient_data",
            "records": len(records), "confirmed": sum(r["status"] == "confirmed" for r in records),
            "nasa_plume_px": int(label.sum())}


MODEL_INFO = {"primary": "MAPL-EMIT v4 (frozen) + spectral vetting", "second_opinion": "Mag1c-SAS + LinkNet; matched filter",
              "overlays": {"prob": "LinkNet probability", "mf": "MAPL enhancement, ppm*m"},
              "vetting_t": VET_T, "linknet_p": float(LINKNET_P)}


def build_region(region: str, feat_dir: Path, pre_dir: Path, out_root: Path, nasa_meta_by_day: dict | None) -> dict:
    """Scenes that have both a feature file and a detector output; scenes still waiting for detect are skipped."""
    check_region(region)
    feat_dir, pre_dir = Path(feat_dir), Path(pre_dir)
    for d, what in ((feat_dir, "feature"), (pre_dir, "detector output")):
        if not d.is_dir():
            raise InputError(f"{d}: {what} folder not found")
    out = Path(out_root) / region
    scenes, errors = [], []
    for npz in sorted(feat_dir.glob("*.npz")):
        if not (pre_dir / f"{npz.stem}.npz").exists():
            continue
        try:
            scenes.append(build_scene(npz, pre_dir, out, (nasa_meta_by_day or {}).get(npz.stem[:8])))
        except InputError as e:
            print(f"  skip {npz.name}: {e}")
            errors.append({"granule": npz.stem, "error": str(e)})
    if not scenes and not errors:
        raise InputError(f"{region}: no granule has both a feature file in {feat_dir} and a detector output in {pre_dir}")
    return write_index(region, out, MODEL_INFO, scenes, errors)
