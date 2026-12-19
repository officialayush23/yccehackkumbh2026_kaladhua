"""Per-pixel confounder classification for reflectance spectra.

Order of precedence: product quality mask (EMIT L2A MASK / S2 SCL) first, then
physically motivated spectral tests. Every decision returns its reason so the UI
can show *why* a pixel was rejected, not just a colour.
"""
from __future__ import annotations

import numpy as np

from .spectral import band, mean_band, nd

Q_CLOUD, Q_CIRRUS, Q_WATER, Q_DILATED, Q_AGG, Q_SHADOW, Q_SNOW, Q_NODATA = 1, 2, 4, 8, 16, 32, 64, 128

CLASSES = ["nodata", "cloud", "cirrus", "shadow", "water", "vegetation", "bare_soil", "bright_builtup", "other"]


def classify(spec: np.ndarray, wl, qflag: int | None = None) -> dict:
    """Classify one reflectance spectrum. Returns {class, reasons[], features{}}."""
    if not np.isfinite(spec).any():
        return {"class": "nodata", "reasons": ["no valid bands"], "features": {}}

    blue, green, red = band(spec, wl, 470), band(spec, wl, 560), band(spec, wl, 665)
    nir, swir1, swir2 = band(spec, wl, 860), band(spec, wl, 1610), band(spec, wl, 2200)
    vis = mean_band(spec, wl, 450, 680)
    f = {
        "ndvi": float(nd(nir, red)),
        "ndwi": float(nd(green, nir)),
        "mndwi": float(nd(green, swir1)),
        "ndbi": float(nd(swir1, nir)),
        "vis_brightness": float(vis),
        "whiteness": float(np.nanstd([blue, green, red]) / max(vis, 1e-6)),
        "swir_ratio": float(swir2 / max(swir1, 1e-6)),
    }
    reasons: list[str] = []

    if qflag and qflag & (Q_CLOUD | Q_DILATED | Q_CIRRUS | Q_SHADOW):
        # A mask wins: nothing under it is scored. Say what the spectrum would read as without the mask,
        # and every other mask flag set on the pixel, so a mixed pixel is explained, not hidden.
        flags = [n for n, b in (("cloud", Q_CLOUD | Q_DILATED), ("cirrus", Q_CIRRUS), ("shadow", Q_SHADOW), ("water", Q_WATER)) if qflag & b]
        top = flags[0]
        under = classify(spec, wl, None)
        out = {"class": top, "reasons": [f"product {top} mask" + (" (SCL=3)" if top == "shadow" else "")], "features": f,
               "also_flagged": flags[1:], "not_scored": True,
               "underneath": {"class": under["class"], "reasons": under["reasons"],
                              "note": "what the spectrum reads as without the mask; not scored, because "
                                      + {"cloud": "cloud blocks the ground", "cirrus": "thin cloud changes every index",
                                         "shadow": "shadow darkens every band"}[top]}}
        return out

    # Cloud: bright, spectrally flat ("white") in VIS, bright in SWIR1
    if vis > 0.25 and f["whiteness"] < 0.12 and swir1 > 0.2 and f["ndvi"] < 0.3:
        reasons += [f"VIS brightness {vis:.2f}>0.25", f"whiteness {f['whiteness']:.2f}<0.12", f"SWIR1 {swir1:.2f}>0.2"]
        return {"class": "cloud", "reasons": reasons, "features": f}

    if (qflag and qflag & Q_WATER) or (f["ndwi"] > 0.1 and nir < 0.12):
        reasons.append("product water mask" if qflag and qflag & Q_WATER else f"NDWI {f['ndwi']:.2f}>0.1 and NIR<0.12")
        return {"class": "water", "reasons": reasons, "features": f}

    if vis < 0.04 and nir < 0.08:
        return {"class": "shadow", "reasons": [f"dark VIS {vis:.3f} and NIR {nir:.3f}"], "features": f}

    if f["ndvi"] > 0.3:
        return {"class": "vegetation", "reasons": [f"NDVI {f['ndvi']:.2f}>0.3"], "features": f}

    # Bright roofs: high, flat reflectance; positive NDBI; weak 2200 nm clay feature
    if vis > 0.18 and f["ndbi"] > 0 and f["whiteness"] < 0.2 and f["swir_ratio"] > 0.85:
        return {
            "class": "bright_builtup",
            "reasons": [f"VIS {vis:.2f}>0.18", f"NDBI {f['ndbi']:.2f}>0", f"no 2200nm clay dip (ratio {f['swir_ratio']:.2f})"],
            "features": f,
        }
    if f["ndbi"] > 0 and f["ndvi"] < 0.2:
        return {"class": "bare_soil", "reasons": [f"NDBI {f['ndbi']:.2f}>0", f"NDVI {f['ndvi']:.2f}<0.2"], "features": f}

    return {"class": "other", "reasons": ["no rule matched"], "features": f}


def naive_threshold_flag(spec: np.ndarray, wl, mission: str) -> bool:
    """The single-band/single-index baseline the handbook asks us to beat."""
    if mission == "agriculture":  # 'stressed' if red reflectance high
        return bool(band(spec, wl, 665) > 0.12)
    if mission == "water":  # 'bloom' if NIR elevated
        return bool(band(spec, wl, 705) > 0.08)
    if mission == "methane":  # 'methane' if 2300 nm absorption looks deep
        return bool(band(spec, wl, 2300) < 0.8 * band(spec, wl, 2150))
    raise ValueError(mission)


def is_confounder(cls: str, mission: str) -> bool:
    valid = {"agriculture": {"vegetation"}, "water": {"water"}, "methane": {"vegetation", "bare_soil", "other"}}
    return cls not in valid[mission]
