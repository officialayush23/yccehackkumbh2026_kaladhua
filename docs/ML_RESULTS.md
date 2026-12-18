# Trained and pretrained models for crops and lakes: results

All numbers below come from `backend/data/ml_eval.json`, written by the scripts named in each section. Rerun them with `backend\.venv-ml` (Python 3.11, packages in `backend/requirements-ml.txt`).

## 1. Crops: hybrid PROSAIL retrieval

**What it is.** We simulate 48,000 leaf-and-canopy spectra with the PROSPECT-D + 4SAIL radiative-transfer model (`prosail` 2.0.5), sampling chlorophyll, leaf water, dry matter, leaf area, leaf angle, soil and sun angle by Latin hypercube. Each spectrum gets 3% multiplicative and 0.003 additive noise, and is resampled to Sentinel-2 (ESA's official spectral response functions) and to EMIT (Gaussian bands from the scene's own wavelengths and widths). An ensemble of 5 small neural networks learns to go from reflectance back to the leaf and canopy values. This is the approach of ESA's Sentinel-2 biophysical processor. No field labels are needed: the physics model generates them.

**Outputs, per pixel:** leaf chlorophyll Cab (µg/cm²), canopy chlorophyll CCC (g/m²), leaf water Cw (cm) and leaf area LAI (m²/m²), each with an ensemble spread. Written as `cab.npy`, `ccc.npy`, `cw.npy`, `lai.npy` in each of the 13 Nagpur Sentinel-2 date folders and the EMIT scene.

Scripts: `scripts/ml_prosail_train.py` (about 5 minutes on the laptop CPU), `scripts/ml_prosail_apply.py` (about 2 s per date).

### 1a. Accuracy on 8,000 held-out simulations, against the index it replaces

| quantity | Sentinel-2 model R² (RMSE) | NDRE straight-line fit R² (RMSE) | EMIT model R² (RMSE) |
|---|---|---|---|
| Leaf chlorophyll Cab | **0.85** (8.3 µg/cm²) | 0.50 (15.4 µg/cm²) | **0.95** (4.8 µg/cm²) |
| Canopy chlorophyll CCC | **0.84** (0.50 g/m²) | 0.66 (0.71 g/m²) | **0.95** (0.27 g/m²) |
| Leaf water Cw | **0.83** | 0.00 (NDRE carries no water information) | see json |

Reading: on simulated data the model recovers chlorophyll much better than the red-edge index, and the 285-band EMIT version is better than 12-band Sentinel-2, as expected. These are simulations, not field measurements.

### 1b. On the real Nagpur data

- **Agreement with the index** (vegetated pixels, NDVI > 0.3): Spearman between canopy chlorophyll and NDRE is 0.88 on Sentinel-2 (15 Dec) and 0.81 on EMIT (18 Dec 2025). The model follows the index while adding units.
- **Values:** EMIT leaf chlorophyll median 22 µg/cm² (5th–95th percentile 11–43), inside normal crop ranges.
- **Out-of-range warning:** on 15 Dec, 46% of Sentinel-2 pixels have canopy chlorophyll at the low edge of the training range (harvested or sparse fields). Those values are clipped and should be read as "very low", not as a precise number.
- **The ensemble spread does not predict the error well** (Spearman 0.06–0.41 between spread and absolute error on simulations). Treat it as a rough indicator, not a calibrated uncertainty.

### 1c. Does it cut false alarms? No

Same test as the main evaluation: flagged pixels graded against ESA WorldCover cropland, which no step reads. Totals over all 13 dates:

| rule | flagged | share on cropland (precision) |
|---|---|---|
| naive: NDRE below scene p10, no masking | 552,878 | 5.0% |
| index + masks + multi-date differencing (current SPECTRA) | 168,643 | **40.6%** |
| model canopy chlorophyll p10 + masks + multi-date differencing | 52,056 | 39.5% |
| model leaf chlorophyll < 25 µg/cm² + masks + multi-date | 281,418 | 34.2% |

Reading: the model does not separate crop stress from look-alikes better than the current index pipeline. SPECTRA keeps the index pipeline for alerts and shows the model's chlorophyll and leaf water in physical units next to it.

## 2. Lakes: MDN chlorophyll-a (pretrained, not validated locally)

**What it is.** The Mixture Density Network of Pahlevan et al. 2020 (Remote Sensing of Environment 240, 111604), MDN package 2.0.1, trained by its authors on 2,943 in-situ chlorophyll-a samples worldwide (0.2–1,209 mg/m³). We feed it Sentinel-2 bands B01–B07 as remote-sensing reflectance (L2A reflectance / π) on the existing water mask. Output `chla_mdn.npy` in mg/m³ (and suspended solids in g/m³) for every date. Script: `scripts/ml_mdn_apply.py` (about 5–13 s per date).

**Results** (13 dates, Oct–Dec):

| lake | median chl-a over dates (mg/m³) | range (mg/m³) | agreement with NDCI across dates (Spearman) |
|---|---|---|---|
| Ambazari | 88 | 69–132 | 0.24 |
| Futala | 44 | 32–75 | 0.50 |
| Gandhisagar | 50 | 40–91 | see json |
| Sonegaon | 85 | 50–96 | 0.82 |

- Pixel by pixel on one date (15 Dec), MDN and NDCI agree strongly (Spearman 0.85).
- Over time, agreement varies by lake (0.24–0.82), so the two do not always move together from one date to the next.
- Values in the tens of mg/m³ are plausible for eutrophic urban lakes, but **there are no Nagpur lake samples to check them against**.

**Limitations:** no sun-glint, sky-glint or adjacency correction (Sen2Cor reflectance over small urban lakes); B01 is a 60 m band resampled to 20 m; the numbers are model output, not measurements. The app labels them "pretrained, not validated locally".

## 3. What this changes in the product

- Crops: alerts stay on the index pipeline (it has the better precision). Fields get chlorophyll, leaf water and leaf area in units from the model.
- Lakes: the algae class stays on NDCI; MDN adds an estimated chl-a in mg/m³ with the "not validated locally" label.

## 4. Methane: plume models trained on NASA's reviewed EMIT plume masks

**Training data.** All 3,631 EMIT plume complexes NASA scientists have reviewed (CMR `EMITL2BCH4PLM` v002), matched to their source enhancement scenes (`EMITL2BCH4ENH`), plus 700 plume-free scenes as negatives. The 133 complexes inside India were removed, so no Indian scene is used in training or validation. 2,699 scenes gave 27,816 training chips of 256 × 256 pixels: the plume chips, the 3 highest-signal plume-free chips per scene (hard negatives) and 2 random ones. Inputs: NASA's enhancement, enhancement/uncertainty, sensitivity and a valid mask. Validation: 10% of scenes split by orbit.

**Models.** A U-Net (ResNet-34 encoder) and a SegFormer vision transformer (MiT-B2), both starting from ImageNet weights, trained 15 minutes each on one H100 at the same time (`services/ch4seg/modal_app.py`).

**Test protocol** (same as the earlier SPECTRA study): the detection threshold and minimum plume size of every detector were chosen on 31 Mumbai scenes, then frozen and applied once to 27 Delhi NCR scenes (9 NASA plumes) and 4 Nagpur scenes (no NASA plumes). A plume is found when a detection overlaps NASA's outline.

| detector | Delhi NCR: plumes found | Delhi NCR: false alarms | Nagpur: false alarms |
|---|---|---|---|
| NASA enhancement / uncertainty threshold | 1 / 9 | 8 | 6 |
| Matched filter SNR (earlier SPECTRA study) | 2 / 9 | 29 | 0 |
| Mag1c-SAS + LinkNet, pretrained, authors' default (Herec, Ruzicka et al. 2026) | 1 / 9 | 7 | 13 |
| U-Net from the earlier study (trained on our matched filter) | 2 / 9 | 74 | 3 |
| **U-Net trained on NASA plume masks** | **4 / 9** | 17 | 2 |
| **SegFormer trained on NASA plume masks** | **5 / 9** | **7** | **0** |

**Equal-plumes comparison on Delhi NCR** (false alarms each detector needs to find a given number of plumes): to find 5 plumes, SegFormer needs 6 false alarms, the U-Net 25, the matched filter 108 and the NASA threshold 380.

**Honest limits.**
- 9 test plumes is a small set: one plume more or less moves the rate by 11 points.
- Clean pixels wrongly flagged on Delhi NCR: 0.16% for SegFormer against 0.03% for the matched filter. SegFormer raises fewer separate false alarms but draws them larger.
- One training run per model (seed 0); no repeat seeds yet.
- The models learn from NASA's enhancement product, so they can only run where NASA has published it, and they inherit its retrieval errors.
