# Mission C validation, end to end, on this laptop (Windows). ~3.3 GB of NASA downloads.
#   powershell -ExecutionPolicy Bypass -File scripts\methane-validation.ps1
# Calibration granule (26 May 2026) and evaluation granule (2 Apr 2026, north Gujarat) are different on purpose.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root "backend\.venv\Scripts\python.exe"
$dir = Join-Path $root "backend\data\ch4"; New-Item -ItemType Directory -Force -Path $dir | Out-Null
$token = ((Get-Content (Join-Path $root "backend\.env")) | Where-Object { $_ -match '^EARTHDATA_TOKEN=' }) -replace '^EARTHDATA_TOKEN=', ''
$base = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected"
$files = @(
  "EMITL2BCH4PLM.002/EMIT_L2B_CH4PLM_002_20260402T045251_005394/EMIT_L2B_CH4PLM_002_20260402T045251_005394.tif",
  "EMITL2BCH4PLM.002/EMIT_L2B_CH4PLM_002_20260402T045251_005395/EMIT_L2B_CH4PLM_002_20260402T045251_005395.tif",
  "EMITL2BCH4ENH.002/EMIT_L2B_CH4ENH_002_20260402T045251_2609203_002/EMIT_L2B_CH4ENH_002_20260402T045251_2609203_002.tif",
  "EMITL2BCH4ENH.002/EMIT_L2B_CH4ENH_002_20260526T075740_2614605_007/EMIT_L2B_CH4ENH_002_20260526T075740_2614605_007.tif",
  "EMITL1BRAD.001/EMIT_L1B_RAD_001_20260526T075740_2614605_007/EMIT_L1B_RAD_001_20260526T075740_2614605_007.nc",
  "EMITL1BRAD.001/EMIT_L1B_RAD_001_20260402T045251_2609203_002/EMIT_L1B_RAD_001_20260402T045251_2609203_002.nc"
)
foreach ($f in $files) {
  $out = Join-Path $dir ($f.Split("/")[-1])
  if (-not (Test-Path "$out.done")) {
    Write-Host "downloading $($f.Split('/')[-1])"
    curl.exe -L -C - -o $out -H "Authorization: Bearer $token" "$base/$f"
    if ($LASTEXITCODE -eq 0) { New-Item "$out.done" -ItemType File | Out-Null }
  }
}
Push-Location (Join-Path $root "backend")
& $py -m scripts.make_ch4_target --empirical --l1b "data\ch4\EMIT_L1B_RAD_001_20260526T075740_2614605_007.nc" --l2b "data\ch4\EMIT_L2B_CH4ENH_002_20260526T075740_2614605_007.tif"
& $py -m scripts.eval_methane --l1b "data\ch4\EMIT_L1B_RAD_001_20260402T045251_2609203_002.nc" --enh "data\ch4\EMIT_L2B_CH4ENH_002_20260402T045251_2609203_002.tif" --plm "data\ch4\EMIT_L2B_CH4PLM_002_20260402T045251_005394.tif" "data\ch4\EMIT_L2B_CH4PLM_002_20260402T045251_005395.tif" --out "data\methane_eval.json"
& $py -m scripts.write_eval_report --methane "data\methane_eval.json"
Pop-Location
Write-Host "Methane results written to EVAL_REPORT.md section 5"
