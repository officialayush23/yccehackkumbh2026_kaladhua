# One-time setup on Windows. Run from the repo root in PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1
# Needs: Python 3.11+ (python.org), Node 20+, Rust (rustup), WebView2 (ships with Windows 11).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

# keep every cache and download on the repo's drive (D:), nothing large on C:
$cache = Join-Path $root "backend\data\.cache"
New-Item -ItemType Directory -Force -Path $cache | Out-Null
$env:PIP_CACHE_DIR = Join-Path $cache "pip"
$env:npm_config_cache = Join-Path $cache "npm"
$env:CARGO_TARGET_DIR = Join-Path $root "app\src-tauri\target"
$env:TEMP = Join-Path $cache "tmp"; $env:TMP = $env:TEMP
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null

Write-Host "== Python engine (backend\.venv)"
Push-Location "$root\backend"
if (-not (Test-Path ".venv")) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Write-Host "Created backend\.env - fill in your keys" }
New-Item -ItemType Directory -Force -Path "data" | Out-Null
.\.venv\Scripts\python.exe -m pytest -q tests
Pop-Location

Write-Host "== Desktop app (app\)"
Push-Location "$root\app"
npm install
if (-not (Test-Path "src-tauri\icons\icon.ico")) { npx tauri icon "..\docs\logo.png" }
Pop-Location

Write-Host ""
Write-Host "Done. Start SPECTRA with:  cd app; npm run tauri dev"
Write-Host "First data: open 'Satellite data' in the app and ingest Sentinel-2 for 'Nagpur city + Ambazari lake'."
