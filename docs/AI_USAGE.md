# AI_USAGE — Khai báo sử dụng công cụ AI

> **BẢN NHÁP — nhóm phải tự rà soát và sửa cho đúng với thực tế trước khi nộp.**
> Phần “đã kiểm chứng ra sao” chỉ được ghi những việc nhóm thật sự đã làm.

## 1. Công cụ

| Công cụ | Phiên bản / ngày | Dùng vào việc gì |
|---|---|---|
| Claude Code (Anthropic) | 12/11/2026 | Sinh mã nguồn ban đầu, kiểm thử tự động và bản nháp tài liệu từ đề bài `QuanLyMayTinhTreEm.docx` |
| *(bổ sung nếu có)* | | |

## 2. Phần nào do AI tạo

| Phần | Mức độ AI tham gia | Nhóm đã làm gì thêm |
|---|---|---|
| `server/` (FastAPI, mô hình dữ liệu, bảo mật, chính sách, báo cáo) | AI viết bản đầu | *(điền: đã đọc hiểu, sửa gì, viết thêm gì)* |
| `dashboard/` (template, CSS, JS) | AI viết bản đầu | *(điền)* |
| `agent/` (dịch vụ, DNS proxy, đếm giờ, chặn ứng dụng, Tray UI, bộ cài) | AI viết bản đầu | *(điền)* |
| `tests/` | AI viết bản đầu | *(điền: test nào nhóm viết thêm)* |
| `data/domain_categories.csv`, `tests/data/test_domains.csv` | AI soạn | *(điền: đã rà từng tên miền chưa)* |
| `README.md`, `docs/PRIVACY.md`, `docs/THREATMODEL.md` | AI soạn bản nháp | *(điền)* |
| `docs/BaoCao_nhap.md`, `docs/BaoCaoKyThuatMang_nhap.md` | AI soạn dàn ý | Số liệu đo, ảnh Wireshark, kết quả thử nghiệm M3/M5 **phải do nhóm tự làm** |

## 3. Đã kiểm chứng ra sao

Những việc công cụ AI đã chạy trong lúc tạo mã (nhóm cần chạy lại để tự xác nhận):

- `pytest`: 42 test đạt (33 unit, 9 tích hợp), gồm một kịch bản chạy Uvicorn + TLS thật, ghim chứng chỉ và lệnh khẩn qua WebSocket.
- Chạy thử agent ở chế độ console trên một máy: ghép đôi, nhịp tim, tải chính sách có chữ ký, DNS proxy ở cổng thử
  (chặn, SafeSearch, NXDOMAIN cho DoH, miễn chặn), Tray UI báo trạng thái.
- Xem dashboard trên trình duyệt ở kích thước máy tính và điện thoại.

Những việc **chưa** được kiểm chứng và nhóm phải tự làm:

- [ ] Cài dịch vụ thật bằng `install.ps1` trên máy Windows sạch (quyền Administrator), khởi động lại máy, đăng nhập bằng tài khoản Standard của trẻ.
- [ ] DNS proxy ở cổng 53 thật, đổi DNS card mạng, luật tường lửa, khôi phục DNS khi gỡ.
- [ ] Khóa máy thật khi hết hạn mức / ngoài lịch; Tray UI tự mở lại khi bị kết thúc; agent tự dừng khi không hiển thị được biểu tượng.
- [ ] Kịch bản đổi tên `notepad.exe` → `game.exe` trên máy thật.
- [ ] Sai số đếm giờ so với đồng hồ bấm tay (≤ ±30 giây/giờ).
- [ ] Các phép đo M4, kịch bản M5, thử nghiệm đường vòng M3, ảnh chụp Wireshark M1.
- [ ] Rà lại từng tên miền trong bảng phân loại; đối chiếu trích dẫn pháp lý với văn bản gốc.

## 4. Cam kết

Nhóm hiểu và giải thích được mọi phần mã nguồn nộp kèm, kể cả phần do AI tạo, và chịu trách nhiệm về tính đúng đắn của sản phẩm.

*(Họ tên, MSSV, chữ ký của từng thành viên)*
