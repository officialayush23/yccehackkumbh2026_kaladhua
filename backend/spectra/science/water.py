"""Mission B: inland water quality, algal blooms and turbidity (SDG 6).

Water mask: MNDWI > 0 (and SCL == 6 for Sentinel-2), eroded 1 px to drop
mixed shoreline pixels.
Chl-a proxy:
  Sentinel-2  NDCI = (B05 - B04) / (B05 + B04)            Mishra & Mishra 2012
  EMIT        R(691)/R(667) two-band ratio                 Kolluru et al. 2023 (Indian turbid waters)
              705 nm peak height above 665-750 baseline    (fluorescence/scattering peak)
Turbidity proxy:
  NDTI = (Red - Green) / (Red + Green)                     Lacaux et al. 2007
These are relative indices. Absolute mg/m^3 or NTU need in-situ calibration,
which is reported as 'uncalibrated' until we have it.
"""
from __future__ import annotations

import numpy as np
from scipy.ndimage import binary_erosion

from .spectral import band, nd

ALGO_VERSION = "water-0.1"

# NDCI bands roughly following Mishra & Mishra 2012 interpretation
NDCI_CLASSES = [(-1.0, 0.0, "low"), (0.0, 0.1, "moderate"), (0.1, 0.2, "high"), (0.2, 1.0, "bloom-risk")]


def water_mask(green, swir1, scl=None, erode: int = 1):
    m = nd(green, swir1) > 0
    if scl is not None:
        m &= scl == 6
    if erode:
        m = binary_erosion(m, iterations=erode)
    return m


def emit_features(spec: np.ndarray, wl) -> dict:
    r665, r667, r691 = band(spec, wl, 665), band(spec, wl, 667), band(spec, wl, 691)
    r705, r750, green = band(spec, wl, 705), band(spec, wl, 750), band(spec, wl, 560)
    base = r665 + (r750 - r665) * (705 - 665) / (750 - 665)
    ndci = float(nd(r705, r665))
    return {
        "ndci": ndci,
        "ratio_691_667": float(r691 / max(r667, 1e-6)),
        "peak_705": float(r705 - base),
        "ndti": float(nd(r665, green)),
        "bloom_class": classify_ndci(ndci),
        "calibration": "uncalibrated-relative",
    }


def classify_ndci(v: float) -> str:
    for lo, hi, name in NDCI_CLASSES:
        if lo <= v < hi:
            return name
    return "unknown"


def s2_indices(b: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    return {
        "ndci": nd(b["B05"], b["B04"]),
        "ndti": nd(b["B04"], b["B03"]),
        "mndwi": nd(b["B03"], b["B11"]),
    }
