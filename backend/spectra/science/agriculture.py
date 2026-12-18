"""Mission A: pre-visual crop stress (SDG 2).

Hyperspectral (EMIT L2A) features:
  NDVI, NDRE (790/720), red-edge position, chlorophyll-well depth (550-750 CR),
  canopy water depth (CR around 970 nm), NDMI (860/1610).
Multispectral (Sentinel-2 L2A) features:
  NDVI (B08/B04), NDRE (B8A/B05), NDMI (B8A/B11), and the RGB-only VARI index
  used as the "what you'd see in a photo" baseline for the lead-time metric.

Stress = robust z-score of NDRE/REP against a same-season baseline, gated to
vegetated cropland pixels. Output is "potential stress", never a diagnosis.
"""
from __future__ import annotations

import numpy as np

from .spectral import band, continuum_removed, nd, red_edge_position

ALGO_VERSION = "agri-0.1"


def emit_features(spec: np.ndarray, wl) -> dict:
    red, nir, re720, re790 = band(spec, wl, 665), band(spec, wl, 860), band(spec, wl, 720), band(spec, wl, 790)
    swir1 = band(spec, wl, 1610)
    _, _, chl_depth = continuum_removed(spec, wl, 550, 750)
    _, _, water_depth = continuum_removed(spec, wl, 920, 1040)
    return {
        "ndvi": float(nd(nir, red)),
        "ndre": float(nd(re790, re720)),
        "ndmi": float(nd(nir, swir1)),
        "rep_nm": float(red_edge_position(spec, wl)),
        "chlorophyll_well_depth": chl_depth,
        "canopy_water_depth_970": water_depth,
    }


def s2_indices(b: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """b: Sentinel-2 L2A reflectances (already scaled to 0-1) keyed by band name."""
    g, r, bl = b["B03"], b["B04"], b["B02"]
    with np.errstate(divide="ignore", invalid="ignore"):
        vari = (g - r) / (g + r - bl)
    return {
        "ndvi": nd(b["B08"], r),
        "ndre": nd(b["B8A"], b["B05"]),
        "ndmi": nd(b["B8A"], b["B11"]),
        "vari": vari,  # RGB-only baseline
    }


def robust_z(current: np.ndarray, baseline_stack: np.ndarray) -> np.ndarray:
    """z = (x - median) / (1.4826 * MAD) along the time axis of baseline_stack."""
    med = np.nanmedian(baseline_stack, axis=0)
    mad = np.nanmedian(np.abs(baseline_stack - med), axis=0) * 1.4826
    with np.errstate(divide="ignore", invalid="ignore"):
        return (current - med) / np.where(mad < 1e-4, np.nan, mad)


def stress_map(ndre_now, ndre_baseline_stack, ndvi_now, cropland_mask, z_thresh: float = -2.0):
    z = robust_z(ndre_now, ndre_baseline_stack)
    gate = (ndvi_now > 0.3) & cropland_mask
    stressed = (z < z_thresh) & gate
    severity = np.where(stressed, np.clip(-z / 4.0, 0, 1), 0.0)
    return {"z": z, "stressed": stressed, "severity": severity, "gate": gate}


def lead_time_days(dates, red_edge_series, rgb_series, red_edge_thresh=-2.0, rgb_thresh=-2.0) -> float | None:
    """Days by which the red-edge index crosses its anomaly threshold before VARI does.

    Both series are robust z-scores per date for the same field. Returns None if
    either never crosses.
    """
    def first(series, th):
        for d, v in zip(dates, series):
            if np.isfinite(v) and v < th:
                return d
        return None

    a, b = first(red_edge_series, red_edge_thresh), first(rgb_series, rgb_thresh)
    if a is None or b is None:
        return None
    return float((b - a).days)
