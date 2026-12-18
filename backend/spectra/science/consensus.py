"""Methane consensus: MAPL proposes, physics decides.

MAPL-EMIT (Google Research + NASA JPL) proposes candidate plume shapes. For each one,
SPECTRA asks its own matched filter a statistical question: is the mean enhancement
inside the shape higher than in the ring of ground around it, by more than the same
shape scores when dropped at random places in the same scene?

- t statistic: (mean inside - median of the ring) / (robust spread of the ring / sqrt(n_eff)),
  with n_eff = pixels / 4 because neighbouring 60 m pixels are correlated.
- p value: share of K random placements of the same shape in the same scene whose t is at
  least as high (a permutation test), so the threshold means the same thing in every scene.
- The significance level is chosen on a calibration scene and frozen before the held-out
  scene is scored.

A plume is "confirmed" only when both hold: MAPL proposed it and our physics says p <= alpha.
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage

ALGO_VERSION = "ch4-consensus-0.1"
RING_PX = 12   # ring of background around a candidate (12 x 60 m = 720 m)
GAP_PX = 3     # gap between the candidate and its ring, so plume edges do not leak into the background
K_NULL = 200   # random placements per candidate


def candidates_from_mapl(parquet_path: str, shape: tuple[int, int], pad: int = RING_PX + 2) -> list[dict]:
    """MAPL's candidate polygons (pixel coordinates on the ortho grid), as small crops."""
    import pyarrow.parquet as pq
    import shapely.wkt
    from rasterio import features
    from rasterio.transform import Affine

    out = []
    for i, r in enumerate(pq.read_table(parquet_path).to_pylist()):
        lab = np.zeros(shape, np.uint8)
        features.rasterize([(shapely.wkt.loads(r["geometry_px"]), 1)], out=lab, transform=Affine.identity())
        rr, cc = np.nonzero(lab)
        if rr.size < 4:
            continue
        r0, c0 = max(0, rr.min() - pad), max(0, cc.min() - pad)
        out.append({"index": i, "r0": int(r0), "c0": int(c0), "mask": lab[r0: rr.max() + pad + 1, c0: cc.max() + pad + 1] > 0})
    return out


def t_stat(enh: np.ndarray, r0: int, c0: int, m: np.ndarray) -> float | None:
    h, w = m.shape
    if r0 < 0 or c0 < 0 or r0 + h > enh.shape[0] or c0 + w > enh.shape[1]:
        return None
    o = enh[r0: r0 + h, c0: c0 + w]
    ring = ndimage.binary_dilation(m, iterations=RING_PX) & ~ndimage.binary_dilation(m, iterations=GAP_PX)
    a, b = o[m], o[ring]
    a, b = a[np.isfinite(a)], b[np.isfinite(b)]
    if a.size < 0.8 * m.sum() or b.size < 20:
        return None
    med = np.median(b)
    mad = 1.4826 * np.median(np.abs(b - med))
    if not mad:
        return None
    return float((np.mean(a) - med) / (mad / np.sqrt(max(1.0, a.size / 4.0))))


def score_candidates(enh: np.ndarray, cands: list[dict], k: int = K_NULL, seed: int = 0) -> list[dict]:
    """t and permutation p value for every candidate."""
    rng = np.random.default_rng(seed)
    out = []
    for c in cands:
        m = c["mask"]
        t = t_stat(enh, c["r0"], c["c0"], m)
        if t is None:
            out.append({**c, "t": None, "p": None})
            continue
        null, tries = [], 0
        while len(null) < k and tries < k * 6:
            tries += 1
            x = t_stat(enh, int(rng.integers(0, enh.shape[0] - m.shape[0])), int(rng.integers(0, enh.shape[1] - m.shape[1])), m)
            if x is not None:
                null.append(x)
        p = (1 + sum(1 for x in null if x >= t)) / (1 + len(null)) if null else 1.0
        out.append({**c, "t": round(t, 2), "p": round(p, 4)})
    return out


def consensus_labels(shape: tuple[int, int], scored: list[dict], alpha: float) -> np.ndarray:
    """Confirmed candidates merged into plumes: 0 = background, k = k-th confirmed plume."""
    u = np.zeros(shape, bool)
    for c in scored:
        if c["p"] is not None and c["p"] <= alpha:
            m = c["mask"]
            u[c["r0"]: c["r0"] + m.shape[0], c["c0"]: c["c0"] + m.shape[1]] |= m
    lab, _ = ndimage.label(u)
    return lab.astype(np.int16)
