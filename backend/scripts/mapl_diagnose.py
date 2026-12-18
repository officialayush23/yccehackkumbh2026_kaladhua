"""Diagnose existing MAPL-EMIT outputs against NASA EMIT L2B, without running inference.

Reads only files already on disk (raw MAPL outputs are never modified):
  data/mapl/MAPL_<g>_{enhancement.npy,candidates.parquet,predicted.parquet,run.json}
  data/ch4/EMIT_L1B_RAD_001_<g>.nc        (geotransform, GLT grid, radiance stats)
  data/ch4/EMIT_L2B_CH4ENH_002_<g>.tif    (NASA enhancement, ppm m)
  data/ch4/EMIT_L2B_CH4PLM_002_*.tif      (NASA plume complexes)

Checks, per granule, kept separate:
  1. grid: RAD GLT shape + geotransform vs the L2B GeoTIFF shape + affine + CRS
  2. raw MAPL output statistics (no units assigned)
  3. MAPL values inside vs outside NASA plumes, and correlation restricted to plume windows
  4. best integer shift between MAPL and NASA enhancement (misregistration test)
  5. candidates: where they are, whether any overlaps a NASA plume, why none survive

  python -m scripts.mapl_diagnose --out data/mapl_diagnosis.json   (run in the MAPL env: needs pyarrow+shapely)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import netCDF4
import numpy as np
import pyarrow.parquet as pq
import rasterio
import shapely.wkt
from rasterio.features import rasterize
from rasterio.transform import Affine

GRANULES = {
    "20260402T045251_2609203_002": {"role": "held-out evaluation", "plm": ["20260402T045251_005394", "20260402T045251_005395"]},
    "20260526T075740_2614605_007": {"role": "calibration", "plm": ["20260526T075740_005727", "20260526T075740_005728"]},
}
NODATA = -9999.0


def pct(a, q=(0, 1, 50, 99, 99.9, 100)):
    a = a[np.isfinite(a)]
    return {f"p{k}": float(v) for k, v in zip(q, np.percentile(a, q))} if a.size else {}


def rad_grid(path):
    with netCDF4.Dataset(path) as ds:
        gt = [float(v) for v in ds.getncattr("geotransform")]
        loc = ds.groups["location"]
        shape = loc.variables["glt_x"].shape
        rad = ds.variables["radiance"]
        sample = np.asarray(rad[rad.shape[0] // 2, :, :], dtype=np.float32)  # one detector row, all bands
        units = getattr(rad, "units", None)
    sample[sample == NODATA] = np.nan
    return {"geotransform": gt, "glt_shape": list(shape), "radiance_units": units,
            "radiance_row_stats": pct(sample)}


def plume_masks_on_grid(plm_ids, ch4, shape, grid_affine):
    """Place each NASA plume GeoTIFF on the L2B grid by its own affine (plume tifs are crops)."""
    out = []
    for pid in plm_ids:
        with rasterio.open(ch4 / f"EMIT_L2B_CH4PLM_002_{pid}.tif") as src:
            m = src.read(1)
            valid = (m != src.nodata) & (m > 0) if src.nodata is not None else m > 0
            col0, row0 = ~grid_affine * (src.transform.c, src.transform.f)
            r0, c0 = int(round(row0)), int(round(col0))
            full = np.zeros(shape, bool)
            rr, cc = np.nonzero(valid)
            rr, cc = rr + r0, cc + c0
            ok = (rr >= 0) & (rr < shape[0]) & (cc >= 0) & (cc < shape[1])
            full[rr[ok], cc[ok]] = True
            out.append({"id": pid, "mask": full, "offset_rc": [r0, c0],
                        "subpixel_offset": [float(row0 - r0), float(col0 - c0)],
                        "same_res": bool(np.allclose([src.transform.a, src.transform.e], [grid_affine.a, grid_affine.e]))})
    return out


def best_shift(a, b, mask, max_shift=6):
    """Pearson r between a and b shifted by (dy, dx) over the masked region; returns the best."""
    best = None
    for dy in range(-max_shift, max_shift + 1):
        for dx in range(-max_shift, max_shift + 1):
            bs = np.roll(np.roll(b, dy, 0), dx, 1)
            m = mask & np.isfinite(a) & np.isfinite(bs)
            if m.sum() < 100:
                continue
            r = float(np.corrcoef(a[m], bs[m])[0, 1])
            if best is None or r > best["r"]:
                best = {"dy": dy, "dx": dx, "r": r}
    return best


def diagnose(g, info, mapl_dir, ch4):
    p = mapl_dir / f"MAPL_{g}"
    run = json.loads(Path(f"{p}_run.json").read_text()) if Path(f"{p}_run.json").exists() else None
    enh_raw = np.load(f"{p}_enhancement.npy")
    out = {"granule": g, "role": info["role"], "run": run, "mapl_enhancement_dtype": str(enh_raw.dtype),
           "mapl_enhancement_shape": list(enh_raw.shape)}
    enh = enh_raw.astype(np.float32)

    grid = rad_grid(ch4 / f"EMIT_L1B_RAD_001_{g}.nc")
    with rasterio.open(ch4 / f"EMIT_L2B_CH4ENH_002_{g}.tif") as src:
        nasa = src.read(1).astype(np.float32)
        if src.nodata is not None:
            nasa[nasa == src.nodata] = np.nan
        nasa[nasa <= NODATA + 1] = np.nan
        l2b = {"shape": [src.height, src.width], "crs": str(src.crs), "affine": list(src.transform)[:6],
               "nodata": src.nodata, "units": src.tags().get("units") or src.tags(1).get("units")}
        aff = src.transform
    gt = grid["geotransform"]
    rad_affine = Affine(gt[1], gt[2], gt[0], gt[4], gt[5], gt[3])
    out["grid"] = {
        "rad": grid, "l2b": l2b,
        "shapes_equal": grid["glt_shape"] == l2b["shape"] == list(enh.shape),
        "affine_equal": bool(np.allclose(list(rad_affine)[:6], list(aff)[:6], rtol=0, atol=1e-9)),
        "max_corner_diff_deg": float(np.max(np.abs(np.array(list(rad_affine)[:6]) - np.array(list(aff)[:6])))),
    }

    # MAPL marks outside-swath pixels how? (GLT nodata -> MAPL's mask=0 -> no tiles -> 0 after weighted average)
    swath = np.isfinite(nasa)
    out["mapl_raw_stats_in_swath"] = pct(enh[swath])
    out["mapl_raw_stats_outside_swath"] = pct(enh[~swath]) if (~swath).any() else {}
    out["mapl_fraction_above"] = {str(t): float((enh[swath] > t).mean()) for t in (0.01, 0.1, 1, 30, 100)}
    out["nasa_stats_in_swath"] = pct(nasa[swath])

    plumes = plume_masks_on_grid(info["plm"], ch4, nasa.shape, aff)
    any_plume = np.zeros(nasa.shape, bool)
    per = []
    for pl in plumes:
        m = pl["mask"] & swath
        any_plume |= pl["mask"]
        rr, cc = np.nonzero(pl["mask"])
        win = np.zeros_like(m)
        win[max(0, rr.min() - 20):rr.max() + 21, max(0, cc.min() - 20):cc.max() + 21] = True
        win &= swath
        r_win = float(np.corrcoef(enh[win], nasa[win])[0, 1]) if win.sum() > 10 and np.std(enh[win]) > 0 else None
        per.append({"id": pl["id"], "pixels": int(m.sum()), "offset_rc": pl["offset_rc"], "subpixel_offset": pl["subpixel_offset"],
                    "same_res": pl["same_res"],
                    "nasa_inside": pct(nasa[m], (50, 99)), "mapl_inside": pct(enh[m], (50, 99, 100)),
                    "mapl_window_max": float(np.nanmax(enh[win])), "pearson_r_window": r_win,
                    "best_shift_window": best_shift(nasa, enh, win)})
    out["nasa_plumes"] = per
    bg = swath & ~any_plume
    out["mapl_outside_nasa_plumes"] = pct(enh[bg], (50, 99, 100))
    out["pearson_r_whole_swath"] = float(np.corrcoef(enh[swath], nasa[swath])[0, 1])

    cand = pq.read_table(f"{p}_candidates.parquet").to_pylist()
    pred = pq.read_table(f"{p}_predicted.parquet").to_pylist()
    hits, rows = 0, []
    for c in cand:
        geom = shapely.wkt.loads(c["geometry_px"]) if c.get("geometry_px") else None
        lab = rasterize([(geom, 1)], out_shape=nasa.shape, transform=Affine.identity()).astype(bool) if geom else None
        overlap = int((lab & any_plume).sum()) if lab is not None else 0
        hits += overlap > 0
        rows.append({"chunk": c.get("chunk_id"), "slot": c.get("slot_id"), "has_head": c.get("head_point_px") is not None,
                     "bbox_px": c.get("plume_bbox_px"), "pixels": int(lab.sum()) if lab is not None else None,
                     "overlaps_nasa_plume_px": overlap})
    out["candidates"] = {
        "count": len(cand),
        "with_origin_head": sum(r["has_head"] for r in rows),
        "overlapping_a_nasa_plume": hits,
        "predicted_after_clustering": len(pred),
        "note": "MAPL keeps a plume only if >= min_samples (6) overlapping-tile candidates with origin heads cluster together "
                "(DBSCAN on head distance <= 25 px and head-concentration correlation >= 0.955). Spectral vetting adds metadata "
                "but does not remove plumes, so 0 predicted means no cluster formed, not that vetting rejected them.",
        "rows": rows,
    }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mapl-dir", default="data/mapl")
    ap.add_argument("--ch4", default="data/ch4")
    ap.add_argument("--out", default="data/mapl_diagnosis.json")
    a = ap.parse_args()
    res = [diagnose(g, info, Path(a.mapl_dir), Path(a.ch4)) for g, info in GRANULES.items()]
    Path(a.out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    for r in res:
        print(f"== {r['granule']} ({r['role']})")
        gr = r["grid"]
        print(f"   grid: shapes equal {gr['shapes_equal']} {gr['rad']['glt_shape']} | affine equal {gr['affine_equal']} | L2B {gr['l2b']['crs']}")
        print(f"   MAPL raw in swath: {r['mapl_raw_stats_in_swath']}")
        print(f"   MAPL fraction > 1 / 30 / 100: {r['mapl_fraction_above']['1']:.2e} / {r['mapl_fraction_above']['30']:.2e} / {r['mapl_fraction_above']['100']:.2e}")
        print(f"   NASA in swath: {r['nasa_stats_in_swath']}")
        print(f"   r whole swath {r['pearson_r_whole_swath']:.3f}")
        for pl in r["nasa_plumes"]:
            print(f"   NASA plume {pl['id']}: {pl['pixels']} px, NASA p50 inside {pl['nasa_inside'].get('p50', float('nan')):.0f}, "
                  f"MAPL inside {pl['mapl_inside']}, MAPL window max {pl['mapl_window_max']:.3f}, r window {pl['pearson_r_window']}, best shift {pl['best_shift_window']}, same res {pl['same_res']}, subpx {pl['subpixel_offset']}")
        c = r["candidates"]
        print(f"   candidates {c['count']} (with origin head {c['with_origin_head']}), overlapping NASA plumes {c['overlapping_a_nasa_plume']}, predicted {c['predicted_after_clustering']}")
    print("wrote", a.out)


if __name__ == "__main__":
    main()
