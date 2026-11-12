"""Dòng lệnh của OGK-Agent.

  python -m ogk_agent enroll --server https://IP:8443 --code MÃ8KÝTỰ --pin DẤU_VÂN_TAY
  python -m ogk_agent install        (Administrator) cài dịch vụ + tự chạy Tray UI khi đăng nhập
  python -m ogk_agent uninstall      (Administrator) gỡ hợp pháp, cần mật khẩu phụ huynh
  python -m ogk_agent status
  python -m ogk_agent run            chạy thử ở chế độ console (không cần quyền Administrator)
  python -m ogk_agent tray           chỉ chạy Tray UI
"""
import argparse
import getpass
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from .paths import AGENT_DIR, data_dir


def _need_admin() -> None:
    from . import winutil
    if not winutil.is_admin():
        sys.exit("Lệnh này cần chạy trong PowerShell/CMD mở bằng 'Run as administrator'.")


def cmd_enroll(args) -> None:
    from . import winutil
    from .client import ServerClient
    from .store import Store
    directory = data_dir()
    (directory / "public").mkdir(parents=True, exist_ok=True)
    store = Store(directory / "agent.sqlite3")
    client = ServerClient(store, directory)
    data = client.enroll(args.server, args.code, args.pin, winutil.machine_fingerprint(),
                         args.name or socket.gethostname())
    print(f"Ghép đôi thành công. device_id = {data['device_id']}")
    print("Đã ghim chứng chỉ máy chủ; agent sẽ từ chối kết nối nếu chứng chỉ thay đổi.")


def cmd_set_server(args) -> None:
    """Đổi địa chỉ máy chủ (ví dụ chuyển từ LAN lên VPS) mà không phải ghép lại.
    Chỉ chấp nhận nếu máy chủ mới trình đúng chứng chỉ đã ghim lúc ghép đôi."""
    from .client import fetch_server_cert
    from .store import Store
    directory = data_dir()
    if not os.environ.get("OGK_AGENT_DIR"):
        _need_admin()
    store = Store(directory / "agent.sqlite3")
    if not store.get("device_id"):
        sys.exit("Máy này chưa ghép đôi; hãy dùng lệnh enroll.")
    url = args.server.rstrip("/")
    fetch_server_cert(url, store.get("server_pin", ""))  # ném PinError nếu chứng chỉ khác
    old = store.get("server_url", "")
    store.set("server_url", url)
    store.close()
    print(f"Đã đổi máy chủ: {old} -> {url}")
    from . import service, winutil
    if service.service_state() == "đang chạy":
        import win32serviceutil
        win32serviceutil.RestartService(winutil.SERVICE_NAME)
        print("Đã khởi động lại dịch vụ OGKAgent để dùng địa chỉ mới.")


def cmd_run(args) -> None:
    from .core import Agent
    from .service import setup_logging
    from .winutil import WinPlatform
    directory = data_dir()
    setup_logging(directory, console=True)
    agent = Agent(directory, service_mode=False, dns_port=args.dns_port, enable_dns=not args.no_dns,
                  dry_lock=args.dry_lock, platform=WinPlatform(False, AGENT_DIR))
    agent.start()
    tray = None
    if not args.no_tray:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        tray = subprocess.Popen([str(pythonw), str(AGENT_DIR / "tray_main.pyw")],
                                env={**os.environ, "OGK_AGENT_DIR": str(directory)})
    print("Agent đang chạy ở chế độ console. Nhấn Ctrl+C để dừng.")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        agent.stop()
        if tray:
            tray.terminate()


def cmd_tray(_args) -> None:
    from .tray import main
    sys.exit(main())


def cmd_install(args) -> None:
    _need_admin()
    import winreg
    from . import service, winutil
    directory = data_dir()
    winutil.secure_data_dir(directory)  # ACL: chỉ SYSTEM và Administrators được ghi
    if args.prepare_only:
        print(f"Đã tạo thư mục dữ liệu {directory} với ACL an toàn.")
        return
    if service.service_state() != "chưa cài":
        service.remove_service()
        time.sleep(2)
    service.install_service(sys.executable, AGENT_DIR / "service_main.py")
    # Tray UI tự chạy khi bất kỳ người dùng nào đăng nhập (HKLM Run) — "start with Windows".
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, winutil.RUN_KEY) as key:
        winreg.SetValueEx(key, "OGKTray", 0, winreg.REG_SZ, f'"{pythonw}" "{AGENT_DIR / "tray_main.pyw"}"')
    import win32serviceutil
    win32serviceutil.StartService(winutil.SERVICE_NAME)
    print("Đã cài dịch vụ OGKAgent (tự khởi động cùng Windows) và Tray UI (tự chạy khi đăng nhập).")
    print("Biểu tượng la bàn sẽ xuất hiện ở khay hệ thống trong vài giây.")


def cmd_uninstall(args) -> None:
    """Gỡ cài đặt hợp pháp: nhập mật khẩu phụ huynh ngay trên máy trẻ; máy chủ ghi sự kiện gỡ."""
    _need_admin()
    import winreg
    from . import service, winutil
    from .client import ServerClient
    from .store import Store
    directory = data_dir()
    store = Store(directory / "agent.sqlite3")
    client = ServerClient(store, directory)
    if client.paired:
        password = getpass.getpass("Mật khẩu tài khoản phụ huynh: ")
        try:
            client.request("POST", "/api/device/uninstall", {"password": password})
            print("Máy chủ đã xác nhận và ghi nhận sự kiện gỡ cài đặt.")
        except Exception as exc:
            if not args.offline:
                sys.exit(f"Không gỡ được: {exc}\n(Nếu máy chủ không còn hoạt động, thêm --offline để gỡ "
                         "bằng quyền Administrator; việc này được ghi vào Windows Event Log.)")
            subprocess.run(["eventcreate", "/T", "WARNING", "/ID", "900", "/L", "APPLICATION", "/SO", "OGKAgent",
                            "/D", "OGK-Agent bị gỡ ngoại tuyến bằng quyền Administrator."], capture_output=True)
    original = store.get("dns_original", {})
    store.close()
    service.remove_service()
    winutil.restore_dns(original)
    winutil.firewall_remove()
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, winutil.RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, "OGKTray")
    except OSError:
        pass
    import psutil
    for proc in psutil.process_iter(["name", "cmdline"]):  # đóng Tray UI đang chạy
        if (proc.info["name"] or "").lower().startswith("pythonw") and "tray_main.pyw" in " ".join(
                proc.info["cmdline"] or []):
            proc.kill()
    if args.purge:
        import shutil
        shutil.rmtree(directory, ignore_errors=True)
        print("Đã xóa dữ liệu cục bộ của agent.")
    print("Đã gỡ OGK-Agent: dịch vụ, Tray UI, luật tường lửa; DNS đã trả về như cũ.")


def cmd_status(_args) -> None:
    from . import service
    from .store import Store
    directory = data_dir()
    print(f"Thư mục dữ liệu : {directory}")
    print(f"Dịch vụ         : {service.service_state()}")
    db = directory / "agent.sqlite3"
    if not db.exists():
        print("Ghép đôi        : chưa")
        return
    store = Store(db)
    policy = store.get("policy")
    print(f"Ghép đôi        : {'rồi' if store.get('device_id') and not store.get('revoked') else 'chưa'}")
    print(f"Máy chủ         : {store.get('server_url', '')}")
    print(f"Chính sách      : phiên bản {policy['doc']['version'] if policy else '—'}")
    print(f"Sự kiện chờ gửi : {store.count_events()}")


def main() -> None:
    ap = argparse.ArgumentParser(prog="ogk_agent", description="OGK-Agent — tác tử minh bạch trên máy của trẻ")
    ap.add_argument("--data-dir", help="Thư mục dữ liệu (mặc định %%ProgramData%%\\OGK)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("enroll", help="Ghép đôi với tài khoản phụ huynh")
    p.add_argument("--server", required=True)
    p.add_argument("--code", required=True)
    p.add_argument("--pin", required=True, help="Dấu vân tay SHA-256 của chứng chỉ máy chủ")
    p.add_argument("--name")
    p.set_defaults(fn=cmd_enroll)
    p = sub.add_parser("set-server", help="Đổi địa chỉ máy chủ, giữ nguyên chứng chỉ đã ghim")
    p.add_argument("--server", required=True)
    p.set_defaults(fn=cmd_set_server)
    p = sub.add_parser("run", help="Chạy thử ở chế độ console")
    p.add_argument("--dns-port", type=int, default=15353,
                   help="Cổng DNS proxy khi chạy thử (dịch vụ thật dùng cổng 53)")
    p.add_argument("--no-dns", action="store_true")
    p.add_argument("--no-tray", action="store_true")
    p.add_argument("--dry-lock", action="store_true", help="Chỉ hiện màn hình giải thích, không khóa máy thật")
    p.set_defaults(fn=cmd_run)
    sub.add_parser("tray", help="Chạy Tray UI").set_defaults(fn=cmd_tray)
    p = sub.add_parser("install", help="Cài dịch vụ và Tray UI")
    p.add_argument("--prepare-only", action="store_true", help="Chỉ tạo thư mục dữ liệu và đặt ACL")
    p.set_defaults(fn=cmd_install)
    p = sub.add_parser("uninstall", help="Gỡ cài đặt (cần mật khẩu phụ huynh)")
    p.add_argument("--offline", action="store_true")
    p.add_argument("--purge", action="store_true", help="Xóa cả dữ liệu cục bộ")
    p.set_defaults(fn=cmd_uninstall)
    sub.add_parser("status", help="Xem trạng thái").set_defaults(fn=cmd_status)
    args = ap.parse_args()
    if args.data_dir:
        os.environ["OGK_AGENT_DIR"] = str(Path(args.data_dir).resolve())
    args.fn(args)


if __name__ == "__main__":
    main()
