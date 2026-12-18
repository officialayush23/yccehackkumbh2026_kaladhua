# Methane plume model: Mumbai evaluation

Truth = NASA EMIT L2B CH4PLM v002 plume complexes (every pixel inside NASA's outline). A NASA plume counts as hit when any detected patch (>= 6 connected pixels at 60 m) overlaps it. A false patch is a detected patch that touches no NASA plume. NASA's own enhancement is never a model input.

### Run `cv_s1_steps3000_india`

Features (ch4feat-2): mf, mf_snr, albedo, log_r, log_g, log_b, log_nir, log_swir1, cloud, water. Training steps 3000, seed 1. India scenes added to training: yes. Wall time 200.3 s on Modal.

Test protocol: leave one Mumbai plume date out (5 folds). Each fold's test set is that date's scenes plus a share of the Mumbai scenes with no NASA plume. The model threshold and the baseline sigma are chosen on scenes outside the test fold, never on it. 31 test scenes in total.

| detector | NASA plumes hit | false patches | of which in no-plume scenes | patch precision | plume F1 | pixel IoU | pixel F1 |
|---|---|---|---|---|---|---|---|
| matched filter + robust threshold (baseline) | 4 / 10 (40.0%) | 225 | 142 | 1.7% | 0.033 | 0.005 | 0.010 |
| matched filter + SPECTRA U-Net | 3 / 10 (30.0%) | 8 | 8 | 27.3% | 0.286 | 0.022 | 0.043 |

| test date | model threshold | baseline sigma | model hits / plumes | model false patches | baseline hits / plumes | baseline false patches |
|---|---|---|---|---|---|---|
| 20250323 | 0.99 | 6 | 0 / 4 | 3 | 1 / 4 | 54 |
| 20260120 | 0.995 | 6 | 1 / 1 | 3 | 1 / 1 | 63 |
| 20260124 | 0.99 | 6 | 1 / 2 | 1 | 1 / 2 | 41 |
| 20260222 | 0.995 | 6 | 1 / 2 | 1 | 1 / 2 | 54 |
| 20260524 | 0.99 | 6 | 0 / 1 | 0 | 0 / 1 | 13 |

### Run `cv_s2_steps5000_india`

Features (ch4feat-2): mf, mf_snr, albedo, log_r, log_g, log_b, log_nir, log_swir1, cloud, water. Training steps 5000, seed 2. India scenes added to training: yes. Wall time 260.7 s on Modal.

Test protocol: leave one Mumbai plume date out (5 folds). Each fold's test set is that date's scenes plus a share of the Mumbai scenes with no NASA plume. The model threshold and the baseline sigma are chosen on scenes outside the test fold, never on it. 31 test scenes in total.

| detector | NASA plumes hit | false patches | of which in no-plume scenes | patch precision | plume F1 | pixel IoU | pixel F1 |
|---|---|---|---|---|---|---|---|
| matched filter + robust threshold (baseline) | 4 / 10 (40.0%) | 225 | 142 | 1.7% | 0.033 | 0.005 | 0.010 |
| matched filter + SPECTRA U-Net | 2 / 10 (20.0%) | 24 | 21 | 7.7% | 0.111 | 0.027 | 0.053 |

| test date | model threshold | baseline sigma | model hits / plumes | model false patches | baseline hits / plumes | baseline false patches |
|---|---|---|---|---|---|---|
| 20250323 | 0.98 | 6 | 0 / 4 | 4 | 1 / 4 | 54 |
| 20260120 | 0.8 | 6 | 1 / 1 | 12 | 1 / 1 | 63 |
| 20260124 | 0.98 | 6 | 0 / 2 | 5 | 1 / 2 | 41 |
| 20260222 | 0.98 | 6 | 1 / 2 | 2 | 1 / 2 | 54 |
| 20260524 | 0.95 | 6 | 0 / 1 | 1 | 0 / 1 | 13 |

### Run `cv_s3_steps3000_india`

Features (ch4feat-2): mf, mf_snr, albedo, log_r, log_g, log_b, log_nir, log_swir1, cloud, water. Training steps 3000, seed 3. India scenes added to training: yes. Wall time 336.8 s on Modal.

Test protocol: leave one Mumbai plume date out (5 folds). Each fold's test set is that date's scenes plus a share of the Mumbai scenes with no NASA plume. The model threshold and the baseline sigma are chosen on scenes outside the test fold, never on it. 31 test scenes in total.

| detector | NASA plumes hit | false patches | of which in no-plume scenes | patch precision | plume F1 | pixel IoU | pixel F1 |
|---|---|---|---|---|---|---|---|
| matched filter + robust threshold (baseline) | 4 / 10 (40.0%) | 225 | 142 | 1.7% | 0.033 | 0.005 | 0.010 |
| matched filter + SPECTRA U-Net | 3 / 10 (30.0%) | 16 | 11 | 15.8% | 0.207 | 0.008 | 0.017 |

| test date | model threshold | baseline sigma | model hits / plumes | model false patches | baseline hits / plumes | baseline false patches |
|---|---|---|---|---|---|---|
| 20250323 | 0.98 | 6 | 0 / 4 | 2 | 1 / 4 | 54 |
| 20260120 | 0.99 | 6 | 1 / 1 | 0 | 1 / 1 | 63 |
| 20260124 | 0.98 | 6 | 1 / 2 | 7 | 1 / 2 | 41 |
| 20260222 | 0.98 | 6 | 1 / 2 | 5 | 1 / 2 | 54 |
| 20260524 | 0.95 | 6 | 0 / 1 | 2 | 0 / 1 | 13 |
