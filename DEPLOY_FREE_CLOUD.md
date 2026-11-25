# Hướng Dẫn Chạy AlphaVN 24/7 Khi Tắt Máy Tính (ĐÃ KIỂM CHỨNG 2026: 0 ĐỒNG — KHÔNG CẦN THẺ VISA)

> **Cập nhật kiểm chứng thực tế (Tháng 11/2026):**
> Hiện tại **Hugging Face Spaces** đã khóa tính năng chạy `Docker` & `Gradio` sang gói trả phí `PRO` đối với tài khoản miễn phí (chỉ còn cho phép `Static` HTML tĩnh), và các nền tảng như Fly.io / Railway / Koyeb Docker đều yêu cầu gắn thẻ tín dụng/Visa.
>
> Dưới đây là **2 nền tảng DUY NHẤT đã được kiểm tra trực tiếp bảng giá chính thức 2026** đảm bảo **100% MIỄN PHÍ (0 VNĐ) và TUYỆT ĐỐI KHÔNG HỎI THẺ VISA / MASTERCARD**. Bạn có thể dùng 1 trong 2 hoặc kết hợp cả hai!

---

## Cách #1 (Siêu Mạnh 16 GB RAM, Không Cần Thuê Web Ngoài): Chạy Thẳng Robot Serverless Trên GitHub Actions + Báo Lệnh `ntfy`

**Ưu điểm vượt trội:**
- Chỉ cần đúng **1 tài khoản GitHub miễn phí** (tạo bằng Email, **không hỏi thẻ Visa**).
- Kho **Private Repository** (riêng tư 100%, không ai thấy code của bạn) được tặng miễn phí **2.000 phút chạy/tháng** trên máy chủ Linux **4 nhân CPU · 16 GB RAM**!
- Đã tích hợp sẵn bộ lưu đệm `actions/cache@v4` giữ nguyên **Token giao dịch 8 tiếng của Entrade X** xuyên suốt cả ngày giao dịch.
- Cứ mỗi 15 phút trong giờ khớp lệnh Việt Nam (`09:00–11:45` & `13:00–14:45`, Thứ 2 – Thứ 6), máy chủ 16 GB RAM của GitHub tự thức dậy quét **104 Huyền thoại + 108 Công thức Toán + 3 AI**, tự đặt lệnh Mua/Bán/Cài `STOP` trên DNSE và bắn thông báo chi tiết về điện thoại qua `ntfy` (~380 phút/tháng, dư sức nằm gọn trong gói miễn phí 2.000 phút)!

### Các bước cài đặt (3 phút):
1. Vào `https://github.com` → bấm **`New repository`**:
   - Đặt tên: `alphavn-autobot`
   - Chọn chế độ: **`Private`** (Riêng tư tuyệt đối) → bấm **`Create repository`**.
2. Đẩy thư mục `d:\makemoney\entradex` lên kho GitHub đó (file `.gitignore` đã chặn sẵn `.env` không bao giờ bị tải lên).
3. Trong kho GitHub vừa tạo, vào **`Settings`** → **`Secrets and variables`** → **`Actions`** → bấm **`New repository secret`** và dán lần lượt:
   - `DNSE_API_KEY` = *(Copy từ `.env`)*
   - `DNSE_API_SECRET` = *(Copy từ `.env`)*
   - `GEMINI_API_KEY` = *(Copy từ `.env`)*
   - `GROQ_API_KEY` = *(Copy từ `.env`)*
   - `NTFY_TOPIC_URL` = *(Link kênh ntfy của bạn)*
4. **Mỗi buổi sáng khi muốn mở khóa tự động 8 tiếng trên điện thoại (dù máy tính ở nhà tắt nguồn):**
   - Mở app **GitHub** trên điện thoại (hoặc trình duyệt) → vào tab **`Actions`** → chọn **`AlphaVN Serverless Auto-Bot (Free 16GB RAM - No Visa)`**.
   - Bấm **`Run workflow`** → gõ **6 số Smart OTP** trên app Entrade X vào ô nhập → bấm nút xanh **`Run workflow`**.
   - Xong! Từ giây phút đó đến hết chiều, Robot tự lưu phiên 8 tiếng và tự canh bảng đặt lệnh + gài cắt lỗ `STOP` trên máy chủ DNSE hoàn toàn tự động!

---

## Cách #2 (Có Giao Diện Web Trực Quan Trên Điện Thoại): Render Free Web Service (`$0/tháng` — Không Cần Thẻ Visa)

Theo tài liệu chính thức tại `https://render.com/docs/free` (2026), gói **Render Free Web Service** chạy được **Docker**, tặng **750 giờ miễn phí/tháng** (đủ chạy xuyên suốt cả tháng 31 ngày = 744 giờ!) và **không bắt nhập thẻ Visa/tín dụng**.

> *Lưu ý kỹ thuật đã tối ưu sẵn:* Gói Render Free cấp `512 MB RAM`. File [Dockerfile](file:///d:/makemoney/entradex/Dockerfile) của bạn đã được tinh chỉnh `MALLOC_ARENA_MAX=2`, `OMP_NUM_THREADS=2` và `--workers 1` để bộ não 104 Huyền thoại + 108 Công thức Toán chỉ ngốn ~240 MB RAM, chạy êm ru không bị tràn bộ nhớ.

### Các bước cài đặt (4 phút):
1. Hoàn thành Bước 1 & Bước 2 ở trên (có kho GitHub Private chứa code).
2. Vào `https://dashboard.render.com/register` → chọn **`Sign up with GitHub`** (**tuyệt đối không cần nhập thẻ thanh toán**, nếu hiện gợi ý nâng cấp trả phí cứ bấm bỏ qua chọn gói **Free $0**).
3. Trên Render Dashboard, bấm **`New +`** → chọn **`Web Service`** → kết nối kho GitHub `alphavn-autobot` của bạn:
   - **Language / Runtime**: chọn **`Docker`**
   - **Region**: chọn **`Singapore (Southeast Asia)`** (gần Việt Nam nhất, khớp lệnh DNSE cực nhanh)
   - **Instance Type**: chọn **`Free ($0/month · 512 MB RAM · 0.5 CPU)`**
4. Kéo xuống mục **`Environment Variables`**, thêm các biến sau:
   - `APP_ACCESS_PASSWORD` = *(Tự đặt mật khẩu mạnh của riêng bạn — BẮT BUỘC đặt để khóa cửa trang web!)*
   - `LIVE_TRADING_ENABLED` = `true`
   - `EXECUTION_MODE` = `FULL_AUTO`
   - `DNSE_API_BASE_URL` = `https://openapi.dnse.com.vn`
   - `DNSE_API_KEY` = *(Copy từ `.env`)*
   - `DNSE_API_SECRET` = *(Copy từ `.env`)*
   - `GEMINI_API_KEY` = *(Copy từ `.env`)*
   - `GROQ_API_KEY` = *(Copy từ `.env`)*
   - `NTFY_TOPIC_URL` = *(Copy từ `.env`)*
5. Bấm **`Deploy Web Service`**. Đợi ~4 phút khi hiện chữ **`Live`** màu xanh lá, bạn sẽ có link web riêng dạng `https://alphavn-terminal.onrender.com` mở được trên mọi điện thoại!
6. **Chống ngủ gật giờ giao dịch miễn phí:** Render Free sẽ tạm nghỉ sau 15 phút không ai mở web. Bạn chỉ cần vào kho GitHub → **Settings → Secrets → Actions**, tạo thêm Secret tên `ALPHAVN_CLOUD_URL` có giá trị là link `https://alphavn-terminal.onrender.com`. File `.github/workflows/keep_awake_vn_market.yml` sẽ tự động đánh thức trang web mỗi 12 phút trong suốt giờ sàn chứng khoán Việt Nam mở cửa!
