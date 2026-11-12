"""Vị trí dữ liệu của agent."""
import os
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parent.parent  # thư mục /agent


def data_dir() -> Path:
    """Mặc định %ProgramData%\\OGK (ACL chỉ SYSTEM/Administrators ghi). Đặt OGK_AGENT_DIR để chạy thử."""
    override = os.environ.get("OGK_AGENT_DIR")
    if override:
        return Path(override)
    return Path(os.environ.get("ProgramData", r"C:\ProgramData")) / "OGK"
