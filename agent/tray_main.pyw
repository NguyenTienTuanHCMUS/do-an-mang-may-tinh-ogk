"""Khởi chạy Tray UI của trẻ (được gọi từ khóa Run lúc đăng nhập và từ dịch vụ)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ogk_agent.tray import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
