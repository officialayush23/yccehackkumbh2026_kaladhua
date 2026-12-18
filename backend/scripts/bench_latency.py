"""Pixel-query latency benchmark for EVAL_REPORT.md.

Clicks N random valid pixels against a running server and reports p50/p95/max
plus server peak RSS before/after (memory must stay bounded).

  python -m scripts.bench_latency --api http://127.0.0.1:8765 --scene <id> -n 1000
"""
import argparse
import random
import statistics
import time

import httpx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://127.0.0.1:8765")
    ap.add_argument("--scene", required=True)
    ap.add_argument("-n", type=int, default=500)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    with httpx.Client(base_url=a.api, timeout=5) as c:
        r = c.get(f"/api/scenes/{a.scene}")
        if r.status_code != 200:
            raise SystemExit(f"engine answered {r.status_code} for scene {a.scene}: {r.text[:300]}")
        meta = r.json()
        x0, y0, x1, y1 = meta["bbox"]
        rss0 = c.get("/health").json()["peak_rss_mb"]
        lat, server = [], []
        for _ in range(a.n):
            lon, la = rnd.uniform(x0, x1), rnd.uniform(y0, y1)
            t = time.perf_counter()
            r = c.get("/api/spectra/pixel", params={"scene_id": a.scene, "lon": lon, "lat": la})
            if r.status_code == 200:
                lat.append((time.perf_counter() - t) * 1000)
                server.append(r.json()["latency_ms"]["total_server"])
        rss1 = c.get("/health").json()["peak_rss_mb"]
    q = statistics.quantiles(lat, n=100)
    print(f"| clicks | p50 ms | p95 ms | max ms | server p50 ms | peak RSS MB (before→after) |")
    print(f"|---|---|---|---|---|---|")
    print(f"| {len(lat)} | {q[49]:.1f} | {q[94]:.1f} | {max(lat):.1f} | {statistics.median(server):.1f} | {rss0}→{rss1} |")


if __name__ == "__main__":
    main()
