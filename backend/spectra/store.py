"""Pixel-interleaved scene store.

Each ingested scene lives in ``data/scenes/<scene_id>/``:

- ``cube.npy``: (rows, cols, bands) memmap, so one pixel's full spectrum is one
  contiguous record and a click costs a single small disk read.
- ``meta.json``: wavelengths, fwhm, good-band mask, geotransform, CRS, provenance.
- ``mask.npy`` (optional): (rows, cols) uint8 quality bit-flags from the product.
- ``*.tif``: COG layers (RGB, false colour, indices) for map tiles.

Nothing here loads a whole cube into RAM.
"""
from __future__ import annotations

import json
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .config import settings


@dataclass
class SceneMeta:
    scene_id: str
    product: str  # e.g. EMITL2ARFL, EMITL1BRAD, S2L2A
    instrument: str
    granule_id: str
    acquired: str  # ISO datetime
    units: str
    wavelengths: list[float]
    fwhm: list[float]
    good_bands: list[bool]
    geotransform: list[float]  # GDAL order: x0, dx, 0, y0, 0, dy
    crs: str
    shape: list[int]  # rows, cols, bands
    nodata: float = float("nan")
    bbox: list[float] = field(default_factory=list)  # minx, miny, maxx, maxy
    layers: list[str] = field(default_factory=list)
    source_urls: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> "SceneMeta":
        m = cls(**json.loads(path.read_text()))
        if not m.acquired:  # older EMIT metadata: the date is in the granule id
            import re

            t = re.search(r"_(\d{8}T\d{6})(?:_|$)", m.granule_id or m.scene_id)
            if t:
                s = t.group(1)
                m.acquired = f"{s[:4]}-{s[4:6]}-{s[6:8]}T{s[9:11]}:{s[11:13]}:{s[13:15]}Z"
        return m

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(self.__dict__, indent=1))


class Scene:
    def __init__(self, root: Path):
        self.root = root
        self.meta = SceneMeta.load(root / "meta.json")
        self.cube = np.load(root / "cube.npy", mmap_mode="r")
        unc_path = root / "unc.npy"
        self.unc = np.load(unc_path, mmap_mode="r") if unc_path.exists() else None
        self.ch4 = {n: np.load(root / f"{n}.npy", mmap_mode="r") for n in ("ch4", "ch4_ref", "ch4_unc", "ch4_sens") if (root / f"{n}.npy").exists()}
        mask_path = root / "mask.npy"
        self.mask = np.load(mask_path, mmap_mode="r") if mask_path.exists() else None
        gt = self.meta.geotransform
        self._x0, self._dx, self._y0, self._dy = gt[0], gt[1], gt[3], gt[5]
        self._fwd = self._inv = None
        if self.meta.crs.upper() != "EPSG:4326":  # e.g. Sentinel-2 UTM grids
            from pyproj import Transformer

            self._fwd = Transformer.from_crs("EPSG:4326", self.meta.crs, always_xy=True)
            self._inv = Transformer.from_crs(self.meta.crs, "EPSG:4326", always_xy=True)

    def lonlat_to_rc(self, x: float, y: float) -> tuple[int, int] | None:
        if self._fwd is not None:
            x, y = self._fwd.transform(x, y)
        col = int(np.floor((x - self._x0) / self._dx))
        row = int(np.floor((y - self._y0) / self._dy))
        rows, cols, _ = self.cube.shape
        if 0 <= row < rows and 0 <= col < cols:
            return row, col
        return None

    def rc_to_lonlat(self, row: int, col: int) -> tuple[float, float]:
        x, y = self._x0 + (col + 0.5) * self._dx, self._y0 + (row + 0.5) * self._dy
        if self._inv is not None:
            x, y = self._inv.transform(x, y)
        return (float(x), float(y))

    def spectrum(self, row: int, col: int) -> np.ndarray:
        return np.asarray(self.cube[row, col, :], dtype=np.float32)

    def window(self, row: int, col: int, radius: int) -> np.ndarray:
        r0, c0 = max(0, row - radius), max(0, col - radius)
        return np.asarray(self.cube[r0 : row + radius + 1, c0 : col + radius + 1, :], dtype=np.float32)


class SceneCache:
    """Bounded LRU of open memmaps. Evicted scenes release their file handles."""

    def __init__(self, capacity: int):
        self.capacity = capacity
        self._items: OrderedDict[str, Scene] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, scene_id: str) -> Scene:
        with self._lock:
            if scene_id in self._items:
                self._items.move_to_end(scene_id)
                return self._items[scene_id]
            root = settings.scenes_dir / scene_id
            if not (root / "meta.json").exists():
                raise KeyError(scene_id)
            scene = Scene(root)
            self._items[scene_id] = scene
            while len(self._items) > self.capacity:
                _, old = self._items.popitem(last=False)
                del old
            return scene

    def list(self) -> list[SceneMeta]:
        out = []
        for d in sorted(settings.scenes_dir.iterdir()):
            if (d / "meta.json").exists():
                out.append(SceneMeta.load(d / "meta.json"))
        return out


cache = SceneCache(settings.max_cached_scenes)


def write_scene(scene_id: str, meta: SceneMeta, rows: int, cols: int, dtype=np.float16):
    """Create an empty memmap cube for an ingest writer to fill block by block."""
    root = settings.scenes_dir / scene_id
    root.mkdir(parents=True, exist_ok=True)
    cube = np.lib.format.open_memmap(
        root / "cube.npy", mode="w+", dtype=dtype, shape=(rows, cols, len(meta.wavelengths))
    )
    meta.shape = [rows, cols, len(meta.wavelengths)]
    meta.save(root / "meta.json")
    return root, cube


class Timer:
    def __init__(self):
        self.t0 = time.perf_counter()

    @property
    def ms(self) -> float:
        return round((time.perf_counter() - self.t0) * 1000, 2)
