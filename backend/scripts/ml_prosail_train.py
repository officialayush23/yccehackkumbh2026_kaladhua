"""Train the hybrid PROSAIL retrieval for Sentinel-2 and EMIT.

    cd backend
    .\\.venv-ml\\Scripts\\python.exe -m scripts.ml_prosail_train            # simulate + train
    .\\.venv-ml\\Scripts\\python.exe -m scripts.ml_prosail_train --reuse    # reuse saved simulations

Steps
1. Latin-hypercube sample of PROSPECT-D + 4SAIL inputs (ml/prosail_sim.py), simulate
   400-2500 nm canopy reflectance. Separate samples for training and for testing.
2. Resample to Sentinel-2 bands with the official ESA spectral responses (each
   simulation gets the S2A, S2B or S2C response at random, since the 13 dates mix
   all three platforms) and to EMIT bands (Gaussian, scene wavelengths and fwhm).
3. Per ensemble member: its own Gaussian noise draw (3% relative + 0.003 absolute),
   then an MLP on 80% of the training set.
4. Held-out simulations: R2 / RMSE per variable, and the NDRE baseline (a linear fit
   of each variable on NDRE, the index SPECTRA uses today) on the same simulations.

Outputs: data/models/prosail_s2/ensemble.pkl, data/models/prosail_emit/ensemble.pkl,
data/models/prosail_sims.npz, and the "prosail_training" section of data/ml_eval.json.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scipy.stats import spearmanr  # noqa: E402

from ml import ML_VERSION, evalio, prosail_sim, srf  # noqa: E402
from ml.regress import TARGETS, Ensemble, features, r2, rmse  # noqa: E402
from ml.scenes import DATA, EMIT_SCENE, S2_IDX, S2_RETRIEVAL_BANDS, meta  # noqa: E402

MODELS = DATA / "models"
SIMS = MODELS / "prosail_sims.npz"


def simulate_and_resample(n_train: int, n_test: int, seed: int) -> dict:
    s2_mats, s2_src = srf.load_s2_srf()
    em = meta(EMIT_SCENE)
    keep = srf.emit_band_selection(em["wavelengths"], em["good_bands"])
    em_mat = srf.emit_matrix(em["wavelengths"], em["fwhm"], keep)
    out = {"s2_srf_source": s2_src, "emit_keep": keep}
    t0 = time.perf_counter()
    for part, n, sd in (("train", n_train, seed), ("test", n_test, seed + 1000)):
        p = prosail_sim.sample(n, seed=sd)
        print(f"simulating {part}: {n} spectra", flush=True)
        spec = prosail_sim.simulate(p)
        rng = np.random.default_rng(sd)
        plat = rng.choice(["S2A", "S2B", "S2C"], n)
        s2 = np.empty((n, 12), np.float32)
        for pl in ("S2A", "S2B", "S2C"):
            m = plat == pl
            s2[m] = srf.resample(spec[m], s2_mats[pl])
        out[f"{part}_s2"] = s2
        out[f"{part}_s2_platform"] = plat
        out[f"{part}_emit"] = srf.resample(spec, em_mat).astype(np.float32)
        for k, v in p.items():
            out[f"{part}_p_{k}"] = v
        del spec
    out["simulate_seconds"] = time.perf_counter() - t0
    return out


def nd(a, b):
    return (a - b) / (a + b)


def ndre_baseline(ndre_tr, y_tr, ndre_te, y_te) -> dict:
    """Linear fit of the variable on NDRE: what the index can say about the quantity, at best."""
    A = np.column_stack([ndre_tr, np.ones_like(ndre_tr)])
    coef, *_ = np.linalg.lstsq(A, y_tr, rcond=None)
    pred = coef[0] * ndre_te + coef[1]
    return {"r2": r2(y_te, pred), "rmse": rmse(y_te, pred), "spearman": float(spearmanr(ndre_te, y_te)[0])}


def evaluate(ens: Ensemble, X_te: np.ndarray, Y_te: np.ndarray, ndre_tr, Y_tr, ndre_te) -> dict:
    t0 = time.perf_counter()
    mu, sd = ens.predict(X_te)
    dt_pred = time.perf_counter() - t0
    res = {"predict_seconds": dt_pred, "n_test": len(X_te), "per_variable": {}}
    for j, k in enumerate(TARGETS):
        err = np.abs(mu[:, j] - Y_te[:, j])
        res["per_variable"][k] = {
            "units": prosail_sim.TARGET_UNITS[k],
            "model": {"r2": r2(Y_te[:, j], mu[:, j]), "rmse": rmse(Y_te[:, j], mu[:, j]),
                      "nrmse_of_range": rmse(Y_te[:, j], mu[:, j]) / float(np.ptp(Y_te[:, j])),
                      "bias": float(np.mean(mu[:, j] - Y_te[:, j]))},
            "ensemble_sd": {"median": float(np.median(sd[:, j])),
                            "share_abs_err_below_sd": float(np.mean(err <= sd[:, j])),
                            "spearman_sd_vs_abs_err": float(spearmanr(sd[:, j], err)[0])},
            "ndre_linear_baseline": ndre_baseline(ndre_tr, Y_tr[:, j], ndre_te, Y_te[:, j]),
        }
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n-train", type=int, default=40000)
    ap.add_argument("--n-test", type=int, default=8000)
    ap.add_argument("--members", type=int, default=5)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--reuse", action="store_true", help="reuse data/models/prosail_sims.npz")
    args = ap.parse_args()
    t_all = time.perf_counter()

    if args.reuse and SIMS.exists():
        z = np.load(SIMS, allow_pickle=False)
        sims = {k: z[k] for k in z.files}
        sims["s2_srf_source"] = str(sims["s2_srf_source"])
        print(f"reusing {SIMS}")
    else:
        sims = simulate_and_resample(args.n_train, args.n_test, args.seed)
        MODELS.mkdir(parents=True, exist_ok=True)
        np.savez(SIMS, **sims)
    sim_seconds = float(sims.get("simulate_seconds", np.nan))

    def P(part):
        return {k[len(part) + 3:]: sims[k] for k in sims if k.startswith(f"{part}_p_")}

    p_tr, p_te = P("train"), P("test")
    T_tr, T_te = prosail_sim.targets(p_tr), prosail_sim.targets(p_te)
    Y_tr = np.column_stack([T_tr[k] for k in TARGETS])
    Y_te = np.column_stack([T_te[k] for k in TARGETS])
    test_noise = prosail_sim.add_noise
    report = {"method": "hybrid PROSAIL retrieval (PROSPECT-D + 4SAIL simulations, MLP ensemble)",
              "model_version": ML_VERSION, "prosail_package": importlib.metadata.version("prosail"),
              "sklearn": importlib.metadata.version("scikit-learn"),
              "n_train": int(len(Y_tr)), "n_test": int(len(Y_te)), "n_members": args.members,
              "sampling": "Latin hypercube (scipy.stats.qmc), separate draws for train and test",
              "ranges": {k: {"low": v[0], "high": v[1], "units": v[2]} for k, v in prosail_sim.RANGES.items()},
              "cbrown_distribution": "low + u^2 * (high - low)", "noise": prosail_sim.NOISE,
              "s2_srf": sims["s2_srf_source"], "emit_srf": "Gaussian from scene wavelengths and fwhm",
              "simulate_seconds": sim_seconds, "targets": prosail_sim.TARGET_UNITS}

    # ---- Sentinel-2 ----
    bidx = [S2_IDX[b] for b in S2_RETRIEVAL_BANDS]
    s2_tr, s2_te = sims["train_s2"], sims["test_s2"]
    Xs = [features(test_noise(s2_tr, seed=100 + k)[:, bidx], p_tr["tts"]) for k in range(args.members)]
    s2_te_noisy = test_noise(s2_te, seed=999)
    X_te = features(s2_te_noisy[:, bidx], p_te["tts"])
    print("training Sentinel-2 ensemble", flush=True)
    t0 = time.perf_counter()
    ens = Ensemble("Sentinel-2", S2_RETRIEVAL_BANDS).fit(Xs, Y_tr, hidden=(64, 64, 32), seed=args.seed)
    s2_fit = time.perf_counter() - t0
    s2_ndre = lambda a: nd(a[:, S2_IDX["B07"]], a[:, S2_IDX["B05"]])  # noqa: E731  same pair as the evaluation harness
    ndre_tr = s2_ndre(test_noise(s2_tr, seed=100))
    ens.info.update({"inputs": S2_RETRIEVAL_BANDS + ["cos(sun zenith)"], "srf": sims["s2_srf_source"]})
    ens.save(MODELS / "prosail_s2" / "ensemble.pkl")
    s2_eval = evaluate(ens, X_te, Y_te, ndre_tr, Y_tr, s2_ndre(s2_te_noisy))
    s2_eval.update({"fit_seconds": s2_fit, "inputs": ens.info["inputs"], "members": ens.info,
                    "ndre_definition": "(B07 - B05) / (B07 + B05), the 790/720 nm pair used by spectra/evaluation.py"})
    report["sentinel2"] = s2_eval
    del Xs

    # ---- EMIT ----
    em = meta(EMIT_SCENE)
    keep = np.asarray(sims["emit_keep"], bool)
    wl_keep = np.asarray(em["wavelengths"])[keep]
    em_tr, em_te = sims["train_emit"], sims["test_emit"]
    Xe = [features(test_noise(em_tr, seed=200 + k), p_tr["tts"]) for k in range(args.members)]
    em_te_noisy = test_noise(em_te, seed=998)
    Xe_te = features(em_te_noisy, p_te["tts"])
    print(f"training EMIT ensemble on {keep.sum()} bands", flush=True)
    t0 = time.perf_counter()
    ens_e = Ensemble("EMIT", [float(w) for w in wl_keep]).fit(Xe, Y_tr, hidden=(64, 64, 32), pca=20, seed=args.seed)
    em_fit = time.perf_counter() - t0
    i790, i720 = int(np.argmin(np.abs(wl_keep - 790))), int(np.argmin(np.abs(wl_keep - 720)))
    em_ndre = lambda a: nd(a[:, i790], a[:, i720])  # noqa: E731
    ens_e.info.update({"inputs": f"{int(keep.sum())} good EMIT bands 405-2450 nm + cos(sun zenith), PCA 20",
                       "band_mask_from": EMIT_SCENE})
    ens_e.save(MODELS / "prosail_emit" / "ensemble.pkl")
    em_eval = evaluate(ens_e, Xe_te, Y_te, em_ndre(test_noise(em_tr, seed=200)), Y_tr, em_ndre(em_te_noisy))
    em_eval.update({"fit_seconds": em_fit, "inputs": ens_e.info["inputs"], "members": ens_e.info,
                    "ndre_definition": "R(790) vs R(720) nearest EMIT bands"})
    report["emit"] = em_eval
    report["total_seconds"] = time.perf_counter() - t_all
    evalio.update("prosail_training", report)
    for sensor in ("sentinel2", "emit"):
        print(sensor)
        for k, v in report[sensor]["per_variable"].items():
            print(f"  {k:4s} model R2 {v['model']['r2']:.3f} RMSE {v['model']['rmse']:.4g} | NDRE-linear R2 {v['ndre_linear_baseline']['r2']:.3f}")
    print(json.dumps({"total_seconds": round(report["total_seconds"], 1)}))


if __name__ == "__main__":
    main()
