# AI_USAGE — Khai báo sử dụng công cụ AI

> **Lưu ý:** Phần “đã kiểm chứng ra sao” chỉ ghi những việc nhóm thật sự đã tự chạy và kiểm chứng trên máy của nhóm; các mục còn đánh dấu `[ ]` là những phần chưa thử đầy đủ trước thời hạn nộp.

## 1. Công cụ

| Công cụ | Phiên bản / ngày | Dùng vào việc gì |
|---|---|---|
| Claude Code (Anthropic) | 12/11/2026 – 27/12/2026 | Sinh mã nguồn ban đầu, kiểm thử tự động, công cụ đo `tools/measure.py`, bản vá tường lửa DNS (`2d355af`), bản thảo tài liệu (`README.md`, `PRIVACY.md`, `THREATMODEL.md`), báo cáo đồ án (`docs/BaoCao.docx`), video giải thích dự án (`OGK_giai_thich.mp4`), hỗ trợ biên tập video demo và danh sách rà soát số liệu |
| Antigravity (Google Deepmind — Gemini) | 25/12/2026 – 27/12/2026 | Rà soát & cập nhật `docs/BaoCao.docx`, đối chiếu điều luật Chương 7, chạy kiểm thử `pytest -v` & chụp ảnh kết quả, chạy phép đo console cục bộ, đối chiếu video demo, xuất `docs/BaoCaoKyThuatMang.pdf` và tổng hợp `docs/NhatKySuDungAI.docx` |

## 2. Phần nào do AI tạo

| Phần | Mức độ AI tham gia | Nhóm đã làm gì thêm |
|---|---|---|
| `server/` (FastAPI, mô hình dữ liệu, bảo mật, chính sách, báo cáo) | AI viết bản đầu | Nhóm chạy kiểm thử tự động (44/44 đạt), triển khai thật máy chủ trên Windows 11 trong mạng LAN để đo lường |
| `dashboard/` (template, CSS, JS) | AI viết bản đầu | Nhóm vận hành thật trên hai máy LAN, rà soát toàn bộ luồng giao diện và xuất CSV |
| `agent/` (dịch vụ, DNS proxy, đếm giờ, chặn ứng dụng, Tray UI, bộ cài, bản vá tường lửa DNS `2d355af`) | AI viết bản đầu & bản vá DNS | Nhóm đóng gói `OGK-Setup.exe`, cài dạng Windows Service trên máy con Windows 10, phát hiện lỗi màn hình khóa vẫn tính giờ và lỗi IP bộ cài |
| `tests/` và `tools/measure.py` | AI viết | Nhóm trực tiếp chạy `pytest -v` (44/44 đạt) và chạy `tools/measure.py` đo trên hai máy thật trong mạng LAN |
| `data/domain_categories.csv`, `tests/data/test_domains.csv` | AI soạn | Nhóm kiểm chứng bộ 60 tên miền nghiệm thu qua cổng 53 thật (chặn đúng 30/30, cho qua đúng 30/30) |
| `README.md`, `docs/PRIVACY.md`, `docs/THREATMODEL.md` | AI soạn bản nháp | Nhóm rà soát nội dung và đối chiếu điều luật thực tế |
| `docs/BaoCao.docx`, `docs/BaoCaoKyThuatMang.pdf`, danh sách sửa báo cáo | AI soạn bản thảo & danh sách rà soát | Nhóm tự cài đặt, tự chạy đo trên hai máy thật, đối chiếu văn bản pháp luật (Luật 91/2025/QH15 Điều 24, Nghị định 356/2025/NĐ-CP), điền trung thực kết quả đo và các hạn chế phát hiện được |
| Video giải thích (`OGK_giai_thich.mp4`) & Video demo (`demo/video.mp4`) | AI soạn video giải thích; hỗ trợ cắt ghép & phụ đề Whisper cho video demo | Nhóm tự sắp xếp 17 cảnh demo trên hai máy thật và tự thuyết minh bằng giọng thật |

## 3. Đã kiểm chứng ra sao

Những việc nhóm đã tự chạy và kiểm chứng thực tế (trên máy phát triển và trên **hai máy thật trong mạng LAN ngày 26–27/12/2026**: Máy chủ Windows 11 i7-13620H 15,8 GB RAM Wi-Fi; Máy con Windows 10 Build 19045 i5-9400F 15,9 GB RAM mạng dây, cài bằng `OGK-Setup.exe` chạy Windows Service):

- [x] Chạy lại `pytest -v`: **44/44 bài kiểm thử đạt** (**35 kiểm thử đơn vị + 9 kịch bản tích hợp**), gồm kịch bản chạy Uvicorn + TLS thật, ghim chứng chỉ và lệnh khẩn qua WebSocket.
- [x] Cài dịch vụ thật bằng `OGK-Setup.exe` trên hai máy trong mạng LAN: ghép đôi, xuất báo cáo CSV, gửi/duyệt yêu cầu của trẻ, xem 3 màn hình minh bạch, nhật ký kiểm toán, và gỡ cài đặt bằng mật khẩu phụ huynh (khôi phục DNS & tường lửa về như cũ).
- [x] Hạn mức thời gian & khóa máy thật trên Windows 10: thử hạn mức 20 phút (đã dùng 14 phút), nhắc khi còn 1 phút, hiện 60 giây lưu bài, giải thích 3 giây rồi khóa Windows (64 giây sau khi hết hạn); đăng nhập lại khi hết giờ bị khóa lại sau 4,8 giây (thử 2 lần). Đồng thời phát hiện trên Windows 10 màn hình khóa vẫn bị tính giờ cho tới mốc 5 phút không thao tác.
- [x] DNS proxy ở cổng 53 thật & chống vượt rào DNS/DoT: kiểm chứng bộ 60 tên miền (chặn đúng 30/30, cho qua 30/30, 0 dương tính giả miền giáo dục); `nslookup` cổng 53 cho `facebook.com` (`127.0.0.1`), `www.google.com` (`forcesafesearch.google.com`), `use-application-dns.net` (không tồn tại), `olm.vn` & `tongdai111.vn` (IP thật). Đổi DNS bằng Administrator sang `8.8.8.8` được agent đặt lại `127.0.0.1` sau 19,1 giây kèm cảnh báo; hỏi thẳng `8.8.8.8`/`9.9.9.9` bị tường lửa chặn timeout; kết nối DoT `1.1.1.1:853` và `8.8.8.8:853` bị chặn (lỗi 10013).
- [x] Khôi phục tiến trình thật (M3/M5): giết dịch vụ `OGKAgent` bằng Administrator thì DNS hoạt động lại sau 8,3 giây; tắt Tray UI thì tự mở lại sau 15,1 giây.
- [x] Kịch bản đổi tên `C:\Windows\System32\notepad.exe` → `game.exe` trên Windows 11 thật: agent phát hiện theo SHA-256 và đóng tiến trình sau 0,1 giây.
- [x] Đo hiệu năng M4 trên hai máy thật & console: Windows Service lúc rảnh (60 mẫu, 4 tiến trình: CPU TB 1,44%, p95 4,70%, RAM TB 118,7 MB); DNS cổng 53 thật (60 mẫu: p50 = 33,6 ms, p95 = 41,6 ms, TB = 20,7 ms); độ trễ chính sách hai máy LAN (30 mẫu: p50 = 139,9 ms, p95 = 173,1 ms); độ trễ lệnh khẩn hai máy LAN (30 mẫu: p50 = 44,4 ms, p95 = 51,7 ms).
- [x] Đối chiếu trích dẫn pháp lý Chương 7 với Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 (Điều 24, khoản 2: mốc từ đủ 07 tuổi trở lên) và Nghị định 356/2025/NĐ-CP.

Những việc **chưa** được kiểm chứng trên máy thật (đã ghi rõ *"Chưa thử trên máy thật"* trong báo cáo):

- [ ] Thử dưới tài khoản **Standard** của trẻ và kiểm tra sau khi khởi động lại máy.
- [ ] Kịch bản ngoài lịch khóa trong 5 giây, nghỉ quá 5 phút không thao tác, đo sai số đếm giờ đủ 1 giờ liên tục, lùi đồng hồ 3 giờ trên máy thật, và hai bộ đếm nhóm độc lập trên máy thật.
- [ ] 4 ảnh chụp Wireshark ở M1.
- [ ] Các đường vòng còn lại ở M3 (DoH trình duyệt, VPN/proxy, gõ thẳng IP, Safe Mode, tài khoản Windows khác), CPU/RAM Windows Service lúc cao điểm (20 tab + 5 ứng dụng), kịch bản mất mạng & dừng máy chủ trên hai máy thật (M5), và hành vi sau khi máy ngủ lúc ngoại tuyến (M6).

## 4. Cam kết

Nhóm hiểu và giải thích được mọi phần mã nguồn nộp kèm, kể cả phần do AI tạo, và chịu trách nhiệm về tính đúng đắn của sản phẩm.

- **Nguyễn Tiến Tuấn** — MSSV: `25120013` — Chữ ký: .................................
- **Trần Hoàng Trí Dũng** — MSSV: `25120041` — Chữ ký: .................................
- **Đặng Khánh Bình** — MSSV: `25120025` — Chữ ký: .................................
