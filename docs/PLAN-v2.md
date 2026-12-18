# SPECTRA plan v2: methane-first, deterministic, agent-ready

Branch `feat/declutter-admin-usecases`. Written before any code change on the branch.

## 0. Decisions already made

| Topic | Decision |
|---|---|
| Disk | Everything on D: (repo, venvs, caches, data) |
| Data | Reuse what is already downloaded in `D:\nagpur hacks\datasets\SDG-01`; download more only where needed |
| Main mission | **C, methane super-emitters**. Crop (A) and water (B) stay as secondary layers on the same platform |
| LLM | Only acts on finished results (planning, wording, follow-up). It never produces a number. The pipeline is deterministic, one shot |
| Home screen | Analyst workspace (chat) stays the home screen |
| Crop method | Whichever wins a head-to-head on the same dates and the same truth (repo engine vs the earlier `build_cube.py` method) |
| ML | Allowed and wanted, as long as it is measured against baselines on held-out data |
| Platform | Browser during development; Tauri build later |

## 1. The output contract (what agents and screens read)

Every mission writes the same kind of record. Screens, briefs and the LLM agent read only these records. They never read raw arrays or recompute anything.

```json
{
  "id": "ch4-20260402T045251-0003",
  "mission": "methane",
  "status": "confirmed | candidate | rejected | insufficient_data",
  "geometry": { "type": "Polygon", "coordinates": [] },
  "date_utc": "2026-04-02T04:52:51Z",
  "score": 0.91,
  "severity": "high",
  "measurements": { "max_ppm_m": 1430, "area_px": 212, "snr": 6.2 },
  "checks": [
    { "name": "clear_sky", "passed": true, "value": 0.97, "rule": ">= 0.8" },
    { "name": "not_bright_surface", "passed": true },
    { "name": "two_detectors_agree", "passed": true }
  ],
  "reasons": ["matched filter 6.2 sigma", "model probability 0.91", "not over water or bright roof"],
  "provenance": { "granules": ["EMIT_L1B_RAD_001_..."], "config_hash": "...", "model_version": "...", "code_commit": "..." }
}
```

Rules:
- **Deterministic.** Same inputs + same config hash + same model weights give the same record, byte for byte. Fixed seeds, CPU inference for published results, versions stored in `provenance`.
- **Status carries the uncertainty.** `confirmed` only when every precondition passes. If a check fails, the record says which one failed. Nothing gets dropped silently.
- **Preconditions are explicit** (section 5), so an agent can see why something is `insufficient_data` and ask the user for a different date or area instead of guessing.

## 2. Models: what we use and why

The handbook allows "spectral physics, matched filters, SAM, lightweight ML over extracted spectra" and excludes training huge foundation models. So each mission is a **physics layer first**, then a **small learned layer** only where labels exist to train and test it.

### 2.1 Methane (main mission)

| Layer | What | Why |
|---|---|---|
| 1. Physics | Column-wise matched filter on EMIT L1B radiance, 2122–2488 nm (already in `science/methane.py`) | Same method family as NASA's own product ([emit-ghg](https://github.com/emit-sds/emit-ghg)). Gives ppm·m from a known CH4 absorption spectrum. Explainable per pixel |
| 2. Learned (ours) | Small segmentation head (U-Net / LinkNet, a few M parameters) that takes the matched-filter output plus context bands (SWIR albedo, RGB, water mask, uncertainty) and outputs a plume probability | Matched filters alone give many false patches on bright and dark surfaces. Published work shows a small network on top of the matched filter cuts these a lot (numbers below) |
| 2b. Pretrained start | Start the head from published methane-segmentation weights (training data and licence to be checked before use) ([onboard-coop fast-methane-filters-models](https://huggingface.co/onboard-coop/fast-methane-filters-models) or [STARCOP](https://github.com/spaceml-org/STARCOP)), then fine-tune it on Indian EMIT scenes with NASA plume labels | This is the "pretrained + our own layer" the examiner asked for. Our layer is the fine-tuning on Indian scenes, plus our confounder inputs and calibrated threshold |
| 3. Second opinion | MAPL-EMIT (Google + JPL, already wired on Modal) | Independent detector. Used only for agreement checks after its output scale is understood (open issue in HANDOFF section 8) |
| 4. Rules | Connected components, minimum area, bright-surface and water exclusion, "two detectors agree" for `confirmed` | Keeps the final call auditable |

**Labels we already have:** 133 NASA L2B plume complexes over India and neighbours, in 110 EMIT scene times (2023-01 → 2026-08), on disk in `emit/ch4plm_v002`. Each one also carries NASA's own wind speed and emission-rate estimate (kg/h), so super-emitter ranking can cite NASA's numbers instead of inventing a flux.

**What is missing:** the EMIT L1B radiance for those scenes (about 1.8 GB each). Plan: stream one scene at a time (download → matched filter → keep about 30 MB of features → delete the raw file). Disk use stays under 10 GB. Total transfer for all 110 scenes is about 200 GB, so we start with about 40 scenes spread over regions and add more if time allows.

**Focus area: Mumbai.** NASA L2B has 6 Mumbai plumes in 5 EMIT scenes (2025-03-23, 2026-01-20, 2026-01-24, 2026-02-22, 2026-05-24). Five of them are one repeat source at about 19.12 N, 72.95 E, peaking at 2,401–7,573 ppm·m, with NASA estimates of 1,677–4,787 kg/h. The sixth is at 19.075 N, 73.025 E. Five scenes are too few to train on alone: the model would memorise one site, and there would be no unseen Mumbai scene left to test on. So:
- train on all Indian plume scenes, with every Mumbai scene held out;
- add Mumbai EMIT passes that have no NASA plume, to count false alarms;
- optionally fine-tune on Mumbai, scored by leave-one-scene-out;
- report Mumbai as the headline test.

**Where it runs:** Modal. Raw radiance is downloaded and processed inside Modal, and only small results (about 30 MB per scene) come back to the laptop. Laptop free space must stay at 10 GB or more.

**What the literature reports (the baselines we must beat):**

| Study | Data | Baseline | Their model | Result |
|---|---|---|---|---|
| [Plume-hunter / UnorthoDOS, Růžička et al.](https://arxiv.org/html/2509.00626v4) | EMIT | mag1c matched filter | U-Net | IoU 18.5% vs 4.8% for mag1c |
| [Mag1c-SAS + LinkNet](https://arxiv.org/abs/2606.03675) | EMIT-MSeg, STARCOP | mag1c | LinkNet on Mag1c-SAS | AUPRC +30 pp over mag1c on EMIT; F1 about +4 pp on STARCOP |
| [STARCOP](https://github.com/spaceml-org/STARCOP) | AVIRIS-NG, EMIT | matched filter, ratio products | HyperSTARCOP U-Net | Beats matched-filter baselines |
| [MAPL-EMIT](https://arxiv.org/abs/2604.10094v1) | EMIT, 3.6M synthetic plumes | — | Vision transformer | Our run: 2/2 NASA plumes on the calibration scene, 0/2 on the held-out scene, scale unresolved |
| Our current physics only | 2 Gujarat scenes | — | Matched filter + 8σ | 0/2 plumes on the held-out scene, r = 0.55 vs NASA enhancement |

**How we show we are better:** the same held-out Indian scenes, scored the same way, for every method in one table: naive threshold, mag1c, our matched filter, our matched filter + learned head, MAPL-EMIT. Metrics: plume-level recall and precision, pixel IoU/F1 against NASA L2B, and false alarms per plume-free scene.

### 2.2 Crop stress (secondary)

| Layer | What | Why |
|---|---|---|
| 1. Physics | NDRE, NDMI, red-edge position; robust z against same-date cropland (current method) | Stress has no ground-truth labels in India, so a learned stress model cannot be validated. Physics plus lead time over RGB is the honest test |
| 2. Learned | Cropland / confounder mask from [Presto](https://github.com/nasaharvest/presto) (about 0.4M parameters, pretrained on pixel time series) with our own small head (logistic or random forest), trained against [WorldCereal](https://github.com/WorldCereal/presto-worldcereal) cropland labels | Wrong "is this a field" decisions cause most crop false alarms (roofs, soil, grass). Presto is built for exactly this, runs on CPU, and keeps WorldCover free as an independent truth |
| Requirement | Presto expects 12 monthly composites of S2 (plus S1, ERA5, SRTM if available) for a full year | Extra download for the AOI, a few GB |

### 2.3 Water quality (secondary)

Physics only: MNDWI + SCL water mask, shore erosion, NDCI (chl-a) and NDTI (turbidity), plus the EMIT 705 nm peak. There are no Indian in-situ labels to train on, so a model would be unverifiable. It already measures 62,613 → 4 false positives.

### 2.4 Cross-sensor check (validation layer)

EMIT L2A curves resampled to Sentinel-2 band responses, compared with S2 L2A for the same pixels on near dates (EMIT 2025-12-14 vs S2 2025-12-23 on disk). This shows that our spectra agree across two independent sensors.

## 3. "Can we get 100%?"

No, and no published method does. The honest picture:

- **Confounder rejection** can come close to 100%, because it counts false alarms removed on known roofs, soil, water and cloud. Water is already at 99.99%.
- **Methane plume IoU** against NASA tops out far below 100% in every study, because plume edges are faint and NASA's own labels are hand-reviewed and incomplete. Published EMIT IoU is about 18%.
- **Map/API consistency** must be 100%, and we can test it (section 6).

What we do to push accuracy up:
1. Train and test on different scenes (split by scene and region, never by pixel), so the numbers hold on unseen data.
2. Choose thresholds on validation scenes only, and touch the test scenes once.
3. Give "two detectors agree" the `confirmed` status. This trades some recall for much higher precision, which is what a regulator needs.
4. Report `insufficient_data` instead of a guess when preconditions fail.
5. Use the interactive correction loop (section 6) to collect hard cases for the next model version.

## 4. Users and use-case layers

Same data, different views. The role changes the default screen and wording, never the numbers.

| User | Main need | Layers they see |
|---|---|---|
| Farmer | "Is my field OK?" | My field (drawn or located), status, simple advice, trend |
| District collector / magistrate | "Where are the problems in my district?" | Ranked hotspots (methane, crop, water), counts, district brief |
| Agriculture officer | Fields to visit | Crop hotspots by village, severity, lead time |
| Mining officer | Coal-mine methane | Plumes near mines, persistence over dates, NASA emission estimate |
| Pollution control board / environment | Super-emitters, lakes | Plume cards with evidence, lake bloom risk |
| Admin | Is the system right? | Everything technical (section 7) |

Each mission has four levels: **pixel** (curve, index, checks) → **hotspot** (grouped plume, field or lake, ranked) → **area** (village, district or lake summary with trend) → **action brief** (per role, exportable).

## 5. Preconditions (agents check these before acting)

| Mission | Check | Rule (starting values, tuned on validation scenes) |
|---|---|---|
| Methane | Clear sky in the scene window | ≥ 80% clear |
| Methane | Surface not too bright or too dark in SWIR | Albedo within scene 2nd–98th percentile |
| Methane | Not over water | Water mask false |
| Methane | Signal strength | Matched filter / uncertainty ≥ 2 (NASA sensitivity ≥ 0.5 where available) |
| Methane | Confirmation | Physics + learned head agree, minimum 6 px |
| Crop | Clear dates | ≥ 3 clear dates in the last 45 days |
| Crop | Is cropland | Model confidence ≥ 0.7 |
| Crop | Field size | ≥ 4 px (20 m) |
| Water | Stable water body | Water on ≥ 70% of dates, shore pixel eroded |

When a check fails, the agent asks the user for the next step (another date, a bigger area, wait for the next pass). It does not lower the threshold.

## 6. Location, areas and corrections

- **Find a place:** "Use my location" (browser geolocation, asks permission), search by village or district name, or pan the map.
- **Draw an area:** rectangle or polygon tool on the map. The area is saved as a watch area with a name and owner.
- **Run on an area:** the pipeline queries Planetary Computer (S2) and earthaccess (EMIT, L2B) for that bbox, runs once, and stores the records.
- **Track:** each new satellite pass over a watch area adds a new date. The area page shows the trend.
- **Click a pixel:** full curve + checks + record, under 500 ms. This is a read of precomputed arrays, so model inference never sits on the click path.
- **Fix wrong classes on the map:**
  - Class layers rendered with nearest-neighbour resampling and transparent nodata. Bilinear resampling on class maps is what creates fake in-between classes at zoom, and nodata drawn as class 0 is the "zero class" issue.
  - The tile colour and the API class come from the same array. Test: 1,000 random pixels, tile class must equal API class 100%.
  - "Mark as wrong" on a click stores the pixel, its spectrum, the user's label, who and when. It does not change published results. The corrections feed the next model version, which is promoted only if it scores better on held-out scenes.

## 7. UI declutter

Today there are 9 sidebar pages. Proposed:

| Section | Contains |
|---|---|
| Home | Analyst workspace (chat), unchanged as the start screen |
| Map | Spectral Microscope with a mission switch (Methane default, Crop, Water), search, locate me, draw area, click for curve |
| Alerts | Ranked records for my areas, filtered by role |
| Briefs | Per-role action briefs, export |
| **Admin** (one section, tabs) | Data and ingest · Pipeline runs · Models and versions · Evaluation · Corrections queue · Agent traces · Spectrum and bands · Methodology |

A role switch (Farmer / Officer / Admin) at the top sets defaults. The current pages move into Admin tabs; their code is reused, not rewritten.

## 8. Build order

| Phase | Work | Done when |
|---|---|---|
| P0 | Backend venv, app packages, port existing S2 / EMIT / WorldCover / plume data into `backend\data`, tests pass, app runs in the browser | Pixel click works on ported data |
| P1 | UI declutter + Admin section + role switch; map class rendering fix; search, locate me, draw area | Consistency test 100%, 9 pages → 4 + Admin |
| P2 | Methane data factory: stream about 40 L1B scenes, matched filter, save features, delete raw; split by scene and region | Feature store with scene-level train / val / test split |
| P3 | Methane models: baselines, pretrained head fine-tuned, MAPL comparison, one results table | Held-out numbers in `EVAL_REPORT.md` |
| P4 | Crop head-to-head; Presto cropland head if the yearly S2 download is done | Winner chosen by the same truth |
| P5 | Record contract, preconditions, per-role briefs, agent reads records only | Agent can explain any record and ask when a check fails |
| P6 | Regenerate `EVAL_REPORT.md`, 1,000-click latency, golden-pixel tests, requirements lock | Report rebuilt from scratch with one command |

## 9. Risks

- **Download size** (about 200 GB for all methane scenes). Mitigation: stream, start with 40 scenes.
- **Licences** of pretrained weights. Mitigation: check before use; fall back to training the head from scratch on the RTX 4050 (6 GB), which is enough for a small U-Net on 60 m tiles.
- **Label gaps:** NASA L2B misses some real plumes, so some "false alarms" may be real. Mitigation: report them separately as "outside NASA plumes", never hide them.
- **Border scenes:** some plumes near 28°N 70°E may be outside India. They are fine for training; user-facing views stay India-only.
