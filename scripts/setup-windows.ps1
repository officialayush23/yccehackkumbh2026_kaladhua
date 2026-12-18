# One-time setup on Windows. Run from the repo root in PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\setup-windows.ps1
# Needs: Python 3.11+ (python.org), Node 20+, Rust (rustup), WebView2 (ships with Windows 11).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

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
