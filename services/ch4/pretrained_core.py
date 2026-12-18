"""Frozen pretrained methane detectors + our spectral vetting, as one pure function.

Shared by the Modal service (services/ch4/pretrained_app.py) and the laptop runner
(services/ch4/run_local.py), so both produce the same outputs from the same inputs.
No Modal imports here.
"""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

MAPL_COMMIT = "709e5940765bf83e558d6c86f45c8581fa159d39"
MAPL_TO_PPM_M = 1.0 / (1000.0 * 0.0000423144)   # authors' v4 conversion of raw concentration (mmol/m2)
LINKNET_THRESHOLDS = (0.16, 0.3, 0.5)
MARGIN = 128


def spectral_fit(rad_cube, wl, k, mask, valid, exclude):
    """rad_cube (H, W, B) ortho radiance over the AOI; returns the CH4 fit for one candidate mask."""
    import numpy as np
    from scipy import ndimage

    sel = (wl >= 2100) & (wl <= 2450) & np.isfinite(k)
    if mask.sum() < 3:
        return None
    ring = ndimage.binary_dilation(mask, iterations=15) & ~ndimage.binary_dilation(mask, iterations=3)
    ring &= valid & ~exclude
    if ring.sum() < 30:
        return None
    a = rad_cube[mask][:, sel].astype(np.float64)
    b = rad_cube[ring][:, sel].astype(np.float64)
    a = a[np.all(np.isfinite(a) & (a > 0), 1)]
    b = b[np.all(np.isfinite(b) & (b > 0), 1)]
    if len(a) < 3 or len(b) < 30:
        return None
    y = np.log(a.mean(0) / b.mean(0))
    lam = (wl[sel] - wl[sel].mean()) / 100.0
    X = np.column_stack([np.ones_like(lam), lam, k[sel]])
    coef, res, rank, _ = np.linalg.lstsq(X, y, rcond=None)
    dof = max(1, len(y) - 3)
    resid = y - X @ coef
    s2 = float(resid @ resid) / dof
    cov = s2 * np.linalg.inv(X.T @ X)
    se = float(np.sqrt(max(cov[2, 2], 1e-30)))
    yd = y - X[:, :2] @ coef[:2]
    r = float(np.corrcoef(yd, k[sel])[0, 1]) if np.std(yd) > 0 else 0.0
    return {"fit_ppm_m": float(coef[2]), "t": float(coef[2] / se), "r": r, "n_plume_px": int(len(a)),
            "n_bg_px": int(len(b)), "bands": int(sel.sum())}



def process(granule: str, rad_p: Path, feat_npz: Path, out_dir: Path, model_dir: Path, reader=None) -> dict:
    """rad_p: EMIT L1B RAD .nc with the matching OBS .nc beside it. feat_npz: our feature file (AOI grid).
    reader: optional replacement for mapl.netcdf_io.read_emit_netcdf (same return tuple), e.g. a low-memory one."""
    import h5netcdf
    import numpy as np
    from scipy import ndimage

    t0 = time.time()
    z = np.load(feat_npz)
    tr = [float(v) for v in z["transform"][:6]]
    valid = z["valid"].astype(bool)
    H, W = valid.shape
    t_dl = 0.0
    with h5netcdf.File(rad_p, "r") as f:
        gt = [float(v) for v in f.attrs["geotransform"]]
        sbp = f.groups["sensor_band_parameters"].variables
        wl = np.asarray(sbp["wavelengths"][:], np.float64)
        fwhm = np.asarray(sbp["fwhm"][:], np.float64)
        gx = np.asarray(f.groups["location"].variables["glt_x"][:], np.int64)
        gy = np.asarray(f.groups["location"].variables["glt_y"][:], np.int64)
        swath = np.asarray(f.variables["radiance"][:], np.float32)  # (rows, cols, 285)
    c0 = int(round((tr[2] - gt[0]) / gt[1]))
    r0 = int(round((tr[5] - gt[3]) / gt[5]))
    gxw, gyw = gx[r0:r0 + H, c0:c0 + W], gy[r0:r0 + H, c0:c0 + W]
    okg = (gxw > 0) & (gyw > 0)

    def ortho(a2d, fill=np.nan):
        o = np.full((H, W), fill, np.float32)
        o[okg] = a2d[gyw[okg] - 1, gxw[okg] - 1]
        return o

    from onboard_methane_detection import (generate_methane_spectrum, initialize_model, mag1c_sas, model_inference,
                                           normalize_image, select_the_bands_by_transmittance)
    k = np.asarray(generate_methane_spectrum(wl, fwhm), np.float64) / 1e5  # per ppm*m

    # ---------------- Mag1c-SAS + LinkNet (frozen), swath geometry
    t1 = time.time()
    sw = np.where(swath > -9000, swath, 0.0)
    sw = np.clip(sw, 0, None).transpose(2, 0, 1)  # (B, rows, cols)
    sel_w, _ = select_the_bands_by_transmittance(wl, k * 1e5, 50, "highest-transmittance")
    idx = np.array(sorted(int(np.where(wl == w_)[0][0]) for w_ in sel_w))
    spec50 = (k * 1e5)[idx]
    sas = mag1c_sas(np.ascontiguousarray(sw[idx]), spec50, sample_ratio=0.01, tiling=False)
    sas = np.asarray(sas, np.float32).reshape(sw.shape[1:])
    rgb = np.stack([sw[int(np.argmin(np.abs(wl - w_)))] for w_ in (640, 550, 460)])
    model, inp = initialize_model(dynamic_output_size=False)
    x = normalize_image(np.concatenate([rgb, sas[None]], 0).astype(np.float32), "emit")[0]
    prob_sw = np.asarray(model_inference(model, inp, x, use_tiling=True, tile_size=512, logits_to_probs=True), np.float32)
    prob_sw = prob_sw.reshape(sw.shape[1:])
    ln_prob, ln_sas = ortho(prob_sw), ortho(sas)
    t_ln = time.time() - t1
    del sw

    # ---------------- MAPL-EMIT v4 (frozen) on the AOI window + context
    t2 = time.time()
    from mapl import config, granule_inference, netcdf_io

    cfg = config.ExportConfig(sensor_name="emit_l1b", model_path=str(model_dir), stride=64, scale=60.0,
                              model_input_size=256,
                              cluster_kw=dict(eps_dist=25.0, eps_corr=0.955, min_samples=6, patch_size=65),
                              bands=[], ee_project="", ee_asset_chunk_size_m=0, ee_multithreading=1,
                              model_outputs_keys=[], batch_size=1, gcs_folder="", output_ee_asset_id="",
                              npz_filename="satellite_gas_statistics_v14_emit.npz")
    inf = granule_inference.MaplEmitInference(cfg=cfg, ee_asset_id="dummy", timestamp_ms=0)
    inf.setup()
    Hf, Wf = gx.shape
    R0, C0 = max(0, r0 - MARGIN), max(0, c0 - MARGIN)
    R1, C1 = min(Hf, r0 + H + MARGIN), min(Wf, c0 + W + MARGIN)
    if reader is not None and "window" in reader.__code__.co_varnames:
        # laptop reader: fill only the AOI + context window (same values as reading all and cropping)
        rad_o, sun_z, sen_z, xtrack, epsg, geot, msk = reader(str(rad_p), window=(R0, R1, C0, C1))
        if rad_o.shape[:2] != (R1 - R0, C1 - C0):
            raise ValueError(f"MAPL window {rad_o.shape[:2]} != {(R1 - R0, C1 - C0)}")
        crop = lambda a: a  # noqa: E731
    else:
        rad_o, sun_z, sen_z, xtrack, epsg, geot, msk = (reader or netcdf_io.read_emit_netcdf)(str(rad_p))
        if rad_o.shape[:2] != gx.shape:
            raise ValueError(f"MAPL ortho grid {rad_o.shape[:2]} != GLT grid {gx.shape}")
        crop = lambda a: a[R0:R1, C0:C1]  # noqa: E731
    g2 = list(geot)
    g2[0] += C0 * g2[1]
    g2[3] += R0 * g2[5]
    rad_c = crop(rad_o)
    enh, plumes, meta, cands, dedup = inf.run_inference(
        l1b_radiance=rad_c, sun_zenith=crop(sun_z), sensor_zenith=crop(sen_z), crosstrack_ids=crop(xtrack),
        epsg=epsg, geotransform=tuple(g2), mask=crop(msk), window_fn=np.hanning,
        max_candidates_per_cluster_override=None, retain_origin_component_override=None)
    t_mapl = time.time() - t2
    ys, xs = r0 - R0, c0 - C0
    aoi = lambda a: a[ys:ys + H, xs:xs + W]
    mapl_raw = aoi(np.asarray(enh, np.float32))
    mapl_ppm = np.maximum(mapl_raw, 0) * MAPL_TO_PPM_M
    mapl_lab = np.zeros((H, W), np.int16)
    mapl_meta = []
    for i, (pm, md) in enumerate(zip(plumes, meta), start=1):
        m = aoi(np.asarray(pm, bool))
        if m.sum() == 0:
            continue
        mapl_lab[m & (mapl_lab == 0)] = i
        mapl_meta.append({"id": i, "px": int(m.sum()),
                          **{kk: (vv if isinstance(vv, (int, float, str, bool)) or vv is None else str(vv))
                             for kk, vv in (md or {}).items()}})
    rad_aoi = aoi(rad_c).astype(np.float32)
    del rad_o, rad_c

    # ---------------- our layer: spectral vetting of every candidate
    cand_all = mapl_lab > 0
    vet = {"mapl": {}, "mapl_core": {}, "linknet": {}}
    for m_ in mapl_meta:
        pm = mapl_lab == m_["id"]
        others = cand_all & ~pm
        vet["mapl"][str(m_["id"])] = spectral_fit(rad_aoi, wl, k, pm, valid, others)
        # plume core: the strongest quarter of the plume's pixels by MAPL enhancement (>= 20 px).
        # MAPL outlines can be very large; averaging the whole outline dilutes the absorption.
        vals = mapl_ppm[pm & valid]
        core = pm & valid
        if vals.size >= 20:
            cut = np.quantile(vals, 0.75) if vals.size >= 80 else np.sort(vals)[-20]
            core = pm & valid & (mapl_ppm >= cut)
        vet["mapl_core"][str(m_["id"])] = spectral_fit(rad_aoi, wl, k, core, valid, others)
    ln_labels = {}
    for th in LINKNET_THRESHOLDS:
        lab, n = ndimage.label(np.nan_to_num(ln_prob) > th, structure=np.ones((3, 3)))
        sizes = ndimage.sum(np.ones_like(lab), lab, np.arange(1, n + 1)) if n else []
        keep = np.zeros(n + 1, bool)
        if n:
            keep[1:] = np.asarray(sizes) >= 6
        lab = np.where(keep[lab], lab, 0).astype(np.int32)
        ln_labels[th] = lab
        vv = {}
        for i in np.unique(lab[lab > 0])[:400]:
            vv[str(int(i))] = spectral_fit(rad_aoi, wl, k, lab == i, valid, (lab > 0) & (lab != i))
        vet["linknet"][str(th)] = vv
    out_dir.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    np.savez_compressed(buf, mapl_ppm=mapl_ppm.astype(np.float32), mapl_raw=mapl_raw.astype(np.float32),
                        mapl_labels=mapl_lab, linknet_prob=ln_prob.astype(np.float16), mag1c_sas=ln_sas.astype(np.float32),
                        **{f"linknet_labels_{th}": ln_labels[th].astype(np.int32) for th in LINKNET_THRESHOLDS},
                        transform=np.array(tr))
    (out_dir / f"{granule}.npz").write_bytes(buf.getvalue())
    info = {"granule": granule, "mapl_plumes": len(mapl_meta), "mapl_meta": mapl_meta, "vet": vet,
            "seconds": {"download": round(t_dl, 1), "linknet": round(t_ln, 1), "mapl": round(t_mapl, 1),
                        "total": round(time.time() - t0, 1)},
            "mapl_ppm_p99": float(np.nanpercentile(mapl_ppm[valid], 99)) if valid.any() else None,
            "unit_factor": MAPL_TO_PPM_M, "mapl_commit": MAPL_COMMIT, "linknet": "onboard-methane-detection 0.1.2"}
    (out_dir / f"{granule}.json").write_text(json.dumps(info, indent=1, default=str))
    return {k_: v for k_, v in info.items() if k_ not in ("vet", "mapl_meta")}
