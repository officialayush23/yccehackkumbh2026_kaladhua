"""Import already-downloaded Sentinel-2, EMIT and WorldCover files into the pixel store.

Same code paths as a live ingest (sentinel2.ingest_item, emit.orthorectify, layers,
worldcover.attach); only the file locations differ. Expected source layout:

  <src>/_manifest.json                              per-file status and byte counts
  <src>/s2/<tile>/<date>_<item id>/stac_item.json   Planetary Computer STAC item (provenance)
  <src>/s2/<tile>/<date>_<item id>/scene.json       AOI bbox
  <src>/s2/<tile>/<date>_<item id>/B01..B12,B8A,SCL.tif
  <src>/emit/l2a_v002/<granule>/EMIT_L2A_RFL_*.nc, EMIT_L2A_MASK_*.nc [, EMIT_L2A_RFLUNCERT_*.nc]
  <src>/worldcover/*.tif                            WorldCover 2021 covering the AOI

Finished scenes are skipped, so the import is safe to re-run.

  python -m scripts.import_local --src "D:\\nagpur hacks\\datasets\\SDG-01"
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from spectra.config import settings
from spectra.ingest import emit, layers, sentinel2, worldcover


def _check_manifest(src: Path, files: list[Path]) -> None:
    """Refuse partial downloads: every file must be marked done with the byte count on disk."""
    manifest = json.loads((src / "_manifest.json").read_text())["files"]
    for p in files:
        key = p.relative_to(src).as_posix()
        entry = manifest.get(key)
        if entry is None or entry.get("status") != "done":
            raise SystemExit(f"{key}: not marked done in _manifest.json")
        if entry.get("bytes") is not None and entry["bytes"] != p.stat().st_size:
            raise SystemExit(f"{key}: {p.stat().st_size} bytes on disk, manifest says {entry['bytes']}")


def _done(scene_id: str) -> bool:
    return (settings.scenes_dir / scene_id / "worldcover.npy").exists()


def import_s2(src: Path, scene_dir: Path, wc: list[str]) -> str:
    import pystac

    item = pystac.Item.from_dict(json.loads((scene_dir / "stac_item.json").read_text()))
    if _done(item.id):
        print("already imported", item.id)
        return item.id
    tifs = [scene_dir / f"{b}.tif" for b in sentinel2.BANDS + ["SCL"]]
    _check_manifest(src, tifs)
    for b, p in zip(sentinel2.BANDS + ["SCL"], tifs):
        item.assets[b].href = str(p)
    bbox = tuple(json.loads((scene_dir / "scene.json").read_text())["aoi_bbox_wgs84"])
    print("importing", item.id, item.properties["eo:cloud_cover"])
    sid = sentinel2.ingest_item(item, bbox)
    worldcover.attach(sid, wc)
    return sid


def import_emit(src: Path, granule_dir: Path, bbox, wc: list[str]) -> str:
    main = next(granule_dir.glob("EMIT_L2A_RFL_*.nc"))
    sid = emit._granule_id(main)
    if _done(sid):
        print("already imported", sid)
        return sid
    mask = next(granule_dir.glob("EMIT_L2A_MASK_*.nc"), None)
    unc = next(granule_dir.glob("EMIT_L2A_RFLUNCERT_*.nc"), None)
    _check_manifest(src, [p for p in (main, mask, unc) if p is not None])
    print("importing", sid, "cropped to", bbox)
    emit.orthorectify(main, "reflectance", bbox=bbox, mask_path=mask, dtype=np.float16)
    if unc is not None:
        crop = json.loads((settings.scenes_dir / sid / "crop.json").read_text())
        emit.ortho_uncertainty(unc, sid, tuple(crop))
    layers.write_rgb_cog(sid)
    layers.write_mission_indices(sid)
    worldcover.attach(sid, wc)
    return sid


def main():
    ap = argparse.ArgumentParser(description="Import local Sentinel-2 / EMIT / WorldCover files into the SPECTRA pixel store")
    ap.add_argument("--src", type=Path, required=True, help="folder holding _manifest.json, s2/, emit/, worldcover/")
    ap.add_argument("--bbox", type=float, nargs=4, metavar=("LON0", "LAT0", "LON1", "LAT1"),
                    help="EMIT crop (default: the Sentinel-2 AOI from scene.json)")
    ap.add_argument("--skip-emit", action="store_true")
    a = ap.parse_args()
    src = a.src.resolve()

    wc = sorted(str(p) for p in (src / "worldcover").glob("*.tif"))
    if not wc:
        raise SystemExit("no WorldCover raster under worldcover/")
    _check_manifest(src, [Path(p) for p in wc])

    s2_dirs = sorted(d for d in (src / "s2").glob("*/*") if (d / "stac_item.json").exists())
    for d in s2_dirs:
        print("->", import_s2(src, d, wc))

    if not a.skip_emit:
        bbox = tuple(a.bbox) if a.bbox else (
            tuple(json.loads((s2_dirs[0] / "scene.json").read_text())["aoi_bbox_wgs84"]) if s2_dirs else None)
        if bbox is None:
            raise SystemExit("no Sentinel-2 AOI to crop EMIT to; pass --bbox")
        for d in sorted((src / "emit").glob("l2a_*/EMIT_L2A_RFL_*")):
            print("->", import_emit(src, d, bbox, wc))


if __name__ == "__main__":
    main()
