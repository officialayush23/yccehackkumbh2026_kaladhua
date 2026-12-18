# SPECTRA work log

Newest first. Each entry: what was asked, what was done, what is left. See `docs/HANDOFF.md` for the overall state.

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
