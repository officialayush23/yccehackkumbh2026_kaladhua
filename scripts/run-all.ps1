# SPECTRA: run every remaining step on this laptop, in order. Safe to re-run: finished work is skipped.
#   powershell -ExecutionPolicy Bypass -File scripts\run-all.ps1
# Then start the app separately:  cd app; npm run tauri dev
$ErrorActionPreference = "Stop"
# PostgreSQL/PostGIS sets these to an old PROJ database that breaks rasterio; use the bundled ones
foreach ($v in "PROJ_LIB","PROJ_DATA","GDAL_DATA") { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }
# Windows consoles default to cp1252; our scripts print characters like → and σ
$env:PYTHONUTF8 = "1"; $env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [Text.Encoding]::UTF8  # read Python output as UTF-8, or arrows in latency.md get garbled
$root = Split-Path -Parent $PSScriptRoot
$be = Join-Path $root "backend"
$py = Join-Path $be ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Run scripts\setup-windows.ps1 first" }
function Step($n, $t) { Write-Host ""; Write-Host "== [$n/7] $t" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }
Push-Location $be
try {
  Step 1 "Engine dependencies and tests"
  & $py -m pip install -q -r requirements.txt; Check "pip install"
  & $py -m pytest -q tests; Check "tests"

  Step 2 "Sentinel-2 time series over Nagpur (12 clear dates, ~25 MB each)"
  $s2 = @(Get-ChildItem "data\scenes" -Directory -Filter "S2*" -ErrorAction SilentlyContinue).Count
  if ($s2 -lt 12) {
    & $py -m spectra.ingest.sentinel2 --bbox 79.0 21.05 79.12 21.17 --start 2026-10-01 --end 2026-12-16 --max-cloud 15 -n 12; Check "Sentinel-2 ingest"
  } else { Write-Host "already have $s2 Sentinel-2 scenes" }

  Write-Host "   plus one date WITH clouds, for the live stage test (clouds, roofs and farmland in one swath)"
  if (-not (Test-Path "data\cloudy-date.txt")) {
    & $py -m spectra.ingest.sentinel2 --bbox 79.0 21.05 79.12 21.17 --start 2026-06-01 --end 2026-12-16 --with-clouds | Tee-Object -FilePath "data\cloudy-date.txt"; Check "cloudy Sentinel-2 date"
  } else { Get-Content "data\cloudy-date.txt" | Select-Object -Last 1 }

  Step 3 "ESA WorldCover labels for every scene"
  & $py -c "from spectra.config import settings; from spectra.ingest import worldcover; [worldcover.attach(d.name) for d in settings.scenes_dir.iterdir() if (d/'meta.json').exists() and not (d/'worldcover.npy').exists()]; print('worldcover ok')"; Check "WorldCover"

  Step 4 "Methane: MAPL-EMIT on the Modal GPU service, then validation vs NASA (downloads resume; results cached)"
  $env:PYTHONWARNINGS = "ignore"
  $ErrorActionPreference = "Continue"
  & $py -m scripts.mapl_remote 20260402T045251_2609203_002 20260526T075740_2614605_007
  $maplOk = ($LASTEXITCODE -eq 0)
  $ErrorActionPreference = "Stop"
  Pop-Location
  if (-not $maplOk) {
    Write-Warning "Modal MAPL service unavailable (run scripts\modal-setup.ps1 once); trying the local CPU path"
    & powershell -ExecutionPolicy Bypass -File (Join-Path $root "scripts\mapl-run.ps1")
    if ($LASTEXITCODE -ne 0) { Write-Warning "MAPL-EMIT step failed; continuing with SPECTRA's own detector only" }
  }
  & powershell -ExecutionPolicy Bypass -File (Join-Path $root "scripts\methane-validation.ps1"); Check "methane validation"
  Push-Location $be

  Step 5 "Pixel latency benchmark against the running engine"
  $eng = Start-Process -FilePath $py -ArgumentList "-m","uvicorn","spectra.api.main:app","--host","127.0.0.1","--port","8765","--workers","1" -PassThru -WindowStyle Hidden -RedirectStandardError "data\engine.log" -RedirectStandardOutput "data\engine.out.log"
  try {
    $ok = $false
    for ($i = 0; $i -lt 60 -and -not $ok; $i++) { try { Invoke-RestMethod http://127.0.0.1:8765/health | Out-Null; $ok = $true } catch { Start-Sleep 1 } }
    if (-not $ok) { Get-Content "data\engine.log" -Tail 30; throw "engine did not start" }
    $scene = (Get-ChildItem "data\scenes" -Directory -Filter "S2*" | Sort-Object Name | Select-Object -Last 1).Name
    & $py -m scripts.bench_latency --scene $scene -n 1000 | Out-File -Encoding utf8 "data\latency.md"
    if ($LASTEXITCODE -ne 0) { Get-Content "data\latency.md"; Get-Content "data\engine.log" -Tail 30; throw "latency benchmark failed" }
    $emit = (Get-ChildItem "data\scenes" -Directory -Filter "EMIT*" | Select-Object -First 1).Name
    if ($emit) { & $py -m scripts.bench_latency --scene $emit -n 500 | Select-Object -Last 1 | Out-File -Append -Encoding utf8 "data\latency.md" }
    Get-Content "data\latency.md"
  } finally { Stop-Process -Id $eng.Id -ErrorAction SilentlyContinue }

  Step 6 "Write EVAL_REPORT.md (Sentinel-2 + latency + methane)"
  $cons = @(); if (Test-Path "data\methane_consensus.json") { $cons = @("--consensus", "data\methane_consensus.json") }
  & $py -m scripts.write_eval_report --latency "data\latency.md" --methane "data\methane_eval.json" $cons; Check "report"

  Step 7 "Commit and push the report"
  Pop-Location; Push-Location $root
  git add EVAL_REPORT.md
  git commit -m "eval: full report on laptop (Sentinel-2 confounders and lead time, latency, methane vs NASA L2B)"
  git push
} finally { Pop-Location }
Write-Host ""; Write-Host "Done. Next: cd app; npm run tauri dev" -ForegroundColor Green
