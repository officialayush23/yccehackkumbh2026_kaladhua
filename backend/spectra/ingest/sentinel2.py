"""ESA Sentinel-2 L2A ingestion from Microsoft Planetary Computer (keyless STAC).

Reads only the requested bbox from each band's COG (HTTP range requests), at a
common 20 m grid, into the same pixel-interleaved store as EMIT. 12 bands ->
a 12-point "spectrum" per pixel, plus SCL as the quality mask.
"""
from __future__ import annotations

import argparse
import hashlib
import json

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import transform_bounds
from rasterio.windows import from_bounds

from ..config import settings
from ..store import SceneMeta, write_scene
from .layers import write_mission_indices, write_rgb_cog

STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
BANDS = ["B01", "B02", "B03", "B04", "B05", "B06", "B07", "B08", "B8A", "B09", "B11", "B12"]
# Sentinel-2A central wavelengths / bandwidths (nm), ESA MSI spectral response
WL = [442.7, 492.4, 559.8, 664.6, 704.1, 740.5, 782.8, 832.8, 864.7, 945.1, 1613.7, 2202.4]
FWHM = [21, 66, 36, 31, 15, 15, 20, 106, 21, 20, 91, 175]
RES = 20.0

# SCL classes -> our quality bits (same bits as EMIT mask)
Q_CLOUD, Q_CIRRUS, Q_WATER, Q_DILATED, Q_AGG, Q_SHADOW, Q_SNOW, Q_NODATA = 1, 2, 4, 8, 16, 32, 64, 128
SCL_MAP = {0: Q_NODATA, 1: Q_NODATA, 3: Q_SHADOW, 6: Q_WATER, 8: Q_CLOUD, 9: Q_CLOUD, 10: Q_CIRRUS, 11: Q_SNOW}


def search(bbox, start: str, end: str, max_cloud: float = 30, limit: int = 20, min_cloud: float | None = None):
    import planetary_computer as pc
    import pystac_client

    cat = pystac_client.Client.open(STAC, modifier=pc.sign_inplace)
    items = cat.search(
        collections=["sentinel-2-l2a"], bbox=bbox, datetime=f"{start}/{end}",
        query={"eo:cloud_cover": {"lt": max_cloud, **({"gt": min_cloud} if min_cloud is not None else {})}}, max_items=limit, sortby=[{"field": "properties.eo:cloud_cover", "direction": "asc"}],
    ).item_collection()
    return list(items)


def covering(items, bbox):
    """Keep tiles whose footprint fully contains the bbox (avoids half-empty scenes at tile edges)."""
    from shapely.geometry import box, shape

    b = box(*bbox)
    return [it for it in items if shape(it.geometry).contains(b)]


def _read(href: str, bounds_utm, shape, resampling):
    with rasterio.open(href) as src:
        win = from_bounds(*bounds_utm, transform=src.transform)
        return src.read(1, window=win, out_shape=shape, resampling=resampling, boundless=True, fill_value=0)


def bbox_cloud_fraction(item, bbox) -> float:
    """Cloud + cirrus share inside the bbox from SCL alone (one small band, before a full ingest)."""
    crs = f"EPSG:{item.properties['proj:epsg']}" if "proj:epsg" in item.properties else item.properties["proj:code"]
    x0, y0, x1, y1 = transform_bounds("EPSG:4326", crs, *bbox)
    shape = (max(1, int((y1 - y0) / 60)), max(1, int((x1 - x0) / 60)))
    scl = _read(item.assets["SCL"].href, (x0, y0, x1, y1), shape, Resampling.nearest)
    valid = scl > 0
    return float(np.isin(scl, [8, 9, 10])[valid].mean()) if valid.any() else 0.0


def find_cloudy(bbox, start, end, lo=0.05, hi=0.6, limit=40):
    """A date whose bbox has some clouds but is mostly visible: the live-stage test needs clouds,
    roofs and farmland in the same swath."""
    items = covering(search(bbox, start, end, max_cloud=70, limit=limit, min_cloud=5), bbox)
    for it in sorted(items, key=lambda i: abs(i.properties["eo:cloud_cover"] - 25)):
        f = bbox_cloud_fraction(it, bbox)
        print(f"  {it.id}: {f * 100:.1f}% cloud in the area")
        if lo <= f <= hi:
            return it
    return None


def ingest_item(item, bbox, scene_id: str | None = None) -> str:
    crs = f"EPSG:{item.properties['proj:epsg']}" if "proj:epsg" in item.properties else item.properties["proj:code"]
    x0, y0, x1, y1 = transform_bounds("EPSG:4326", crs, *bbox)
    x0, y0 = np.floor(x0 / RES) * RES, np.floor(y0 / RES) * RES
    x1, y1 = np.ceil(x1 / RES) * RES, np.ceil(y1 / RES) * RES
    cols, rows = int((x1 - x0) / RES), int((y1 - y0) / RES)
    bounds = (x0, y0, x1, y1)

    baseline = float(item.properties.get("s2:processing_baseline", "0"))
    offset = -1000.0 if baseline >= 4.0 else 0.0  # BOA_ADD_OFFSET from baseline 04.00

    sid = scene_id or item.id
    # the same satellite pass can be ingested for several areas: never overwrite another area's folder
    prev = settings.scenes_dir / sid / "meta.json"
    if scene_id is None and prev.exists():
        old = json.loads(prev.read_text()).get("bbox")
        if old is None or any(abs(a - b) > 1e-6 for a, b in zip(old, bbox)):
            sid = f"{item.id}_A{hashlib.sha1(','.join(f'{v:.4f}' for v in bbox).encode()).hexdigest()[:6]}"
    meta = SceneMeta(
        scene_id=sid, product="S2L2A", instrument="Sentinel-2", granule_id=item.id,
        acquired=item.datetime.strftime("%Y-%m-%dT%H:%M:%SZ"), units="surface reflectance (0-1)",
        wavelengths=WL, fwhm=FWHM, good_bands=[b not in ("B01", "B09") for b in BANDS],
        geotransform=[x0, RES, 0.0, y1, 0.0, -RES], crs=crs, shape=[rows, cols, len(BANDS)],
        bbox=list(bbox), source_urls=[item.self_href or item.id],
    )
    root, cube = write_scene(sid, meta, rows, cols)
    for i, b in enumerate(BANDS):  # one band at a time: peak RAM ~ rows*cols*4 bytes
        dn = _read(item.assets[b].href, bounds, (rows, cols), Resampling.average).astype(np.float32)
        refl = (dn + offset) / 10000.0
        refl[dn == 0] = np.nan
        cube[:, :, i] = np.clip(refl, -0.05, 1.5).astype(np.float16)
    cube.flush()
    del cube

    scl = _read(item.assets["SCL"].href, bounds, (rows, cols), Resampling.nearest)
    q = np.zeros(scl.shape, np.uint8)
    for k, bit in SCL_MAP.items():
        q[scl == k] |= bit
    np.save(root / "mask.npy", q)
    np.save(root / "scl.npy", scl.astype(np.uint8))

    write_rgb_cog(sid)
    write_mission_indices(sid)
    return sid


def main():
    ap = argparse.ArgumentParser(description="Ingest Sentinel-2 L2A scenes into the SPECTRA pixel store")
    ap.add_argument("--bbox", type=float, nargs=4, required=True, metavar=("LON0", "LAT0", "LON1", "LAT1"))
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--max-cloud", type=float, default=30)
    ap.add_argument("-n", type=int, default=1, help="how many of the clearest scenes to ingest")
    ap.add_argument("--with-clouds", action="store_true",
                    help="ingest ONE date with 5-60%% cloud inside the bbox (demo/live test: clouds, roofs and farms together)")
    a = ap.parse_args()
    if a.with_clouds:
        it = find_cloudy(tuple(a.bbox), a.start, a.end)
        if it is None:
            raise SystemExit("no date with 5-60% cloud over this area in that window; widen --start/--end")
        print("ingesting cloudy date", it.id)
        print("->", ingest_item(it, tuple(a.bbox)))
        return
    items = covering(search(a.bbox, a.start, a.end, a.max_cloud, limit=40), a.bbox)
    if not items:
        raise SystemExit("no single Sentinel-2 tile fully covers this bbox; shrink or shift it")
    seen = set()
    for it in items:
        day = it.datetime.date()
        if day in seen:  # one tile per date is enough for a small bbox
            continue
        seen.add(day)
        print("ingesting", it.id, it.properties["eo:cloud_cover"])
        print("->", ingest_item(it, tuple(a.bbox)))
        if len(seen) >= a.n:
            break


if __name__ == "__main__":
    main()
