# OGK — Ứng dụng hỗ trợ quản lý việc sử dụng máy tính của trẻ em

> **Công cụ đồng hành, không phải phần mềm theo dõi lén.**
> Trẻ luôn thấy biểu tượng ở khay hệ thống, biết ứng dụng ghi nhận gì, xem được cùng báo cáo với ba mẹ và có nút để lên tiếng.

Đồ án môn Mạng máy tính. Công nghệ: Python 3.11+ · FastAPI · SQLite · SQLAlchemy · Uvicorn · pywin32/psutil.

```
MÁY CỦA TRẺ (Windows 10/11)                      MÁY CHỦ (LAN hoặc VPS lab)
┌──────────────────────────────┐   HTTPS/TLS    ┌─────────────────────────────┐
│ OGK-Agent — Windows Service  │◄──────────────►│ OGK-Server (FastAPI)        │
│  đếm giờ · chặn app · DNS    │  heartbeat 60s │  /api/enroll /heartbeat ... │
│  proxy 127.0.0.1:53 · cache  │  WebSocket     │  SQLite (WAL) + SQLAlchemy  │
├──────────────────────────────┤  lệnh khẩn     └──────────────▲──────────────┘
│ Tray UI (quyền user)         │                               │ HTTPS
│  đồng hồ · xin thêm giờ ·    │                    Dashboard phụ huynh (web,
│  màn hình minh bạch          │                    dùng được trên điện thoại)
└──────────────────────────────┘
```

| Thư mục | Nội dung |
|---|---|
| `server/` | OGK-Server: API cho agent, xác thực, chính sách có chữ ký, báo cáo, nhật ký kiểm toán, migration, seed |
| `dashboard/` | Giao diện web của phụ huynh (Jinja2 + JS thuần, không tải gì từ bên thứ ba) |
| `agent/` | OGK-Agent: dịch vụ Windows + Tray UI cho trẻ + bộ cài |
| `data/domain_categories.csv` | Bảng phân loại 242 tên miền theo 6 nhóm |
| `tests/` | 37 unit test + 9 kịch bản tích hợp, `tests/data/test_domains.csv` là bộ tên miền nghiệm thu |
| `docs/` | PRIVACY, THREATMODEL, AI_USAGE, bản nháp báo cáo và phụ lục M1–M6 |
| `tools/measure.py` | Đo độ trễ DNS (p50/p95), CPU/RAM của agent cho phụ lục M4 |
| `tools/build_exe.py` | Đóng gói bộ cài `dist/OGK-Setup.exe` cho máy trẻ |

---

## 1. Cài đặt nhanh (dưới 15 phút)

Yêu cầu: Windows 10/11 x64, Python 3.11 trở lên (khi cài chọn **Install for all users** và **Add to PATH**).

### 1.1. Máy chủ (máy của phụ huynh hoặc một máy trong LAN)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r server\requirements.txt
.venv\Scripts\python server\seed.py        # tạo CSDL, bảng phân loại, tài khoản demo
.venv\Scripts\python server\run.py         # HTTPS tại cổng 8443
```

Lần chạy đầu, máy chủ tự sinh: khóa mã hóa trong `server/.env`, chứng chỉ TLS tự ký trong `server/data/certs/`,
khóa ký chính sách `server/data/policy_signing.key`. Màn hình in ra **dấu vân tay chứng chỉ** — cần khi ghép thiết bị.

Mở `https://localhost:8443/` (trình duyệt cảnh báo chứng chỉ tự ký — chấp nhận trong môi trường lab).
Từ điện thoại cùng mạng LAN: `https://<IP máy chủ>:8443/`. Nếu Windows hỏi về tường lửa, cho phép mạng riêng (Private).

**Tài khoản demo** (chỉ dùng trong phòng lab):

| Vai trò | Email | Mật khẩu |
|---|---|---|
| Phụ huynh | `demo@ogk.local` | `DemoParent#2026` |
| Quản trị viên | `admin@ogk.local` | `AdminOGK#2026` |

### 1.2. Máy của trẻ — cách dễ nhất: bộ cài `OGK-Setup.exe` (không cần Python, không cần dòng lệnh)

**Trên máy chủ, tạo bộ cài một lần** (và tạo lại mỗi khi sửa code agent):

```powershell
.venv\Scripts\python -m pip install pyinstaller
.venv\Scripts\python tools\build_exe.py --server https://<IP máy chủ>:8443
```

Kết quả là `dist\OGK-Setup.exe` (~58 MB), đã điền sẵn địa chỉ máy chủ và dấu vân tay chứng chỉ.
Server tự phục vụ tệp này tại `https://<IP máy chủ>:8443/download/OGK-Setup.exe` (đường dẫn cũng hiện trong tab **Thiết bị**).

**Trên máy của trẻ:**
1. Mở trình duyệt vào đường dẫn tải trên (chấp nhận cảnh báo chứng chỉ tự ký), hoặc chép tệp bằng USB.
2. Bấm đúp `OGK-Setup.exe` → **Yes** ở hộp UAC (cần mật khẩu quản trị nếu đang ở tài khoản thường).
   Windows SmartScreen có thể báo "Windows protected your PC" vì tệp chưa ký số: chọn **More info → Run anyway**.
3. Nhập **mã ghép** trên dashboard, tick ô xác nhận → **Cài đặt**.

Gỡ: **Settings → Apps → OGK Agent → Uninstall** (hoặc chạy lại `OGK-Setup.exe`), nhập mật khẩu phụ huynh.

> Phần mềm diệt virus đôi khi nhận nhầm tệp do PyInstaller tạo (chưa ký số) là đáng ngờ. Trong môi trường lab có thể
> thêm ngoại lệ; khi phát hành thật cần chứng chỉ ký mã (code signing).

### 1.2a. Máy của trẻ — cài bằng script PowerShell (cần Python)

1. Trên dashboard: vào hồ sơ của con → tab **Thiết bị** → tick ô đồng ý → **Tạo mã ghép** (hạn 10 phút).
   Trang hiện 3 thông tin: địa chỉ máy chủ, mã ghép 8 ký tự, dấu vân tay chứng chỉ.
2. Chép thư mục `agent/` sang máy của trẻ, mở PowerShell bằng **Run as administrator**:

```powershell
powershell -ExecutionPolicy Bypass -File agent\install.ps1
```

Bộ cài sẽ: chép agent vào `C:\Program Files\OGK-Agent` (tài khoản thường chỉ đọc), tạo môi trường Python, hỏi 3 thông tin
ghép đôi, đặt ACL cho `C:\ProgramData\OGK`, cài dịch vụ **OGKAgent** (tự khởi động cùng Windows, tự khởi động lại khi bị
kết thúc) và đăng ký Tray UI tự chạy khi đăng nhập. Sau vài giây biểu tượng tròn có số phút còn lại xuất hiện ở khay hệ thống.

3. Tài khoản Windows của trẻ phải là **Standard user** (không thuộc nhóm Administrators).

Gỡ cài đặt (cần mật khẩu phụ huynh, có ghi sự kiện gỡ):

```powershell
powershell -ExecutionPolicy Bypass -File "C:\Program Files\OGK-Agent\uninstall.ps1"
```

### 1.2b. Triển khai hai máy trong LAN (cách khuyên dùng khi demo)

Máy A chạy server, máy B (máy thật hoặc máy ảo Windows) là máy của trẻ.

1. **Máy A** — chạy `server\run.py`. Màn hình in các dòng `Trong mạng LAN : https://<IP>:8443/`; chọn IP cùng mạng với máy B
   (Wi-Fi/LAN chung, hoặc IP của mạng *Host-Only* nếu máy B là máy ảo VirtualBox).
2. **Máy A** — mở cổng 8443 trên Windows Firewall (PowerShell *Run as administrator*, chỉ làm một lần):

```powershell
New-NetFirewallRule -DisplayName "OGK-Server 8443" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow
```

3. **Máy B** — kiểm tra thông mạng: `Test-NetConnection <IP máy A> -Port 8443` phải báo `TcpTestSucceeded : True`.
4. Dashboard (mở từ máy A hoặc điện thoại cùng mạng): tab **Thiết bị** → **Tạo mã ghép**.
   Trang hiện sẵn *Địa chỉ máy chủ* theo đúng địa chỉ bạn đang dùng để mở dashboard, nên hãy mở dashboard bằng `https://<IP máy A>:8443/`.
5. **Máy B** — chạy `agent\install.ps1` và nhập 3 thông tin trên.

Ghi chú:
- Chứng chỉ TLS sinh lần đầu đã chứa các IP của máy A lúc đó. IP đổi cũng không ảnh hưởng agent (agent ghim theo chính chứng chỉ,
  không theo IP); chỉ cần chạy `python -m ogk_agent set-server --server https://<IP mới>:8443` trên máy B.
  Muốn chứng chỉ có thêm tên/IP khác: đặt biến `OGK_TLS_HOSTS=ip1,ten-mien` rồi xóa `server\data\certs\` **trước khi ghép thiết bị**.
- Gỡ luật tường lửa khi xong: `Remove-NetFirewallRule -DisplayName "OGK-Server 8443"`.

**Chuyển lên VPS (ví dụ AWS EC2) sau này:** chép nguyên `server\.env` và `server\data\` sang máy mới (giữ khóa mã hóa, khóa ký chính sách,
chứng chỉ), mở cổng 8443 trong Security Group, rồi trên mỗi máy trẻ chạy `set-server` với địa chỉ mới — không phải ghép lại.

### 1.3. Chạy thử trên một máy, không cần quyền Administrator

Chế độ console: không cài dịch vụ, không đổi DNS hệ thống, không khóa máy thật.

```powershell
.venv\Scripts\python -m pip install -r agent\requirements.txt
cd agent
..\.venv\Scripts\python -m ogk_agent --data-dir .dev enroll --server https://127.0.0.1:8443 --code <MÃ> --pin <DẤU VÂN TAY>
..\.venv\Scripts\python -m ogk_agent --data-dir .dev run --dry-lock
nslookup -port=15353 facebook.com 127.0.0.1      # DNS proxy thử nghiệm ở cổng 15353
```

> Lưu ý: ở chế độ này agent vẫn **đóng thật** các ứng dụng nằm trong luật chặn của hồ sơ đã ghép.

### 1.4. Kiểm thử tự động

```powershell
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest -v
```

---

## 2. Chức năng đã hiện thực

| Mục | BẮT BUỘC | NÊN CÓ |
|---|---|---|
| **F1 Thời gian** | Hạn mức ngày thường/cuối tuần · lịch tuần 7×48 · đếm thời gian dùng thật (không tính khi không thao tác quá 5 phút; giới hạn đã biết: trên Windows 10, màn hình khóa vẫn bị tính cho tới khi đủ 5 phút đó) · cảnh báo 10/5/1 phút + ân hạn 60 giây · chống chỉnh đồng hồ | Ngân sách theo nhóm ứng dụng |
| **F2 Lọc** | Chặn ứng dụng theo tên + SHA-256 (+ tên gốc trong tài nguyên phiên bản) · cửa sổ giải thích lý do · DNS proxy 127.0.0.1:53 chặn cả tên miền con · 6 nhóm phân loại, chính sách mặc định 6–11 tuổi · SafeSearch bằng bản ghi DNS | Chặn điểm cuối DoH + canary NXDOMAIN · tự đặt lại DNS khi bị đổi + tường lửa chặn cổng 53/853 ra ngoài |
| **F3 Báo cáo** | Lược đồ sự kiện tối thiểu · dashboard (theo ngày, theo tuần, top 10 ứng dụng/tên miền, số lần chặn, yêu cầu) · màn hình “Hôm nay em đã dùng gì” · tự xóa sau 90 ngày · nút “Xóa toàn bộ dữ liệu của con tôi” · PRIVACY.md | Xuất báo cáo tuần ra CSV |
| **F4 Điều khiển** | 1 phụ huynh : n trẻ : m thiết bị · chính sách có hiệu lực ≤ 60 giây, lệnh khẩn ≤ 5 giây (WebSocket) · chính sách đánh phiên bản + chữ ký Ed25519 · nhật ký kiểm toán (trẻ xem được) | Gỡ cài đặt bằng mật khẩu phụ huynh |
| **F5 Bảo mật** | Argon2id, ≥ 10 ký tự, khóa 15 phút sau 5 lần sai, rate limit theo IP · cookie HttpOnly/Secure/SameSite=Lax, phiên 12 giờ, CSRF · TLS 1.2+ và ghim chứng chỉ · token 15 phút + refresh + thu hồi · AES-GCM, khóa từ biến môi trường · 3 vai trò, chống IDOR ở tầng truy vấn · ACL thư mục agent · không có chế độ ẩn | |

Chưa làm (CÓ THÌ TỐT): thưởng giờ theo nhiệm vụ, proxy HTTP(S)/WFP, xuất PDF, nhắc nghỉ mắt 20-20-20, “tạm nghỉ của phụ huynh”, TOTP.

## 3. Kịch bản demo gợi ý

1. **Quota 3 phút**: tab Thời gian → đặt 3 phút → Lưu. Trong ≤ 60 giây biểu tượng khay đổi số; còn 1 phút có thông báo;
   hết giờ hiện băng “60 giây để lưu bài”, rồi màn hình giải thích và máy về màn hình khóa.
2. **Lệnh khẩn**: tab Thiết bị → **Khóa ngay** / **Thêm 15 phút** → máy trẻ phản ứng trong vài giây.
3. **Đổi tên notepad.exe**: tab Ứng dụng → thêm luật chặn `notepad.exe`. Trên máy trẻ chép
   `C:\Windows\System32\notepad.exe` thành `game.exe` rồi chạy → vẫn bị đóng, có cửa sổ nêu lý do “dù tệp được đổi tên”.
4. **Lọc web**: `nslookup facebook.com` → `127.0.0.1`, trình duyệt mở `http://facebook.com` thấy trang giải thích;
   `nslookup www.google.com` → CNAME `forcesafesearch.google.com`; `nslookup use-application-dns.net` → NXDOMAIN.
5. **Tiếng nói của trẻ**: bấm biểu tượng khay → **Xin thêm giờ** → phụ huynh duyệt ở tab Yêu cầu → trẻ thấy phản hồi.
6. **Minh bạch**: “Hôm nay em đã dùng gì”, “Ba mẹ đã đổi luật gì”, “Ứng dụng này ghi nhận gì về em”.
7. **Lùi đồng hồ 3 giờ** (bằng tài khoản quản trị): thời gian còn lại không tăng; tab Nhật ký có cảnh báo đồng hồ bị chỉnh.

## 4. Quyết định thiết kế cần bảo vệ khi vấn đáp

- **Chính sách hết hạn**: sau `offline_grace_days` (mặc định 7) ngày mất kết nối, agent **vẫn giữ chính sách đã ký gần nhất**
  (fail-closed đối với việc lọc và hạn mức), **không khóa hẳn máy**, đồng thời báo cho trẻ và ghi cảnh báo cho phụ huynh.
  Fail-open sẽ biến “rút dây mạng N ngày” thành cách vượt rào; khóa hẳn máy sẽ phạt trẻ vì lỗi hạ tầng không phải của trẻ.
- **Không có chế độ ẩn**: dịch vụ mang tên rõ ràng trong `services.msc`; nếu Tray UI không hiển thị được biểu tượng trong
  ~90 giây dù đã thử mở lại, agent ghi cảnh báo và **tự dừng**.
- **Quota tính theo trẻ**, cộng dồn mọi thiết bị (máy chủ trả `used_other_devices_sec` ở mỗi nhịp tim).
- **Giao diện dashboard** theo phong cách [Sakuga VFX](https://github.com/finktheartist/sakuga-vfx) (MIT): lõi hiệu ứng
  được chép nguyên văn vào `dashboard/static/sakuga/` (kèm LICENSE), tải từ chính máy chủ nên vẫn đúng CSP `script-src 'self'`.
  Mọi nút, công tắc vẫn là thẻ HTML gốc; hiệu ứng chỉ trang trí và tự tắt khi Windows bật “giảm chuyển động”.
- **Giới hạn đã biết** của lọc DNS (VPN, truy cập bằng IP, Safe Mode, USB boot…): xem `docs/BaoCaoKyThuatMang_nhap.md` mục M3.

## 5. Phạm vi sử dụng hợp pháp

Chỉ dùng cho con chưa thành niên của chính mình, trên thiết bị của gia đình, với sự đồng ý của cha mẹ/người giám hộ
(ghi nhận lúc tạo mã ghép) và trẻ được thông báo. Không dùng để theo dõi người lớn, không thử nghiệm trên trẻ em thật
hay trên máy của người khác khi chưa có sự đồng ý. Ứng dụng không đọc nội dung tin nhắn/email/tài liệu, không ẩn tiến trình,
không gửi dữ liệu cho bên thứ ba.
