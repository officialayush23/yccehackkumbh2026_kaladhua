"""Frozen pretrained methane detectors on Modal, on the same AOI grid as our own features.

Per EMIT granule (one container, raw files never leave Modal):
  * MAPL-EMIT v4 (Google Research + NASA JPL, CC BY 4.0), frozen. Run with MAPL's own reader and
    inference code on the AOI window (+128 px context). Raw 'concentration' is converted ONCE to
    ppm*m with the authors' v4 factor: ppm*m = max(0, raw) / (1000 * 0.0000423144)  (~23.63 x raw).
    MAPL's tile blending is linear and the per-slot max commutes with a positive scale, so converting
    the blended raster is exact except where negative raw values were blended (clipped here after).
  * Mag1c-SAS + LinkNet (onboard-methane-detection 0.1.2, MIT/BSD-3), frozen, native swath geometry,
    then orthorectified with the GLT and cropped to the AOI.
  * Our layer: plume-level spectral vetting. For every candidate patch, ln(mean radiance in patch /
    mean radiance in a background ring) over 2100-2450 nm is regressed on [1, wavelength, CH4 unit
    absorption]; the CH4 coefficient is the fitted enhancement (ppm*m) and its t-value the evidence.

    modal run services/ch4/pretrained_app.py::run --manifest backend/data/ch4/mumbai_manifest.json --subdir feat
"""
from __future__ import annotations

import io
import json
import os
import time
from pathlib import Path

import modal

MAPL_COMMIT = "709e5940765bf83e558d6c86f45c8581fa159d39"
WEIGHTS_URL = ("https://www.kaggle.com/api/v1/models/vishalbatchu/"
               "emit-methane-plume-detection-and-quantification/tensorFlow2/default/4/download")
LP = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/EMITL1BRAD.001"
MAPL_TO_PPM_M = 1.0 / (1000.0 * 0.0000423144)
LINKNET_THRESHOLDS = (0.16, 0.3, 0.5)
MARGIN = 128

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git", "curl")
    .pip_install("tensorflow[and-cuda]==2.22.0", f"git+https://github.com/google-research/mapl.git@{MAPL_COMMIT}",
                 "requests>=2.31", "onboard-methane-detection==0.1.2", "h5netcdf", "scipy")
    .add_local_file(Path(__file__).parent / "pretrained_core.py", "/root/pretrained_core.py")
)
app = modal.App("spectra-ch4-pretrained", image=image)
vol = modal.Volume.from_name("spectra-ch4", create_if_missing=True)
mapl_cache = modal.Volume.from_name("spectra-mapl-cache", create_if_missing=True)
V = Path("/v")


def _get(url, out: Path, token):
    import requests

    if out.exists() and out.stat().st_size:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part")
    for attempt in range(4):
        try:
            with requests.get(url, headers={"Authorization": f"Bearer {token}"}, stream=True, timeout=180) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for c in r.iter_content(16 << 20):
                        f.write(c)
            tmp.rename(out)
            return out
        except Exception:
            if attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))


def _weights() -> Path:
    import subprocess
    import tarfile

    model = Path("/mc/models/mapl-emit-v4")
    if (model / "saved_model.pb").exists():
        return model
    model.mkdir(parents=True, exist_ok=True)
    tgz = Path("/mc/models/mapl-emit-v4.tar.gz")
    subprocess.run(["curl", "-fsSL", "--retry", "5", "-o", str(tgz), WEIGHTS_URL], check=True)
    with tarfile.open(tgz) as t:
        t.extractall(model, filter="data")
    pb = next(model.rglob("saved_model.pb"))
    if pb.parent != model:
        for p in pb.parent.iterdir():
            p.rename(model / p.name)
    mapl_cache.commit()
    return model


@app.function(gpu="T4", cpu=4.0, memory=32768, timeout=2400, volumes={"/v": vol, "/mc": mapl_cache},
              secrets=[modal.Secret.from_name("earthdata")], retries=1)
def run_granule(granule: str, subdir: str) -> dict:
    import shutil

    import pretrained_core

    feat = V / subdir / f"{granule}.npz"
    if not feat.exists():
        return {"granule": granule, "skipped": "no feature file"}
    t0 = time.time()
    token = os.environ["EARTHDATA_TOKEN"]
    raw = Path("/tmp/raw") / granule
    rad_p = _get(f"{LP}/EMIT_L1B_RAD_001_{granule}/EMIT_L1B_RAD_001_{granule}.nc", raw / f"EMIT_L1B_RAD_001_{granule}.nc", token)
    _get(f"{LP}/EMIT_L1B_RAD_001_{granule}/EMIT_L1B_OBS_001_{granule}.nc", raw / f"EMIT_L1B_OBS_001_{granule}.nc", token)
    t_dl = time.time() - t0
    res = pretrained_core.process(granule, rad_p, feat, V / "pre" / subdir, _weights())
    res["seconds"]["download"] = round(t_dl, 1)
    vol.commit()
    shutil.rmtree(raw, ignore_errors=True)
    return res


@app.function(volumes={"/v": vol}, timeout=600)
def fetch(subdir: str) -> dict:
    d = V / "pre" / subdir
    return {p.name: p.read_bytes() for p in d.glob("*")} if d.exists() else {}


@app.local_entrypoint()
def run(manifest: str, subdir: str, only: str = "", limit: int = 0):
    m = json.loads(Path(manifest).read_text())
    feat_local = Path("backend/data/ch4") / subdir
    gr = [g for g in m["granules"] if (feat_local / f"{g}.npz").exists()]
    if only:
        gr = [g for g in gr if g in only.split(",")]
    if limit:
        gr = gr[:limit]
    print(f"{len(gr)} granules")
    res = list(run_granule.map(gr, kwargs={"subdir": subdir}, return_exceptions=True))
    for g, r in zip(gr, res):
        print(g, r if isinstance(r, dict) else f"ERROR {repr(r)[:300]}")
    od = Path("backend/data/ch4/pre") / subdir
    od.mkdir(parents=True, exist_ok=True)
    files = fetch.remote(subdir)
    for n, b in files.items():
        (od / n).write_bytes(b)
    print(f"pulled {len(files)} files to {od}")
