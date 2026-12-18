# PostgreSQL/PostGIS sets these to an old PROJ database that breaks rasterio; use the bundled ones
foreach ($v in "PROJ_LIB","PROJ_DATA","GDAL_DATA") { Remove-Item "Env:$v" -ErrorAction SilentlyContinue }
# Run only the local engine (for debugging), e.g. while using `npm run dev` in a browser.
$root = Split-Path -Parent $PSScriptRoot
Push-Location "$root\backend"
.\.venv\Scripts\python.exe -m uvicorn spectra.api.main:app --host 127.0.0.1 --port 8765 --workers 1
Pop-Location
