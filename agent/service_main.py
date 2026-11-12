"""Tệp mà Service Control Manager khởi chạy (binPath của dịch vụ OGKAgent)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ogk_agent.service import run_as_service  # noqa: E402

if __name__ == "__main__":
    run_as_service()
