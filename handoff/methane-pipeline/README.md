# Methane (CH4) plume pipeline

The pipeline takes an area (a bounding box) and a region name. It finds every NASA EMIT pass over the area, runs methane detectors on each pass, and writes plume records that the API at `/api/ch4/...` and the dashboard page `app/src/pages/methane.tsx` read. Every record is a patch where a detector saw methane-like signal. Each record carries the checks it passed or failed, a status (`confirmed` or `candidate`), and a pointer to NASA's own plume catalogue when NASA drew a plume there.

Related files in this folder:
- [RESULTS.md](RESULTS.md): measured accuracy, including what did not work.
- [INTEGRATION.md](INTEGRATION.md): how to build farmer, eco-officer and mining-officer features on the records.
- [REQUIREMENTS.md](REQUIREMENTS.md): exact package versions.

No data is copied here. All paths below are relative to the repo root.

## Architecture

```
 bbox + region name
        |
        v
 [1 search]  laptop -> NASA CMR (no login)
        |      EMITL1BRAD.001 granule ids + EMITL2BCH4PLM.002 plume outline URLs
        v
 backend/data/ch4/<region>_manifest.json
        |
        v
 [2 prep]    Modal, CPU (services/ch4/modal_app.py::prep_all -> prep)
        |      downloads L1B radiance, L2A mask, L2B CH4 enhancement + NASA plume outlines (Earthdata token)
        |      our matched filter, cloud/water flags, NASA plume label, cropped to the AOI grid
        v
 Modal volume "spectra-ch4": /<subdir>/<granule>.npz
        |
 [3 pull]    laptop <- Modal (modal_app.py::pull)
        v
 backend/data/ch4/<subdir>/<granule>.npz                      (feature file)
        |
 [4 detect]  Modal, T4 GPU (services/ch4/pretrained_app.py::run -> run_granule)
        |      frozen MAPL-EMIT v4 (units -> ppm*m), frozen Mag1c-SAS + LinkNet,
        |      our spectral vetting of every MAPL plume; results copied back to the laptop
        v
 backend/data/ch4/pre/<subdir>/<granule>.npz + .json           (detector output)
        |
 [5 records] laptop, CPU (backend/scripts/ch4_build.py -> spectra/science/ch4_records_pre.py)
        v
 backend/data/ch4/out/<region>/index.json, <g>.records.json, <g>.prob.png, <g>.mf.png, <g>.pix.npz
        |
 [6 serve]   backend/spectra/api/ch4.py  ->  /api/ch4/...  ->  app/src/pages/methane.tsx
```

`<subdir>` is `feat` for Mumbai and `feat_<region>` for every other region (`feat_delhi`, `feat_nagpur`, ...).

## Running it

All commands run from `backend\` in PowerShell, with the backend virtualenv:

```powershell
cd backend
Remove-Item Env:PROJ_LIB, Env:PROJ_DATA, Env:GDAL_DATA -ErrorAction SilentlyContinue   # foreign PROJ/GDAL paths break rasterio
.venv\Scripts\python.exe -m scripts.ch4_pipeline --region mumbai --bbox 72.75 18.85 73.15 19.30
```

This one command runs search, prep, pull, detect and records in order. Each step skips work that is already done, so you can start an interrupted run again with the same command. Options:

| option | meaning |
|---|---|
| `--region NAME` | lower-case letters, digits, `_` (the API rejects anything else) |
| `--bbox W S E N` | degrees, in the order west south east north; checked (west < east, south < north, in range) |
| `--temporal START,END` | optional, e.g. `2024-01-01T00:00:00Z,2026-12-31T23:59:59Z` |
| `--steps a,b,...` | subset of `search,prep,pull,detect,records` |
| `--refresh` | search NASA CMR again even if a manifest for the same bbox and time range exists |
| `--dry-run` | print the Modal commands it would run and run nothing (no cost) |

Steps that use Modal cost money. Use `--dry-run` first to see how many granules each step would send.

### The steps one by one

| step | exact command (from `backend\`) | runs on | skips |
|---|---|---|---|
| search | `.venv\Scripts\python.exe -m scripts.ch4_pipeline --region R --bbox W S E N --steps search` | laptop | reuses `<region>_manifest.json` if the bbox and time range match |
| prep | `... --steps prep` (calls `modal run services/ch4/modal_app.py::prep_all --manifest backend/data/ch4/<region>_manifest.todo.json --subdir <subdir>` from the repo root) | Modal CPU, 4 cores, 8 GB | granules with a local feature file, or listed as prepared/skipped in `prep_results_<subdir>.json` |
| pull | `... --steps pull` (calls `modal run services/ch4/modal_app.py::pull ...`) | laptop <- Modal | prepared granules already present and readable locally |
| detect | `... --steps detect` (calls `modal run services/ch4/pretrained_app.py::run --manifest ... --subdir <subdir> --only <granules>`) | Modal T4 GPU, 32 GB | granules whose detector `.npz` + `.json` already exist and open |
| records | `.venv\Scripts\python.exe -m scripts.ch4_build --detector pretrained --regions R` | laptop CPU | nothing to skip: rebuilding gives byte-identical files |

Other commands:
- Our older from-scratch model instead of the pretrained detectors: `.venv\Scripts\python.exe -m scripts.ch4_build --detector unet --bundle data/ch4/final --regions mumbai delhi nagpur`. This model is not recommended; see RESULTS.md.
- Benchmark of every detector on the same grid: `.venv\Scripts\python.exe -m scripts.ch4_benchmark`, which writes `backend/data/ch4/benchmark.json`.
- Serve the API: `.venv\Scripts\python.exe -m uvicorn spectra.api.main:app --port 8765`, the same command as `backend/Dockerfile`.
- Tests (offline, about 10 s): `.venv\Scripts\python.exe -m pytest tests -q`.

### Running on a new area

1. Pick a region name and a bbox, e.g. `--region pune --bbox 73.70 18.40 74.05 18.70`. Keep the AOI small. Every pixel is 0.000542 degrees (about 60 m), and the Delhi AOI of 0.6 x 0.55 degrees already gives grids of 1015 x 1107 px.
2. Dry run: `.venv\Scripts\python.exe -m scripts.ch4_pipeline --region pune --bbox 73.70 18.40 74.05 18.70 --dry-run`. The search step runs for real (it is free) and writes `data/ch4/pune_manifest.json`. The Modal commands are only printed.
3. Full run: the same command without `--dry-run`. Features land in `data/ch4/feat_pune/`, detector outputs in `data/ch4/pre/feat_pune/`, and records in `data/ch4/out/pune/`.
4. The API picks the region up on the next request to `/api/ch4/regions`. No restart is needed.
5. Optional: add the region to `REGIONS` in `backend/scripts/ch4_benchmark.py` to score it against NASA's catalogue. The benchmark only means something if NASA has plumes there: the Nagpur manifest has 0 NASA plume outlines.

Granules where the AOI covers fewer than 32 x 32 px of the swath are skipped by prep (`"skipped": "AOI outside swath"`). Mumbai's manifest lists 49 granules, and 31 were prepared.

## Inputs and outputs

### Manifest: `backend/data/ch4/<region>_manifest.json`
JSON object with these keys:
- `aoi`: `[west, south, east, north]`.
- `granules`: EMIT ids like `20260222T055246_2605304_013` (`YYYYMMDDTHHMMSS_ORBIT7_SCENE3`).
- `plume_urls`: NASA CH4PLM `.tif` URLs.
- `source`: text.
- `temporal`: optional.

Prep writes its results to `prep_results_<subdir>.json` next to the manifest; Mumbai's older file is `prep_results.json`. It is a list with one entry per granule, which has either `shape`, `skipped` or `error`, plus timings (`download_s`, `total_s`).

### Feature file (prep): `backend/data/ch4/<subdir>/<granule>.npz`
| key | dtype, shape | content |
|---|---|---|
| `x` | float16 `[10, H, W]` | features in order `features`: `mf` (our matched filter, ppm*m), `mf_snr`, `albedo`, `log_r`, `log_g`, `log_b`, `log_nir`, `log_swir1`, `cloud` (0/1), `water` (0/1). NaN outside the swath. |
| `label` | uint8 `[H, W]` | 1 inside a NASA CH4PLM plume outline |
| `valid` | bool `[H, W]` | usable pixel inside the swath |
| `nasa_enh`, `nasa_sens`, `nasa_unc` | float32 / float16 / float16 `[H, W]` | NASA L2B CH4 enhancement, sensitivity, uncertainty. Used for comparison only, never as a model input. |
| `transform` | float64 `[6]` | affine `a, b, c, d, e, f` of a north-up EPSG:4326 grid (`a` = pixel width in degrees, `e` < 0) |
| `features` | str `[10]` | the band names above |

### Detector output (detect): `backend/data/ch4/pre/<subdir>/<granule>.npz` + `.json`
The `.npz` is on exactly the feature file's grid. The records step refuses any shape or transform difference.

| key | dtype | content |
|---|---|---|
| `mapl_ppm` | float32 `[H, W]` | MAPL-EMIT v4 enhancement in ppm*m = max(0, raw) x 23.6326 |
| `mapl_raw` | float32 | MAPL raw output |
| `mapl_labels` | int16 | MAPL plume ids (0 = none); every id becomes one record |
| `linknet_prob` | float16 | Mag1c-SAS + LinkNet plume probability |
| `mag1c_sas` | float32 | Mag1c-SAS enhancement |
| `linknet_labels_0.16`, `_0.3`, `_0.5` | int32 | LinkNet patches at three thresholds (>= 6 px) |
| `transform` | float64 `[6]` | copied from the feature file |

The `.json` has these keys:
- `granule`, `subdir`.
- `mapl_plumes`, `mapl_meta`: MAPL's own plume metadata.
- `vet.mapl["<id>"]`: `fit_ppm_m`, `t`, `r`, `n_plume_px`, `n_bg_px`, `bands`, or `null` when the fit was impossible.
- `vet.mapl_core["<id>"]` (newer detector runs only): the same fit on the plume core. The records step prefers it when present.
- `vet.linknet["<threshold>"]`: the same fit for each LinkNet patch.
- `seconds`: `download`, `linknet`, `mapl`, `total`.
- `mapl_ppm_p99`, `unit_factor`, `mapl_commit`, `linknet`.

### Records (records step): `backend/data/ch4/out/<region>/`
| file | content |
|---|---|
| `index.json` | `region`, `generated_utc` (the only timestamp anywhere), `model` (detector description), `scenes` (one per granule: `granule`, `date_utc`, `bounds` [W,S,E,N], `shape`, `valid_share`, `status` `ok`/`insufficient_data`, `records`, `confirmed`, `nasa_plume_px`), and `errors` only if some scenes failed input validation |
| `<g>.records.json` | list of records (schema below), `[]` when nothing was detected |
| `<g>.prob.png` | RGBA overlay of LinkNet probability, transparent below 0.3 |
| `<g>.mf.png` | RGBA overlay of the MAPL enhancement (0-2000 ppm*m), transparent below 100 ppm*m |
| `<g>.pix.npz` | arrays for pixel clicks: `prob`, `mf` (MAPL ppm*m), `snr`, `albedo`, `valid`, `cloud`, `water`, `label`, `transform` |

Guarantees of the records step:
- **Validation.** Granule-id format, required keys, `x` = `[10, H, W]` in the expected band order, non-empty grid, matching shapes, and a north-up transform are checked. The detector grid must have the feature file's shape and transform within 1e-9 degrees. A matched filter or detector output that is NaN at every valid pixel is rejected, as is a summary JSON for a different granule. A failing scene is skipped with a message naming the file and the problem, listed under `errors` in `index.json`, and `ch4_build` exits with status 1. If every scene fails, the old `index.json` is left untouched.
- **No half files.** Every file is written to a temporary name and renamed. Overlays and pixel arrays are written first, then records, and `index.json` last.
- **Deterministic.** Records contain no timestamps. Values that would be NaN or infinite are written as `null`. Two runs on the same inputs give byte-identical records, PNGs and pixel arrays; only `index.json`'s `generated_utc` changes. `tests/test_ch4_records.py` checks this.

## Record schema

The fields below come from `ch4_records_pre.py` (record version `ch4rec-pre-2`). The plan-level contract is in `docs/PLAN-v2.md` section 1.

| field | type | meaning |
|---|---|---|
| `id` | str | `ch4-<granule>-m<MAPL plume id, 3 digits>`; stable across rebuilds |
| `mission` | str | always `methane` |
| `status` | str | `confirmed` or `candidate` (see INTEGRATION.md) |
| `date_utc` | str | acquisition time, from the granule id |
| `geometry` | GeoJSON | Polygon or MultiPolygon of the patch (EPSG:4326, simplified at 0.0002 degrees) |
| `centroid`, `peak` | [lon, lat] | patch centre; pixel of the highest MAPL enhancement |
| `score` | float or null | spectral-fit t-value (evidence of methane absorption in the radiance) |
| `severity` | str | `high` if max_ppm_m >= 1500, `moderate` if >= 800, else `low` |
| `measurements` | object | `area_px`, `area_km2`, `max_ppm_m`, `mean_ppm_m` (MAPL), `spectral_fit_ppm_m`, `spectral_fit_r` (our vetting fit), `max_snr` (our matched filter / column noise), `max_prob` (LinkNet) |
| `checks` | list | `{name, passed, rule, value?}`, in this order: `clear_scene` (valid share >= 0.2), `not_cloud`, `not_water` (< 50 %), `spectral_fit` (t >= 3 and enhancement > 0, on the plume core `vet.mapl_core` when the detector JSON has it, else on the whole plume `vet.mapl`; the rule text says which), `linknet_agrees` (p > 0.3 within 2 px), `matched_filter_agrees` (> 6 sigma within 2 px) |
| `reasons` | list[str] | names of the checks that failed |
| `reference` | object | `source`, `overlaps_nasa_plume` (bool), and `nasa.plumes` (NASA's own metadata for plumes within 10 km) when it overlaps |
| `provenance` | object | `granule`, `mask_granule`, `record_version`, `model` (`primary`, `unit_factor_ppm_m_per_raw`, `second_opinion`, `vetting`), `code_commit` |

`confirmed` = `clear_scene`, `not_cloud` and `not_water` pass, and at least one of `spectral_fit`, `linknet_agrees` or `matched_filter_agrees` passes. MAPL is the primary detector and vetting is a check, not a filter: every MAPL plume on valid pixels becomes a record, `candidate` if it fails.

Example: a real record from Mumbai, granule `20250323T085611_2508206_002`, built from the files in `backend/data/ch4/feat` and `pre/feat`. The polygon ring (121 points) is cut for space; everything else is verbatim.

```json
{
 "id": "ch4-20250323T085611_2508206_002-m001",
 "mission": "methane",
 "status": "confirmed",
 "date_utc": "2025-03-23T08:56:11Z",
 "geometry": {"type": "Polygon", "coordinates": [[[72.95548270041262, 19.127470630445963], [72.95548270041262, 19.126928397925706], "... 119 more points"]]},
 "centroid": [72.96679, 19.11902],
 "peak": [72.95684, 19.12395],
 "score": 12.26,
 "severity": "moderate",
 "measurements": {"area_px": 594, "area_km2": 2.045, "max_ppm_m": 1000.4, "mean_ppm_m": 188.7,
                  "spectral_fit_ppm_m": 3468.8, "spectral_fit_r": 0.906, "max_snr": 47.88, "max_prob": 0.3618},
 "checks": [
  {"name": "clear_scene", "passed": true, "value": 0.584, "rule": ">= 0.2"},
  {"name": "not_cloud", "passed": true, "rule": "no EMIT cloud/cirrus flag in patch"},
  {"name": "not_water", "passed": true, "value": 0.0, "rule": "< 50% water"},
  {"name": "spectral_fit", "passed": true, "value": 12.26, "rule": "methane absorption fit (whole plume, vet.mapl) t >= 3.0, enhancement > 0"},
  {"name": "linknet_agrees", "passed": true, "rule": "Mag1c-SAS + LinkNet p > 0.3 nearby"},
  {"name": "matched_filter_agrees", "passed": true, "rule": "matched filter > 6.0 sigma nearby"}
 ],
 "reasons": [],
 "reference": {"source": "NASA EMIT L2B CH4PLM v002", "overlaps_nasa_plume": true,
               "nasa": {"plumes": [{"plume_id": "CH4_PlumeComplex-3874", "max_ppm_m": 2401.0, "emission_kg_h": 1676.6577,
                                    "emission_uncertainty_kg_h": 534.4674, "wind_m_s": 3.6443, "lat": 19.1234, "lon": 72.95575}]}},
 "provenance": {"granule": "EMIT_L1B_RAD_001_20250323T085611_2508206_002",
                "mask_granule": "EMIT_L2A_MASK_001_20250323T085611_2508206_002", "record_version": "ch4rec-pre-2",
                "model": {"primary": "MAPL-EMIT v4 (frozen, commit 709e594)", "unit_factor_ppm_m_per_raw": 23.632616792392188,
                          "second_opinion": "onboard-methane-detection 0.1.2", "vetting": "CH4 fit t >= 3.0"},
                "code_commit": "bd3b3ed"}
}
```

Records built with `--detector unet` (record version `ch4rec-2`) use the same top-level fields with some differences:
- `score` is the mean model probability.
- The checks are `clear_scene`, `not_cloud`, `not_water`, `signal_strength`, `size`, `two_detectors_agree`.
- `measurements` lacks the `spectral_fit_*` keys.
- `provenance.model` holds `weights` (sha256 prefixes), `threshold` and `min_px`, and provenance adds `feature_version`.

## Time and cost per granule (measured)

All times come from the result files in `backend/data/ch4`.

| step | where | per granule | source |
|---|---|---|---|
| prep, Mumbai AOI | Modal CPU (4 cores, 8 GB) | 8.9 - 21.1 s (median 15.2 s, 31 granules) | `prep_results.json` `total_s` |
| prep, Delhi AOI | Modal CPU | 51.6 - 1217.9 s (median 94.0 s, 27 granules) | `prep_results_feat_delhi.json` |
| prep, Nagpur AOI | Modal CPU | 52.3 - 194.7 s (median 58.8 s, 4 granules) | `prep_results_feat_nagpur.json` |
| detect | Modal T4 GPU, 4 CPU, 32 GB | 99.8 - 471.6 s (median 122.3 s, 31 Mumbai granules); e.g. `20260222T055246_2605304_013`: 190.4 s = 88.3 s download + 93.0 s MAPL + 4.4 s LinkNet | `pre/feat/*.json` `seconds` |
| records | laptop CPU | 31 Mumbai scenes in about 17-20 s | `ch4_build` output |

As a rule of thumb, plan on about 16-120 s of prep and about 190 s of detect per granule. Downloading NASA files is a large part of both. Modal bills per second of container time, so cost scales with these times and the number of granules. Check the current CPU and T4 rates on Modal's pricing page; no dollar figure was measured here. Granules run in parallel on Modal (`.map`), so wall time is much shorter than the sum.

## Credentials

| what | where it is used | how to set it |
|---|---|---|
| Modal account | prep, pull, detect | `.venv\Scripts\python.exe -m modal setup` (or `modal token set`) on the laptop |
| NASA Earthdata token | prep and detect download from LP DAAC inside Modal | a Modal secret named `earthdata` holding `EARTHDATA_TOKEN=<token>` (`modal secret create earthdata EARTHDATA_TOKEN=...`) |
| none | search (NASA CMR is public), records, API | |

Never put the token in code, manifests or this folder. `backend/.env` (git-ignored) may hold `EARTHDATA_TOKEN` for the laptop engine. The methane pipeline itself only reads the token inside Modal.

Other machine-specific setting: NASA's plume metadata (emission estimates) is read from `D:\nagpur hacks\datasets\SDG-01\emit\ch4plm_v002`. On another machine, set `CH4_PLM_META` or pass `--plume-meta` to `ch4_build`. If the folder is missing, records are still built, without the `reference.nasa` block, and a warning is printed.

## Code map

| file | role |
|---|---|
| `backend/scripts/ch4_pipeline.py` | one-command driver with resumable steps |
| `backend/scripts/ch4_build.py` | records step for one or more regions; also reads NASA plume metadata |
| `backend/spectra/science/ch4_records_pre.py` | records from the pretrained detectors (default) |
| `backend/spectra/science/ch4_records.py` | records from the from-scratch U-Net; shared validation, atomic writes, overlays |
| `backend/spectra/science/ch4_model.py`, `services/ch4/core.py` | U-Net inference and the shared feature definition |
| `backend/spectra/api/ch4.py` | API |
| `services/ch4/modal_app.py` | prep, pull, and U-Net training (Modal) |
| `services/ch4/pretrained_app.py` | detect (Modal) |
| `backend/scripts/ch4_benchmark.py` | benchmark against NASA CH4PLM |
| `backend/tests/test_ch4_records.py`, `test_ch4_api.py` | tests |
| `docs/ch4/` | model report, cross-validation and external test results |
