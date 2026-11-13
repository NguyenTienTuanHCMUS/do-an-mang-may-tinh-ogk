"""Điểm vào của OGK-Setup.exe (bộ cài có giao diện).   OGK-Setup.exe [uninstall]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from ogk_agent.setup_gui import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
