# Start the whole SPECTRA application on this laptop, in one command:
#   powershell -ExecutionPolicy Bypass -File scripts\start-spectra.ps1
#
# What it does, in order (finished steps are skipped):
#   1. first-time setup if needed (Python engine, desktop app packages)
#   2. checks backend\.env has the keys each service needs (names only, never values)
#   3. makes sure there is data: 13 clear Sentinel-2 dates + 1 cloudy date over Nagpur, WorldCover answer key
#   4. starts the local engine on 127.0.0.1:8765 and checks it answers
#   5. checks the live services: DeepSeek on Modal (agent), Supabase (history), MAPL on Modal (methane)
#   6. opens the desktop app (Tauri). Closing the app window stops the engine too.
#
# Options:
#   -SkipData     do not download anything (start with whatever is already ingested)
#   -Browser      run the app UI in the browser (http://localhost:5173) instead of the desktop window
#   -Build        build the Windows installer instead of starting (app\src-tauri\target\release\bundle)
param([switch]$SkipData, [switch]$Browser, [switch]$Build)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
foreach ($v in "PROJ_LIB", "PROJ_DATA", "GDAL_DATA") { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }  # PostGIS's old PROJ breaks rasterio
$root = Split-Path -Parent $PSScriptRoot
$be = Join-Path $root "backend"
$app = Join-Path $root "app"
$py = Join-Path $be ".venv\Scripts\python.exe"
$api = "http://127.0.0.1:8765"
function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Ok($t) { Write-Host "   ok  $t" -ForegroundColor Green }
function Warn($t) { Write-Host "   !!  $t" -ForegroundColor Yellow }

# keep caches on the repo's drive
$cache = Join-Path $be "data\.cache"; New-Item -ItemType Directory -Force -Path $cache | Out-Null
$env:npm_config_cache = Join-Path $cache "npm"; $env:CARGO_TARGET_DIR = Join-Path $app "src-tauri\target"

Step "1/6 Setup"
if (-not (Test-Path $py) -or -not (Test-Path (Join-Path $app "node_modules"))) {
  & powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "setup-windows.ps1")
  if ($LASTEXITCODE -ne 0) { throw "setup failed" }
} else { Ok "engine venv and app packages present" }
Push-Location $be; & $py -m pip install -q -r requirements.txt; Pop-Location
Ok "engine dependencies up to date"

Step "2/6 Keys in backend\.env (names only)"
$envFile = Join-Path $be ".env"
if (-not (Test-Path $envFile)) { throw "backend\.env missing: copy backend\.env.example and fill it in" }
$names = (Get-Content $envFile | Where-Object { $_ -match "^\s*[A-Z_]+\s*=\s*\S" } | ForEach-Object { ($_ -split "=", 2)[0].Trim() })
$need = [ordered]@{
  "NASA Earthdata (EMIT downloads)"  = @("EARTHDATA_TOKEN", "EARTH_DATA_TOKEN")
  "DeepSeek on Modal (agent)"        = @("LLM_BASE_URL")
  "Modal auth for DeepSeek"          = @("MODAL_KEY", "LLM_API_KEY")
  "Supabase (history, checkpoints)"  = @("SUPABASE_DB_URL", "SUPABASE_TRANSACTION_POOLER_STRING", "SUPABASE_DIRECT_CONNECTION_STRING")
}
foreach ($k in $need.Keys) {
  if ($need[$k] | Where-Object { $names -contains $_ }) { Ok $k } else { Warn "$k : none of $($need[$k] -join ', ') set; that feature falls back or is off" }
}

Step "3/6 Data"
$scenes = Join-Path $be "data\scenes"
$s2 = @(Get-ChildItem $scenes -Directory -Filter "S2*" -ErrorAction SilentlyContinue).Count
if ($SkipData) { Ok "skipped ($s2 Sentinel-2 dates on disk)" }
else {
  Push-Location $be
  if ($s2 -lt 12) {
    & $py -m spectra.ingest.sentinel2 --bbox 79.0 21.05 79.12 21.17 --start 2026-10-01 --end 2026-12-16 --max-cloud 15 -n 12
    if ($LASTEXITCODE -ne 0) { Warn "Sentinel-2 download failed; continuing with what is on disk" }
  } else { Ok "$s2 Sentinel-2 dates on disk" }
  if (-not (Test-Path "data\cloudy-date.txt")) {
    & $py -m spectra.ingest.sentinel2 --bbox 79.0 21.05 79.12 21.17 --start 2026-06-01 --end 2026-12-16 --with-clouds | Tee-Object -FilePath "data\cloudy-date.txt"
  } else { Ok "cloudy date for the live test present" }
  & $py -c "from spectra.config import settings; from spectra.ingest import worldcover; [worldcover.attach(d.name) for d in settings.scenes_dir.iterdir() if (d/'meta.json').exists() and not (d/'worldcover.npy').exists()]"
  Ok "WorldCover answer key attached"
  if (-not (Test-Path "data\eval_results.json")) {
    & $py -c "from spectra import evaluation; from spectra.config import settings; evaluation.run(str(settings.spectra_data_dir/'eval_results.json'))" | Out-Null
    Ok "evaluation computed (Evaluation and Methodology pages)"
  } else { Ok "evaluation results present" }
  Pop-Location
}

if ($Build) {
  Step "Building the Windows installer"
  Push-Location $app; npm run tauri build; Pop-Location
  Write-Host "Installer under app\src-tauri\target\release\bundle" -ForegroundColor Green
  return
}

Step "4/6 Local engine"
$engine = $null
try { Invoke-RestMethod "$api/health" -TimeoutSec 2 | Out-Null; Ok "already running" }
catch {
  $log = Join-Path $be "data\engine.log"
  $engine = Start-Process -FilePath $py -ArgumentList "-m", "uvicorn", "spectra.api.main:app", "--host", "127.0.0.1", "--port", "8765", "--workers", "1" `
    -WorkingDirectory $be -PassThru -WindowStyle Hidden -RedirectStandardError $log -RedirectStandardOutput (Join-Path $be "data\engine.out.log")
  $up = $false
  for ($i = 0; $i -lt 60 -and -not $up; $i++) { try { Invoke-RestMethod "$api/health" -TimeoutSec 2 | Out-Null; $up = $true } catch { Start-Sleep 1 } }
  if (-not $up) { Get-Content $log -Tail 30; throw "engine did not start (log above, full log in backend\data\engine.log)" }
  Ok "started (pid $($engine.Id)), log in backend\data\engine.log"
}
$h = Invoke-RestMethod "$api/health"; $sc = Invoke-RestMethod "$api/api/scenes"
Ok "$($sc.Count) scenes served · engine memory $([math]::Round($h.peak_rss_mb)) MB"

Step "Results (the same numbers as the app's Evaluation page)"
try {
  $rep = Invoke-RestMethod "$api/api/eval/summary.txt" -TimeoutSec 60
  foreach ($line in ($rep -split "`n")) {
    if ($line -match '^\[\d+\]') { Write-Host $line -ForegroundColor Cyan }
    elseif ($line -match '^=+$|SPECTRA  MEASURED') { Write-Host $line -ForegroundColor Green }
    elseif ($line -match '^\s{2,}\S.{0,16}\s{2}[A-Z]' -and $line -notmatch 'truth:|precision:|reduction:|recall:|F1:|specificity:') { Write-Host $line -ForegroundColor White }
    else { Write-Host $line -ForegroundColor Gray }
  }
} catch { Warn "could not read the results from the engine: $($_.Exception.Message)" }

Step "5/6 Live services"
try {
  $t0 = Get-Date
  $r = Invoke-RestMethod "$api/api/chat" -Method Post -ContentType "application/json" -Body '{"message":"what can you do?"}' -TimeoutSec 200
  $s = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
  if ($r.router -eq "llm") { Ok "DeepSeek router answering ($s s, first call can be slow while Modal wakes up)" }
  else { Warn "DeepSeek not reachable: the analyst uses the rule router (same intents, no Hindi)" }
} catch { Warn "chat endpoint failed: $($_.Exception.Message)" }
try { Invoke-RestMethod "$api/api/investigations" -TimeoutSec 15 | Out-Null; Ok "Supabase history reachable" } catch { Warn "Supabase history not reachable; investigations still run, history is not saved" }
if (Test-Path (Join-Path $be "data\methane_eval.json")) { Ok "methane validation results present" } else { Warn "no methane validation yet: run scripts\methane-validation.ps1 (uses MAPL on Modal)" }

Step "6/6 App"
Push-Location $app
try {
  if ($Browser) {
    Write-Host "   Opening http://localhost:5173 (Ctrl+C to stop)" -ForegroundColor Green
    Start-Process "http://localhost:5173"
    npm run dev -- --port 5173 --strictPort
  } else {
    Write-Host "   Starting the desktop app (first start compiles Rust, a few minutes)" -ForegroundColor Green
    npm run tauri dev
  }
} finally {
  Pop-Location
  if ($engine) { Stop-Process -Id $engine.Id -ErrorAction SilentlyContinue; Write-Host "engine stopped" }
}
