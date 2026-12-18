# Methane detection: how to use it and how it is wired into SPECTRA

Read this first. `README.md` has every file format, `RESULTS.md` every measured number, `INTEGRATION.md` the API contract for features built on top (farmer, eco officer, mining officer).

## 1. What you get

You give an area (a bounding box) and a name. The pipeline finds every NASA EMIT pass over it, runs the frozen **MAPL-EMIT v4** methane model (Google Research + NASA JPL) plus our checks, and writes one **record per plume** with location, date, strength (ppmÂ·m), status (`confirmed` / `candidate`), the checks behind that status and full provenance. The engine serves the records at `/api/ch4/...`, and the app shows them on the **Methane** page and in **Alerts**.

Measured so far: MAPL found 9/10 NASA plumes in Mumbai and 3/4 in Delhi (never used for tuning), with 0 false alerts on the Nagpur pass. `confirmed` alerts (plume's own spectrum shows methane) were all real NASA plumes in Delhi. Details and caveats: `RESULTS.md`.

## 2. One-time setup (Windows, everything on D:)

```powershell
cd <repo>
powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1      # engine venv backend\.venv + app packages
# methane model on the laptop (CPU): TensorFlow + MAPL + LinkNet in their own venv
py -3.11 -m venv backend\.venv-mapl
backend\.venv-mapl\Scripts\python.exe -m pip install "git+https://github.com/google-research/mapl.git@709e5940765bf83e558d6c86f45c8581fa159d39" onboard-methane-detection==0.1.2 h5netcdf netCDF4 scipy requests
# MAPL weights (374 MB, CC BY 4.0) into backend\data\models\mapl-emit-v4 (see scripts\mapl-run.ps1 step 2 for the exact download)
```

Credentials (never commit them):
- `backend\.env` â†’ `EARTHDATA_TOKEN=...` (free NASA Earthdata token, https://urs.earthdata.nasa.gov).
- Only if you use Modal: `python -m modal token new` once, then `modal secret create earthdata EARTHDATA_TOKEN=...`.
- NASA plume metadata folder (for NASA's own kg/h estimates on records): set `CH4_PLM_META` to a folder of `EMIT_L2B_CH4PLMMETA_*.json` files, or pass `--plume-meta`.

Before running Python by hand in a new shell: `Remove-Item Env:PROJ_LIB, Env:PROJ_DATA, Env:GDAL_DATA -ErrorAction SilentlyContinue` (PostGIS sets an old PROJ database).

## 3. Run it on an area

All commands from `backend\`.

**Fast path (Modal GPU, about 3 min per pass, costs credits):**
```powershell
.\.venv\Scripts\python.exe -m scripts.ch4_pipeline --region pune --bbox 73.70 18.40 74.05 18.70
```
Steps: `search` (NASA CMR) â†’ `prep` (our features, Modal) â†’ `pull` â†’ `detect` (MAPL + LinkNet + vetting, Modal) â†’ `records` (laptop). Re-running skips finished work. `--dry-run` shows the plan; `--steps records` rebuilds records only.

**Free path (laptop CPU, about 4â€“10 min per pass, mostly download time):**
```powershell
.\.venv\Scripts\python.exe -m scripts.ch4_pipeline --region pune --bbox 73.70 18.40 74.05 18.70 --steps search
#   prep still needs Modal today (our matched-filter features); then detect locally:
..\backend\.venv-mapl\Scripts\python.exe ..\services\ch4\run_local.py --subdir feat_pune --granules <granule ids from the manifest>
.\.venv\Scripts\python.exe -m scripts.ch4_build --detector pretrained --regions pune
```
`run_local.py` downloads one pass at a time, deletes the raw file after, and refuses to run with less than 15 GB free.

**Check the results:**
```powershell
.\.venv\Scripts\python.exe -m scripts.ch4_benchmark      # scores every method against NASA plumes (regions with detector outputs)
.\.venv\Scripts\python.exe -m pytest -q tests            # 38 tests, offline
```

## 4. See it in the app

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run-engine.ps1        # engine on http://127.0.0.1:8765
cd app; npm run dev                                                     # browser UI (or: npm run tauri dev for the desktop app)
```
Open **Methane** (second item in the sidebar): pick a region, pick a pass date, toggle the MAPL enhancement / LinkNet overlays, click the map for a pixel read (< 500 ms), click a plume outline for its record card. **Alerts** lists all methane records, confirmed first.

## 5. How the model is connected in the main code

```
NASA EMIT L1B radiance (.nc) â”€â”€â–º services/ch4/pretrained_core.py  process()
                                   â”œâ”€ MAPL-EMIT v4 (frozen, mapl.granule_inference) on the area + 128 px context
                                   â”‚    raw output Ã— 23.63 = ppmÂ·m (authors' v4 conversion)
                                   â”œâ”€ Mag1c-SAS + LinkNet (frozen ONNX, onboard-methane-detection)
                                   â””â”€ spectral_fit(): CH4 absorption fit of each plume (whole outline and core)
                                 runs on Modal: services/ch4/pretrained_app.py   or laptop: services/ch4/run_local.py
                                        â”‚ writes backend/data/ch4/pre/<subdir>/<granule>.npz + .json
our features (matched filter, EMIT cloud/water mask, NASA labels): services/ch4/modal_app.py prep
                                        â”‚ writes backend/data/ch4/<subdir>/<granule>.npz
                                        â–¼
backend/spectra/science/ch4_records_pre.py   build_scene()  â†’ records + overlays + pixel arrays
   (called by backend/scripts/ch4_build.py --detector pretrained, or the pipeline's records step)
                                        â”‚ writes backend/data/ch4/out/<region>/
                                        â–¼
backend/spectra/api/ch4.py  (router included in backend/spectra/api/main.py)  â†’ /api/ch4/regions, /{region}/scenes,
   /{region}/records, /{region}/{granule}/records, /overlay/{prob|mf}.png, /pixel?lon&lat
                                        â–¼
app/src/lib/api.ts (methane calls) â†’ app/src/pages/methane.tsx, components/methane-map.tsx,
   components/methane-record.tsx, pages/alerts.tsx
```

Rules that keep it trustworthy:
- No model runs on an API request. Everything is precomputed; a click reads arrays (p95 5.6 ms in tests).
- Records are deterministic: same inputs give byte-identical JSON (tested). Provenance carries granule ids, model versions and the code commit.
- `confirmed` = clear scene, not cloud, not water, and the plume's own spectrum shows methane (core fit t â‰¥ 2, chosen on Mumbai). Everything else MAPL finds is a `candidate` for review. LinkNet and the matched filter are shown as supporting checks only.
- We report ppmÂ·m, never our own kg/h. NASA's emission estimate appears only when a record overlaps a NASA plume, labelled as NASA's.

### Older parts still in the repo (not used by the product path)
- `services/ch4/core.py`, `backend/spectra/science/ch4_model.py`, `ch4_records.py`, `ch4_build --detector unet`: our from-scratch U-Net. It overfit Mumbai (0/4 in Delhi). Kept for the comparison in `RESULTS.md`.
- `services/mapl/modal_app.py`, `backend/scripts/mapl_*.py`: the earlier full-granule MAPL runs on Gujarat.

## 6. Connecting it to more of the app

- **Connected on main (19 Dec):** the agent tool `methane_records(bbox, dates)` in `agent/tools.py` (listed in `ALLOWED_TOOLS`) reads the records unchanged. Investigations run it once per area as the `run_methane` step, so the plan, approval, steps, result (`algorithm_version` `mapl-emit-v4+vet`) and brief are saved to Supabase like every other mission. The analyst chat answers methane questions from the same tool, with a records card; the methane session and the Evaluation page show `components/ch4-product.tsx` (records per region and `/api/ch4/benchmark`).
- **Farmer / eco officer / mining officer features:** call the endpoints in `INTEGRATION.md`. A mining view is a filter on record centroids near mine locations; an eco-officer view is records in a district bbox, confirmed first; the farmer view does not need methane.
- **New regions in the UI:** nothing to change; the Methane page lists whatever `/api/ch4/regions` returns.
- **Upgrading the model:** replace the detector inside `pretrained_core.process()` and keep its output keys (`mapl_ppm`, `mapl_labels`, `vet`), then rerun `ch4_benchmark` before switching. Bump `RECORD_VERSION` in `ch4_records_pre.py` when the record meaning changes.

## 7. Known limits

- Small evaluation: 10 Mumbai plume events, 4 Delhi, 1 Nagpur pass. Treat numbers as early.
- NASA's plume list is incomplete, so some "false alerts" may be real plumes.
- Plume-core vetting was recomputed only on Mumbai passes with NASA plumes; other Mumbai records use the whole-plume fit.
- Cloud-covered passes give `insufficient_data` scenes (most monsoon passes over Mumbai).
- The app's `Ch4Record` type in `app/src/lib/api.ts` was written for the older records; extra fields from the MAPL records (`spectral_fit_ppm_m`, `spectral_fit_r`) are not shown yet.
