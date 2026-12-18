"""Shared spectral maths. Pure numpy, vectorised over (..., bands)."""
from __future__ import annotations

import numpy as np

# Atmospheric water-vapour absorption windows unusable for surface analysis (nm)
WV_WINDOWS = [(1340.0, 1450.0), (1790.0, 1960.0), (2450.0, 2600.0)]


def nearest(wl, nm: float) -> int:
    return int(np.argmin(np.abs(np.asarray(wl) - nm)))


def band(cube: np.ndarray, wl, nm: float) -> np.ndarray:
    return cube[..., nearest(wl, nm)]


def mean_band(cube: np.ndarray, wl, lo: float, hi: float) -> np.ndarray:
    wl = np.asarray(wl)
    sel = (wl >= lo) & (wl <= hi)
    return np.nanmean(cube[..., sel], axis=-1)


def nd(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return (a - b) / (a + b)


def usable_bands(wl, good=None) -> np.ndarray:
    wl = np.asarray(wl)
    ok = np.ones(wl.shape, bool) if good is None else np.asarray(good, bool).copy()
    for lo, hi in WV_WINDOWS:
        ok &= ~((wl >= lo) & (wl <= hi))
    return ok


def sam(x: np.ndarray, ref: np.ndarray) -> np.ndarray:
    """Spectral Angle Mapper in radians. x: (..., b), ref: (b,)"""
    ok = np.isfinite(ref)
    xs, rs = x[..., ok], ref[ok]
    num = np.nansum(xs * rs, axis=-1)
    den = np.sqrt(np.nansum(xs * xs, axis=-1)) * np.linalg.norm(rs)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.arccos(np.clip(num / den, -1.0, 1.0))


def continuum_removed(spec: np.ndarray, wl, lo: float, hi: float):
    """Linear continuum removal across [lo, hi]. Returns (wl_seg, cr, band_depth)."""
    wl = np.asarray(wl)
    sel = (wl >= lo) & (wl <= hi) & np.isfinite(spec)
    w, s = wl[sel], spec[sel]
    if len(w) < 3:
        return w, s, float("nan")
    cont = s[0] + (s[-1] - s[0]) * (w - w[0]) / (w[-1] - w[0])
    cr = s / np.where(cont == 0, np.nan, cont)
    return w, cr, float(1.0 - np.nanmin(cr))


def red_edge_position(cube: np.ndarray, wl) -> np.ndarray:
    """Four-point linear interpolation REP (Guyot & Baret 1988), in nm."""
    r670, r700, r740, r780 = (band(cube, wl, n) for n in (670, 700, 740, 780))
    rre = (r670 + r780) / 2.0
    with np.errstate(divide="ignore", invalid="ignore"):
        return 700.0 + 40.0 * (rre - r700) / (r740 - r700)


def rx_scores(pixels: np.ndarray) -> np.ndarray:
    """Global RX anomaly detector. pixels: (n, b) with no NaNs."""
    mu = pixels.mean(0)
    cov = np.cov(pixels, rowvar=False) + np.eye(pixels.shape[1]) * 1e-6
    inv = np.linalg.pinv(cov)
    d = pixels - mu
    return np.einsum("ij,jk,ik->i", d, inv, d)
