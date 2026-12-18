# Methane results

Every number here is copied from these files:
- `docs/ch4/MODEL_REPORT.md`: single-seed U-Net runs.
- `docs/ch4/cv_ens.json`: 3-seed U-Net ensemble, Mumbai cross-validation.
- `docs/ch4/external_test.json`: frozen operating point on Mumbai, Delhi NCR and Nagpur.

The "best point" values come from the threshold curves stored in those files. Nothing was re-run for this document.

**Truth.** NASA EMIT L2B CH4PLM v002 plume complexes, i.e. every pixel inside NASA's outline.

**Scoring.** A NASA plume counts as hit when any detected patch (>= 6 connected 60 m pixels) overlaps it. A false patch is a detected patch that touches no NASA plume. NASA's catalogue is incomplete, so some "false" patches may be real plumes NASA did not outline. NASA's own enhancement is never a model input.

## Summary

- **The from-scratch U-Net overfit Mumbai and did not transfer.**
  - On Mumbai it beat the matched-filter baseline on plume F1, but only at an operating point picked on the same Mumbai cross-validation curve.
  - On held-out Delhi NCR the matched filter won at its best curve point: plume F1 0.131 vs 0.061, pixel IoU 0.022 vs 0.008.
  - At the frozen operating point the U-Net made 74 false patches on Delhi against the baseline's 16 (`false_patch_reduction_pct` = -362.5).
- **Recall was low everywhere.** The 3-seed ensemble hit 1 of 10 NASA plumes in Mumbai cross-validation, and the single-seed runs hit 2-3 of 10.
- **The matched filter alone finds more plumes but floods the map.** In Mumbai cross-validation it hit 6 of 10 NASA plumes with 615 false patches.
- **Next step: pretrained detectors.** Because of these results the default detector is now the frozen pretrained stack (MAPL-EMIT v4 + Mag1c-SAS/LinkNet + our spectral vetting). Its benchmark is the last section.

## 1. From-scratch U-Net, Mumbai leave-one-date-out cross-validation

**Protocol** (`MODEL_REPORT.md`):
- Leave one Mumbai plume date out: 5 folds, 31 test scenes, 10 NASA plumes.
- Each fold's test set is that date's scenes plus a share of the no-plume scenes.
- The threshold and baseline sigma are chosen on scenes outside the test fold.
- Features `ch4feat-2`: mf, mf_snr, albedo, log_r, log_g, log_b, log_nir, log_swir1, cloud, water.

### Single-seed runs (`MODEL_REPORT.md`)

| run | detector | NASA plumes hit | false patches | of which in no-plume scenes | patch precision | plume F1 | pixel IoU | pixel F1 |
|---|---|---|---|---|---|---|---|---|
| all runs | matched filter + robust threshold (baseline) | 4 / 10 (40.0%) | 225 | 142 | 1.7% | 0.033 | 0.005 | 0.010 |
| `cv_s1_steps3000_india` | U-Net | 3 / 10 (30.0%) | 8 | 8 | 27.3% | 0.286 | 0.022 | 0.043 |
| `cv_s2_steps5000_india` | U-Net | 2 / 10 (20.0%) | 24 | 21 | 7.7% | 0.111 | 0.027 | 0.053 |
| `cv_s3_steps3000_india` | U-Net | 3 / 10 (30.0%) | 16 | 11 | 15.8% | 0.207 | 0.008 | 0.017 |

Wall time per run on Modal: 200.3 s, 260.7 s and 336.8 s. The results vary a lot between seeds: plume F1 runs from 0.111 to 0.286.

### 3-seed ensemble (`cv_ens.json`)

Seeds 1, 2, 3; 3000 steps; India scenes added to training. Four granules were excluded from training: `20231030T035533_2330303_005`, `20231030T035545_2330303_006`, `20250418T073559_2510805_026`, `20250531T055942_2515104_008`. Wall time 417.1 s.

| detector | NASA plumes hit | false patches | in no-plume scenes | plume precision | plume F1 | pixel IoU | pixel F1 |
|---|---|---|---|---|---|---|---|
| U-Net ensemble | 1 / 10 | 16 | 16 | 0.059 | 0.074 | 0.023 | 0.045 |
| matched filter baseline | 6 / 10 | 615 | 357 | 0.011 | 0.022 | 0.005 | 0.011 |

Per fold. The threshold, minimum patch size and sigma were chosen without the test date.

| test date | model threshold / min px | model hits / plumes | model false patches | baseline sigma / min px | baseline hits | baseline false patches |
|---|---|---|---|---|---|---|
| 20250323 | 0.9 / 12 | 0 / 4 | 3 | 6 / 20 | 1 | 169 |
| 20260120 | 0.95 / 6 | 0 / 1 | 5 | 6 / 20 | 1 | 164 |
| 20260124 | 0.95 / 6 | 0 / 2 | 2 | 6 / 20 | 1 | 112 |
| 20260222 | 0.8 / 20 | 1 / 2 | 2 | 6 / 20 | 2 | 131 |
| 20260524 | 0.9 / 12 | 0 / 1 | 4 | 6 / 20 | 1 | 39 |

## 2. Frozen operating point and external test (`external_test.json`)

The deployed U-Net bundle (`backend/data/ch4/final/model.json`, copied in `docs/ch4/model.json`) uses threshold 0.8 and min 6 px, with a baseline of sigma 12 and min 40 px. The bundle records the source of this operating point as "best plume F1 on the Mumbai leave-one-date-out curve (cv_ens.json)". The point was therefore picked using the Mumbai test folds, so the Mumbai row below is optimistic. Delhi NCR and Nagpur were not used for any choice.

| region | scenes | NASA plumes | detector | hits | false patches (no-plume scenes) | plume precision | plume F1 | pixel IoU | clean pixels correct |
|---|---|---|---|---|---|---|---|---|---|
| Mumbai (CV, at the chosen point) | 31 | 10 | U-Net | 3 | 24 (24) | 0.143 | 0.194 | 0.021 | |
| | | | matched filter | 2 | 49 (32) | 0.039 | 0.066 | 0.002 | |
| Delhi NCR (held out) | 27 | 9 | U-Net | 2 | 74 (60) | 0.026 | 0.047 | 0.008 | 99.0379 % |
| | | | matched filter | 0 | 16 (12) | 0.000 | 0.000 | 0.000 | 99.9854 % |
| Nagpur (held out) | 4 | 0 | U-Net | 0 | 3 (3) | | | | 99.6889 % |
| | | | matched filter | 0 | 0 (0) | | | | 100.0 % |

- **False patches.** `false_patch_reduction_pct` for Delhi is -362.5: the U-Net produced 4.6 times the baseline's false patches instead of fewer. For Nagpur it is `null`, because the baseline had 0 false patches.
- **Best curve points on Delhi** (each method at its best threshold, which favours both methods equally):

  | method | setting | plume F1 | hits | false patches | best pixel IoU |
  |---|---|---|---|---|---|
  | matched filter | sigma 5, 40 px | 0.131 | 4 / 9 | 48 | 0.022 (sigma 4) |
  | U-Net | threshold 0.8, 40 px | 0.061 | 2 / 9 | 55 | 0.008 |

  The matched filter wins on both measures.
- **Recall at loose thresholds on Delhi.** The matched filter reaches 6 / 9 at sigma 3 with 7442 false patches. The U-Net reaches 4 / 9 at threshold 0.3 with 426 false patches.
- **Nagpur** has no NASA plume in these 4 scenes, so only false patches can be measured there.

## 3. What this means for anyone using the U-Net path

- Do not present `--detector unet` records as validated detections. Its recall on held-out data was 2 of 9 plumes. On new ground it produced more false patches than a plain matched filter.
- The likely causes are only 10 NASA plumes in the Mumbai training area and 5 plume dates. A threshold picked on the pooled test curve made the Mumbai numbers look better than held-out performance.

## Pretrained detectors benchmark

Source: `backend/data/ch4/benchmark.json` (`python -m scripts.ch4_benchmark` from `backend\`). Truth: NASA EMIT L2B CH4PLM v002 outlines, one event per outline per granule. **Source found** = any detection touches the NASA outline. **False alert** = a detection touching no NASA outline (NASA's list is incomplete, so some may be real). The strict one-to-one IoU >= 0.10 numbers are in the JSON as well.

Detectors are frozen (never trained by us): MAPL-EMIT v4 (raw output converted with the authors' factor, ppm·m = raw × 23.63) and Mag1c-SAS + LinkNet (onboard-methane-detection 0.1.2). Our layer is the spectral vetting (CH4 absorption fit of the plume, whole outline or plume core = strongest quarter of its pixels).

### Mumbai, all 31 passes (development region)

| Method | Sources found | False alerts | Per pass |
|---|---|---|---|
| **MAPL-EMIT v4, frozen** | **9 / 10** | 37 | 1.19 |
| MAPL + whole-plume vetting, t >= 3 | 5 / 10 | 11 | 0.35 |
| Our U-Net from scratch (3 seeds, trained on Mumbai) | 5 / 10 | 44 | 1.42 |
| Our matched filter, 12 sigma | 2 / 10 | 49 | 1.58 |
| Mag1c-SAS + LinkNet, p > 0.16 / 0.3 / 0.5 | 6 / 2 / 1 of 10 | 191 / 70 / 24 | 6.16 / 2.26 / 0.77 |

### Mumbai, the 7 passes with NASA plumes (plume-core vetting was computed on these)

| Method | Sources found | False alerts |
|---|---|---|
| MAPL-EMIT v4, frozen | 9 / 10 | 8 |
| MAPL + **plume-core** vetting, t >= 2 (**chosen operating point**) | **6 / 10** | **3** |
| MAPL + plume-core vetting, t >= 3 | 4 / 10 | 2 |
| MAPL + whole-plume vetting, t >= 3 | 5 / 10 | 1 |
| Our U-Net from scratch | 5 / 10 | 9 |
| Our matched filter, 12 sigma | 2 / 10 | 17 |

### Delhi NCR (3 passes) and Nagpur (1 pass): never used for training or tuning, run on the laptop CPU

| Method | Delhi sources found | Delhi false alerts per pass | Nagpur false alerts |
|---|---|---|---|
| **MAPL-EMIT v4, frozen** | **3 / 4** | 3.67 | **0** |
| MAPL + plume-core vetting, t >= 2 or 3 | 1 / 4 | **0** | 0 |
| MAPL + whole-plume vetting, t >= 3 | 0 / 4 | 0.67 | 0 |
| Our U-Net from scratch | 0 / 4 | 4.33 | 0 |
| Our matched filter, 12 sigma | 0 / 4 | 0.67 | 0 |

### What the numbers say

- Frozen MAPL-EMIT is the only detector that holds up on a city it never saw: 9/10 sources in Mumbai, 3/4 in Delhi, no false alert on the Nagpur pass. Our from-scratch U-Net drops from 5/10 (Mumbai) to 0/4 (Delhi): it overfit.
- Mag1c-SAS + LinkNet (trained on airborne STARCOP data) does not transfer to these EMIT scenes: many alerts, few matched sources.
- Spectral vetting is precise but strict: every Delhi plume it confirmed is a NASA plume, but it confirms few. Vetting the plume core instead of the whole MAPL outline recovers part of the recall (Mumbai 4 → 6 of 10 at t >= 2; Delhi 0 → 1 of 4).
- Product rule: every MAPL plume becomes a record; it is **confirmed** only when clear scene, no cloud, not water and the plume-core methane fit passes (t >= 2, chosen on Mumbai); otherwise it is a **candidate** for review. Records built: Mumbai 44 (16 confirmed), Delhi 14 (1 confirmed), Nagpur 0.
- Sample sizes are small (10 Mumbai events, 4 Delhi events, 1 Nagpur pass). Each Delhi event is 25 percentage points. On the 11 Mumbai passes without NASA plumes, plume-core vetting was not recomputed (raw radiance not re-downloaded); those records use the whole-plume fit.
- Measured time per granule on the laptop CPU (`services/ch4/run_local.py`): MAPL 33–139 s, LinkNet 4–12 s; download 1.5–7 min at 3–9 MB/s (it took 77 min once when the connection dropped to 0.2 MB/s). On Modal T4: about 190 s per granule including download.
