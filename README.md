# SPECTRA

Hyperspectral and multispectral Earth intelligence for Indian districts: crop stress, water quality and methane super-emitters, computed from real NASA EMIT and ESA Sentinel-2 cubes.

HackKumbh 2026 · SDG-01 Orbital Planet Health Monitor · YCCE Nagpur

- `app/` is the Tauri v2 desktop shell with the React + MapLibre UI
- `backend/` holds the FastAPI service, the science engines and the LangGraph agent
- `supabase/` holds the database migrations
- `eval/` holds the evaluation harness, which produces `EVAL_REPORT.md`
- `docs/` holds the plan and architecture

## Quick start (Windows laptop)
```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1
cd app; npm run tauri dev
```
Engine runs on the laptop; DeepSeek and the MAPL-EMIT methane model run as GPU services on Modal; state lives in Supabase. See [docs/HANDOFF.md](docs/HANDOFF.md), [docs/RUNBOOK.md](docs/RUNBOOK.md), [docs/PLAN.md](docs/PLAN.md) and [EVAL_REPORT.md](EVAL_REPORT.md).
