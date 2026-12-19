# SPECTRA handoff

> **Latest (19 Dec 2026, 05:30 IST):** investigations have a dashboard and a printable brief; the engine terminal prints every metric at start (`python -m scripts.show_metrics`); clouds are drawn as not scored on index maps; the MAPL-EMIT methane pipeline is merged and wired into the agent, chat and app (see WORKLOG and `handoff/methane-pipeline/GUIDE.md`); baseline-vs-model labels on every result are in; investigations continue after approval and survive an engine restart; Open-Meteo stays as the wind source (open source not required);  read `docs/WORKLOG.md` first (newest changes and open items), then `docs/ML_RESULTS.md` (trained models and their honest results) and `docs/PLAN_V2.md`.
> Start: `scripts\run-engine.ps1` (engine :8765) and `cd app; npm run dev` (http://localhost:1420). Demo login buttons on the sign-in page (credentials in the git-ignored `app/.env.local`).
> Methane models: `services/ch4seg/modal_app.py` (deployed Modal app `spectra-ch4seg`, volume `spectra-ch4seg`); run any entrypoint through `services/ch4seg/run.ps1 <entry>`, which retries when the network drops.

State as of 18 Dec 2026, 17:45 IST. Read this first, then `docs/STATUS.md` and `EVAL_REPORT.md`.

## 1. Rules (do not break)

1. **Real data only.** Every number, layer and pixel comes from ingested NASA EMIT or ESA Sentinel-2 cubes. No mocked overlays, RGB screenshots or hand-placed pins: the handbook disqualifies those.
2. **Live and online by design.** SPECTRA is a set of services: the engine (FastAPI, pixel store, science) runs on the laptop; Supabase holds state; Modal runs the GPU services (DeepSeek for agent planning and report wording, MAPL-EMIT for methane). Data is pulled live from NASA Earthdata and Planetary Computer. The LLM never produces a number.
3. **Free / open-source only.** Planetary Computer (keyless), NASA Earthdata (free token), Supabase free tier, Modal credits.
4. **Everything on D:.** Repo `D:\GITHUB\yccehackkumbh2026_kaladhua`, data in `backend\data`, venvs in `backend\.venv` and `backend\.venv-mapl`.
5. **Secrets stay in `backend\.env`** (gitignored). Never commit it, never paste keys in chat or docs.
6. **Commits:** small, real, descriptive. Each teammate commits their own work from their own account. No AI co-author trailers or tool names in commits, code or docs.
7. **Honest claims.** Report what was measured, including weak results. Never claim to beat MAPL-EMIT, describe the trained methane models only with the numbers in docs/ML_RESULTS.md section 4, never present a guess as a measurement.

## 2. What the handbook asks (pp. 32–34) and where we are

| Handbook item | Where in SPECTRA | Status |
|---|---|---|
| Input: EMIT L2A reflectance + L2B methane plumes via earthaccess | `spectra/ingest/emit.py`, `scripts/methane-validation.ps1` | Done. Handbook IDs are v001; we use v002 (v001 plume collection is empty) |
| Input: Sentinel-2 L2A COGs, 12 bands + SCL, Planetary Computer STAC | `spectra/ingest/sentinel2.py` | Done, 12 clear dates over Nagpur + 1 cloudy date |
| Orthorectified data-cube pipeline | GLT ortho for EMIT, 20 m windowed COG reads for S2, memmap store | Done |
| Absorption signatures across VIS, red-edge, SWIR | spectrum chart annotations, indices, continuum removal, matched filter | Done |
| Confounder suppression: SCL/quality masks + **multi-temporal differencing** (clouds, shadows, water-vapour bands, bright roofs, bare soil) | `science/confounders.py`, `science/temporal.py` | Done. Multi-date differencing added today |
| Spectral Microscope web GIS: click → raw 380–2500 nm curve, reference signatures, **temporal change**, **exportable district brief** | Explore page | Done. Temporal panel and District brief button added today |
| Side-by-side RGB vs spectral view | Explore split toggle | Done |
| Severity scores, temporal trends, local action brief | `science/temporal.py`, `spectra/brief.py` | Done |
| EVAL_REPORT.md: confounder FP rejection, IoU/F1 vs L2B or lead time over RGB, latency | `scripts/write_eval_report.py` | Sections exist; laptop run must regenerate it |
| Live stage: judges click unseen pixels in a swath with clouds, roofs, farmland | cloudy Sentinel-2 date + live classification on click | Ingest the cloudy date on the laptop (run-all does it) |
| Hard constraint: curve in < 500 ms | pixel memmap read | ~4 ms server, ~106 ms click→chart measured off-laptop; laptop number pending |
| Hard constraint: no memory crash | memmaps, LRU cache | 0.44 GB peak for a full EMIT scene |

**"Detect before RGB" means:** the same field is scored with a red-edge index (NDRE, sees chlorophyll loss) and an RGB-only index (VARI, what a camera sees). Lead time = days between the first date red-edge flags stress and the first date RGB does. In the app: click a field and the Temporal change panel shows both onsets. In the report: section 3. Our honest result so far is small (median 0 days, mean +1.6 days), because Oct–Dec is harvest season and revisits are 5–10 days apart.

**"Confounder" means** something that looks like the signal but isn't: a bright roof or bare soil has low NDRE like a stressed crop; a cloud or tree has high NDCI like an algal bloom. We reject them with SCL masks, spectral rules, and multi-date differencing (a roof looks the same on every date; a crop field changes).

## 3. Measured so far (machine noted)

| Result | Value | Where measured |
|---|---|---|
| Water false positives, naive → SPECTRA | 62,612 → 4 (99.99%) | dev machine, 12 dates |
| Crop false positives, naive → SPECTRA (no WorldCover input, ablation) | 88% reduction with 6 dates; multi-date step removes ~77% of what masks leave | dev machine |
| Same on a 13%-cloud date | water 100%, crop 91.5% | dev machine |
| Pixel latency | p50 3.7 ms server | dev machine; laptop pending |
| Methane vs NASA (Gujarat, held-out granule) | Setting chosen on the calibration granule by plume-level F1: no smoothing, 8σ. On the held-out granule: 0/2 NASA plumes hit, 4 detections outside them, r = 0.55 vs NASA enhancement. (Older pixel-F1 choice: 1/2 hit but 861 false patches.) Weak result; report it as is | laptop, 18 Dec 17:39 |
| MAPL-EMIT (Modal T4) | Ran on both granules (161 s / 172 s inference). Held-out: 95 candidates, 0 clustered plumes, 0/2 NASA plumes hit. Calibration: 380 candidates, 4 plumes, 2/2 hit, 1 outside NASA plumes. Grids verified identical. Output scale unexplained, so unverified (see section 8) | Modal, 18 Dec |

Connections checked 18 Dec from the laptop: Supabase pooler OK (tables present; `scenes` 1 row, `investigations` 0, so no agent run has been saved yet), DeepSeek endpoint on Modal OK (`/models` 200), NASA Earthdata token OK (protected LP DAAC file 206), Planetary Computer STAC OK, GitHub push access OK. Modal CLI was not logged in on this laptop; `scripts\modal-setup.ps1` does that.

## 4. What is left, in order (updated 18 Dec, 20:00)

Done since Round 1 started: agent-first **Analyst workspace** as the home screen (chat builds context and drives the map, cards for clouds, briefs, explanations, evaluation, methane; full LangGraph runs with approval inline), **Clouds & quality** and **Crop severity** map overlays, a readable **district brief** (what every number means), and a **Methodology** page (pipeline, models, every formula with field meaning, live results and status). Deck slides 8–10 show Round 1 numbers and what is left.

1. `git pull`, restart the app (`cd app; npm run tauri dev`). Click through: workspace suggestions (clouds, crops, field officers, lakes, NDRE, accuracy, methane, full investigation), a pixel on a field / roof / cloud / lake, the Methodology page.
2. **Methane accuracy (the main open item).** In order:
   a. MAPL scale: its output reads 1–4 inside NASA plumes where NASA reads 350–500 ppm·m. Check MAPL's expected input radiance units/scaling against `single_granule_inference` and the Kaggle sample notebook, then rescore.
   b. SPECTRA matched filter: shrinkage covariance (Ledoit–Wolf), threshold on enhancement / CH4UNCERT, then rescore with the calibration → held-out protocol.
   c. A third, plume-free granule to count false alarms per scene.
   d. Confirm a plume only when both detectors agree.
3. With the LLM configured, check the router badge in the workspace says "DeepSeek router"; without it the rule router answers the same intents.
4. Rehearse the demo twice: start in the workspace, ask for clouds on the cloudy date, then crops, open the brief, click a hotspot, explain NDRE, show accuracy, then methane honestly.
5. Optional: `npm audit` (1 critical), `npm run tauri build` for an installer.

## 5. Commands

```powershell
git pull
powershell -ExecutionPolicy Bypass -File scripts\run-all.ps1          # everything, resumable
powershell -ExecutionPolicy Bypass -File scripts\modal-setup.ps1      # once: Modal login, secret, deploy GPU services
cd backend; .\.venv\Scripts\python.exe -m scripts.mapl_remote 20260402T045251_2609203_002   # MAPL on Modal
powershell -ExecutionPolicy Bypass -File scripts\mapl-run.ps1         # MAPL on local CPU (fallback)
powershell -ExecutionPolicy Bypass -File scripts\methane-validation.ps1
powershell -ExecutionPolicy Bypass -File scripts\run-engine.ps1       # engine alone on :8765
cd app; npm run tauri dev                                             # desktop app (starts the engine)
cd backend; .\.venv\Scripts\python.exe -m pytest -q tests
```

## 6. Map of the code

- `backend/spectra/ingest/` EMIT, Sentinel-2 (incl. `--with-clouds`), WorldCover, layers
- `backend/spectra/science/` spectral features, confounders, agriculture, water, methane, references, **temporal**
- `backend/spectra/brief.py` district brief (deterministic)
- `backend/spectra/agent/` LangGraph graph (parse → validate → human approval → discover → quality → fan-out → confounders → temporal → evidence → report), tools, DeepSeek client
- `backend/spectra/api/` FastAPI: pixel, series, brief, tiles, ingest jobs, agent SSE, evaluation
- `backend/scripts/` eval_methane, mapl_lowmem, mapl_to_mask, bench_latency, write_eval_report, fast_download
- `app/` Tauri v2 + React; pages explore, investigate, missions, data, evaluation, reports
- `supabase/migrations/0001_core.sql` tables (session pooler :5432, not the IPv6-only direct host)

## 7. Known gotchas

- PostgreSQL/PostGIS sets `PROJ_LIB`/`PROJ_DATA` to an old PROJ database. The engine and scripts clear them; if you call Python by hand in a new shell and see "EPSG code is unknown", run `Remove-Item Env:PROJ_LIB, Env:PROJ_DATA -ErrorAction SilentlyContinue`.
- TensorFlow has no GPU on native Windows after 2.10: MAPL runs on CPU locally (10–30 min a scene, cached). GPU needs WSL2 or Modal.
- Sentinel-2 metadata stores nodata as NaN; the API converts it to null (JSON has no NaN).
- Desktop webview does not open new windows: documents open in the in-app frame (`DocFrame`).
- NASA downloads: `scripts/fast_download.py` (16 parallel ranges, resumable; token sent only to NASA hosts).

## 8. Methane: honest position and next steps

- Today: physics matched filter (column-wise, EMIT ATBD style) + held-out calibration, scored against NASA L2B plume complexes with pixel and plume-level F1; MAPL-EMIT (Google Research + NASA JPL, pretrained, CC BY 4.0) as an independent detector scored the same way.
- Pitch line: SPECTRA's physics detector is validated against NASA L2B and the result is weak (0/2 on the held-out granule). MAPL-EMIT runs as a second detector on Modal, but its output scale is not yet understood, so do not use it to support or contradict SPECTRA. Do not say "agreement raises confidence".
- Not built (do not claim): SegFormer / U-Net / learnable matched filter, wind-aware validation, synthetic plume training.
- MAPL findings (scripts/mapl_diagnose.py, data/mapl_diagnosis.json): grids match exactly (shape and affine; no shift helps). MAPL's output is a sparse predicted concentration, about 0 off-plume, so whole-swath r with NASA's noisy field is low by construction; inside NASA plume windows r is 0.23 (held-out) and 0.58 (calibration). MAPL's spectral vetting adds metadata and removes nothing; 0 plumes means no cluster of >= 6 candidates formed.
- Open: MAPL's own code treats its output as ppm m (background threshold 30), yet inside NASA plumes it reads 1-4 where NASA reads 350-500 ppm m. Radiance input is in NASA's uW/cm^2/sr/nm. Check MAPL's docs/paper for the expected input scale and output convention before any further run. Do not retrain or re-run until this is understood; raw outputs in ackend\data\mapl are kept as is.
- Cheap upgrades if time: Ledoit–Wolf covariance shrinkage in the matched filter; uncertainty-normalised enhancement (enh / CH4UNCERT) before thresholding; a third granule with no NASA plumes to count false alarms.

## 9. Services (microservice layout)

| Service | Where | Code | Talks to |
|---|---|---|---|
| Engine: pixel store, science, agent, API on :8765 | laptop | `backend/spectra` | Supabase, NASA, Planetary Computer, Modal |
| DeepSeek V4.1 Flash (OpenAI-compatible) | Modal GPU | deployed separately | engine agent |
| MAPL-EMIT methane model | Modal T4 GPU, 32 GB RAM | `services/mapl/modal_app.py` | NASA LP DAAC (downloads itself) |
| Database | Supabase (session pooler :5432) | `supabase/migrations` | engine |

```
engine ──granule id──► Modal spectra-mapl.run_granule (GPU)
                       downloads L1B RAD + OBS from LP DAAC (Earthdata token = Modal secret "earthdata")
                       runs MAPL-EMIT with MAPL's own, unmodified reader
◄── enhancement.npy, predicted.parquet, plumes.npy/json, run.json (tens of MB) → backend\data\mapl
```

Setup once: `powershell -ExecutionPolicy Bypass -File scripts\modal-setup.ps1` (Modal login, secret, deploy).
Run: `cd backend; .\.venv\Scripts\python.exe -m scripts.mapl_remote 20260402T045251_2609203_002 20260526T075740_2614605_007`.
NASA files and weights are cached in the Modal volume `spectra-mapl-cache`, so reruns skip the 1.8 GB download.
The local CPU path (`scripts\mapl-run.ps1`, low-memory loader) stays as a fallback.
