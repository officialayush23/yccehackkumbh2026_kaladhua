"""Derived map layers written as Cloud-Optimised GeoTIFFs for fast tiling.

Layers are computed block by block from the memmap cube and are real band math
on the ingested scene, never pre-rendered pictures.
"""
from __future__ import annotations

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine

from ..config import settings
from ..store import SceneMeta

RGB_NM = (650.0, 560.0, 470.0)
FALSE_NM = (860.0, 650.0, 560.0)
SWIR_NM = (2200.0, 860.0, 650.0)


def band_index(wavelengths, nm: float) -> int:
    return int(np.argmin(np.abs(np.asarray(wavelengths) - nm)))


def _profile(meta: SceneMeta, count: int, dtype: str):
    gt = meta.geotransform
    return dict(
        driver="GTiff",
        height=meta.shape[0],
        width=meta.shape[1],
        count=count,
        dtype=dtype,
        crs=meta.crs,
        transform=Affine(gt[1], gt[2], gt[0], gt[4], gt[5], gt[3]),
        tiled=True,
        blockxsize=256,
        blockysize=256,
        compress="deflate",
        nodata=0 if dtype == "uint8" else np.nan,
    )


def _finish_cog(path):
    with rasterio.open(path, "r+") as ds:
        ds.build_overviews([2, 4, 8, 16], Resampling.average)
        ds.update_tags(ns="rio_overview", resampling="average")


def write_composite(scene_id: str, name: str, nms: tuple[float, float, float]) -> str:
    root = settings.scenes_dir / scene_id
    meta = SceneMeta.load(root / "meta.json")
    cube = np.load(root / "cube.npy", mmap_mode="r")
    idx = [band_index(meta.wavelengths, n) for n in nms]

    # robust stretch from a strided sample, not the whole cube
    sample = np.asarray(cube[::8, ::8][:, :, idx], dtype=np.float32)
    lo = np.nanpercentile(sample, 2, axis=(0, 1))
    hi = np.nanpercentile(sample, 98, axis=(0, 1))

    path = root / f"{name}.tif"
    with rasterio.open(path, "w", **_profile(meta, 3, "uint8")) as dst:
        for r in range(0, meta.shape[0], 256):
            blk = np.asarray(cube[r : r + 256][:, :, idx], dtype=np.float32)
            scaled = np.clip((blk - lo) / np.maximum(hi - lo, 1e-6), 0, 1) * 254 + 1
            scaled[np.isnan(blk)] = 0
            arr = np.moveaxis(scaled.astype(np.uint8), 2, 0)
            dst.write(arr, window=((r, r + arr.shape[1]), (0, meta.shape[1])))
    _finish_cog(path)
    if name not in meta.layers:
        meta.layers.append(name)
        meta.save(root / "meta.json")
    return str(path)


CLOUD_VALUE = -9.0  # written into index layers where the scene's mask says cloud, cirrus or shadow: drawn as "not scored"
CLOUD_BITS = 1 | 2 | 32


def write_index(scene_id: str, name: str, fn) -> str:
    """fn(block[h,w,b], wavelengths) -> float32[h,w]. Cloud, cirrus and shadow pixels get CLOUD_VALUE, so the map
    never colours a cloud as low chlorophyll or dry soil; the stats already skip them."""
    root = settings.scenes_dir / scene_id
    meta = SceneMeta.load(root / "meta.json")
    cube = np.load(root / "cube.npy", mmap_mode="r")
    mask = np.load(root / "mask.npy", mmap_mode="r") if (root / "mask.npy").exists() else None
    path = root / f"{name}.tif"
    with rasterio.open(path, "w", **_profile(meta, 1, "float32")) as dst:
        for r in range(0, meta.shape[0], 256):
            blk = np.asarray(cube[r : r + 256], dtype=np.float32)
            out = fn(blk, meta.wavelengths).astype(np.float32)
            if mask is not None:
                out[(np.asarray(mask[r : r + 256]) & CLOUD_BITS) > 0] = CLOUD_VALUE
            dst.write(out[None], window=((r, r + out.shape[0]), (0, meta.shape[1])))
    _finish_cog(path)
    if name not in meta.layers:
        meta.layers.append(name)
        meta.save(root / "meta.json")
    return str(path)


def write_rgb_cog(scene_id: str):
    write_composite(scene_id, "rgb", RGB_NM)
    write_composite(scene_id, "falsecolor", FALSE_NM)
    write_composite(scene_id, "swir", SWIR_NM)


def _nd_fn(a_nm: float, b_nm: float):
    def fn(blk, wl):
        a, b = blk[..., band_index(wl, a_nm)], blk[..., band_index(wl, b_nm)]
        with np.errstate(divide="ignore", invalid="ignore"):
            return (a - b) / (a + b)

    return fn


MISSION_INDICES = {
    "ndvi": (860.0, 665.0),
    "ndre": (790.0, 720.0),  # S2: B07/B05 nearest
    "ndmi": (860.0, 1610.0),
    "ndci": (705.0, 665.0),
    "ndti": (665.0, 560.0),
    "mndwi": (560.0, 1610.0),
}


def write_mission_indices(scene_id: str):
    for name, (a, b) in MISSION_INDICES.items():
        write_index(scene_id, name, _nd_fn(a, b))


QUALITY_COLORS = {  # SPECTRA quality bit -> RGB (0,0,0 = transparent)
    1: (0, 200, 255),      # cloud: cyan, so it stands out over a white cloud in true colour
    2: (160, 235, 255),    # cirrus
    32: (130, 60, 200),    # cloud shadow
    4: (0, 60, 150),       # water
    128: (0, 0, 0),        # no data stays transparent
}
SEVERITY_COLORS = {1: (46, 125, 50), 2: (253, 216, 53), 3: (245, 124, 0), 4: (198, 40, 40)}  # healthy, watch, moderate, severe


def _write_rgb(scene_id: str, name: str, rgb: np.ndarray) -> str:
    """Written under a temporary name and swapped in whole, so a reader never opens a half-written file."""
    import os
    import uuid

    root = settings.scenes_dir / scene_id
    meta = SceneMeta.load(root / "meta.json")
    path = root / f"{name}.tif"
    tmp = root / f".{name}.{uuid.uuid4().hex[:8]}.tmp.tif"
    with rasterio.open(tmp, "w", **_profile(meta, 3, "uint8")) as dst:
        dst.write(np.moveaxis(rgb, 2, 0))
    _finish_cog(tmp)
    os.replace(tmp, path)
    return str(path)


def write_quality(scene_id: str) -> str:
    """Cloud / cirrus / shadow / water as a coloured overlay (clear land transparent)."""
    q = np.load(settings.scenes_dir / scene_id / "mask.npy")
    rgb = np.zeros((*q.shape, 3), np.uint8)
    for bit in (4, 32, 2, 1):  # later wins: cloud drawn over water
        rgb[(q & bit) > 0] = QUALITY_COLORS[bit]
    return _write_rgb(scene_id, "quality", rgb)


def write_severity(scene_id: str) -> str:
    """Crop severity classes for one Sentinel-2 date (needs the other dates for multi-date differencing)."""
    from ..science import temporal

    sev = temporal.severity_map(scene_id)["severity"]
    rgb = np.zeros((*sev.shape, 3), np.uint8)
    for k, c in SEVERITY_COLORS.items():
        rgb[sev == k] = c
    return _write_rgb(scene_id, "severity", rgb)


def _lake_rgb(scene_id: str, paint) -> np.ndarray:
    """Colour only inside the lakes (water on >= 40% of clear dates); land stays transparent."""
    from .. import answers
    from ..science import temporal

    stack = tuple(answers._s2_ids(scene_id))
    lakes = answers._lake_footprints(stack)
    a = temporal.scene_arrays(scene_id)
    from scipy import ndimage

    inside = np.zeros(a["ndvi"].shape, bool)
    for L in lakes:
        inside |= L["mask"]
    shore = inside & ~ndimage.binary_erosion(inside, iterations=1)
    cloud = (a["q"] & (temporal.Q_CLOUD | temporal.Q_CIRRUS | temporal.Q_SHADOW)) > 0
    rgb = np.zeros((*inside.shape, 3), np.uint8)
    paint(rgb, a, inside & ~cloud & ~shore)  # the shore ring mixes bank and water: left as the photo
    rgb[inside & cloud] = QUALITY_COLORS[1]  # cloud over a lake: shown as cloud, never scored
    return rgb


ALGAE_COLORS = [(-9, 0.0, (46, 125, 50)), (0.0, 0.1, (253, 216, 53)), (0.1, 0.2, (245, 124, 0)), (0.2, 9, (198, 40, 40))]


def write_algae(scene_id: str) -> str:
    """Algae classes (NDCI) on open water only: green low, yellow moderate, orange high, red bloom risk; weed shown as bright green."""
    def paint(rgb, a, m):
        weed = m & (a["ndvi"] > 0.3)
        for lo, hi, c in ALGAE_COLORS:
            rgb[m & ~weed & (a["ndci"] >= lo) & (a["ndci"] < hi)] = c
        rgb[weed] = (118, 255, 3)
    return _write_rgb(scene_id, "algae", _lake_rgb(scene_id, paint))


def write_mud(scene_id: str) -> str:
    """Muddiness (NDTI) on open water only: blue clear, tan slightly turbid, brown turbid."""
    def paint(rgb, a, m):
        w = m & (a["ndvi"] <= 0.3)
        rgb[w & (a["ndti"] < 0)] = (2, 119, 189)
        rgb[w & (a["ndti"] >= 0) & (a["ndti"] < 0.1)] = (215, 180, 120)
        rgb[w & (a["ndti"] >= 0.1)] = (121, 85, 72)
    return _write_rgb(scene_id, "mud", _lake_rgb(scene_id, paint))


def write_weed(scene_id: str) -> str:
    """Floating weed (green vegetation, NDVI > 0.3) inside the lake outlines; open water in blue."""
    def paint(rgb, a, m):
        rgb[m & (a["ndvi"] > 0.3)] = (118, 255, 3)
        rgb[m & (a["ndvi"] <= 0.3)] = (2, 119, 189)
    return _write_rgb(scene_id, "weed", _lake_rgb(scene_id, paint))


VIRTUAL_LAYERS = {"quality": write_quality, "severity": write_severity, "algae": write_algae, "mud": write_mud, "weed": write_weed}

_build_lock = __import__("threading").Lock()


def ensure_layer(scene_id: str, layer: str) -> bool:
    """Build a derived overlay once, even when the map asks for many tiles at the same moment."""
    path = settings.scenes_dir / scene_id / f"{layer}.tif"
    if path.exists():
        return True
    if layer not in VIRTUAL_LAYERS:
        return False
    with _build_lock:
        if not path.exists():  # another request may have built it while this one waited
            VIRTUAL_LAYERS[layer](scene_id)
    return path.exists()


def prebuild_all() -> None:
    """Build every scene's quality and severity overlay in the background when the engine starts."""
    import logging

    log = logging.getLogger("spectra.layers")
    for root in sorted(settings.scenes_dir.glob("*")):
        if not (root / "meta.json").exists():
            continue
        for layer in ("quality", "severity", "algae", "mud", "weed"):
            if layer == "quality" and not (root / "mask.npy").exists():
                continue
            if layer in ("severity", "algae", "mud", "weed") and not (root / "scl.npy").exists():
                continue
            try:
                ensure_layer(root.name, layer)
            except Exception as e:
                log.warning("could not build %s for %s: %s", layer, root.name, e)
