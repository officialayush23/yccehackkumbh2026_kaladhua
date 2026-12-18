# Runbook: run SPECTRA locally and on the cloud box

## 1. Accounts and keys (put them in `backend/.env`; see `.env.example`)
| Key | Where | Purpose |
|---|---|---|
| `EARTHDATA_USERNAME` / `EARTHDATA_PASSWORD` | https://urs.earthdata.nasa.gov (authorise the "LP DAAC Data Pool" app in your profile) | EMIT L1B / L2A / L2B downloads |
| none | https://planetarycomputer.microsoft.com/api/stac/v1 | Sentinel-2 L2A + SCL, WorldCover |
| `DEEPSEEK_API_KEY` | https://platform.deepseek.com/api_keys | agent planner and report writer |
| `SUPABASE_DB_URL` | Supabase → SPECTRA → Settings → Database (session pooler URI) | agent checkpoints and results |

## 2. Cloud backend (recommended for the demo: 8 GB+ RAM VM)
```bash
cd backend
docker build -t spectra-api .
docker run -d --env-file .env -v $PWD/data:/data -p 8765:8765 spectra-api
```

## 3. Ingest demo scenes (run on the cloud box)
```bash
# EMIT reflectance over Nagpur district, cropped to the district box
python -m spectra.ingest.emit --short-name EMITL2ARFL --bbox 78.3 20.6 79.6 21.7 \
  --start 2025-10-01 --end 2026-12-15 --crop
# EMIT radiance for methane (full granule, no crop), then the matched filter
python -m spectra.ingest.emit --short-name EMITL1BRAD --bbox <plume bbox> --start ... --end ...
python -m scripts.run_methane --l1b data/raw/EMIT_L1B_RAD_<...>.nc --scene <scene_id>
```
The CH4 filter needs `data/ch4_unit_absorption.npy` (285 values, per ppm·m), generated from
mag1c/marshsi absorption tables. Do not substitute a made-up curve.

## 4. Desktop app
```bash
cd app && npm install
VITE_SPECTRA_API=http://<cloud-ip>:8765 npm run tauri dev
# or fully local on a laptop:
SPECTRA_BACKEND_CMD="python -m spectra.api.main" SPECTRA_BACKEND_DIR=../backend npm run tauri dev
```
Add `http://<cloud-ip>:8765` to `connect-src`/`img-src` in `src-tauri/tauri.conf.json` for the cloud build.
`tauri build` needs icons: `npx tauri icon path/to/logo.png`.

## 5. Before going on stage
- `pytest backend/tests`
- `python -m scripts.bench_latency --scene <id> -n 1000`, and paste the table into `EVAL_REPORT.md`
- Click a cloud, a roof, farmland and water on each demo scene, and check the class and reasons make sense
