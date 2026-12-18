"""Spectral response functions and band resampling.

Sentinel-2: the official ESA MSI spectral responses (COPE-GSEG-EOPG-TN-15-0007,
workbook "sentinel-2-spectral-response-functions-v5.xlsx" from SentiWiki, S2 documents),
one 1 nm table per platform (S2A, S2B, S2C). If the workbook is missing, a Gaussian
with the band centre and FWHM is used instead and flagged as such.

EMIT: Gaussian responses from the scene's own wavelengths and fwhm (this is how the
EMIT L2A product describes its bands).

All simulated spectra here are on the PROSAIL grid, 400-2500 nm at 1 nm.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

PROSAIL_WL = np.arange(400.0, 2501.0, 1.0)

S2_BANDS = ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12"]
# Centre / FWHM (nm) as stored in the scene meta.json (S2A values), used only for the fallback
S2_CENTRE = [442.7, 492.4, 559.8, 664.6, 704.1, 740.5, 782.8, 832.8, 864.7, 945.1, 1613.7, 2202.4]
S2_FWHM = [21, 66, 36, 31, 15, 15, 20, 106, 21, 20, 91, 175]

SRF_DIR = Path(__file__).resolve().parents[1] / "data" / "models" / "srf"
SRF_XLSX = SRF_DIR / "sentinel-2-spectral-response-functions-v5.xlsx"
SRF_URL = ("https://sentiwiki.copernicus.eu/__attachments/a_ad595cc9fa0018a4e9eb28e1e234124a751149b5933b0b8b1f6b80612eaab586/"
           "sentinel-2-spectral-response-functions-v5.xlsx")
SRF_NPZ = SRF_DIR / "s2_srf_v5.npz"


def gaussian_matrix(centres, fwhm, grid=PROSAIL_WL) -> np.ndarray:
    """(len(grid), n_bands) weights; each column sums to 1 over the grid."""
    c = np.asarray(centres, float)[None, :]
    s = np.asarray(fwhm, float)[None, :] / 2.3548
    g = np.exp(-0.5 * ((np.asarray(grid, float)[:, None] - c) / s) ** 2)
    tot = g.sum(0, keepdims=True)
    return g / np.where(tot > 0, tot, 1.0)


def _read_xlsx(path: Path) -> dict:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = {}
    for plat in ("S2A", "S2B", "S2C"):
        ws = wb[f"Spectral Responses ({plat})"]
        rows = list(ws.iter_rows(values_only=True))
        head = list(rows[0])
        keep = [i for i, h in enumerate(head) if h]
        names = [head[i] for i in keep]
        data = np.array([[float(r[i] or 0.0) for i in keep] for r in rows[1:] if r[0] is not None])
        wl = data[:, names.index("SR_WL")]
        bands = [data[:, names.index(f"{plat}_SR_AV_B{b[1:].lstrip('0')}")] for b in S2_BANDS]
        out[plat] = (wl, np.stack(bands, 1))
    return out


def load_s2_srf() -> tuple[dict, str]:
    """{platform: (len(PROSAIL_WL), 12) normalised weights}, source string."""
    if SRF_NPZ.exists():
        z = np.load(SRF_NPZ)
        return {p: z[p] for p in ("S2A", "S2B", "S2C")}, str(z["source"])
    if SRF_XLSX.exists():
        tables = _read_xlsx(SRF_XLSX)
        mats = {}
        for plat, (wl, resp) in tables.items():
            m = np.stack([np.interp(PROSAIL_WL, wl, resp[:, i], left=0, right=0) for i in range(resp.shape[1])], 1)
            m = np.clip(m, 0, None)
            mats[plat] = m / m.sum(0, keepdims=True)
        src = "ESA COPE-GSEG-EOPG-TN-15-0007 Sentinel-2 SRF workbook v5 (SentiWiki), truncated to 400-2500 nm"
        SRF_DIR.mkdir(parents=True, exist_ok=True)
        np.savez(SRF_NPZ, source=src, **mats)
        return mats, src
    g = gaussian_matrix(S2_CENTRE, S2_FWHM)
    return {p: g for p in ("S2A", "S2B", "S2C")}, "Gaussian fallback (band centre and FWHM); official SRF workbook not found"


def emit_matrix(wavelengths, fwhm, keep) -> np.ndarray:
    wl = np.asarray(wavelengths, float)[keep]
    fw = np.asarray(fwhm, float)[keep]
    return gaussian_matrix(wl, fw)


def emit_band_selection(wavelengths, good_bands, lo=405.0, hi=2450.0) -> np.ndarray:
    """Good EMIT bands whose response lies inside the PROSAIL range."""
    wl = np.asarray(wavelengths, float)
    return np.asarray(good_bands, bool) & (wl >= lo) & (wl <= hi)


def resample(spectra: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """(n, len(grid)) @ (len(grid), bands) -> (n, bands)."""
    return np.asarray(spectra, np.float64) @ matrix
