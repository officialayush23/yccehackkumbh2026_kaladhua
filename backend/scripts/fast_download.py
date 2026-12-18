"""Parallel, resumable download of large NASA Earthdata files.

A single HTTPS connection to the LP DAAC bucket is often throttled to a few hundred KB/s.
This splits the remaining bytes into N ranges and fetches them concurrently, then
appends them in order. Safe to interrupt and re-run: finished ranges are kept.

  python -m scripts.fast_download URL OUT_PATH [--parts 16]
"""
import argparse
import concurrent.futures as cf
import os
import sys
import time
from pathlib import Path

import requests

from spectra.config import settings

CHUNK = 1 << 20


def resolve(url: str, token: str) -> tuple[str, int]:
    """Follow Earthdata's redirect to the signed bucket URL and get the total size."""
    from urllib.parse import urlparse

    s = requests.Session()
    headers = {"Range": "bytes=0-0"}
    if urlparse(url).hostname.endswith("earthdatacloud.nasa.gov") or urlparse(url).hostname.endswith("earthdata.nasa.gov"):
        headers["Authorization"] = f"Bearer {token}"  # only ever sent to NASA; dropped on redirect to the bucket
    r = s.get(url, headers=headers, allow_redirects=True, stream=True, timeout=60)
    r.raise_for_status()
    total = int(r.headers["Content-Range"].split("/")[-1])
    final = r.url
    r.close()
    return final, total


def fetch_range(url_fn, part: Path, start: int, end: int, tries: int = 30):
    """Download bytes [start, end] into part, resuming from what part already holds."""
    need = end - start + 1
    for attempt in range(tries):
        have = part.stat().st_size if part.exists() else 0
        if have >= need:
            return
        try:
            with requests.get(url_fn(), headers={"Range": f"bytes={start + have}-{end}"}, stream=True, timeout=60) as r:
                if r.status_code in (401, 403):  # signed URL expired: refresh and retry
                    url_fn(refresh=True)
                    raise IOError(f"HTTP {r.status_code}")
                r.raise_for_status()
                with open(part, "ab") as f:
                    for b in r.iter_content(CHUNK):
                        f.write(b)
        except Exception as e:  # network resets are expected; keep going
            time.sleep(min(2 + attempt, 15))
            if attempt == tries - 1:
                raise RuntimeError(f"{part.name}: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("url")
    ap.add_argument("out")
    ap.add_argument("--parts", type=int, default=16)
    a = ap.parse_args()
    token = settings.earthdata_token
    if not token:
        sys.exit("EARTHDATA_TOKEN missing in backend/.env")

    out = Path(a.out)
    done = Path(str(out) + ".done")
    if done.exists():
        print("already complete:", out.name)
        return
    state = {"url": None}

    def url_fn(refresh=False):
        if refresh or state["url"] is None:
            state["url"], state["total"] = resolve(a.url, token)
        return state["url"]

    url_fn()
    total = state["total"]
    base = out.stat().st_size if out.exists() else 0  # bytes already downloaded by curl earlier
    if base > total:
        base = 0
        out.unlink()
    remaining = total - base
    print(f"{out.name}: {total / 2**30:.2f} GB total, {base / 2**30:.2f} GB already here, fetching {remaining / 2**20:.0f} MB in {a.parts} parallel ranges")
    if remaining > 0:
        step = -(-remaining // a.parts)
        ranges = [(base + i * step, min(base + (i + 1) * step, total) - 1) for i in range(a.parts) if base + i * step < total]
        parts = [Path(f"{out}.part{i:02d}") for i in range(len(ranges))]
        t0 = time.time()

        def progress():
            got = sum(p.stat().st_size for p in parts if p.exists())
            dt = max(time.time() - t0, 1e-3)
            print(f"\r  {got / 2**20:7.0f} / {remaining / 2**20:.0f} MB  {got / 2**20 / dt:5.1f} MB/s", end="", flush=True)

        with cf.ThreadPoolExecutor(len(ranges)) as ex:
            futs = [ex.submit(fetch_range, url_fn, p, s, e) for p, (s, e) in zip(parts, ranges)]
            while not all(f.done() for f in futs):
                progress()
                time.sleep(2)
            for f in futs:
                f.result()
        progress()
        print()
        with open(out, "ab") as dst:
            for p in parts:
                with open(p, "rb") as src:
                    while b := src.read(64 * CHUNK):
                        dst.write(b)
                p.unlink()
    if out.stat().st_size != total:
        sys.exit(f"size mismatch: {out.stat().st_size} vs {total}; re-run to retry")
    done.touch()
    print("complete:", out.name)


if __name__ == "__main__":
    main()
