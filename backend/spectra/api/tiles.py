"""XYZ map tiles from scene COG layers via rio-tiler (windowed reads, overviews)."""
from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, HTTPException, Response
from rio_tiler.errors import TileOutsideBounds
from rio_tiler.io import Reader

from ..config import settings
from ..ingest.layers import ensure_layer

router = APIRouter(prefix="/tiles", tags=["tiles"])

COLORMAPS = {"ndci": "rdylgn_r", "ndre": "rdylgn", "ndvi": "rdylgn", "ch4": "inferno", "stress": "magma"}


@lru_cache(maxsize=256)
def _tile(path: str, z: int, x: int, y: int, layer: str) -> bytes:
    from rio_tiler.colormap import cmap
    from rio_tiler.utils import render

    from ..layer_stats import LEGENDS

    with Reader(path) as src:
        img = src.tile(x, y, z, tilesize=256)
    leg = LEGENDS.get(layer)
    if img.count == 1 and leg and leg["unit"] == "index":
        # the same colour classes as the legend and the stats card beside the map
        import numpy as np

        v = img.data[0].astype(np.float32)
        ok = (img.mask > 0) & np.isfinite(v)
        rgb = np.zeros((3, *v.shape), np.uint8)
        alpha = np.zeros(v.shape, np.uint8)
        for lo, hi, col, _, _ in leg["classes"]:
            sel = ok & (v >= lo) & (v < hi)
            for i in range(3):
                rgb[i][sel] = int(col[1 + 2 * i: 3 + 2 * i], 16)
            alpha[sel] = 210
        # cloud, cirrus or shadow on this pass: grey stripes, "not scored" (see ingest.layers.CLOUD_VALUE)
        cl = ok & (v <= -8.5)
        if cl.any():
            yy, xx = np.indices(v.shape)
            stripe = ((yy + xx) // 4) % 2 == 0
            for i, c in enumerate((176, 186, 196)):
                rgb[i][cl] = np.where(stripe[cl], c, 235)
            alpha[cl] = 200
        return render(rgb, mask=alpha, img_format="PNG")
    if img.count == 1:
        lo, hi = {"ch4": (0, 1500), "ndci": (-0.2, 0.3)}.get(layer, (-1, 1))
        img.rescale(in_range=((lo, hi),))
        return img.render(img_format="PNG", colormap=cmap.get(COLORMAPS.get(layer, "viridis")))
    return img.render(img_format="PNG")


@router.get("/{scene_id}/{layer}/{z}/{x}/{y}.png")
def tile(scene_id: str, layer: str, z: int, x: int, y: int):
    path = settings.scenes_dir / scene_id / f"{layer}.tif"
    if not path.exists():
        try:  # quality and severity overlays: built once, under a lock, if the startup prebuild has not reached them yet
            ensure_layer(scene_id, layer)
        except Exception as e:
            raise HTTPException(404, f"layer could not be built: {e}")
    if not path.exists():
        raise HTTPException(404, "layer not found")
    try:
        data = _tile(str(path), z, x, y, layer)
    except TileOutsideBounds:
        return Response(status_code=204)
    except Exception as e:  # a layer file left half-written by an old crash: rebuild it once, then retry
        if layer not in ("quality", "severity", "algae", "mud", "weed"):
            raise
        path.unlink(missing_ok=True)
        _tile.cache_clear()
        ensure_layer(scene_id, layer)
        try:
            data = _tile(str(path), z, x, y, layer)
        except TileOutsideBounds:
            return Response(status_code=204)
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=3600"})
