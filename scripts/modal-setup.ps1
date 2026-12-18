# One-time setup of SPECTRA's GPU services on Modal (workspace that already hosts the DeepSeek endpoint).
#   powershell -ExecutionPolicy Bypass -File scripts\modal-setup.ps1
# 1. logs this machine in to Modal (opens the browser once)
# 2. stores the NASA Earthdata token from backend\.env as the Modal secret "earthdata"
# 3. deploys the MAPL-EMIT service (services\mapl\modal_app.py)
# Safe to re-run.
$ErrorActionPreference = "Stop"
$env:PYTHONWARNINGS = "ignore"
$env:PYTHONUTF8 = "1"; $env:PYTHONIOENCODING = "utf-8"  # Modal prints build logs with non-ASCII characters
$root = Split-Path -Parent $PSScriptRoot
$be = Join-Path $root "backend"
$py = Join-Path $be ".venv\Scripts\python.exe"
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit $LASTEXITCODE)" } }

& $py -m pip install -q "modal>=1.0"; Check "modal install"

$ErrorActionPreference = "Continue"
& $py -m modal token info *> $null
$authed = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = "Stop"
if (-not $authed) {
  Write-Host "== logging in to Modal (a browser window opens; use the workspace that hosts the DeepSeek endpoint)"
  & $py -m modal token new; Check "modal login"
}

$line = Get-Content (Join-Path $be ".env") | Where-Object { $_ -match '^(EARTHDATA_TOKEN|EARTH_DATA_TOKEN)=' } | Select-Object -First 1
if (-not $line) { throw "no EARTHDATA_TOKEN in backend\.env" }
$tok = ($line -split '=', 2)[1].Trim().Trim('"')
Write-Host "== storing the Earthdata token as Modal secret 'earthdata'"
& $py -m modal secret create earthdata "EARTHDATA_TOKEN=$tok" --force | Out-Null; Check "secret"
Remove-Variable tok, line

Write-Host "== deploying spectra-mapl"
Push-Location $root
try { & $py -m modal deploy services\mapl\modal_app.py; Check "deploy" } finally { Pop-Location }
Write-Host "Modal services ready. MAPL run:  cd backend; .\.venv\Scripts\python.exe -m scripts.mapl_remote 20260402T045251_2609203_002" -ForegroundColor Green
