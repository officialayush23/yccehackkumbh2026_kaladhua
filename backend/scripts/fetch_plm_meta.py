"""Download NASA's EMIT L2B CH4PLM v002 plume metadata (NASA's own max ppm*m, wind and kg/h estimate) for the
methane regions, into backend/data/ch4/plm_meta/<plume id>/. Small JSON files; needs EARTHDATA_TOKEN in backend/.env.

    python -m scripts.fetch_plm_meta                 # every region in data/ch4/out, from its scene bounds
    python -m scripts.fetch_plm_meta --bbox 72.75 18.85 73.15 19.30
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import requests

from spectra.config import settings

CMR = "https://cmr.earthdata.nasa.gov/search/granules.json"


def region_boxes() -> dict[str, list[float]]:
    out = {}
    for idx in sorted((settings.spectra_data_dir / "ch4" / "out").glob("*/index.json")):
        b = [s["bounds"] for s in json.loads(idx.read_text()).get("scenes", []) if s.get("bounds")]
        if b:
            out[idx.parent.name] = [min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b)]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bbox", nargs=4, type=float, help="west south east north")
    ap.add_argument("--out", default=str(settings.spectra_data_dir / "ch4" / "plm_meta"))
    a = ap.parse_args()
    if not settings.earthdata_token:
        raise SystemExit("EARTHDATA_TOKEN is not set in backend/.env")
    boxes = {"bbox": a.bbox} if a.bbox else region_boxes()
    out = Path(a.out)
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {settings.earthdata_token}"
    for name, bb in boxes.items():
        entries, page = [], 1
        while True:
            r = requests.get(CMR, params={"short_name": "EMITL2BCH4PLM", "version": "002", "provider": "LPCLOUD",
                                          "bounding_box": ",".join(map(str, bb)), "page_size": 500, "page_num": page}, timeout=90)
            r.raise_for_status()
            got = r.json()["feed"]["entry"]
            entries += got
            if len(got) < 500:
                break
            page += 1
        new = 0
        for e in entries:
            for link in e.get("links", []):
                h = link.get("href", "")
                if h.startswith("https") and "CH4PLMMETA" in h and h.endswith(".json"):
                    p = out / e["title"] / h.rsplit("/", 1)[1]
                    if p.exists():
                        continue
                    resp = s.get(h, timeout=120)
                    resp.raise_for_status()
                    json.loads(resp.content)  # refuse to save an HTML login page
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(resp.content)
                    new += 1
        print(f"{name}: {len(entries)} NASA plume granules, {new} metadata files downloaded")
    print("total", len(list(out.rglob("*.json"))), "files in", out)


if __name__ == "__main__":
    main()
