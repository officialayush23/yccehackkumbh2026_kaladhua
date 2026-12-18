# Run Google/JPL's MAPL-EMIT deep-learning methane model (Apache-2.0 code, CC BY 4.0 weights)
# on THIS laptop, on the same NASA EMIT scenes we validate against.
#   powershell -ExecutionPolicy Bypass -File scripts\mapl-run.ps1
# First run: separate Python env with TensorFlow (~1 GB), model weights (374 MB), EMIT OBS geometry files.
# Safe to re-run: every finished step is skipped.
$ErrorActionPreference = "Stop"
foreach ($v in "PROJ_LIB","PROJ_DATA","GDAL_DATA") { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }
$root = Split-Path -Parent $PSScriptRoot
$be = Join-Path $root "backend"
$engine = Join-Path $be ".venv\Scripts\python.exe"
$venv = Join-Path $be ".venv-mapl"
$py = Join-Path $venv "Scripts\python.exe"
$models = Join-Path $be "data\models"; New-Item -ItemType Directory -Force -Path $models | Out-Null
$model = Join-Path $models "mapl-emit-v4"
$ch4 = Join-Path $be "data\ch4"
$out = Join-Path $be "data\mapl"; New-Item -ItemType Directory -Force -Path $out | Out-Null
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }

# 1. own environment, so TensorFlow never disturbs the engine's packages
if (-not (Test-Path $py)) {
  Write-Host "== creating MAPL environment (TensorFlow, ~1 GB)"
  python -m venv $venv; Check "venv"
  & $py -m pip install -q --upgrade pip
  & $py -m pip install -q "git+https://github.com/google-research/mapl.git"; Check "MAPL install"
}

# 2. pretrained weights from Kaggle (public, no login)
if (-not (Test-Path (Join-Path $model "saved_model.pb"))) {
  Write-Host "== downloading MAPL-EMIT weights (374 MB)"
  $tgz = Join-Path $models "mapl-emit-v4.tar.gz"
  curl.exe -L --retry 5 -C - -o $tgz "https://www.kaggle.com/api/v1/models/vishalbatchu/emit-methane-plume-detection-and-quantification/tensorFlow2/default/4/download"; Check "weights download"
  New-Item -ItemType Directory -Force -Path $model | Out-Null
  tar -xzf $tgz -C $model; Check "unpack"
  $pb = Get-ChildItem $model -Recurse -Filter saved_model.pb | Select-Object -First 1
  if (-not $pb) { throw "saved_model.pb not found in the download" }
  if ($pb.DirectoryName -ne $model) { Get-ChildItem $pb.DirectoryName | Move-Item -Destination $model -Force }
}

# 3. MAPL needs the observation-geometry (OBS) file next to each radiance file
Push-Location $be
$base = "https://data.lpdaac.earthdatacloud.nasa.gov/lp-prod-protected/EMITL1BRAD.001"
$granules = @("20260402T045251_2609203_002", "20260526T075740_2614605_007")
foreach ($g in $granules) {
  $obs = "EMIT_L1B_OBS_001_$g.nc"
  & $engine -m scripts.fast_download "$base/EMIT_L1B_RAD_001_$g/$obs" (Join-Path $ch4 $obs) --parts 8; Check "OBS download $g"
}

# 4. inference + plume masks (GPU is used automatically if TensorFlow can see one; otherwise CPU, ~10-30 min a scene)
foreach ($g in $granules) {
  $prefix = Join-Path $out "MAPL_$g"
  if (-not (Test-Path "${prefix}_predicted.parquet")) {
    Write-Host "== MAPL-EMIT inference on $g"
    $t0 = Get-Date
    # low-memory EMIT loader (same arrays as MAPL's reader, ~4.5 GB peak instead of ~12 GB)
    & $py (Join-Path $be "scripts\mapl_lowmem.py") --model_path $model --input_filepath (Join-Path $ch4 "EMIT_L1B_RAD_001_$g.nc") --output_filepath $prefix; Check "MAPL inference $g"
    "{0:N0}" -f ((Get-Date) - $t0).TotalSeconds | Out-File -Encoding ascii "${prefix}_seconds.txt"
  }
  & $py (Join-Path $be "scripts\mapl_to_mask.py") $prefix; Check "MAPL mask $g"
}
Pop-Location
Write-Host "MAPL-EMIT outputs in backend\data\mapl" -ForegroundColor Green
