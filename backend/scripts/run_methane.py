"""Run the column-wise CH4 matched filter on an EMIT L1B granule, orthorectify
the enhancement with the granule's GLT, and save it into an existing scene.

  python -m scripts.run_methane --l1b data/raw/EMIT_L1B_RAD_....nc --scene <scene_id>
"""
import argparse

import h5netcdf
import numpy as np

from spectra.config import settings
import rasterio

from spectra.ingest.layers import _finish_cog, _profile
from spectra.store import SceneMeta
from spectra.science.methane import run_swath


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--l1b", required=True)
    ap.add_argument("--scene", required=True, help="scene_id whose grid to write into (same granule)")
    a = ap.parse_args()

    enh, info = run_swath(a.l1b)
    with h5netcdf.File(a.l1b, "r") as f:
        gx = np.asarray(f.groups["location"].variables["glt_x"][:], np.int32)
        gy = np.asarray(f.groups["location"].variables["glt_y"][:], np.int32)
    ortho = np.full(gx.shape, np.nan, np.float32)
    v = (gx > 0) & (gy > 0)
    ortho[v] = enh[gy[v] - 1, gx[v] - 1]

    root = settings.scenes_dir / a.scene
    rows, cols = np.load(root / "cube.npy", mmap_mode="r").shape[:2]
    if ortho.shape != (rows, cols):
        raise SystemExit(f"grid mismatch {ortho.shape} vs scene {(rows, cols)}: ingest the full (uncropped) granule")
    np.save(root / "ch4.npy", ortho)
    meta = SceneMeta.load(root / "meta.json")
    with rasterio.open(root / "ch4.tif", "w", **_profile(meta, 1, "float32")) as dst:
        dst.write(ortho[None])
    _finish_cog(root / "ch4.tif")
    if "ch4" not in meta.layers:
        meta.layers.append("ch4")
        meta.save(root / "meta.json")
    print(info)


if __name__ == "__main__":
    main()
