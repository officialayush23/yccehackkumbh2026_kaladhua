# SPECTRA — Execution Plan (HackKumbh 2026 · SDG-01 Orbital Planet Health Monitor)

## 1. What we are building

SPECTRA is a desktop app (Tauri v2) for hyperspectral and multispectral Earth intelligence. It lets district officers, regulators and researchers:

1. **Explore**: open a real EMIT or Sentinel-2 scene over an Indian district and click any pixel. The full 380–2500 nm curve plots in under 500 ms, alongside reference signatures, quality flags and the change from another date.
2. **Investigate**: describe a task in plain language ("check crop stress around Nagpur over the last 30 days and rule out cloud"). A LangGraph agent plans it, runs the deterministic science tools, and returns evidence, not guesses.
3. **Report**: export a district action brief with severity, trend, confounders checked, uncertainty and provenance.

### Hard constraints from the handbook (pass/fail)

| # | Constraint | How we meet it |
|---|---|---|
| H1 | Every result is computed from real `.nc`/COG cubes, with no mocked overlays or hardcoded pins | Ingestion goes only through `earthaccess` (EMIT) and Planetary Computer STAC (S2). Every layer carries the source granule ID. |
| H2 | A pixel click plots the full multi-band curve in under 500 ms | Each scene is pre-converted to a **pixel-interleaved memmap** (rows × cols × bands, float16), so one click reads a single contiguous 570-byte record. Target is under 30 ms server-side. |
| H3 | Measurable confounder rejection against naive single-band thresholding | `eval/confounders.py` reports false-positive rate on cloud, shadow, bare-soil and built-up pixels, naive vs SPECTRA. |
| H4 | Validation against EMIT L2B plumes (IoU/F1) or lead-time over RGB | Both: methane IoU/F1 against `EMITL2BCH4PLM`; agriculture lead-time of NDRE/red-edge versus an RGB index. |
| H5 | No memory crashes on a 6 GB laptop | Memmaps and windowed reads only, a bounded LRU cache, one worker, and no full-cube `np.load`. |

### Rubric weighting drives priority
Spectral physics 30 · Confounders and validation 25 · Impact intelligence 20 · Pipeline and tiling 15 · UI 10. The UI is only 10 points, so science and evaluation come first.

## 2. Research: what others do, and what we take

| Source | What it is | What we take |
|---|---|---|
| NASA **EMIT-Data-Resources** (LP DAAC) | Official notebooks: earthaccess search, orthorectification via GLT, methane spectral fingerprint | The ortho-via-GLT approach, and the in-plume/out-of-plume ratio for the "methane fingerprint" panel |
| **EMIT GHG ATBD** (JPL D-107866) | NASA's methane algorithm, which uses a per-column adaptive matched filter | We implement a column-wise matched filter too, because EMIT's pushbroom detector columns have different noise |
| **mag1c** (Foote et al. 2020) and **marshsi** (UNEP IMEO MARS) | Open-source matched filters for EMIT, PRISMA and EnMAP | The CH4 target-signature generation (unit absorption × mean radiance). marshsi is an optional dependency. |
| **methane-filters-benchmark** (Růžička et al. 2025) | Mag1c-SAS is ~80× faster than mag1c; CEM and band selection compared | Band-window selection (2100–2450 nm) so the filter runs fast on a laptop |
| Mishra & Mishra 2012 (NDCI); Chilika and Vembanad studies | Chl-a in turbid Indian inland waters | NDCI for chl-a, NDTI for turbidity, and Indian lakes as demo sites |
| Kolluru et al. 2023 (Indian turbid productive waters) | 2-band red/NIR chl-a at 691/667 nm | EMIT hyperspectral chl-a ratio R(691)/R(667) |
| Pixxel Aurora, Carbon Mapper portal | Commercial hyperspectral consoles | UX patterns: map plus spectrum drawer, plume cards with uncertainty |
| tauri-fastapi-full-stack-template | Tauri 2 with a PyInstaller FastAPI sidecar | The sidecar architecture for the packaged build |

## 3. Missions: all three, one platform

Each mission is a separate deterministic engine with its own evaluation. No shared "generic classifier".

### Mission A: Agriculture stress (SDG 2)
- **Data:** EMIT L2A reflectance plus Sentinel-2 L2A (B02–B12, SCL).
- **Features:** NDVI, NDRE (B8A/B05), NDMI (B8A/B11). EMIT red-edge position (REP, linear four-point), continuum-removed chlorophyll well depth at ~680 nm, and canopy water band depth at 970/1200 nm.
- **Detection:** a seasonal-baseline z-score of NDRE/REP against the same-season median of previous years, gated by an NDVI > 0.3 vegetation mask and WorldCover cropland.
- **Validation:** **lead time** (days earlier than an RGB-only index such as VARI on B04/B03/B02 crosses its anomaly threshold), over a Sentinel-2 time series.

### Mission B: Water quality (SDG 6)
- **Water mask:** MNDWI > 0 AND SCL = 6, eroded one pixel to drop mixed shore pixels.
- **Chl-a proxy:** NDCI = (B05 − B04)/(B05 + B04). On EMIT, R(691)/R(667) and the 705 nm peak height.
- **Turbidity proxy:** NDTI = (B04 − B03)/(B04 + B03).
- **Outputs:** a bloom-risk class with uncertainty. We never call a pixel "toxic".
- **Validation:** temporal consistency, and CPCB annual ranges where available (labelled exploratory).

### Mission C: Methane super-emitters (SDG 13)
- **Data:** EMIT L1B radiance → column-wise matched filter → enhancement in ppm·m.
- **Confounders:** albedo normalisation, bright-surface flag from a SWIR albedo percentile, cloud mask, and the sensitivity layer from L2B.
- **Segmentation:** an uncertainty-aware threshold, connected components, and a minimum area.
- **Validation:** pixel IoU/F1 against `EMITL2BCH4PLM` plume complexes, plus enhancement MAE against `EMITL2BCH4ENH`.
- **We never report kg/h** without wind data and a flux method.

## 4. The agent: LLM only where it adds value

The LangGraph `StateGraph` is the real control tree:

```
parse_task (DeepSeek, JSON) ─► validate_plan (deterministic allowlist)
   ─► [interrupt: approve if est_download_mb > budget]
   ─► discover_scenes ─► quality_gate ─┬─► agriculture_engine ─┐
                                       ├─► water_engine ───────┼─► confounder_check
                                       └─► methane_engine ─────┘       │
                                                        temporal_compare ◄┘
                                                               │
                                       evidence_pack ─► write_report (DeepSeek) ─► persist
```

- DeepSeek is called **only** in `parse_task`, an optional `replan` (on a tool error), and `write_report`. Pixel and tile endpoints never touch the LLM.
- Each tool has a Pydantic schema, and the planner can only name allowlisted tools.
- Checkpointer: `PostgresSaver` on Supabase (`MemorySaver` offline), so runs can be resumed.
- Every node writes a row to `agent_steps`, and the UI streams progress over SSE.
- Scientific numbers and LLM prose are stored separately (`analysis_results` vs `reports.narrative`).

## 5. Stack

| Layer | Choice |
|---|---|
| Desktop shell | Tauri v2 (Rust); starts the local Python engine on launch, stops it on exit |
| UI | React + Vite + TypeScript, Tailwind, MapLibre GL, Plotly (spectra) |
| API | FastAPI with uvicorn |
| Raster | xarray / h5netcdf (EMIT), rasterio / rio-tiler (COG and tiles), numpy memmap (pixel store) |
| Discovery | earthaccess (EMIT), pystac-client + planetary-computer (S2) |
| Agent | LangGraph; DeepSeek V4.1 Flash served on Modal (OpenAI-compatible), used only for planning and the report |
| Persistence | Supabase free tier (Postgres + PostGIS + pgvector); scenes and COGs stay on the laptop's D: drive |
| Where compute runs | **Everything except LLM inference runs on the laptop.** All data sources are free and open (NASA EMIT, ESA Sentinel-2, ESA WorldCover). |

## 6. Build order (live-stage first)

1. **P0, live-stage spine:** EMIT L2A ingest → ortho → memmap → `/api/spectra/pixel` → map plus spectrum UI. Measure p50/p95.
2. **P0, tiles:** RGB, false-colour and index COGs → `/tiles/{z}/{x}/{y}`.
3. **P1, confounders and quality:** masks, plus `eval/confounders.py`.
4. **P1, engines:** methane MF; water NDCI/NDTI; agriculture NDRE/REP plus baseline.
5. **P1, eval:** IoU/F1 against L2B, lead time, and latency → `EVAL_REPORT.md`.
6. **P2, agent:** LangGraph graph, tools, SSE, Supabase persistence.
7. **P2, reports:** district brief export (Markdown/PDF).
8. **P3, hardening:** blind-pixel test set, memory soak (1,000 random clicks), offline fallback.

## 7. Team ownership (suggested)

| Area | Owner |
|---|---|
| Ingestion, memmap pixel store, tiles, Tauri shell | Ayush |
| Sentinel-2 time series, water engine, eval harness | Shreeviraj |
| Methane engine, agriculture engine | (team) |
| UI polish, demo script | (team) |

## 8. Demo script (3 minutes)
1. Open a Nagpur-district EMIT scene. Show the granule ID, date and 285 bands.
2. A judge clicks farmland. The curve appears with red edge, chlorophyll well and water bands annotated, and the latency badge shows a figure under 500 ms.
3. A judge clicks a cloud and then a bright roof. They are flagged, with the reason and the naive-vs-SPECTRA score shown.
4. Switch to the methane scene. Show the plume overlay against the NASA L2B outline, with IoU displayed.
5. Type a task to the agent. Watch the graph execute live, then open the exported district brief.
6. End on the `EVAL_REPORT.md` numbers.
