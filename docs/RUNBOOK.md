# Runbook: SPECTRA on one laptop (Windows, 6 GB RAM)

Everything runs locally from `D:\GITHUB\yccehackkumbh2026_kaladhua`: ingestion, science engines, tiles, LangGraph and the app. The only network calls are free or open data downloads and the DeepSeek inference endpoint.

## 1. Keys (`backend\.env`, git-ignored)
| Key | Purpose | Free? |
|---|---|---|
| `EARTHDATA_TOKEN` | NASA EMIT L2A/L1B/L2B downloads | yes (NASA Earthdata login) |
| `LLM_BASE_URL`, `LLM_MODEL`, `MODAL_KEY`, `MODAL_SECRET` | DeepSeek V4.1 Flash on Modal (planner and report only) | Modal free credits |
| `SUPABASE_DB_URL` (or `SUPABASE_DIRECT_CONNECTION_STRING`) | saved investigations, steps, results, briefs | Supabase free tier |
| none | Sentinel-2 L2A and ESA WorldCover via Microsoft Planetary Computer | yes, keyless |

## 2. One-time setup
```powershell
cd D:\GITHUB\yccehackkumbh2026_kaladhua
powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1
```
This creates `backend\.venv`, installs the engine, runs the tests and installs the app. All caches stay on D:.

## 3. Run
```powershell
cd app
npm run tauri dev
```
The desktop app starts the local engine (`backend\.venv` python, port 8765) and stops it when you close the window.

## 4. Get data (inside the app → Satellite data)
| Preset | Source | Download |
|---|---|---|
| Nagpur city + Ambazari (Oct–Dec, 12 dates) | Sentinel-2 L2A | ~25 MB per date |
| Nagpur, 18 Dec 2025 (0% cloud) | EMIT L2A reflectance + per-band uncertainty | ~1.8 GB + ~1.8 GB, cropped to ~30 MB after processing |
| Methane scene | EMIT L1B radiance + NASA L2B CH4 enhancement/uncertainty/sensitivity | ~1.6 GB + small |

Raw `.nc` files are deleted after processing (except L1B kept for the methane filter). Ingest runs one job at a time to stay within 6 GB of RAM.

## 5. Evaluation
App → Evaluation → **Recompute**, or:
```powershell
cd backend; .\.venv\Scripts\python -m scripts.write_eval_report
.\.venv\Scripts\python -m scripts.bench_latency --scene <scene_id> -n 1000 > latency.md
.\.venv\Scripts\python -m scripts.write_eval_report --latency latency.md
```

## 6. Methane
1. Ingest an EMIT L1B scene with a NASA plume complex (India examples: Mumbai/Deonar 19.13 N 72.95 E, Gujarat 23.4 N 72.3 E).
2. Calibrate the CH4 target on a *different* granule: `python -m scripts.make_ch4_target --empirical --l1b <calib L1B.nc> --l2b <calib CH4ENH.tif>`
3. `python -m scripts.run_methane --l1b <eval L1B.nc> --scene <scene_id>`, then the agent's methane step or `evaluation.methane_vs_l2b`.

## 7. Before going on stage
- `pytest backend\tests` passes
- Click a cloud, a roof, farmland and water on each demo scene
- Warm up DeepSeek with one investigation (the first call after idle can take ~45 s while Modal starts)


## Accuracy numbers in the terminal

The engine prints every measured metric when it starts. To print them again:

```powershell
cd backend; .\.venv\Scripts\python.exe -m scripts.show_metrics
```

Methane: `python -m scripts.fetch_plm_meta` (NASA plume metadata, for NASA's kg/h), `python -m scripts.ch4_build --detector pretrained --regions mumbai delhi nagpur` (records). Index maps after a change to cloud handling: `python -m scripts.rebuild_index_layers` with the engine stopped.
