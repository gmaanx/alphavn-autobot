# AlphaVN Terminal — Local User Guide

AlphaVN runs **100% locally on your own computer** with zero cloud hosting required. All balances, trade history, and models stay on your machine, and API keys are stored in your operating system's native keychain (Windows Credential Manager / macOS Keychain).

## Quick Start (Windows Portable)
1. Download `AlphaVN-Windows-Portable.zip` from **GitHub Releases** and extract it to any folder (e.g. `D:\AlphaVN`).
2. Double-click **`AlphaVN.exe`** (or run `start.bat` from source).
3. Your browser opens automatically to `http://127.0.0.1:8000` (and an **AlphaVN** icon appears in your Windows System Tray).
4. Complete the 30-second **Welcome Setup**:
   - Enter your display name and starting/paper capital — AlphaVN automatically assigns your **Capital Tier** (`Starter <5M`, `Retail 5M–30M`, `Growth 30M–150M`, `Core 150M–1B`, or `High-NAV 1B+`) and dynamic presets.
   - Keep **Anti-Micro-Profit Gate** enabled so the engine concentrates on meaningful moves instead of tiny dust trades.
   - Start immediately in **Paper Mode** (zero broker account needed), or optionally add your own **DNSE Entrade X** API keys (`0% Margin` enforced) and **Gemini / Groq** AI keys inside **Settings -> Broker & AI Keys**.

## Security & Data Storage
- **Local-only by default:** AlphaVN binds strictly to `127.0.0.1` so other devices on public Wi-Fi cannot access your terminal.
- **Persistent AppData:** Packaged releases store databases in `%LOCALAPPDATA%\AlphaVN\` so upgrading to a newer version never erases your trade history or settings.
- **Updates & Diagnostics:** Open **Settings -> System & Safety** to check GitHub Releases for newer versions or export a sanitized diagnostics JSON file (all keys and account numbers are automatically redacted).

## Risk Notice
AlphaVN is a local quantitative analysis and rule-automation tool. Vietnamese equities carry T+2.5 settlement, gap, and market drawdown risks. Always verify your risk limits and review orders carefully before enabling live execution.
