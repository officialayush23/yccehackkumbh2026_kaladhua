"""Turn MAPL-EMIT's vetted plume polygons into a label raster on the same grid as its
enhancement map, so the engine (which has no TensorFlow) can score and display them.

Runs inside the MAPL environment:  python mapl_to_mask.py PREFIX
Reads  PREFIX_predicted.parquet + PREFIX_enhancement.npy
Writes PREFIX_plumes.npy (int16: 0 = background, k = k-th vetted plume) and PREFIX_plumes.json
"""
import json
import sys

import numpy as np
import pyarrow.parquet as pq
import shapely.wkt
from rasterio import features
from rasterio.transform import Affine


def main(prefix: str):
    enh = np.load(f"{prefix}_enhancement.npy", mmap_mode="r")
    shape = enh.shape[:2]
    rows = pq.read_table(f"{prefix}_predicted.parquet").to_pylist()
    labels = np.zeros(shape, np.int16)
    meta = []
    for k, r in enumerate(rows, start=1):
        geom = shapely.wkt.loads(r["geometry_px"])  # x = column, y = row in the ortho grid
        features.rasterize([(geom, k)], out=labels, transform=Affine.identity(), all_touched=False)
        meta.append({"id": k, "pixels": int((labels == k).sum()),
                     **{c: r.get(c) for c in ("fitted_conc", "ime_emission_rate", "d_cor", "cluster_size", "head_point")}})
    np.save(f"{prefix}_plumes.npy", labels)
    json.dump({"shape": list(shape), "plumes": meta}, open(f"{prefix}_plumes.json", "w"), indent=1, default=str)
    print(f"MAPL-EMIT: {len(rows)} vetted plumes on a {shape[0]}x{shape[1]} grid")


if __name__ == "__main__":
    main(sys.argv[1])
