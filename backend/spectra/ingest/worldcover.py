"""ESA WorldCover 10 m (2021, v200) resampled onto a scene's grid.

Used two ways:
  - context masks (cropland gate for agriculture, built-up for roof confounders)
  - independent labels for the confounder evaluation (not derived from our classifier
    or from the product masks we use for rejection)
"""
from __future__ import annotations

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT

from ..config import settings
from ..store import SceneMeta

CLASSES = {10: "tree", 20: "shrub", 30: "grass", 40: "cropland", 50: "built_up", 60: "bare", 70: "snow",
           80: "water", 90: "wetland", 95: "mangrove", 100: "moss"}


def _stac_hrefs(bbox) -> list[str]:
    import planetary_computer as pc
    import pystac_client

    cat = pystac_client.Client.open("https://planetarycomputer.microsoft.com/api/stac/v1", modifier=pc.sign_inplace)
    return [i.assets["map"].href for i in cat.search(collections=["esa-worldcover"], bbox=bbox).items() if "2021" in i.id]


def attach(scene_id: str, sources: list[str] | None = None) -> str:
    """sources: local WorldCover 2021 rasters (any CRS) to use instead of the Planetary Computer tiles."""
    root = settings.scenes_dir / scene_id
    meta = SceneMeta.load(root / "meta.json")
    hrefs = sources or _stac_hrefs(meta.bbox)
    if not hrefs:
        raise RuntimeError("no WorldCover tile covers this scene")
    rows, cols = meta.shape[:2]
    gt = meta.geotransform
    dst_t = Affine(gt[1], gt[2], gt[0], gt[4], gt[5], gt[3])
    out = np.zeros((rows, cols), np.uint8)
    for href in hrefs:  # a scene can straddle two 3x3 degree tiles
        with rasterio.open(href) as src, WarpedVRT(
            src, crs=meta.crs, transform=dst_t, width=cols, height=rows, resampling=Resampling.mode
        ) as vrt:
            a = vrt.read(1)
            out = np.where(out == 0, a, out)
    np.save(root / "worldcover.npy", out)
    if "worldcover" not in meta.layers:
        meta.layers.append("worldcover")
        meta.save(root / "meta.json")
    return str(root / "worldcover.npy")


if __name__ == "__main__":
    import sys

    for sid in sys.argv[1:]:
        print(attach(sid))
