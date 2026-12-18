"""XYZ map tiles from scene COG layers via rio-tiler (windowed reads, overviews)."""
from __future__ import annotations

from functools import lru_cache

from fastapi import APIRouter, HTTPException, Response
from rio_tiler.errors import TileOutsideBounds
from rio_tiler.io import Reader

from ..config import settings
from ..ingest.layers import VIRTUAL_LAYERS

router = APIRouter(prefix="/tiles", tags=["tiles"])

COLORMAPS = {"ndci": "rdylgn_r", "ndre": "rdylgn", "ndvi": "rdylgn", "ch4": "inferno", "stress": "magma"}


@lru_cache(maxsize=256)
def _tile(path: str, z: int, x: int, y: int, layer: str) -> bytes:
    from rio_tiler.colormap import cmap

    with Reader(path) as src:
        img = src.tile(x, y, z, tilesize=256)
    if img.count == 1:
        lo, hi = {"ch4": (0, 1500), "ndci": (-0.2, 0.3)}.get(layer, (-1, 1))
        img.rescale(in_range=((lo, hi),))
        return img.render(img_format="PNG", colormap=cmap.get(COLORMAPS.get(layer, "viridis")))
    return img.render(img_format="PNG")


@router.get("/{scene_id}/{layer}/{z}/{x}/{y}.png")
def tile(scene_id: str, layer: str, z: int, x: int, y: int):
    path = settings.scenes_dir / scene_id / f"{layer}.tif"
    if not path.exists() and layer in VIRTUAL_LAYERS:
        try:  # quality and severity overlays are built on first use (a fraction of a second)
            VIRTUAL_LAYERS[layer](scene_id)
        except Exception as e:
            raise HTTPException(404, f"layer could not be built: {e}")
    if not path.exists():
        raise HTTPException(404, "layer not found")
    try:
        data = _tile(str(path), z, x, y, layer)
    except TileOutsideBounds:
        return Response(status_code=204)
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=3600"})
