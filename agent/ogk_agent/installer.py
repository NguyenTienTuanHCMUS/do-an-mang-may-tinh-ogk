"""Các bước cài đặt / gỡ cài đặt, dùng chung cho dòng lệnh (`python -m ogk_agent`) và bộ cài OGK-Setup.exe.

Mọi hàm ở đây cần quyền Administrator. Hàm nhận `log` để báo tiến trình (print hoặc ô nhật ký của giao diện).
"""
import os
import shutil
import socket
import subprocess
import time
import winreg
from pathlib import Path

import psutil

from . import __version__, service, winutil
from .client import ServerClient
from .paths import SETUP_EXE, data_dir
from .store import Store

UNINSTALL_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OGKAgent"
_NO_WINDOW = 0x08000000


class InstallError(Exception):
    """Lỗi có thông báo dành cho người dùng."""


def require_admin() -> None:
    if not winutil.is_admin():
        raise InstallError("Cần chạy với quyền Administrator.")


def stop_running(install_dir: Path | None, log=print) -> None:
    """Dừng dịch vụ và Tray UI đang chạy (để cài lại hoặc gỡ)."""
    if service.service_state() != "chưa cài":
        log("Đang dừng dịch vụ OGKAgent cũ…")
        service.remove_service()
        time.sleep(2)
    me = os.getpid()
    base = str(install_dir).lower() if install_dir else None
    for proc in psutil.process_iter(["pid", "exe", "cmdline"]):
        if proc.info["pid"] == me:
            continue
        cmd = " ".join(proc.info["cmdline"] or []).lower()
        exe = (proc.info["exe"] or "").lower()
        if "tray_main.pyw" in cmd or (base and exe.startswith(base) and " tray" in cmd + " "):
            try:
                proc.kill()
            except psutil.Error:
                pass


def enroll(server: str, code: str, pin: str, device_name: str = "") -> dict:
    directory = data_dir()
    (directory / "public").mkdir(parents=True, exist_ok=True)
    store = Store(directory / "agent.sqlite3")
    try:
        return ServerClient(store, directory).enroll(
            server, code, pin, winutil.machine_fingerprint(), device_name.strip() or socket.gethostname())
    finally:
        store.close()


def register(service_cmd: str, tray_cmd: str, log=print) -> None:
    """Cài dịch vụ (tự khởi động cùng Windows) + Tray UI tự chạy khi đăng nhập, rồi khởi động dịch vụ."""
    import win32serviceutil
    service.install_service(service_cmd)
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, winutil.RUN_KEY) as key:
        winreg.SetValueEx(key, "OGKTray", 0, winreg.REG_SZ, tray_cmd)
    log("Đã cài dịch vụ OGKAgent và Tray UI tự chạy khi đăng nhập.")
    win32serviceutil.StartService(winutil.SERVICE_NAME)
    log("Đã khởi động dịch vụ. Biểu tượng sẽ hiện ở khay hệ thống trong vài giây.")


def register_uninstall_entry(install_dir: Path) -> None:
    """Hiện OGK trong Settings → Apps để gỡ bằng giao diện (vẫn cần mật khẩu phụ huynh)."""
    setup = install_dir / SETUP_EXE
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, UNINSTALL_KEY) as key:
        for name, value in (("DisplayName", "OGK Agent - Đồng hành cùng con"), ("DisplayVersion", __version__),
                            ("Publisher", "Nhóm đồ án OGK"), ("InstallLocation", str(install_dir)),
                            ("DisplayIcon", str(setup)), ("UninstallString", f'"{setup}" uninstall')):
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        winreg.SetValueEx(key, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair", 0, winreg.REG_DWORD, 1)


def is_paired() -> bool:
    db = data_dir() / "agent.sqlite3"
    if not db.exists():
        return False
    store = Store(db)
    try:
        return bool(store.get("device_id")) and not store.get("revoked", False)
    finally:
        store.close()


def uninstall(password: str | None, offline: bool, purge: bool, install_dir: Path | None, log=print) -> None:
    """Gỡ cài đặt hợp pháp. Thiết bị còn ghép thì máy chủ phải xác nhận mật khẩu phụ huynh
    (và ghi sự kiện gỡ); nếu máy chủ không còn hoạt động thì chỉ gỡ khi chọn 'offline' và ghi Event Log."""
    directory = data_dir()
    store = Store(directory / "agent.sqlite3")
    try:
        client = ServerClient(store, directory)
        if client.paired:
            try:
                client.request("POST", "/api/device/uninstall", {"password": password or ""})
                log("Máy chủ đã xác nhận mật khẩu và ghi nhận sự kiện gỡ cài đặt.")
            except Exception as exc:
                text = str(exc)
                if "403" in text:
                    raise InstallError("Sai mật khẩu phụ huynh.") from exc
                if "429" in text:
                    raise InstallError("Nhập sai quá nhiều lần, tài khoản đang bị khóa tạm. Thử lại sau.") from exc
                if not offline:
                    raise InstallError("Không kết nối được máy chủ để xác nhận mật khẩu. Nếu máy chủ không còn "
                                       "hoạt động, chọn gỡ ngoại tuyến (sẽ ghi vào Windows Event Log).") from exc
                subprocess.run(["eventcreate", "/T", "WARNING", "/ID", "900", "/L", "APPLICATION", "/SO", "OGKAgent",
                                "/D", "OGK-Agent bị gỡ ngoại tuyến bằng quyền Administrator."],
                               capture_output=True, creationflags=_NO_WINDOW)
                log("Đã ghi sự kiện gỡ ngoại tuyến vào Windows Event Log.")
        else:
            log("Thiết bị đã được gỡ khỏi tài khoản trên dashboard; không cần xác nhận lại.")
        client.close()
        original = store.get("dns_original", {})
    finally:
        store.close()
    stop_running(install_dir, log)
    winutil.restore_dns(original)
    winutil.firewall_remove()
    for root, path, value in ((winreg.HKEY_LOCAL_MACHINE, winutil.RUN_KEY, "OGKTray"),):
        try:
            with winreg.OpenKey(root, path, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, value)
        except OSError:
            pass
    try:
        winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, UNINSTALL_KEY)
    except OSError:
        pass
    log("Đã gỡ dịch vụ, Tray UI, luật tường lửa; DNS đã trả về như cũ.")
    if purge:
        shutil.rmtree(directory, ignore_errors=True)
        log("Đã xóa dữ liệu cục bộ của agent.")


def remove_install_dir_later(install_dir: Path) -> None:
    """Xóa thư mục cài đặt sau khi bộ gỡ (đang chạy từ chính thư mục đó) thoát."""
    subprocess.Popen(f'cmd /c ping 127.0.0.1 -n 4 >nul & rmdir /s /q "{install_dir}"',
                     creationflags=_NO_WINDOW | 0x00000008, close_fds=True)  # DETACHED_PROCESS
