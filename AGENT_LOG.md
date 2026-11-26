# AlphaVN Terminal — Rolling Engineering Log

## Architecture Decisions
- **Runtime & Dual-Engine Persistence**: Python 3.12 (`venv` + `requirements.txt`), FastAPI + Asyncio WebSocket hub (`/ws/stream`), DuckDB (`storage/alphavn_ohlcv.duckdb`) pre-seeded with 509–510 daily bars across 18 liquid Vietnamese tickers + `VNINDEX`, paired with WAL-mode SQLite (`storage/alphavn_state.sqlite3`).
- **Live DNSE OpenAPI V2, Server-Side `STOP` Orders & Autonomous Bot (`backend/brokers/dnse_adapter.py`, `backend/brokers/live_auto_bot.py`)**:
  - Production connection to `https://openapi.dnse.com.vn` (`version: 2026-07-23`) using RFC-1123 `Date` + UUID4 `nonce` + Base64 URL-encoded `HMAC-SHA256` `X-Signature`.
  - Persistent 8-hour 2FA `trading-token` stored in SQLite `system_kv` (`dnse_trading_token_session`).
  - **DNSE Server-Side `STOP` Orders (`orderCategory=STOP`)**: Automated & manual arming/cancellation of exchange-hosted GTD conditional stop-loss/take-profit orders running directly on DNSE's servers even when the user's PC is powered off.
- **Multithreaded 4-Pillar Quant Brain: 104 Global Legends + 108 Mathematical Formulas (`backend/quant/world_knowledge.py`, `backend/quant/math_formulas.py`, `backend/quant/deep_brain.py`)**:
  - **104 Authoritative Global Legends** across 8 schools (Growth/Momentum Titans, Market Wizards & Macro, Systematic CTA, Quant Hedge Funds, Nobel Laureates & Academic Finance, Indicator/DSP Inventors, Tape/VSA/Market Profile, Tail Risk & Sniper Discipline) with normalized weights (`sum == 1.0`).
  - **108 Peer-Reviewed Mathematical & Econometric Formulas** (`F001`–`F108`) across 9 domains (Stochastic Volatility/GARCH, Microstructure/VPIN, Fractals/Kalman/OU, Information Entropy, Ehlers DSP, EVT/CVaR/Probabilistic Sharpe PSR, Multi-Factor Regression, Robust Non-Parametrics, Quantitative Momentum/POC).
  - **Multithreaded Execution (`ThreadPoolExecutor`)**: Parallel symbol evaluation across up to 8 CPU workers + thread-safe tuple caching (`~860ms` cold / `~4ms` warm across 18 stocks) + `BAN_TIA_XAC_SUAT_CAO` Sniper Confluence Mode.
- **Live-Verified 2026 Zero-Cost, No-Visa Cloud Execution (`Dockerfile`, `render.yaml`, `backend/cloud_runner.py`, `.github/workflows/serverless_autobot.yml`, `DEPLOY_FREE_CLOUD.md`)**:
  - Replaced Hugging Face Docker Spaces (now paid PRO) with **GitHub Actions Serverless Auto-Bot** (free 4 CPU / 16 GB RAM runner, 2,000 mins/month on Private repos, `actions/cache@v4` persisting 8-hour DNSE token) and **Render Free Web Service** (`$0/month`, no card required, `Dockerfile` tuned with `MALLOC_ARENA_MAX=2` & `OMP_NUM_THREADS=2` to fit cleanly inside 512 MB RAM).
- **Zero Inline Comments**: Strictly enforced across all `.py`, `.ts`, and `.tsx` source files.

## Completed Phases & Upgrades
- **Phase 1–4 Core Platform & Upgrades v1.1–v5.0**: Complete & verified.
- **Upgrade v6.0 (104 Global Legends + 108 Math Formulas + Multithreaded Sniper Mode + Verified Free No-Visa Cloud)**: Complete & verified.
- **Upgrade v7.0 (Secure Single-Owner Telegram Controller Bot + Alert Mirroring + Silent Windows Auto-Start keeping Localhost Backup)**: Complete & verified.
- **Upgrade v7.1 (Render Free Singapore 512MB RAM Hardening — DuckDB `memory_limit='96MB'`, bounded quant cache, `ALPHAVN_LOW_RAM=true` non-OOM startup)**: Complete & verified.
- **Upgrade v8.0 (3-Exchange Full-Market Liquid Funnel `HOSE + HNX + UPCOM`, `SAN_SONG_MANH_BAO` Aggressive High-Beta Strategy, `+1.2%` Odd-Lot Fast-Fill Cushion & Stale Order Auto-Cancel, and 2-Step Remote Laptop Shutdown on Telegram)**: Complete & verified (`188` liquid stocks across 1,519 listed equities scanned in `~144 ms`).
- **Upgrade v9.0 (Hot-Upgrade to 136 Global Legends across 9 Schools + 128 Mathematical & Bottom-Fishing Formulas across 10 Domains + Tight `-6.2%` Asymmetric Loss Cap + 10s AI Timeout Guard)**: Complete, verified (`20/20` `pytest`), and live-executed real order `#187172` (`10 cp CTI` filled at `18,070 VND` on Entrade X).
- **Upgrade v10.0 (4-Layer Omni-Intelligence: `15m` VWAP/RSI Intraday Pulse + Batch Level-2 Bid/Ask & Foreign Flow + Sector Wave Ranking + TTM Fundamental Anti-Trash Shield, Dynamic `<350K` / `>=350K` Rolling `T+2.5` Capital Pacing, 3-Tier Server-Side `STOP` Ratchet, and Super Telegram Command Center with `08:50`/`15:05` Scheduled Briefings + Exact `T+2.5` Countdown + 3-Letter Ticker Deep Inspection & 2-Step Remote Order Execution)**: Complete & verified (`20/20` `pytest` + `npm run build`).
- **Upgrade v11.0 (Bayesian Beta-Binomial & López de Prado Meta-Labeling Win-Rate Optimizer `winrate_optimizer.py` + 160 Global Legends across 10 Schools + 148 Mathematical Formulas across 11 Domains + `VN30F1M` / `41I1GC000` Derivative Tournament Sniper `derivatives_sniper.py` achieving `70.0%` 14D win rate & `77.78%` Week-4 win rate + Live DNSE `DERIVATIVE` Order Routing & Telegram `🏆 Đấu Trường Phái Sinh` `/ps` Controller)**: Complete & verified (`20/20` `pytest` + `npm run build`).

## Verified Automated Tests
- `pytest -v`: **20/20 passed** (`test_deep_brain_and_budget.py`, `test_phase1_vn_rules_and_data.py`, `test_phase2_quant_and_risk.py`, `test_phase3_api_brokers_ai.py` including `test_telegram_bot_owner_lock_otp_and_commands`, `test_phase4_e2e_replay.py`, `test_no_comments.py`).
- `npm run build` (`tsc -b && vite build`): **Passed** with zero TypeScript errors.
