"""Score the methane consensus (MAPL proposes, SPECTRA's matched filter decides) against NASA.

The significance level is chosen on the CALIBRATION granule only, then frozen and applied to
the held-out EVALUATION granule. Results are repeated over several random seeds, because the
permutation test uses random placements.

  python -m scripts.eval_consensus --out data/methane_consensus.json

Needs, in data/ch4 and data/mapl (written by scripts/methane-validation.ps1 and mapl-run.ps1):
  EMIT_L1B_RAD_001_<granule>.spectra_ch4.npy   our matched filter on the L2B grid
  EMIT_L2B_CH4ENH_002_<granule>.tif            only for the grid
  EMIT_L2B_CH4PLM_002_<date>_*.tif            NASA's reviewed plumes (the answer key)
  MAPL_<granule>_candidates.parquet            MAPL's proposals
"""
import argparse
import glob
import json
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject
from scipy import ndimage

from spectra.science import consensus as cs

CAL = ("20260526T075740_2614605_007", "20260526T075740")
EVAL = ("20260402T045251_2609203_002", "20260402T045251")
ALPHAS = [0.025, 0.05, 0.075, 0.1, 0.15]


def load(data: Path, granule: str, plm_prefix: str):
    enh = np.load(data / "ch4" / f"EMIT_L1B_RAD_001_{granule}.spectra_ch4.npy")
    with rasterio.open(data / "ch4" / f"EMIT_L2B_CH4ENH_002_{granule}.tif") as s:
        shape, grid = s.shape, dict(transform=s.transform, crs=s.crs)
    refs = []
    for p in sorted(glob.glob(str(data / "ch4" / f"EMIT_L2B_CH4PLM_002_{plm_prefix}_*.tif"))):
        m = np.zeros(shape, np.float32)
        with rasterio.open(p) as s:
            reproject(s.read(1).astype(np.float32), m, src_transform=s.transform, src_crs=s.crs, dst_transform=grid["transform"],
                      dst_crs=grid["crs"], src_nodata=-9999, dst_nodata=0, resampling=Resampling.nearest)
        refs.append((Path(p).name, m > 0))
    cands = cs.candidates_from_mapl(str(data / "mapl" / f"MAPL_{granule}_candidates.parquet"), shape)
    return enh, refs, cands


def evaluate(shape, refs, scored, alpha, near_px=8):
    lab = cs.consensus_labels(shape, scored, alpha)
    near = [ndimage.binary_dilation(m, iterations=near_px) for _, m in refs]
    any_near = np.logical_or.reduce(near)
    n = int(lab.max())
    false = sum(1 for k in range(1, n + 1) if not any_near[lab == k].any())
    hit = sum(1 for nm in near if (lab[nm] > 0).any())
    r = hit / len(refs) if refs else 0.0
    p = (n - false) / n if n else 0.0
    return lab, {"alpha": alpha, "plumes_detected": hit, "nasa_plumes": len(refs), "components": n, "false_components": false,
                 "kept_candidates": sum(1 for c in scored if c["p"] is not None and c["p"] <= alpha),
                 "object_f1": round(2 * p * r / (p + r), 3) if p + r else 0.0}


def baselines(data: Path) -> dict:
    """Each detector alone on the same held-out scene, from the earlier validation run."""
    p = data / "methane_eval.json"
    if not p.exists():
        return {}
    ev = json.loads(p.read_text())
    m = ev.get("mapl_emit") or {}
    return {"spectra_matched_filter_alone": {"plumes_detected": ev.get("nasa_plumes_detected"), "false_components": ev.get("spectra_components_outside_nasa_plumes")},
            "mapl_alone": {"plumes_detected": m.get("plumes_detected"), "false_components": m.get("false_components")}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2])
    ap.add_argument("--out", default="data/methane_consensus.json")
    a = ap.parse_args()
    data = Path(a.data)
    t0 = time.perf_counter()
    c_enh, c_refs, c_cands = load(data, *CAL)
    e_enh, e_refs, e_cands = load(data, *EVAL)
    runs = []
    for seed in a.seeds:
        c_sc = cs.score_candidates(c_enh, c_cands, seed=seed)
        e_sc = cs.score_candidates(e_enh, e_cands, seed=seed)
        sweep = [evaluate(c_enh.shape, c_refs, c_sc, al)[1] for al in ALPHAS]
        chosen = max(sweep, key=lambda s: (s["object_f1"], -s["false_components"]))
        lab, ev = evaluate(e_enh.shape, e_refs, e_sc, chosen["alpha"])
        runs.append({"seed": seed, "calibration_sweep": sweep, "chosen_on_calibration": chosen, "evaluation": ev})
        if seed == a.seeds[0]:
            np.save(data / "mapl" / f"CONSENSUS_{EVAL[0]}_plumes.npy", lab)
    out = {
        "algo_version": cs.ALGO_VERSION,
        "method": "MAPL-EMIT proposes candidate shapes; SPECTRA's matched filter confirms one only if its mean enhancement "
                  "inside the shape beats the surrounding ring by more than the same shape does at 200 random places in the "
                  "same scene (permutation p value). The p threshold is chosen on the calibration scene, then frozen.",
        "calibration_granule": CAL[0], "evaluation_granule": EVAL[0],
        "candidates": {"calibration": len(c_cands), "evaluation": len(e_cands)},
        "runs": runs,
        "summary": {
            "evaluation_plumes_detected": [r["evaluation"]["plumes_detected"] for r in runs],
            "evaluation_false_components": [r["evaluation"]["false_components"] for r in runs],
            "nasa_plumes": len(e_refs),
            "baselines_on_evaluation": baselines(data),
        },
        "seconds": round(time.perf_counter() - t0, 1),
    }
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps(out["summary"], indent=1))


if __name__ == "__main__":
    main()
