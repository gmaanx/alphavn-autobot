$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

Write-Host "[1/4] Building production frontend bundle..." -ForegroundColor Cyan
Push-Location (Join-Path $RepoRoot "frontend")
npm.cmd ci
npm.cmd run build
Pop-Location

$PyExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$PipExe = Join-Path $RepoRoot ".venv\Scripts\pip.exe"
if (-not (Test-Path $PyExe)) {
    throw "Virtual environment not found at $PyExe. Run start.ps1 once first."
}

Write-Host "[2/4] Ensuring packaging tools (PyInstaller, pystray, pillow)..." -ForegroundColor Cyan
& $PipExe install --quiet pyinstaller pystray pillow

Write-Host "[3/4] Packaging standalone AlphaVN.exe (clean — zero personal secrets/DB)..." -ForegroundColor Cyan
$BuildWork = Join-Path $RepoRoot "build\pyinstaller"
$DistOut = Join-Path $RepoRoot "release\dist"
if (Test-Path $DistOut) { Remove-Item -Recurse -Force $DistOut }

& $PyExe -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --name "AlphaVN" `
    --workpath $BuildWork `
    --distpath $DistOut `
    --add-data "frontend\dist;frontend\dist" `
    --collect-all "lightgbm" `
    --collect-all "duckdb" `
    --collect-all "vnstock" `
    --collect-all "uvicorn" `
    --collect-all "pystray" `
    --hidden-import "keyring.backends.Windows" `
    --hidden-import "backend.main" `
    backend\desktop_launcher.py

Write-Host "[4/4] Creating portable ZIP release archive..." -ForegroundColor Cyan
Copy-Item (Join-Path $RepoRoot "LOCAL_USER_GUIDE.md") (Join-Path $DistOut "AlphaVN\README.md") -Force
$ZipPath = Join-Path $RepoRoot "release\AlphaVN-Windows-Portable.zip"
if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }
Compress-Archive -Path (Join-Path $DistOut "AlphaVN\*") -DestinationPath $ZipPath -CompressionLevel Optimal

Write-Host "Release ready: $ZipPath" -ForegroundColor Green
