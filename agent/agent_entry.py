"""Điểm vào của ogk-agent.exe (bản đóng gói, không có cửa sổ console).

  ogk-agent.exe service           do Service Control Manager khởi chạy (dịch vụ OGKAgent)
  ogk-agent.exe tray              Tray UI của trẻ (tự chạy khi đăng nhập)
  ogk-agent.exe selftest FILE     kiểm tra bản đóng gói đủ thư viện, ghi kết quả ra FILE
"""
import sys
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def selftest(out: str) -> int:
    """Nạp mọi mô-đun và dựng thử Agent trong thư mục tạm (không mở cổng, không đổi hệ thống)."""
    import tempfile
    try:
        import dnslib, httpx, psutil, pystray, websockets.sync.client, win32service, win32serviceutil  # noqa
        import servicemanager  # noqa: F401
        from ogk_agent import __version__, core, dnsproxy, installer, localapi, service, tray, winutil  # noqa
        from ogk_agent.paths import command
        with tempfile.TemporaryDirectory() as tmp:
            agent = core.Agent(tmp, enable_dns=False, platform=winutil.WinPlatform(False, Path(tmp)))
            agent.tick()
            agent.store.close()
        text = f"OK {__version__}\nservice: {command('service')}\ntray: {command('tray')}\n"
        code = 0
    except Exception:
        text, code = "FAIL\n" + traceback.format_exc(), 1
    Path(out).write_text(text, encoding="utf-8")
    return code


def main() -> int:
    mode = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    if mode == "service":
        from ogk_agent.service import run_as_service
        run_as_service()
        return 0
    if mode == "tray":
        from ogk_agent.tray import main as tray_main
        return tray_main()
    if mode == "selftest" and len(sys.argv) > 2:
        return selftest(sys.argv[2])
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, "Đây là thành phần chạy nền của OGK. Để cài đặt hoặc gỡ, hãy dùng "
                                           "OGK-Setup.exe.", "OGK Agent", 0x40)
    return 0


if __name__ == "__main__":
    sys.exit(main())
