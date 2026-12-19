# SPECTRA status tracker

Updated 19 Dec 2026, 07:15 IST. Newest detail is in `docs/WORKLOG.md`; rules and the handbook checklist are in `docs/HANDOFF.md`; model results are in `docs/ML_RESULTS.md` and `EVAL_REPORT.md`.

## Handbook deliverables

| Handbook item | Status |
|---|---|
| EMIT L2A reflectance + L2B methane plumes via earthaccess | done |
| Sentinel-2 L2A, 12 bands + SCL, Planetary Computer STAC | done: 13 dates over Nagpur (incl. a cloudy one), 6 over Hingna |
| Orthorectified data-cube pipeline | done |
| Absorption signatures across VIS, red-edge, SWIR | done |
| Confounder suppression: masks + multi-date differencing | done: water false positives 62,613 → 4, crop 40,374 → 3,395 |
| Click a pixel → full spectrum, temporal change, exportable district brief | done |
| Side-by-side RGB vs spectral view | done |
| Severity, trends, local action brief | done |
| `EVAL_REPORT.md`: confounder rejection, F1 vs NASA L2B, lead time over RGB, latency | done; methane section now has the trained detectors on Delhi NCR (SegFormer 5 / 9 plumes, 7 false alarms, plume F1 0.48) |
| Live stage: unseen pixels with clouds, roofs, farmland | done on ingested areas; a new area must download first |
| Curve in < 500 ms | done: 2.3 ms median per click |
| No memory crash | done: 0.44 GB peak for a full EMIT scene |

## Also done
- Whole Nagpur district map, places to track, click-to-zoom, Mapbox place search
- Agent asks what to monitor (intake card), one-click demo personas with preloaded sessions
- LangGraph investigations with approval; continue after approval and after an engine restart
- Baseline vs our model stated on every layer card, the methane card and the Evaluation page
- Trained models: PROSAIL hybrid (crops), MDN (lakes, pretrained), U-Net and SegFormer methane detectors (Modal H100)
- Emission rates in kg/h (IME with ERA5 wind via Planetary Computer, Open-Meteo fallback)

## Fixed 19 Dec (morning)
- Analyst: a place named in words ("watch Butibori", "mark my field near Hingna") opens the place form, searches and marks the best match; Draw and Click work on every click
- Desktop app: map and place search were blocked by the app's content policy (Mapbox, label fonts); now allowed
- Supabase: falls back to the 6543 pooler when a network blocks 5432
- Pixel: a masked pixel also says what lies underneath, and is not scored
- Methane step in investigations: says when an EMIT pass exists outside the asked dates
- Evaluation page and the start script show the headline results, every number read from the result files
- Crop precision investigated: below random on most dates because harvest looks like stress, a hazy 13 Dec date and a 2021 answer key; no production change before judging

## Open
| # | Item | Notes |
|---|---|---|
| 1 | Crop lead time over RGB is weak (median 0 days) | researched: with matched false-alarm rates red-edge is not earlier in Oct-Dec; the defensible claim is sensitivity in dense canopy (3.6x NDRE, 4.3x PROSAIL CCC vs VARI). Needs a dated growing-season stress event |
| 1b | Cloud gaps: a pass under cloud is not scored, but a field can change during a run of cloudy passes | show the last clear date and days since; Sentinel-1 radar (sees through cloud) is the standard fix, not built |
| 2 | Pitch deck | done: follows the HackKumbh template order (title, team, idea, technical, feasibility, impact, demo); results and methane slides carry the 19 Dec numbers. The official 7-slide template is filled separately |
| 3 | Desktop installer | built with `scripts\start-spectra.ps1 -Build` (MSI + setup.exe); rebuild after 19 Dec 06:57 so the map policy fix is inside. The engine is not in the installer: start it with `scripts\run-engine.ps1` |
| 4 | Time to download a new area a judge picks | not measured on this laptop |
| 5 | CO2 plumes | NASA publishes EMIT L2B CO2 enhancement and plume products in the same form as methane; the methane records and grading could carry CO2. Not built |
