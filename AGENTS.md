# AlphaVN Terminal — Workspace Rules for Antigravity

## 1. Giao Thức Bắt Buộc Khi Khởi Động Hoặc Khôi Phục Tiến Trình Nền (Hybrid Tool × Antigravity Brain Verdict)

Mỗi khi khởi động mới hoặc khôi phục các tiến trình nền của **AlphaVN Terminal** (`uvicorn` trên `http://127.0.0.1:8000` và `vite` trên `http://127.0.0.1:5173`), Agent **không được chỉ báo cáo trạng thái cổng mạng**, mà bắt buộc thực hiện quy trình **Phán Quyết Hợp Nhất (Tool v23.0 × Bộ Não Antigravity)**:

1. **Thu thập số liệu thực tế tức thì từ Tool (`127.0.0.1:8000`):**
   - Gọi `/api/dnse/status?force=true` và `/api/portfolio` để lấy số dư tiền mặt thật trên Entrade X, NAV, trạng thái khóa OTP 8 tiếng, các lô cổ phiếu đang nắm giữ (`SELLABLE`, `T+0/T+1/T+2`, phần chẵn `G1` và phần lẻ `G4`).
   - Gọi `/api/autobot/status`, `/api/v13/compass`, `/api/v22/topup-advisor` và `/api/advisor/autopilot` (`allow_odd_lot: false`) để lấy kết quả từ `MarketRegimeGate`, `5 Trụ cột trực giao Gram-Schmidt`, `Holdout DSR`, danh sách ứng viên `T+2.5`, khuyến nghị thoát hàng (`TIME_STOP_DEAD_MONEY` / `ClientOddLotExitEngine` / `STOP` server) và kế hoạch nạp thêm lô chẵn `G1`.

2. **Thẩm định độc lập bằng Bộ Não Antigravity (Không đọc vẹt số liệu của Tool):**
   - Đối chiếu kết quả định lượng của Tool với **thời điểm phiên thực tế** (trong giờ khớp lệnh liên tục, phiên `ATO/ATC`, nghỉ trưa hay ngoài giờ/cuối tuần), **sức khỏe thanh khoản nội phiên**, **cơ cấu vốn thực tế của tài khoản** (`NAV < 20M` ưu tiên cô đặc `1–2` lô chẵn `G1`, tuyệt đối không mua mới lô lẻ `G4`), và **rủi ro kẹt vốn `T+2.5`**.
   - Nếu Tool gợi ý mua nhưng bối cảnh thanh khoản/chế độ thị trường (`SIDEWAYS_SELECTIVE`, `DISTRIBUTION_DEFENSIVE`) hoặc `Holdout DSR < 0.65` chưa ủng hộ, Bộ Não Antigravity phải thẳng thắn bác bỏ hoặc hạ xuống **GIỮ TIỀN MẶT / CHỜ ĐIỂM RŨ**.
   - Nếu danh mục có lô lẻ tồn đọng `G4` hoặc vị thế đi ngang quá hạn, chỉ rõ kịch bản xử lý ở phiên khớp lệnh liên tục kế tiếp.

3. **Xuất Phán Quyết Hành Động Ngắn Gọn, Rõ Ràng:**
   - Trình bày ngắn gọn gồm: **(a) Trạng thái Tài khoản & OTP**, **(b) Chẩn đoán Thị trường & Danh mục từ Tool v23.0**, và **(c) Phán quyết Cuối cùng của Antigravity** (Hành động cụ thể ngay lúc này hoặc ngay đầu phiên kế tiếp: Mở OTP / Giữ tiền / Cắt hay Gồng mã nào / Nạp hay Không nạp lô `G1`).

---

## 2. Kỷ Luật Kỹ Thuật Bất Biến Của Dự Án

- **Zero Comments & Zero Docstrings:** Tuyệt đối không viết ký tự `#`, `"""`, `'''` trong mọi file `.py` và không viết `//`, `/* */` trong mọi file `.ts`, `.tsx` (`tests/test_no_comments.py`).
- **Khóa cứng 0% Margin:** Giữ nguyên cơ chế chỉ cho phép gói tiền mặt `initialRate == 1.0` / `loanRate == 0.0` trên kết nối DNSE Entrade X.
- **Nhật ký kỹ thuật:** Cập nhật tiến độ nâng cấp kiến trúc vào `AGENT_LOG.md`.
