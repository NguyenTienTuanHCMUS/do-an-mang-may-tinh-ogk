"""Đóng gói agent thành bộ cài một tệp: dist/OGK-Setup.exe (máy trẻ không cần cài Python).

  .venv\\Scripts\\python -m pip install pyinstaller
  .venv\\Scripts\\python tools\\build_exe.py [--server https://192.168.1.6:8443]

Chạy trên máy đặt server để dấu vân tay chứng chỉ được điền sẵn vào bộ cài.
Bên trong: ogk-agent.exe (dịch vụ + Tray UI, không có cửa sổ console) được đóng kèm vào OGK-Setup.exe
(giao diện cài/gỡ, yêu cầu quyền Administrator qua UAC).
"""
import argparse
import json
import shutil
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = ROOT / "agent"
BUILD = ROOT / "build"
DIST = ROOT / "dist"
sys.path.insert(0, str(ROOT / "server"))


def lan_ip() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # không gửi gói nào, chỉ để hệ điều hành chọn card mạng
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


def make_icon(path: Path) -> None:
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((8, 8, 248, 248), fill="#2f6fed")
    d.ellipse((36, 36, 220, 220), outline="white", width=12)
    d.polygon([(128, 52), (152, 128), (128, 204), (104, 128)], fill="white")   # kim la bàn
    d.polygon([(128, 52), (152, 128), (104, 128)], fill="#ff6b72")
    img.save(path, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--server", help="Địa chỉ máy chủ điền sẵn trong bộ cài (mặc định: IP LAN của máy này)")
    ap.add_argument("--port", type=int, default=8443)
    args = ap.parse_args()
    import PyInstaller.__main__ as pyi

    BUILD.mkdir(exist_ok=True)
    from ogk_server import tls  # đọc chứng chỉ server/data/certs (tạo nếu chưa có)
    tls.ensure_cert()
    config = {"server": (args.server or f"https://{lan_ip()}:{args.port}").rstrip("/"), "pin": tls.cert_fingerprint()}
    (BUILD / "setup_config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    icon = BUILD / "ogk.ico"
    make_icon(icon)
    common = ["--noconfirm", "--clean", "--onefile", "--noconsole", f"--icon={icon}", f"--paths={AGENT}",
              f"--workpath={BUILD / 'work'}", f"--specpath={BUILD}", "--log-level=WARN"]

    print("[1/2] Đóng gói ogk-agent.exe …")
    pyi.run([*common, "--name=ogk-agent", f"--distpath={BUILD / 'stage'}",
             "--hidden-import=win32timezone", "--hidden-import=servicemanager",
             "--collect-submodules=pystray", "--collect-submodules=websockets", str(AGENT / "agent_entry.py")])

    print("[2/2] Đóng gói OGK-Setup.exe …")
    pyi.run([*common, "--name=OGK-Setup", "--uac-admin", f"--distpath={DIST}",
             f"--add-binary={BUILD / 'stage' / 'ogk-agent.exe'};.",
             f"--add-data={BUILD / 'setup_config.json'};.",
             "--hidden-import=win32timezone", str(AGENT / "setup_entry.py")])
    shutil.copy2(BUILD / "stage" / "ogk-agent.exe", DIST / "ogk-agent.exe")  # để tự kiểm tra (selftest)
    size = (DIST / "OGK-Setup.exe").stat().st_size / 1e6
    print(f"\nXong: {DIST / 'OGK-Setup.exe'} ({size:.1f} MB)")
    print(f"Điền sẵn: máy chủ {config['server']}, dấu vân tay {config['pin'][:16]}…")
    print(f"Máy trẻ tải về tại: {config['server']}/download/OGK-Setup.exe")


if __name__ == "__main__":
    main()
