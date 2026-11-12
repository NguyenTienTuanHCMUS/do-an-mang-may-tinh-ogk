"""Hàm bảo mật: băm mật khẩu Argon2id, AES-GCM, token thiết bị, chữ ký chính sách, rate limit."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from . import config

_ph = PasswordHasher()  # mặc định là Argon2id
_DUMMY_HASH = _ph.hash("dummy-password-for-timing")


# ---------- Mật khẩu ----------
def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """So khớp mật khẩu; nếu tài khoản không tồn tại vẫn băm giả để tránh lộ qua thời gian phản hồi."""
    try:
        return _ph.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


# ---------- Mã hóa trường nhạy cảm (AES-256-GCM) ----------
def encrypt_field(plain: str) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(config.DATA_KEY).encrypt(nonce, plain.encode("utf-8"), None)
    return base64.b64encode(nonce + ct).decode()


def decrypt_field(token: str) -> str:
    if not token:
        return ""
    try:
        raw = base64.b64decode(token)
        return AESGCM(config.DATA_KEY).decrypt(raw[:12], raw[12:], None).decode("utf-8")
    except Exception:
        return "(không giải mã được)"


# ---------- Token truy cập của thiết bị (hạn 15 phút, ký HMAC-SHA256) ----------
def make_access_token(device_id: str, now: float | None = None) -> str:
    exp = int((now or time.time()) + config.ACCESS_TOKEN_SEC)
    msg = f"{device_id}.{exp}"
    sig = hmac.new(config.TOKEN_SECRET, msg.encode(), hashlib.sha256).hexdigest()
    return f"{msg}.{sig}"


def verify_access_token(token: str, now: float | None = None) -> str | None:
    """Trả về device_id nếu token hợp lệ và còn hạn."""
    try:
        device_id, exp, sig = token.split(".")
        expected = hmac.new(config.TOKEN_SECRET, f"{device_id}.{exp}".encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected) or int(exp) < (now or time.time()):
            return None
        return device_id
    except (ValueError, AttributeError):
        return None


def new_secret_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


# ---------- Chữ ký toàn vẹn của chính sách (Ed25519) ----------
def _load_policy_key() -> Ed25519PrivateKey:
    path = config.POLICY_KEY_FILE
    if path.exists():
        return serialization.load_pem_private_key(path.read_bytes(), password=None)
    key = Ed25519PrivateKey.generate()
    path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return key


_policy_key = _load_policy_key()


def canonical_json(doc: dict) -> bytes:
    """Dạng chuẩn hóa để ký/kiểm: khóa sắp xếp, không khoảng trắng."""
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_policy(doc: dict) -> str:
    return base64.b64encode(_policy_key.sign(canonical_json(doc))).decode()


def policy_public_key_b64() -> str:
    raw = _policy_key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return base64.b64encode(raw).decode()


# ---------- Giới hạn tần suất theo IP (cửa sổ trượt, trong bộ nhớ) ----------
class RateLimiter:
    def __init__(self):
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window: float = 60.0, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            if len(self._hits) > 20000:  # chống phình bộ nhớ
                self._hits.clear()
            return True


rate_limiter = RateLimiter()
