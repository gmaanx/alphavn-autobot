# AlphaVN Terminal

Local-first quantitative equities analysis, backtesting, paper simulation, and automated order-routing terminal for the Vietnam stock market (`HOSE / HNX / UPCOM`), paired with optional **DNSE Entrade X (`0% Margin`)** execution and **BYOK AI** news veto.

- Runs **100% locally** on your machine (`127.0.0.1`) — zero cloud hosting required.
- API keys stored securely via native OS keychain (**Windows Credential Manager / macOS Keychain**).
- Adaptive **5-tier Capital Engine** (`Starter <5M` → `High-NAV 1B+`) with **Anti-Micro-Profit Gate** and **Universal Goal Planner**.
- Light & Dark themes with smooth ink-bloom transition and responsive desktop/mobile layout.

---

## Hướng Dẫn Cài Đặt & Sử Dụng Chi Tiết (Tiếng Việt)
Xem đầy đủ từng bước cài đặt trên máy cá nhân, cách lấy khóa DNSE / Gemini / ntfy, hướng dẫn dùng 4 tab và xử lý sự cố tại:
👉 **[LOCAL_USER_GUIDE.md](LOCAL_USER_GUIDE.md)**

---

## Quick Start

### Option 1 — Portable Windows Build (No Python / Node.js Required)
1. Download **`AlphaVN-Windows-Portable.zip`** from **GitHub Releases**.
2. Extract to a folder (e.g. `D:\AlphaVN`) and double-click **`AlphaVN.exe`**.
3. Browser opens to `http://127.0.0.1:8000` with a Windows System Tray icon. Complete the in-app **Welcome Setup** (starts in **Paper Mode** by default).

### Option 2 — Run From Source (Python 3.12+)
```powershell
git clone https://github.com/gmaanx/alphavn-autobot.git
cd alphavn-autobot
.\start.ps1
```
- Single-process local mode (serves pre-built `frontend/dist` on `http://127.0.0.1:8000`): `.\start.ps1`
- Frontend hot-reload dev mode (`8000` + `5173`): `.\start.ps1 -Dev`
- Opt-in LAN access (same home Wi-Fi): `.\start.ps1 -AllowLan`

---

## Building a Clean Release Bundle (Maintainers)
To build a standalone `AlphaVN-Windows-Portable.zip` locally (strictly excluding `.env`, personal databases, and logs):
```powershell
.\packaging\build_local_release.ps1
```
Or push a version tag (`git tag v29.0.0 && git push --tags`) to let GitHub Actions (`.github/workflows/release_local_windows.yml`) build and publish the portable archive automatically.

## Testing
```powershell
.\.venv\Scripts\pytest.exe -q
```
