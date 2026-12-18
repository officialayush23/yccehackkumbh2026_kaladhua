# SPECTRA v2 plan: locations, full-district map, trained models, baselines

Written after a full read of the repo at `a732a95` (persona-first app, methane consensus) and live checks of every service.

## 0. What was checked, and the result

| Check | Result |
|---|---|
| Repo | clean, fast-forwarded to `origin/main` `a732a95`; 14 backend tests pass |
| Supabase (session pooler) | OK. 15 tables incl. personas/sessions, PostGIS and pgvector installed; 7 investigations, 12 chat sessions saved |
| DeepSeek on Modal | OK, `/models` returns 200 |
| Modal CLI | logged in as `shreevirajmatale25`; volumes `spectra-mapl-cache`, `spectra-ch4` exist. Local venv is Python 3.10, which Modal drops in 1.7 |
| NASA Earthdata token | OK (protected LP DAAC file returns 206) |
| Planetary Computer | OK: STAC, Sentinel-2 live tiles, Sentinel-5P and ERA5 collections all answer |
| GitHub | push works through the `officialayush23` gh login |
| Secrets in repo | none found (the Supabase publishable key in `app/src/lib/supabase.ts` is designed to ship) |

## 1. Why the map looks like "a small sheet"

Every scene on disk covers one box, 79.00-79.12 E, 21.05-21.17 N: about 12.5 km x 13 km of Nagpur city (632 x 673 Sentinel-2 pixels, 222 x 222 EMIT pixels). Nagpur district is about 78.2-79.6 E, 20.6-21.7 N, roughly 140 km x 120 km. The base map is OSM at 55% opacity and 90% desaturated, so outside the box there is nothing to look at, and the map opens with `fitBounds` on that box.

Fix, in two layers:

1. **District context layer (live, real data).** True-colour Sentinel-2 L2A for the whole district from Planetary Computer's tile service (verified working), plus the district boundary outline. This is real imagery for everything you scroll to, with no download.
2. **Analysis areas (AOIs).** Our computed layers (stress, algae, clouds) exist only where we have ingested cubes. A person, or the agent, adds an AOI and the engine ingests it (`ingest/sentinel2.py` already reads any bbox through COG range requests). Each AOI gets its own outline on the map.

Clicking a field, lake, sector row or hotspot flies to zoom 15 and opens what was clicked. The map starts at district zoom, not at the study box.

## 2. Locations: what the agents need and how they get it

The agent needs a geometry for every thing it tracks. Four ways to give it one, in the order a person would use them:

| Way | How | Notes |
|---|---|---|
| My location | `navigator.geolocation` in the webview | WebView2 asks Windows Location; when it is off or denied we fall back to the next options and say so |
| Search a place | Nominatim (OpenStreetMap) geocoder, 1 request/s, our own User-Agent | "Ambazari lake", "Hingna taluka", a village name |
| Draw | rectangle or polygon on the map (terra-draw with MapLibre) | for a field, a farm block, a landfill |
| Pick | click a detected lake or field | lakes come from our water mask, fields from the crop mask |

Each becomes a **watch item** saved in Supabase with a PostGIS geometry, its type (field, water body, site, area), the session that owns it, and what to monitor. The agent gets tools `set_aoi`, `add_watch_item`, `ingest_aoi` and `monitor(item, signals, dates)`, and the map draws every watch item as an outline (the "bounding boxes we will track"). Methane sites are points with a radius (EMIT plumes span 1-5 km).

## 3. The agent asks properly

When the agent needs something, it returns a form card instead of prose: choice chips for what to monitor, a location picker (the four ways above), a date range, and a confirm button. Example for a crops officer:

- Monitor: crop stress, chlorophyll, leaf water, growth stage, possible pest/disease patches (with the caveat below)
- Area: my location, search, draw, or a taluka
- Time: last 30 days, this season, custom
- Alerts: when stress rises, on every new pass

The answers are saved to the session and the job runs in the background (the Tasks tray already does this). The LLM only fills the form schema from an allowlist; it never writes numbers.

**Plant disease, honestly:** at 20 m Sentinel-2 cannot name a disease. It can flag a patch that lost chlorophyll while leaf water stayed normal, which points to nutrients, pests or disease, and send someone to look. EMIT at 60 m cannot either. We say this in the UI.

## 4. Formulas vs models: the justification, and what we change

### Why indices were used first
- An index such as NDRE or NDCI is a direct measurement of a known absorption feature (chlorophyll at 670 nm against the red-edge at 705-740 nm). It needs no training data and cannot overfit.
- A supervised model needs labels. There are no field labels for crop stress or lake chlorophyll in Nagpur that we can get this week. A model trained without them would be a guess presented as a measurement.

### Why that is not enough
- An index is unitless and relative. It says "lower than usual", not "35 ug/cm2 of chlorophyll" or "40 mg/m3 of chl-a".
- The studies in the video and in your links use models because models give physical quantities and use the whole spectrum and the whole time series, not two bands.

### What we will train or run, and the labels each one uses

| Mission | Model | Labels / training data | Output | Baseline it replaces |
|---|---|---|---|---|
| Crops | **Hybrid PROSAIL retrieval**: simulate canopy spectra with the PROSPECT-D + 4SAIL radiative-transfer model (`prosail` package) over ranges of chlorophyll, leaf water, LAI, soil and sun angle; resample to Sentinel-2 and EMIT bands; train a regressor (MLP / gradient boosting) on the simulations; apply to real pixels | none needed: physics generates them. This is how ESA's SNAP biophysical processor works for Sentinel-2 | chlorophyll ug/cm2, canopy water (Cw), LAI, per pixel, with uncertainty from an ensemble | NDRE index and the "chlorophyll well depth" |
| Crops | **Presto** (NASA Harvest, pretrained, 0.4 M parameters, CPU) on each pixel's Sentinel-2 time series (+ ERA5 weather, SRTM) | fine-tune head on ESA WorldCereal 2021 temporary-crop labels; WorldCover stays the independent grader | crop / non-crop mask learned from time series | the hand rule "max NDVI >= 0.5 and amplitude >= 0.2" |
| Crops | **Expected-trajectory model** on Presto embeddings: predict this date's chlorophyll from the field's earlier dates, season and weather | self-supervised: the field's own history | stress = observed minus expected, in units | robust z against the first 3 dates |
| Water | **MDN** (Pahlevan et al. 2020, Mixture Density Network, pretrained on the GLORIA in-situ set, supports Sentinel-2 MSI and hyperspectral) | pretrained on ~3,000 in-situ chl-a matchups worldwide | chl-a mg/m3 and TSS with uncertainty | NDCI and NDTI |
| Methane | **Learned plume vetting** (small U-Net) on NASA L2B enhancement + uncertainty + sensitivity + L2A albedo | NASA's human-reviewed EMIT L2B plume complexes, many granules worldwide, split by granule (held-out countries) | plume mask | matched-filter threshold, and MAPL alone |
| Methane | **Flux**: integrated mass enhancement (Varon et al. 2018, AMT) with ERA5 10 m wind | none | kg/h with uncertainty | none (we report no rate today) |
| Methane | **Regional screen**: Sentinel-5P TROPOMI CH4 daily over the district (the AutoMergeNet setting) | none at first; AutoMergeNet's NAS model needs its own labelled TROPOMI set | "where to look" days and areas | none |

Models we looked at and are not using as the main path, with reasons:
- **MethaneMapper** (UCSB, CVPR 2023): trained on AVIRIS-NG airborne data at about 5 m and 432 bands. EMIT is 60 m and 285 bands, so its weights do not transfer without retraining, and its training set (MHS) is airborne. We cite it as the architecture idea (spectral-absorption-aware attention) for the vetting model.
- **AutoMergeNet**: built for TROPOMI at 7 km, so it finds regional plumes, not a landfill. It fits the regional screen above, not point-source detection.
- **Presto-WorldCereal**: the fine-tuned Presto for crop type; we use its approach for the crop mask.

### Validation plan for each model
- PROSAIL retrieval: held-out simulations (R2, RMSE), plus agreement with ESA SNAP's Sentinel-2 biophysical output on the same pixels, plus the same confounder test as today.
- Presto crop mask: accuracy and F1 against WorldCover on a spatially separate block.
- MDN: no Nagpur in-situ data exists for us; we report the published accuracy, the physical plausibility (mg/m3 ranges for eutrophic urban lakes) and seasonal consistency. Labelled "pretrained, not validated locally".
- Methane vetting: plume-level F1 on held-out granules from countries not used in training, against NASA L2B, compared with matched filter alone, MAPL alone and the current consensus.

## 5. Baselines: one page that shows "against what, and by how much"

A new Evaluation layout, the same structure for every mission:

| Mission | Baseline 0 (naive) | Baseline 1 (standard practice) | SPECTRA today | SPECTRA v2 | Metric and truth |
|---|---|---|---|---|---|
| Crops, false alarms | NDRE below scene 10th percentile | NDVI threshold (what most farm apps show) | masks + multi-date, -91.6% false alarms | Presto crop mask + PROSAIL chlorophyll | false positives off WorldCover cropland |
| Crops, early warning | RGB index (VARI), what a camera sees | NDVI | NDRE z-score, lead median 0 days | expected-trajectory residual | days earlier than RGB; detection share |
| Crops, quantity | none | NDRE (unitless) | NDRE | chlorophyll ug/cm2, LAI | RMSE on held-out simulations, agreement with ESA SNAP |
| Water | NDCI over the whole photo | NDCI on a water mask | -99.99% false alarms | MDN chl-a mg/m3 | false positives off WorldCover water; published MDN accuracy |
| Methane | matched filter, 3 sigma | NASA L2B as the reference | consensus 1/2 on held-out | learned vetting + flux | plume F1 vs NASA L2B on held-out granules |

Each row links to the script that produced it. Weak results stay on the page.

## 6. Methane, using the sources you sent

- **Why super-emitters:** Cusworth et al. (Science 2022 and Carbon Mapper surveys) found a small share of sources emits a large share of point-source methane; IEA's Global Methane Tracker gives the national context.
- **What a satellite can detect:** Sherwin et al. (AMT) single-blind release tests give detection limits per instrument; EMIT is in the hundreds of kg/h. We show this as "plumes smaller than X are invisible", so a clean scene is not called "no leak".
- **Rate:** Varon et al. (AMT 2018) IME method with ERA5 wind, uncertainty from wind and mask.
- **Extra labels and cross-checks:** Carbon Mapper's public portal (EMIT and Tanager plumes), UNEP IMEO MARS alerts, CARB's California surveys as a known-source test set, Planet's Tanager as the next sensor.

## 7. Build order

Priority is "everything shown in the demo works", then models.

1. Map: district true-colour context, district outline, start at district zoom, click-to-zoom everywhere, AOI outlines.
2. Locations: geolocation, place search, draw box/polygon, pick; `watch_items` table (PostGIS) and agent tools; on-demand AOI ingest as a background task.
3. Agent form cards (what to monitor, where, when) instead of free text; saved to the session.
4. Evaluation page rebuilt around the baseline table above.
5. PROSAIL hybrid chlorophyll / water / LAI retrieval (CPU, laptop) with validation.
6. MDN chl-a for lakes.
7. Presto crop mask and expected trajectory (CPU inference; fine-tune on Modal if needed).
8. Methane: learned vetting trained on Modal with NASA L2B labels; IME flux with ERA5; TROPOMI regional screen.
9. Mobile app last.
