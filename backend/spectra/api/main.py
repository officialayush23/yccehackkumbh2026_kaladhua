from __future__ import annotations

import resource
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import agent, data, evaluation, spectra, tiles

app = FastAPI(title="SPECTRA", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["tauri://localhost", "http://tauri.localhost", "http://localhost:1420", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(spectra.router)
app.include_router(tiles.router)
app.include_router(agent.router)
app.include_router(data.router)
app.include_router(evaluation.router)


@app.get("/health")
def health():
    rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    rss_mb = rss_kb / 1024 if sys.platform != "darwin" else rss_kb / 1024 / 1024
    return {"ok": True, "peak_rss_mb": round(rss_mb, 1)}


def run():
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765, workers=1)


if __name__ == "__main__":
    run()
