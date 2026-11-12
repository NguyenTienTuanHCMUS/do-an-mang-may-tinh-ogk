"""Cấu hình máy chủ. Mọi bí mật lấy từ biến môi trường (tệp .env), không hardcode."""
import base64
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

SERVER_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = SERVER_DIR.parent
ENV_FILE = Path(os.environ.get("OGK_ENV_FILE", SERVER_DIR / ".env"))


def _ensure_secrets() -> None:
    """Nạp .env; nếu thiếu khóa thì sinh ngẫu nhiên và ghi vào .env (lần chạy đầu)."""
    load_dotenv(ENV_FILE)
    missing = {}
    for key in ("OGK_DATA_KEY", "OGK_TOKEN_SECRET"):
        if not os.environ.get(key):
            missing[key] = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    if missing:
        ENV_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(ENV_FILE, "a", encoding="utf-8") as f:
            for k, v in missing.items():
                f.write(f"{k}={v}\n")
        os.environ.update(missing)


_ensure_secrets()

DATA_DIR = Path(os.environ.get("OGK_DATA_DIR", SERVER_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "ogk.sqlite3"
CERT_FILE = DATA_DIR / "certs" / "server.crt"
KEY_FILE = DATA_DIR / "certs" / "server.key"
POLICY_KEY_FILE = DATA_DIR / "policy_signing.key"

DATA_KEY = base64.urlsafe_b64decode(os.environ["OGK_DATA_KEY"])      # AES-256-GCM
TOKEN_SECRET = base64.urlsafe_b64decode(os.environ["OGK_TOKEN_SECRET"])  # HMAC token thiết bị

HOST = os.environ.get("OGK_HOST", "0.0.0.0")
PORT = int(os.environ.get("OGK_PORT", "8443"))
COOKIE_SECURE = os.environ.get("OGK_COOKIE_SECURE", "1") != "0"

SESSION_HOURS = 12
ACCESS_TOKEN_SEC = 15 * 60
REFRESH_TOKEN_SEC = 60 * 24 * 3600
ENROLL_CODE_SEC = 10 * 60
RETENTION_DAYS = 90
AUDIT_RETENTION_DAYS = 365
LOGIN_MAX_FAILS = 5
LOGIN_LOCK_SEC = 15 * 60
MIN_PASSWORD_LEN = 10
TZ_OFFSET_MIN = 7 * 60  # Việt Nam, UTC+7
DEVICE_ONLINE_SEC = 150

RATE_LOGIN_PER_MIN = int(os.environ.get("OGK_RATE_LOGIN", "10"))
RATE_API_PER_MIN = int(os.environ.get("OGK_RATE_API", "600"))
