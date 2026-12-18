"""Methane validation against NASA EMIT L2B (Mission C).

Runs SPECTRA's column-wise matched filter on an EVALUATION L1B granule (the CH4 target
was calibrated on a different granule), orthorectifies with the GLT onto the L2B grid,
then compares with NASA products that were not used by our detector:

  - plume level: is each NASA reviewed plume complex (EMITL2BCH4PLM) hit by a SPECTRA plume?
  - pixel level: IoU / precision / recall / F1 inside a window around each NASA plume
  - false alarms: SPECTRA plume components elsewhere in the granule
  - retrieval agreement: Pearson r and MAE vs NASA's L2B enhancement (ppm·m)

  python -m scripts.eval_methane --l1b EVAL_L1B.nc --enh EVAL_CH4ENH.tif --plm PLM_a.tif PLM_b.tif --out data/methane_eval.json
"""
import argparse
import json
import time

import h5netcdf
import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject

from spectra.science.methane import ALGO_VERSION, iou_f1, run_swath, segment_plumes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--l1b", required=True)
    ap.add_argument("--enh", required=True)
    ap.add_argument("--plm", nargs="+", required=True)
    ap.add_argument("--pad-px", type=int, default=17, help="window padding around each NASA plume (17 px ≈ 1 km)")
    ap.add_argument("--sigma", type=float, default=3.0)
    ap.add_argument("--out", default="data/methane_eval.json")
    a = ap.parse_args()

    t0 = time.perf_counter()
    enh_sw, info = run_swath(a.l1b)
    t_mf = time.perf_counter() - t0
    with h5netcdf.File(a.l1b, "r") as f:
        gx = np.asarray(f.groups["location"].variables["glt_x"][:], np.int32)
        gy = np.asarray(f.groups["location"].variables["glt_y"][:], np.int32)
    with rasterio.open(a.enh) as src:
        ref = src.read(1).astype(np.float32)
        grid = dict(transform=src.transform, crs=src.crs, shape=src.shape)
    ref[ref <= -9000] = np.nan
    h, w = min(gx.shape[0], ref.shape[0]), min(gx.shape[1], ref.shape[1])
    ours = np.full(ref.shape, np.nan, np.float32)
    v = (gx[:h, :w] > 0) & (gy[:h, :w] > 0)
    ours[:h, :w][v] = enh_sw[gy[:h, :w][v] - 1, gx[:h, :w][v] - 1]

    labels, plumes, thr = segment_plumes(ours, sigma_thresh=a.sigma)
    pred = labels > 0

    results = []
    any_ref = np.zeros(ref.shape, bool)
    for p in a.plm:
        m = np.zeros(ref.shape, np.float32)
        with rasterio.open(p) as src:
            reproject(src.read(1).astype(np.float32), m, src_transform=src.transform, src_crs=src.crs,
                      dst_transform=grid["transform"], dst_crs=grid["crs"], src_nodata=-9999, dst_nodata=0,
                      resampling=Resampling.nearest)
        refm = m > 0
        any_ref |= refm
        if not refm.any():
            results.append({"plume": p.rsplit("/", 1)[-1], "status": "outside grid"})
            continue
        rr, cc = np.where(refm)
        r0, r1 = max(0, rr.min() - a.pad_px), rr.max() + a.pad_px + 1
        c0, c1 = max(0, cc.min() - a.pad_px), cc.max() + a.pad_px + 1
        win = (slice(r0, r1), slice(c0, c1))
        hit_ids = set(np.unique(labels[refm])) - {0}
        results.append({
            "plume": p.rsplit("/", 1)[-1], "nasa_pixels": int(refm.sum()), "detected": bool(hit_ids),
            "nasa_max_ppm_m": float(np.nanmax(ref[refm])), "spectra_max_ppm_m_in_plume": float(np.nanmax(ours[refm])),
            "window_px": [int(r1 - r0), int(c1 - c0)], **{f"window_{k}": v for k, v in iou_f1(pred[win], refm[win]).items()},
        })

    false_components = sum(1 for p in plumes if not any_ref[labels == p["id"]].any())
    both = np.isfinite(ours) & np.isfinite(ref)
    rng = np.random.default_rng(0)
    idx = rng.choice(np.flatnonzero(both), min(200000, int(both.sum())), replace=False)
    o, r = ours.ravel()[idx], ref.ravel()[idx]
    out = {
        "algorithm": info, "algo_version": ALGO_VERSION, "eval_granule": a.l1b.rsplit("/", 1)[-1],
        "matched_filter_seconds": round(t_mf, 1), "threshold": thr,
        "nasa_plumes": len(a.plm), "nasa_plumes_detected": sum(1 for x in results if x.get("detected")),
        "spectra_plume_components": len(plumes), "spectra_components_outside_nasa_plumes": false_components,
        "per_plume": results,
        "agreement_vs_nasa_enhancement": {"pixels": int(idx.size), "pearson_r": float(np.corrcoef(o, r)[0, 1]),
                                          "mae_ppm_m": float(np.mean(np.abs(o - r))), "median_bias_ppm_m": float(np.median(o - r))},
    }
    json.dump(out, open(a.out, "w"), indent=1)
    np.save(a.out.replace(".json", "_ch4.npy"), ours)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
