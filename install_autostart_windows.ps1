param(
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"
$RepoDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$VbsPath = Join-Path $RepoDir "start_silent_background.vbs"
$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "AlphaVN_Telegram_AutoBot.lnk"

if ($Uninstall) {
    if (Test-Path $ShortcutPath) {
        Remove-Item $ShortcutPath -Force
        Write-Host "Da go bo che do tu khoi dong ngam AlphaVN cung Windows." -ForegroundColor Yellow
    } else {
        Write-Host "Khong tim thay shortcut tu khoi dong." -ForegroundColor Gray
    }
    exit 0
}

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = "wscript.exe"
$Shortcut.Arguments = "`"$VbsPath`""
$Shortcut.WorkingDirectory = $RepoDir
$Shortcut.Description = "AlphaVN Telegram + Auto-Trading Bot (Chay ngam 0 cua so + Localhost du phong 8000)"
$Shortcut.Save()

Write-Host "DA CAI DAT THANH CONG!" -ForegroundColor Green
Write-Host "Tu bay gio moi khi bat may Windows, AlphaVN Telegram Bot + Robot 104 Huyen thoai + Web du phong (http://127.0.0.1:8000) se tu chay ngam khong hien cua so den." -ForegroundColor Cyan
