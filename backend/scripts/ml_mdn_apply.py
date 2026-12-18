"""Apply the pretrained MDN (Pahlevan et al. 2020) to water pixels of every Nagpur Sentinel-2 date.

    cd backend
    .\\.venv-ml\\Scripts\\python.exe -m scripts.ml_mdn_apply

Pretrained, NOT validated locally: there is no in-situ chl-a or TSS for Nagpur here.

Per scene folder (float32, NaN off water):
    chla_mdn.npy           chl-a, mg/m3, chl-only MDN (median of 10 bagged rounds)
    chla_mdn_sd_log10.npy  spread of the 10 rounds, log10 units
    tss_mdn.npy            total suspended solids, g/m3, joint chl/TSS/CDOM MDN
Input: Rrs = rho / pi from Sentinel-2 L2A B01-B07 (443-783 nm). No glint or adjacency
correction (Sen2Cor does not do them over water).
Water mask: spectra.science.water.water_mask (MNDWI > 0, SCL 6, eroded 1 px), read-only.

Validation ("mdn_apply" section of data/ml_eval.json): distribution per named lake and
date, Spearman of MDN chl-a against NDCI over water pixels per date, temporal
stability of lake medians, and agreement between the two pretrained MDN models.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scipy import ndimage  # noqa: E402
from scipy.stats import spearmanr  # noqa: E402

from ml import ML_VERSION, evalio, mdn  # noqa: E402
from ml.scenes import S2_IDX, SCENES, meta, nagpur_s2_scenes  # noqa: E402
from spectra.science.water import water_mask  # noqa: E402

LAKE_SEARCH_PX = 35  # 700 m at 20 m, the same radius spectra/answers.py uses to name a water body
PUBLISHED = {
    "source": "Pahlevan et al. 2020, Remote Sensing of Environment 240, 111604 (abstract, NOAA repository copy)",
    "training_data": "2943 co-located in-situ chl-a and hyperspectral Rrs samples resampled to MSI and OLCI; chl-a 0.2-1209 mg/m3, mean 21.7",
    "reported": ("on a two-thirds held-out in-situ set, mean absolute log error and log bias reduced by 40-60% and RMSLE and "
                 "median absolute percentage error improved two- to three-fold against state-of-the-art algorithms; with satellite "
                 "matchups (n < 800, SeaDAS / POLYMER / ACOLITE) the model was the most accurate but sensitive to Rrs uncertainty"),
    "absolute_error_numbers": "not quoted here: not read from the paper body",
}


def nd(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        return (a - b) / (a + b)


def lake_pixels(scene_id: str) -> list[dict]:
    from pyproj import Transformer

    from spectra.answers import LAKES  # names and coordinates only

    m = meta(scene_id)
    tr = Transformer.from_crs("EPSG:4326", m["crs"], always_xy=True)
    x0, dx, _, y0, _, dy = m["geotransform"]
    out = []
    for L in LAKES:
        x, y = tr.transform(L["lon"], L["lat"])
        out.append({"name": L["name"], "row": int((y - y0) // dy), "col": int((x - x0) // dx)})
    return out


def lake_component(water: np.ndarray, row: int, col: int) -> np.ndarray | None:
    lab, n = ndimage.label(water)
    if not n:
        return None
    r0, r1 = max(0, row - LAKE_SEARCH_PX), row + LAKE_SEARCH_PX + 1
    c0, c1 = max(0, col - LAKE_SEARCH_PX), col + LAKE_SEARCH_PX + 1
    win = lab[r0:r1, c0:c1]
    if not (win > 0).any():
        return None
    rr, cc = np.nonzero(win > 0)
    d = (rr + r0 - row) ** 2 + (cc + c0 - col) ** 2
    k = win[rr[d.argmin()], cc[d.argmin()]]
    return lab == k


def stats(v: np.ndarray) -> dict:
    v = v[np.isfinite(v)]
    if not v.size:
        return {"n": 0}
    return {"n": int(v.size), "p10": np.percentile(v, 10), "median": np.median(v), "p90": np.percentile(v, 90)}


def main():
    t_all = time.perf_counter()
    ids = nagpur_s2_scenes()
    lakes = lake_pixels(ids[0])
    per_scene, lake_series = [], {L["name"]: [] for L in lakes}
    prev = None
    for sid in ids:
        t0 = time.perf_counter()
        root = SCENES / sid
        cube = np.load(root / "cube.npy", mmap_mode="r")
        scl = np.load(root / "scl.npy")
        b = lambda name: np.asarray(cube[:, :, S2_IDX[name]], np.float32)  # noqa: E731
        water = water_mask(b("B03"), b("B11"), scl=scl, erode=1)
        rho = np.asarray(cube[:, :, [S2_IDX[x] for x in mdn.MSI_BANDS]], np.float32)
        ok = water & np.all(np.isfinite(rho), -1) & np.all(rho > 0, -1)
        rrs = mdn.rho_to_rrs(rho[ok])
        shape = water.shape
        chl = np.full(shape, np.nan, np.float32)
        chl_sd = np.full(shape, np.nan, np.float32)
        tss = np.full(shape, np.nan, np.float32)
        chl_multi = np.full(shape, np.nan, np.float32)
        if ok.any():
            a = mdn.predict(rrs, "chl")
            m = mdn.predict(rrs, "multi")
            chl[ok], chl_sd[ok] = a["chl"], a["chl_log10_sd"]
            tss[ok], chl_multi[ok] = m["tss"], m["chl"]
        np.save(root / "chla_mdn.npy", chl)
        np.save(root / "chla_mdn_sd_log10.npy", chl_sd)
        np.save(root / "tss_mdn.npy", tss)
        secs = time.perf_counter() - t0
        ndci = nd(b("B05"), b("B04"))
        rec = {"scene": sid, "date": meta(sid)["acquired"][:10], "seconds": secs,
               "water_pixels_mask": int(water.sum()), "water_pixels_scored": int(ok.sum()),
               "dropped_nonpositive_rrs": int((water & ~ok).sum()),
               "chla_all_water_mg_m3": stats(chl[ok]), "tss_all_water_g_m3": stats(tss[ok]),
               "chla_round_spread_log10_median": float(np.median(chl_sd[ok])) if ok.any() else None}
        if ok.sum() > 30:
            rec["spearman_chla_vs_ndci"] = float(spearmanr(chl[ok], ndci[ok])[0])
            rec["spearman_chla_vs_chl_from_joint_model"] = float(spearmanr(chl[ok], chl_multi[ok])[0])
            rec["median_ratio_joint_over_chl_model"] = float(np.median(chl_multi[ok] / chl[ok]))
            rec["spearman_tss_vs_ndti"] = float(spearmanr(tss[ok], nd(b("B04"), b("B03"))[ok])[0])
        if prev is not None:
            both = ok & prev[0]
            if both.sum() > 30:
                rec["pixel_spearman_vs_previous_date"] = {"previous": prev[1], "n": int(both.sum()),
                                                          "rho": float(spearmanr(chl[both], prev[2][both])[0])}
        prev = (ok, rec["date"], chl)
        rec["lakes"] = {}
        for L in lakes:
            comp = lake_component(ok, L["row"], L["col"])
            if comp is None:
                rec["lakes"][L["name"]] = {"n": 0}
                continue
            s = {"chla_mg_m3": stats(chl[comp]), "tss_g_m3": stats(tss[comp]), "ndci_median": float(np.nanmedian(ndci[comp]))}
            rec["lakes"][L["name"]] = s
            lake_series[L["name"]].append({"date": rec["date"], "chla_median": s["chla_mg_m3"].get("median"),
                                           "tss_median": s["tss_g_m3"].get("median"), "ndci_median": s["ndci_median"],
                                           "n": s["chla_mg_m3"]["n"]})
        per_scene.append(rec)
        print(f"{rec['date']} water {int(ok.sum()):5d} chl median {rec['chla_all_water_mg_m3'].get('median', float('nan')):7.2f} "
              f"rho(chl,NDCI) {rec.get('spearman_chla_vs_ndci', float('nan')):.3f} {secs:.1f} s", flush=True)

    stability = {}
    for name, ser in lake_series.items():
        v = np.array([s["chla_median"] for s in ser if s["chla_median"] is not None and s["n"] >= 10], float)
        n = np.array([s["ndci_median"] for s in ser if s["chla_median"] is not None and s["n"] >= 10], float)
        if v.size >= 3:
            lg = np.log10(v)
            stability[name] = {"dates": int(v.size), "median_of_medians": np.median(v), "min": v.min(), "max": v.max(),
                               "cv": float(v.std() / v.mean()),
                               "median_abs_change_log10_between_dates": float(np.median(np.abs(np.diff(lg)))),
                               "spearman_lake_median_chla_vs_ndci_over_dates": float(spearmanr(v, n)[0])}
    evalio.update("mdn_apply", {
        "method": "Mixture Density Network, pretrained (Pahlevan et al. 2020), MSI", "status": "pretrained, not validated locally",
        "package": "MDN 2.0.1 (github.com/BrandonSmithJ/MDN), TensorFlow 2.15 with compatibility shims (ml/mdn.py)",
        "model_version": ML_VERSION, "weights": {"chl": mdn.CHL_UID, "chl_tss_cdom": mdn.MULTI_UID},
        "inputs": dict(zip(mdn.MSI_BANDS, mdn.MSI_WAVELENGTHS)), "input_units": "Rrs, 1/sr, = L2A rho / pi",
        "limitations": ["no sun-glint, sky-glint or adjacency correction; Sen2Cor reflectance over small urban lakes",
                        "B01 (443 nm) is a 60 m band resampled to 20 m",
                        "no Nagpur in-situ chl-a or TSS: numbers are model output, not measurements"],
        "water_mask": "spectra.science.water.water_mask(B03, B11, scl, erode=1)",
        "published_accuracy": PUBLISHED, "dates": [r["date"] for r in per_scene], "per_scene": per_scene,
        "lake_series": lake_series, "lake_temporal_stability": stability,
        "total_seconds": time.perf_counter() - t_all})
    for name, s in stability.items():
        print(f"{name}: {s['dates']} dates, median {s['median_of_medians']:.1f} mg/m3 (range {s['min']:.1f}-{s['max']:.1f}), "
              f"CV {s['cv']:.2f}")
    print(f"total {time.perf_counter() - t_all:.1f} s")


if __name__ == "__main__":
    main()
