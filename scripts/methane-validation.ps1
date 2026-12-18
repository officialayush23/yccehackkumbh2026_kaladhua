# Mission C validation, end to end, on this laptop (Windows). ~3.3 GB of NASA downloads.
#   powershell -ExecutionPolicy Bypass -File scripts\methane-validation.ps1
# Safe to re-run: finished files are skipped and partial downloads resume.
# Calibration granule (26 May 2026) and evaluation granule (2 Apr 2026, north Gujarat) are different on purpose.
$ErrorActionPreference = "Stop"
# PostgreSQL/PostGIS sets these to an old PROJ database that breaks rasterio; use the bundled ones
foreach ($v in "PROJ_LIB","PROJ_DATA","GDAL_DATA") { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root "backend\.venv\Scripts\python.exe"
$dir = Join-Path $root "backend\data\ch4"; New-Item -ItemType Directory -Force -Path $dir | Out-Null

# make sure the engine has every dependency (h5py was missing in earlier setups)
& $py -m pip install -q -r (Join-Path $root "backend\requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

$base = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected"
$files = @(
  "EMITL2BCH4PLM.002/EMIT_L2B_CH4PLM_002_20260402T045251_005394/EMIT_L2B_CH4PLM_002_20260402T045251_005394.tif",
  "EMITL2BCH4PLM.002/EMIT_L2B_CH4PLM_002_20260402T045251_005395/EMIT_L2B_CH4PLM_002_20260402T045251_005395.tif",
  "EMITL2BCH4PLM.002/EMIT_L2B_CH4PLM_002_20260526T075740_005727/EMIT_L2B_CH4PLM_002_20260526T075740_005727.tif",
  "EMITL2BCH4PLM.002/EMIT_L2B_CH4PLM_002_20260526T075740_005728/EMIT_L2B_CH4PLM_002_20260526T075740_005728.tif",
  "EMITL2BCH4ENH.002/EMIT_L2B_CH4ENH_002_20260402T045251_2609203_002/EMIT_L2B_CH4ENH_002_20260402T045251_2609203_002.tif",
  "EMITL2BCH4ENH.002/EMIT_L2B_CH4ENH_002_20260526T075740_2614605_007/EMIT_L2B_CH4ENH_002_20260526T075740_2614605_007.tif",
  "EMITL1BRAD.001/EMIT_L1B_RAD_001_20260526T075740_2614605_007/EMIT_L1B_RAD_001_20260526T075740_2614605_007.nc",
  "EMITL1BRAD.001/EMIT_L1B_RAD_001_20260402T045251_2609203_002/EMIT_L1B_RAD_001_20260402T045251_2609203_002.nc"
)
Push-Location (Join-Path $root "backend")
foreach ($f in $files) {
  $name = $f.Split("/")[-1]
  $out = Join-Path $dir $name
  if (Test-Path "$out.done") { continue }
  # 16 parallel resumable ranges: a single connection to NASA's bucket is often throttled
  & $py -m scripts.fast_download "$base/$f" $out --parts 16
  if ($LASTEXITCODE -ne 0) { Pop-Location; throw "download did not finish: $name (re-run this script to resume)" }
}
Pop-Location

Push-Location (Join-Path $root "backend")
try {
  # the CH4 target changed? then cached matched-filter maps are stale
  if (-not (Test-Path "data\ch4_unit_absorption.npy")) { Remove-Item "data\ch4\*.spectra_ch4.npy" -ErrorAction SilentlyContinue }
  if (-not (Test-Path "data\ch4_unit_absorption.npy")) {
  & $py -m scripts.make_ch4_target --empirical --l1b "data\ch4\EMIT_L1B_RAD_001_20260526T075740_2614605_007.nc" --l2b "data\ch4\EMIT_L2B_CH4ENH_002_20260526T075740_2614605_007.tif"
  if ($LASTEXITCODE -ne 0) { throw "CH4 target calibration failed" }
  }
  # MAPL-EMIT comparison is included automatically once its outputs exist (scripts.mapl_remote)
  $mp = "data\mapl\MAPL_20260402T045251_2609203_002"
  $mc = "data\mapl\MAPL_20260526T075740_2614605_007"
  $mapl = @()
  if (Test-Path "${mp}_plumes.npy") { $mapl += "--mapl", $mp }
  if (Test-Path "${mc}_plumes.npy") { $mapl += "--mapl-calib", $mc }
  & $py -m scripts.eval_methane `
    --calib-l1b "data\ch4\EMIT_L1B_RAD_001_20260526T075740_2614605_007.nc" --calib-enh "data\ch4\EMIT_L2B_CH4ENH_002_20260526T075740_2614605_007.tif" `
    --calib-plm "data\ch4\EMIT_L2B_CH4PLM_002_20260526T075740_005727.tif" "data\ch4\EMIT_L2B_CH4PLM_002_20260526T075740_005728.tif" `
    --l1b "data\ch4\EMIT_L1B_RAD_001_20260402T045251_2609203_002.nc" --enh "data\ch4\EMIT_L2B_CH4ENH_002_20260402T045251_2609203_002.tif" `
    --plm "data\ch4\EMIT_L2B_CH4PLM_002_20260402T045251_005394.tif" "data\ch4\EMIT_L2B_CH4PLM_002_20260402T045251_005395.tif" `
    $mapl `
    --out "data\methane_eval.json"
  if ($LASTEXITCODE -ne 0) { throw "methane evaluation failed" }
  # consensus: MAPL proposes candidate shapes, our matched filter confirms them (permutation test, threshold frozen on calibration)
  if ((Test-Path "${mp}_candidates.parquet") -and (Test-Path "${mc}_candidates.parquet")) {
    & $py -m scripts.eval_consensus --out "data\methane_consensus.json"
    if ($LASTEXITCODE -ne 0) { throw "methane consensus failed" }
  } else { Write-Host "   MAPL candidates missing: run scripts\mapl-run.ps1 first for the consensus step" -ForegroundColor Yellow }
} finally { Pop-Location }
Write-Host "Methane results in backend\data\methane_eval.json"
