# SPECTRA evaluation report

Generated 2026-12-18T13:21Z on Windows AMD64. All numbers below are computed by `python -m scripts.write_eval_report` from the ingested scenes listed at the end. Nothing is hand-entered.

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

| | NDRE (B8A/B05, red-edge) | VARI (B04/B03/B02, RGB only) |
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

| clicks | p50 ms | p95 ms | max ms | server p50 ms | peak RSS MB (beforeΓåÆafter) |
|---|---|---|---|---|---|
| 1000 | 2.3 | 3.7 | 7.0 | 0.5 | 192.8ΓåÆ196.9 |
| 500 | 4.0 | 5.4 | 19.1 | 0.8 | 197.1ΓåÆ201.8 |


## 5. Methane plumes vs NASA EMIT L2B (Mission C)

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


## Data provenance

- `EMIT_L2A_RFL_002_20251218T072339`
- `S2A_MSIL2A_20261016T051231_R019_T44QKJ_20261016T100912`
- `S2A_MSIL2A_20261125T051231_R019_T44QKJ_20261125T101209`
- `S2A_MSIL2A_20261215T051221_R019_T44QKJ_20261215T101200`
- `S2B_MSIL2A_20261009T050719_R019_T44QKJ_20261009T090129`
- `S2B_MSIL2A_20261019T050819_R019_T44QKJ_20261019T085221`
- `S2B_MSIL2A_20261108T051019_R019_T44QKJ_20261108T085224`
- `S2B_MSIL2A_20261128T051149_R019_T44QKJ_20261128T085114`
- `S2B_MSIL2A_20261208T051219_R019_T44QKJ_20261208T071145`
- `S2C_MSIL2A_20261004T050651_R019_T44QKJ_20261004T102617`
- `S2C_MSIL2A_20261024T050851_R019_T44QKJ_20261024T095908`
- `S2C_MSIL2A_20261113T051041_R019_T44QKJ_20261113T100104`
- `S2C_MSIL2A_20261203T051201_R019_T44QKJ_20261203T081407`
- `S2C_MSIL2A_20261213T051221_R019_T44QKJ_20261213T080954`

Sources: Sentinel-2 L2A via Microsoft Planetary Computer STAC; ESA WorldCover 2021 v200; NASA EMIT via LP DAAC/earthaccess.
