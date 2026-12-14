# Hướng Dẫn Cài Đặt & Sử Dụng AlphaVN Terminal (Chạy Local Trên Máy Cá Nhân)

**AlphaVN Terminal** chạy **100% trực tiếp trên máy tính của bạn**, không cần thuê server và không gửi khóa API ra bên ngoài. Toàn bộ dữ liệu lệnh, danh mục và mô hình định lượng nằm trên máy bạn; khóa API được mã hóa bằng **Windows Credential Manager** (hoặc **macOS Keychain**).

> **Nguyên tắc an toàn mặc định:**
> - Mặc định mở lên ở chế độ **Paper Simulator** (tiền ảo) để bạn làm quen thoải mái mà **không cần tài khoản chứng khoán**.
> - Khóa cứng **0% Margin** (chỉ giao dịch tiền mặt thật khi kết nối DNSE Entrade X).
> - Mặc định chỉ mở mạng nội bộ máy (`127.0.0.1`), không cho người khác cùng Wi-Fi truy cập.

---

## Phần 1 — Cài Đặt & Khởi Chạy Lần Đầu

### Cách 1: Dành cho người dùng phổ thông (Bản Portable 1-Click — Không cần cài Python/Node)
1. Vào mục **Releases** trên GitHub của dự án, tải tệp **`AlphaVN-Windows-Portable.zip`** (hoặc bộ cài **`AlphaVN-Setup.exe`**).
2. Giải nén vào một thư mục ngắn gọn, không dấu (ví dụ: `D:\AlphaVN`).
3. Nhấp đúp vào **`AlphaVN.exe`**.
   - *Lưu ý nếu Windows Defender SmartScreen hiện cảnh báo "Windows protected your PC" (vì bản phát hành cá nhân chưa mua chứng chỉ ký số thương mại):* bấm **More info** → chọn **Run anyway**.
4. Chờ khoảng 3–5 giây:
   - Trình duyệt sẽ tự mở địa chỉ **`http://127.0.0.1:8000`**.
   - Một biểu tượng **AlphaVN** nhỏ sẽ xuất hiện ở khay hệ thống (**System Tray** góc phải dưới thanh Taskbar Windows). Bạn có thể nhấp chuột phải vào biểu tượng này để:
     - **Open AlphaVN:** Mở lại giao diện web nếu lỡ đóng tab.
     - **Open Local Data Folder:** Mở nhanh thư mục chứa dữ liệu cá nhân (`%LOCALAPPDATA%\AlphaVN`).
     - **Quit AlphaVN:** Tắt hoàn toàn phần mềm và bot chạy nền.

### Cách 2: Chạy trực tiếp từ mã nguồn (Dành cho người dùng có Git / Developer)
**Yêu cầu:** Windows 10/11 (hoặc macOS/Linux), **Python 3.12+**, **Node.js 20+** (chỉ cần nếu muốn tự build giao diện).

```powershell
git clone https://github.com/gmaanx/alphavn-autobot.git
cd alphavn-autobot
```

Sau đó nhấp đúp **`start.bat`** (hoặc chạy `.\start.ps1` trong PowerShell):
- Lần đầu chạy, script sẽ tự tạo môi trường `.venv`, cài thư viện Python, tạo `.env` mặc định ở chế độ Paper (`127.0.0.1`) và tự mở trình duyệt.
- Nếu muốn mở giao diện dev hot-reload (sửa code frontend): chạy `.\start.ps1 -Dev`.
- Nếu muốn xem từ điện thoại chung mạng Wi-Fi nhà (khuyến nghị đặt thêm mật khẩu trong Settings): chạy `.\start.ps1 -AllowLan`.

> **Lưu ý lần khởi động đầu tiên:** Nếu máy chưa có sẵn dữ liệu lịch sử, hệ thống sẽ tự tải lịch sử nến của ~220 mã thanh khoản cao trên HOSE/HNX/UPCOM trong nền (mất khoảng 1–3 phút ở lần đầu). Từ lần thứ 2 trở đi mở app chỉ mất vài giây.

---

## Phần 2 — Cấu Hình Nhanh Trên Giao Diện (Setup Wizard)

Ở lần mở đầu tiên (chưa có khóa DNSE), cửa sổ **Welcome to AlphaVN Local** sẽ tự mở ra. Sau này bạn có thể mở lại bất cứ lúc nào bằng cách bấm biểu tượng **Bánh răng (Settings)** trên thanh điều hướng góc phải.

### Tab 1: Profile & Goals (Hồ sơ, Vốn & Chống Ăn Lãi Vụn)
1. **Display Name:** Nhập tên hiển thị của bạn (dùng cho lời chào và avatar góc phải).
2. **Starting / Paper Capital (VND):** Nhập số vốn mô phỏng hoặc vốn dự kiến đầu tư. Hệ thống sẽ tự động xếp bạn vào đúng **1 trong 5 tầng vốn** để tối ưu tỷ suất sinh lời:
   | Tầng vốn (NAV) | Số vị thế G1 tối đa | Biên lãi ròng tối thiểu | Chiến lược đi lệnh |
   | :--- | :---: | :---: | :--- |
   | **Starter** (`< 5M`) | `1` mã | `+6.0%` | Cô đặc 100% vào 1 lô chẵn `G1` (100 cp) mạnh nhất |
   | **Retail** (`5M – 30M`) | `2` mã | `+5.5%` | Cô đặc 1–2 lô chẵn `G1` khác ngành, không mua lô lẻ |
   | **Growth** (`30M – 150M`) | `4` mã | `+5.0%` | Phân bổ Kelly chuẩn, lọc tương quan ngành |
   | **Core** (`150M – 1B`) | `6` mã | `+4.5%` | Siết thanh khoản ADTV cao, hạn chế trượt giá |
   | **High-NAV** (`> 1B`) | `10` mã | `+4.0%` | Tắt hẳn CW, chỉ đánh cổ phiếu đầu ngành thanh khoản lớn |
3. **Goal Style (Mục tiêu lãi kép):** Chọn 1 trong 3 kiểu phù hợp với bạn:
   - **`+Percentage`** (ví dụ `+50%` so với vốn gốc).
   - **`Multiplier (x)`** (ví dụ `2.0x` nhân đôi tài khoản).
   - **`Custom VND Target`** (nhập thẳng con số đích, kèm số tiền **Monthly Top-Up** nạp thêm hàng tháng nếu có).
4. **Anti-Micro-Profit Gate (Nên giữ BẬT):** Tự động bỏ qua các mã đi ngang biên hẹp ("đồ thị piano"), kèo lãi mỏng hoặc `Reward/Risk < 2.0R` để tránh giam vốn `T+2.5` mà chỉ ăn lẻ tẻ vài chục nghìn đồng.
5. **Allow CW High-Velocity (Mặc định TẮT):** Chỉ nên bật nếu bạn đã hiểu rõ rủi ro Chứng quyền (CW) và chấp nhận biến động mạnh khi thị trường vào sóng tăng rõ ràng.
6. Nếu đang dùng **Paper Mode**, tích **Sync Paper balance... on save** để nạp đúng số tiền ảo bạn vừa chọn.

### Tab 2: Broker & AI Keys (Hoàn toàn tùy chọn — lưu mã hóa trong OS Keychain)
Bạn có thể **bỏ trống toàn bộ tab này** nếu chỉ muốn dùng Paper Mode & lõi Quant thuần. Khi muốn nâng cấp thêm tính năng:

1. **Kết nối giao dịch thật DNSE Entrade X (`0% Margin`):**
   - Đăng nhập **Entrade X (DNSE)** trên web hoặc app → vào mục **OpenAPI / Quản lý API Key**.
   - Tạo một cặp **`API Key`** và **`API Secret`** mới (lưu ý chỉ cấp quyền giao dịch cổ phiếu cơ sở, không cần quyền rút tiền).
   - Copy **Số tiểu khoản thường** (gói tiền mặt `0% Margin`, dạng `000xxxxxxx`).
   - Dán 3 thông tin vào mục **DNSE Entrade X** → bấm **Test DNSE** → bấm **Save Settings**.
2. **Bật AI Đọc Tin Tức & Veto Rủi Ro (BYOK — Bring Your Own Key):**
   - Lấy khóa miễn phí từ **Google AI Studio** (`https://aistudio.google.com/apikey`) cho **Gemini API Key**, và/hoặc **Groq** (`https://console.groq.com/keys`) làm dự phòng tốc độ cao.
   - Dán vào mục **AI News Analyst** → bấm **Test AI** → **Save Settings**.
   - *Nếu không nhập khóa AI:* hệ thống tự chạy 100% lõi định lượng (LightGBM + Monte Carlo + Kelly) hoàn toàn ổn định.
3. **Nhận thông báo đẩy về điện thoại (`ntfy` — miễn phí):**
   - Cài app **ntfy** trên iOS/Android → bấm dấu `+` để theo dõi 1 tên topic riêng khó đoán (ví dụ `alphavn-alert-tenban-9821`).
   - Dán `https://ntfy.sh/alphavn-alert-tenban-9821` vào ô **Push Notifications** → bấm **Test Push** để kiểm tra điện thoại có rung chuông không.

### Tab 3: System & Safety (Cập nhật, Báo lỗi & An toàn)
- **Allow LAN Access:** Mặc định **TẮT** (khóa cứng `127.0.0.1`). Chỉ bật khi dùng Wi-Fi riêng ở nhà và cần xem trên điện thoại.
- **Check GitHub Updates:** Kiểm tra bản phát hành mới trực tiếp từ GitHub Releases.
- **Export Sanitized Diagnostics:** Tải xuống 1 tệp JSON chẩn đoán lỗi (mọi API Key, mật khẩu và số tài khoản đều tự động bị che `[REDACTED]`) để gửi hỗ trợ khi gặp sự cố.
- Đọc kỹ mục **Miễn trừ trách nhiệm**, tích xác nhận rồi bấm **Complete Setup / Save Settings**.

---

## Phần 3 — Hướng Dẫn Sử Dụng Hàng Ngày (4 Tab Chính)

### 1. `Dashboard` (Tổng quan tài khoản & Điều khiển nhanh)
- **Thẻ Total Balance (bên trái):** Xem tổng NAV, tiền mặt khả dụng, % vốn đã giải ngân (`0% Margin`) và 4 nút nhanh: **Scan** (quét thị trường ngay), **Sync** (đồng bộ số dư), **OTP** (mở khóa phiên đặt lệnh thật 8 tiếng), **Alert** (gửi thử thông báo).
- **Investments:** Hiển thị cổ phiếu đang nắm giữ, trạng thái về tài khoản (`Settling T+2.5` hay `Sellable`) và ứng viên Top #1 hiện tại.
- **Strategy Mode:** Đổi nhanh giữa 4 chế độ chiến lược (`Kelly Balanced`, `Momentum`, `T+2.5 Cycle`, `Defensive`).
- **3 thẻ trạng thái nhanh:** Bật/tắt **Auto-Bot**, kiểm tra thời gian còn lại của **OTP Key**, và xem trạng thái **Top-Up**.
- **Activity & Advanced Analytics:** Nút **Replay** để luyện tập trên dữ liệu quá khứ; phần kéo mở phía dưới gồm **Historical Calibration** (hiệu suất kiểm thử quá khứ), **Compounding Goal** (4 mốc mục tiêu động theo vốn của bạn), **Position Exit Calculator** (tính điểm bán/cắt lỗ cho mã bạn đang cầm ngoài), và **Quant Factors**.

### 2. `Markets` (Phân tích sâu, Biểu đồ nến & Đặt lệnh)
- Nhập hoặc bấm nhanh **Order Budget** — 5 nút chọn nhanh tự đổi theo tầng vốn của bạn (ví dụ vốn 80M sẽ hiện `30M · 50M · 80M · 100M · 150M`).
- Chọn mã cổ phiếu từ ô tìm kiếm (`HOSE / HNX / UPCOM`), bật/tắt **EMA 20/50**, **ATR Stop**, **Fills** ngay trên biểu đồ nến.
- Đọc thẻ quyết định bên phải: `Buy Now` / `Probe Entry` / `Wait` / `Avoid`, kèm giá vào dự kiến, điểm cắt lỗ (Stop Loss), mục tiêu (Take Profit) và khối lượng lô chẵn `G1`.
- Bấm **Scan News** để gọi AI quét tin tức rủi ro (nếu có nhập API Key AI).

### 3. `Backtest` (Kiểm thử chiến lược lịch sử)
- Chọn sẵn nhóm ngành (`VN30 Leaders`, `Banking`, `Mid-Cap`) hoặc tự gõ danh sách mã cần kiểm thử.
- Điều chỉnh vốn, khung `Train / Test`, chân trời nắm giữ (`5–10` phiên) và bấm **Run** để xem đường cong tăng trưởng so với VN-Index, Drawdown tối đa, Sharpe, Profit Factor và nhật ký từng lệnh mô phỏng (đã trừ đủ phí + thuế bán `0.1%` + chu kỳ `T+2.5`).

### 4. `Orders` (Quản lý danh mục, Rủi ro & Sổ lệnh)
- Chuyển đổi qua lại giữa **Live DNSE** và **Paper**.
- Xem chi tiết bảng **Holdings & T+2.5 Settlement** (tách rõ `T+0`, `T+1`, `T+2`, `Sellable`), bấm bán nhanh hoặc đặt lệnh cắt lỗ tự động trên máy chủ DNSE (**Arm Stop**).
- Mục **Risk & Controls:**
  - Chuyển **Semi-Auto** (duyệt từng lệnh — *khuyên dùng*) hoặc **Full Auto**.
  - Bật/tắt **Kill Switch** khẩn cấp: lập tức dừng toàn bộ lệnh mua mới và tạm dừng bot.
  - Bấm **Reset Paper** nếu muốn đưa tài khoản mô phỏng về lại số vốn ban đầu.

### Quy trình khuyến nghị cho người mới bắt đầu
1. **Tuần 1–2 (Paper Mode):** Dùng hoàn toàn tiền ảo và tính năng **Replay** để hiểu cách bot chấm điểm, lọc mã và dời trailing stop chốt lời.
2. **Khi bắt đầu đánh Live DNSE:**
   - Giữ chế độ **`Semi-Auto`** và tắt **`Allow odd-lot orders`** (chỉ mua lô chẵn `100 cp` bảng `G1`).
   - Trước giờ giao dịch sáng (`08:45–09:00`), vào **Dashboard → OTP** chọn **Smart OTP** (hoặc **Email OTP**) để mở khóa phiên `8 tiếng`.
   - Tuyệt đối không tắt các bộ lọc rủi ro khi thị trường biến động mạnh.

---

## Phần 4 — Dữ Liệu, Cập Nhật & Xử Lý Sự Cố

### 1. Dữ liệu được lưu ở đâu? Cập nhật bản mới có bị mất không?
- **Khi chạy bản đóng gói (`AlphaVN.exe`):** Toàn bộ database (`alphavn_state.sqlite3`, `alphavn_ohlcv.duckdb`) được lưu tách riêng tại:
  ```text
  C:\Users\<Tên-Windows>\AppData\Local\AlphaVN\
  ```
  → Khi tải phiên bản mới từ GitHub Releases, bạn chỉ cần giải nén thay thư mục chương trình; **lịch sử lệnh, cài đặt và khóa trong Keychain vẫn còn nguyên vẹn**.
- **Khi chạy từ source (`start.bat`):** Dữ liệu nằm trong thư mục `storage/` của dự án.

### 2. Xử lý nhanh các lỗi thường gặp
| Vấn đề | Nguyên nhân & Cách xử lý |
| :--- | :--- |
| Windows chặn `AlphaVN.exe` | Bấm **More info → Run anyway** (do ứng dụng cá nhân chưa ký EV code signing). |
| Mở lên thấy `Syncing...` lâu ở lần đầu | App đang tải lịch sử 220 mã lần đầu. Chờ 1–3 phút rồi bấm nút **Refresh** trên Dashboard. |
| Cổng `8000` bị trùng ứng dụng khác | `AlphaVN.exe` tự động dò sang cổng trống kế tiếp (`8001`, `8002`) và tự mở đúng đường dẫn. |
| Không đặt được lệnh thật trên DNSE | Kiểm tra 3 điểm: (1) Đang ở chế độ **Live DNSE**, (2) **OTP 8 tiếng** còn hiệu lực, (3) **Kill Switch** đang tắt và đang trong giờ khớp lệnh (`09:15–11:30`, `13:00–14:30`). |
| Gặp lỗi lạ cần báo cho tác giả | Vào **Settings → System & Safety → Export Sanitized Diagnostics** và gửi tệp `.json` đó (đã tự động xóa sạch mọi API key & số tài khoản). |

---

## Miễn Trừ Trách Nhiệm
AlphaVN Terminal là phần mềm hỗ trợ phân tích định lượng và tự động hóa quy tắc giao dịch chạy cục bộ trên máy cá nhân. Phần mềm không cung cấp dịch vụ tư vấn đầu tư hay cam kết lợi nhuận. Thị trường chứng khoán luôn tiềm ẩn rủi ro biến động giá, khoảng trống giá (gap) và chu kỳ thanh toán `T+2.5`; người dùng tự chịu hoàn toàn trách nhiệm với các cấu hình và quyết định đặt lệnh trên tài khoản của mình.
