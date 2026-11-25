$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[AlphaVN] Created default .env from .env.example (LIVE_TRADING_ENABLED=false)" -ForegroundColor Green
}

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "[AlphaVN] Creating Python virtual environment..." -ForegroundColor Cyan
    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --upgrade pip
    .\.venv\Scripts\pip.exe install -r requirements.txt
}

if (-not (Test-Path ".\frontend\node_modules")) {
    Write-Host "[AlphaVN] Installing frontend dependencies..." -ForegroundColor Cyan
    Push-Location ".\frontend"
    npm.cmd install
    Pop-Location
}

$lanIp = (
    Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
    Select-Object -First 1 -ExpandProperty IPAddress
)

Write-Host "==========================================================" -ForegroundColor DarkGray
Write-Host " AlphaVN Terminal — Institutional Vietnam Quant Engine" -ForegroundColor Green
Write-Host " Backend API : http://127.0.0.1:8000/api/health" -ForegroundColor Gray
Write-Host " Desktop Web : http://localhost:5173" -ForegroundColor Cyan
if ($lanIp) {
    Write-Host " Mobile LAN  : http://$($lanIp):5173" -ForegroundColor Yellow
}
Write-Host "==========================================================" -ForegroundColor DarkGray

$backendProc = Start-Process -FilePath "$PSScriptRoot\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000" `
    -WorkingDirectory $PSScriptRoot `
    -PassThru

$frontendProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev" `
    -WorkingDirectory "$PSScriptRoot\frontend" `
    -PassThru

Start-Sleep -Seconds 3
Start-Process "http://localhost:5173"

Write-Host "Press Enter to stop AlphaVN Terminal services..." -ForegroundColor DarkGray
[void][System.Console]::ReadLine()

if (-not $frontendProc.HasExited) { Stop-Process -Id $frontendProc.Id -Force -ErrorAction SilentlyContinue }
if (-not $backendProc.HasExited) { Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue }
