"""Methane validation against NASA EMIT L2B (Mission C), with the detection threshold
calibrated on a DIFFERENT granule.

1. Run SPECTRA's column-wise matched filter on the calibration L1B and the evaluation L1B
   (results cached as .npy next to each file).
2. On the CALIBRATION granule only, sweep smoothing and threshold and keep the setting with
   the best plume-window F1 against that granule's NASA plume complexes.
3. Apply that fixed setting to the EVALUATION granule and report, against NASA products
   our detector never sees: plumes hit, window IoU/precision/recall/F1, false-alarm patches
   elsewhere, and r / MAE vs NASA's L2B enhancement.

  python -m scripts.eval_methane \
     --calib-l1b CAL_L1B.nc --calib-enh CAL_CH4ENH.tif --calib-plm CAL_PLM_a.tif CAL_PLM_b.tif \
     --l1b EVAL_L1B.nc --enh EVAL_CH4ENH.tif --plm EVAL_PLM_a.tif EVAL_PLM_b.tif --out data/methane_eval.json
"""
import argparse
import itertools
import json
import time
from pathlib import Path

import h5netcdf
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject

from spectra.science.methane import ALGO_VERSION, iou_f1, run_swath, segment_plumes

SMOOTH = [0.0, 1.0, 1.5, 2.0, 3.0]
SIGMA = [2.0, 2.5, 3.0, 3.5, 4.0, 5.0, 6.0, 8.0]


def ortho_enhancement(l1b: str, enh_tif: str):
    """Matched filter on the swath, orthorectified onto the L2B grid. Cached."""
    cache = Path(l1b).with_suffix(".spectra_ch4.npy")
    with rasterio.open(enh_tif) as src:
        ref = src.read(1).astype(np.float32)
        grid = dict(transform=src.transform, crs=src.crs)
    ref[ref <= -9000] = np.nan
    t_mf = None
    if cache.exists():
        ours = np.load(cache)
    else:
        t0 = time.perf_counter()
        enh_sw, _ = run_swath(l1b)
        t_mf = round(time.perf_counter() - t0, 1)
        with h5netcdf.File(l1b, "r") as f:
            gx = np.asarray(f.groups["location"].variables["glt_x"][:], np.int32)
            gy = np.asarray(f.groups["location"].variables["glt_y"][:], np.int32)
        h, w = min(gx.shape[0], ref.shape[0]), min(gx.shape[1], ref.shape[1])
        ours = np.full(ref.shape, np.nan, np.float32)
        v = (gx[:h, :w] > 0) & (gy[:h, :w] > 0)
        ours[:h, :w][v] = enh_sw[gy[:h, :w][v] - 1, gx[:h, :w][v] - 1]
        np.save(cache, ours)
    return ours, ref, grid, t_mf


def plume_masks(paths, grid, shape):
    out = []
    for p in paths:
        m = np.zeros(shape, np.float32)
        with rasterio.open(p) as src:
            reproject(src.read(1).astype(np.float32), m, src_transform=src.transform, src_crs=src.crs,
                      dst_transform=grid["transform"], dst_crs=grid["crs"], src_nodata=-9999, dst_nodata=0,
                      resampling=Resampling.nearest)
        out.append((Path(p).name, m > 0))
    return out


def score(ours, refs, sigma, smooth, pad):
    labels, plumes, thr = segment_plumes(ours, sigma_thresh=sigma, smooth_px=smooth)
    pred = labels > 0
    any_ref = np.zeros(ours.shape, bool)
    per = []
    for name, refm in refs:
        any_ref |= refm
        if not refm.any():
            per.append({"plume": name, "status": "outside grid"})
            continue
        rr, cc = np.where(refm)
        win = (slice(max(0, rr.min() - pad), rr.max() + pad + 1), slice(max(0, cc.min() - pad), cc.max() + pad + 1))
        m = iou_f1(pred[win], refm[win])
        per.append({"plume": name, "nasa_pixels": int(refm.sum()), "detected": bool((labels[refm] > 0).any()),
                    **{f"window_{k}": (None if isinstance(v, float) and np.isnan(v) else v) for k, v in m.items()}})
    false = sum(1 for p in plumes if not any_ref[labels == p["id"]].any())
    f1s = [p.get("window_f1") or 0.0 for p in per if "window_f1" in p]
    hit = sum(1 for p in per if p.get("detected"))
    return {"per_plume": per, "plumes_detected": hit, "components": len(plumes),
            "false_components": false, "mean_window_f1": float(np.mean(f1s)) if f1s else 0.0, "threshold": thr,
            "object_f1": object_f1(hit, len(refs), len(plumes) - false, len(plumes))}


def object_f1(plumes_hit, n_plumes, true_components, n_components):
    """Plume-level F1 over the whole granule: recall = NASA plumes hit, precision = our patches that touch one."""
    r = plumes_hit / n_plumes if n_plumes else 0.0
    p = true_components / n_components if n_components else 0.0
    return 2 * p * r / (p + r) if p + r else 0.0


def score_labels(labels, refs, pad):
    """Same scoring as score(), for a detector that already gives plume labels (MAPL-EMIT)."""
    pred = labels > 0
    any_ref = np.zeros(labels.shape, bool)
    per = []
    for name, refm in refs:
        any_ref |= refm
        if not refm.any():
            continue
        rr, cc = np.where(refm)
        win = (slice(max(0, rr.min() - pad), rr.max() + pad + 1), slice(max(0, cc.min() - pad), cc.max() + pad + 1))
        m = iou_f1(pred[win], refm[win])
        per.append({"plume": name, "nasa_pixels": int(refm.sum()), "detected": bool(pred[refm].any()),
                    **{f"window_{k}": (None if isinstance(v, float) and np.isnan(v) else v) for k, v in m.items()}})
    ids = [i for i in np.unique(labels) if i > 0]
    false = sum(1 for i in ids if not any_ref[labels == i].any())
    f1s = [p.get("window_f1") or 0.0 for p in per]
    return {"per_plume": per, "plumes_detected": sum(1 for p in per if p["detected"]), "components": len(ids),
            "false_components": false, "mean_window_f1": float(np.mean(f1s)) if f1s else 0.0}


def mapl_result(prefix, l1b, enh_tif, refs, ref_enh, pad):
    """Score existing MAPL-EMIT outputs for one granule. Grid alignment is checked, not assumed;
    MAPL values are reported raw (no units), and only plume-level matches are treated as skill."""
    from spectra.science import mapl_io

    grid = mapl_io.l1b_matches_l2b(l1b, enh_tif)  # raises if the L1B GLT grid differs from the L2B grid
    m = mapl_io.load_mapl(prefix, ref_enh.shape)  # raises if MAPL arrays are not on that grid
    labels, enh = m["labels"], m["enhancement"]
    swath = np.isfinite(ref_enh)
    any_ref = np.zeros(ref_enh.shape, bool)
    for _, r in refs:
        any_ref |= r
    out = score_labels(labels, refs, pad)
    out["object_f1"] = object_f1(out["plumes_detected"], len(refs), out["components"] - out["false_components"], out["components"])
    cand = Path(f"{prefix}_candidates.parquet")
    n_cand = None
    if cand.exists():
        try:
            import pyarrow.parquet as pq  # optional in the engine env
            n_cand = pq.read_metadata(cand).num_rows
        except ImportError:
            pass
    run = m["run"] or {}
    where = "a Modal T4 GPU (gpu='T4' in services/mapl/modal_app.py)" if run.get("where") == "Modal" else "local CPU"
    windows = np.zeros(ref_enh.shape, bool)
    for _, r in refs:
        rr, cc = np.nonzero(r)
        if rr.size:
            windows[max(0, rr.min() - pad):rr.max() + pad + 1, max(0, cc.min() - pad):cc.max() + pad + 1] = True
    out.update({
        "model": f"MAPL-EMIT (Google Research + NASA JPL), TF SavedModel v4, pretrained, run on {where}",
        "run": run,
        "grid_check": grid,
        "candidates": n_cand,
        "predicted_plumes": int(labels.max()),
        "inference_seconds": run.get("inference_seconds"),
        "raw_output_stats_unitless": mapl_io.raw_stats(enh, swath, any_ref),
        "exploratory_pearson_r": {  # different quantities: a sparse model output vs a noisy matched-filter field
            "whole_swath": mapl_io.pearson(enh, ref_enh, swath),
            "inside_nasa_plume_windows": mapl_io.pearson(enh, ref_enh, swath & windows),
        },
    })
    return out


def agreement(ours, ref):
    both = np.isfinite(ours) & np.isfinite(ref)
    idx = np.random.default_rng(0).choice(np.flatnonzero(both), min(200000, int(both.sum())), replace=False)
    o, r = ours.ravel()[idx], ref.ravel()[idx]
    return {"pixels": int(idx.size), "pearson_r": float(np.corrcoef(o, r)[0, 1]),
            "mae_ppm_m": float(np.mean(np.abs(o - r))), "median_bias_ppm_m": float(np.median(o - r))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--calib-l1b", required=True)
    ap.add_argument("--calib-enh", required=True)
    ap.add_argument("--calib-plm", nargs="+", required=True)
    ap.add_argument("--l1b", required=True)
    ap.add_argument("--enh", required=True)
    ap.add_argument("--plm", nargs="+", required=True)
    ap.add_argument("--pad-px", type=int, default=17, help="window padding around each NASA plume (17 px ≈ 1 km)")
    ap.add_argument("--mapl", help="prefix of MAPL-EMIT outputs for the evaluation granule (scripts/mapl_remote.py)")
    ap.add_argument("--mapl-calib", help="prefix of MAPL-EMIT outputs for the calibration granule (reported separately)")
    ap.add_argument("--out", default="data/methane_eval.json")
    a = ap.parse_args()

    from spectra.science import mapl_io

    # the matched-filter maps are placed on the L2B grid through the L1B GLT; confirm the two grids are the same
    grid_checks = {"calibration": mapl_io.l1b_matches_l2b(a.calib_l1b, a.calib_enh),
                   "evaluation": mapl_io.l1b_matches_l2b(a.l1b, a.enh)}
    c_ours, c_ref, c_grid, _ = ortho_enhancement(a.calib_l1b, a.calib_enh)
    c_refs = plume_masks(a.calib_plm, c_grid, c_ours.shape)
    sweep = []
    for smooth, sigma in itertools.product(SMOOTH, SIGMA):
        s = score(c_ours, c_refs, sigma, smooth, a.pad_px)
        # rank: F1 inside NASA plume windows, then fewer false patches
        sweep.append({"smooth_px": smooth, "sigma": sigma, "object_f1": s["object_f1"], "mean_window_f1": s["mean_window_f1"],
                      "plumes_detected": s["plumes_detected"], "false_components": s["false_components"]})
    # rank: whole-granule plume F1 (hits AND false alarms), then pixel F1 inside NASA plume windows
    best = max(sweep, key=lambda d: (d["object_f1"], d["mean_window_f1"]))
    print(f"calibration: best smoothing {best['smooth_px']} px, threshold {best['sigma']}σ "
          f"(plume F1 {best['object_f1']:.3f}, window F1 {best['mean_window_f1']:.3f}, "
          f"{best['false_components']} false patches on the calibration granule)")

    e_ours, e_ref, e_grid, t_mf = ortho_enhancement(a.l1b, a.enh)
    e_refs = plume_masks(a.plm, e_grid, e_ours.shape)
    fixed = score(e_ours, e_refs, best["sigma"], best["smooth_px"], a.pad_px)
    raw = score(e_ours, e_refs, 3.0, 0.0, a.pad_px)  # the untuned setting, for transparency
    out = {
        "algo_version": ALGO_VERSION, "eval_granule": Path(a.l1b).name, "calibration_granule": Path(a.calib_l1b).name,
        "matched_filter_seconds": t_mf, "chosen_on_calibration": best, "grid_check": grid_checks,
        "nasa_plumes": len(a.plm), "nasa_plumes_detected": fixed["plumes_detected"],
        "spectra_plume_components": fixed["components"], "spectra_components_outside_nasa_plumes": fixed["false_components"],
        "mean_window_f1": fixed["mean_window_f1"], "object_f1": fixed["object_f1"], "per_plume": fixed["per_plume"], "threshold": fixed["threshold"],
        "untuned_baseline": {"setting": "no smoothing, 3σ", "nasa_plumes_detected": raw["plumes_detected"],
                             "false_components": raw["false_components"], "mean_window_f1": raw["mean_window_f1"],
                             "object_f1": raw["object_f1"]},
        "agreement_vs_nasa_enhancement": agreement(e_ours, e_ref),
        "calibration_sweep": sweep,
    }
    if a.mapl and Path(f"{a.mapl}_plumes.npy").exists():
        out["mapl_emit"] = mapl_result(a.mapl, a.l1b, a.enh, e_refs, e_ref, a.pad_px)
    if a.mapl_calib and Path(f"{a.mapl_calib}_plumes.npy").exists():
        # reported separately: MAPL was not tuned on it, but it is not a held-out result for SPECTRA's settings
        out["mapl_emit_calibration_granule"] = mapl_result(a.mapl_calib, a.calib_l1b, a.calib_enh, c_refs, c_ref, a.pad_px)
    Path(a.out).write_text(json.dumps(out, indent=1, default=float))
    print(json.dumps({k: v for k, v in out.items() if k not in ("calibration_sweep",)}, indent=1, default=float))


if __name__ == "__main__":
    main()
