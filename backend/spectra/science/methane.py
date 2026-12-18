"""Mission C: methane super-emitter detection (SDG 13).

Column-wise matched filter on EMIT L1B radiance, in swath (sensor) geometry,
then orthorectified with the GLT. This mirrors the EMIT GHG ATBD (JPL
D-107866), which uses a per-column adaptive matched filter because each
pushbroom detector column has its own noise characteristics.

    alpha(x) = (x - mu)^T C^-1 t / (t^T C^-1 t)
    t        = mu * k            k: CH4 unit absorption spectrum (per ppm·m),
                                  convolved to EMIT band centres / FWHM

``k`` is loaded from ``data/ch4_unit_absorption.npy`` (bands,). Generate it once
with ``scripts/make_ch4_target.py`` (uses mag1c / marshsi's absorption tables).
We never invent the absorption spectrum.

Output is enhancement in ppm·m. We do not report an emission rate (kg/h):
that needs wind and a flux method.
"""
from __future__ import annotations

from pathlib import Path

import h5netcdf
import numpy as np
from scipy import ndimage

from ..config import settings

ALGO_VERSION = "ch4-ctmf-0.1"
WINDOW_NM = (2122.0, 2488.0)  # CH4 SWIR window used by EMIT GHG products


def load_target(wl: np.ndarray) -> np.ndarray:
    p = settings.spectra_data_dir / "ch4_unit_absorption.npy"
    if not p.exists():
        raise FileNotFoundError(f"{p} missing; run scripts/make_ch4_target.py first")
    k = np.load(p)
    if k.shape[0] != wl.shape[0]:
        raise ValueError("absorption spectrum does not match band count")
    return k


def matched_filter_column(x: np.ndarray, k: np.ndarray, shrink: float = 1e-3) -> np.ndarray:
    """x: (n_pixels, b) radiance for one detector column; returns (n_pixels,) ppm·m."""
    good = np.all(np.isfinite(x), axis=1) & (x.sum(1) > 0)
    out = np.full(x.shape[0], np.nan, np.float32)
    if good.sum() < x.shape[1] * 2:
        return out
    xg = x[good].astype(np.float64)
    mu = xg.mean(0)
    cov = np.cov(xg, rowvar=False)
    cov += shrink * np.trace(cov) / cov.shape[0] * np.eye(cov.shape[0])  # Ledoit-style shrinkage
    t = mu * k
    ci_t = np.linalg.solve(cov, t)
    out[good] = ((xg - mu) @ ci_t / (t @ ci_t)).astype(np.float32)
    return out


def run_swath(nc_path: Path, k_full: np.ndarray | None = None, col_block: int = 16) -> tuple[np.ndarray, dict]:
    """Matched filter over a whole L1B swath, reading column blocks only."""
    with h5netcdf.File(nc_path, "r") as f:
        rad = f.variables["radiance"]
        wl = np.asarray(f.groups["sensor_band_parameters"].variables["wavelengths"][:])
        sel = (wl >= WINDOW_NM[0]) & (wl <= WINDOW_NM[1])
        k = (k_full if k_full is not None else load_target(wl))[sel]
        bidx = np.where(sel)[0]
        nrow, ncol, _ = rad.shape
        enh = np.full((nrow, ncol), np.nan, np.float32)
        for c0 in range(0, ncol, col_block):
            blk = np.asarray(rad[:, c0 : c0 + col_block, bidx[0] : bidx[-1] + 1], dtype=np.float32)
            blk[blk < -9000] = np.nan
            for j in range(blk.shape[1]):
                enh[:, c0 + j] = matched_filter_column(blk[:, j, :], k)
    return enh, {"algorithm": "column-wise matched filter", "version": ALGO_VERSION, "window_nm": WINDOW_NM, "bands": int(sel.sum())}


def smooth_enhancement(enh: np.ndarray, sigma_px: float) -> np.ndarray:
    """Gaussian smoothing that ignores NaNs. Plumes are spatially coherent over several
    60 m pixels; matched-filter noise is mostly pixel-to-pixel, so smoothing raises SNR."""
    if not sigma_px:
        return enh
    valid = np.isfinite(enh)
    num = ndimage.gaussian_filter(np.where(valid, enh, 0.0).astype(np.float32), sigma_px)
    den = ndimage.gaussian_filter(valid.astype(np.float32), sigma_px)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = num / den
    out[~valid] = np.nan
    return out


def segment_plumes(enh: np.ndarray, sigma_thresh: float = 3.0, min_pixels: int = 6, bright_mask=None,
                   unc: np.ndarray | None = None, sens: np.ndarray | None = None, snr_min: float = 2.0, sens_min: float = 0.5,
                   smooth_px: float = 0.0):
    """Robust threshold + connected components, uncertainty-aware when NASA L2B layers exist.

    The enhancement is optionally smoothed first (smooth_px, Gaussian sigma in pixels).
    A pixel is a candidate only if enh > median + sigma*MAD AND (when given)
    enh / uncertainty >= snr_min AND sensitivity >= sens_min.
    """
    enh = smooth_enhancement(enh, smooth_px)
    v = enh[np.isfinite(enh)]
    med = np.median(v)
    mad = np.median(np.abs(v - med)) * 1.4826
    cand = np.nan_to_num(enh, nan=-np.inf) > med + sigma_thresh * mad
    if unc is not None:
        with np.errstate(divide="ignore", invalid="ignore"):
            cand &= np.nan_to_num(enh / unc, nan=0) >= snr_min
    if sens is not None:
        cand &= np.nan_to_num(sens, nan=0) >= sens_min
    if bright_mask is not None:
        cand &= ~bright_mask
    cand = ndimage.binary_opening(cand, iterations=1)
    labels, n = ndimage.label(cand, structure=np.ones((3, 3)))
    plumes = []
    for i in range(1, n + 1):
        m = labels == i
        if m.sum() < min_pixels:
            labels[m] = 0
            continue
        rr, cc = np.where(m)
        plumes.append({
            "id": i,
            "pixels": int(m.sum()),
            "max_ppm_m": float(np.nanmax(enh[m])),
            "mean_ppm_m": float(np.nanmean(enh[m])),
            "mean_uncertainty_ppm_m": float(np.nanmean(unc[m])) if unc is not None else None,
            "centroid_rc": [float(rr.mean()), float(cc.mean())],
        })
    return labels, plumes, {"median": float(med), "mad": float(mad), "threshold": float(med + sigma_thresh * mad)}


def iou_f1(pred: np.ndarray, ref: np.ndarray) -> dict:
    pred, ref = pred.astype(bool), ref.astype(bool)
    tp = int((pred & ref).sum())
    fp = int((pred & ~ref).sum())
    fn = int((~pred & ref).sum())
    iou = tp / (tp + fp + fn) if tp + fp + fn else float("nan")
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2 * prec * rec / (prec + rec) if prec + rec else float("nan")
    return {"iou": iou, "precision": prec, "recall": rec, "f1": f1, "tp": tp, "fp": fp, "fn": fn}
