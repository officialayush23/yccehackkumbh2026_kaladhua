"""Rewrite every Sentinel-2 scene's index layers (NDVI, NDRE, NDMI, NDCI, NDTI, MNDWI) with cloud and shadow
marked as "not scored".  python -m scripts.rebuild_index_layers"""
import time

from spectra.config import settings
from spectra.ingest.layers import write_mission_indices

t0 = time.time()
n = 0
for root in sorted(settings.scenes_dir.glob("*")):
    if (root / "meta.json").exists() and (root / "mask.npy").exists() and (root / "ndre.tif").exists():
        write_mission_indices(root.name)
        n += 1
        print(f"{root.name[:60]}  done", flush=True)
print(f"{n} scenes in {time.time() - t0:.0f} s")
