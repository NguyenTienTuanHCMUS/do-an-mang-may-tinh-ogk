# THREATMODEL — Mô hình mối đe dọa (STRIDE) và checklist ASVS

## 1. Tài sản và ranh giới tin cậy

| Tài sản | Nơi lưu | Vì sao cần bảo vệ |
|---|---|---|
| Dữ liệu sử dụng của trẻ (sự kiện, thống kê, yêu cầu) | SQLite trên máy chủ; hàng đợi trên máy trẻ | Dữ liệu cá nhân của trẻ em |
| Chính sách (hạn mức, lịch, danh sách) | Máy chủ; bản sao đã ký trên máy trẻ | Bị sửa = vô hiệu hóa hoặc lạm dụng kiểm soát |
| Tài khoản phụ huynh, phiên đăng nhập | Máy chủ | Chiếm được = xem dữ liệu và điều khiển máy trẻ |
| Token thiết bị, khóa ký chính sách, khóa AES | Máy trẻ (DPAPI) / máy chủ (tệp, biến môi trường) | Giả mạo thiết bị, giả mạo chính sách, đọc trường nhạy cảm |

Ranh giới tin cậy: (1) phiên Windows của trẻ ↔ dịch vụ SYSTEM; (2) máy trẻ ↔ máy chủ qua mạng; (3) trình duyệt phụ huynh ↔ máy chủ;
(4) phụ huynh A ↔ phụ huynh B trên cùng máy chủ.

Tác nhân: **trẻ** (người dùng cục bộ, quyền Standard, có thời gian và động cơ), người trong cùng mạng LAN, phụ huynh khác trên hệ thống,
**người cài đặt có ý đồ xấu** (dùng sản phẩm để theo dõi người lớn), kẻ tấn công từ Internet.

## 2. Bảng STRIDE

| # | Loại | Mối đe dọa | Biện pháp trong mã nguồn | Rủi ro còn lại |
|---|---|---|---|---|
| T1 | Tampering / EoP | **Chính trẻ là người tấn công**: kết thúc tiến trình agent, sửa tệp cấu hình, xóa CSDL cục bộ | Agent là dịch vụ LocalSystem (trẻ là Standard user nên không dừng được); Service Recovery tự khởi động lại sau 5 giây; `C:\ProgramData\OGK` đặt ACL chỉ SYSTEM/Administrators ghi; mã nguồn agent nằm trong `Program Files` (chỉ đọc) | Trẻ có mật khẩu quản trị thì vô hiệu hóa được — nằm ngoài khả năng của phần mềm; README yêu cầu tài khoản trẻ là Standard |
| T2 | Tampering | **Trẻ chỉnh đồng hồ** để kéo dài thời gian hoặc sang ngày mới | Đếm bằng đồng hồ đơn điệu; thời gian hiệu dụng neo theo máy chủ mỗi nhịp tim; khởi động lại không cho thời gian lùi; lệch > 120 giây ghi cảnh báo `clock_tamper` vào nhật ký (`timekeeper.EffectiveClock`) | Chỉnh giờ tiến trong BIOS khi máy tắt và đang ngoại tuyến: được chấp nhận đến lần nối mạng kế tiếp |
| T3 | Tampering | **Trẻ vượt lọc DNS**: đổi DNS, bật DoH/DoT, VPN, gõ thẳng IP | DNS của card mạng bị trỏ về 127.0.0.1 và tự đặt lại mỗi 30 giây (có cảnh báo); tường lửa chặn mọi truy vấn DNS (cổng 53, cả IPv6) đi thẳng ra ngoài từ người đang ngồi máy, chỉ agent được hỏi upstream; chặn cổng 853 (DoT); chặn điểm cuối DoH + canary; trẻ không có quyền đổi DNS | VPN/proxy và truy cập bằng IP không chặn được ở tầng DNS — nêu rõ ở M3, đề xuất chặn cài đặt VPN bằng luật ứng dụng |
| T4 | Spoofing | **Trẻ giả Tray UI** báo “máy đang nghỉ” để không bị tính giờ, hoặc kết thúc Tray UI | API cục bộ chỉ nghe 127.0.0.1, cần token (tệp chỉ đọc), kiểm tra `Host`; Tray UI vắng mặt thì dịch vụ coi như đang dùng máy và mở lại Tray UI | Trẻ biết lập trình đọc được token (cùng phiên người dùng) và có thể gửi báo cáo giả. Chấp nhận với nhóm 6–11 tuổi; hướng khắc phục: named pipe kiểm tra chữ ký tiến trình gọi |
| T5 | Tampering | **Sửa chính sách** trên đường truyền hoặc trong bộ đệm cục bộ; phát lại chính sách cũ dễ dãi hơn | Chính sách ký Ed25519, agent kiểm chữ ký lúc nhận và lúc nạp từ bộ đệm; từ chối sai chữ ký, sai `child_id`, phiên bản thấp hơn (`core.accept_policy`); khóa bí mật chỉ ở máy chủ | Lộ khóa ký ở máy chủ |
| T6 | Spoofing / Info disclosure | **Tấn công xen giữa** trong LAN (máy chủ giả, đọc dữ liệu) | TLS 1.2+; agent chỉ tin đúng chứng chỉ đã ghim lúc ghép đôi, so SHA-256 ở mọi kết nối HTTPS và WebSocket; không dùng kho CA hệ điều hành (`client.py`) | Phụ huynh nhập sai dấu vân tay lúc ghép (agent sẽ từ chối, không ghép nhầm) |
| T7 | Spoofing | **Đoán mật khẩu / nhồi thông tin đăng nhập** tài khoản phụ huynh | Argon2id; tối thiểu 10 ký tự; khóa 15 phút sau 5 lần sai; rate limit theo IP; thông báo lỗi chung; băm giả chống dò tài khoản theo thời gian | Chưa có TOTP |
| T8 | EoP / Info disclosure | **IDOR**: phụ huynh B đổi `child_id`/`device_id` trên URL để xem hoặc điều khiển con của phụ huynh A | Mọi truy vấn lọc theo `parent_id` của phiên (`own_child`, `own_device`, `own_request`), trả 404; token thiết bị chỉ đọc dữ liệu của đúng trẻ; kiểm thử `test_idor_csrf_and_role_checks` | — |
| T9 | Tampering | **CSRF / chiếm phiên** dashboard | Cookie HttpOnly + Secure + SameSite=Lax; CSRF token theo phiên cho mọi POST; phiên lưu phía máy chủ, hết hạn 12 giờ, đăng xuất là xóa; CSP `script-src 'self'`, `frame-ancestors 'none'` | XSS: Jinja2 tự escape; không có nội dung HTML do người dùng nhập |
| T10 | Info disclosure / lạm dụng | **Stalkerware**: sản phẩm bị dùng để theo dõi lén người lớn (vợ/chồng, nhân viên) | Không có chế độ ẩn: biểu tượng khay bắt buộc, không hiển thị được thì agent tự dừng; thông báo lúc khởi động; dịch vụ có tên và mô tả rõ ràng; không thu nội dung (không phím, không màn hình, không URL); người bị giám sát xem được toàn bộ dữ liệu và nhật ký; gỡ được bằng quyền Administrator; tài liệu nêu phạm vi hợp pháp | Người có quyền quản trị máy vẫn có thể sửa mã nguồn — không phần mềm nguồn mở nào ngăn được; thiết kế bảo đảm bản gốc vô dụng cho việc theo dõi lén |
| T11 | Repudiation | Phụ huynh chối đã đổi luật / trẻ chối đã gửi yêu cầu | Nhật ký kiểm toán: ai, lúc nào, IP, giá trị cũ và mới; trẻ xem được; yêu cầu của trẻ lưu kèm phản hồi | Nhật ký chưa có chuỗi băm chống sửa ở mức CSDL |
| T12 | DoS | Làm ngập API / gửi vô số yêu cầu “xin thêm giờ” / agent chết làm mất mạng | Rate limit theo IP; tối đa 20 yêu cầu chờ mỗi trẻ; lô sự kiện ≤ 500; khi agent dừng thì trả DNS về cũ, SCM khởi động lại agent | Máy chủ đơn tiến trình, SQLite: đủ cho quy mô gia đình/lab |
| T13 | Info disclosure | Lộ CSDL máy chủ (mất máy, sao lưu rơi ra ngoài) | Tên trẻ và lời nhắn mã hóa AES-256-GCM, khóa trong biến môi trường; mật khẩu Argon2id; token chỉ lưu dạng băm; dấu vân tay máy chỉ lưu băm; dữ liệu tối thiểu và tự xóa sau 90 ngày | `subject` của sự kiện để dạng rõ (cần cho thống kê) |
| T14 | An toàn của trẻ | Luật quá chặt khiến trẻ không gọi được trợ giúp | Danh sách miễn chặn vĩnh viễn ghi cứng trong agent và máy chủ (111, cơ quan giáo dục, cổng trường); khóa máy dùng màn hình khóa chuẩn của Windows, không can thiệp chức năng khẩn cấp; mất máy chủ không khóa hẳn máy | — |

## 3. Checklist OWASP ASVS (rút gọn, mức 1–2)

| Mục ASVS | Yêu cầu | Trạng thái | Ghi chú |
|---|---|---|---|
| V2.1 | Mật khẩu ≥ 10 ký tự (đề yêu cầu), không cắt ngắn | ✅ | `config.MIN_PASSWORD_LEN` |
| V2.2 | Chống dò mật khẩu: khóa tạm, rate limit | ✅ | 5 lần / 15 phút, 10 yêu cầu đăng nhập/phút/IP |
| V2.4 | Băm mật khẩu bằng hàm chuyên dụng | ✅ | Argon2id (argon2-cffi) |
| V2.8 | Xác thực đa yếu tố | ⬜ | TOTP là điểm cộng, chưa làm |
| V3.2 | Token phiên ngẫu nhiên ≥ 128 bit, chỉ lưu băm | ✅ | `secrets.token_urlsafe(32)`, SHA-256 |
| V3.3 | Hết hạn phiên, đăng xuất hủy phía máy chủ | ✅ | 12 giờ |
| V3.4 | Cookie HttpOnly, Secure, SameSite | ✅ | kiểm thử `test_login_lockout_session_cookie_and_logout` |
| V4.1 | Kiểm tra quyền ở phía máy chủ cho mọi yêu cầu | ✅ | dependency `get_ctx`, `current_device` |
| V4.2 | Chống IDOR | ✅ | lọc theo chủ sở hữu ở tầng truy vấn |
| V4.2.2 | Chống CSRF | ✅ | token theo phiên + SameSite |
| V5.1 | Kiểm tra dữ liệu vào | ✅ | Pydantic cho API, `validate_body` cho chính sách |
| V5.3 | Mã hóa đầu ra chống XSS, truy vấn tham số hóa | ✅ | Jinja2 autoescape, SQLAlchemy |
| V6.2 | Thuật toán mật mã chuẩn, khóa không hardcode | ✅ | AES-256-GCM, Ed25519, HMAC-SHA256; khóa trong `.env`/tệp khóa |
| V7.1 | Nhật ký không chứa bí mật | ✅ | không ghi mật khẩu, token |
| V7.2 | Ghi nhận sự kiện bảo mật | ✅ | khóa tài khoản, thay đổi chính sách, cảnh báo từ agent |
| V8.3 | Dữ liệu cá nhân: tối thiểu, có xóa | ✅ | 90 ngày, nút xóa toàn bộ |
| V9.1 | TLS cho mọi kết nối | ✅ | agent từ chối HTTP; `--http` chỉ để thử dashboard trên localhost |
| V9.2 | Xác thực chứng chỉ máy chủ | ✅ | ghim chứng chỉ |
| V13.2 | API: xác thực token, giới hạn kích thước | ✅ | Bearer 15 phút, giới hạn lô |
| V14.4 | Header bảo mật HTTP | ✅ | CSP, X-Frame-Options, nosniff, HSTS |
