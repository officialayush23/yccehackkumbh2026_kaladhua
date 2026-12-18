"""Reference spectral signatures for the Spectral Microscope.

Scene-derived references: the median spectrum of clear pixels for each ESA
WorldCover class in the same scene (cropland, tree, water, built-up, bare).
These are real measured spectra from the same sensor and date, so the overlay is
an honest "what does typical X look like here" comparison. Each pixel is also
scored with SAM against every reference.

Optional lab references: drop resampled USGS splib07 spectra into
data/references/<name>.json as {"wavelengths": [...], "values": [...]}.
"""
from __future__ import annotations

import json

import numpy as np

from ..config import settings
from ..ingest.worldcover import CLASSES
from .spectral import sam

REF_CLASSES = {40: "cropland", 10: "tree", 30: "grass", 80: "water", 50: "built_up", 60: "bare"}
_cache: dict[str, dict] = {}


def scene_references(scene, max_px: int = 4000, seed: int = 0) -> dict:
    sid = scene.meta.scene_id
    if sid in _cache:
        return _cache[sid]
    root = settings.scenes_dir / sid
    path = root / "references.json"
    if path.exists():
        _cache[sid] = json.loads(path.read_text())
        return _cache[sid]
    if not (root / "worldcover.npy").exists():
        return {}
    wc = np.load(root / "worldcover.npy")
    q = np.load(root / "mask.npy") if (root / "mask.npy").exists() else np.zeros_like(wc)
    clear = (q & (1 | 2 | 8 | 32 | 128)) == 0
    rng = np.random.default_rng(seed)
    refs = {}
    for code, name in REF_CLASSES.items():
        rr, cc = np.where((wc == code) & clear)
        if rr.size < 30:
            continue
        pick = rng.choice(rr.size, min(max_px, rr.size), replace=False)
        spec = np.asarray(scene.cube[rr[pick], cc[pick], :], dtype=np.float32)
        refs[name] = {
            "values": [None if not np.isfinite(v) else round(float(v), 5) for v in np.nanmedian(spec, 0)],
            "p25": [None if not np.isfinite(v) else round(float(v), 5) for v in np.nanpercentile(spec, 25, 0)],
            "p75": [None if not np.isfinite(v) else round(float(v), 5) for v in np.nanpercentile(spec, 75, 0)],
            "n_pixels": int(pick.size),
            "source": f"median of clear ESA WorldCover '{CLASSES[code]}' pixels in this scene",
        }
    for f in (settings.spectra_data_dir / "references").glob("*.json") if (settings.spectra_data_dir / "references").exists() else []:
        d = json.loads(f.read_text())
        refs[f.stem] = {"values": list(np.interp(scene.meta.wavelengths, d["wavelengths"], d["values"])), "source": d.get("source", f.name)}
    path.write_text(json.dumps(refs))
    _cache[sid] = refs
    return refs


def match(spec: np.ndarray, refs: dict, ok: np.ndarray) -> list[dict]:
    out = []
    for name, r in refs.items():
        ref = np.array([np.nan if v is None else v for v in r["values"]], dtype=np.float32)
        ang = sam(np.where(ok, spec, np.nan)[None, :], np.where(ok, ref, np.nan))[0]
        if np.isfinite(ang):
            out.append({"reference": name, "sam_rad": round(float(ang), 4)})
    return sorted(out, key=lambda d: d["sam_rad"])
