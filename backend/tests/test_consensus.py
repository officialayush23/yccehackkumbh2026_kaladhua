"""The consensus test confirms a faint but real plume and rejects a candidate on plain background."""
import numpy as np

from spectra.science import consensus as cs


def _cand(r0, c0, h, w, pad=cs.RING_PX + 2):
    m = np.zeros((h + 2 * pad, w + 2 * pad), bool)
    m[pad:pad + h, pad:pad + w] = True
    return {"index": 0, "r0": r0 - pad, "c0": c0 - pad, "mask": m}


def test_faint_plume_confirmed_and_background_rejected():
    rng = np.random.default_rng(0)
    enh = rng.normal(0, 600, (400, 400)).astype(np.float32)   # noisy matched-filter field
    enh[100:120, 100:130] += 400                               # a plume below one noise level per pixel
    scored = cs.score_candidates(enh, [_cand(100, 100, 20, 30), _cand(300, 250, 20, 30)], k=100, seed=1)
    plume, empty = scored
    assert plume["p"] <= 0.025          # averaging over the shape reveals it
    assert empty["p"] > 0.1             # same shape on plain background is not confirmed
    lab = cs.consensus_labels(enh.shape, scored, alpha=0.025)
    assert lab.max() == 1 and lab[110, 115] == 1 and lab[310, 265] == 0
