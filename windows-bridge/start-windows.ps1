$ErrorActionPreference = "Stop"

Set-Location $PSScriptRoot

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    Write-Error "uv is not installed. Install uv from https://docs.astral.sh/uv/ and retry."
}

if (-not (Test-Path ".venv")) {
    Write-Host "Creating isolated .venv via uv..." -ForegroundColor Cyan
    uv venv
}

$venvActivate = Join-Path ".venv" "Scripts\Activate.ps1"
. $venvActivate

Write-Host "Installing windows-bridge dependencies..." -ForegroundColor Cyan
uv pip install fastapi uvicorn websockets pydantic pydantic-settings playwright uiautomation pywinauto

Write-Host "Ensuring Chromium browser for Playwright is installed..." -ForegroundColor Cyan
playwright install chromium

if (-not (Test-Path ".env") -and (Test-Path ".env.example")) {
    Copy-Item ".env.example" ".env"
}

Write-Host "Starting AetherOS Windows Bridge..." -ForegroundColor Green
python -m app.main
