"""Evaluation harness: produces the numbers in EVAL_REPORT.md.

Every metric is computed from ingested real scenes. Labels are kept independent
of the thing being evaluated wherever possible:
  - land-cover truth for confounders comes from ESA WorldCover 2021, which no
    SPECTRA detector reads as an input (it is only the answer key);
  - cloud/shadow truth comes from Sentinel-2 SCL, which SPECTRA also uses for
    masking, so those rows measure correct use of the mask, not independent skill.
"""
from __future__ import annotations

import datetime as dt
import json

import numpy as np

from .config import settings
from .ingest.worldcover import CLASSES as WC
from .science.methane import iou_f1
from .store import SceneMeta, cache

Q_CLOUD, Q_CIRRUS, Q_WATER, Q_SHADOW = 1, 2, 4, 32


def _bands(sc, nms):
    wl = np.asarray(sc.meta.wavelengths)
    idx = [int(np.argmin(np.abs(wl - n))) for n in nms]
    cube = np.asarray(sc.cube[:, :, idx], dtype=np.float32)
    return [cube[..., i] for i in range(len(nms))]


def _nd(a, b):
    with np.errstate(divide="ignore", invalid="ignore"):
        return (a - b) / (a + b)


def _load_aux(sid):
    root = settings.scenes_dir / sid
    wc = np.load(root / "worldcover.npy") if (root / "worldcover.npy").exists() else None
    q = np.load(root / "mask.npy") if (root / "mask.npy").exists() else None
    return wc, q


def _fp_table(flag, wc, q, valid_target):
    """False positives = flagged pixels outside the target class, broken down by truth class."""
    rows = {}
    wrong = flag & ~valid_target
    for code, name in WC.items():
        m = wc == code
        if m.any():
            rows[name] = int((wrong & m).sum())
    if q is not None:
        rows["cloud(SCL)"] = int((flag & ((q & (Q_CLOUD | Q_CIRRUS)) > 0)).sum())
        rows["shadow(SCL)"] = int((flag & ((q & Q_SHADOW) > 0)).sum())
    return int(wrong.sum()), rows


def confounders_water(sid: str) -> dict:
    sc = cache.get(sid)
    wc, q = _load_aux(sid)
    green, red, re705, swir1 = _bands(sc, [560, 665, 705, 1610])
    truth_water = wc == 80
    naive = _nd(re705, red) > 0.2  # raw single-index threshold: same NDCI cut, no confounder suppression
    from scipy.ndimage import binary_erosion

    our_water = _nd(green, swir1) > 0
    if q is not None:
        our_water &= (q & Q_WATER) > 0
        our_water &= (q & (Q_CLOUD | Q_CIRRUS | Q_SHADOW)) == 0
    our_water = binary_erosion(our_water, iterations=1)
    ours = our_water & (_nd(re705, red) > 0.2)
    n_fp, n_rows = _fp_table(naive, wc, q, truth_water)
    o_fp, o_rows = _fp_table(ours, wc, q, truth_water)
    return {"scene": sid, "mission": "water", "naive_rule": "NDCI > 0.2 (raw index, no masking)", "spectra_rule": "eroded MNDWI>0 ∧ SCL water ∧ not cloud/shadow ∧ NDCI>0.2",
            "naive_flagged": int(naive.sum()), "spectra_flagged": int(ours.sum()),
            "naive_false_positives": n_fp, "spectra_false_positives": o_fp,
            "fp_reduction": round(1 - o_fp / n_fp, 4) if n_fp else None,
            "naive_fp_by_class": n_rows, "spectra_fp_by_class": o_rows,
            "spectra_detections_in_true_water": int((ours & truth_water).sum())}


def confounders_agriculture(sid: str, baseline_ids: list[str]) -> dict:
    """Crop-stress false alarms, naive vs SPECTRA, with an ablation of each suppression step.

    No step uses WorldCover: it is only the truth ("is this cropland", class 40) used to count
    false positives. Suppression = SCL quality mask, canopy test, multi-temporal differencing
    (temporally flat surfaces such as roofs and bare soil are dropped), then the anomaly test.
    """
    from .science import temporal

    sc = cache.get(sid)
    wc, q = _load_aux(sid)
    red, re720, re790, nir = _bands(sc, [665, 720, 790, 860])
    ndvi, ndre = _nd(nir, red), _nd(re790, re720)
    truth_crop = np.isin(wc, [40])
    naive_cut = float(np.nanpercentile(ndre, 10))
    naive = ndre < naive_cut  # raw single-index threshold: low NDRE anywhere in the scene

    clear = np.ones_like(ndvi, bool) if q is None else (q & (Q_CLOUD | Q_CIRRUS | Q_SHADOW | Q_WATER)) == 0
    canopy = ndvi > 0.3
    key = tuple(m.scene_id for m in temporal.s2_dates_for(sid))
    use_temporal = len(key) >= 3
    active = temporal.activity(key)["active"] if use_temporal else np.ones_like(ndvi, bool)

    base = []
    for b in baseline_ids:
        s2 = cache.get(b)
        if s2.cube.shape != sc.cube.shape:
            continue
        r7, r9 = _bands(s2, [720, 790])
        base.append(_nd(r9, r7))
    if base:
        stack = np.stack(base)
        med = np.nanmedian(stack, 0)
        mad = np.nanmedian(np.abs(stack - med), 0) * 1.4826
        z = (ndre - med) / np.where(mad < 1e-3, np.nan, mad)
        anomaly = z < -2
        anomaly_rule = f"NDRE robust-z < −2 vs {len(base)} other dates"
    else:
        anomaly = ndre < np.nanpercentile(ndre[canopy], 10)
        anomaly_rule = "NDRE < canopy p10 (single date)"

    steps = [
        ("naive: NDRE below scene p10, no masking", naive),
        (f"anomaly only: {anomaly_rule}, no masking", anomaly),
        ("+ SCL quality mask (cloud, cirrus, shadow, water)", anomaly & clear),
        ("+ canopy present (NDVI > 0.3)", anomaly & clear & canopy),
        (f"+ multi-temporal differencing over {len(key)} dates (max NDVI ≥ 0.5, amplitude ≥ 0.2) = SPECTRA", clear & canopy & active & anomaly),
    ]
    ablation = []
    for name, f in steps:
        fp, _ = _fp_table(f, wc, q, truth_crop)
        on = int((f & truth_crop).sum())
        ablation.append({"step": name, "flagged": int(f.sum()), "false_positives": fp, "on_cropland": on,
                         "precision": round(on / f.sum(), 4) if f.sum() else None})
    ours = steps[-1][1]
    n_fp, n_rows = _fp_table(naive, wc, q, truth_crop)
    o_fp, o_rows = _fp_table(ours, wc, q, truth_crop)
    return {"scene": sid, "mission": "agriculture", "naive_rule": f"NDRE < {naive_cut:.3f} (scene p10, no masking)",
            "spectra_rule": f"clear ∧ canopy ∧ temporally active ∧ {anomaly_rule}", "temporal_dates": len(key) if use_temporal else 0,
            "naive_flagged": int(naive.sum()), "spectra_flagged": int(ours.sum()),
            "naive_false_positives": n_fp, "spectra_false_positives": o_fp,
            "fp_reduction": round(1 - o_fp / n_fp, 4) if n_fp else None,
            "naive_fp_by_class": n_rows, "spectra_fp_by_class": o_rows, "ablation": ablation,
            "note": "WorldCover is used only as truth. No SPECTRA step reads it."}


def lead_time(scene_ids: list[str], z_thresh: float = -2.0, baseline_n: int = 3) -> dict:
    """Days by which red-edge (NDRE) flags canopy chlorophyll decline before an RGB-only index (VARI).

    Per clear cropland pixel: robust z of each index against its first `baseline_n`
    dates; the first date each index drops below z_thresh. Lead = VARI date - NDRE date.
    """
    metas = sorted((cache.get(s).meta for s in scene_ids), key=lambda m: m.acquired)
    shape = cache.get(metas[0].scene_id).cube.shape
    metas = [m for m in metas if cache.get(m.scene_id).cube.shape == shape]
    if len(metas) < baseline_n + 2:
        return {"status": "insufficient_dates", "dates": len(metas)}
    dates, ndre_s, vari_s, clear_s = [], [], [], []
    wc = next((w for w in (_load_aux(m.scene_id)[0] for m in metas) if w is not None), None)
    for m in metas:
        sc = cache.get(m.scene_id)
        _, q = _load_aux(m.scene_id)
        b, g, r, re720, re790 = _bands(sc, [490, 560, 665, 720, 790])
        with np.errstate(divide="ignore", invalid="ignore"):
            vari = (g - r) / (g + r - b)
        dates.append(dt.datetime.fromisoformat(m.acquired.replace("Z", "")).date())
        ndre_s.append(_nd(re790, re720))
        vari_s.append(np.clip(vari, -1, 1))
        clear_s.append(np.ones(shape[:2], bool) if q is None else (q & (Q_CLOUD | Q_CIRRUS | Q_SHADOW)) == 0)
    N, V, C = np.stack(ndre_s), np.stack(vari_s), np.stack(clear_s)
    N[~C] = np.nan
    V[~C] = np.nan

    def first_cross(S):
        base = S[:baseline_n]
        med = np.nanmedian(base, 0)
        mad = np.nanmedian(np.abs(base - med), 0) * 1.4826 + 1e-3
        z = (S - med) / mad
        hit = z[baseline_n:] < z_thresh
        idx = np.where(hit.any(0), hit.argmax(0) + baseline_n, -1)
        return idx

    if wc is None:
        return {"status": "worldcover_missing"}
    crop = wc == 40
    iN, iV = first_cross(N), first_cross(V)
    both = crop & (iN >= 0) & (iV >= 0)
    ords = np.array([d.toordinal() for d in dates])
    lead = (ords[iV[both]] - ords[iN[both]]).astype(float)
    n_crop = int(crop.sum())
    return {
        "dates": [str(d) for d in dates], "baseline_dates": baseline_n, "z_threshold": z_thresh,
        "cropland_pixels": n_crop,
        "ndre_detected_fraction": round(float(((iN >= 0) & crop).sum()) / max(n_crop, 1), 4),
        "vari_detected_fraction": round(float(((iV >= 0) & crop).sum()) / max(n_crop, 1), 4),
        "ndre_only_fraction": round(float(((iN >= 0) & (iV < 0) & crop).sum()) / max(n_crop, 1), 4),
        "pixels_both_detected": int(both.sum()),
        "lead_days_median": float(np.median(lead)) if lead.size else None,
        "lead_days_mean": float(np.mean(lead)) if lead.size else None,
        "share_ndre_earlier": round(float((lead > 0).mean()), 4) if lead.size else None,
        "share_same_date": round(float((lead == 0).mean()), 4) if lead.size else None,
        "share_vari_earlier": round(float((lead < 0).mean()), 4) if lead.size else None,
    }


def methane_vs_l2b(scene_id: str, ref_mask_path: str) -> dict:
    """IoU/F1 of our plume mask vs a rasterised EMIT L2B plume-complex mask on the same grid."""
    from .science.methane import segment_plumes

    root = settings.scenes_dir / scene_id
    enh = np.load(root / "ch4.npy")
    labels, plumes, stats = segment_plumes(enh)
    ref = np.load(ref_mask_path).astype(bool)
    return {"scene": scene_id, "plumes": len(plumes), "threshold": stats, **iou_f1(labels > 0, ref)}


def run(out_json: str = "eval_results.json") -> dict:
    metas = [m for m in cache.list()]
    s2 = sorted([m for m in metas if m.instrument == "Sentinel-2"], key=lambda m: m.acquired)
    if s2:  # score one analysis area (one grid): the one with the most dates
        from .science import temporal

        best = max({temporal.stack_key(m.scene_id) for m in s2}, key=len)
        s2 = [m for m in s2 if m.scene_id in best]
    res: dict = {"generated": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%MZ"), "scenes": [m.granule_id for m in metas]}
    if s2:
        latest = s2[-1].scene_id
        others = [m.scene_id for m in s2[:-1]]
        res["confounders_water"] = confounders_water(latest)
        res["confounders_agriculture"] = confounders_agriculture(latest, others)
        res["lead_time"] = lead_time([m.scene_id for m in s2])
        # the live-stage swath has clouds: score the cloudiest ingested date too, if it has real cloud
        frac = {}
        for m in s2:
            _, q = _load_aux(m.scene_id)
            if q is not None:
                frac[m.scene_id] = float(((q & (Q_CLOUD | Q_CIRRUS)) > 0).mean())
        cloudy = max(frac, key=frac.get) if frac else None
        if cloudy and frac[cloudy] >= 0.03:
            res["cloudy_date"] = {
                "scene": cloudy, "cloud_fraction": round(frac[cloudy], 4),
                "water": confounders_water(cloudy),
                "agriculture": confounders_agriculture(cloudy, [m.scene_id for m in s2 if m.scene_id != cloudy]),
            }
    with open(out_json, "w") as f:
        json.dump(res, f, indent=1, default=str)
    return res


if __name__ == "__main__":
    print(json.dumps(run(), indent=1, default=str))
