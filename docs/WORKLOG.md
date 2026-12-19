# SPECTRA work log

Newest first. Each entry: what was asked, what was done, what is left. See `docs/HANDOFF.md` for the overall state.

## 19 Dec 2026, 05:30 IST: investigation status, dashboard and PDF; clouds on maps; terminal metrics; monitoring

| # | Change | Status |
|---|---|---|
| 1 | Tasks tray links (`/investigate?id=`) now open that investigation: the page replays it and follows it live. Steps not in the plan say "not asked in this task" instead of looking stuck; a running task says so; times over 1 s show in seconds. Each step is also printed in the engine terminal | done |
| 2 | Investigation dashboard (`components/brief-dashboard.tsx`): per mission KPIs, line charts (flagged share and median NDRE by date; NDCI by date), lowest-NDRE spots to visit, methane records with NASA's kg/h, confounder KPIs; the LLM brief below it, rendered as formatted text and labelled as written by the language model. The chat run card shows the formatted brief and links to the dashboard | done |
| 3 | PDF / HTML brief (`spectra/reports.py`) rebuilt: KPI tiles, static SVG charts that print, tables, formatted narrative, source scenes; Markdown export has per-date tables | done, checked as a rendered page |
| 4 | Crop and water engines: hotspot samples are now the 50 most extreme pixels, one per 1 km cell (they all came from the first rows read before); crop result adds median NDRE of green pixels | done |
| 5 | Clouds on index maps: NDVI / NDRE / NDMI / NDCI / NDTI / MNDWI layers mark cloud, cirrus and shadow pixels as "not scored" (grey stripes) instead of colouring them as low chlorophyll or dry. 25 scenes rebuilt with `python -m scripts.rebuild_index_layers`. Stats already skipped them | done |
| 6 | Engine terminal: prints every measured metric at startup (precision, recall, F1, false-positive reduction) via `spectra/metrics_summary.py`; also `python -m scripts.show_metrics`. Polling requests (`/health`, `/api/ingest`, tiles) are no longer logged | done |
| 7 | Monitoring: the place picker can watch an area that is already downloaded (no download); "Follow me" on the session map shows your live position and reads the satellite pixel under you when you are inside an analysed area | done, type-checked |
| 8 | Evaluation page: the methane rows of "What we compare against" now show the Delhi NCR results (SegFormer 5/9 vs NASA threshold 1/9; MAPL + our check 1/4 confirmed with 0 false vs MAPL 3/4 with 11 false; Mumbai 9/10 found by MAPL); the old two-scene Gujarat card is titled as the earlier study | done |

## 19 Dec 2026, 05:00 IST: DeepSeek limits raised; NASA's kg/h on methane records

| # | Change | Status |
|---|---|---|
| 1 | DeepSeek limits moved to settings (`backend/spectra/config.py`, override in `backend/.env`): `LLM_MAX_TOKENS` 16,384 for every call (was 300 to 6,000; reasoning tokens count against it), `LLM_FACTS_CHARS` 60,000 characters of engine facts (was 6,000 for chat and 12,000 for briefs), reasoning effort `LLM_EFFORT_PLAN` medium (was low), `LLM_EFFORT_REPORT` high (was medium), `LLM_EFFORT_CHAT` low (kept, so chat answers stay fast). The deployed model reports a 1,048,576-token context, so these are our limits, not the model's | done |
| 2 | NASA plume metadata: new `python -m scripts.fetch_plm_meta` downloads EMIT L2B CH4PLM v002 metadata for every methane region from CMR (Earthdata token) into `backend/data/ch4/plm_meta/` (the default folder `ch4_build` now reads). 12 files (Mumbai 6, Delhi 6, Nagpur 0). Records rebuilt: 10 records overlap a NASA plume and carry NASA's own estimate (848 to 4,787 kg/h, with uncertainty and wind); NASA writes NA for the 2026-01-20 Mumbai plume and the 2026-02-22 plume at 73.025 E | done |
| 3 | The agent tool, chat card and brief pass NASA's estimate on, labelled as NASA's, never as SPECTRA's | done |

## 19 Dec 2026, 04:30 IST: MAPL-EMIT methane pipeline merged into main and wired into the agent, chat and app

Asked: integrate the teammate's methane branch (`feat/declutter-admin-usecases`: frozen MAPL-EMIT v4 + our spectral check, plume records, `/api/ch4`, Methane and Alerts pages) and test everything end to end, including agent, tasks and the audit trail.

| # | Change | Status |
|---|---|---|
| 1 | Merged the branch (13 commits). Conflicts resolved: `api/main.py` (both `areas` and `ch4` routers), `ingest/emit.py` (same regex), `lib/api.ts` (both call sets; the methane calls had landed inside the `Area` type), `map-view.tsx`, `app-shell.tsx` and `nav.ts` (kept the sign-in gate, personas and sidebar; added "Methane plume records" and "Alerts"), `App.tsx` (sign-in gate kept; `/methane`, `/alerts`, `/admin` routes added; `RoleProvider` inside the auth provider) | done |
| 2 | Agent: new tool `methane_records(bbox, dates)` in `agent/tools.py`, listed in `ALLOWED_TOOLS`. In investigations the methane step now runs once per area and reads the records unchanged (no model runs); `algorithm_version` saved as `mapl-emit-v4+vet` | done: Mumbai investigation planned, approved, 24 passes scored, 12 confirmed / 22 candidates, 1,671-character brief in 44 s |
| 3 | Audit trail: that investigation is in Supabase with status `completed`, 10 `agent_steps`, one `analysis_results` row (engine methane, `mapl-emit-v4+vet`) and the report (DeepSeek) | checked by query |
| 4 | Analyst chat: methane questions answer from the records (area in view plus every processed region) with a records card that flies the map to each plume | done, checked in browser |
| 5 | Methane session and Evaluation page: new "Plume records" card (`components/ch4-product.tsx`) with regions, confirmed counts and the benchmark rows labelled pretrained vs our product, served by new `/api/ch4/benchmark` from `docs/ch4/benchmark.json` | done, checked in browser |
| 6 | Data on this laptop: Mumbai MAPL outputs pulled from the Modal volume (read only, no compute). Nagpur pass and Delhi passes run on the laptop CPU with `services/ch4/run_local.py` (free). Installed `pillow` in `.venv`, `h5netcdf`, `netCDF4`, `onboard-methane-detection` in `.venv-mapl` | Mumbai 31 passes / 44 records / 16 confirmed; Nagpur 1 pass / 0 records |
| 7 | `ch4_build.py` default NASA plume-metadata folder pointed at `backend/data/ch4/plm_meta` (was a path on the other machine). Without those files records carry no NASA kg/h reference | done; metadata files not downloaded yet |
| 8 | Methane page header shows the model and the confirm rule instead of "Model threshold , minimum px" | done |
| 9 | Tests: 56 passed, 3 skipped (engine venv). Browser: methane persona, records card, analyst answer, records page with pixel read (49 ms), alerts, evaluation, investigation log, admin: all passed, no page errors, no failed engine calls | done |

| 10 | Delhi pass 20250330T063247 ran out of memory on this 16 GB laptop: the laptop reader filled the whole orthorectified swath (2540 x 2858 x 285 floats, 7.7 GB) before MAPL cropped it. `mapl_lowmem.lean_read_emit_netcdf` now takes a window and fills only the area MAPL uses (same values as reading all and cropping); `pretrained_core.process` passes it. All 3 Delhi passes then ran: 14 records, 1 confirmed, the same as the other machine | done |

Open: NASA plume metadata (`EMIT_L2B_CH4PLMMETA_*.json`) for Mumbai and Delhi is not on this laptop, so records show no NASA kg/h reference. Modal spend is $14.97, over the $12 cap; no Modal compute was used in this round.

## 19 Dec 2026, 03:10 IST: evaluation report, status, demo run-through, crop lead-time research

| # | Change | Status |
|---|---|---|
| 1 | `EVAL_REPORT.md` section 5a: the trained methane detectors on Delhi NCR (27 scenes, 9 NASA plumes) and Nagpur, each row labelled baseline or our model, plume F1; section 5b keeps the earlier Gujarat study; new section 6 for PROSAIL and MDN. All generated by `scripts.write_eval_report` from the result files (it reuses `/api/eval/models`) | done |
| 2 | Report fixes: garbled arrow in the latency table (`latency.md` repaired; `run-all.ps1` now reads Python output as UTF-8); a pre-existing bug where the consensus section overwrote the results variable; NDRE label corrected to 790/720 nm (B07/B05), which is what `evaluation.py` computes | done |
| 3 | `docs/STATUS.md` rewritten against the handbook checklist | done |
| 4 | Demo run-through in a real browser (`backend/data/demo_run.py`): officer persona, NDRE + baseline card, field pixel, cloudy 16 Oct, cloud pixel, three analyst questions (stress, prompt injection, out of scope), lakes + muddiness, lake ranking, methane, evaluation. All steps passed, no page errors, no failed engine calls | done |
| 5 | Found and fixed in the run-through: garbled `Â·` in the chat brief card (workspace.tsx had been saved through a wrong code page); a demo persona opened the right session but the Crops page kept the previous role (profile reloaded after the switch); farmer page said "doing normally" next to "Looks like water shortage" (mild dips now say "a little below usual, not stress yet") | done, re-checked in browser |
| 6 | Crop lead time over RGB (risk 2) researched, scratch work in `backend/data/leadtime_research/`. With equal false-alarm rates, harvest excluded and a held-out half, red-edge does not warn earlier than RGB in Oct-Dec (VARI about 12-15 days earlier, because ripening is visible yellowing). The defensible claim is sensitivity: in dense canopy (NDVI >= 0.7, 11,300 px) NDRE and PROSAIL CCC carry 3.6x and 4.3x more repeatable between-field signal than VARI. A lead-time test needs a dated stress event in the growing season | researched; not yet in the report |

Open: places "test-crop1" and "My field" left in the demo sessions by browser tests.

## 19 Dec 2026, 02:15 IST: baseline vs our model in the UI; investigation continues after approval and after an engine restart

Asked: state plainly in the UI what the baseline is and what our model shows; fix the investigation stopping after the approval step.

| # | Change | Where | Status |
|---|---|---|---|
| 1 | Every map layer's "On the map" card has a "Baseline vs our model" block: the baseline method, our method, and the number that compares them (from the evaluation files) | `spectra/layer_stats.py` `comparison()`, `components/layer-panel.tsx` `BaselineVsModel` | done, checked in browser |
| 2 | Methane card: table of the 3 baselines and our 2 models on the same Delhi NCR test, each row labelled "Baseline" or "Our model"; "On the map now" says what NASA confirmed and what our model flagged on the shown scene | `components/methane-plumes.tsx` | done, checked |
| 3 | Evaluation page column headers say "Baseline" and "Our model" | `pages/evaluation.tsx` | done |
| 4 | Investigation stream: the engine keeps every message per investigation; each stream replays from `?since=`, so the stream opened after Approve, a reconnect or a second tab never loses or steals messages. The client reconnects up to 8 times from its last message | `spectra/api/agent.py`, `followInvestigation` in `lib/api.ts`, `pages/investigate.tsx`, `RunView` in `pages/workspace.tsx` | done: API test and browser test, brief shown 54 s after Approve |
| 5 | District brief was cut off mid-sentence (reasoning tokens used up the 2,048-token cap). Cap raised to 6,000, retried with less reasoning if still cut, and marked incomplete if so | `spectra/agent/llm.py` | done: brief 109 to 1,586 characters |

| 6 | Investigations survive an engine restart: the event log is rebuilt from the LangGraph checkpoint in Supabase Postgres. Paused runs show the approval question again and can be approved; finished runs replay with their report (report.md and .html work again); runs cut off mid-way resume from their last saved step | `_restore` in `spectra/api/agent.py` | done: restarted the engine with a run waiting for approval, approved it after the restart, brief 1,855 characters; a finished run's report.md served after restart |

Decision (user, 19 Dec): keep Open-Meteo as the ERA5 wind source for emission rates. Open source is not a requirement, so its non-commercial licence is fine for this project.

## 19 Dec 2026, 01:50 IST: round-2 fixes, status

| # | Problem | Fix | Status |
|---|---|---|---|
| 1 | Farmer saw every role's sessions | sector page lists only the current role's sessions (`pages/sector.tsx`) | done, checked in browser |
| 2 | Chlorophyll / moisture: no stats, no "where high or low" | `/api/layers/{scene}/{layer}/stats` (`spectra/layer_stats.py`) + "On the map" card: legend, hectares per colour, lowest and highest 2 km sectors (click to fly). Map tiles for NDRE, NDMI, NDVI now use the same colour classes as the legend | done, checked |
| 3 | No sign of a running download | header "Downloads" drop-down, spinner and animated count; reloads the scene list when a job finishes (`components/downloads.tsx`) | done |
| 4 | Timeline missing for a new area | passes bar shows from 1 date | done |
| 5 | Clouds layer silent on a clear day | cloud card: today's cloud and shadow share, and the cloudiest passes this season as buttons that switch the date | done, checked |
| 6 | Pixel panel empty for a farmer | clicking the field also opens the pixel | done |
| 7 | Analyst forced every question into a crop brief | new intents: `landcover` (ESA WorldCover breakdown), `out_of_scope` (says why, lists what it can do), `refused` (prompt-injection guard, never sent to the model). Water sessions route "where first" to a ranked lake list and fly to it | done, tested with DeepSeek |
| 8 | "the connection is closed" on investigations | Supabase connection pool with health check for the LangGraph checkpointer | done: full run parse -> approval -> report in 70 s |
| 9 | Data page job done, app shows nothing | Downloads drop-down and sessions reload scenes and areas when new scenes appear | done |
| 10 | Mud layer "not working" | the layer worked; all four lakes are clear (234 ha clear, 2 ha slightly muddy on 15 Dec) and nothing said so. The new card shows the hectares per class | done |
| 11 | Explore: no practical meaning | "What this spot means on the ground" verdict on Explore and in the session pixel panel: crop healthy or stressed (chlorophyll, water), water clean or algae / muddy, or why not scored | done |
| 12 | Methane: nothing to show over Nagpur | methane session lists the Delhi NCR and Nagpur test scenes; each lays NASA's enhancement, NASA's plume outline and the SegFormer detections on the map (`services/ch4seg` `examples`, `/api/methane/examples`) | done |
| 13 | Half-written `quality.tif` broke tiles | a tile that fails to open is rebuilt once | done |

Still open: the investigation event stream closes at the approval step and the UI must reconnect (the run itself completes; check the Investigate page shows the second half).

## 19 Dec 2026, 01:15 IST: demo walk-through feedback (round 2)

Reported from a click-through of the app. Status of each item:

| # | Problem | Cause | Status |
|---|---|---|---|
| 1 | A farmer sees every other role's sessions | the sector page lists all sessions of the account; the demo account holds all personas | in progress: list only the current role's sessions |
| 2 | Chlorophyll / moisture layers: no stats, no "where is it high or low" | layers had only a one-line caption | in progress: per-layer stats (hectares per class, lowest and highest 2 km sectors) and a colour legend |
| 3 | No sign that a download is running | ingest jobs only show on the Satellite data page | in progress: header drop-down with an animated count |
| 4 | Timeline missing for a new area | the passes bar shows only with 2 or more dates | in progress |
| 5 | Clouds layer shows nothing on a clear day; stats do not change | 15 Dec is clear; no cloud stats card | in progress: cloud card with today's share and the cloudiest dates, one click to show them |
| 6 | Pixel panel empty in a farmer session | farmer clicks set the field but did not open the pixel | in progress |
| 7 | Analyst answers "the nature in Nagpur strip" with a crop brief | the router forces every message into a known intent | in progress: out-of-scope intent that says what it can and cannot do; prompt-injection guard |
| 8 | "the connection is closed" on New investigation | one long-lived Supabase connection, dropped by the pooler when idle | fixed: connection pool with a health check (`agent/graph.py`) |
| 9 | Data page job "completed" but nothing appears in the app | the app's scene list was loaded once at start | in progress: refresh scenes and areas when a job finishes |
| 10 | Mud layer not working | to check | in progress |
| 11 | Explore page: technical words, no practical meaning, no colour legend | | in progress |
| 12 | Methane: Nagpur has no plumes to show | true: NASA lists none there | in progress: show the Delhi NCR test scenes with NASA's plumes and the trained model's detections |
| 13 | Broken tile file (`quality.tif` half-written by an old crash) | written before the build lock existed | fixed: a tile that fails to open is rebuilt once (`api/tiles.py`) |

## 19 Dec 2026, 00:45 IST: models trained and pushed

- Crop chlorophyll / leaf water / leaf area (PROSAIL hybrid) and lake chl-a (MDN): `docs/ML_RESULTS.md` sections 1-3.
- Methane U-Net and SegFormer trained on NASA's reviewed plume masks (India held out), 15 min each on one H100: `docs/ML_RESULTS.md` section 4. SegFormer: Delhi NCR 5/9 NASA plumes, 7 false alarms; Nagpur 0 false alarms.
- Modal spend this session: about $4-5 of the $12 cap (estimate; check the Modal billing page).
