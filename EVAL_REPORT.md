# SPECTRA evaluation report

Generated 2026-12-18T08:50Z on Linux x86_64. All numbers below are computed by `python -m scripts.write_eval_report` from the ingested scenes listed at the end. Nothing is hand-entered.

## 1. Confounder rejection: water (Mission B)

Scene `S2A_MSIL2A_20261215T051221_R019_T44QKJ_20261215T101200`. Truth for "is this water" = ESA WorldCover 2021 class 80, which neither rule uses as an input.

- **Naive:** NDCI > 0.2 (raw index, no masking), flags 64,248 px, of which **62,612 are not water**.
- **SPECTRA:** eroded MNDWI>0 ∧ SCL water ∧ not cloud/shadow ∧ NDCI>0.2, flags 1,352 px, of which **4 are not water**.
- **False-positive reduction: 99.99%**

| truth class (ESA WorldCover / SCL) | naive false positives | SPECTRA false positives |
|---|---|---|
| bare | 80 | 0 |
| built_up | 5,531 | 0 |
| cropland | 7,090 | 1 |
| grass | 7,121 | 3 |
| shrub | 4,256 | 0 |
| tree | 38,534 | 0 |

The naive index false-alarms mostly on trees and grass, where the red-edge rise lifts NDCI just as chlorophyll in water does. Suppression comes from the water mask (MNDWI plus SCL water), one-pixel shoreline erosion, and the cloud/shadow mask.

## 2. Confounder rejection: agriculture (Mission A)

Scene `S2A_MSIL2A_20261215T051221_R019_T44QKJ_20261215T101200`. Truth for "is this cropland" = ESA WorldCover class 40.

- **Naive:** NDRE < 0.058 (scene p10, no masking), flags 42,532 px, **40,388 off cropland**.
- **SPECTRA:** cropland ∧ NDVI>0.3 ∧ clear ∧ NDRE robust-z < −2 vs 11 other dates, flags 1,244 px, **0 off cropland**.
- **False-positive reduction: 100.00%**

| truth class (ESA WorldCover / SCL) | naive false positives | SPECTRA false positives |
|---|---|---|
| bare | 1,334 | 0 |
| built_up | 29,686 | 0 |
| grass | 2,836 | 0 |
| shrub | 74 | 0 |
| tree | 715 | 0 |
| water | 5,743 | 0 |

Disclosure: SPECTRA gates on WorldCover cropland, so its off-cropland count is zero by construction. The table shows what an ungated index gets wrong: built-up roofs and water have low NDRE too.

## 3. Red-edge vs RGB-only sensitivity (Mission A lead time)

12 clear Sentinel-2 dates (2026-10-04 → 2026-12-15), 71,036 WorldCover cropland pixels. Each index is converted to a robust z-score against the first 3 dates, and a pixel is flagged when z < -2.0.

| | NDRE (B8A/B05, red-edge) | VARI (B04/B03/B02, RGB only) |
|---|---|---|
| cropland pixels ever flagged | **95.7%** | 89.1% |
| flagged by this index only | 8.3% | n/a |

For the 62,089 pixels both indices flag: red-edge first in **22.3%**, same date in 63.3%, RGB first in 14.4%. Lead is median **0 days**, mean **+1.6 days**.

Honest reading: in this Oct–Dec window, which is mostly harvest and senescence, red-edge is more *sensitive* (it catches more canopy change), but it is not consistently *earlier*. The revisit interval (5–10 days) also limits lead-time resolution.

## 4. Interactive pixel-query latency

_Run `python -m scripts.bench_latency --scene <id> -n 1000 > latency.md` against the running app and pass `--latency latency.md`._


## 5. Methane plumes vs NASA EMIT L2B (Mission C)

_Pending: needs an EMIT L1B granule with an L2B plume complex, plus a separate calibration granule for the CH4 target (see `scripts/make_ch4_target.py`)._


## Data provenance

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
