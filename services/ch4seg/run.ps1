# Run a Modal entrypoint, retrying when the laptop's network drops for a moment.
# usage: powershell -File services\ch4seg\run.ps1 prep
param([Parameter(Mandatory = $true)][string]$Entry, [int]$Tries = 4)
$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUTF8 = "1"
$modal = Join-Path $PSScriptRoot "..\..\backend\.venv\Scripts\modal.exe"
Push-Location $PSScriptRoot
for ($i = 1; $i -le $Tries; $i++) {
  & $modal run "modal_app.py::$Entry" 2>&1 | Tee-Object -Variable out | Out-Null
  $text = ($out | Out-String)
  if ($text -notmatch "getaddrinfo failed|ConnectionError|Connection reset|timed out") { break }
  Write-Output "network dropped (try $i of $Tries), retrying in 15 s"
  Start-Sleep -Seconds 15
}
$out | Where-Object { "$_" -notmatch "DeprecationError|Python 3.10|Created|Uploaded|Mounted|^\s*$" } | Select-Object -Last 60
Pop-Location
