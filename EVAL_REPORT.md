# SPECTRA evaluation report

Generated 2026-12-18T21:10Z on Windows AMD64. All numbers below are computed by `python -m scripts.write_eval_report` from the ingested scenes listed at the end. Nothing is hand-entered.

## 1. Confounder rejection: water (Mission B)

Scene `S2A_MSIL2A_20261215T051221_R019_T44QKJ_20261215T101200`. Truth for "is this water" = ESA WorldCover 2021 class 80, which neither rule uses as an input.

- **Naive:** NDCI > 0.2 (raw index, no masking), flags 64,248 px, of which **62,613 are not water**.
- **SPECTRA:** eroded MNDWI>0 ∧ SCL water ∧ not cloud/shadow ∧ NDCI>0.2, flags 1,352 px, of which **4 are not water**.
- **False-positive reduction: 99.99%**

| truth class (ESA WorldCover / SCL) | naive false positives | SPECTRA false positives |
|---|---|---|
| bare | 65 | 0 |
| built_up | 5,732 | 0 |
| cropland | 7,086 | 1 |
| grass | 7,141 | 3 |
| shrub | 4,216 | 0 |
| tree | 38,373 | 0 |

The naive index false-alarms mostly on trees and grass, where the red-edge rise lifts NDCI just as chlorophyll in water does. Suppression comes from the water mask (MNDWI plus SCL water), one-pixel shoreline erosion, and the cloud/shadow mask.

## 2. Confounder rejection: agriculture (Mission A)

Scene `S2A_MSIL2A_20261215T051221_R019_T44QKJ_20261215T101200`. Truth for "is this cropland" = ESA WorldCover class 40. **No SPECTRA step reads WorldCover**; it is used only to count false positives.

- **Naive:** NDRE < 0.058 (scene p10, no masking), flags 42,532 px, **40,374 off cropland**.
- **SPECTRA:** clear ∧ canopy ∧ temporally active ∧ NDRE robust-z < −2 vs 12 other dates, flags 4,120 px, **3,395 off cropland**.
- **False-positive reduction: 91.59%**

Ablation, each suppression step added in turn:

| step | flagged px | off-cropland (false positives) | on cropland | share on cropland |
|---|---|---|---|---|
| naive: NDRE below scene p10, no masking | 42,532 | **40,374** | 2,158 | 5.1% |
| anomaly only: NDRE robust-z < −2 vs 12 other dates, no masking | 23,202 | **21,323** | 1,879 | 8.1% |
| + SCL quality mask (cloud, cirrus, shadow, water) | 23,013 | **21,134** | 1,879 | 8.2% |
| + canopy present (NDVI > 0.3) | 7,983 | **6,939** | 1,044 | 13.1% |
| + multi-temporal differencing over 13 dates (max NDVI ≥ 0.5, amplitude ≥ 0.2) = SPECTRA | 4,120 | **3,395** | 725 | 17.6% |

| truth class (ESA WorldCover / SCL) | naive false positives | SPECTRA false positives |
|---|---|---|
| bare | 1,270 | 6 |
| built_up | 29,751 | 914 |
| grass | 2,809 | 449 |
| shrub | 78 | 157 |
| tree | 708 | 1,869 |
| water | 5,758 | 0 |

Multi-temporal differencing is what removes roofs, quarries and bare soil: they look the same on every date, while a crop field greens up and is harvested. Remaining "false positives" are mostly grassland and trees with crop-like seasonal change, which WorldCover labels as non-crop.

## 3. Red-edge vs RGB-only sensitivity (Mission A lead time)

13 clear Sentinel-2 dates (2026-10-04 → 2026-12-15), 71,013 WorldCover cropland pixels. Each index is converted to a robust z-score against the first 3 dates, and a pixel is flagged when z < -2.0.

| | NDRE (790/720 nm red-edge: B07/B05 on Sentinel-2) | VARI (B04/B03/B02, RGB only) |
|---|---|---|
| cropland pixels ever flagged | **95.3%** | 92.1% |
| flagged by this index only | 5.4% | n/a |

For the 63,821 pixels both indices flag: red-edge first in **25.6%**, same date in 35.1%, RGB first in 39.3%. Lead is median **0 days**, mean **-3.4 days**.

Honest reading: in this Oct–Dec window, which is mostly harvest and senescence, red-edge is more *sensitive* (it catches more canopy change), but it is not consistently *earlier*. The revisit interval (5–10 days) also limits lead-time resolution.

## 3b. Same tests on a cloudy date (live-stage conditions)

Scene `S2A_MSIL2A_20261016T051231_R019_T44QKJ_20261016T100912`: 13.4% of the area is cloud or cirrus (SCL), with shadows, roofs and farmland in the same swath.

| mission | naive false positives | of which on cloud (SCL) | SPECTRA false positives | reduction |
|---|---|---|---|---|
| water | 132,685 | 3,759 | 1 | **100.00%** |
| agriculture | 36,695 | 20,810 | 2,721 | **92.58%** |

SPECTRA flags zero cloud or shadow pixels on this date: the SCL quality mask removes them before any index is scored.

## 4. Interactive pixel-query latency

| clicks | p50 ms | p95 ms | max ms | server p50 ms | peak RSS MB (before→after) |
|---|---|---|---|---|---|
| 1000 | 2.3 | 3.7 | 7.0 | 0.5 | 192.8→196.9 |
| 500 | 4.0 | 5.4 | 19.1 | 0.8 | 197.1→201.8 |


## 5. Methane plumes vs NASA EMIT L2B (Mission C)

### 5a. Detectors tested on regions none of them trained on

Test: Delhi NCR (27 EMIT scenes, 9 NASA plumes) and Nagpur (4 scenes, no NASA plumes); no India scene used in training. Every detector's threshold and minimum size were chosen on Mumbai scenes, then frozen. Truth is NASA's human-reviewed EMIT L2B plume complexes (`EMITL2BCH4PLM`). A plume counts as found when a detection overlaps its outline; a false alarm is a detection that overlaps no NASA plume. Plume-level F1 = 2 × found / (2 × found + missed + false alarms).

| role | detector | setting | Delhi NCR plumes found | Delhi false alarms | Delhi plume F1 | Delhi clean pixels wrongly flagged | Nagpur false alarms (no NASA plumes) |
|---|---|---|---|---|---|---|---|
| baseline | NASA enhancement / uncertainty threshold | k=3.5, min 16 px, chosen on Mumbai | **1 / 9** | 8 | 0.111 | 0.002% | 6 |
| baseline | Matched filter SNR (earlier SPECTRA study) | k=8.0, min 40 px, chosen on Mumbai | **2 / 9** | 29 | 0.100 | 0.029% | 0 |
| baseline | Mag1c-SAS + LinkNet (Herec, Ruzicka et al. 2026), pretrained, not retrained | authors' default 0.5, min 9 px | **1 / 9** | 7 | 0.118 | 0.003% | 13 |
| our model | U-Net trained on NASA plume masks | threshold 0.7, min 40 px, chosen on Mumbai | **4 / 9** | 17 | 0.267 | 0.070% | 2 |
| our model | SegFormer vision transformer trained on NASA plume masks | threshold 0.9, min 40 px, chosen on Mumbai | **5 / 9** | 7 | 0.476 | 0.161% | 0 |

At equal plumes found (5 of 9, threshold swept on Delhi only for this comparison): SegFormer vision transformer trained on NASA plume masks needs **6** false alarms, the matched filter 108, the NASA enhancement threshold 380.

Training: 27,816 chips from EMIT scenes outside India (NASA L2B enhancement, uncertainty and sensitivity as inputs, NASA plume masks as labels), 15 minutes on one NVIDIA H100 80GB HBM3 per model (Modal).

Honest reading: the best model finds 5 of the 9 Delhi plumes and misses 4. With 9 plumes, one plume more or less moves the rate by 11 points. Nagpur has no NASA-confirmed plume in any EMIT pass, so Nagpur only measures false alarms.

### 5b. Earlier study: physics matched filter and MAPL-EMIT on two Gujarat granules

Evaluation granule `EMIT_L1B_RAD_001_20260402T045251_2609203_002.nc` (north Gujarat, India). Calibration granule `EMIT_L1B_RAD_001_20260526T075740_2614605_007.nc`: the CH4 target AND the detection setting were fixed there, then applied unchanged here.

- Setting chosen on the calibration granule: Gaussian smoothing 0.0 px, threshold 8.0σ (calibration plume F1 0.308, window F1 0.045)
- NASA reviewed plume complexes detected: **0 / 2** (untuned 3σ, no smoothing: 0 / 2)
- Plume-level F1 over the whole granule (hits vs false patches): **0.000** (untuned: 0.000)
- Mean F1 inside NASA plume windows: **0.000** (untuned: 0.000)
- SPECTRA patches outside NASA plumes in the whole granule: **4** (untuned: 125)
- Pixel agreement with NASA L2B enhancement (200,000 px): Pearson r **0.553**, MAE 463 ppm·m, median bias +5 ppm·m

| NASA plume | NASA px | detected | window IoU | precision | recall | F1 |
|---|---|---|---|---|---|---|
| `002_20260402T045251_005394.tif` | 2435 | no | 0.000 | n/a | 0.000 | n/a |
| `002_20260402T045251_005395.tif` | 2409 | no | 0.000 | n/a | 0.000 | n/a |

### Second detector: MAPL-EMIT (pretrained, not retrained or tuned by us)

MAPL's enhancement output is the model's predicted plume concentration: about 0 away from plumes, so it is a different quantity from NASA's matched-filter enhancement (noisy, about ±900 ppm·m). A whole-swath correlation is therefore only exploratory, and no MAE or bias is reported for MAPL. The comparison that counts is plume-level: NASA plume complexes hit and MAPL plumes outside them. Spectral vetting in MAPL adds metadata but removes nothing, so zero plumes means no candidate cluster formed.

**Held-out evaluation granule** · MAPL-EMIT (Google Research + NASA JPL), TF SavedModel v4, pretrained, run on a Modal T4 GPU (gpu='T4' in services/mapl/modal_app.py), 161 s inference. Grid check: MAPL arrays, L1B GLT grid and NASA L2B share shape and affine (max difference 0.0e+00).

| stage | count |
|---|---|
| MAPL candidates (tile slots with plume probability > 0.4 over ≥ 100 px) | 95 |
| MAPL plumes after clustering (≥ 6 agreeing candidates) | 0 |
| of those, overlapping a NASA plume complex | 0 |
| NASA plume complexes hit | 0 / 2 |

Raw MAPL output (unitless; not converted to ppm·m because its scale is unverified): median inside NASA plumes 1.42, 99th percentile elsewhere 0.312. Exploratory Pearson r with NASA enhancement: whole swath 0.044, inside NASA plume windows 0.228.

**Calibration granule (reported separately; SPECTRA's settings were chosen here)** · MAPL-EMIT (Google Research + NASA JPL), TF SavedModel v4, pretrained, run on a Modal T4 GPU (gpu='T4' in services/mapl/modal_app.py), 172 s inference. Grid check: MAPL arrays, L1B GLT grid and NASA L2B share shape and affine (max difference 0.0e+00).

| stage | count |
|---|---|
| MAPL candidates (tile slots with plume probability > 0.4 over ≥ 100 px) | 380 |
| MAPL plumes after clustering (≥ 6 agreeing candidates) | 4 |
| of those, overlapping a NASA plume complex | 3 |
| NASA plume complexes hit | 2 / 2 |

Raw MAPL output (unitless; not converted to ppm·m because its scale is unverified): median inside NASA plumes 2.1, 99th percentile elsewhere 0.629. Exploratory Pearson r with NASA enhancement: whole swath 0.145, inside NASA plume windows 0.583.

Open question: MAPL's own vetting code treats this output as ppm·m (background threshold 30), yet inside NASA plumes it reads about 1–4 on these granules where NASA reads about 350–500 ppm·m. Until that is explained (input scaling, model version, or a different convention), MAPL results here are unverified and are not used to support or contradict SPECTRA.


### Consensus detector: MAPL proposes, SPECTRA's physics decides

MAPL-EMIT proposes candidate shapes; SPECTRA's matched filter confirms one only if its mean enhancement inside the shape beats the surrounding ring by more than the same shape does at 200 random places in the same scene (permutation p value). The p threshold is chosen on the calibration scene, then frozen. Only MAPL's candidate shapes are used, not its output values, so the open question about MAPL's scale does not affect this test.

| run (random seed) | p threshold chosen on calibration | calibration plumes hit | calibration false patches | held-out plumes hit | held-out false patches | held-out plume F1 |
|---|---|---|---|---|---|---|
| 1 | 0.025 | 2 / 2 | 15 | **1 / 2** | 2 | 0.400 |
| 2 | 0.025 | 2 / 2 | 13 | **1 / 2** | 3 | 0.333 |

On the same held-out scene, each detector alone: SPECTRA's matched filter 0 / 2 with 4 false patches; MAPL 0 / 2 with 0 false patches.

Candidates proposed by MAPL: 380 on the calibration scene, 95 on the held-out scene. Two scenes are too few to claim a rate; this is a first, honest result.


## 6. Trained retrieval models (crops and lakes)

### Crops: PROSAIL hybrid retrieval

A neural-network ensemble trained on canopy spectra simulated by PROSPECT-D + 4SAIL. Scored on held-out simulations (not field data).

| variable | our model, Sentinel-2 R2 | our model, EMIT R2 | baseline: NDRE straight-line fit R2 |
|---|---|---|---|
| leaf chlorophyll (ug/cm2) | **0.85** | 0.95 | 0.50 |
| canopy chlorophyll | **0.84** | 0.95 | 0.66 |
| leaf water | **0.83** | 0.95 | 0.00 |

On real Nagpur fields, share of flagged pixels that are cropland (all dates): index pipeline **40.6%**, model 39.5%. The model does not cut false alarms, so crop alerts stay on the index; the model adds chlorophyll and leaf water in units.

### Lakes: chlorophyll-a from MDN (Pahlevan et al. 2020), pretrained, not validated locally

| lake | median chl-a over dates (mg/m3) | range | agreement with baseline NDCI across dates (Spearman) |
|---|---|---|---|
| Ambazari Lake | 88 | 69-132 | 0.24 |
| Futala Lake | 44 | 32-75 | 0.50 |
| Gandhisagar Lake | 50 | 40-91 | 0.48 |
| Sonegaon Lake | 85 | 50-96 | 0.82 |

No Nagpur lake samples exist to check these values; the algae class stays on NDCI.


## Data provenance

- `EMIT_L2A_RFL_002_20251218T072339`
- `S2A_MSIL2A_20261016T051231_R019_T44QKJ_20261016T100912`
- `S2A_MSIL2A_20261125T051231_R019_T44QKJ_20261125T101209`
- `S2A_MSIL2A_20261125T051231_R019_T44QKJ_20261125T101209`
- `S2A_MSIL2A_20261125T051231_R019_T44QLJ_20261125T101209`
- `S2A_MSIL2A_20261215T051221_R019_T44QKJ_20261215T101200`
- `S2A_MSIL2A_20261215T051221_R019_T44QLJ_20261215T101200`
- `S2B_MSIL2A_20261009T050719_R019_T44QKJ_20261009T090129`
- `S2B_MSIL2A_20261009T050719_R019_T44QKJ_20261009T090129`
- `S2B_MSIL2A_20261009T050719_R019_T44QLJ_20261009T090129`
- `S2B_MSIL2A_20261019T050819_R019_T44QKJ_20261019T085221`
- `S2B_MSIL2A_20261108T051019_R019_T44QKJ_20261108T085224`
- `S2B_MSIL2A_20261108T051019_R019_T44QKJ_20261108T085224`
- `S2B_MSIL2A_20261108T051019_R019_T44QLJ_20261108T085224`
- `S2B_MSIL2A_20261111T052039_R062_T44QKJ_20261111T090246`
- `S2B_MSIL2A_20261128T051149_R019_T44QKJ_20261128T085114`
- `S2B_MSIL2A_20261128T051149_R019_T44QLJ_20261128T085114`
- `S2B_MSIL2A_20261208T051219_R019_T44QKJ_20261208T071145`
- `S2C_MSIL2A_20261004T050651_R019_T44QKJ_20261004T102617`
- `S2C_MSIL2A_20261024T050851_R019_T44QKJ_20261024T095908`
- `S2C_MSIL2A_20261113T051041_R019_T44QKJ_20261113T100104`
- `S2C_MSIL2A_20261113T051041_R019_T44QKJ_20261113T100104`
- `S2C_MSIL2A_20261113T051041_R019_T44QLJ_20261113T100104`
- `S2C_MSIL2A_20261203T051201_R019_T44QKJ_20261203T081407`
- `S2C_MSIL2A_20261213T051221_R019_T44QKJ_20261213T080954`
- `S2C_MSIL2A_20261216T052231_R062_T44QKJ_20261216T081941`

Sources: Sentinel-2 L2A via Microsoft Planetary Computer STAC; ESA WorldCover 2021 v200; NASA EMIT via LP DAAC/earthaccess.
