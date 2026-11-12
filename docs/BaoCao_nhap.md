# Báo cáo đồ án — BẢN NHÁP DÀN Ý

**Đề tài:** Xây dựng ứng dụng hỗ trợ quản lý việc sử dụng máy tính của trẻ em — “Công cụ đồng hành, không phải phần mềm theo dõi lén”.

> Dàn ý để nhóm phát triển thành `docs/BaoCao.docx` (20–30 trang). Chỗ ghi **[NHÓM]** là phần nhóm phải tự viết/điền.

## 1. Giới thiệu (1–2 trang)
- Bối cảnh, mục tiêu, phạm vi (Windows 10/11, trẻ 6–11 tuổi, môi trường LAN/lab).
- Sáu nguyên tắc minh bạch NT1–NT6 và danh mục cấm; cách sản phẩm đáp ứng (bảng ở mục 4).
- **[NHÓM]** Thành viên, phân công, tự đánh giá đóng góp theo phần trăm.

## 2. Kiến trúc hệ thống (3–4 trang) — LO1
- Sơ đồ tổng thể (README). Bốn thành phần: Agent–Service, Agent–Tray UI, Server, Dashboard; kho dữ liệu cục bộ.
- Vì sao tách Service (SYSTEM) và Tray UI (quyền user): dịch vụ ở session 0 không vẽ giao diện, không đọc được trạng thái nhập liệu của phiên người dùng;
  Tray UI báo `idle`, `locked`, `fg_pid` mỗi giây qua HTTP 127.0.0.1 có token.
- Mô hình dữ liệu 1 phụ huynh : n trẻ : m thiết bị (`server/ogk_server/models.py`) — vẽ ERD **[NHÓM]**.

## 3. Đặc tả giao thức (4–5 trang) — LO1
| Bước | Yêu cầu | Phản hồi | Ghi chú |
|---|---|---|---|
| Ghép đôi | `POST /api/enroll {code, fingerprint, device_name}` | `device_id`, `access_token` (15 phút), `refresh_token`, `policy_public_key`, `server_time` | Mã 8 ký tự, hạn 10 phút, dùng một lần; là điểm ghi nhận sự đồng ý của cha mẹ (NĐ 13/2023) |
| Làm mới token | `POST /api/token/refresh` | cặp token mới (xoay vòng refresh) | 401 nếu thiết bị bị thu hồi |
| Nhịp tim 60 giây | `POST /api/heartbeat {policy_version, day, used_today_sec, group_used, status, alerts}` | `server_time`, `policy_version`, `commands[]`, `used_other_devices_sec` | Lệch phiên bản → `GET /api/policy` |
| Chính sách | `GET /api/policy` | `{policy, signature}` | Chữ ký Ed25519 trên JSON chuẩn hóa |
| Sự kiện | `POST /api/events {events[≤500]}` | `{accepted, duplicates, rejected}` | `uid` là khóa chống trùng |
| Lệnh khẩn | `WS /api/ws` (Bearer trong header bắt tay) | `{type: command}` → agent trả `{type: ack}` | lock / unlock / add_time / wipe |
| Tiếng nói của trẻ | `POST /api/requests`, `GET /api/requests` | | more_time / unblock |
| Minh bạch | `GET /api/child/report`, `GET /api/child/audit` | | Vai trò child-view |
| Gỡ cài đặt | `POST /api/device/uninstall {password}` | | Ghi sự kiện gỡ |

- Sơ đồ tuần tự cho: ghép đôi, nhịp tim + đổi chính sách, lệnh khẩn, đồng bộ sau ngoại tuyến **[NHÓM vẽ]**.
- Chế độ ngoại tuyến và quyết định “chính sách hết hạn” (README mục 4) — nêu lập luận fail-open so với fail-closed.

## 4. Hiện thực chức năng (6–8 trang) — LO2
- **F1** máy trạng thái `ok → grace → locked` (`core._advance_state`), cảnh báo 10/5/1 phút, đếm thời gian dùng thật, lịch 7×48.
- **F2** kiểm soát ứng dụng (tên + SHA-256 + tên gốc), DNS proxy và thứ tự quyết định (`dnsfilter.decide`), phân loại 6 nhóm, SafeSearch, DoH.
- **F3** lược đồ sự kiện, báo cáo, màn hình của trẻ, lưu trữ 90 ngày, xóa toàn bộ.
- **F4** phiên bản + chữ ký chính sách, nhật ký kiểm toán, lệnh khẩn.
- Bảng đối chiếu NT1–NT6 ↔ chỗ hiện thực trong mã **[NHÓM hoàn thiện]**:

| Nguyên tắc | Hiện thực |
|---|---|
| NT1 | Biểu tượng khay bắt buộc (`tray.py`), thông báo lúc khởi động, màn hình “Ứng dụng này ghi nhận gì về em” |
| NT2 | Lược đồ sự kiện 7 trường; `registrable()` rút về tên miền cấp hai; máy chủ từ chối `subject` dạng URL |
| NT3 | “Xin thêm giờ”, “Em nghĩ trang này bị chặn nhầm”; phụ huynh trả lời ở tab Yêu cầu; trẻ xem phản hồi |
| NT4 | Thông báo khi chặn ứng dụng/trang web nêu lý do và người đặt luật; trang giải thích tại 127.0.0.1; màn hình trước khi khóa |
| NT5 | `/api/child/report` dùng chung hàm `build_report` với dashboard; `/api/child/audit` |
| NT6 | `PERMANENT_EXEMPT` ghi cứng ở agent và máy chủ; khóa bằng màn hình khóa chuẩn của Windows |

## 5. Bảo mật và quyền riêng tư (4–5 trang) — LO4
- Tóm tắt F5 theo từng hạng mục, dẫn tới `docs/THREATMODEL.md` (STRIDE 14 mối đe dọa, checklist ASVS) và `docs/PRIVACY.md`.
- Hai kịch bản bắt buộc: “chính trẻ là người tấn công” (T1–T4) và “stalkerware” (T10).

## 6. Khung pháp lý Việt Nam và quyết định thiết kế (2–3 trang) — LO5
> **[NHÓM]** đối chiếu lại số điều khoản với văn bản gốc trước khi nộp.

| Văn bản | Nội dung liên quan | Quyết định thiết kế trong mã nguồn |
|---|---|---|
| Luật Trẻ em 2016 — quyền bí mật đời sống riêng tư (Điều 21); bảo vệ trẻ em trên môi trường mạng (Điều 54) | Trẻ có quyền riêng tư; cha mẹ có trách nhiệm bảo vệ, hướng dẫn | Chỉ thu siêu dữ liệu; không đọc nội dung; trẻ được biết và được xem dữ liệu |
| Nghị định 56/2017/NĐ-CP (chương về bảo vệ trẻ em trên môi trường mạng) | Bảo đảm an toàn thông tin cá nhân của trẻ; công cụ bảo vệ trẻ | Chính sách mặc định theo độ tuổi; danh sách miễn chặn Tổng đài 111 |
| Luật An ninh mạng 2018 (Điều 29) | Bảo vệ trẻ em trên không gian mạng | Lọc theo nhóm nội dung, SafeSearch |
| Nghị định 13/2023/NĐ-CP (Điều 20) | Xử lý dữ liệu cá nhân của trẻ em cần sự đồng ý của cha mẹ/người giám hộ, và của trẻ từ đủ 7 tuổi; quyền rút lại, quyền xóa | Tick đồng ý + nhật ký khi tạo mã ghép; nút xóa toàn bộ dữ liệu; lưu 90 ngày; PRIVACY.md. **Hạn chế:** chưa ghi nhận riêng sự đồng ý của trẻ từ 7 tuổi (mới dừng ở mức thông báo và giải thích) — nêu là hướng phát triển |
| Luật Bảo vệ dữ liệu cá nhân 2025 | **[NHÓM]** kiểm tra hiệu lực và các điều về dữ liệu trẻ em | |

## 7. Kiểm thử và đo lường (3–4 trang) — LO6
- 33 unit test + 9 kịch bản tích hợp; ảnh chụp kết quả `pytest -v` **[NHÓM chụp]**.
- Bảng tiêu chí nghiệm thu F1/F2 ↔ test tương ứng ↔ kết quả thử tay trên máy thật **[NHÓM]**.
- Tóm tắt số liệu M4, kịch bản M5 (chi tiết ở phụ lục).

## 8. Hạn chế và hướng phát triển (1 trang)
- VPN/truy cập bằng IP; token cục bộ đọc được trong phiên của trẻ; chưa có TOTP, WFP, PDF; chưa ghi nhận sự đồng ý của trẻ ≥ 7 tuổi; SQLite đơn máy.

## 9. Tài liệu tham khảo **[NHÓM]**
