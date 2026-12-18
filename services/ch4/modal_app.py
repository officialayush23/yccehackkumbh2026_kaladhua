"""SPECTRA methane model service (Modal).

Two stages, both deterministic:

1. ``prep``: one EMIT scene -> analysis-ready features over an area of interest (default Mumbai).
   Downloads L1B radiance, the L2A quality mask, NASA's L2B CH4 enhancement / sensitivity /
   uncertainty and any NASA L2B plume complexes from LP DAAC into a Modal volume, then computes
   our own column-wise matched filter (target from mag1c's CH4 absorption tables), orthorectifies
   with the GLT and crops to the AOI. NASA's enhancement is stored for comparison only; it is never
   a model input, because NASA's plume labels are drawn on it.

2. ``train_eval``: small U-Net over our features, leave-one-date-out across the scenes that hold a
   NASA plume (no-plume scenes are split into the same number of folds). For each fold it also scores
   the matched-filter threshold baseline on exactly the same held-out scenes. A final model is then
   trained on every scene.

Raw NASA files stay in the Modal volume; only features (~10 MB per scene) and model weights come back.

    modal run services/ch4/modal_app.py::prep_all --manifest backend/data/ch4/mumbai_manifest.json
    modal run services/ch4/modal_app.py::cv
"""
from __future__ import annotations

import io
import json
import os
import time
from pathlib import Path

import modal

AOI_DEFAULT = (72.75, 18.85, 73.15, 19.30)  # lon0, lat0, lon1, lat1 (Mumbai)
LP = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected"
WINDOW_NM = (2122.0, 2488.0)
FEATURES = ["mf", "mf_snr", "albedo", "log_r", "log_g", "log_b", "log_nir", "log_swir1", "cloud", "water"]
FEATURE_VERSION = "ch4feat-2"

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git")
    .pip_install("numpy<2.3", "scipy", "h5netcdf", "h5py", "rasterio", "requests", "spectral",
                 "torch==2.5.1", "git+https://github.com/markusfoote/mag1c.git")
    .add_local_file(Path(__file__).parent / "core.py", "/root/core.py")
)
app = modal.App("spectra-ch4", image=image)
vol = modal.Volume.from_name("spectra-ch4", create_if_missing=True)
V = Path("/v")


# ----------------------------------------------------------------------------- downloads
def _get(url: str, out: Path, token: str) -> Path:
    import requests

    if out.exists() and out.stat().st_size > 0:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    for attempt in range(4):
        try:
            with requests.get(url, headers={"Authorization": f"Bearer {token}"}, stream=True, timeout=180) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(chunk_size=16 << 20):
                        f.write(chunk)
            tmp.rename(out)
            return out
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))
    return out


# ----------------------------------------------------------------------------- physics
def ch4_unit_absorption(wl, fwhm):
    """d ln(L) / d(ppm*m) per band, from mag1c's CH4 look-up table (not hand-made)."""
    import numpy as np
    from mag1c.mag1c import generate_template_from_bands

    return np.asarray(generate_template_from_bands(wl, fwhm)[:, 1], np.float64) / 1e5


def matched_filter_swath(swir, k, valid):
    """Column-wise matched filter (EMIT GHG ATBD style), two passes: the second pass drops the
    strongest 1% of pass-one pixels from the mean/covariance so plumes do not whiten themselves."""
    import numpy as np

    nrow, ncol, nb = swir.shape
    out = np.full((nrow, ncol), np.nan, np.float32)
    for c in range(ncol):
        x = swir[:, c, :]
        g = valid[:, c]
        if g.sum() < nb * 3:
            continue
        xg = x[g].astype(np.float64)
        use = np.ones(len(xg), bool)
        for _ in range(2):
            mu = xg[use].mean(0)
            cov = np.cov(xg[use], rowvar=False)
            cov += 1e-3 * np.trace(cov) / nb * np.eye(nb)
            t = mu * k
            ci_t = np.linalg.solve(cov, t)
            a = (xg - mu) @ ci_t / (t @ ci_t)
            use = a < np.percentile(a, 99)
        out[g, c] = a.astype(np.float32)
    return out


def column_noise(mf):
    import numpy as np

    med = np.nanmedian(mf, axis=0)
    mad = np.nanmedian(np.abs(mf - med), axis=0) * 1.4826
    return np.where(mad > 0, mad, np.nan)


# ----------------------------------------------------------------------------- prep
@app.function(cpu=4.0, memory=8192, timeout=1800, volumes={"/v": vol}, secrets=[modal.Secret.from_name("earthdata")],
              retries=1)
def prep(granule: str, plume_urls: list[str], aoi: list[float] = list(AOI_DEFAULT), subdir: str = "feat") -> dict:
    """granule like '20250323T085611_2508206_002'. Returns a summary; features saved to /v/feat."""
    import h5netcdf
    import numpy as np
    import rasterio
    from rasterio.transform import Affine
    from rasterio.warp import Resampling, reproject

    t0 = time.time()
    token = os.environ["EARTHDATA_TOKEN"]
    raw = V / "raw" / granule
    rad_p = _get(f"{LP}/EMITL1BRAD.001/EMIT_L1B_RAD_001_{granule}/EMIT_L1B_RAD_001_{granule}.nc", raw / "rad.nc", token)
    msk_p = _get(f"{LP}/EMITL2ARFL.001/EMIT_L2A_RFL_001_{granule}/EMIT_L2A_MASK_001_{granule}.nc", raw / "mask.nc", token)
    nasa = {}
    for kind in ("CH4ENH", "CH4SENS", "CH4UNCERT"):
        try:
            nasa[kind] = _get(f"{LP}/EMITL2BCH4ENH.002/EMIT_L2B_CH4ENH_002_{granule}/EMIT_L2B_{kind}_002_{granule}.tif",
                              raw / f"{kind}.tif", token)
        except Exception:
            nasa[kind] = None
    day = granule[:8]
    plumes = [ _get(u, V / "plm" / u.rsplit("/", 1)[1], token) for u in plume_urls if f"_{day}T" in u ]
    vol.commit()
    t_dl = time.time() - t0

    with h5netcdf.File(rad_p, "r") as f:
        rad = f.variables["radiance"]
        sbp = f.groups["sensor_band_parameters"].variables
        wl = np.asarray(sbp["wavelengths"][:], np.float64)
        fwhm = np.asarray(sbp["fwhm"][:], np.float64)
        gx = np.asarray(f.groups["location"].variables["glt_x"][:], np.int64)
        gy = np.asarray(f.groups["location"].variables["glt_y"][:], np.int64)
        gt = [float(v) for v in f.attrs["geotransform"]]
        sel = np.where((wl >= WINDOW_NM[0]) & (wl <= WINDOW_NM[1]))[0]
        swir = np.asarray(rad[:, :, sel[0]: sel[-1] + 1], np.float32)
        pick = {n: int(np.argmin(np.abs(wl - w))) for n, w in
                {"r": 650, "g": 560, "b": 470, "nir": 860, "swir1": 1650}.items()}
        vis = {n: np.asarray(rad[:, :, i], np.float32) for n, i in pick.items()}
        alb_idx = np.where((wl >= 2150) & (wl <= 2250))[0]
        albedo_raw = np.asarray(rad[:, :, alb_idx[0]: alb_idx[-1] + 1], np.float32).mean(2)
    with h5netcdf.File(msk_p, "r") as f:
        m = np.asarray(f.variables["mask"][:], np.float32)
        names = [(n.decode() if isinstance(n, bytes) else str(n)).strip().lower()
                 for n in f.groups["sensor_band_parameters"].variables["mask_bands"][:]]
    idx = {n: i for i, n in enumerate(names)}
    cloud_sw = np.zeros(m.shape[:2], bool)
    for n in ("cloud flag", "cirrus flag", "dilated cloud flag"):
        if n in idx:
            cloud_sw |= m[..., idx[n]] > 0
    water_sw = m[..., idx["water flag"]] > 0 if "water flag" in idx else np.zeros(m.shape[:2], bool)

    k = ch4_unit_absorption(wl, fwhm)[sel[0]: sel[-1] + 1]
    valid_sw = np.all(np.isfinite(swir), 2) & np.all(swir > -9000, 2) & (swir.sum(2) > 0)
    stats_ok = valid_sw & ~cloud_sw
    mf_sw = matched_filter_swath(np.where(valid_sw[..., None], swir, 0), k, stats_ok)
    mf_sw[~valid_sw] = np.nan
    snr_sw = mf_sw / column_noise(np.where(stats_ok, mf_sw, np.nan))[None, :]
    alb_sw = albedo_raw / np.nanmedian(albedo_raw[stats_ok])

    # AOI window on the GLT grid
    lon0, lat0, lon1, lat1 = aoi
    c0 = int(np.floor((lon0 - gt[0]) / gt[1])); c1 = int(np.ceil((lon1 - gt[0]) / gt[1]))
    r0 = int(np.floor((lat1 - gt[3]) / gt[5])); r1 = int(np.ceil((lat0 - gt[3]) / gt[5]))
    H, W = gx.shape
    r0, r1, c0, c1 = max(r0, 0), min(r1, H), max(c0, 0), min(c1, W)
    if r1 - r0 < 32 or c1 - c0 < 32:
        return {"granule": granule, "skipped": "AOI outside swath"}
    gxw, gyw = gx[r0:r1, c0:c1], gy[r0:r1, c0:c1]
    ok = (gxw > 0) & (gyw > 0)

    def ortho(a, fill=np.nan, dtype=np.float32):
        o = np.full(gxw.shape, fill, dtype)
        o[ok] = a[gyw[ok] - 1, gxw[ok] - 1]
        return o

    def lg(a):
        return np.log(np.clip(a, 1e-4, None))

    feats = {
        "mf": ortho(mf_sw), "mf_snr": ortho(snr_sw), "albedo": ortho(alb_sw),
        "log_r": ortho(lg(vis["r"])), "log_g": ortho(lg(vis["g"])), "log_b": ortho(lg(vis["b"])),
        "log_nir": ortho(lg(vis["nir"])), "log_swir1": ortho(lg(vis["swir1"])),
        "cloud": ortho(cloud_sw.astype(np.float32), 0.0), "water": ortho(water_sw.astype(np.float32), 0.0),
    }
    valid = ok & np.isfinite(feats["mf"])
    frac_valid = float(valid.mean())
    if frac_valid < 0.05:
        return {"granule": granule, "skipped": f"only {frac_valid:.1%} valid in AOI"}

    transform = Affine(gt[1], 0, gt[0] + c0 * gt[1], 0, gt[5], gt[3] + r0 * gt[5])
    shape = gxw.shape

    def onto_grid(path, nodata=-9999.0):
        dst = np.full(shape, np.nan, np.float32)
        with rasterio.open(path) as s:
            reproject(rasterio.band(s, 1), dst, src_nodata=s.nodata if s.nodata is not None else nodata,
                      dst_transform=transform, dst_crs="EPSG:4326", dst_nodata=np.nan, resampling=Resampling.nearest)
        return dst

    label = np.zeros(shape, np.uint8)
    plume_ids = []
    for p in plumes:
        a = onto_grid(p)
        hit = np.isfinite(a)  # NASA plume complex = every pixel inside the outline (values can be negative)
        if hit.any():
            label |= hit.astype(np.uint8)
            plume_ids.append(p.stem) if p.stem not in plume_ids else None
    nasa_arr = {kname: (onto_grid(pth) if pth else np.full(shape, np.nan, np.float32)) for kname, pth in nasa.items()}

    # physics sanity check: our matched filter vs NASA's enhancement on the same pixels
    both = valid & np.isfinite(nasa_arr["CH4ENH"]) & (feats["cloud"] == 0)
    r = slope = rho = None
    if both.sum() > 1000:
        a, b = feats["mf"][both].astype(np.float64), nasa_arr["CH4ENH"][both].astype(np.float64)
        r = float(np.corrcoef(a, b)[0, 1])
        ra = np.argsort(np.argsort(a)); rb = np.argsort(np.argsort(b))
        rho = float(np.corrcoef(ra, rb)[0, 1])
        slope = float(np.polyfit(b, a, 1)[0])

    out = V / subdir / f"{granule}.npz"
    out.parent.mkdir(parents=True, exist_ok=True)
    buf = io.BytesIO()
    np.savez_compressed(buf, x=np.clip(np.stack([feats[n] for n in FEATURES]), -6e4, 6e4).astype(np.float16), label=label,
                        valid=valid, nasa_enh=nasa_arr["CH4ENH"].astype(np.float32),
                        nasa_sens=nasa_arr["CH4SENS"].astype(np.float16), nasa_unc=nasa_arr["CH4UNCERT"].astype(np.float16),
                        transform=np.array(list(transform)[:6]), features=np.array(FEATURES))
    out.write_bytes(buf.getvalue())
    vol.commit()
    return {"granule": granule, "shape": list(shape), "valid_frac": round(frac_valid, 3),
            "cloud_frac": round(float(feats["cloud"][valid].mean()), 3), "plume_px": int(label.sum()),
            "plumes": plume_ids, "mf_vs_nasa_r": r, "mf_vs_nasa_spearman": rho, "mf_vs_nasa_slope": slope,
            "download_s": round(t_dl, 1), "total_s": round(time.time() - t0, 1), "feature_version": FEATURE_VERSION,
            "bytes": out.stat().st_size}


@app.local_entrypoint()
def prep_india(manifest: str = "backend/data/ch4/india_manifest.json"):
    m = json.loads(Path(manifest).read_text())
    args = [(it["granule"], m["plume_urls"], it["aoi"], "feat_india") for it in m["items"]]
    res = list(prep.starmap(args, return_exceptions=True))
    out = [r if isinstance(r, dict) else {"granule": a[0], "error": repr(r)[:400]} for a, r in zip(args, res)]
    Path(manifest).with_name("prep_india_results.json").write_text(json.dumps(out, indent=1))
    print(f"{sum('shape' in r for r in out)} prepared, {sum('skipped' in r for r in out)} skipped, "
          f"{sum('error' in r for r in out)} errors, plume px {sum(r.get('plume_px', 0) for r in out)}")


@app.local_entrypoint()
def prep_all(manifest: str = "backend/data/ch4/mumbai_manifest.json", subdir: str = "feat"):
    m = json.loads(Path(manifest).read_text())
    gr = m["granules"]
    res = list(prep.map(gr, kwargs={"plume_urls": m["plume_urls"], "aoi": m["aoi"], "subdir": subdir}, return_exceptions=True))
    out = []
    for g, r in zip(gr, res):
        out.append(r if isinstance(r, dict) else {"granule": g, "error": repr(r)[:400]})
    Path(manifest).with_name(f"prep_results_{subdir}.json").write_text(json.dumps(out, indent=1))
    ok = [r for r in out if "shape" in r]
    print(f"{len(ok)} prepared, {sum('skipped' in r for r in out)} skipped, {sum('error' in r for r in out)} errors")
    for r in out:
        print(r)


# ----------------------------------------------------------------------------- model
def _scenes(drop, extra: bool = False):
    import numpy as np

    import core

    keep = [i for i, n in enumerate(core.FEATURES) if n not in (drop or [])]
    out = []
    for sub in ("feat", "feat_india") if extra else ("feat",):
        for p in sorted((V / sub).glob("*.npz")):
            s = core.scene(p.stem, np.load(p))
            s["x"] = s["x"][keep]
            s["extra"] = sub != "feat"
            out.append(s)
    return out, keep


def _folds(scenes):
    day = lambda s: s["g"][:8]
    home = [s for s in scenes if not s.get("extra")]
    pos_days = sorted({day(s) for s in home if s["y"].sum() > 0})
    neg = [s for s in home if day(s) not in pos_days]
    folds = []
    for i, d in enumerate(pos_days):
        test = [s for s in home if day(s) == d] + neg[i::len(pos_days)]
        tg = {s["g"] for s in test}
        folds.append((d, [s["g"] for s in test]))
    return pos_days, folds


@app.function(gpu="A10G", memory=16384, timeout=3600, volumes={"/v": vol})
def run_fold(fold: int, steps: int = 1500, seed: int = 0, drop: list[str] | None = None, extra: bool = False) -> dict:
    """fold >= 0: train without that fold's scenes and score them (model and matched-filter baseline).
    fold == -1: train the final model on every scene and return its weights."""
    import torch

    import core

    t0 = time.time()
    scenes, keep = _scenes(drop, extra)
    pos_days, folds = _folds(scenes)
    if fold < 0:
        ex = [s for s in scenes if s.get("extra")]
        val = ex[::5] or scenes
        vg = {s["g"] for s in ex[::5]}
        net = core.train([s for s in scenes if s["g"] not in vg], steps, seed, cin=len(keep))
        thr, mp = core.fit_threshold([core.predict(net, s["x"]) for s in val], val)
        buf = io.BytesIO()
        torch.save(net.cpu().state_dict(), buf)
        return {"fold": -1, "final_threshold": thr, "final_min_px": mp, "weights": buf.getvalue(), "seconds": round(time.time() - t0, 1)}
    d, test_ids = folds[fold]
    test = [s for s in scenes if s["g"] in test_ids and not s.get("extra")]
    ex = [s for s in scenes if s.get("extra")]
    val = ex[::5]                      # never trained on: threshold and baseline k are chosen here
    vg = {s["g"] for s in val}
    train = [s for s in scenes if s["g"] not in test_ids and s["g"] not in vg]
    if not val:                        # Mumbai-only run: fall back to the training scenes
        val = [s for s in train if not s.get("extra")]
    net = core.train(train, steps, seed, cin=len(keep))
    thr, mp = core.fit_threshold([core.predict(net, s["x"]) for s in val], val)
    k, kmp = core.fit_mf_sigma(val)
    rm = [core.score((core.predict(net, s["x"]) > thr) & ~s["cloud"], s, mp) | {"g": s["g"]} for s in test]
    rb = [core.score(core.mf_mask(s, k), s, kmp) | {"g": s["g"]} for s in test]
    return {"fold": fold, "test_day": d, "model_threshold": thr, "model_min_px": mp, "mf_sigma": k, "mf_min_px": kmp, "model": core.summarise(rm),
            "mf_baseline": core.summarise(rb), "per_scene_model": rm, "per_scene_mf": rb,
            "gpu": torch.cuda.get_device_name(0), "seconds": round(time.time() - t0, 1)}


@app.function(gpu="A10G", memory=16384, timeout=5400, volumes={"/v": vol})
def run_fold_ens(fold: int, seeds: list[int], steps: int = 3000, exclude: list[str] | None = None) -> dict:
    """Same protocol as run_fold, but the detector is the mean probability of len(seeds) U-Nets.
    Scenes in `exclude` (external test regions) are removed from training and validation entirely."""
    import numpy as np
    import torch

    import core

    t0 = time.time()
    scenes, keep = _scenes(None, True)
    scenes = [s for s in scenes if s["g"] not in set(exclude or [])]
    pos_days, folds = _folds(scenes)
    ex = [s for s in scenes if s.get("extra")]
    val = ex[::5]
    vg = {s["g"] for s in val}
    if fold < 0:
        test_ids = []
    else:
        d, test_ids = folds[fold]
    test = [s for s in scenes if s["g"] in test_ids and not s.get("extra")]
    train = [s for s in scenes if s["g"] not in test_ids and s["g"] not in vg]
    nets, weights = [], []
    for sd in seeds:
        net = core.train(train, steps, sd, cin=len(keep))
        nets.append(net)
        buf = io.BytesIO(); torch.save({k: v.cpu() for k, v in net.state_dict().items()}, buf); weights.append(buf.getvalue())
    ens = lambda x: np.mean([core.predict(n, x) for n in nets], axis=0)
    thr, mp = core.fit_threshold([ens(s["x"]) for s in val], val)
    k, kmp = core.fit_mf_sigma(val)
    out = {"fold": fold, "seeds": seeds, "steps": steps, "model_threshold": thr, "model_min_px": mp, "mf_sigma": k,
           "mf_min_px": kmp, "n_train": len(train), "n_val": len(val), "excluded": sorted(exclude or []),
           "gpu": torch.cuda.get_device_name(0), "seconds": round(time.time() - t0, 1)}
    if fold < 0:
        out["weights"] = weights
        return out
    probs = [ens(s["x"]) for s in test]
    rm = [core.score((p_ > thr) & ~s["cloud"], s, mp) | {"g": s["g"]} for p_, s in zip(probs, test)]
    rb = [core.score(core.mf_mask(s, k), s, kmp) | {"g": s["g"]} for s in test]
    curve_m, curve_b = [], []
    for t in (0.3, 0.5, 0.7, 0.8, 0.9, 0.95, 0.98, 0.99):
        for mpx in (6, 12, 20, 40):
            rows = [core.score((p_ > t) & ~s["cloud"], s, mpx) for p_, s in zip(probs, test)]
            curve_m.append({"threshold": t, "min_px": mpx, "rows": rows})
    for kk in (3, 4, 5, 6, 8, 10, 12, 15):
        for mpx in (6, 12, 20, 40):
            rows = [core.score(core.mf_mask(s, kk), s, mpx) for s in test]
            curve_b.append({"sigma": kk, "min_px": mpx, "rows": rows})
    out |= {"curve_model": curve_m, "curve_mf": curve_b}
    out |= {"test_day": d, "model": core.summarise(rm), "mf_baseline": core.summarise(rb),
            "per_scene_model": rm, "per_scene_mf": rb}
    return out


@app.local_entrypoint()
def cv_ens(seeds: str = "1,2,3", steps: int = 3000, exclude: str = "backend/data/ch4/exclude_from_training.json",
           out_dir: str = "backend/data/ch4"):
    import sys

    sys.path.insert(0, str(Path(__file__).parent))
    import core

    sd = [int(x) for x in seeds.split(",")]
    exc = json.loads(Path(exclude).read_text()) if exclude else []
    idx = list(range(n_folds.remote())) + [-1]
    t0 = time.time()
    rs = list(run_fold_ens.map(idx, kwargs={"seeds": sd, "steps": steps, "exclude": exc}))
    folds = [r for r in rs if r["fold"] >= 0]
    fin = [r for r in rs if r["fold"] < 0][0]
    od = Path(out_dir) / "final"; od.mkdir(parents=True, exist_ok=True)
    names = []
    for s_, w in zip(sd, fin.pop("weights")):
        n = f"unet_{core.FEATURE_VERSION}_ens_s{s_}.pt"; (od / n).write_bytes(w); names.append(n)
    allm = [x for r in folds for x in r["per_scene_model"]]
    allb = [x for r in folds for x in r["per_scene_mf"]]
    res = {"seeds": sd, "steps": steps, "feature_version": core.FEATURE_VERSION, "features": core.FEATURES,
           "extra_india": True, "excluded_from_training": exc, "wall_seconds": round(time.time() - t0, 1),
           "overall_model": core.summarise(allm), "overall_mf_baseline": core.summarise(allb), "folds": folds,
           "final": fin | {"weight_files": names}}
    def curve(key, knob):
        pts = []
        for j, c0 in enumerate(folds[0][key]):
            rows = [x for r in folds for x in r[key][j]["rows"]]
            pts.append({knob: c0[knob], "min_px": c0["min_px"]} | core.summarise(rows))
        for r in folds:
            r.pop(key)
        return pts
    res["curve_model"] = curve("curve_model", "threshold")
    res["curve_mf"] = curve("curve_mf", "sigma")
    (Path(out_dir) / "cv_ens.json").write_text(json.dumps(res, indent=1))
    (od / "model.json").write_text(json.dumps({"weights": names, "threshold": fin["model_threshold"],
                                               "min_px": fin["model_min_px"], "baseline_sigma": fin["mf_sigma"],
                                               "baseline_min_px": fin["mf_min_px"], "features": core.FEATURES,
                                               "feature_version": core.FEATURE_VERSION, "seeds": sd, "steps": steps,
                                               "excluded_from_training": exc}, indent=1))
    print(json.dumps({k: res[k] for k in ("overall_model", "overall_mf_baseline", "wall_seconds")}, indent=1))
    print("final", {k: v for k, v in fin.items()})


@app.function(volumes={"/v": vol}, timeout=600)
def n_folds() -> int:
    return len(_folds(_scenes(None)[0])[1])


@app.local_entrypoint()
def cv(steps: int = 1500, seed: int = 0, drop: str = "", out_dir: str = "backend/data/ch4", final: bool = True,
       extra: bool = False):
    import sys

    sys.path.insert(0, str(Path(__file__).parent))
    import core

    dl = [d for d in drop.split(",") if d]
    idx = list(range(n_folds.remote())) + ([-1] if final else [])
    t0 = time.time()
    rs = list(run_fold.map(idx, kwargs={"steps": steps, "seed": seed, "drop": dl, "extra": extra}))
    folds = [r for r in rs if r["fold"] >= 0]
    allm = [x for r in folds for x in r["per_scene_model"]]
    allb = [x for r in folds for x in r["per_scene_mf"]]
    res = {"steps": steps, "seed": seed, "drop": dl, "extra_india": extra, "feature_version": core.FEATURE_VERSION,
           "features": [f for f in core.FEATURES if f not in dl], "wall_seconds": round(time.time() - t0, 1),
           "overall_model": core.summarise(allm), "overall_mf_baseline": core.summarise(allb), "folds": folds}
    od = Path(out_dir); od.mkdir(parents=True, exist_ok=True)
    tag = f"s{seed}_steps{steps}" + (f"_drop-{drop}" if drop else "") + ("_india" if extra else "")
    fin = [r for r in rs if r["fold"] < 0]
    if fin:
        (od / f"unet_{core.FEATURE_VERSION}_{tag}.pt").write_bytes(fin[0].pop("weights"))
        res["final"] = fin[0]
    (od / f"cv_{tag}.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: res[k] for k in ("overall_model", "overall_mf_baseline", "wall_seconds")}, indent=1))
    for f in folds:
        print(f["test_day"], "thr", f["model_threshold"], "k", f["mf_sigma"], "| model", {k: round(v, 3) if isinstance(v, float) else v for k, v in f["model"].items()},
              "| mf", {k: round(v, 3) if isinstance(v, float) else v for k, v in f["mf_baseline"].items()}, f["seconds"], "s")


@app.function(volumes={"/v": vol}, timeout=600)
def fetch_features(names: list[str], subdir: str = "feat") -> dict:
    return {n: (V / subdir / f"{n}.npz").read_bytes() for n in names if (V / subdir / f"{n}.npz").exists()}


@app.local_entrypoint()
def pull(manifest: str = "backend/data/ch4/mumbai_manifest.json", subdir: str = "feat"):
    m = json.loads(Path(manifest).read_text())
    od = Path("backend/data/ch4") / subdir; od.mkdir(parents=True, exist_ok=True)
    got = fetch_features.remote(m["granules"], subdir)
    for n, b in got.items():
        (od / f"{n}.npz").write_bytes(b)
    print(f"pulled {len(got)} feature files, {sum(len(b) for b in got.values()) / 1e6:.0f} MB")
