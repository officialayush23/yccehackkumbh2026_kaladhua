"""Run MAPL-EMIT inference with a low-memory EMIT loader.

MAPL's own reader loads the whole netCDF into RAM, decodes it with xarray, then builds the
orthorectified cube plus a NaN-free copy: about 12 GB peak for one granule, which fails on a
16 GB laptop. This replacement returns exactly the same arrays (same order, dtypes, fill rules)
but orthorectifies straight from disk in blocks of detector rows: peak is the output cube
(~4.3 GB float32) plus one 128-row block.

Usage (inside the MAPL environment): same flags as mapl.single_granule_inference
  python mapl_lowmem.py --model_path ... --input_filepath EMIT_L1B_RAD_....nc --output_filepath PREFIX
"""
from __future__ import annotations

import math

import netCDF4
import numpy as np

BLOCK_ROWS = 128


def _epsg(gt, proj):
    if isinstance(proj, str) and proj.startswith("EPSG:32"):
        return proj
    zone = math.floor((gt[0] + 180) / 6) + 1
    return f"EPSG:{(32600 if gt[3] >= 0 else 32700) + zone}"


def lean_read_emit_netcdf(input_path: str, window: tuple[int, int, int, int] | None = None):
    """window = (R0, R1, C0, C1) on the orthorectified grid: only that part is filled and returned, so a wide
    swath needs memory for the area of interest only. The values equal reading everything and cropping."""
    obs_path = input_path.replace("_L1B_RAD", "_L1B_OBS")
    with netCDF4.Dataset(input_path) as ds:
        ds.set_auto_mask(False)
        attrs = ds.ncattrs()
        gt = tuple(float(v) for v in ds.getncattr("geotransform")) if "geotransform" in attrs else (0.0, 60.0, 0.0, 0.0, 0.0, -60.0)
        proj = ds.getncattr("spatial_ref") if "spatial_ref" in attrs else None
        loc = ds.groups["location"]
        gx = np.nan_to_num(np.asarray(loc.variables["glt_x"][:], dtype=np.float64), nan=0).astype(np.int64)
        gy = np.nan_to_num(np.asarray(loc.variables["glt_y"][:], dtype=np.float64), nan=0).astype(np.int64)
        rad = ds.variables["radiance"]
        h0, w0, nb = rad.shape
        ct = np.asarray(ds.variables["crosstrack"][:]) if "crosstrack" in ds.variables else np.arange(w0)

        R0, R1, C0, C1 = window if window else (0, gx.shape[0], 0, gx.shape[1])
        valid_glt = (gx != 0) & (gy != 0)
        valid_glt[:R0] = False
        valid_glt[R1:] = False
        valid_glt[:, :C0] = False
        valid_glt[:, C1:] = False
        vr, vc = np.nonzero(valid_glt)
        sy, sx = gy[valid_glt] - 1, gx[valid_glt] - 1
        vr, vc = vr - R0, vc - C0
        shape = (R1 - R0, C1 - C0)

        out = np.zeros((*shape, nb), np.float32)
        good = np.zeros(shape, bool)
        for r0 in range(0, h0, BLOCK_ROWS):
            sel = (sy >= r0) & (sy < r0 + BLOCK_ROWS)
            if not sel.any():
                continue
            block = np.asarray(rad[r0:r0 + BLOCK_ROWS], dtype=np.float32)
            vals = block[sy[sel] - r0, sx[sel]]
            ok = np.all(np.isfinite(vals) & (vals != -9999), axis=-1)
            vals[~ok] = 0.0
            out[vr[sel], vc[sel]] = vals
            good[vr[sel], vc[sel]] = ok
            del block, vals

    with netCDF4.Dataset(obs_path) as ds:
        ds.set_auto_mask(False)
        obs = ds.variables["obs"]
        sensor = np.asarray(obs[:, :, 2], dtype=np.float32)
        sun = np.asarray(obs[:, :, 4], dtype=np.float32)
        oloc = ds.groups["location"]  # OBS carries its own GLT (identical to RAD's in real granules)
        ox = np.nan_to_num(np.asarray(oloc.variables["glt_x"][:], dtype=np.float64), nan=0).astype(np.int64)
        oy = np.nan_to_num(np.asarray(oloc.variables["glt_y"][:], dtype=np.float64), nan=0).astype(np.int64)
    ov = (ox != 0) & (oy != 0)
    ov[:R0] = False
    ov[R1:] = False
    ov[:, :C0] = False
    ov[:, C1:] = False
    ovr, ovc = np.nonzero(ov)
    osy, osx = oy[ov] - 1, ox[ov] - 1
    ovr, ovc = ovr - R0, ovc - C0

    def ortho2(a):
        o = np.full(shape, np.nan, np.float32)
        v = a[osy, osx]
        v[v == -9999] = np.nan
        o[ovr, ovc] = v
        return np.nan_to_num(o, nan=0.0)

    ct_o = np.full(shape, -9999, np.float32)
    ct_o[vr, vc] = ct[sx]
    return out, ortho2(sun), ortho2(sensor), ct_o, _epsg(gt, proj), gt, good.astype(np.uint8)[..., None]


if __name__ == "__main__":
    from absl import app
    from mapl import netcdf_io, single_granule_inference as sgi

    netcdf_io.read_emit_netcdf = lean_read_emit_netcdf
    app.run(sgi.main)
