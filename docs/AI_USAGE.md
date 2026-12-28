# AI_USAGE — Khai báo sử dụng công cụ AI

> **Lưu ý:** Phần “đã kiểm chứng ra sao” chỉ ghi những việc nhóm thật sự đã tự chạy và kiểm chứng trên máy của nhóm; các mục còn đánh dấu `[ ]` là những phần chưa thử trên máy thật trước thời hạn nộp.

## 1. Công cụ

| Công cụ | Phiên bản / ngày | Dùng vào việc gì |
|---|---|---|
| Claude Code (Anthropic) | 12/11/2026 – 28/12/2026 | Sinh mã nguồn ban đầu, kiểm thử tự động, công cụ đo `tools/measure.py` và bộ đo bắt gói M1, bản vá tường lửa DNS (`2d355af`), bản vá nhịp Tray UI khi lùi đồng hồ (`1d7b1b8`), bản thảo tài liệu (`README.md`, `PRIVACY.md`, `THREATMODEL.md`), báo cáo đồ án (`docs/BaoCao.docx`), video giải thích (`OGK_giai_thich.mp4`), chụp 4 ảnh Wireshark từ gói `.pcap` nhóm bắt, dựng lại video demo từ bản quay gốc 4K và danh sách rà soát số liệu |
| Antigravity (Google Deepmind — Gemini) | 25/12/2026 – 28/12/2026 | Rà soát & cập nhật `docs/BaoCao.docx` (chèn ảnh, điền bảng số liệu, sửa đánh số bảng và cập nhật mục lục), đối chiếu điều luật Chương 7, chạy kiểm thử `pytest -v` & chụp ảnh kết quả, chạy phép đo console cục bộ, xuất `docs/BaoCaoKyThuatMang.pdf` và tổng hợp `docs/NhatKySuDungAI.docx` |

## 2. Phần nào do AI tạo

| Phần | Mức độ AI tham gia | Nhóm đã làm gì thêm |
|---|---|---|
| `server/` (FastAPI, mô hình dữ liệu, bảo mật, chính sách, báo cáo) | AI viết bản đầu | Nhóm chạy kiểm thử tự động (46/46 đạt), triển khai thật máy chủ trên Windows 11 trong mạng LAN để đo lường |
| `dashboard/` (template, CSS, JS) | AI viết bản đầu | Nhóm vận hành thật trên hai máy LAN, rà soát toàn bộ luồng giao diện và xuất CSV |
| `agent/` (dịch vụ, DNS proxy, đếm giờ, chặn ứng dụng, Tray UI, bộ cài, bản vá DNS `2d355af`, bản vá Tray UI `1d7b1b8`) | AI viết bản đầu & các bản vá | Nhóm đóng gói `OGK-Setup.exe`, cài dạng Windows Service trên máy con Windows 10 và đo đạc trên máy thật, nhờ đó lộ ra các lỗi mà kiểm thử tự động không thấy (như màn hình khóa Windows 10 vẫn tính giờ và lùi đồng hồ làm Tray UI đứng im khiến agent tự dừng) |
| `tests/` và `tools/measure.py` | AI viết | Nhóm trực tiếp chạy `pytest -v` (46/46 đạt) và chạy bộ đo trên hai máy thật trong mạng LAN qua hai đợt (27/12 và 28/12) |
| `data/domain_categories.csv`, `tests/data/test_domains.csv` | AI soạn | Nhóm kiểm chứng bộ 60 tên miền nghiệm thu qua cổng 53 thật (chặn đúng 30/30, cho qua đúng 30/30) |
| `README.md`, `docs/PRIVACY.md`, `docs/THREATMODEL.md` | AI soạn bản nháp | Nhóm rà soát nội dung và đối chiếu điều luật thực tế |
| `docs/BaoCao.docx`, `docs/BaoCaoKyThuatMang.pdf`, danh sách sửa báo cáo | AI soạn bản thảo & danh sách rà soát | Nhóm tự cài đặt, tự chạy đo và bắt gói `.pcap` trên hai máy thật, đối chiếu văn bản pháp luật (Luật 91/2025/QH15 Điều 24, Nghị định 356/2025/NĐ-CP), điền trung thực kết quả đo và các hạn chế phát hiện được |
| Video giải thích (`OGK_giai_thich.mp4`) & Video demo (`demo/video.mp4`, 7 phút 49 giây) | AI soạn video giải thích; hỗ trợ cắt ghép, dựng lại từ bản 4K & phụ đề Whisper cho video demo | Nhóm tự quay trên hai máy thật (có giới thiệu nhóm và cảnh hết giờ khóa máy) và tự thuyết minh bằng giọng thật |

## 3. Đã kiểm chứng ra sao

Những việc nhóm đã tự chạy và kiểm chứng thực tế (trên máy phát triển và trên **hai máy thật trong mạng LAN ngày 26–28/12/2026**: Máy chủ Windows 11 i7-13620H 15,8 GB RAM Wi-Fi; Máy con Windows 10 Build 19045 i5-9400F 15,9 GB RAM mạng dây, cài bằng `OGK-Setup.exe` chạy Windows Service):

- [x] Chạy lại `pytest -v`: **46/46 bài kiểm thử đạt** (**37 kiểm thử đơn vị + 9 kịch bản tích hợp**), gồm kịch bản chạy Uvicorn + TLS thật, ghim chứng chỉ, lệnh khẩn qua WebSocket và bài kiểm thử giữ nhịp Tray UI khi lùi đồng hồ.
- [x] Cài dịch vụ thật bằng `OGK-Setup.exe` trên hai máy trong mạng LAN: ghép đôi, xuất báo cáo CSV, gửi/duyệt yêu cầu của trẻ, xem 3 màn hình minh bạch, nhật ký kiểm toán, và gỡ cài đặt bằng mật khẩu phụ huynh (khôi phục DNS & tường lửa về như cũ).
- [x] Hạn mức thời gian & ngoài lịch khóa máy thật trên Windows 10: hết hạn mức thì hiện 60 giây lưu bài, giải thích 3 giây rồi khóa Windows sau 64 giây (đăng nhập lại bị khóa sau 4,8 giây); đang dùng mà hết khung giờ lịch tuần thì hiện 60 giây lưu bài và khóa sau 64,5 giây (đăng nhập lại ngoài lịch bị khóa sau 4,4 giây). Qua số liệu đo cũng lộ ra trên Windows 10 màn hình khóa vẫn bị tính giờ cho tới mốc 5 phút không thao tác.
- [x] Kịch bản lùi đồng hồ 3 giờ trên máy thật (ngày 28/12): lộ ra lỗi Tray UI hẹn giờ theo đồng hồ Windows làm dịch vụ tự dừng sau ~100 giây; sau khi vá (`1d7b1b8`) và đo lại trên máy thật thì đạt (sau 150 giây thời gian còn lại giảm đúng 150 giây từ 33644 xuống 33494 giây, máy chủ nhận cảnh báo chỉnh giờ, agent vẫn chạy).
- [x] Bắt gói DNS thật cho M1 (ngày 28/12) và trích xuất **4 ảnh Wireshark 4.6.11** (`docs/anh_M1/`, kèm tệp `.pcap` gốc): `facebook.com` → `127.0.0.1`, `www.google.com` → `CNAME forcesafesearch.google.com`, `use-application-dns.net` → `No such name`, và card mạng thật không lộ gói hỏi `facebook.com` ra ngoài.
- [x] DNS proxy ở cổng 53 thật & chống vượt rào DNS/DoT: kiểm chứng bộ 60 tên miền (chặn đúng 30/30, cho qua 30/30, 0 dương tính giả miền giáo dục); đổi DNS bằng Administrator sang `8.8.8.8` được agent đặt lại `127.0.0.1` sau 19,1 giây kèm cảnh báo; hỏi thẳng `8.8.8.8`/`9.9.9.9` bị tường lửa chặn timeout; kết nối DoT `1.1.1.1:853` và `8.8.8.8:853` bị chặn (lỗi 10013).
- [x] Ba kịch bản sự cố M5 trên hai máy thật (ngày 27–28/12): (1) **Mất mạng** (tắt card mạng 150 giây: nhận ra sau 58,3 giây, vẫn chặn `tiktok.com`, bộ đếm tăng 149 giây; bật lại nối sau 38,1 giây, sự kiện chặn gửi bù đúng 1 lần); (2) **Máy chủ dừng** (nhận ra sau 51,5 giây, vẫn chặn `facebook.com` và cho qua `olm.vn`, Tray UI báo ngoại tuyến; bật lại máy chủ nối lại sau 33,1 giây); (3) **Agent bị kết thúc** (giết dịch vụ bằng Administrator thì DNS hoạt động lại sau 8,3 giây; tắt Tray UI tự mở lại sau 15,1 giây).
- [x] Kịch bản đổi tên `C:\Windows\System32\notepad.exe` → `game.exe` trên Windows 11 thật: agent phát hiện theo SHA-256 và đóng tiến trình sau 0,1 giây.
- [x] Đo hiệu năng M4 trên hai máy thật: Windows Service lúc rảnh (60 mẫu, 4 tiến trình: CPU TB 1,44%, p95 4,70%, RAM TB 118,7 MB); DNS cổng 53 thật (60 mẫu: p50 = 33,6 ms, p95 = 41,6 ms, TB = 20,7 ms); độ trễ chính sách hai máy LAN (30 mẫu: p50 = 139,9 ms, p95 = 173,1 ms); độ trễ lệnh khẩn hai máy LAN (30 mẫu: p50 = 44,4 ms, p95 = 51,7 ms).
- [x] Đối chiếu trích dẫn pháp lý Chương 7 với Luật Bảo vệ dữ liệu cá nhân số 91/2025/QH15 (Điều 24, khoản 2: mốc từ đủ 07 tuổi trở lên) và Nghị định 356/2025/NĐ-CP.

Những việc **chưa** được kiểm chứng trên máy thật (đã ghi rõ *"Chưa thử trên máy thật"* trong báo cáo):

- [ ] Thử dưới tài khoản **Standard** của trẻ và kiểm tra sau khi khởi động lại máy.
- [ ] Hai bộ đếm nhóm độc lập, nghỉ quá 5 phút không thao tác, và đo sai số đếm giờ đủ 1 giờ liên tục.
- [ ] Các đường vòng còn lại ở M3 (DoH trình duyệt, VPN/proxy, gõ thẳng IP, Safe Mode, tài khoản Windows khác), CPU/RAM Windows Service lúc cao điểm (20 tab + 5 ứng dụng), và hành vi sau khi máy ngủ lúc ngoại tuyến (M6).

## 4. Cam kết

Nhóm hiểu và giải thích được mọi phần mã nguồn nộp kèm, kể cả phần do AI tạo, và chịu trách nhiệm về tính đúng đắn của sản phẩm.

- **Nguyễn Tiến Tuấn** — MSSV: `25120013`
- **Trần Hoàng Trí Dũng** — MSSV: `25120041` 
- **Đặng Khánh Bình** — MSSV: `25120025` 
