"""NASA EMIT ingestion: search, download, orthorectify (GLT) into the pixel store.

Follows the LP DAAC EMIT-Data-Resources approach (GLT orthorectification) but
streams the swath in row slabs, so a 1.8 GB granule never sits in RAM at once.

Collections (short names, resolved through CMR at runtime, not hardcoded IDs):
  EMITL2ARFL     L2A surface reflectance + L2A mask       (agriculture, water)
  EMITL1BRAD     L1B at-sensor radiance                   (methane matched filter)
  EMITL2BCH4ENH  L2B methane enhancement + uncertainty    (validation)
  EMITL2BCH4PLM  L2B methane plume complexes              (validation)
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import h5netcdf
import numpy as np

from ..config import settings
from ..store import SceneMeta, write_scene
from .layers import write_rgb_cog

MASK_BANDS = ["cloud", "cirrus", "water", "spacecraft", "dilated_cloud", "aod550", "h2o", "aggregate"]
# bit layout of our uint8 quality mask
Q_CLOUD, Q_CIRRUS, Q_WATER, Q_DILATED, Q_AGG = 1, 2, 4, 8, 16


def login():
    """Bearer token (EARTHDATA_TOKEN) first, then username/password, then ~/.netrc."""
    import os

    import earthaccess

    if settings.earthdata_token:
        os.environ["EARTHDATA_TOKEN"] = settings.earthdata_token
        return earthaccess.login(strategy="environment")
    if settings.earthdata_username:
        os.environ["EARTHDATA_USERNAME"] = settings.earthdata_username
        os.environ["EARTHDATA_PASSWORD"] = settings.earthdata_password or ""
        return earthaccess.login(strategy="environment")
    return earthaccess.login(strategy="netrc")


def search(short_name: str, bbox: tuple[float, float, float, float], start: str, end: str, limit: int = 20):
    import earthaccess

    return earthaccess.search_data(
        short_name=short_name, bounding_box=bbox, temporal=(start, end), count=limit
    )


SKIP_PARTS = ("_UNC_",)  # uncertainty cubes are ~1.8 GB each and unused here


def download(results, dest: Path | None = None) -> list[Path]:
    """Download only the files we use (skips the uncertainty cube)."""
    import earthaccess

    dest = dest or settings.raw_dir
    urls = [u for r in results for u in r.data_links() if not any(p in u for p in SKIP_PARTS)]
    return [Path(p) for p in earthaccess.download(urls, str(dest))]


def _granule_id(path: Path) -> str:
    return re.sub(r"\.nc$", "", path.name)


def _acq_time(gid: str) -> str:
    m = re.search(r"_(\d{8}T\d{6})_", gid)
    if not m:
        return ""
    s = m.group(1)
    return f"{s[:4]}-{s[4:6]}-{s[6:8]}T{s[9:11]}:{s[11:13]}:{s[13:15]}Z"


def orthorectify(
    nc_path: Path,
    var: str,
    scene_id: str | None = None,
    bbox: tuple[float, float, float, float] | None = None,
    mask_path: Path | None = None,
    dtype=np.float16,
) -> str:
    """Write the GLT-orthorectified cube of ``var`` into the pixel store.

    bbox (lon_min, lat_min, lon_max, lat_max) optionally crops the ortho grid,
    which keeps demo scenes small on a laptop.
    """
    gid = _granule_id(nc_path)
    scene_id = scene_id or gid
    with h5netcdf.File(nc_path, "r") as f:
        data = f.variables[var]
        sbp = f.groups["sensor_band_parameters"]
        wl = np.asarray(sbp.variables["wavelengths"][:], dtype=float)
        fwhm = np.asarray(sbp.variables["fwhm"][:], dtype=float)
        good = (
            np.asarray(sbp.variables["good_wavelengths"][:]).astype(bool)
            if "good_wavelengths" in sbp.variables
            else np.ones_like(wl, bool)
        )
        loc = f.groups["location"]
        glt_x = np.asarray(loc.variables["glt_x"][:], dtype=np.int32)
        glt_y = np.asarray(loc.variables["glt_y"][:], dtype=np.int32)
        gt = [float(v) for v in f.attrs["geotransform"]]
        units = data.attrs.get("units", "")
        if isinstance(units, bytes):
            units = units.decode()
        fill = data.attrs.get("_FillValue", -9999)

        # optional crop of the ortho grid
        r0, r1, c0, c1 = 0, glt_x.shape[0], 0, glt_x.shape[1]
        if bbox:
            lon0, lat0, lon1, lat1 = bbox
            c0 = max(0, int((lon0 - gt[0]) / gt[1]))
            c1 = min(glt_x.shape[1], int(np.ceil((lon1 - gt[0]) / gt[1])))
            r0 = max(0, int((lat1 - gt[3]) / gt[5]))
            r1 = min(glt_x.shape[0], int(np.ceil((lat0 - gt[3]) / gt[5])))
            if r1 <= r0 or c1 <= c0:
                raise ValueError("bbox does not overlap granule")
            glt_x, glt_y = glt_x[r0:r1, c0:c1], glt_y[r0:r1, c0:c1]
            gt = [gt[0] + c0 * gt[1], gt[1], 0.0, gt[3] + r0 * gt[5], 0.0, gt[5]]

        rows, cols = glt_x.shape
        meta = SceneMeta(
            scene_id=scene_id,
            product=gid.split("_")[1] + gid.split("_")[2] if gid.startswith("EMIT_") else var,
            instrument="EMIT",
            granule_id=gid,
            acquired=_acq_time(gid),
            units=units,
            wavelengths=wl.tolist(),
            fwhm=fwhm.tolist(),
            good_bands=good.tolist(),
            geotransform=gt,
            crs="EPSG:4326",
            shape=[rows, cols, len(wl)],
            bbox=[gt[0], gt[3] + rows * gt[5], gt[0] + cols * gt[1], gt[3]],
            source_urls=[nc_path.name],
        )
        root, cube = write_scene(scene_id, meta, rows, cols, dtype=dtype)

        valid = (glt_x > 0) & (glt_y > 0)
        block = settings.ingest_row_block
        for br in range(0, rows, block):
            gx = glt_x[br : br + block]
            gy = glt_y[br : br + block]
            v = valid[br : br + block]
            out = np.full(gx.shape + (len(wl),), np.nan, dtype=np.float32)
            if v.any():
                sy, sx = gy[v] - 1, gx[v] - 1
                y0, y1 = int(sy.min()), int(sy.max()) + 1
                slab = np.asarray(data[y0:y1, :, :], dtype=np.float32)  # one contiguous slab read
                vals = slab[sy - y0, sx, :]
                vals[vals == fill] = np.nan
                out[v] = vals
                del slab
            cube[br : br + block] = out.astype(dtype)
        cube.flush()
        del cube

    if mask_path is not None:
        _ortho_mask(mask_path, root, (r0, r1, c0, c1))
    return scene_id


def _ortho_mask(mask_path: Path, root: Path, crop: tuple[int, int, int, int]):
    r0, r1, c0, c1 = crop
    with h5netcdf.File(mask_path, "r") as f:
        m = f.variables["mask"]
        loc = f.groups["location"]
        gx = np.asarray(loc.variables["glt_x"][:], np.int32)[r0:r1, c0:c1]
        gy = np.asarray(loc.variables["glt_y"][:], np.int32)[r0:r1, c0:c1]
        src = np.asarray(m[:, :, :5], dtype=np.float32)  # flag bands only: small
        agg = np.asarray(m[:, :, 7], dtype=np.float32)
    q = np.zeros(gx.shape, np.uint8)
    v = (gx > 0) & (gy > 0)
    sy, sx = gy[v] - 1, gx[v] - 1
    flags = src[sy, sx]
    q_v = np.zeros(sy.shape, np.uint8)
    q_v |= np.where(flags[:, 0] > 0, Q_CLOUD, 0).astype(np.uint8)
    q_v |= np.where(flags[:, 1] > 0, Q_CIRRUS, 0).astype(np.uint8)
    q_v |= np.where(flags[:, 2] > 0, Q_WATER, 0).astype(np.uint8)
    q_v |= np.where(flags[:, 4] > 0, Q_DILATED, 0).astype(np.uint8)
    q_v |= np.where(agg[sy, sx] > 0, Q_AGG, 0).astype(np.uint8)
    q[v] = q_v
    np.save(root / "mask.npy", q)


def main():
    ap = argparse.ArgumentParser(description="Ingest an EMIT granule into the SPECTRA pixel store")
    ap.add_argument("--short-name", default="EMITL2ARFL")
    ap.add_argument("--bbox", type=float, nargs=4, required=True, metavar=("LON0", "LAT0", "LON1", "LAT1"))
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--index", type=int, default=0, help="which search result to ingest")
    ap.add_argument("--crop", action="store_true", help="crop ortho grid to bbox")
    ap.add_argument("--cleanup", action="store_true", help="delete raw .nc files after ingest")
    args = ap.parse_args()

    login()
    res = search(args.short_name, tuple(args.bbox), args.start, args.end)
    if not res:
        raise SystemExit("no granules found")
    for i, r in enumerate(res):
        print(i, r["umm"]["GranuleUR"])
    files = download([res[args.index]])
    var = "radiance" if args.short_name == "EMITL1BRAD" else "reflectance"
    main_nc = next(p for p in files if "_MASK_" not in p.name and "_UNC_" not in p.name and "_OBS_" not in p.name)
    mask_nc = next((p for p in files if "_MASK_" in p.name), None)
    dtype = np.float32 if var == "radiance" else np.float16
    sid = orthorectify(main_nc, var, bbox=tuple(args.bbox) if args.crop else None, mask_path=mask_nc, dtype=dtype)
    if var == "reflectance":
        write_rgb_cog(sid)
        from .layers import write_mission_indices

        write_mission_indices(sid)
    if args.cleanup:
        for p in files:
            p.unlink(missing_ok=True)
    print("ingested", sid)


if __name__ == "__main__":
    main()
