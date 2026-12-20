from __future__ import annotations

import sys

import logging
import threading

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import agent, areas, ch4, data, evaluation, spectra, tiles

app = FastAPI(title="SPECTRA", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["tauri://localhost", "http://tauri.localhost", "http://localhost:1420", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(Exception)
async def _any_error(request: Request, exc: Exception):
    """An engine error reaches the app as a readable message (with CORS headers), never as 'Failed to fetch'."""
    logging.getLogger("spectra").exception("unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}"})


class _QuietPolling(logging.Filter):
    """Keep the terminal readable: drop the app's every-few-seconds polls and map tiles from the access log."""
    NOISE = ('"GET /health ', '"GET /api/ingest HTTP', '"GET /api/ingest/disk/usage', '"GET /tiles/', '"GET /api/context/tiles/', '"OPTIONS ')

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        return not any(n in msg for n in self.NOISE)


@app.on_event("startup")
def _prebuild():
    from ..ingest.layers import prebuild_all
    from ..metrics_summary import summary

    logging.getLogger("uvicorn.access").addFilter(_QuietPolling())
    try:
        print(summary(), flush=True)
    except Exception as e:  # the metrics table must never stop the engine
        print(f"metrics summary unavailable: {e}", flush=True)
    threading.Thread(target=prebuild_all, daemon=True, name="prebuild-layers").start()
    threading.Thread(target=areas.prewarm_basemap, daemon=True, name="prewarm-basemap").start()
    from .. import monitor
    monitor.start()


app.include_router(spectra.router)
app.include_router(tiles.router)
app.include_router(agent.router)
app.include_router(data.router)
app.include_router(evaluation.router)
app.include_router(areas.router)
app.include_router(ch4.router)


def _peak_rss_mb() -> float | None:
    """Peak resident memory of this process, on Windows, Linux and macOS."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        pmc = PMC()
        pmc.cb = ctypes.sizeof(PMC)
        k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = wintypes.HANDLE  # pseudo-handle -1; default int restype truncates it on 64-bit
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        if psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return pmc.PeakWorkingSetSize / 2**20
        return None
    import resource

    kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return kb / 1024 if sys.platform != "darwin" else kb / 2**20


@app.get("/health")
async def health():  # on the event loop, so it answers even when every worker thread is busy
    rss = _peak_rss_mb()
    return {"ok": True, "peak_rss_mb": round(rss, 1) if rss is not None else None}


def run():
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765, workers=1)


if __name__ == "__main__":
    run()
