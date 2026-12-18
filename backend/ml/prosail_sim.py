"""PROSAIL (PROSPECT-D + 4SAIL) training-set generator.

Variables are drawn with a Latin hypercube inside literature ranges (close to the
ranges of the ESA SNAP Sentinel-2 biophysical processor, Weiss & Baret, S2ToolBox
Level 2 ATBD), widened where Nagpur needs it: dark vertisol soils (low soil
brightness) and senescent canopies at harvest (brown pigments).

Sun zenith covers the Nagpur Sentinel-2 / EMIT overpasses in Oct-Dec (about 35-50
degrees); view zenith is near nadir; relative azimuth is free.
"""
from __future__ import annotations

import time

import numpy as np
from scipy.stats import qmc

RANGES = {  # name: (low, high, units)
    "n": (1.2, 2.2, "-"),
    "cab": (5.0, 80.0, "ug/cm2"),
    "car": (2.0, 20.0, "ug/cm2"),
    "cbrown": (0.0, 1.0, "-"),  # drawn as u^2 so most canopies are green
    "cw": (0.002, 0.05, "cm"),
    "cm": (0.002, 0.02, "g/cm2"),
    "ant": (0.0, 2.0, "ug/cm2"),
    "lai": (0.1, 7.0, "m2/m2"),
    "lidfa": (30.0, 70.0, "deg"),  # average leaf angle, ellipsoidal LIDF
    "hspot": (0.01, 0.5, "-"),
    "psoil": (0.0, 1.0, "-"),  # 1 = dry soil, 0 = wet soil (PROSAIL default spectra)
    "rsoil": (0.3, 1.3, "-"),  # soil brightness scaling
    "tts": (30.0, 52.0, "deg"),  # computed for the 13 dates: 32.6-49.1; EMIT 45.7
    "tto": (0.0, 10.0, "deg"),
    "psi": (0.0, 180.0, "deg"),
}
NOISE = {"multiplicative_sd": 0.03, "additive_sd": 0.003}


def sample(n: int, seed: int = 0) -> dict[str, np.ndarray]:
    names = list(RANGES)
    u = qmc.LatinHypercube(d=len(names), seed=seed).random(n)
    out = {}
    for j, k in enumerate(names):
        lo, hi, _ = RANGES[k]
        x = u[:, j] ** 2 if k == "cbrown" else u[:, j]
        out[k] = lo + x * (hi - lo)
    return out


def simulate(params: dict[str, np.ndarray], log_every: int = 5000) -> np.ndarray:
    """(n, 2101) canopy reflectance, 400-2500 nm at 1 nm."""
    import prosail

    n = len(params["cab"])
    out = np.empty((n, 2101), np.float32)
    t0 = time.perf_counter()
    for i in range(n):
        out[i] = prosail.run_prosail(
            n=params["n"][i], cab=params["cab"][i], car=params["car"][i], cbrown=params["cbrown"][i],
            cw=params["cw"][i], cm=params["cm"][i], lai=params["lai"][i], lidfa=params["lidfa"][i],
            hspot=params["hspot"][i], tts=params["tts"][i], tto=params["tto"][i], psi=params["psi"][i],
            ant=params["ant"][i], typelidf=2, psoil=params["psoil"][i], rsoil=params["rsoil"][i],
            prospect_version="D", factor="SDR")
        if log_every and (i + 1) % log_every == 0:
            print(f"  simulated {i + 1}/{n} ({time.perf_counter() - t0:.0f} s)", flush=True)
    return out


def add_noise(refl: np.ndarray, seed: int, mult=NOISE["multiplicative_sd"], add=NOISE["additive_sd"]) -> np.ndarray:
    """Per-band Gaussian noise: relative (calibration / atmospheric correction) plus absolute."""
    rng = np.random.default_rng(seed)
    noisy = refl * (1 + rng.normal(0, mult, refl.shape)) + rng.normal(0, add, refl.shape)
    return np.clip(noisy, 1e-4, 1.0).astype(np.float32)


def targets(params: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Retrieved variables. CCC in g/m2 (SNAP convention): Cab [ug/cm2] * LAI * 0.01."""
    return {
        "cab": params["cab"],
        "ccc": params["cab"] * params["lai"] * 0.01,
        "cw": params["cw"],
        "lai": params["lai"],
    }


TARGET_UNITS = {"cab": "ug/cm2", "ccc": "g/m2", "cw": "cm (g/cm2 leaf water)", "lai": "m2/m2"}
