# PRIVACY — Dữ liệu, mục đích, thời hạn, người xem

Nguyên tắc: **tối thiểu dữ liệu**. Trường nào không giải thích được mục đích thì không có trong lược đồ.
Căn cứ: Luật Trẻ em 2016 (Điều 21, Điều 54), Nghị định 56/2017/NĐ-CP (bảo vệ trẻ em trên môi trường mạng),
Nghị định 13/2023/NĐ-CP (Điều 20: xử lý dữ liệu cá nhân của trẻ em cần sự đồng ý của cha mẹ/người giám hộ, và của trẻ từ đủ 7 tuổi).

## 1. Sự kiện sử dụng (bảng `events`)

| Trường | Ví dụ | Mục đích | Thời hạn lưu | Ai xem được |
|---|---|---|---|---|
| `ts` | 1794449441 | Xếp sự kiện theo thời gian, vẽ báo cáo theo ngày/tuần | 90 ngày | Phụ huynh của trẻ, chính trẻ |
| `device_id` | 9fbd52… | Biết sự kiện từ máy nào khi trẻ có nhiều máy | 90 ngày | Phụ huynh (dạng tên máy) |
| `child_id` | 2 | Gắn sự kiện với đúng hồ sơ trẻ; kiểm tra quyền sở hữu | 90 ngày | Hệ thống |
| `type` | `blocked_domain` | Phân loại: mở/đóng ứng dụng, truy vấn tên miền, bị chặn, cảnh báo, khóa, yêu cầu, nới hạn | 90 ngày | Phụ huynh, trẻ |
| `subject` | `youtube.com`, `chrome.exe` | Top 10 ứng dụng/tên miền, lý do chặn. **Chỉ tên tệp thực thi hoặc tên miền cấp hai** — máy chủ từ chối giá trị có dạng URL/đường dẫn | 90 ngày | Phụ huynh, trẻ |
| `duration_sec` | 420 | Thời lượng dùng từng ứng dụng | 90 ngày | Phụ huynh, trẻ |
| `policy_id` | 17 | Biết luật nào đang áp dụng lúc đó (giải thích được hành động — NT4) | 90 ngày | Phụ huynh, trẻ |
| `uid` (kỹ thuật) | chuỗi ngẫu nhiên | Khóa chống trùng khi đồng bộ theo lô sau lúc mất mạng; không mang thông tin về trẻ | 90 ngày | Hệ thống |

## 2. Dữ liệu khác

| Dữ liệu | Mục đích | Thời hạn lưu | Ai xem được |
|---|---|---|---|
| Tên gọi của trẻ (mã hóa AES-GCM), năm sinh | Hiển thị hồ sơ; chọn chính sách theo độ tuổi | Đến khi phụ huynh xóa hồ sơ | Phụ huynh |
| Tổng số giây dùng máy theo ngày, theo nhóm ứng dụng (`daily_usage`) | Tính hạn mức liên thiết bị, biểu đồ | 90 ngày | Phụ huynh, trẻ |
| Yêu cầu của trẻ: loại, đối tượng, lời nhắn (mã hóa AES-GCM), trả lời của phụ huynh | Quyền lên tiếng của trẻ (NT3) | 90 ngày | Phụ huynh, trẻ |
| Thiết bị: tên máy, băm SHA-256 của dấu vân tay máy, băm refresh token, lần liên lạc cuối, trạng thái | Xác thực thiết bị, thu hồi, hiển thị trực tuyến/ngoại tuyến | Đến khi gỡ thiết bị | Phụ huynh |
| Mã ghép + IP lúc tạo | Ghi nhận sự đồng ý của cha mẹ khi ghép thiết bị | 1 ngày sau khi hết hạn (bản ghi đồng ý nằm trong nhật ký) | Phụ huynh |
| Chính sách và các phiên bản | Áp dụng luật; truy vết thay đổi | Đến khi xóa hồ sơ | Phụ huynh, trẻ |
| Nhật ký kiểm toán: ai, lúc nào, IP, giá trị cũ/mới | Trách nhiệm giải trình của phụ huynh; minh bạch hai chiều (NT5) | 365 ngày | Phụ huynh (đủ), trẻ (không gồm IP) |
| Tài khoản phụ huynh: email, tên hiển thị, băm Argon2id của mật khẩu | Đăng nhập | Đến khi xóa tài khoản | Phụ huynh đó; admin thấy email và trạng thái |
| Phiên đăng nhập: băm token, IP, hạn | Quản lý phiên, đăng xuất phía máy chủ | 12 giờ | Hệ thống |

Trên máy của trẻ (`C:\ProgramData\OGK`, chỉ SYSTEM/Administrators ghi được): bản sao chính sách đã ký, hàng đợi sự kiện
chưa gửi, bộ đếm theo ngày, token thiết bị (bảo vệ bằng DPAPI). Sự kiện bị xóa khỏi máy ngay sau khi máy chủ nhận.

## 3. Những thứ ứng dụng KHÔNG thu thập

URL đầy đủ · tiêu đề cửa sổ · nội dung gõ phím · ảnh chụp màn hình · nội dung tin nhắn, email, tài liệu · âm thanh, hình ảnh ·
vị trí · danh bạ · lịch sử trình duyệt. Tray UI chỉ đọc *thời điểm* thao tác gần nhất (để biết máy có đang được dùng)
và *PID* của cửa sổ phía trước (để lấy tên tệp thực thi).

## 4. Chia sẻ và xóa

- Không gửi dữ liệu cho bên thứ ba. Dashboard không tải mã từ CDN. Truy vấn DNS được chuyển tiếp tới máy chủ DNS mà mạng
  của gia đình cấp (DHCP); máy chủ công cộng chỉ là dự phòng khi DNS đó không trả lời.
- **Tự động xóa**: tác vụ nền trên máy chủ chạy mỗi 6 giờ, xóa dữ liệu quá 90 ngày; agent cũng tự xóa bộ đệm quá hạn.
- **“Xóa toàn bộ dữ liệu của con tôi”** (tab Dữ liệu): xóa ngay sự kiện, thống kê, yêu cầu trên máy chủ và gửi lệnh `wipe`
  để agent xóa bộ đệm. Bộ đếm của riêng ngày hôm nay được giữ để việc xóa dữ liệu không thành cách đặt lại hạn mức.
- Vai trò `admin` chỉ quản lý tài khoản và xem số liệu tổng, không xem được dữ liệu của trẻ nào.

---

# Bản dành cho em đọc 🧭

**Ứng dụng la bàn ở góc màn hình là gì?**
Là ứng dụng ba mẹ cài để cùng em dùng máy tính cho hợp lý. Nó không chạy lén: khi nó chạy, em luôn thấy hình tròn có số ở góc màn hình.

**Nó biết gì về em?**
- Em mở ứng dụng nào và dùng bao lâu (ví dụ: “Chrome, 20 phút”).
- Em vào trang web nào, chỉ phần tên (ví dụ: “youtube.com”), không biết em xem bài nào.
- Hôm nay em dùng máy bao nhiêu phút.
- Lúc nào có ứng dụng hay trang web bị chặn, lúc nào em xin thêm giờ.

**Nó KHÔNG làm gì?**
- Không đọc tin nhắn, thư, bài làm của em.
- Không ghi lại em gõ phím gì.
- Không chụp màn hình, không bật camera, không bật micro.

**Ai xem được?**
Chỉ ba mẹ và em. Em xem đúng những gì ba mẹ xem ở mục **“Hôm nay em đã dùng gì”**.

**Em có quyền gì?**
- Biết vì sao một thứ bị chặn và ai đặt luật đó.
- Xem ba mẹ đã đổi luật gì ở mục **“Ba mẹ đã đổi luật gì”**.
- Bấm **“Xin thêm giờ”** hoặc **“Em nghĩ trang này bị chặn nhầm”** để nói với ba mẹ. Ba mẹ sẽ trả lời em.
- Sau 90 ngày, những gì ứng dụng ghi lại sẽ tự xóa.

**Khi em cần giúp đỡ**
Em luôn gọi được **111** (Tổng đài bảo vệ trẻ em, miễn phí), 113, 114, 115 và vào được trang web của trường, kể cả khi hết giờ dùng máy.
