# Báo cáo kỹ thuật hệ thống và mạng (phụ lục M1–M6) — BẢN NHÁP

> Phần có ký hiệu **[NHÓM ĐO]** là số liệu, ảnh chụp hoặc kết quả thử nghiệm mà nhóm phải tự thực hiện trên máy thật rồi điền vào.
> Khi hoàn thiện, xuất tệp này thành `docs/BaoCaoKyThuatMang.pdf`.

## M1. Sơ đồ luồng gói tin khi trẻ mở một trang bị chặn

Ví dụ: trẻ gõ `facebook.com` (nhóm “Mạng xã hội”, bị chặn theo chính sách mặc định 6–11 tuổi).

```
Trình duyệt            Stub resolver (Windows       OGK-Agent: DNS proxy            Upstream DNS
(Chrome/Edge)          DNS Client, dnscache)        127.0.0.1:53 (UDP/TCP)          (DHCP cấp)
     │  getaddrinfo("facebook.com")  │                        │                          │
     │──────────────────────────────►│                        │                          │
     │                               │ UDP 53: A? facebook.com│                          │
     │                               │───────────────────────►│                          │
     │                               │                        │ 1. chuẩn hóa tên         │
     │                               │                        │ 2. miễn chặn vĩnh viễn?  không
     │                               │                        │ 3. DoH/canary?           không
     │                               │                        │ 4. danh sách cho phép?   không
     │                               │                        │ 5. danh sách chặn?       không
     │                               │                        │ 6. phân loại: facebook.com → social
     │                               │                        │    social ∈ blocked_categories → CHẶN
     │                               │                        │   (KHÔNG có gói nào đi ra upstream)
     │                               │ A 127.0.0.1, TTL 10    │                          │
     │                               │◄───────────────────────│── ghi blocked_domain ──► hàng đợi sự kiện
     │◄──────────────────────────────│                        │── thông báo ──► Tray UI: lý do + ai đặt luật
     │  TCP 127.0.0.1:80 (HTTP)  ──► trang giải thích của agent ("Trang facebook.com đã bị chặn vì ...")
     │  TCP 127.0.0.1:443 (HTTPS) ─► bị từ chối kết nối; Tray UI vẫn hiện thông báo giải thích
```

Với tên miền được phép, bước 6 trả “cho phép” và proxy chuyển nguyên gói truy vấn tới upstream, lưu đệm theo TTL (5–300 giây),
rồi trả câu trả lời về cho stub resolver. Với công cụ tìm kiếm, proxy trả `CNAME forcesafesearch.google.com` kèm bản ghi A của miền đó.

Mã nguồn tương ứng: `agent/ogk_agent/dnsfilter.py` (hàm `decide`), `agent/ogk_agent/dnsproxy.py` (hàm `resolve`).

**[NHÓM ĐO]** Ảnh chụp Wireshark (bắt trên giao diện *Adapter for loopback traffic capture*, bộ lọc `udp.port == 53`):
- Ảnh 1: truy vấn `A facebook.com` và phản hồi `A 127.0.0.1`.
- Ảnh 2: truy vấn `A www.google.com` và phản hồi `CNAME forcesafesearch.google.com`.
- Ảnh 3: truy vấn `use-application-dns.net` và phản hồi `NXDOMAIN`.
- Ảnh 4 (card mạng thật): chỉ thấy truy vấn của tên miền được phép đi tới upstream.

## M2. So sánh các phương án chặn

| Tiêu chí | Tệp `hosts` | **DNS proxy cục bộ (đã chọn)** | Proxy HTTP(S) cục bộ | Bộ lọc WFP (driver/callout) |
|---|---|---|---|---|
| Độ chính xác | Chỉ khớp đúng từng tên, không có ký tự đại diện → sót tên miền con | Theo tên miền và toàn bộ tên miền con; phân loại theo nhóm | Cao nhất: tới đường dẫn URL | Theo IP/cổng/ứng dụng; theo tên miền phải tự ánh xạ |
| Chặn được HTTPS | Có (ở mức tên miền) | Có (ở mức tên miền, trước khi TLS bắt đầu) | Chỉ khi cài CA gốc và giải mã TLS (MITM) | Có ở mức IP/SNI |
| Chi phí hiện thực | Rất thấp | Trung bình (vài trăm dòng Python) | Cao; phải quản lý chứng chỉ, dễ hỏng ứng dụng ghim chứng chỉ | Rất cao; cần ký driver, viết C/C++ |
| Khả năng bị vượt | Rất dễ nếu có quyền sửa tệp; không chống được DoH | Đổi DNS, DoH/DoT, VPN, gõ IP — phần lớn đối phó được (M3) | VPN, ứng dụng không theo proxy hệ thống | Khó vượt nhất khi không có quyền quản trị |
| Ảnh hưởng hiệu năng | Không đáng kể; tệp lớn làm chậm DNS Client | Thêm một chặng cục bộ, có bộ đệm (xem M4) | Mọi lưu lượng web đi qua proxy → trễ rõ | Thấp (chạy trong nhân) |
| Quyền riêng tư | Không thấy gì | Chỉ thấy tên miền | **Thấy toàn bộ URL và nội dung** | Thấy siêu dữ liệu kết nối |

**Vì sao chọn DNS proxy cục bộ:** (1) chặn được HTTPS mà không phải giải mã — phù hợp nguyên tắc tối thiểu dữ liệu (NT2): agent chỉ biết
tên miền, không biết URL hay nội dung; (2) hỗ trợ tên miền con và phân loại theo nhóm, điều tệp `hosts` không làm được;
(3) cưỡng chế SafeSearch đúng cách các công cụ tìm kiếm công bố (bản ghi CNAME); (4) chi phí vừa với đồ án 6 tuần, viết bằng Python thuần;
(5) minh bạch: trả địa chỉ trang giải thích thay vì giả lỗi mạng. Điểm yếu (vượt bằng VPN/IP) được nêu rõ và bù bằng các lớp ở M3.

## M3. Phân tích đường vòng (bypass)

| # | Kỹ thuật | Mô tả | Biện pháp trong sản phẩm | Kết quả thử nghiệm thực tế |
|---|---|---|---|---|
| 1 | Đổi DNS thủ công | Vào thiết lập card mạng đặt DNS 8.8.8.8 | Tài khoản Standard không đổi được; agent kiểm tra mỗi 30 giây và đặt lại 127.0.0.1, ghi cảnh báo `dns_changed`; tường lửa chặn mọi truy vấn DNS (cổng 53, cả IPv6) đi thẳng ra ngoài từ người đang ngồi máy, chỉ agent được hỏi upstream | **[NHÓM ĐO]** |
| 2 | DNS-over-HTTPS | Bật “Secure DNS” trong Chrome/Firefox | Chặn 20 điểm cuối DoH phổ biến (NXDOMAIN); trả NXDOMAIN cho canary `use-application-dns.net` để Firefox tự tắt DoH; Chrome ở chế độ tự động chỉ nâng cấp khi DNS hệ thống hỗ trợ DoH (127.0.0.1 thì không). Khuyến nghị đặt chính sách trình duyệt `DnsOverHttpsMode=off` | **[NHÓM ĐO]** bật DoH với nhà cung cấp tùy chỉnh và ghi lại |
| 3 | DNS-over-TLS | Ứng dụng tự mở TCP 853 | Luật tường lửa `OGK-Block-DoT` chặn TCP 853 ra ngoài | **[NHÓM ĐO]** |
| 4 | VPN / proxy công cộng | Cài VPN hoặc dùng web proxy | Không chặn được ở tầng DNS. Đối phó: tài khoản Standard không cài được VPN cần driver; thêm luật chặn tên ứng dụng VPN; miền của web proxy có thể đưa vào danh sách chặn | **[NHÓM ĐO]** — **rủi ro còn lại, chấp nhận và nêu rõ** |
| 5 | Truy cập bằng địa chỉ IP | Gõ thẳng IP của máy chủ web | Không qua DNS nên không lọc được; đa số trang lớn dùng CDN/SNI nên gõ IP không ra đúng trang | **[NHÓM ĐO]** — chấp nhận rủi ro; hướng mở rộng là WFP |
| 6 | Safe Mode | Khởi động chế độ an toàn, dịch vụ không chạy | Không có biện pháp kỹ thuật trong phạm vi đồ án (không dùng kỹ thuật chống gỡ kiểu mã độc). Vào Safe Mode vẫn cần đăng nhập; DNS card mạng vẫn trỏ 127.0.0.1 nên không có mạng | **[NHÓM ĐO]** |
| 7 | Khởi động từ USB | Chạy hệ điều hành khác | Ngoài phạm vi phần mềm: đặt mật khẩu BIOS/UEFI, tắt boot từ USB, BitLocker | Không thử — nêu khuyến nghị |
| 8 | Tài khoản Windows khác | Đăng nhập tài khoản khác trên máy | Dịch vụ áp chính sách cho phiên console bất kể người dùng; Tray UI tự chạy cho mọi tài khoản (HKLM Run). Phụ huynh không chia sẻ mật khẩu tài khoản quản trị | **[NHÓM ĐO]** |
| 9 | Kết thúc tiến trình | Dùng Task Manager tắt agent hoặc Tray UI | Dịch vụ chạy LocalSystem: Standard user bị từ chối. Tray UI bị tắt thì dịch vụ mở lại sau ~5 giây. Nếu dịch vụ bị kết thúc bằng quyền quản trị, SCM khởi động lại sau 5 giây | **[NHÓM ĐO]** thời gian phục hồi |
| 10 | Chỉnh đồng hồ | Lùi giờ để có thêm thời gian | Xem M6 | Kiểm thử tự động `test_setting_clock_back_three_hours_does_not_add_quota` đạt; **[NHÓM ĐO]** trên máy thật |
| 11 | Đổi tên tệp thực thi | Đổi `notepad.exe` thành `game.exe` | So mã băm SHA-256 và tên gốc trong tài nguyên phiên bản | Kiểm thử tự động đạt; **[NHÓM ĐO]** trên máy thật |

## M4. Đo hiệu năng

Phương pháp: dùng `tools/measure.py`; mỗi phép đo ≥ 30 mẫu; ghi cấu hình máy, phiên bản Windows, loại mạng.

| Phép đo | Cách đo | Kết quả |
|---|---|---|
| CPU/RAM agent lúc rảnh | `python tools/measure.py agent --seconds 60`, máy không thao tác | **[NHÓM ĐO]** |
| CPU/RAM agent lúc cao điểm | Chạy lệnh trên trong lúc mở 20 tab trình duyệt và 5 ứng dụng | **[NHÓM ĐO]** |
| Độ trễ DNS có agent (p50, p95) | `python tools/measure.py dns --server 127.0.0.1 --port 53 --samples 60` | **[NHÓM ĐO]** |
| Độ trễ DNS không có agent | `python tools/measure.py dns --server <DNS của router> --samples 60` | **[NHÓM ĐO]** |
| Độ trễ áp dụng chính sách | Bấm Lưu trên dashboard, bấm giờ tới khi `python -m ogk_agent status` hiện phiên bản mới; 30 lần | **[NHÓM ĐO]** (thiết kế: ≤ 60 giây theo nhịp tim, thường vài giây nhờ thông báo qua WebSocket) |
| Độ trễ lệnh khẩn | Bấm “Khóa ngay”, đo tới lúc màn hình giải thích hiện; 30 lần | **[NHÓM ĐO]** (kiểm thử tích hợp trên localhost đo được ~33 ms từ dashboard tới agent) |

Số liệu tham khảo đo nhanh lúc phát triển (1 máy, cổng thử 15353, chưa đủ 30 mẫu, **không dùng thay cho số đo của nhóm**):
tên miền bị chặn trả lời trong 2–5 ms (không ra mạng); tên miền được phép 16–20 ms khi chưa có trong bộ đệm.

## M5. Khả năng chịu lỗi

| Kịch bản | Hành vi mong đợi (theo thiết kế) | Hành vi thực tế | Thời gian phục hồi |
|---|---|---|---|
| **Mất mạng** | Agent tiếp tục áp chính sách trong bộ đệm, tiếp tục đếm giờ bằng đồng hồ đơn điệu, đệm sự kiện vào SQLite cục bộ. DNS không phân giải được (đúng bản chất). Có mạng lại: nhịp tim kế tiếp đồng bộ sự kiện theo lô 200, có khóa chống trùng | **[NHÓM ĐO]** | ≤ 60 giây sau khi có mạng |
| **Máy chủ ngừng hoạt động** | Như trên nhưng Internet vẫn dùng được và vẫn bị lọc. Lệnh khẩn không tới được. Tray UI báo “đang ngoại tuyến, luật cũ vẫn áp dụng”; nút “Xin thêm giờ” báo chưa gửi được. Quá 7 ngày: cảnh báo, vẫn giữ chính sách cũ, không khóa hẳn máy. WebSocket tự nối lại (2–30 giây, tăng dần) | **[NHÓM ĐO]** | ≤ 60 giây sau khi máy chủ chạy lại |
| **Agent bị kết thúc** | SCM khởi động lại dịch vụ sau 5 giây (Service Recovery). Trong khoảng đó DNS 127.0.0.1 không trả lời → tạm mất phân giải tên (an toàn theo hướng chặn). Bộ đếm lưu mỗi 10 giây nên mất tối đa 10 giây thời lượng. Dừng dịch vụ đúng cách thì DNS được trả về như cũ | **[NHÓM ĐO]** | ~5–15 giây |

## M6. Đồng bộ thời gian và chống chỉnh đồng hồ

Cơ chế (`agent/ogk_agent/timekeeper.py`, lớp `EffectiveClock`):

1. **Đồng hồ đơn điệu**: thời lượng sử dụng cộng dồn theo `time.monotonic()` (không đổi khi người dùng chỉnh giờ hệ thống).
   Mỗi bước cộng tối đa 5 giây để một lần treo máy/ngủ máy không bị tính thành thời gian dùng.
2. **Thời gian hiệu dụng** = mốc tin cậy + thời gian đơn điệu đã trôi. “Hôm nay là ngày nào”, “đang ở ô lịch nào” đều tính từ thời gian hiệu dụng
   với múi giờ ghi trong chính sách (UTC+7), không dùng múi giờ của Windows (người dùng thường đổi được múi giờ).
3. **Đối chiếu máy chủ mỗi nhịp tim (60 giây)**: máy chủ trả `server_time`; agent đặt lại mốc tin cậy theo giá trị này.
4. **Không cho thời gian lùi qua lần khởi động lại**: agent lưu thời gian hiệu dụng mỗi 10 giây; khi khởi động, nếu giờ hệ thống nhỏ hơn
   giá trị đã lưu quá 120 giây thì dùng giá trị đã lưu và ghi cảnh báo.
5. **Ngưỡng cảnh báo 120 giây**: mỗi 10 giây so giờ hệ thống với thời gian hiệu dụng; lệch thêm quá ngưỡng thì gửi cảnh báo `clock_tamper`
   ở nhịp tim kế tiếp → máy chủ ghi vào nhật ký kiểm toán (phụ huynh và trẻ đều xem được).
6. Bộ đếm phía máy chủ chỉ tăng (`max(cũ, mới)`), nên agent gửi số nhỏ hơn cũng không làm giảm số đã ghi.

Kiểm chứng: `test_effective_clock_ignores_system_clock_changes`, `test_effective_clock_never_goes_back_after_restart`,
`test_setting_clock_back_three_hours_does_not_add_quota` (lùi 3 giờ: hạn mức không tăng, có cảnh báo).

Giới hạn: chỉnh giờ **tiến** trong BIOS khi máy tắt và ngoại tuyến sẽ được tin cho tới lần nối máy chủ kế tiếp (lúc đó ngày được sửa lại,
bộ đếm của ngày thật vẫn còn trong CSDL cục bộ). Trên Windows, `time.monotonic()` dựa trên QueryPerformanceCounter;
**[NHÓM ĐO]** kiểm tra hành vi sau khi máy ngủ (Sleep) rồi thức dậy lúc ngoại tuyến và ghi lại kết quả.
