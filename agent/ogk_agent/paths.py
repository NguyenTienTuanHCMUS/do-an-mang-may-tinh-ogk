"""Vị trí dữ liệu và dòng lệnh khởi chạy của agent (chạy từ mã nguồn Python hoặc từ bản .exe đóng gói)."""
import os
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))  # True khi chạy từ ogk-agent.exe / OGK-Setup.exe (PyInstaller)
AGENT_EXE = "ogk-agent.exe"
SETUP_EXE = "OGK-Setup.exe"
# Thư mục chứa agent: thư mục /agent của mã nguồn, hoặc thư mục chứa tệp .exe
AGENT_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Mặc định %ProgramData%\\OGK (ACL chỉ SYSTEM/Administrators ghi). Đặt OGK_AGENT_DIR để chạy thử."""
    override = os.environ.get("OGK_AGENT_DIR")
    if override:
        return Path(override)
    return Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "OGK"


def default_install_dir() -> Path:
    return Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "OGK-Agent"


def command(mode: str, frozen: bool | None = None, base: Path | None = None) -> str:
    """Dòng lệnh chạy agent ở chế độ 'service' hoặc 'tray'.

    Bản .exe: "<base>\\ogk-agent.exe service|tray". Bản mã nguồn: python service_main.py / pythonw tray_main.pyw.
    """
    frozen = FROZEN if frozen is None else frozen
    base = Path(base or AGENT_DIR)
    if frozen:
        return f'"{base / AGENT_EXE}" {mode}'
    if mode == "tray":
        return f'"{Path(sys.executable).with_name("pythonw.exe")}" "{base / "tray_main.pyw"}"'
    return f'"{sys.executable}" "{base / "service_main.py"}"'
