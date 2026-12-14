param(
    [switch]$AllowLan,
    [switch]$Dev
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "[AlphaVN] Created default .env from .env.example (Paper mode, 127.0.0.1)" -ForegroundColor Green
}

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Write-Host "[AlphaVN] Creating Python virtual environment..." -ForegroundColor Cyan
    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install --upgrade pip
    .\.venv\Scripts\pip.exe install -r requirements.txt
}

$bindHost = if ($AllowLan) { "0.0.0.0" } else { "127.0.0.1" }
if ($AllowLan) {
    $env:ALPHAVN_ALLOW_LAN = "1"
}

$distIndex = Join-Path $PSScriptRoot "frontend\dist\index.html"
if ((-not $Dev) -and (Test-Path $distIndex)) {
    Write-Host "==========================================================" -ForegroundColor DarkGray
    Write-Host " AlphaVN Terminal — Local Quantitative Engine" -ForegroundColor Green
    Write-Host " Local URL   : http://127.0.0.1:8000" -ForegroundColor Cyan
    if ($AllowLan) {
        $lanIp = (
            Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
            Select-Object -First 1 -ExpandProperty IPAddress
        )
        if ($lanIp) {
            Write-Host " Mobile LAN  : http://$($lanIp):8000" -ForegroundColor Yellow
        }
    }
    Write-Host "==========================================================" -ForegroundColor DarkGray

    $launcherArgs = @("-m", "backend.desktop_launcher", "--port", "8000")
    if ($AllowLan) { $launcherArgs += "--allow-lan" }
    & "$PSScriptRoot\.venv\Scripts\python.exe" @launcherArgs
    exit 0
}

if (-not (Test-Path ".\frontend\node_modules")) {
    Write-Host "[AlphaVN] Installing frontend dependencies..." -ForegroundColor Cyan
    Push-Location ".\frontend"
    npm.cmd install
    Pop-Location
}

Write-Host "==========================================================" -ForegroundColor DarkGray
Write-Host " AlphaVN Terminal — Local Dev Mode" -ForegroundColor Green
Write-Host " Backend API : http://127.0.0.1:8000/api/health" -ForegroundColor Gray
Write-Host " Desktop Web : http://127.0.0.1:5173" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor DarkGray

$backendProc = Start-Process -FilePath "$PSScriptRoot\.venv\Scripts\python.exe" `
    -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", $bindHost, "--port", "8000" `
    -WorkingDirectory $PSScriptRoot `
    -PassThru

$frontendProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev", "--", "--host", $bindHost, "--port", "5173" `
    -WorkingDirectory "$PSScriptRoot\frontend" `
    -PassThru

Start-Sleep -Seconds 3
Start-Process "http://127.0.0.1:5173"

Write-Host "Press Enter to stop AlphaVN Terminal services..." -ForegroundColor DarkGray
[void][System.Console]::ReadLine()

if (-not $frontendProc.HasExited) { Stop-Process -Id $frontendProc.Id -Force -ErrorAction SilentlyContinue }
if (-not $backendProc.HasExited) { Stop-Process -Id $backendProc.Id -Force -ErrorAction SilentlyContinue }
