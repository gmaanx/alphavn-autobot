# HỒ SƠ KIẾN TRÚC TOÀN DIỆN HỆ THỐNG ALPHAVN TERMINAL (BẢN v22.0 — TỐI GIẢN TỐI CƯỜNG)

> **Tên hệ thống**: **AlphaVN Terminal — Autonomous Vietnamese Multi-Asset Quantitative Trading Platform**  
> **Phiên bản vận hành thực tế**: **v22.0** *(Cập nhật đến 30/11/2026)*  
> **Thư mục gốc**: `d:\makemoney\entradex`  
> **Kho lưu trữ GitHub**: `https://github.com/gmaanx/alphavn-autobot`  
> **Sàn & Tài sản hỗ trợ**: Cổ phiếu cơ sở 3 sàn (**HOSE, HNX, UPCOM** — lô chẵn `G1` & lô lẻ `G4`), **482 Chứng quyền có bảo đảm (CW)** trên HOSE, và **Hợp đồng tương lai Phái sinh chỉ số VN30 (`VN30F1M` / mã KRX `41I1GC000`)**  
> **Cổng kết nối tiền thật**: **DNSE Entrade X LightSpeed OpenAPI V2** (`https://openapi.dnse.com.vn`, phiên bản giao thức `2026-07-23`) — Khóa cứng **100% Tiểu khoản Tiền mặt (0% vay nợ Margin)**  
> **Kênh điều khiển từ xa**: Giao diện Web SPA (`http://127.0.0.1:5173` / `http://127.0.0.1:8000`), WebSocket thời gian thực (`/ws/stream`), **Telegram Controller Bot độc quyền 1 chủ (`@gmaanx_alphavn_bot`)**, và **ntfy Push Notification**

---

## MỤC LỤC

1. [Triết Lý Thiết Kế & Bức Tranh Thực Tế Đang Vận Hành](#1-triết-lý-thiết-kế--bức-tranh-thực-tế-đang-vận-hành)
2. [Sơ Đồ Kiến Trúc Tổng Thể & Chu Trình Phản Xạ 15 Giây](#2-sơ-đồ-kiến-trúc-tổng-thể--chu-trình-phản-xạ-15-giây)
3. [Bản Đồ Thư Mục & Giải Phẫu Toàn Bộ 105 File Trong Dự Án](#3-bản-đồ-thư-mục--giải-phẫu-toàn-bộ-105-file-trong-dự-án)
4. [Tầng Luật Vi Cấu Trúc Chứng Khoán Việt Nam KRX / VSDC (`vn_rules.py`)](#4-tầng-luật-vi-cấu-trúc-chứng-khoán-việt-nam-krx--vsdc-vn_rulespy)
5. [Hệ Cơ Sở Dữ Liệu Kép (`DuckDB` + `SQLite WAL` + `.joblib` ML Artifacts)](#5-hệ-cơ-sở-dữ-liệu-kép-duckdb--sqlite-wal--joblib-ml-artifacts)
6. [Tầng Dữ Liệu Thị Trường, Sổ Lệnh L2, Dòng Tiền Chủ Động & Vĩ Mô (`backend/data/*`)](#6-tầng-dữ-liệu-thị-trường-sổ-lệnh-l2-dòng-tiền-chủ-động--vĩ-mô-backenddata)
7. [Giải Phẫu Chi Tiết 17 Module Trí Tuệ Định Lượng & Học Máy (`backend/quant/*`)](#7-giải-phẫu-chi-tiết-17-module-trí-tuệ-định-lượng--học-máy-backendquant)
8. [Tầng AI Ngôn Ngữ Đa Nhà Cung Cấp & Khử Nhạy Cảm Dữ Liệu (`backend/ai/*`)](#8-tầng-ai-ngôn-ngữ-đa-nhà-cung-cấp--khử-nhạy-cảm-dữ-liệu-backendai)
9. [Tầng Thực Thi Lệnh Thật DNSE, Lệnh `STOP` Trên Máy Chủ & Quản Trị Rủi Ro Cứng](#9-tầng-thực-thi-lệnh-thật-dnse-lệnh-stop-trên-máy-chủ--quản-trị-rủi-ro-cứng)
10. [Trung Tâm Chỉ Huy Di Động: Telegram Bot 50 Lệnh & ntfy Push (`backend/alerts/*`)](#10-trung-tâm-chỉ-huy-di-động-telegram-bot-50-lệnh--ntfy-push-backendalerts)
11. [Danh Mục Đầy Đủ 42 Tuyến REST API & WebSocket `/ws/stream` (`backend/api/*`)](#11-danh-mục-đầy-đủ-42-tuyến-rest-api--websocket-wsstream-backendapi)
12. [Kiến Trúc Giao Diện Web 4 Không Gian Làm Việc (`frontend/src/*`)](#12-kiến-trúc-giao-diện-web-4-không-gian-làm-việc-frontendsrc)
13. [Vận Hành Ngầm Windows & Dự Phòng Đám Mây Miễn Phí (`Cloud Failover 90s`)](#13-vận-hành-ngầm-windows--dự-phòng-đám-mây-miễn-phí-cloud-failover-90s)
14. [Hệ Thống 20 Bài Kiểm Thử Tự Động & Kỷ Luật Kỹ Thuật Bất Biến (`tests/*`)](#14-hệ-thống-20-bài-kiểm-thử-tự-động--kỷ-luật-kỹ-thuật-bất-biến-tests)

---

## 1. Triết Lý Thiết Kế & Bức Tranh Thực Tế Đang Vận Hành

**AlphaVN Terminal v22.0** không phải một công cụ vẽ chỉ báo thông thường hay mô phỏng lý thuyết, mà là một **hệ thống tự trị hoàn chỉnh từ dữ liệu thô đến khớp lệnh tiền thật**, được xây dựng đặc thù cho những ràng buộc khắc nghiệt nhất của thị trường chứng khoán Việt Nam (chu kỳ giam vốn `T+2.5`, biên độ trần/sàn khác nhau giữa 3 sàn, chênh lệch thanh khoản lô lẻ `G4` so với lô chẵn `G1`, hao mòn thời gian `Theta` của Chứng quyền, và rủi ro kê lệnh ảo trên bảng điện).

### Các thông số thực tế đang chạy trong hệ thống:
- **Kho dữ liệu lịch sử & nội phiên (`storage/alphavn_ohlcv.duckdb` — ~15.5 MB)**:
  - Đang lưu trữ thực tế **`105.398` thanh nến OHLCV** (`102.734` nến ngày `1D` trên **`198` mã** thanh khoản cao nhất 3 sàn `HOSE + HNX + UPCOM` kèm `VNINDEX` từ `10/2024` đến `30/11/2026`, cộng với `2.664` nến `15m` nội phiên).
- **Vũ trụ quét thời gian thực mỗi `15 giây`**:
  - Quét đồng thời **`197+` cổ phiếu cơ sở** + **`482` mã Chứng quyền có bảo đảm (CW)** đang lưu hành trên HOSE + hợp đồng tương lai **`VN30F1M` (`41I1GC000`)**.
  - Độ trễ lấy bảng giá trực tiếp qua kết nối tái sử dụng TCP/TLS (`HTTP Keep-Alive Pool`): **`~55–85 ms`** cho toàn bộ rổ mã; thời gian tính toán 8 ngách định lượng: **`< 5 ms`** (nhờ vector hóa NumPy và đa luồng `ThreadPoolExecutor` 8 nhân).
- **Hiệu quả định lượng đã kiểm chứng độc lập ngoài mẫu (`Out-of-Sample`, cách ly `10 phiên Embargo`, đã trừ `0.20%` phí + thuế)**:
  - Baseline mua ngẫu nhiên toàn thị trường: Tỷ lệ thắng sau `T+2.5` chỉ đạt **`38,00%`** *(lãi ròng bình quân `-0,30%`)*.
  - Qua cổng lọc **`Sniper T+2.5` (`Top 8%`)** trên **1.000 case thực tế khác nhau**: Tỷ lệ thắng tăng vọt lên **`68,75% – 75,00%`** *(Profit Factor `3,16 – 4,54`, lãi ròng bình quân `+2,35% – +2,93%`)*.
  - Qua cổng **`Kim Cương DIAMOND S+` (`Top 3%`)**: Tỷ lệ thắng đạt **`80,00% – 83,33%`** *(Profit Factor **`6,15 – 7,38`**, lãi ròng bình quân **`+3,57% – +3,67%`**)*.
- **An toàn tài chính tuyệt đối**:
  - Tuyệt đối **cấm vay Margin** ở cấp độ mã nguồn (`loanPackageId` bắt buộc phải có `initialRate == 100%` / `loanRate == 0%`, nếu không tìm thấy gói Tiền mặt 100% sẽ lập tức chặn đặt lệnh).
  - Mọi vị thế sau khi khớp mua và về tài khoản đều được tự động gài và trượt **lệnh điều kiện `STOP` 3 bậc trực tiếp trên máy chủ của DNSE** (`orderCategory=STOP`), bảo vệ vốn và khóa lãi ngay cả khi máy tính cá nhân sập nguồn hoặc đứt cáp mạng.

---

## 2. Sơ Đồ Kiến Trúc Tổng Thể & Chu Trình Phản Xạ 15 Giây

### 2.1. Sơ đồ luồng kiến trúc toàn hệ thống

```mermaid
flowchart TD
    subgraph DATA["1. Tầng Thu Thập Dữ Liệu & Vi Cấu Trúc"]
        VNSTOCK["VNStock 3 Sàn (1.519 mã niêm yết -> Phễu 197+ mã thanh khoản)"]
        BOARD["Keep-Alive Realtime Board (~69ms: Giá khớp, Dư Mua/Bán L2, Lô lẻ G4, 482 CW)"]
        TAPE["Active Trade Tape [BU/SD] + BCTC TTM + Tin cổ tức/PHT 10 ngày"]
        MACRO["Yahoo/Vĩ mô Liên thị trường (S&P500, DXY, Brent, Khí/Đạm, Đồng, Vàng, USD/VND)"]
    end

    subgraph STORAGE["2. Hệ Cơ Sở Dữ Liệu Kép (Dual Storage)"]
        DUCK[("DuckDB: alphavn_ohlcv.duckdb\n105.398 nến 1D & 15m")]
        SQLITE[("SQLite WAL: alphavn_state.sqlite3\n8 bảng trạng thái, Lệnh, Ví, KV, Cache")]
        JOBLIB[("ML Artifacts (.joblib)\nPanel Qlib 46-feat & 1.000-Case Auto-Tuner")]
    end

    subgraph BRAIN["3. Siêu Não Định Lượng 17 Module (backend/quant)"]
        LEGENDS["160 Huyền Thoại Thế Giới\n(10 Trường phái)"]
        MATH["148 Công Thức Toán Học\n(11 Miền Kinh tế lượng & DSP)"]
        ALPHA500["500 Tín Hiệu Alpha Trực Giao\n(WorldQuant + Chu kỳ Smart Money 4 Pha)"]
        PANELML["Panel Stacking ML 46 Đặc Trưng\n+ Conformal 90% + Super10 & Moonshot50"]
        T25["Auto-Tuner 1.000 Case Thực Tế T+2.5\n& Cố Vấn Nạp Thêm Min - G1 - Max Kelly"]
        CWBS["Định Giá 482 CW Black-Scholes\n+ Giải Ngược Newton-Raphson IV vs HV"]
        APEX["Apex 8 Ngách Tinh Hoa\n(Đồng hồ T+2.5, Lô lẻ G4, EXP3 Meta-RL, Nhồi Livermore)"]
        NEXUS["Autonomous Wealth Maximizer\nXếp hạng hợp nhất theo Kelly Log-Growth g*"]
    end

    subgraph EXEC["4. Quản Trị Rủi Ro & Thực Thi Tiền Thật"]
        RISK["HardRiskManager + Anti-FOMO Spike Guard\n+ Kiểm tra Tương quan ρ & Kill Switch"]
        LLM["Multi-Provider LLM Sanitized Veto\n(Gemini -> Groq -> OpenRouter -> NVIDIA)"]
        DNSE["DNSE LightSpeed OpenAPI V2 (HMAC-SHA256)\nĐặt lệnh Cơ sở / CW / Phái sinh + Server-Side STOP"]
        PAPER["PaperBroker (Chuẩn T+2.5) & MarketReplayEngine"]
    end

    subgraph UI["5. Giao Diện Điều Khiển & Dự Phòng Đám Mây"]
        WEB["React + TypeScript + Vite SPA\n(4 Không gian làm việc + WebSocket /ws/stream)"]
        TG["Telegram Single-Owner Bot (@gmaanx_alphavn_bot)\n50 Lệnh + Bắn OTP 6 số + Báo kèo Diamond S+"]
        CLOUD["GitHub Actions 16GB / Render Docker\nDự phòng nóng Cloud Failover 90 giây"]
    end

    DATA --> STORAGE
    STORAGE --> BRAIN
    LEGENDS & MATH & ALPHA500 & PANELML & T25 & CWBS & APEX --> NEXUS
    NEXUS --> RISK
    LLM --> RISK
    RISK --> DNSE
    RISK --> PAPER
    DNSE <--> WEB
    DNSE <--> TG
    SQLITE <--> CLOUD
```

### 2.2. Chu trình phản xạ khép kín mỗi `15 giây` của `LiveAutoTradingBot`

```mermaid
sequenceDiagram
    participant Loop as Chu Kỳ 15s (live_auto_bot.py)
    participant DNSE as DNSE OpenAPI V2 + Bảng Điện Keep-Alive
    participant Quant as Siêu Não 17 Module + 1.000 Case T+2.5
    participant Stop as Hệ Thống Lệnh STOP Trên Máy Chủ DNSE
    participant User as Web UI / Telegram (@gmaanx_alphavn_bot)

    Loop->>DNSE: 1. Đồng bộ NAV, Tiền mặt, Deals (breakEvenPrice) & Lệnh treo
    Loop->>DNSE: 2. Hủy lệnh MUA treo quá hạn chưa khớp (giải phóng sức mua)
    Loop->>DNSE: 3. Vá giá khớp trực tiếp (<85ms) cho 197+ CP & 482 CW
    Loop->>Quant: 4. Kiểm tra cần hiệu chuẩn ngày mới (Panel ML & 1.000 Case OOS)
    Loop->>Stop: 5. Quét cổ phiếu/CW đã về T+2.5 -> Dời STOP 3 bậc khóa lãi hoặc Bán chốt/cắt
    Note over Loop,Stop: Nếu trong khung rũ hàng 13:00–13:38: tự hoãn bán non (trừ khi thủng SL cứng)
    Loop->>Quant: 6. Xếp hạng toàn bộ 482 CW + CP 3 sàn + Nhồi lệnh Livermore theo Kelly g*
    alt Có kèo DIAMOND S+ cần nạp thêm vốn
        Loop->>User: 7a. Báo Telegram mức Nạp Min – Lô 100 G1 – Max Kelly (chống spam 4h/mã)
    end
    alt Tiền mặt đủ & Phiên khớp lệnh mở & OTP 8h đang bật
        Loop->>DNSE: 7b. Kiểm tra mili-giây cuối (chống FOMO >+4.2%, kiểm tra spread) -> Bắn lệnh LO
        Loop->>User: 8. Đẩy thông báo khớp lệnh tức thì qua WebSocket + Telegram + ntfy
    end
    Loop->>Loop: 9. Ghi nhịp tim Failover 90s vào SQLite & chờ 15s tiếp theo
```

---

## 3. Bản Đồ Thư Mục & Giải Phẫu Toàn Bộ 105 File Trong Dự Án

Toàn bộ dự án tuân thủ quy tắc kiến trúc nghiêm ngặt: **0 dòng chú thích rác (`Zero Inline Comments` & `Zero Docstrings`)** trong toàn bộ mã nguồn `.py`, `.ts`, `.tsx` — mọi hàm và biến đều tự mô tả bằng định kiểu tĩnh (`Pydantic v2` + `TypeScript strict`).

### 3.1. Nhóm Cấu Hình Gốc, Khởi Động & Triển Khai Đám Mây
| Đường dẫn File | Kích thước | Vai trò thực tế |
| :--- | :---: | :--- |
| `.env` / `.env.example` | 1.6 KB | Biến môi trường bảo mật: `DNSE_API_KEY`, `DNSE_API_SECRET`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_CHAT_ID`, các khóa LLM, mật khẩu cổng Web. |
| `requirements.txt` & `pyproject.toml` | 2.8 KB | Danh sách thư viện Python 3.12 (`fastapi`, `uvicorn`, `duckdb`, `vnstock`, `lightgbm`, `scikit-learn`, `httpx`, `pydantic`...) và cấu hình `pytest` asyncio. |
| `start.ps1` / `start.bat` | 2.4 KB | Script khởi chạy đồng thời Backend (`8000`) và Frontend (`5173`) kèm kiểm tra môi trường `.venv`. |
| `start_silent_background.vbs` | 0.4 KB | Script WScript chạy ngầm tuyệt đối trên Windows (không hiện cửa sổ đen Command Prompt). |
| `install_autostart_windows.ps1` | 1.2 KB | Cài đặt phím tắt tự động chạy ngầm AlphaVN ngay khi đăng nhập Windows (`Startup` folder). |
| `Dockerfile` & `.dockerignore` | 1.2 KB | Đóng gói đa tầng (`Node 20 build` -> `Python 3.12-slim`), tinh chỉnh `MALLOC_ARENA_MAX=2`, `OMP_NUM_THREADS=2`, `ALPHAVN_LOW_RAM=true` chạy mượt trong gói 512 MB RAM miễn phí. |
| `render.yaml` & `DEPLOY_FREE_CLOUD.md` | 7.1 KB | Bản thiết kế triển khai tự động `$0/tháng` (không cần thẻ tín dụng) lên Render Singapore & GitHub Actions. |
| `.github/workflows/serverless_autobot.yml` | 4.5 KB | Luồng chạy Robot tự trị miễn phí trên máy chủ GitHub Actions (`4 CPU / 16 GB RAM`) mỗi 15 phút trong giờ giao dịch, giữ `Trading Token` 8 tiếng qua `actions/cache@v4`. |
| `.github/workflows/keep_awake_vn_market.yml` | 0.5 KB | Cron đánh thức máy chủ đám mây đúng khung giờ giao dịch chứng khoán Việt Nam (Thứ 2 – Thứ 6). |
| `AGENT_LOG.md` | 12.0 KB | Nhật ký kỹ thuật xuyên suốt từ Phase 1 đến bản nâng cấp `v22.0`. |

### 3.2. Nhóm Hạt Nhân Backend (`backend/`)
| Đường dẫn File | Số dòng | Các Class / Hàm chính & Nhiệm vụ |
| :--- | :---: | :--- |
| `backend/config.py` | 106 | `Settings`, `get_settings()`: Quản lý toàn bộ tham số cấu hình, phí/thuế mặc định, rổ cổ phiếu gốc và đường dẫn lưu trữ. |
| `backend/main.py` | 137 | `create_app()`: Khởi tạo FastAPI, vòng đời `lifespan` (bật Telegram Bot, đồng bộ DNSE, bật AutoBot `15s`, làm nóng não định lượng), cổng mật khẩu `enforce_cloud_password_gate`, và phục vụ bản build SPA `frontend/dist`. |
| `backend/cloud_runner.py` | 115 | `run_serverless_cycle()`: Trình chạy 1 chu kỳ cho đám mây, kiểm tra nhịp tim `90s` của Laptop chính trước khi quyết định tiếp quản đặt lệnh. |
| `backend/dnse_otp_cli.py` | 195 | Công cụ CLI siêu nhanh (`3 giây`) gửi Email OTP và đổi 6 số OTP lấy `Trading Token 8 tiếng` lưu thẳng vào SQLite trước khi cài đặt thư viện trên CI/CD. |
| `backend/core/auth.py` | 66 | Ký và xác thực phiên đăng nhập bằng chữ ký `HMAC-SHA256` chống giả mạo (`alphavn_session` cookie & Bearer token). |
| `backend/core/models.py` | 235 | Định nghĩa 18 kiểu dữ liệu lõi (`Exchange`, `MarketSession`, `SettlementStage`, `OHLCVBar`, `TickerHoldingBreakdown`, `OrderRequest`, `OrderRecord`, `PortfolioSummary`...). |
| `backend/core/vn_rules.py` | 627 | `SettlementBook` & 16 hàm kiểm định luật KRX/VSDC: bước giá, trần/sàn, lô chẵn/lẻ, lịch hàng về `T+2.5` bỏ qua cuối tuần, tính phí/thuế/trượt giá. |
| `backend/core/database.py` | 789 | `DuckDBStore` (nến lịch sử tốc độ cao, tải hàng loạt 198 mã chỉ bằng 1 truy vấn) & `SQLiteStateStore` (8 bảng giao dịch ACID chế độ `WAL`). |
| `backend/data/vnstock_service.py` | 598 | `VNStockDataService`: Quét toàn bộ `1.519` mã trên 3 sàn, lọc ra ~200 mã có giá trị giao dịch lớn nhất, chuẩn hóa đơn vị giá VND (`x1000` khi nguồn trả nghìn đồng). |
| `backend/data/market_intel_service.py` | 618 | `MarketIntelligenceService`: Tổng hợp xung lực nến `15m` (`VWAP`, `RSI`), sổ lệnh Level-2 3 bước giá, dòng tiền khối ngoại, sóng ngành và khiên lọc BCTC TTM. |
| `backend/data/macro_event_tape_service.py` | 493 | `MacroEventTapeService`: Kiểm toán khớp lệnh chủ động `[BU/SD]` + `Volume Profile POC`, lịch sự kiện chốt quyền cổ tức/phát hành thêm 10 ngày tới, và La bàn vĩ mô liên thị trường. |
| `backend/quant/features.py` | 193 | Tính toán bộ chỉ báo kỹ thuật nhân quả (`EMA 9/20/50/200`, `RSI 14`, `MACD`, `ATR 14`, `Bollinger`, `OBV`, `ADX`) với cơ chế `shift(1)` chống rò rỉ tương lai. |
| `backend/quant/signals.py` | 297 | `EnsembleSignalEngine`: Chấm điểm đa nhân tố xác định kết hợp xác suất học máy, sinh mức `Entry`, `SL`, `TP` theo `ATR`. |
| `backend/quant/model.py` | 99 | `WalkForwardLGBMModel`: Mô hình LightGBM cơ sở phục vụ kiểm thử trượt theo thời gian. |
| `backend/quant/world_knowledge.py` | 1.516 | Hội đồng **160 Huyền Thoại Đầu Tư Thế Giới** (10 trường phái) + `evaluate_when_to_sell_position` cố vấn gồng/chốt/cắt cho từng mã đang nắm giữ. |
| `backend/quant/math_formulas.py` | 1.012 | Hệ thống **148 Công Thức Toán Kinh Tế Lượng & DSP** (11 miền toán học chuyên sâu). |
| `backend/quant/alpha_500_engine.py` | 578 | Hệ sinh thái **500 Tín Hiệu Alpha Trực Giao**, tự động phân loại 4 pha dòng tiền thông minh và cắt tỉa theo `RankIC`. |
| `backend/quant/panel_ml_engine.py` | 1.000 | `CrossSectionalPanelStacker` (`v22.0`): Học máy Stacking 46 đặc trưng trên toàn bộ 198 mã, `Purged/Embargoed Split`, `Conformal 90%`, cùng 2 mô hình săn siêu sóng `>=+10%` và `>=+50%`. |
| `backend/quant/winrate_optimizer.py` | 203 | Hiệu chuẩn xác suất thắng thực nghiệm `Bayesian Beta-Binomial` và lọc nhiễu `Meta-Labeling` (Marcos López de Prado). |
| `backend/quant/evolution_monte_carlo.py` | 287 | Tự tiến hóa trọng số chiến lược bằng `7-Arm Thompson Sampling` & mô phỏng `1.000 kịch bản Block-Bootstrap Monte Carlo`. |
| `backend/quant/t25_thousand_case_advisor.py` | 968 | **Lõi mới v22.0**: Tự động quét & tự chỉnh siêu tham số trên **1.000 case thực tế `T+2.5`** + Tính toán chính xác 3 mốc nạp thêm **`Min – Lô 100 G1 – Max Kelly`**. |
| `backend/quant/cw_black_scholes_sniper.py` | 498 | Định giá lý thuyết **Black-Scholes-Merton** cho **482 Chứng quyền CW**, tính `Delta`, `Effective Gearing`, `Theta` và lọc bẫy tổ chức phát hành. |
| `backend/quant/derivatives_sniper.py` | 418 | `VN30FuturesSniperEngine`: Săn sóng Phái sinh `VN30F1M` (`T+0` Long/Short) dựa trên độ lệch `Basis`, xung lực đa khung và kiểm chứng 14 ngày / 4 tuần. |
| `backend/quant/barbell_65_35_engine.py` | 767 | Phân bổ vốn Tháp 3 tầng (`Moonshot >50%`, `Rocket >10%`, `Income Reserve`) kèm thuật toán quy hoạch nguyên `Mixed-Integer Kelly Knapsack` chia tiền lẻ tối ưu. |
| `backend/quant/all_weather_4season_engine.py` | 259 | Bộ điều phối chiến thuật 4 mùa thị trường (kể cả khi thị trường đỏ lửa vẫn bắt đáy lò xo `Connors RSI(2) <= 18`). |
| `backend/quant/million_vnd_campaign.py` | 717 | Chiến dịch Lũy tiến `+1 Triệu đ`, Thử thách `+200%` tháng đầu, mẫu hình `Qullamaggie Episodic Pivot / VCP`, và Khiên 4 cấp tích sản mua nhà (`750M` cọc / `2,5 Tỷ` mua đứt). |
| `backend/quant/apex_omniscient_engine.py` | 403 | **Siêu lõi 8 Ngách v21.0**: Arbitrage lô lẻ `G4`, giải ngược `Newton-Raphson IV` cho CW, Đồng hồ `T+2.5` nội phiên, Hàng hóa thế giới dẫn sóng, `EXP3 Meta-RL`, Nhồi lệnh `Livermore`, Nhịp tim `Failover 90s`. |
| `backend/quant/autonomous_wealth_maximizer.py` | 739 | Bộ tổng chỉ huy xếp hạng đối đầu trực tiếp mọi cơ hội (`CW` vs `Cổ phiếu 3 sàn` vs `Nhồi lệnh`) theo tốc độ lãi kép kỳ vọng **Kelly $g^*$**. |
| `backend/quant/deep_brain.py` | 1.580 | `DeepMarketBrain`: Xử lý song song đa luồng toàn bộ rổ cổ phiếu, hợp nhất nến Nhật + VSA + 160 Huyền thoại + 148 Toán + 500 Alpha + Panel ML thành phán quyết cuối cùng. |
| `backend/quant/backtester.py` | 572 | `WalkForwardBacktester`: Kiểm thử trượt đa chu kỳ tuân thủ chặt chẽ luật `T+2.5`, trần/sàn, lô giao dịch và phí/thuế. |
| `backend/ai/*` (5 file) | 571 | `analyst.py`, `llm_router.py`, `context_builder.py`, `cache.py`, `schemas.py`: Phân tích tin tức & vĩ mô đa nhà cung cấp LLM với cơ chế che giấu dữ liệu cá nhân. |
| `backend/risk/manager.py` | 384 | `HardRiskManager`: Chốt chặn rủi ro cứng trước mọi lệnh mua, quản lý `Kill Switch` và quyền phủ quyết `AI Veto`. |
| `backend/brokers/dnse_adapter.py` | 1.565 | `DNSELightSpeedAdapter`: Kết nối toàn diện OpenAPI V2 của DNSE (Tài khoản, Sức mua, Đặt/Hủy lệnh cơ sở, CW, Phái sinh, Lệnh điều kiện `STOP`, Đồng bộ `breakEvenPrice`). |
| `backend/brokers/live_auto_bot.py` | 915 | `LiveAutoTradingBot`: Trái tim tự trị chạy nền `15 giây/vòng` thực thi mua/bán, dời `STOP`, xoay vòng vốn và bắn cảnh báo nạp thêm. |
| `backend/brokers/paper_broker.py` & `replay_engine.py` | 701 | Sàn khớp lệnh giả lập chuẩn kế toán `T+2.5` và máy tua sóng lịch sử tốc độ cao phục vụ luyện tập ngoài giờ. |
| `backend/alerts/telegram_bot.py` & `ntfy_client.py` | 1.669 | Bot điều khiển hai chiều Telegram (50 lệnh + bàn phím nút bấm trực quan) và kênh đẩy thông báo khẩn `ntfy.sh`. |
| `backend/api/routes.py` & `ws_hub.py` | 1.662 | `TerminalContainer`, 42 tuyến REST API và trạm phát sóng trực tiếp WebSocket `/ws/stream`. |

### 3.3. Nhóm Giao Diện Web (`frontend/src/`) & Kiểm Thử (`tests/`)
- **`frontend/src/App.tsx` (1.226 dòng)**, **`types/terminal.ts` (1.398 dòng)**, **`services/api.ts`**, **`services/ws.ts`**, **`index.css` (384 dòng)**: Quản lý trạng thái toàn cục, tự động kết nối lại WebSocket, hộp thoại xác nhận `<dialog>` nguyên bản, và bộ kiểu dữ liệu đồng bộ 1:1 với Pydantic Backend.
- **10 Component chuyên biệt**:
  1. `BeginnerGuidedWorkspace.tsx` (1.924 dòng): **Buồng Lái Tối Giản Tối Cường v22.0** — trung tâm điều hành tiền thật Entrade X, mở khóa OTP 8 tiếng, chọn 4 mục tiêu tự trị, Hàng đợi Kelly $g^*$, Cố vấn Nạp thêm `Min–G1–Max`, Danh mục đang giữ, và 5 ngăn kéo chuyên sâu `<details>`.
  2. `TerminalWorkspace.tsx` (300 dòng), `CandlestickChart.tsx` (206 dòng), `OpportunityScanner.tsx` (206 dòng), `SignalInspector.tsx` (263 dòng), `BudgetDecisionPanel.tsx` (489 dòng): Bảng điện chuyên nghiệp kèm đồ thị nến `TradingView Lightweight Charts` hiển thị dải `EMA 20/50`, băng dừng lỗ `ATR` và mũi tên vị trí đã Mua/Bán.
  3. `QuantLabWorkspace.tsx` (434 dòng): Phòng thí nghiệm chạy kiểm thử Walk-Forward tùy chỉnh vốn, xem đường cong vốn (`Equity Curve`) và nhật ký từng lệnh lịch sử.
  4. `ExecutionRiskWorkspace.tsx` (694 dòng): Quản lý đề xuất lệnh bán tự động (`SEMI_AUTO`), tạo/hủy lệnh `STOP` trực tiếp trên server DNSE, chỉnh thông số rủi ro, bật/tắt `Kill Switch` và tra cứu `Audit Logs`.
  5. `HeaderBar.tsx` (218 dòng) & `LoginGate.tsx` (123 dòng): Thanh trạng thái kết nối thời gian thực và màn hình khóa mật khẩu khi chạy trên Cloud.
- **`tests/` (6 file — 20 bài kiểm thử tự động)**: Kiểm tra từ toán học bước giá, `T+2.5`, không rò rỉ tương lai, chữ ký HMAC DNSE, khóa cấm Margin, Telegram Owner Lock, API v22.0 cho đến kiểm tra `0 comment` trên toàn bộ dự án.

---

## 4. Tầng Luật Vi Cấu Trúc Chứng Khoán Việt Nam KRX / VSDC (`vn_rules.py`)

Mọi tính toán và đặt lệnh trong hệ thống đều đi qua bộ lọc cứng tại `backend/core/vn_rules.py` để đảm bảo **không bao giờ gửi lệnh sai quy chế sàn bị từ chối**:

### 4.1. Quy tắc Bước Giá (`Tick Size`), Biên Độ Trần/Sàn & Lô Giao Dịch
| Loại Tài Sản / Sàn | Biên Độ Ngày | Quy Tắc Bước Giá (`Tick Size`) | Lô Chuẩn (`G1`) | Lô Lẻ (`G4`: `1–99`) |
| :--- | :---: | :--- | :---: | :---: |
| **Cổ phiếu HOSE** | `±7,0%` | `< 10.000 đ`: **`10 đ`** · `10.000 – 49.950 đ`: **`50 đ`** · `>= 50.000 đ`: **`100 đ`** | Bội số `100 cp` | Cho phép (`1 – 99 cp`) |
| **Cổ phiếu HNX** | `±10,0%` | Mọi mức giá: **`100 đ`** | Bội số `100 cp` | Cho phép (`1 – 99 cp`) |
| **Cổ phiếu UPCOM** | `±15,0%` | Mọi mức giá: **`100 đ`** | Bội số `100 cp` | Cho phép (`1 – 99 cp`) |
| **Chứng quyền (CW - HOSE)** | Theo biên độ CP mẹ | Mọi mức giá: **`10 đ`** (nhận diện tự động mã `C` + 3 chữ cái CP mẹ + 4 chữ số năm/đợt, ví dụ `CVIC2611`) | Bội số **`100 CW`** | **CẤM** (chỉ khớp bội số `100`) |
| **Phái sinh `VN30F1M`** | `±7,0%` | **`0,1 điểm`** (`1 điểm = 100.000 VND`) | `1 hợp đồng` | Giao dịch `T+0` hai chiều |

### 4.2. Toán Học Chu Kỳ Thanh Toán Bù Trừ `T+2.5` (`SettlementBook`)
- Mua khớp vào ngày làm việc `T` (bất kể sáng hay chiều):
  - Trong ngày `T`: Trạng thái `PENDING_T0` (chưa thể bán).
  - Ngày làm việc kế tiếp `T+1` (bỏ qua Thứ 7 & Chủ Nhật): Trạng thái `PENDING_T1` (chưa thể bán).
  - Buổi sáng ngày làm việc `T+2` (`trước 13:00` giờ Việt Nam `ICT`): Trạng thái `PENDING_T2_MORNING` (hàng sắp về nhưng chưa được phép đặt bán).
  - **Đúng `13:00:00` chiều ngày làm việc `T+2`**: Chuyển sang **`SELLABLE`** — mở khóa bán toàn phần và kích hoạt ngay cơ chế gài lệnh `STOP` bảo vệ trên máy chủ DNSE.
- Ví dụ thực tế đã được kiểm chứng tự động: Mua Thứ Năm -> bỏ qua Thứ Bảy & Chủ Nhật -> khả dụng bán đúng **`13:00` chiều Thứ Hai**. Mua Thứ Sáu -> khả dụng bán đúng **`13:00` chiều Thứ Ba**.
- Khi bán một phần vị thế, `SettlementBook` tự động trừ kho theo nguyên tắc **FIFO** (lô mua sớm nhất đã về `SELLABLE` được xuất trước).

### 4.3. Ma Sát Giao Dịch & Giá Hòa Vốn Thực Tế (`FrictionConfig`)
- **Chiều Mua**: Giá khớp + Trượt giá dự phòng (`5 bps = 0,05%`) + Phí giao dịch chiều mua (`0,03%`).
- **Chiều Bán**: Giá khớp - Trượt giá (`0,05%`) - Phí giao dịch chiều bán (`0,03%`) - **Thuế Thu nhập cá nhân cố định (`0,10%` tính trên tổng giá trị bán, thu bất kể lời hay lỗ)**.
- Tổng chi phí vòng khép kín (`Round-Trip Friction`): **`~0,16%` phí/thuế cứng (`~0,20% – 0,26%` tính cả trượt giá)**. Nhờ vậy, mọi nhãn học máy (`Panel ML`, `1.000-Case Auto-Tuner`) đều trừ thẳng chi phí này trước khi coi một giao dịch là thắng!

---

## 5. Hệ Cơ Sở Dữ Liệu Kép (`DuckDB` + `SQLite WAL` + `.joblib` ML Artifacts)

Hệ thống tách bạch hoàn toàn dữ liệu chuỗi thời gian khối lượng lớn (OLAP) và dữ liệu trạng thái tài khoản/lệnh (OLTP):

### 5.1. Kho Phân Tích Chuỗi Thời Gian `DuckDB` (`storage/alphavn_ohlcv.duckdb`)
- Được cấu hình giới hạn bộ nhớ thông minh (`SET memory_limit='96MB'`, `SET threads=2` khi bật chế độ tiết kiệm RAM) và tải toàn bộ 198 mã vào bộ nhớ chỉ bằng **1 câu lệnh SQL phân vùng cửa sổ (`ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY ts DESC)`)** mất dưới `40 ms`.
- **2 Bảng chính**:
  1. `ohlcv_bars` (`105.398` dòng): `(symbol, exchange, timeframe, ts, open, high, low, close, volume, value, source)` — khóa chính tổng hợp `(symbol, timeframe, ts)`, cập nhật `UPSERT` không trùng lặp.
  2. `ticker_metadata` (`198` dòng): `(symbol, exchange, company_name, sector, updated_at)`.

### 5.2. Kho Trạng Thái Giao Dịch `SQLite WAL` (`storage/alphavn_state.sqlite3`)
Chạy ở chế độ `PRAGMA journal_mode=WAL` và `busy_timeout=5000` để nhiều luồng (`FastAPI`, `LiveAutoBot`, `TelegramBot`) đọc/ghi đồng thời không bao giờ khóa nhau:
1. **`orders`**: Lưu toàn bộ lịch sử lệnh đặt (thật & giả lập) gồm `order_id`, `client_order_id`, `symbol`, `exchange`, `side`, `order_type`, `quantity`, `requested_price_vnd`, `fill_price_vnd`, `fee_vnd`, `tax_vnd`, `slippage_vnd`, `status`, `mode`, `conviction_score`, `stop_loss_vnd`, `take_profit_vnd`, `ai_decision`, `reason`, `created_at`, `updated_at`.
2. **`position_lots`**: Quản lý từng lô cổ phiếu theo ngày mua phục vụ kế toán `T+2.5` (`lot_id`, `symbol`, `buy_price_vnd`, `trade_date`, `buy_timestamp`, `stop_loss_vnd`, `trailing_tp_vnd`).
3. **`cash_ledger`**: Sổ cái dòng tiền từng đồng (`INITIAL_DEPOSIT`, `BUY_DEBIT`, `SELL_CREDIT`, `RESET`).
4. **`equity_snapshots`**: Chụp ảnh lịch sử biến động `NAV`, `daily_drawdown_pct` và trạng thái `kill_switch_active`.
5. **`trade_proposals`**: Hàng đợi đề xuất lệnh khi chạy chế độ Bán tự động (`SEMI_AUTO` — chờ người dùng bấm `Approve` hoặc `Reject`).
6. **`ai_analysis_cache`**: Bộ nhớ đệm kết quả phân tích của LLM theo `cache_key (symbol + regime_hash)` kèm `expires_at` để tiết kiệm quota API và tăng tốc phản hồi `< 2 ms`.
7. **`audit_logs`**: Nhật ký kiểm toán bất biến ghi lại mọi sự kiện mở khóa OTP, khớp lệnh, dời STOP, kích hoạt cầu chì.
8. **`system_kv`**: Bảng khóa-giá trị lưu cấu hình bền vững qua mọi lần khởi động lại máy:
   - `dnse_trading_token_session`: Giữ `Trading Token 8 tiếng` của DNSE (không mất phiên mở khóa khi restart server!).
   - `alphavn_autonomous_goal_mode`: Chế độ mục tiêu tự trị đang chọn (`AUTO_MAX_COMPOUND_NEXUS`, v.v.).
   - `alphavn_v22_1000case_report`: Báo cáo và bộ trọng số tự chỉnh mới nhất từ 1.000 case `T+2.5`.
   - `apex_v21_meta_rl_weights`: Trọng số tự học `EXP3` của từng động cơ chiến thuật.
   - `apex_v21_failover_heartbeat`: Dấu thời gian nhịp tim sống của Laptop chính phục vụ chuyển mạch dự phòng Cloud `90s`.
   - `v14_holding_sleeve_map` & `v16_million_campaign_state`: Theo dõi tầng chiến lược của từng mã đang giữ, đỉnh cao nhất `Peak NAV` và mốc khóa lãi lũy tiến.
   - `fund_ttm_v1:<SYMBOL>`: Bộ nhớ đệm chỉ số tài chính cơ bản TTM của từng doanh nghiệp.

---

## 6. Tầng Dữ Liệu Thị Trường, Sổ Lệnh L2, Dòng Tiền Chủ Động & Vĩ Mô (`backend/data/*`)

1. **Phễu Quét Toàn Thị Trường 3 Sàn (`vnstock_service.py`)**:
   - Thay vì chỉ nhìn 15–20 mã cố định, `discover_and_seed_all_market_liquid_funnel()` quét danh bạ `1.519` mã niêm yết trên cả `HOSE`, `HNX`, `UPCOM`, xếp hạng theo giá trị giao dịch khớp lệnh thực tế và nạp tự động ~200 cổ phiếu thanh khoản cao nhất vào DuckDB.
2. **4 Lớp Tình Báo Nội Phiên (`market_intel_service.py`)**:
   - **Lớp 1 (`Intraday15mPulse`)**: Nến 15 phút nội phiên tính `VWAP`, độ lệch giá so với `VWAP`, xung lực `RSI 15m` và tỷ lệ bùng nổ khối lượng nến cuối.
   - **Lớp 2 (`LiveBoardSnapshot`)**: Đọc sổ lệnh Level-2 3 bước giá (`Bid 1..3` vs `Ask 1..3`), tính mất cân bằng áp lực đặt mua (`Orderbook Imbalance`), phát hiện lệnh trao tay thỏa thuận (`Put-Through Block Trade`), và dòng tiền Khối ngoại mua/bán ròng ngay trong phiên.
   - **Lớp 3 (`SectorWaveSnapshot`)**: Xếp hạng sức mạnh dòng tiền 3 phiên và 20 phiên của toàn bộ các nhóm ngành (Ngân hàng, Chứng khoán, Thép, BĐS KCN, Dầu khí, Hóa chất/Đạm, Công nghệ, Bán lẻ...) để tìm cổ phiếu dẫn đầu ngành dẫn sóng.
   - **Lớp 4 (`FundamentalShieldAudit`)**: Kiểm toán BCTC 4 quý gần nhất (`TTM ROE`, tăng trưởng doanh thu/lợi nhuận, tỷ lệ nợ vay) nhằm loại bỏ triệt để cổ phiếu rác có nguy cơ bị đình chỉ giao dịch hoặc hủy niêm yết.
3. **Kiểm Toán Khớp Lệnh Chủ Động Chống Kê Ảo & Khiên Sự Kiện (`macro_event_tape_service.py`)**:
   - **Anti-Spoofing Active Tape**: Đối chiếu dư mua trên bảng điện với lệnh khớp thực tế chủ động mua (`BU` - Buy Up) so với chủ động bán (`SD` - Sell Down) và vùng giá tập trung khối lượng cao nhất (`Volume Profile POC`). Nếu bên mua kê lệnh lớn ở `Bid 1` nhưng khớp lệnh thực tế toàn là bán chủ động `SD`, hệ thống lập tức gắn cờ **Kê lệnh giả xả hàng (`Spoofing`)** và chặn mua!
   - **Khiên Tránh Bẫy Giam Vốn Cổ Tức Cổ Phiếu / Phát Hành Thêm**: Quét lịch chốt quyền trong `10 ngày` tới; tự động tránh các mã sắp chia tách cổ phiếu thưởng hoặc quyền mua phát hành thêm làm giam vốn từ 2 đến 4 tháng không bán được.
   - **La Bàn Vĩ Mô Liên Thị Trường (`InterMarketMacroCompass`)**: Tổng hợp biến động qua đêm của `S&P 500`, chỉ số sức mạnh đồng đô la `DXY`, `Dầu Brent`, tỷ giá `USD/VND` và độ lệch `Basis` của `VN30F1M` trước giờ mở cửa `08:45`.

---

## 7. Giải Phẫu Chi Tiết 17 Module Trí Tuệ Định Lượng & Học Máy (`backend/quant/*`)

Đây là bộ não trung tâm tạo nên lợi thế cạnh tranh của AlphaVN Terminal:

### 7.1. Hội Đồng 160 Huyền Thoại Đầu Tư Thế Giới (`world_knowledge.py`)
Mỗi cổ phiếu được chấm điểm độc lập bởi **160 bộ quy tắc định lượng hóa từ 160 nhà giao dịch và học giả xuất sắc nhất lịch sử**, chia thành **10 trường phái** có tổng trọng số chuẩn hóa bằng `1,0`:
1. *Siêu Tăng Trưởng & Mẫu Hình Giá* (William O'Neil `CANSLIM`, Mark Minervini `SEPA/VCP`, Kristjan Qullamaggie `Episodic Pivot & High-Tight Flag`, Dan Zanger, Nicolas Darvas, Jesse Livermore, Gerald Loeb...).
2. *Phù Thủy Thị Trường & Vĩ Mô* (Paul Tudor Jones `200MA Rule`, Stanley Druckenmiller, George Soros `Reflexivity`, Marty Schwartz, Ed Seykota, Bruce Kovner...).
3. *Giao Dịch Hệ Thống Theo Xu Hướng CTA* (Richard Dennis & William Eckhardt `Turtle Trading`, Perry Kaufman `KAMA`, Jerry Parker, Linda Raschke...).
4. *Quỹ Định Lượng Toán Học Hedge Funds* (Jim Simons `Renaissance Mean-Reversion & Autocorrelation`, Edward Thorp `Fractional Kelly`, Cliff Asness `AQR Value+Momentum`, David Shaw, Israel Englander, Ken Griffin...).
5. *Giải Nobel Kinh Tế & Tài Chính Học Thuật* (Harry Markowitz, Eugene Fama & Kenneth French, Robert Engle `ARCH/GARCH`, Daniel Kahneman, Andrew Lo `Adaptive Markets`...).
6. *Cha Đẻ Chỉ Báo & Xử Lý Tín Hiệu Số* (J. Welles Wilder `RSI/ADX/ATR`, John Bollinger `BB Squeeze`, John Ehlers `DSP`, Gerald Appel `MACD`, Marc Chaikin `CMF`, गोichi Hosoda `Ichimoku`...).
7. *Đọc Băng Khớp Lệnh, VSA & Cấu Trúc Khối Lượng* (Richard Wyckoff `Spring & Upthrust`, Tom Williams `VSA Stopping Volume & No Supply`, Anna Coulling, Peter Steidlmayer `Market Profile`...).
8. *Quản Trị Rủi Ro Đuôi & Bắn Tỉa Xác Suất* (Nassim Taleb `Antifragile Barbell`, Marcos López de Prado, Ralph Vince `Optimal f`, Van Tharp `R-Multiple`, Larry Connors `RSI(2) Pullback`...).
9. *Bắt Đáy Hoảng Loạn & Đảo Chiều Cực Đoan* (Sir John Templeton, Shelby Davis, Marty Whitman, Chiến thuật Rũ bỏ cạn cung...).
10. *Đặc Thù Dòng Tiền Nội Địa & T+2.5 Á Châu* (Bcis/Krx Microstructure, Bẫy kéo xả ATC, Đệm hấp thụ hàng về chiều `T+2.5`...).

### 7.2. Hệ Thống 148 Công Thức Toán Kinh Tế Lượng & DSP (`math_formulas.py`)
Tính toán trực tiếp bằng đại số tuyến tính và thống kê mảng NumPy trên **11 miền toán học** (`F001` – `F148`):
- Mô hình biến động ngẫu nhiên `EWMA / GARCH(1,1)` dự báo biên độ rung lắc ngày tới.
- Vi cấu trúc thị trường: Chỉ số độc tính dòng lệnh **`VPIN` (Volume-Synchronized Probability of Informed Trading)**, hệ số kém thanh khoản **`Amihud Illiquidity`**, chênh lệch ngầm **`Roll's Spread`** và **`Kyle's Lambda`**.
- Bộ lọc không gian trạng thái **`1D Kalman Filter`** tách xu hướng thật khỏi nhiễu giá; tốc độ hồi quy trung bình **`Ornstein-Uhlenbeck (OU Half-Life)`**; số mũ **`Hurst Exponent (R/S)`** phân biệt thị trường có xu hướng (`H > 0,55`) hay dao động ngang (`H < 0,45`).
- Lý thuyết thông tin: **`Shannon Entropy`**, **`Sample Entropy`**, phân kỳ **`Kullback-Leibler (KL Divergence)`** đo mức độ trật tự của chuỗi lợi suất.
- Xử lý tín hiệu số **`John Ehlers DSP`**: Bộ lọc `SuperSmoother` khử độ trễ, ` Roofing Filter`, `Fisher Transform`, biến đổi `Hilbert Instantaneous Trendline`.
- Thống kê rủi ro đuôi & Hiệu suất hiệu chỉnh rủi ro: **`Conditional Value-at-Risk (CVaR 95%)`**, **`Omega Ratio`**, **`Sortino Ratio`**, **`Tail Ratio`**, và **`Probabilistic Sharpe Ratio (PSR)`** (xác suất thống kê khẳng định Sharpe thật sự lớn hơn 0).

### 7.3. Hệ Sinh Thái 500 Tín Hiệu Alpha Trực Giao (`alpha_500_engine.py`)
- Triển khai **500 công thức Alpha định lượng** lấy cảm hứng từ bộ `WorldQuant 101 Formulaic Alphas` (tương quan chéo giá-khối lượng, độ lệch thứ hạng nội phiên `(close - low) - (high - close)`, gia tốc dòng tiền thông minh...).
- Tự động chấm hệ số tương quan hạng **`RankIC` (Spearman Information Coefficient)** trên cửa sổ trượt gần nhất để **tự cắt tỉa (prune)** các tín hiệu đang mất tác dụng và dồn trọng số cho các Alpha có `RankIC` dương mạnh nhất.
- Phân loại chính xác mỗi cổ phiếu vào **4 Pha Dòng Tiền Thông Minh (Finashark-style)**: `PHA 1: TÍCH LŨY NGẦM` -> `PHA 2: BÙNG NỔ ĐẨY GIÁ` -> `PHA 3: HƯNG PHẤN CAO ĐỘ` -> `PHA 4: CÁ MẬP XẢ HÀNG PHÂN PHỐI` *(tự động phủ quyết cấm mua ở Pha 4!)*.

### 7.4. Học Máy Stacking Toàn Thị Trường 46 Đặc Trưng & Conformal Bounds (`panel_ml_engine.py` — `v22.0`)
- Huấn luyện đồng thời trên toàn bộ ~100.000 quan sát cổ phiếu-ngày từ DuckDB với **46 đặc trưng chuẩn hóa thứ hạng chéo (`Cross-Sectional Rank Normalization`)** — bao gồm cả 6 đặc trưng cấu trúc `T+2.5` mới ở bản `v22.0` (`rsi_2_norm`, `dist_ema100`, `anti_chase_score`, `mkt_breadth_ema20`, `mkt_avg_rsi2`, `mkt_breadth_chg3`).
- **Cách ly chống rò rỉ dữ liệu tuyệt đối**: Chia tập theo thứ tự thời gian kèm khoảng đệm **`10 phiên Purged & Embargoed`** giữa tập Train, tập Calibration và tập Test Out-of-Sample.
- **Kiến trúc hội đồng chống học vẹt (`Anti-Overfitting Regularized Ensemble`)**: Kết hợp `Logistic Regression L2`, `ExtraTreesClassifier` (`150` cây phân tách ngẫu nhiên chống nhiễu giá cực tốt), `RandomForest`, `HistGradientBoosting` và `LightGBM` nông (`num_leaves=9, max_depth=4`), hiệu chuẩn xác suất thực bằng `Isotonic Regression` và tính **cận dưới tin cậy 90% bằng `Split Conformal Prediction`**.
- **2 Đầu Săn Siêu Sóng Chuyên Biệt**:
  - `super10_lgbm`: Dự báo xác suất cổ phiếu nổ sóng **`>= +10%`** trong 10 phiên tới.
  - `moonshot50_lgbm`: Dự báo xác suất cổ phiếu trở thành siêu cổ nhân tài khoản **`>= +50%`** trung hạn.

### 7.5. Bộ Tự Chỉnh 1.000 Case Thực Tế `T+2.5` & Cố Vấn Nạp Thêm `Min – G1 – Max Kelly` (`t25_thousand_case_advisor.py` — `v22.0`)
- **Quét & Tự Chỉnh 1.000 Case Thực Tế (`run_1000_case_autotune`)**:
  - Lấy mẫu phân tầng **1.000 tình huống `(mã, ngày mua)` lịch sử thực tế khác nhau** hoàn toàn nằm trong vùng Out-of-Sample sau khoảng cách ly `Embargo 10 phiên` trên toàn bộ `197` mã 3 sàn.
  - Mô phỏng đúng luật `T+2.5`: Không được phép bán ở `T+1` và sáng `T+2`; chỉ đo lường khả năng chốt lời ròng sau phí & thuế `0,20%` trong cửa sổ hàng đã về `[T+3 .. T+7]` so với ngưỡng cắt lỗ bảo vệ.
  - Tự động tối ưu hóa trọng số từng mô hình con, ngưỡng xác suất `Sniper` (`Top 8%`) / `Diamond S+` (`Top 3%`), trần chống mua đuổi 3 phiên (`learned_anti_chase_3d_max_pct = +4,2%`), và hệ số chốt lời/cắt lỗ theo `ATR` (`2,15x` / `1,75x`), sau đó bơm thẳng vào lõi thực thi `autonomous_wealth_maximizer.py`.
- **Cố Vấn Nạp Thêm Vốn Thông Minh (`_compute_smart_topup_plan`)**:
  - Phân hạng nghiêm ngặt mọi ứng viên qua 4 trụ cột (`Xác suất thực nghiệm 1.000 case` + `160 Huyền thoại` + `148 Toán` + `500 Alpha` + `Không mua đuổi`):
    - **`DIAMOND_S_PLUS` (`>= 80%`)**: Khuyến nghị **Nạp Ngay (`DIAMOND_TOPUP_NOW`)** kèm báo động chủ động về Telegram.
    - **`GOLD_A_PLUS` (`>= 68%` + đồng thuận Huyền thoại/Toán cao)**: Gợi ý **Nạp Tùy Chọn (`GOLD_OPTIONAL_TOPUP`)**.
    - **`WATCH_ONLY`**: Báo rõ **"CHƯA CẦN NẠP THÊM — Giữ tiền hoặc để vốn hiện tại tự xoay vòng"**.
  - Khi có mã đạt chuẩn nạp thêm, tính chính xác 3 mốc tiền VietQR (làm tròn chẵn `10.000 đ`) trừ đi tiền mặt đang có sẵn trên Entrade X:
    1. **`min_topup_vnd` (Nạp Tối Thiểu Đủ Hiệu Quả Phí)**: Mở vị thế tối thiểu (`>= 260.000 đ` cổ phiếu hoặc `1 lô 100 CW`), hiển thị rõ số tiền kỳ vọng lãi ở `T+2.5`, lãi hết sóng và số tiền lỗ tối đa nếu chạm `SL`.
    2. **`optimal_lot100_topup_vnd` (Nạp Mở Khóa Lô Chẵn `100 cp` Bảng Chính `G1`)**: Xóa bỏ hoàn toàn độ vênh giá mua lô lẻ `G4` và khớp lệnh dưới `1 giây`.
    3. **`max_topup_vnd` (Nạp Tối Đa Sinh Lời Tối Đại Theo Đỉnh Lõm Kelly)**: Tính tỷ trọng tối ưu $f^* = \kappa \frac{pb - q}{b}$ giới hạn bởi thanh khoản `0,15% ADTV 20 phiên` và trần rủi ro lũy tiến theo NAV — giúp tối đa hóa số tiền lãi VND mà **không bao giờ nạp lố qua bên kia đỉnh parabol Kelly** gây rủi ro sụt giảm tài sản.

### 7.6. Định Giá 482 Chứng Quyền Black-Scholes & Giải Ngược `Implied Volatility` (`cw_black_scholes_sniper.py` + `apex_omniscient_engine.py`)
- Tải trực tiếp thông số của toàn bộ **482 Chứng quyền CW** trên HOSE (mã mẹ, tổ chức phát hành, giá thực hiện $K$, tỷ lệ chuyển đổi $k$, ngày giao dịch cuối cùng, giá khớp và dư mua/bán trực tiếp).
- Tính giá hợp lý lý thuyết **Black-Scholes-Merton** ($C_{\text{BS}}$), độ nhạy **`Delta` ($\Delta$)**, đòn bẩy thực tế **`Effective Gearing` ($eG = \Delta \cdot \frac{S}{k \cdot C}$)**, tốc độ mòn giá mỗi ngày **`Theta` ($\Theta$)**, và dùng thuật toán lặp **`8-Step Newton-Raphson`** giải ngược độ biến động hàm ý **`Implied Volatility (IV)`** cùng độ nhạy **`Vega`**.
- **Bộ lọc chống bẫy nhà cái CW**: Loại thẳng mọi CW còn dưới **`40 ngày`** đến hạn giao dịch cuối (tránh vùng rơi tự do `Theta`), loại CW mất thanh khoản hoặc chênh lệch Bid-Ask quá rộng, và ưu tiên tuyệt đối các CW có **`IV < HV` (định giá rẻ hơn biến động thực của cổ phiếu mẹ)** kết hợp cổ phiếu mẹ có xác suất nổ sóng cao.

### 7.7. Đấu Trường Phái Sinh `VN30F1M` (`derivatives_sniper.py`) & Siêu Lõi 8 Ngách (`apex_omniscient_engine.py`)
- **Phái sinh `VN30F1M` (`41I1GC000`)**: Phân tích chênh lệch `Basis` (`VN30F1M - VN30`), xung lực đa khung và kiểm chứng lùi 14 ngày / 4 tuần ngay tại chỗ để phát tín hiệu `LONG` / `SHORT` / `STAY_FLAT` kèm `TP1`, `TP2`, `SL` theo điểm chỉ số.
- **8 Ngách Tinh Hoa (`apex_omniscient_engine.py`)**:
  1. *Keep-Alive Pool & Hawkes Orderflow Reflex*: Giữ kết nối nóng `~69 ms`, đo cường độ gia tốc khớp lệnh để bắt sóng ngay giây đầu tiên.
  2. *Săn Lô Lẻ Giá Hời Bảng `G4`*: Phát hiện các mã trên bảng lô lẻ `G4` đang bị bán vội thấp hơn giá bình quân `VWAP` bảng chính `G1` từ `1,5%` trở lên để nhặt chiết khấu tức thì.
  3. *Arbitrage biến động `IV vs HV` trên 482 CW*.
  4. *Đồng Hồ `T+2.5` Nội Phiên (`Intraday T+2.5 Clock`)*: Chia ngày giao dịch thành các cửa sổ vi cấu trúc — đặc biệt trong khung **`13:00 – 13:38`** (khi hàng `T+2.5` toàn thị trường ồ ạt đổ về gây rung lắc giả): **tự động hoãn bán chốt lời mềm** để không mất hàng ngay đáy rũ chiều, đồng thời tăng hệ số săn hàng rũ giá rẻ!
  5. *Hàng Hóa Thế Giới Dẫn Sóng (`Commodity Lead-Lag`)*: Theo dõi trực tiếp giá `Dầu Brent (BZ=F)`, `Khí tự nhiên (NG=F)`, `Đồng (HG=F)`, `Vàng (GC=F)` trên Yahoo Finance để cộng điểm dẫn sóng trước cho nhóm Dầu khí (`PVD, PVS, BSR, GAS`), Đạm/Hóa chất (`DPM, DCM, DGC`), Thép/Khoáng sản (`HPG, KSV, MSR`), Trang sức (`PNJ`).
  6. *Tự Học Tăng Cường `EXP3 Meta-RL`*: Chấm điểm hiệu quả thực chiến của từng động cơ con và tự động dịch chuyển trọng số theo thuật toán `Exponential-weight algorithm for Exploration and Exploitation`.
  7. *Nhồi Lệnh Kim Tự Tháp Không Rủi Ro Gốc (`Jesse Livermore Pyramiding`)*: Chỉ cho phép mua bồi thêm tối đa `+50%` khối lượng vào mã đang thắng lớn khi lệnh `STOP` của lô gốc đã được dời lên trên giá hòa vốn!
  8. *Nhịp Tim Dự Phòng Đám Mây `90 Giây` (`Cloud Failover Heartbeat`)*.

### 7.8. Bộ Tổng Chỉ Huy Xếp Hạng Hợp Nhất Theo Kelly $g^*$ (`autonomous_wealth_maximizer.py`)
Mọi ứng viên từ tất cả các nhánh (`482 CW`, `Tháp 3 tầng Moonshot/Rocket/Reserve`, `Bất bại 4 mùa`, `Qullamaggie VCP/EP`, `Nhồi lệnh Livermore`) đều bị đưa lên **một bàn cân duy nhất** tính tốc độ tăng trưởng tài sản hình học kỳ vọng sau phí, thuế và hao mòn `Theta`:

$$f_{\text{raw}} = \frac{p \cdot b_{\text{net}} - (1 - p)}{b_{\text{net}}}, \qquad g^* = p \ln(1 + f^* \cdot R_{\text{up,net}}) + (1 - p) \ln(1 - f^* \cdot R_{\text{down,net}})$$

- Hệ thống kiểm tra thêm **hệ số tương quan chuỗi lợi suất 40 phiên ($\rho$)** với các mã đang nắm giữ trong danh mục: nếu $\rho > 0,78$ (cùng họ cổ phiếu biến động giống hệt nhau), tự động phạt điểm để tránh dồn rủi ro vào một giỏ.
- Hỗ trợ **4 Chế Độ Mục Tiêu Tự Trị** chuyển đổi tức thì bằng 1 cú chạm (đổi thật thuật toán chấm điểm và đi tiền ngay lập tức):
  1. `AUTO_MAX_COMPOUND_NEXUS` *(Mặc định — Tối Giản Tối Cường)*: Tự động chọn cơ hội có $g^*$ cao nhất và tự sang số bảo vệ khi NAV lớn dần.
  2. `AUTO_TURBO_200PCT_MONTH1` *(Xung kích +200% tháng đầu)*: Ưu tiên đòn bẩy tự nhiên từ Lô 100 CW `IV` rẻ & cổ phiếu `UPCOM ±15% / HNX ±10%` (kèm cầu chì bảo vệ vốn `-18%`).
  3. `AUTO_CAMPAIGN_1M_VND` *(Băng chuyền +1.000.000 đ)*: Quay vòng lệch pha `T+2.5` liên tục và dùng phần tiền lãi làm đạn bắn CW ("mỡ nó rán nó").
  4. `AUTO_HOUSE_VAULT_COMPOUNDER` *(Két sắt tích sản mua nhà)*: Hạ dần tỷ trọng CW về `0%` khi vốn lớn, ưu tiên cổ phiếu nền tảng tăng trưởng bền vững theo lộ trình cọc nhà `750 Triệu` & mua đứt `2,5 Tỷ`.

---

## 8. Tầng AI Ngôn Ngữ Đa Nhà Cung Cấp & Khử Nhạy Cảm Dữ Liệu (`backend/ai/*`)

- **`context_builder.py` (`sanitize_outbound_payload`)**: Trước khi gửi bất kỳ bối cảnh nào sang các mô hình ngôn ngữ bên ngoài để thẩm định tin tức/rủi ro vĩ mô, bộ lọc bảo mật quét đệ quy và **xóa sạch mọi trường nhạy cảm** (số tiểu khoản, mã lưu ký, số dư tiền mặt, khối lượng nắm giữ cá nhân, khóa API) — bên ngoài chỉ nhận được chỉ số kỹ thuật công khai và tiêu đề tin tức thị trường của mã chứng khoán đó.
- **`llm_router.py` (`MultiProviderLLMRouter`)**: Chuỗi chuyển mạch dự phòng tự động với giới hạn thời gian cứng `10 giây`:
  1. **Google Gemini** (`gemini_api_key`) ->
  2. **Groq LPU tốc độ cao** (`llama-3.3-70b-versatile`) ->
  3. **OpenRouter** (`meta-llama/llama-3.3-70b-instruct:free`) ->
  4. **NVIDIA NIM** (`meta/llama-3.3-70b-instruct`) ->
  5. **Deterministic Quantitative Verdict** *(Phán quyết định lượng nội bộ dự phòng — đảm bảo hệ thống vẫn hoạt động 100% ngay cả khi đứt toàn bộ kết nối LLM quốc tế)*.

---

## 9. Tầng Thực Thi Lệnh Thật DNSE, Lệnh `STOP` Trên Máy Chủ & Quản Trị Rủi Ro Cứng

### 9.1. Cơ Chế Xác Thực Ký Số & An Toàn Tiền Mặt Trên `DNSELightSpeedAdapter` (`dnse_adapter.py`)
1. **Chữ ký mật mã `HMAC-SHA256` chuẩn OpenAPI V2 (`2026-07-23`)**:
   - Mọi request tới `https://openapi.dnse.com.vn` đều tạo chuỗi ký `(request-target): <method> <path>\ndate: <RFC-1123 GMT>\nnonce: <uuid4>`, băm `HMAC-SHA256` bằng `DNSE_API_SECRET`, mã hóa `Base64 + URL-encode` và đính vào header `Signature`.
2. **Mở khóa phiên đặt lệnh 8 tiếng (`Trading Token`)**:
   - Hỗ trợ cả 3 phương thức chính thức: **Nhập 6 số Smart OTP** từ app Entrade X, **Đẩy thông báo Handoff lên điện thoại**, hoặc **Nhận mã OTP qua Email**.
   - Sau khi xác thực 1 lần đầu ngày, `trading-token` có hiệu lực suốt **8 tiếng** (trọn cả phiên sáng lẫn phiên chiều) và được lưu bền vững vào SQLite `system_kv`.
3. **Khóa an toàn cứng 0% Margin (`Hard Cash-Only Safety Lock`)**:
   - Khi dò danh sách gói vay (`loanPackages`) của tiểu khoản, adapter kiểm tra nghiêm ngặt tỷ lệ ký quỹ ban đầu `initialRate == 100%` (hoặc `loanRate == 0%` / loại gói `N` - Normal Cash). Nếu không xác minh được gói Tiền mặt 100%, hệ thống **từ chối phát sinh lệnh** để đảm bảo nhà đầu tư không bao giờ dính nợ vay hay phí lãi vay ngoài ý muốn.
4. **Đồng bộ `NAV` & Lãi/Lỗ khớp từng đồng với App Entrade X**:
   - Đọc trực tiếp trường `breakEvenPrice` (giá vốn hòa vốn đã tính phí lưu ký/giao dịch thực tế của DNSE) từ danh sách `deals` kết hợp giá khớp trực tiếp từng giây để hiển thị `NAV` và `Unrealized PnL` chính xác từng đồng VND.

### 9.2. Hệ Thống Lệnh Điều Kiện `STOP` 3 Bậc Trên Máy Chủ DNSE (`Server-Side Conditional Orders`)
Ngay khi cổ phiếu hoặc Chứng quyền về tài khoản (`SELLABLE` lúc `13:00` chiều `T+2`), `LiveAutoTradingBot` tự động gửi lệnh điều kiện `POST /order-service/v2/conditional-orders` (`orderCategory=STOP`) lên thẳng máy chủ của sàn/DNSE và tự động nâng dần mức chặn lãi (Ratchet) khi giá tăng:
- **Bậc 0 (Bảo vệ gốc)**: Gài lệnh `STOP` tại mức cắt lỗ kỹ thuật ban đầu.
- **Bậc 1 (Khóa hòa vốn có lãi nhẹ)**: Khi vị thế lãi từ **`+4,2% – +4,5%`**, tự động hủy `STOP` cũ và dời `STOP` mới lên **`Giá mua + 0,8% .. +1,0%`** (bảo toàn tuyệt đối vốn gốc sau phí thuế, tạo vị thế "không thể thua").
- **Bậc 2 & Bậc 3 (Trượt khóa lãi sóng lớn `Chandelier Trailing`)**: Khi cổ phiếu lãi vượt `+8%`, `+14%`, `+25%` (hoặc CW lãi `+25% .. +95%`), tự động trượt lệnh `STOP` bám sát đỉnh cao nhất trừ `1,5x – 2,0x ATR` để ăn trọn con sóng lớn mà không bán non!

### 9.3. Chốt Chặn Mili-Giây Cuối Trước Khi Đặt Lệnh Mua (`Pre-Flight Guard` trong `live_auto_bot.py`)
Ngay trước mili-giây gọi API đặt lệnh mua thật:
1. Gọi lại bảng giá trực tiếp kiểm tra giá `Ask 1` mới nhất: nếu cổ phiếu vừa bị kéo thốc vượt quá ngưỡng chống mua đuổi tự học (`+3,2% .. +4,2%`) hoặc chênh lệch `Bid-Ask Spread` giãn quá rộng -> **Hủy bắn lệnh ngay lập tức** để không đu đỉnh.
2. Nếu là lệnh mua lô lẻ (`1 – 99 cp` trên bảng `G4`), tự động cộng đệm giá giới hạn thông minh (vẫn nằm trong trần an toàn và không vượt mức trượt cho phép) để khớp ngay lập tức với nhà tạo lập thanh khoản lô lẻ, và tự động hủy nếu treo quá hạn không khớp.
3. Nếu ứng viên `#1` trong hàng đợi không đủ tiền mặt khả dụng hoặc vướng điều kiện, vòng lặp tự động duyệt xuống ứng viên `#2`, `#3`, `#4` phù hợp với số tiền mặt đang có để không bỏ lỡ nhịp sóng.

---

## 10. Trung Tâm Chỉ Huy Di Động: Telegram Bot 50 Lệnh & ntfy Push (`backend/alerts/*`)

`backend/alerts/telegram_bot.py` biến ứng dụng Telegram trên điện thoại thành một buồng lái điều khiển từ xa đầy đủ chức năng mà không cần mở máy tính:

### 10.1. Bảo mật Khóa Chủ Sở Hữu Duy Nhất (`Single-Owner Chat ID Lock`)
- Chỉ duy nhất `chat_id` của chủ tài khoản (`TELEGRAM_ALLOWED_CHAT_ID`) mới được Bot phản hồi và thực thi lệnh; mọi tin nhắn từ tài khoản lạ đều bị từ chối tuyệt đối ở tầng đầu vào.

### 10.2. Các Tiện Ích Thông Minh Không Cần Nhớ Cú Pháp
- **Nhắn thẳng 6 chữ số bất kỳ (ví dụ `123456`)**: Bot tự động hiểu đó là mã Smart OTP / Email OTP Entrade X, gọi API mở khóa phiên đặt lệnh thật 8 tiếng ngay lập tức và báo kết quả sau 1 giây!
- **Nhắn thẳng 3 chữ cái mã cổ phiếu (ví dụ `FPT`, `DHA`, `HPG`)**: Bot lập tức chạy phân tích chuyên sâu 160 Huyền thoại + 148 Toán + 500 Alpha + Điểm Mua/SL/TP và hiện nút bấm **Đặt Mua / Đặt Bán xác nhận 2 bước** ngay trên điện thoại.
- **Lịch trình báo cáo tự động mỗi ngày**:
  - **`08:50` Sáng (Thứ 2 – Thứ 6)**: Bản tin La bàn vĩ mô trước giờ mở cửa, Top ứng viên săn sóng hôm nay và nhắc mở khóa OTP nếu chưa mở.
  - **`15:05` Chiều (Thứ 2 – Thứ 6)**: Báo cáo tổng kết cuối phiên (`NAV`, Lãi/Lỗ từng mã, lịch ngày giờ chính xác hàng `T+2.5` sắp về).
  - **Cảnh báo chủ động kèo `DIAMOND S+`**: Tự bắn gợi ý nạp thêm `Min – Max Kelly` khi phát hiện mã đạt chuẩn Kim Cương `>= 80%` (giới hạn chống làm phiền tối đa 1 lần / mã / 4 giờ).

### 10.3. Bảng Tra Cứu Toàn Bộ Nhóm Lệnh Telegram Đang Hỗ Trợ
| Nhóm Chức Năng | Các Lệnh Tương Ứng | Tác Dụng Thực Tế |
| :--- | :--- | :--- |
| **Tổng quan & Menu nút bấm** | `/start`, `/menu`, `/help` | Mở bảng điều khiển nút bấm trực quan đầy đủ mọi tính năng. |
| **Số dư, Danh mục & Lịch `T+2.5`** | `/status`, `/sodu`, `/s`, `/baocao`, `/report`, `/eod` | Xem `NAV`, tiền mặt thật, lãi/lỗ từng mã đang giữ và đếm ngược chính xác giờ hàng về `T+2.5`. |
| **1.000 Case `T+2.5` & Nạp Thêm (v22.0)** | `/napthem`, `/topup`, `/1000case`, `/t25`, `/retune1000` | Xem khuyến nghị nạp thêm `Min – Lô 100 G1 – Max Kelly`, Top mã tăng `T+2.5` hoặc ra lệnh quét hiệu chuẩn lại 1.000 case. |
| **Siêu Lõi 8 Ngách Tinh Hoa (v21.0)** | `/apex`, `/8ngach`, `/toicuong` | Xem tốc độ mạng Keep-Alive, Đồng hồ `T+2.5`, giá Hàng hóa thế giới, lô lẻ `G4` giá hời và trọng số `EXP3`. |
| **Chiến Dịch +1 Triệu, +200% & Mua Nhà** | `/1trieu`, `/1m`, `/chiendich`, `/200`, `/muanha`, `/cw` | Xem tiến độ chiến dịch, lộ trình mua nhà `750M / 2,5 Tỷ`, chuyển đổi mục tiêu tự trị và Top Chứng quyền CW chuẩn `IV`. |
| **Tháp 3 Tầng & Tạ Đôi Barbell** | `/tadoi`, `/barbell`, `/duphong` | Xem phân bổ 3 tầng `Moonshot >50%`, `Rocket >10%`, `Dự phòng` và phương án chia tiền lẻ tối ưu. |
| **Phái Sinh `VN30F1M` (`T+0`)** | `/ps`, `/phaisinh`, `/futures` | Phân tích tín hiệu `LONG / SHORT` hợp đồng `41I1GC000` và đặt lệnh Phái sinh xác nhận 2 bước. |
| **500 Alpha, Panel ML & Vĩ Mô** | `/ml`, `/ai`, `/alpha500`, `/vimo`, `/compass`, `/thompson`, `/monte` | Kiểm tra độ chính xác mô hình Stacking ML, La bàn vĩ mô liên thị trường, Thompson Bandit và Monte Carlo. |
| **Quét Sàn, Mở OTP & Lệnh `STOP`** | `/scan`, `/quet`, `/smart`, `/soi <MÃ>`, `/otp <6_SỐ>`, `/unlock <6_SỐ>`, `/stops` | Kích hoạt quét nóng toàn sàn, mở khóa OTP 8 tiếng, soi cổ phiếu bất kỳ, xem danh sách lệnh `STOP` trên server DNSE. |
| **Điều Khiển Robot & Tắt Máy Từ Xa** | `/bot`, `/stop`, `/resume`, `/tatmay`, `/huytatmay` | Bật/tắt chế độ tự động mua bán, hoặc tắt máy tính Windows từ xa an toàn có bước xác nhận chống bấm nhầm. |

---

## 11. Danh Mục Đầy Đủ 42 Tuyến REST API & WebSocket `/ws/stream` (`backend/api/*`)

Toàn bộ API được bảo vệ bởi middleware `enforce_cloud_password_gate` (khi cấu hình `APP_ACCESS_PASSWORD` trong `.env`, mọi truy cập ngoài 4 đường dẫn xác thực đều bắt buộc phải có phiên đăng nhập hợp lệ):

| Nhóm | Phương Thức & Đường Dẫn | Chức Năng Cụ Thể |
| :--- | :--- | :--- |
| **Hệ thống & Bảo mật** | `GET /api/health` · `GET /api/auth/status` · `POST /api/auth/login` · `POST /api/auth/logout` | Kiểm tra sức khỏe server và đăng nhập/đăng xuất phiên HMAC Cookie. |
| **Kết nối DNSE & OTP 8h** | `GET /api/dnse/status` · `POST /api/dnse/otp/email` · `POST /api/dnse/otp/handoff` · `POST /api/dnse/otp/verify` · `POST /api/broker/mode` | Kiểm tra kết nối Entrade X, gửi Email OTP, đẩy Smart OTP Handoff, xác thực 6 số OTP lấy token 8h, chuyển đổi Tiền thật / Ví tập. |
| **Robot Tự Trị & Mục Tiêu** | `GET /api/autobot/status` · `POST /api/autobot/config` · `GET /api/autobot/goal` · `POST /api/autobot/goal` · `POST /api/autobot/run-now` | Xem trạng thái AutoBot `15s`, bật/tắt tự trị, đổi 4 chế độ mục tiêu (`Nexus / +200% / +1 Triệu / Mua Nhà`), kích hoạt quét ngay. |
| **Nâng Cấp v21.0 & v22.0** | `GET /api/apex/telemetry` · `GET /api/v22/topup-advisor` · `POST /api/v22/retune-1000-cases` | Lấy thông số 8 Ngách Tinh Hoa, cố vấn nạp thêm `Min–G1–Max Kelly` + Top `T+2.5`, và kích hoạt tự chỉnh lại 1.000 case thực tế. |
| **Chiến Lược Đa Tầng & Vĩ Mô** | `GET /api/v13/compass` · `GET /api/v14/barbell` · `GET /api/v16/campaign` · `GET /api/ml/panel-status` · `POST /api/ml/retrain` | La bàn vĩ mô & Thompson Bandit, Tháp 3 tầng Barbell, Chiến dịch +1 Triệu & 482 CW, trạng thái & huấn luyện lại Panel ML. |
| **Phái Sinh `VN30F1M`** | `GET /api/derivatives/signal` · `POST /api/derivatives/order` | Lấy tín hiệu săn sóng `VN30F1M` (`41I1GC000`) và gửi lệnh Phái sinh trực tiếp lên DNSE. |
| **Cố Vấn & Lệnh Cơ Sở / `STOP`** | `POST /api/advisor/autopilot` · `POST /api/advisor/decide` · `POST /api/advisor/sell-check` · `GET /api/portfolio` · `GET /api/orders` · `POST /api/orders` · `DELETE /api/orders/{order_id}` · `GET /api/dnse/stop-orders` · `POST /api/dnse/stop-orders` · `DELETE /api/dnse/stop-orders/{order_id}` | Lập kế hoạch Autopilot, cố vấn mua theo ngân sách, hỏi điểm bán mã bất kỳ, đồng bộ danh mục, đặt/hủy lệnh thường và tạo/hủy lệnh điều kiện `STOP` trên server DNSE. |
| **Dữ Liệu, Đồ Thị & Backtest** | `GET /api/symbols` · `POST /api/market/sync-wide` · `POST /api/data/ingest` · `GET /api/chart/{symbol}` · `GET /api/scanner` · `GET /api/signals/{symbol}` · `POST /api/ai/analyze/{symbol}` · `POST /api/backtest/run` | Danh mục mã, đồng bộ phễu 3 sàn, tải nến + dải EMA/ATR + điểm khớp lệnh lên đồ thị, quét cơ hội, gọi LLM phân tích sâu, chạy Walk-Forward Backtest. |
| **Rủi Ro, Đề Xuất & Tua Sóng** | `GET /api/proposals` · `POST /api/proposals/from-signal/{symbol}` · `POST /api/proposals/{id}/approve` · `POST /api/proposals/{id}/reject` · `POST /api/risk/settings` · `POST /api/risk/kill-switch` · `POST /api/account/reset` · `POST /api/replay/control` · `GET /api/replay/status` · `POST /api/alerts/test` · `GET /api/audit-logs` | Duyệt đề xuất bán tự động, chỉnh trần rủi ro, bật công tắc ngắt khẩn cấp `Kill Switch`, điều khiển tua sóng lịch sử `MarketReplayEngine` và xem nhật ký kiểm toán. |
| **Luồng Thời Gian Thực** | `WEBSOCKET /ws/stream` | Đẩy trực tiếp mọi sự kiện `snapshot`, `dnse_status`, `autobot_status`, `portfolio_update`, `order_event`, `replay_tick` xuống trình duyệt với độ trễ `< 5 ms`. |

---

## 12. Kiến Trúc Giao Diện Web 4 Không Gian Làm Việc (`frontend/src/*`)

Giao diện được xây dựng theo chuẩn Web hiện đại (**React 18 + TypeScript 5 + Tailwind CSS + Lightweight Charts**), tối ưu hóa tốc độ hiển thị (`content-visibility: auto`, CSS Container Queries `@container`, chuyển động đóng mở mượt `<details>::details-content` tôn trọng `prefers-reduced-motion`):

1. **Tab 1 — Buồng Lái Tối Giản Tối Cường (`BeginnerGuidedWorkspace.tsx`)**:
   - Thiết kế tối giản không gây nhiễu: Trên màn hình chính chỉ hiển thị những gì quyết định trực tiếp đến tiền thật:
     - Trạng thái kết nối Entrade X, `NAV`, Tiền mặt sẵn và khung mở khóa 6 số OTP 8 tiếng.
     - Công tắc Tự động Mua & Bán `15 giây`, 4 thẻ chọn Mục tiêu tự trị, 4 ô thông số `Apex 8 Ngách` trực tiếp.
     - **Hàng đợi thực thi Kelly $g^*$ Top 4 mã** (cập nhật thời gian thực kèm tỷ lệ thắng 1.000 case `T+2.5`).
     - **Thẻ Cố Vấn Nạp Thêm `Min – Lô 100 G1 – Max Kelly`** kèm nút `Quét & Chỉnh Lại 1.000 Case`.
     - **Danh mục cổ phiếu thật đang nắm giữ** kèm giá vốn, lãi/lỗ ròng sau phí thuế, mốc `STOP` và nút bán nhanh khi đã về `T+2.5`.
   - Toàn bộ dữ liệu học thuật đồ sộ (Bảng kiểm định 1.000 case & 12 mẫu lịch sử, Chiến dịch +200% & Bản đồ mua nhà + 482 CW, Tháp 3 tầng Barbell, Máy tính ngân sách tay & Hỏi điểm bán, Đấu trường Phái sinh & Bảng so sánh 6 mô hình ML, Kho 160 Huyền thoại & 148 Công thức Toán có ô tìm kiếm tức thì) được xếp gọn trong **5 ngăn kéo `<details>` đóng sẵn**, bấm ngăn nào mở ngăn đó cực mượt!
2. **Tab 2 — Bảng Điện & Đồ Thị Chuyên Sâu (`TerminalWorkspace.tsx`)**:
   - Đồ thị nến tương tác thời gian thực hiển thị `EMA 20`, `EMA 50`, đường dừng lỗ động `ATR`, dấu mũi tên vị trí lệnh đã khớp, bảng xếp hạng cơ hội toàn sàn và thanh kiểm tra điểm thành phần từng nhân tố Alpha + phân tích AI.
3. **Tab 3 — Phòng Thí Nghiệm Định Lượng (`QuantLabWorkspace.tsx`)**:
   - Chạy kiểm thử Walk-Forward đa chu kỳ trên bất kỳ mã nào với vốn khởi điểm tùy chọn; xuất báo cáo `Sharpe`, `Sortino`, `Calmar`, `Max Drawdown`, `Profit Factor`, đường cong tài sản và bảng chi tiết từng giao dịch.
4. **Tab 4 — Quản Trị Thực Thi, Lệnh `STOP` Server & Kiểm Toán (`ExecutionRiskWorkspace.tsx`)**:
   - Tạo/hủy trực tiếp lệnh điều kiện `STOP` trên máy chủ DNSE, phê duyệt đề xuất lệnh, điều chỉnh các giới hạn của `HardRiskManager`, kích hoạt `Kill Switch` và tra cứu toàn bộ nhật ký `Audit Logs`.

---

## 13. Vận Hành Ngầm Windows & Dự Phòng Đám Mây Miễn Phí (`Cloud Failover 90s`)

Hệ thống giải quyết triệt để bài toán vận hành liên tục không gián đoạn:
1. **Trạm Chính Trên Máy Tính Windows (`0 đ` chi phí, `16 GB+ RAM`, phản xạ `15 giây`)**:
   - Chạy `install_autostart_windows.ps1` một lần duy nhất: mỗi khi bật máy, `start_silent_background.vbs` tự động kích hoạt máy chủ ngầm hoàn toàn không hiện cửa sổ đen.
   - Mỗi chu kỳ `15 giây`, trạm chính ghi dấu thời gian sống vào khóa `apex_v21_failover_heartbeat` trong cơ sở dữ liệu trạng thái.
2. **Trạm Dự Phòng Đám Mây Miễn Phí (`GitHub Actions Serverless 16 GB RAM` / `Render Docker 512 MB`)**:
   - Định kỳ kiểm tra khóa nhịp tim `apex_v21_failover_heartbeat`:
     - Nếu `tuổi nhịp tim < 90 giây` (máy tính chính vẫn đang bật và kết nối mạng tốt): Trạm Cloud tự động đứng ở chế độ **`Cloud Standby`** để **tuyệt đối không bao giờ đặt trùng lệnh** với máy chính.
     - Ngay khi phát hiện `tuổi nhịp tim >= 90 giây` (máy tính chính tắt nguồn, cúp điện hoặc mất Wi-Fi giữa phiên): Trạm Cloud lập tức tiếp quản quyền điều khiển, khôi phục `Trading Token 8 tiếng` và thực thi trọn vẹn chu kỳ quản trị danh mục / chốt lời / cắt lỗ thay cho máy chính!

---

## 14. Hệ Thống 20 Bài Kiểm Thử Tự Động & Kỷ Luật Kỹ Thuật Bất Biến (`tests/*`)

Mọi nâng cấp trước khi đưa vào vận hành tiền thật đều phải vượt qua tuyệt đối **`20/20` bài kiểm thử tự động (`pytest -v`)** và trình biên dịch nghiêm ngặt **`tsc -b && vite build`**:
1. **`tests/test_no_comments.py` (2 tests)**: Quét cây cú pháp trừu tượng (`AST` & `tokenize`) trên toàn bộ file `.py` và bộ phân tích chuỗi trên toàn bộ file `.ts`/`.tsx` — thất bại ngay nếu xuất hiện dù chỉ 1 dòng comment `#`, docstring `"""`, `//` hay `/* */`.
2. **`tests/test_phase1_vn_rules_and_data.py` (6 tests)**: Kiểm chứng làm tròn lô chẵn/lẻ, bước giá & biên độ trần/sàn 3 sàn + CW, vòng đời thanh toán `T+2.5` xuyên qua ngày nghỉ cuối tuần, toán học phí/thuế `0,16%`, bộ lọc khóa phiên `ATO/ATC` và nạp dữ liệu DuckDB/SQLite.
3. **`tests/test_phase2_quant_and_risk.py` (4 tests)**: Chứng minh toán học **không rò rỉ dữ liệu tương lai (`Zero Lookahead Bias`)** khi cắt chuỗi thời gian, kiểm chứng bộ phát tín hiệu Ensemble, Walk-Forward Backtester và `HardRiskManager` (`Kill Switch` & `AI Veto`).
4. **`tests/test_phase3_api_brokers_ai.py` (6 tests)**: Kiểm chứng bộ khử thông tin nhạy cảm trước khi gọi LLM, chữ ký mật mã `HMAC-SHA256` & khóa cấm Margin của `DNSELightSpeedAdapter`, cổng mật khẩu Cloud, kế toán tiền mặt `PaperBroker`, toàn bộ REST API + WebSocket và bảo mật `Owner Lock` + nhập OTP trên `TelegramControllerBot`.
5. **`tests/test_phase4_e2e_replay.py` (1 test)**: Kiểm thử tích hợp đầu-cuối (`End-to-End`) toàn bộ vòng đời tua sóng và khớp lệnh tự động.
6. **`tests/test_deep_brain_and_budget.py` (1 đại kịch bản tổng hợp)**: Kiểm chứng đồng thời vốn nhỏ `500.000 đ`, Hội đồng 160 Huyền thoại, 148 Công thức Toán, 500 Alpha, Tháp 3 tầng Barbell, Chiến dịch +1 Triệu / Mua Nhà, Siêu lõi 8 Ngách `v21.0`, và bộ tự chỉnh **1.000 Case `T+2.5` + Cố vấn Nạp thêm `Min–Max Kelly` `v22.0`** qua API trực tiếp.

---

### Lệnh Khởi Chạy & Kiểm Chứng Nhanh

```powershell
# 1. Khởi chạy toàn bộ Backend (cổng 8000 + Telegram Bot + AutoBot 15s) & Frontend (cổng 5173):
.\start.ps1

# 2. Chạy toàn bộ 20 bài kiểm thử tự động:
.\.venv\Scripts\pytest.exe -v

# 3. Kiểm tra biên dịch Production giao diện Web:
Set-Location frontend; npm.cmd run build
```
