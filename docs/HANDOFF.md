# SPECTRA handoff

State as of 18 Dec 2026, 17:45 IST. Read this first, then `docs/STATUS.md` and `EVAL_REPORT.md`.

## 1. Rules (do not break)

1. **Real data only.** Every number, layer and pixel comes from ingested NASA EMIT or ESA Sentinel-2 cubes. No mocked overlays, RGB screenshots or hand-placed pins: the handbook disqualifies those.
2. **Computation runs on the laptop.** The only remote compute is the LLM (DeepSeek on Modal) for agent planning and report wording. The LLM never produces a number.
3. **Free / open-source only.** Planetary Computer (keyless), NASA Earthdata (free token), Supabase free tier, Modal credits.
4. **Everything on D:.** Repo `D:\GITHUB\yccehackkumbh2026_kaladhua`, data in `backend\data`, venvs in `backend\.venv` and `backend\.venv-mapl`.
5. **Secrets stay in `backend\.env`** (gitignored). Never commit it, never paste keys in chat or docs.
6. **Commits:** small, real, descriptive. Each teammate commits their own work from their own account.
7. **Honest claims.** Report what was measured, including weak results. Never claim to beat MAPL-EMIT, never claim trained deep-learning methane models (we have none), never present a guess as a measurement.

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
| Methane vs NASA (Gujarat, held-out granule) | 1/2 plumes hit, 861 false patches with the old setting choice; r = 0.55 vs NASA enhancement | laptop |
| MAPL-EMIT | not yet run successfully (out of memory; low-memory loader pushed) | laptop |

## 4. What is left, in order

1. `git pull`, then `powershell -ExecutionPolicy Bypass -File scripts\run-all.ps1`
   (skips finished steps: cloudy date, MAPL with low-memory loader, methane re-scored by plume-level F1, latency, report, commit). Close Chrome first: MAPL needs ~5 GB free RAM.
2. If MAPL still fails, the report keeps our detector only; say so honestly in the pitch.
3. `cd app; npm run tauri dev` and click through: Explore (cloudy date: click a cloud, a roof, a field, a lake; check the Temporal change panel and District brief), Missions, Evaluation.
4. Investigate: run one task end to end, approve the plan, open the brief, check the row in Supabase `investigations`.
5. Evaluation page: add the methane JSON and MAPL comparison (currently only agriculture/water are shown).
6. Update the deck results slide with the final EVAL_REPORT numbers; rehearse the 3-minute demo twice.
7. Optional: `npm audit` (1 critical), `npm run tauri build` for an installer.

## 5. Commands

```powershell
git pull
powershell -ExecutionPolicy Bypass -File scripts\run-all.ps1          # everything, resumable
powershell -ExecutionPolicy Bypass -File scripts\mapl-run.ps1         # MAPL only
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
- Pitch line: two independent detectors, physics and deep learning, both checked against NASA; agreement raises confidence.
- Not built (do not claim): SegFormer / U-Net / learnable matched filter, wind-aware validation, synthetic plume training.
- Cheap upgrades if time: Ledoit–Wolf covariance shrinkage in the matched filter; uncertainty-normalised enhancement (enh / CH4UNCERT) before thresholding; a third granule with no NASA plumes to count false alarms.

## 9. Option: Modal GPU microservice for heavy jobs

Use only for batch work that is not on the live-click path. Keep the laptop able to demo offline.

```
laptop engine ──POST /mapl {granule_id}──► Modal function (GPU)
                                           downloads L1B RAD+OBS from LP DAAC itself (Earthdata token as Modal secret)
                                           runs MAPL-EMIT (TF on GPU)
◄── enhancement.npy + predicted.parquet ───  (tens of MB, cached in backend\data\mapl)
```

Good fits: MAPL over many granules, a no-plume control granule, any future training. Trade-offs: breaks rule 2 unless the team agrees, needs internet, Earthdata token stored on Modal. Results are cached locally, so the stage demo still runs offline.
