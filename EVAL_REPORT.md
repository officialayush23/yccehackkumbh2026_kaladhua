# SPECTRA evaluation report

Generated 2026-12-18T11:09Z on Windows AMD64. All numbers below are computed by `python -m scripts.write_eval_report` from the ingested scenes listed at the end. Nothing is hand-entered.

## 4. Interactive pixel-query latency

_Run `python -m scripts.bench_latency --scene <id> -n 1000 > latency.md` against the running app and pass `--latency latency.md`._


## 5. Methane plumes vs NASA EMIT L2B (Mission C)

Evaluation granule `data\ch4\EMIT_L1B_RAD_001_20260402T045251_2609203_002.nc` (north Gujarat). The CH4 target was calibrated on a different granule. Matched filter ran in 12.0 s on this laptop.

- NASA reviewed plume complexes detected: **0 / 2**
- SPECTRA plume components outside NASA plumes (false alarms in the granule): **125** of 125
- Agreement with NASA L2B enhancement over 200,000 px: Pearson r **0.553**, MAE 463 ppm·m, median bias +5 ppm·m

| NASA plume | NASA px | detected | window IoU | precision | recall | F1 |
|---|---|---|---|---|---|---|
| `002_20260402T045251_005394.tif` | 2435 | no | 0.000 | nan | 0.000 | nan |
| `002_20260402T045251_005395.tif` | 2409 | no | 0.000 | nan | 0.000 | nan |


## Data provenance

- `EMIT_L2A_RFL_002_20251218T072339`

Sources: Sentinel-2 L2A via Microsoft Planetary Computer STAC; ESA WorldCover 2021 v200; NASA EMIT via LP DAAC/earthaccess.
