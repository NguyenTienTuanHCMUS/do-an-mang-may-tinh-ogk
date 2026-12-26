# AI_USAGE — Khai báo sử dụng công cụ AI

> **Lưu ý:** Phần “đã kiểm chứng ra sao” chỉ ghi những việc nhóm thật sự đã tự chạy và kiểm chứng; các mục còn đánh dấu `[ ]` cần nhóm hoàn thành trên máy ảo/hai máy thật trước khi nộp bản cuối.

## 1. Công cụ

| Công cụ | Phiên bản / ngày | Dùng vào việc gì |
|---|---|---|
| Claude Code (Anthropic) | 12/11/2026 – 23/12/2026 | Sinh mã nguồn ban đầu, kiểm thử tự động, bản nháp tài liệu (`README.md`, `PRIVACY.md`, `THREATMODEL.md`), báo cáo đồ án (`docs/BaoCao.docx`) và kịch bản/video giải thích dự án (`OGK_giai_thich.mp4`) từ đề bài `QuanLyMayTinhTreEm.docx` |

## 2. Phần nào do AI tạo

| Phần | Mức độ AI tham gia | Nhóm đã làm gì thêm |
|---|---|---|
| `server/` (FastAPI, mô hình dữ liệu, bảo mật, chính sách, báo cáo) | AI viết bản đầu | Nhóm chạy kiểm thử tự động (43/43 đạt), khởi chạy thực tế máy chủ cục bộ để đo lường |
| `dashboard/` (template, CSS, JS) | AI viết bản đầu | Nhóm rà soát giao diện và luồng chức năng |
| `agent/` (dịch vụ, DNS proxy, đếm giờ, chặn ứng dụng, Tray UI, bộ cài) | AI viết bản đầu | Nhóm chạy chế độ console (`--dry-lock`), kiểm tra trực tiếp DNS proxy và đo CPU/RAM |
| `tests/` | AI viết bản đầu | Nhóm cài đặt môi trường và chạy lại toàn bộ 43 bài kiểm thử (`pytest -v`) |
| `data/domain_categories.csv`, `tests/data/test_domains.csv` | AI soạn | Nhóm kiểm chứng bộ tên miền nghiệm thu qua DNS proxy cục bộ |
| `README.md`, `docs/PRIVACY.md`, `docs/THREATMODEL.md` | AI soạn bản nháp | Nhóm rà soát nội dung và đối chiếu điều luật thực tế |
| `docs/BaoCao.docx`, `docs/BaoCao_nhap.md`, `docs/BaoCaoKyThuatMang_nhap.md` | AI soạn bản thảo báo cáo | Nhóm bổ sung thông tin hành chính, đối chiếu văn bản pháp luật (Luật 91/2025/QH15 Điều 24, Nghị định 356/2025/NĐ-CP), chèn ảnh `pytest -v`, chạy đo số liệu cục bộ; các phần máy ảo/2 máy thật và Wireshark đang hoàn thiện |
| Video giải thích dự án (`OGK_giai_thich.mp4`) | AI soạn nội dung giải thích | Nhóm sử dụng làm tài liệu ôn tập và đối chiếu mã nguồn |

## 3. Đã kiểm chứng ra sao

Những việc nhóm đã tự chạy và kiểm chứng trên máy phát triển (Windows 11 Build 26300, AMD Ryzen 5 5600H, 15.4 GB RAM, Python 3.11.9):

- [x] Chạy lại `pytest -v`: **43/43 bài kiểm thử đạt** (**34 kiểm thử đơn vị + 9 kịch bản tích hợp**), gồm kịch bản chạy Uvicorn + TLS thật, ghim chứng chỉ và lệnh khẩn qua WebSocket.
- [x] Chạy thử agent ở chế độ console (`--dry-lock`) trên một máy: DNS proxy ở cổng thử `127.0.0.1:15353` (chặn tên miền bị cấm, SafeSearch cho Google, NXDOMAIN cho canary DoH, miễn chặn miền giáo dục và Tổng đài 111).
- [x] Chạy công cụ đo `tools/measure.py` và đo thực tế chế độ console trên máy nhóm: DNS không agent (`192.168.1.1:53`, 60 mẫu), DNS qua agent (`127.0.0.1:15353`, 60 mẫu), CPU/RAM rảnh (35 mẫu) & tải DNS liên tục (35 mẫu), độ trễ chính sách (30 mẫu) và độ trễ lệnh khẩn qua WebSocket (30 mẫu), kịch bản dừng máy chủ M5.
- [x] Kiểm chứng kịch bản đổi tên `C:\Windows\System32\notepad.exe` → `game.exe` trên Windows 11 thật: agent phát hiện theo SHA-256 và đóng tiến trình sau 0,1 giây.
- [x] Đối chiếu trích dẫn pháp lý Chương 7 với Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 (Điều 24, khoản 2: mốc từ đủ 07 tuổi trở lên) và Nghị định 356/2025/NĐ-CP.
- [x] Triển khai thật trên 2 máy trong mạng LAN (`192.168.1.13:8443` ↔ `LAPTOP-0JU4CRUD`) bằng `OGK-Setup.exe`: ghép đôi, xuất báo cáo CSV, chặn/mở chặn `chrome.exe` và `facebook.com` qua DNS cổng 53 thật, gửi/duyệt yêu cầu của trẻ, xem 3 màn hình minh bạch, nhật ký kiểm toán, và gỡ cài đặt bằng mật khẩu phụ huynh khôi phục DNS & tường lửa (ghi lại trong `demo/video.mp4`, dài 6 phút 39 giây).

Những việc **chưa** được kiểm chứng đầy đủ và nhóm cần hoàn tất trước khi nộp bản cuối:

- [ ] Kiểm chứng chạy dịch vụ trên tài khoản **Standard** của trẻ và khởi động lại máy.
- [ ] Khóa máy thật khi hết hạn mức 3 phút / ngoài lịch; Tray UI tự mở lại khi bị kết thúc; agent tự dừng khi không hiển thị được biểu tượng.
- [ ] Sai số đếm giờ so với đồng hồ bấm tay (≤ ±30 giây/giờ) và kịch bản lùi đồng hồ 3 giờ trên máy thật.
- [ ] Các phép đo M4 trên hai máy thật / Windows Service (CPU/RAM cao điểm 20 tab + 5 app, DNS cổng 53 thật, độ trễ chính sách & lệnh khẩn 30 mẫu qua mạng LAN), kịch bản M5 (mất mạng, tắt agent trên Windows Service), hành vi sau khi máy ngủ (M6), thử nghiệm 9 đường vòng còn lại ở M3, và 4 ảnh chụp Wireshark M1.

## 4. Cam kết

Nhóm hiểu và giải thích được mọi phần mã nguồn nộp kèm, kể cả phần do AI tạo, và chịu trách nhiệm về tính đúng đắn của sản phẩm.

- **Nguyễn Tiến Tuấn** — MSSV: `25120013` — Chữ ký: .................................
- **Trần Hoàng Trí Dũng** — MSSV: `25120041` — Chữ ký: .................................
- **Đặng Khánh Bình** — MSSV: `25120025` — Chữ ký: .................................
