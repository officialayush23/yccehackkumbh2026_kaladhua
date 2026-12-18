"""SPECTRA MAPL service: Google Research / NASA JPL MAPL-EMIT methane model on a Modal GPU.

The laptop engine sends a granule id; this service fetches the EMIT L1B radiance and
observation-geometry files from NASA LP DAAC itself, runs MAPL-EMIT with MAPL's own reader
(the container has enough RAM, so no low-memory loader is needed), turns the vetted plumes into
a label raster, and returns the outputs (tens of MB). Raw NASA files and model weights are kept
in a Modal Volume, so a second run of the same granule skips the downloads.

Deploy:   modal deploy services/mapl/modal_app.py
Call:     backend/scripts/mapl_remote.py (or modal.Function.from_name("spectra-mapl", "run_granule"))
Secret:   Modal secret "earthdata" holding EARTHDATA_TOKEN (scripts/modal-setup.ps1 creates it)
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import modal

MAPL_COMMIT = "709e5940765bf83e558d6c86f45c8581fa159d39"  # same commit as the laptop environment
WEIGHTS_URL = ("https://www.kaggle.com/api/v1/models/vishalbatchu/"
               "emit-methane-plume-detection-and-quantification/tensorFlow2/default/4/download")
LPDAAC = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/EMITL1BRAD.001"
GRANULE_RE = re.compile(r"^\d{8}T\d{6}_\d{7}_\d{3}$")  # e.g. 20260402T045251_2609203_002

HERE = Path(__file__).parent
image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git", "curl")
    .pip_install(
        "tensorflow[and-cuda]==2.22.0",
        f"git+https://github.com/google-research/mapl.git@{MAPL_COMMIT}",
        "requests>=2.31",
    )
    .add_local_file(HERE.parent.parent / "backend" / "scripts" / "mapl_to_mask.py", "/root/mapl_to_mask.py")
)

app = modal.App("spectra-mapl", image=image)
cache = modal.Volume.from_name("spectra-mapl-cache", create_if_missing=True)
CACHE = Path("/cache")


def _download(url: str, out: Path, token: str) -> None:
    """Stream one NASA file into the volume. The bearer token goes only to the NASA host;
    requests drops it on the redirect to the signed S3 URL."""
    import requests

    if out.exists():
        return
    tmp = out.with_suffix(out.suffix + ".part")
    with requests.get(url, headers={"Authorization": f"Bearer {token}"}, stream=True, timeout=120) as r:
        r.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=8 << 20):
                f.write(chunk)
    tmp.rename(out)


def _weights() -> Path:
    import subprocess
    import tarfile

    model = CACHE / "models" / "mapl-emit-v4"
    if (model / "saved_model.pb").exists():
        return model
    model.mkdir(parents=True, exist_ok=True)
    tgz = CACHE / "models" / "mapl-emit-v4.tar.gz"
    subprocess.run(["curl", "-fsSL", "--retry", "5", "-o", str(tgz), WEIGHTS_URL], check=True)
    with tarfile.open(tgz) as t:
        t.extractall(model, filter="data")
    pb = next(model.rglob("saved_model.pb"))
    if pb.parent != model:
        for p in pb.parent.iterdir():
            p.rename(model / p.name)
    cache.commit()
    return model


@app.function(gpu="T4", memory=32768, cpu=4.0, timeout=3600, volumes={"/cache": cache},
              secrets=[modal.Secret.from_name("earthdata")])
def run_granule(granule: str) -> dict:
    """Run MAPL-EMIT on one EMIT L1B granule. Returns {filename: bytes} plus a run record."""
    import subprocess
    import sys

    import tensorflow as tf

    if not GRANULE_RE.match(granule):
        raise ValueError(f"not an EMIT L1B granule id: {granule!r}")
    token = os.environ["EARTHDATA_TOKEN"]
    raw = CACHE / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    rad = raw / f"EMIT_L1B_RAD_001_{granule}.nc"
    obs = raw / f"EMIT_L1B_OBS_001_{granule}.nc"
    for f in (rad, obs):
        _download(f"{LPDAAC}/EMIT_L1B_RAD_001_{granule}/{f.name}", f, token)
    cache.commit()
    model = _weights()
    t_dl = time.time() - t0

    out = Path("/tmp/out")
    out.mkdir(exist_ok=True)
    prefix = out / f"MAPL_{granule}"
    t1 = time.time()
    subprocess.run([sys.executable, "-m", "mapl.single_granule_inference", f"--model_path={model}",
                    f"--input_filepath={rad}", f"--output_filepath={prefix}"], check=True)
    t_inf = time.time() - t1
    subprocess.run([sys.executable, "/root/mapl_to_mask.py", str(prefix)], check=True)

    run = {
        "granule": granule,
        "where": "Modal",
        "gpu": [d.name for d in tf.config.list_physical_devices("GPU")],
        "mapl_commit": MAPL_COMMIT,
        "weights": "MAPL-EMIT TF SavedModel v4 (Kaggle, CC BY 4.0)",
        "reader": "MAPL netcdf_io.read_emit_netcdf (unmodified)",
        "download_seconds": round(t_dl, 1),
        "inference_seconds": round(t_inf, 1),
    }
    files = {p.name: p.read_bytes() for p in out.iterdir() if p.name.startswith(prefix.name)}
    files[f"{prefix.name}_run.json"] = json.dumps(run, indent=1).encode()
    return files


@app.local_entrypoint()
def main(granule: str, out_dir: str = "backend/data/mapl"):
    """modal run services/mapl/modal_app.py --granule 20260402T045251_2609203_002"""
    files = run_granule.remote(granule)
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (Path(out_dir) / name).write_bytes(data)
        print(f"{name}: {len(data) / 1e6:.1f} MB")
