"""Các lời gọi riêng của Windows: phiên người dùng, khóa máy, DNS hệ thống, tường lửa, ACL."""
import ctypes
import hashlib
import ipaddress
import json
import logging
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import psutil

from .appcontrol import HashCache, ProcInfo

log = logging.getLogger("ogk.win")
_NO_WINDOW = 0x08000000
SERVICE_NAME = "OGKAgent"
RUN_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Run"
FIREWALL_RULES = ("OGK-Block-DNS-UDP", "OGK-Block-DNS-TCP", "OGK-Block-DoT", "OGK-Block-DNS-User")
_SYSTEM_USERS = ("NT AUTHORITY\\", "Window Manager\\", "Font Driver Host\\")
# Không bao giờ kết thúc các tiến trình nền tảng của Windows, kể cả khi luật ghi nhầm.
PROTECTED_NAMES = {
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
    "lsass.exe", "svchost.exe", "dwm.exe", "explorer.exe", "sihost.exe", "taskhostw.exe", "ctfmon.exe",
    "fontdrvhost.exe", "logonui.exe", "lockapp.exe", "runtimebroker.exe", "conhost.exe", "taskmgr.exe",
}


# ---------- Phía Tray UI (chạy trong phiên của trẻ) ----------
class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]


def idle_seconds() -> float:
    """Số giây từ thao tác chuột/bàn phím gần nhất (chỉ lấy THỜI ĐIỂM, không lấy nội dung)."""
    info = _LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(info)
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    tick = ctypes.windll.kernel32.GetTickCount()
    return ((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0


def desktop_locked() -> bool:
    """Máy đang ở màn hình khóa nếu desktop nhận nhập liệu không phải 'Default'."""
    user32 = ctypes.windll.user32
    handle = user32.OpenInputDesktop(0, False, 0x0001)
    if not handle:
        return True
    try:
        buf = ctypes.create_unicode_buffer(64)
        needed = ctypes.c_ulong()
        ok = user32.GetUserObjectInformationW(handle, 2, buf, ctypes.sizeof(buf), ctypes.byref(needed))
        return bool(ok) and buf.value.lower() != "default"
    finally:
        user32.CloseDesktop(handle)


def foreground_pid() -> int:
    """PID của cửa sổ đang ở trước (chỉ dùng để biết TÊN ứng dụng, không đọc tiêu đề cửa sổ)."""
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    pid = ctypes.c_ulong()
    if hwnd:
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def lock_workstation() -> None:
    """Về màn hình khóa chuẩn của Windows — các chức năng khẩn cấp của hệ điều hành vẫn dùng được."""
    ctypes.windll.user32.LockWorkStation()


# ---------- Tiện ích chung ----------
def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def machine_fingerprint() -> str:
    guid = ""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as key:
            guid = winreg.QueryValueEx(key, "MachineGuid")[0]
    except OSError:
        pass
    return hashlib.sha256(f"{guid}|{socket.gethostname()}".encode()).hexdigest()


def original_filename(path: str) -> str:
    """Tên gốc ghi trong tài nguyên phiên bản của tệp .exe (không đổi khi đổi tên tệp)."""
    try:
        import win32api
        for lang, codepage in win32api.GetFileVersionInfo(path, "\\VarFileInfo\\Translation"):
            name = win32api.GetFileVersionInfo(path, f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\OriginalFilename")
            if name:
                name = name.strip().lower()
                return name[:-4] if name.endswith(".mui") else name
    except Exception:
        pass
    return ""


def _ps(script: str, timeout: int = 40) -> str:
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW)
    if out.returncode != 0:
        log.warning("PowerShell lỗi: %s", out.stderr.strip()[:300])
    return out.stdout.strip()


def _run(args: list[str]) -> bool:
    out = subprocess.run(args, capture_output=True, text=True, creationflags=_NO_WINDOW)
    return out.returncode == 0


# ---------- DNS hệ thống ----------
def get_adapter_dns() -> dict[str, list[str]]:
    """{ifIndex: [máy chủ DNS]} của các card mạng đang hoạt động."""
    raw = _ps("Get-NetAdapter | Where-Object Status -eq 'Up' | ForEach-Object { "
              "[pscustomobject]@{i=[string]$_.ifIndex; g=[string]$_.InterfaceGuid; "
              "s=@((Get-DnsClientServerAddress -InterfaceIndex $_.ifIndex).ServerAddresses)} } "
              "| ConvertTo-Json -Compress")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    data = data if isinstance(data, list) else [data]
    _active_guids.clear()
    _active_guids.update(str(d.get("g", "")).lower() for d in data)
    return {str(d["i"]): [str(x) for x in (d.get("s") or [])] for d in data}


_active_guids: set[str] = set()  # GUID của các card mạng đang hoạt động (cập nhật bởi get_adapter_dns)


def is_loopback(addr: str) -> bool:
    try:
        return ipaddress.ip_address(addr.split("%")[0]).is_loopback
    except ValueError:
        return False


def upstream_candidates(adapter_dns: dict[str, list[str]]) -> list[str]:
    """Máy chủ DNS IPv4 mà mạng (DHCP) cấp — dùng làm upstream cho DNS proxy."""
    out = []
    for servers in adapter_dns.values():
        for s in servers:
            if ":" not in s and not is_loopback(s) and s not in out:
                out.append(s)
    return out


def dhcp_dns_servers() -> list[str]:
    """DNS do DHCP cấp, đọc từ registry — vẫn đúng kể cả khi card mạng đã bị trỏ về 127.0.0.1."""
    import winreg
    out: list[str] = []
    base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                guid = winreg.EnumKey(root, i)
                if _active_guids and guid.lower() not in _active_guids:
                    continue  # bỏ qua card mạng không hoạt động (giá trị DHCP cũ của mạng khác)
                try:
                    with winreg.OpenKey(root, guid) as key:
                        value = winreg.QueryValueEx(key, "DhcpNameServer")[0]
                except OSError:
                    continue
                for s in str(value).replace(",", " ").split():
                    if ":" not in s and not is_loopback(s) and s not in out:
                        out.append(s)
    except OSError:
        pass
    return out


def set_local_dns(indexes) -> None:
    for idx in indexes:
        _ps(f"Set-DnsClientServerAddress -InterfaceIndex {int(idx)} -ServerAddresses ('127.0.0.1','::1')")
    _run(["ipconfig", "/flushdns"])


def restore_dns(original: dict[str, list[str]]) -> None:
    """Trả DNS về DHCP; nếu trước đó là DNS tĩnh thì đặt lại đúng giá trị cũ."""
    for idx, servers in original.items():
        _ps(f"Set-DnsClientServerAddress -InterfaceIndex {int(idx)} -ResetServerAddresses")
    current = get_adapter_dns()
    for idx, servers in original.items():
        wanted = [s for s in servers if not is_loopback(s)]
        if wanted and not [s for s in current.get(idx, []) if not is_loopback(s)]:
            quoted = ",".join(f"'{s}'" for s in wanted)
            _ps(f"Set-DnsClientServerAddress -InterfaceIndex {int(idx)} -ServerAddresses ({quoted})")
    _run(["ipconfig", "/flushdns"])


def dns_is_local(adapter_dns: dict[str, list[str]]) -> bool:
    return all(all(is_loopback(s) for s in servers) for servers in adapter_dns.values() if servers)


# ---------- Tường lửa: chặn DNS đi thẳng ra ngoài (đổi DNS thủ công, DoT) ----------
def ipv4_complement(excluded: list[str]) -> str:
    """Chuỗi dải địa chỉ IPv4 KHÔNG gồm các địa chỉ được miễn (upstream) và 127.0.0.0/8."""
    nums = sorted({int(ipaddress.IPv4Address(a)) for a in excluded})
    lo_start, lo_end = int(ipaddress.IPv4Address("127.0.0.0")), int(ipaddress.IPv4Address("127.255.255.255"))
    ranges, cursor = [], 1
    holes = sorted([(n, n) for n in nums if not lo_start <= n <= lo_end] + [(lo_start, lo_end)])
    for start, end in holes:
        if start > cursor:
            ranges.append((cursor, start - 1))
        cursor = max(cursor, end + 1)
    if cursor <= 0xFFFFFFFE:
        ranges.append((cursor, 0xFFFFFFFE))
    return ",".join(f"{ipaddress.IPv4Address(a)}-{ipaddress.IPv4Address(b)}" for a, b in ranges)


def firewall_apply(upstreams: list[str]) -> None:
    firewall_remove()
    remote = ipv4_complement([u for u in upstreams if ":" not in u])
    base = ["netsh", "advfirewall", "firewall", "add", "rule", "dir=out", "action=block", "profile=any"]
    _run(base + ["name=OGK-Block-DNS-UDP", "protocol=UDP", "remoteport=53", f"remoteip={remote}"])
    _run(base + ["name=OGK-Block-DNS-TCP", "protocol=TCP", "remoteport=53", f"remoteip={remote}"])
    _run(base + ["name=OGK-Block-DoT", "protocol=TCP", "remoteport=853"])
    # Luật trên phải chừa upstream (có mạng cấp thẳng 8.8.8.8), nên chặn thêm mọi DNS ra ngoài, cả IPv6, từ
    # người đang ngồi máy (nhóm INTERACTIVE = IU). Agent chạy bằng LocalSystem nên không bị luật này chặn.
    everywhere = ",".join(f"'{r}'" for r in [*ipv4_complement([]).split(","), "::2-" + ":".join(["ffff"] * 8)])
    _ps("foreach ($p in 'UDP','TCP') { New-NetFirewallRule -DisplayName 'OGK-Block-DNS-User' -Direction Outbound "
        f"-Action Block -Protocol $p -RemotePort 53 -RemoteAddress {everywhere} -LocalUser 'D:(A;;CC;;;IU)' "
        "-ErrorAction Stop | Out-Null }")


def firewall_remove() -> None:
    for name in FIREWALL_RULES:
        _run(["netsh", "advfirewall", "firewall", "delete", "rule", f"name={name}"])


# ---------- Thư mục dữ liệu và ACL ----------
def secure_data_dir(data_dir: Path) -> None:
    """ACL: chỉ SYSTEM và Administrators được ghi; thư mục public cho phép Users CHỈ ĐỌC."""
    public = data_dir / "public"
    public.mkdir(parents=True, exist_ok=True)
    _run(["icacls", str(data_dir), "/inheritance:r", "/grant:r",
          "*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"])
    _run(["icacls", str(public), "/grant:r", "*S-1-5-32-545:(OI)(CI)RX"])


# ---------- Nền tảng cho lõi agent ----------
class WinPlatform:
    def __init__(self, service_mode: bool, agent_dir: Path):
        self.service_mode = service_mode
        self.agent_dir = Path(agent_dir)
        self._hashes = HashCache()
        self._orig: dict[str, str] = {}
        self._names: dict[int, str] = {}

    def system_dirs(self) -> tuple[str, ...]:
        windir = os.environ.get("WINDIR", r"C:\Windows")
        return (windir, str(Path(sys.base_prefix)), str(Path(sys.prefix)), str(self.agent_dir))

    def processes(self) -> list[ProcInfo]:
        out = []
        me = os.getpid()
        for p in psutil.process_iter(["pid", "name", "exe", "username", "create_time"]):
            info = p.info
            user = info.get("username")
            if info["pid"] in (0, 4, me) or not user or not info.get("exe"):
                continue
            if user.startswith(_SYSTEM_USERS):
                continue
            self._names[info["pid"]] = info["name"] or ""
            out.append(ProcInfo(info["pid"], info["name"] or "", info["exe"], user, info.get("create_time") or 0))
        return out

    def proc_name(self, pid: int) -> str:
        if not pid:
            return ""
        try:
            return psutil.Process(pid).name()
        except (psutil.Error, OSError):
            return self._names.get(pid, "")

    def kill(self, pid: int, name: str) -> bool:
        if name.lower() in PROTECTED_NAMES:
            return False
        try:
            psutil.Process(pid).kill()
            return True
        except (psutil.Error, OSError) as exc:
            log.warning("Không kết thúc được %s (%s): %s", name, pid, exc)
            return False

    def exe_hash(self, path: str) -> str:
        return self._hashes.get(path)

    def original_name(self, path: str) -> str:
        if path not in self._orig:
            self._orig[path] = original_filename(path)
        return self._orig[path]

    def find_exe(self, name: str) -> list[str]:
        """Tìm tệp mang tên trong luật để học trước mã băm."""
        windir = os.environ.get("WINDIR", r"C:\Windows")
        candidates = [shutil.which(name), os.path.join(windir, "System32", name),
                      os.path.join(windir, "SysWOW64", name), os.path.join(windir, name)]
        return [c for c in dict.fromkeys(candidates) if c and os.path.isfile(c)]

    # ----- phiên người dùng (dùng khi chạy dưới dạng dịch vụ SYSTEM) -----
    def _console_session(self):
        import win32ts
        sid = win32ts.WTSGetActiveConsoleSessionId()
        if sid == 0xFFFFFFFF:
            return None
        try:
            user = win32ts.WTSQuerySessionInformation(None, sid, win32ts.WTSUserName)
        except Exception:
            return None
        return sid if user else None

    def user_logged_in(self) -> bool:
        try:
            return self._console_session() is not None
        except Exception:
            return False

    def launch_in_session(self, cmdline: str) -> bool:
        """Từ dịch vụ SYSTEM, mở tiến trình trong phiên của người dùng đang đăng nhập (bằng token của họ)."""
        import win32con
        import win32process
        import win32profile
        import win32ts
        sid = self._console_session()
        if sid is None:
            return False
        try:
            token = win32ts.WTSQueryUserToken(sid)
            env = win32profile.CreateEnvironmentBlock(token, False)
            startup = win32process.STARTUPINFO()
            startup.lpDesktop = "winsta0\\default"
            handles = win32process.CreateProcessAsUser(
                token, None, cmdline, None, None, False,
                win32con.CREATE_UNICODE_ENVIRONMENT | _NO_WINDOW, env, str(self.agent_dir), startup)
            handles[0].Close()
            handles[1].Close()
            return True
        except Exception as exc:
            log.warning("Không mở được tiến trình trong phiên người dùng: %s", exc)
            return False

    def tray_cmdline(self) -> str:
        from .paths import command
        return command("tray", base=self.agent_dir)

    def launch_tray(self) -> bool:
        return self.launch_in_session(self.tray_cmdline())

    def lock_fallback(self) -> None:
        """Khi Tray UI không tự khóa được: khóa từ phía dịch vụ."""
        if not self.service_mode:
            return
        if self.launch_in_session("rundll32.exe user32.dll,LockWorkStation"):
            return
        try:
            import win32ts
            sid = self._console_session()
            if sid is not None:
                win32ts.WTSDisconnectSession(win32ts.WTS_CURRENT_SERVER_HANDLE, sid, False)
        except Exception as exc:
            log.warning("Không khóa được phiên: %s", exc)
