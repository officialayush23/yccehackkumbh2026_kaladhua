"""Reading MAPL-EMIT outputs and putting them next to NASA EMIT L2B, with explicit checks.

What MAPL writes (google-research/mapl, single_granule_inference.py, commit 709e594):
  <prefix>_enhancement.npy   float32 (H, W) on the EMIT GLT grid of the L1B RAD file (MAPL's own
                             netcdf_io.read_emit_netcdf orthorectifies with glt_x/glt_y). Value = the
                             model's per-tile 'concentration' output (max over slots), merged across
                             overlapping 256 px tiles by distance weighting. Pixels never covered by a
                             valid tile stay 0. MAPL's spectral-vetting code treats it as ppm m (methane
                             background threshold 30), but on our granules it peaks at 3-90 where NASA L2B
                             plumes are ~350-500 ppm m, so we do NOT assign it units.
  <prefix>_candidates.parquet  one row per (tile, slot) whose plume probability > 0.4 covers >= 100 px
  <prefix>_predicted.parquet   plumes left after DBSCAN clustering of candidate origin heads
                               (>= 6 correlated candidates within 25 px). Spectral vetting adds
                               metadata to these rows; it does not remove any.
  <prefix>_plumes.npy        our rasterisation of predicted geometry_px (0 = none, k = k-th plume)
"""
from __future__ import annotations

import json
from pathlib import Path

import h5netcdf
import numpy as np
import rasterio
from rasterio.transform import Affine


def emit_grid(l1b_path: str) -> tuple[tuple[int, int], Affine]:
    """Shape and affine of the orthorectified (GLT) grid an EMIT L1B file defines."""
    with h5netcdf.File(l1b_path, "r") as f:
        gt = [float(v) for v in f.attrs["geotransform"]]
        shape = tuple(int(s) for s in f.groups["location"].variables["glt_x"].shape)
    return shape, Affine(gt[1], gt[2], gt[0], gt[4], gt[5], gt[3])


def check_same_grid(shape_a, affine_a: Affine, shape_b, affine_b: Affine, atol: float = 1e-9) -> dict:
    """Raise ValueError unless two rasters share shape AND georeferencing (equal shape alone is not enough)."""
    diff = float(np.max(np.abs(np.array(affine_a)[:6] - np.array(affine_b)[:6])))
    res = {"shape_a": list(shape_a), "shape_b": list(shape_b), "max_affine_diff": diff}
    if tuple(shape_a) != tuple(shape_b) or diff > atol:
        raise ValueError(f"rasters are not on the same grid: {res}")
    return res


def l1b_matches_l2b(l1b_path: str, l2b_tif: str) -> dict:
    shape, aff = emit_grid(l1b_path)
    with rasterio.open(l2b_tif) as src:
        return check_same_grid(shape, aff, (src.height, src.width), src.transform)


def load_mapl(prefix: str, shape) -> dict:
    """Raw MAPL arrays for one granule, checked against the expected grid shape. Nothing is rescaled."""
    enh = np.load(f"{prefix}_enhancement.npy")
    labels = np.load(f"{prefix}_plumes.npy")
    for name, a in (("enhancement", enh), ("plumes", labels)):
        if tuple(a.shape) != tuple(shape):
            raise ValueError(f"MAPL {name} shape {a.shape} != grid {tuple(shape)}")
    if not np.issubdtype(labels.dtype, np.integer) or labels.min() < 0:
        raise ValueError("MAPL plume labels must be non-negative integers")
    run = Path(f"{prefix}_run.json")
    return {"enhancement": enh.astype(np.float32), "labels": labels,
            "run": json.loads(run.read_text()) if run.exists() else None}


def pct(a: np.ndarray, qs=(1, 50, 99, 99.9, 100)) -> dict:
    a = a[np.isfinite(a)]
    return {f"p{q}": float(v) for q, v in zip(qs, np.percentile(a, qs))} if a.size else {}


def raw_stats(enh: np.ndarray, swath: np.ndarray, plume_any: np.ndarray) -> dict:
    """Unitless MAPL output statistics inside the swath, inside NASA plumes and elsewhere."""
    inside, outside = swath & plume_any, swath & ~plume_any
    out = {"in_swath": pct(enh[swath]), "inside_nasa_plumes": pct(enh[inside]), "outside_nasa_plumes": pct(enh[outside])}
    if inside.any() and outside.any():
        out["inside_median_over_outside_p99"] = float(np.median(enh[inside]) / max(np.percentile(enh[outside], 99), 1e-12))
    return out


def pearson(a: np.ndarray, b: np.ndarray, mask: np.ndarray) -> float | None:
    m = mask & np.isfinite(a) & np.isfinite(b)
    if m.sum() < 10 or np.std(a[m]) == 0 or np.std(b[m]) == 0:
        return None
    return float(np.corrcoef(a[m], b[m])[0, 1])
