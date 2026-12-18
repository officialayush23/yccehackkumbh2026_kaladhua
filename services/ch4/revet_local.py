"""Re-run only the spectral vetting (whole outline + plume core) for granules whose detector outputs already exist.

MAPL and LinkNet outputs are not recomputed; only radiance is re-read to fit the CH4 absorption.

    backend\\.venv-mapl\\Scripts\\python.exe services\\ch4\\revet_local.py --subdir feat --granules G1 G2 ...
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import time
from pathlib import Path

import numpy as np

from run_local import BE, GRAN, LP, _download, _load


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--subdir", required=True)
    ap.add_argument("--granules", nargs="+", required=True)
    ap.add_argument("--keep-raw", action="store_true")
    a = ap.parse_args()
    for v in ("PROJ_LIB", "PROJ_DATA", "GDAL_DATA"):
        os.environ.pop(v, None)
    core = _load(Path(__file__).parent / "pretrained_core.py", "pretrained_core")
    lowmem = _load(BE / "scripts" / "mapl_lowmem.py", "mapl_lowmem")
    import h5netcdf
    from onboard_methane_detection import generate_methane_spectrum

    pre = BE / "data" / "ch4" / "pre" / a.subdir
    for g in a.granules:
        if not GRAN.match(g):
            raise SystemExit(f"bad granule id {g!r}")
        info_p, det_p = pre / f"{g}.json", pre / f"{g}.npz"
        feat_p = BE / "data" / "ch4" / a.subdir / f"{g}.npz"
        if not (info_p.exists() and det_p.exists() and feat_p.exists()):
            print(g, "skipped: detector or feature file missing")
            continue
        info = json.loads(info_p.read_text())
        if "mapl_core" in info.get("vet", {}):
            print(g, "already has core vetting")
            continue
        t0 = time.time()
        raw = BE / "data" / "ch4" / "raw_tmp" / g
        rad = raw / f"EMIT_L1B_RAD_001_{g}.nc"
        _download(f"{LP}/EMIT_L1B_RAD_001_{g}/{rad.name}", rad)
        _download(f"{LP}/EMIT_L1B_RAD_001_{g}/EMIT_L1B_OBS_001_{g}.nc", raw / f"EMIT_L1B_OBS_001_{g}.nc")
        z = np.load(feat_p)
        d = np.load(det_p)
        tr = [float(v) for v in z["transform"][:6]]
        valid = z["valid"].astype(bool)
        H, W = valid.shape
        with h5netcdf.File(rad, "r") as f:
            gt = [float(v) for v in f.attrs["geotransform"]]
            sbp = f.groups["sensor_band_parameters"].variables
            wl = np.asarray(sbp["wavelengths"][:], np.float64)
            fwhm = np.asarray(sbp["fwhm"][:], np.float64)
        k = np.asarray(generate_methane_spectrum(wl, fwhm), np.float64) / 1e5
        rad_o = lowmem.lean_read_emit_netcdf(str(rad))[0]
        c0 = int(round((tr[2] - gt[0]) / gt[1]))
        r0 = int(round((tr[5] - gt[3]) / gt[5]))
        rad_aoi = np.asarray(rad_o[r0:r0 + H, c0:c0 + W], np.float32)
        del rad_o
        if rad_aoi.shape[:2] != (H, W):
            raise SystemExit(f"{g}: radiance crop {rad_aoi.shape[:2]} != feature grid {(H, W)}")
        mapl_lab = d["mapl_labels"].astype(np.int32)
        mapl_ppm = d["mapl_ppm"].astype(np.float32)
        cand_all = mapl_lab > 0
        vf, vc = {}, {}
        for i in [int(v) for v in np.unique(mapl_lab[mapl_lab > 0])]:
            pm = mapl_lab == i
            others = cand_all & ~pm
            vf[str(i)] = core.spectral_fit(rad_aoi, wl, k, pm, valid, others)
            vals = mapl_ppm[pm & valid]
            cm = pm & valid
            if vals.size >= 20:
                cut = np.quantile(vals, 0.75) if vals.size >= 80 else np.sort(vals)[-20]
                cm = pm & valid & (mapl_ppm >= cut)
            vc[str(i)] = core.spectral_fit(rad_aoi, wl, k, cm, valid, others)
        info["vet"]["mapl_recomputed_on_laptop"] = vf
        info["vet"]["mapl_core"] = vc
        tmp = info_p.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(info, indent=1, default=str))
        tmp.replace(info_p)
        print(g, f"re-vetted {len(vc)} plumes in {time.time() - t0:.0f} s")
        if not a.keep_raw:
            shutil.rmtree(raw, ignore_errors=True)


if __name__ == "__main__":
    main()
