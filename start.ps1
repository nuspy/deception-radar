# Deception Radar - avvio del server e della UI.
#
#   .\start.ps1              avvia il server e apre il browser
#   .\start.ps1 -NoBrowser   avvia il server senza aprire il browser
#   .\start.ps1 -Port 7500   usa un'altra porta
#
# Il primo avvio scarica i modelli (~60 MB) in models\ se mancano.

param(
    [int]$Port = 7340,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"
$Root = $PSScriptRoot
Set-Location $Root

# 1. ambiente virtuale
if (-not (Test-Path ".venv\Scripts\Activate.ps1")) {
    Write-Host "Creo l'ambiente virtuale .venv ..." -ForegroundColor Cyan
    python -m venv .venv
    .\.venv\Scripts\Activate.ps1
    pip install -e .
} else {
    .\.venv\Scripts\Activate.ps1
}

# 2. modelli (solo la prima volta)
$models = Get-ChildItem "models" -Filter "*.task" -ErrorAction SilentlyContinue
if (-not $models -or $models.Count -lt 3) {
    Write-Host "Scarico i modelli in models\ (prima volta, ~60 MB) ..." -ForegroundColor Cyan
    python tools\download_models.py
}

# 3. server
if (-not $NoBrowser) {
    Start-Process "http://127.0.0.1:$Port/"
}
Write-Host "Deception Radar su http://127.0.0.1:$Port/  (Ctrl+C per fermare)" -ForegroundColor Green
python -m radar serve --port $Port
