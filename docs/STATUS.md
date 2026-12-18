# SPECTRA status tracker

See `docs/HANDOFF.md` for rules, the handbook checklist and the full next-steps list.

Updated 18 Dec 2026, 16:45 IST. Tick items as they are done.

## Done
- [x] Plan, runbook, architecture docs
- [x] Pixel store, EMIT + Sentinel-2 + WorldCover ingest, map tiles
- [x] Three science engines and confounder classifier
- [x] Evaluation harness and report generator
- [x] LangGraph agent, DeepSeek V4.1 Flash on Modal (planner tested live: valid plan in 6 s)
- [x] Supabase schema, persistence (scene write tested from the laptop via the IPv4 pooler)
- [x] Desktop app UI in the Eagle Eye design, Tauri shell compiles
- [x] Real NASA EMIT scene + per-band uncertainty processed on the laptop (0.44 GB peak RAM)
- [x] Methane pipeline end to end on the laptop (first run: 0/2 plumes at the untuned threshold, r = 0.55 vs NASA)
- [x] Pitch deck and speaker script

## Remaining
| # | Item | Who | How |
|---|---|---|---|
| 1 | Methane rerun with smoothing + threshold chosen on the calibration granule | laptop | `scripts\run-all.ps1` step 4 |
| 1b | MAPL-EMIT (Google/JPL deep-learning model) on the same scenes, scored the same way | Modal GPU | `scripts\modal-setup.ps1` once, then `scripts.mapl_remote` |
| 2 | Restore Sentinel-2 sections of EVAL_REPORT.md (laptop has no S2 scenes yet) | laptop | `run-all.ps1` steps 2–3, 6 |
| 3 | Pixel latency benchmark on the laptop (report section 4 is empty) | laptop | `run-all.ps1` step 5 |
| 4 | Commit the full report | laptop | `run-all.ps1` step 7 |
| 5 | First run of the desktop app on Windows | Ayush | `cd app; npm run tauri dev` |
| 6 | One agent investigation end to end in the app (report writer + Supabase save untested live) | Ayush | Investigate tab, approve plan, download brief |
| 7 | EMIT ingest from the app's Satellite data page on Windows (only done via scripts so far) | Ayush | Satellite data → EMIT L2A → Nagpur city |
| 8 | Update deck results slide with methane numbers from EVAL_REPORT.md | Shreeviraj | after item 1 |
| 9 | Demo rehearsal: lake, roof, field, compare dates, split view, one agent task; warm up DeepSeek | team | — |
| 10 | Optional: installer build | Ayush | `cd app; npm run tauri build` |
| 11 | Optional: `npm audit` critical warning in the app dependencies | team | `cd app; npm audit` |
| 12 | Shreeviraj's own commits (e.g. wider Sentinel-2 time series, demo script) | Shreeviraj | from his machine |
