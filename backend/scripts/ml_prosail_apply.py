"""Apply the trained PROSAIL retrieval to every Nagpur Sentinel-2 date and the EMIT scene.

    cd backend
    .\\.venv-ml\\Scripts\\python.exe -m scripts.ml_prosail_apply

Writes into each scene folder (float32, NaN where masked):
    cab.npy  leaf chlorophyll a+b, ug/cm2        cab_sd.npy
    ccc.npy  canopy chlorophyll content, g/m2    ccc_sd.npy
    cw.npy   leaf equivalent water thickness, cm cw_sd.npy
    lai.npy  leaf area index, m2/m2              lai_sd.npy
Mask: Sentinel-2 keeps SCL 4 (vegetation) and 5 (bare soil) only. EMIT (no SCL in the
store) keeps finite, non-water (MNDWI <= 0), non-bright (blue <= 0.25) pixels.

Validation written to the "prosail_apply" section of data/ml_eval.json:
  (b) Spearman of Cab / CCC against NDRE on vegetated pixels (NDVI > 0.3), and
      plausibility (percentiles, share at the edge of the training range, share of
      pixels whose reflectance is outside the simulated range);
  (c) the confounder test of spectra/evaluation.py: how often a "low chlorophyll"
      flag fires on WorldCover non-cropland. WorldCover is used only to grade.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scipy.stats import spearmanr  # noqa: E402

from ml import ML_VERSION, evalio, srf  # noqa: E402
from ml.regress import TARGETS, Ensemble, features  # noqa: E402
from ml.scenes import (DATA, EMIT_SCENE, S2_IDX, S2_RETRIEVAL_BANDS, SCENES, emit_land_mask, meta,  # noqa: E402
                       nagpur_s2_scenes, s2_land_mask, scene_sun_zenith)

MODELS = DATA / "models"
WC = {10: "tree", 20: "shrub", 30: "grass", 40: "cropland", 50: "built_up", 60: "bare", 70: "snow", 80: "water", 90: "wetland",
      95: "mangrove", 100: "moss"}
LOW_CAB = 25.0  # ug/cm2: physical "low leaf chlorophyll" threshold (healthy green crops are mostly 35-60)
MIN_LAI = 0.5   # a canopy is present according to the model itself


def nd(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        return (a - b) / (a + b)


def retrieve(ens: Ensemble, refl: np.ndarray, valid: np.ndarray, tts: float, rows_per_chunk: int = 128):
    """refl (rows, cols, bands) array or memmap of the model's input bands."""
    H, W = valid.shape
    out = {k: np.full((H, W), np.nan, np.float32) for k in TARGETS}
    sd = {k: np.full((H, W), np.nan, np.float32) for k in TARGETS}
    for r0 in range(0, H, rows_per_chunk):
        v = valid[r0:r0 + rows_per_chunk]
        if not v.any():
            continue
        blk = np.asarray(refl[r0:r0 + rows_per_chunk], np.float32)[v]
        mu, s = ens.predict(features(blk, tts))
        for j, k in enumerate(TARGETS):
            out[k][r0:r0 + rows_per_chunk][v] = mu[:, j]
            sd[k][r0:r0 + rows_per_chunk][v] = s[:, j]
    return out, sd


def outside_sim_range(refl_valid: np.ndarray, sims: np.ndarray) -> float:
    lo, hi = np.percentile(sims, 0.1, 0), np.percentile(sims, 99.9, 0)
    return float(np.mean(np.any((refl_valid < lo) | (refl_valid > hi), axis=1)))


def plausibility(out: dict, ens: Ensemble, valid: np.ndarray) -> dict:
    res = {}
    for j, k in enumerate(TARGETS):
        v = out[k][valid]
        v = v[np.isfinite(v)]
        if not v.size:
            continue
        rng = ens.y_hi[j] - ens.y_lo[j]
        res[k] = {"p1": np.percentile(v, 1), "p5": np.percentile(v, 5), "p50": np.median(v), "p95": np.percentile(v, 95),
                  "p99": np.percentile(v, 99),
                  "share_at_training_edge": float(np.mean((v <= ens.y_lo[j] + 0.01 * rng) | (v >= ens.y_hi[j] - 0.01 * rng)))}
    return res


def fp_table(flag: np.ndarray, wc: np.ndarray) -> dict:
    truth = wc == 40
    wrong = flag & ~truth
    by = {WC[c]: int((wrong & (wc == c)).sum()) for c in np.unique(wc) if c in WC and c != 40 and (wc == c).any()}
    on = int((flag & truth).sum())
    n = int(flag.sum())
    return {"flagged": n, "false_positives_non_cropland": int(wrong.sum()), "on_cropland": on,
            "precision": round(on / n, 4) if n else None, "fp_by_class": by}


def confounders(ndre, ndvi, out, valid, wc, active=None) -> dict:
    """Same structure as spectra/evaluation.py confounders_agriculture, with model flags added."""
    canopy_idx = valid & (ndvi > 0.3)
    canopy_mod = valid & (out["lai"] >= MIN_LAI)
    naive = ndre < np.nanpercentile(ndre, 10)
    idx_masked = canopy_idx & (ndre < np.nanpercentile(ndre[canopy_idx], 10))
    ccc_cut = np.nanpercentile(out["ccc"][canopy_mod], 10)
    mod_pct = canopy_mod & (out["ccc"] < ccc_cut)
    mod_phys = canopy_mod & (out["cab"] < LOW_CAB)
    # Same population and same flag rate as the index row, so precision compares directly
    mod_same = canopy_idx & (out["ccc"] < np.nanpercentile(out["ccc"][canopy_idx], 10))
    cab_same = canopy_idx & (out["cab"] < np.nanpercentile(out["cab"][canopy_idx], 10))
    rows = {
        "naive: NDRE below scene p10, no masking": naive,
        "index + masks: SCL 4/5, NDVI > 0.3, NDRE below canopy p10": idx_masked,
        "model, same pixels as index row: SCL 4/5, NDVI > 0.3, CCC below canopy p10": mod_same,
        "model, same pixels as index row: SCL 4/5, NDVI > 0.3, Cab (leaf) below canopy p10": cab_same,
        "model + masks: SCL 4/5, LAI >= 0.5, CCC below canopy p10": mod_pct,
        f"model + masks: SCL 4/5, LAI >= 0.5, Cab < {LOW_CAB:g} ug/cm2 (physical threshold)": mod_phys,
    }
    if active is not None:
        rows["index + masks + multi-date differencing (temporal.activity)"] = idx_masked & active
        rows["model, same pixels as index row, + multi-date differencing"] = mod_same & active
        rows["model Cab (leaf) p10, same pixels as index row, + multi-date differencing"] = cab_same & active
        rows["model CCC p10 + masks + multi-date differencing"] = mod_pct & active
        rows[f"model Cab < {LOW_CAB:g} + masks + multi-date differencing"] = mod_phys & active
    return {"ccc_p10_cut_g_m2": ccc_cut, "rows": {k: fp_table(v, wc) for k, v in rows.items()}}


def validate(out, sd, valid, ndre, ndvi) -> dict:
    veg = valid & (ndvi > 0.3) & np.isfinite(ndre)
    res = {"n_valid": int(valid.sum()), "n_vegetated_ndvi_gt_0_3": int(veg.sum())}
    if veg.sum() > 100:
        for k in ("cab", "ccc", "lai"):
            res[f"spearman_{k}_vs_ndre"] = float(spearmanr(out[k][veg], ndre[veg])[0])
        res["spearman_lai_vs_ndvi"] = float(spearmanr(out["lai"][veg], ndvi[veg])[0])
        res["median_relative_sd"] = {k: float(np.nanmedian(sd[k][veg] / np.maximum(out[k][veg], 1e-6))) for k in TARGETS}
    return res


def save(root: Path, out: dict, sd: dict):
    for k in TARGETS:
        np.save(root / f"{k}.npy", out[k].astype(np.float32))
        np.save(root / f"{k}_sd.npy", sd[k].astype(np.float32))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-temporal", action="store_true", help="skip the multi-date differencing rows")
    args = ap.parse_args()
    t_all = time.perf_counter()
    ens = Ensemble.load(MODELS / "prosail_s2" / "ensemble.pkl")
    sims = np.load(MODELS / "prosail_sims.npz")
    bidx = [S2_IDX[b] for b in S2_RETRIEVAL_BANDS]
    sims_s2 = sims["test_s2"][:, bidx]
    ids = nagpur_s2_scenes()

    active = None
    if not args.no_temporal and len(ids) >= 3:
        try:  # the engine's own multi-date rule, read-only
            from spectra.science import temporal

            active = np.asarray(temporal.activity(tuple(ids))["active"], bool)
        except Exception as e:  # noqa: BLE001
            print("multi-date differencing unavailable:", e)

    per_scene, totals = [], {}
    for sid in ids:
        t0 = time.perf_counter()
        root = SCENES / sid
        cube = np.load(root / "cube.npy", mmap_mode="r")
        scl = np.load(root / "scl.npy")
        wc = np.load(root / "worldcover.npy") if (root / "worldcover.npy").exists() else None
        tts = scene_sun_zenith(sid)
        sub = np.asarray(cube[:, :, bidx], np.float32)
        valid = s2_land_mask(scl, sub)
        out, sd = retrieve(ens, sub, valid, tts)
        save(root, out, sd)
        t_ret = time.perf_counter() - t0
        b = lambda name: np.asarray(cube[:, :, S2_IDX[name]], np.float32)  # noqa: E731
        ndre, ndvi = nd(b("B07"), b("B05")), nd(b("B08"), b("B04"))
        rec = {"scene": sid, "date": meta(sid)["acquired"][:10], "sun_zenith_deg": tts, "seconds": t_ret,
               "share_scl_kept": float(valid.mean()),
               "share_valid_outside_simulated_reflectance": outside_sim_range(sub[valid], sims_s2) if valid.any() else None,
               "validation": validate(out, sd, valid, ndre, ndvi), "plausibility": plausibility(out, ens, valid),
               "plausibility_vegetated_ndvi_gt_0_3": plausibility(out, ens, valid & (ndvi > 0.3))}
        if wc is not None:
            rec["confounders"] = confounders(ndre, ndvi, out, valid, wc, active)
            for k, v in rec["confounders"]["rows"].items():
                t = totals.setdefault(k, {"flagged": 0, "false_positives_non_cropland": 0, "on_cropland": 0})
                for f in t:
                    t[f] += v[f]
        per_scene.append(rec)
        v = rec["validation"]
        print(f"{rec['date']} tts {tts:.1f} valid {valid.mean():.2f} rho(Cab,NDRE) {v.get('spearman_cab_vs_ndre', float('nan')):.3f} "
              f"rho(CCC,NDRE) {v.get('spearman_ccc_vs_ndre', float('nan')):.3f} {t_ret:.1f} s", flush=True)
        del sub, out, sd, cube

    for t in totals.values():
        t["precision"] = round(t["on_cropland"] / t["flagged"], 4) if t["flagged"] else None

    # ---- EMIT ----
    emit = None
    if (SCENES / EMIT_SCENE / "cube.npy").exists():
        t0 = time.perf_counter()
        ens_e = Ensemble.load(MODELS / "prosail_emit" / "ensemble.pkl")
        root = SCENES / EMIT_SCENE
        m = meta(EMIT_SCENE)
        keep = srf.emit_band_selection(m["wavelengths"], m["good_bands"])
        if int(keep.sum()) != len(ens_e.bands):
            raise SystemExit("EMIT band selection differs from the trained model")
        cube = np.load(root / "cube.npy", mmap_mode="r")
        full = np.asarray(cube, np.float32)
        valid = emit_land_mask(full, m["wavelengths"]) & np.all(np.isfinite(full[..., keep]), axis=-1)
        sub = full[..., keep]
        tts = scene_sun_zenith(EMIT_SCENE)
        out, sd = retrieve(ens_e, sub, valid, tts, rows_per_chunk=64)
        save(root, out, sd)
        wl = np.asarray(m["wavelengths"])
        g = lambda nm: full[..., int(np.argmin(np.abs(wl - nm)))]  # noqa: E731
        ndre, ndvi = nd(g(790), g(720)), nd(g(860), g(665))
        wc = np.load(root / "worldcover.npy") if (root / "worldcover.npy").exists() else None
        emit = {"scene": EMIT_SCENE, "date": "2025-12-18", "sun_zenith_deg": tts, "seconds": time.perf_counter() - t0,
                "share_kept": float(valid.mean()),
                "share_valid_outside_simulated_reflectance": outside_sim_range(sub[valid], sims["test_emit"]),
                "mask": "finite, MNDWI <= 0, blue(470) <= 0.25 (no SCL for EMIT in the store)",
                "validation": validate(out, sd, valid, ndre, ndvi), "plausibility": plausibility(out, ens_e, valid),
                "plausibility_vegetated_ndvi_gt_0_3": plausibility(out, ens_e, valid & (ndvi > 0.3))}
        if wc is not None:
            emit["confounders"] = confounders(ndre, ndvi, out, valid, wc)
        print(f"EMIT tts {tts:.1f} valid {valid.mean():.2f} rho(Cab,NDRE) {emit['validation'].get('spearman_cab_vs_ndre', float('nan')):.3f} "
              f"rho(CCC,NDRE) {emit['validation'].get('spearman_ccc_vs_ndre', float('nan')):.3f}", flush=True)

    evalio.update("prosail_apply", {
        "method": "hybrid PROSAIL retrieval applied per pixel", "model_version": ML_VERSION,
        "inputs_s2": S2_RETRIEVAL_BANDS, "mask_s2": "SCL in (4 vegetation, 5 bare soil), finite positive reflectance",
        "ndre_definition": "(B07 - B05) / (B07 + B05), as in spectra/evaluation.py",
        "low_chlorophyll_flags": {"percentile": "CCC below p10 of model-canopy pixels (LAI >= 0.5)",
                                  "physical": f"Cab < {LOW_CAB} ug/cm2 with LAI >= {MIN_LAI}"},
        "multi_date_differencing": active is not None, "dates": [r["date"] for r in per_scene],
        "per_scene": per_scene, "confounder_totals_all_dates": totals, "emit": emit,
        "total_seconds": time.perf_counter() - t_all,
        "worldcover_note": "WorldCover 2021 is only the grading truth (class 40 = cropland); no step reads it."})
    print("confounder totals (all dates):")
    for k, t in totals.items():
        print(f"  {t['false_positives_non_cropland']:>8} FP / {t['flagged']:>8} flagged  prec {t['precision']}  {k}")
    print(f"total {time.perf_counter() - t_all:.1f} s")


if __name__ == "__main__":
    main()
