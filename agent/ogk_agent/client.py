"""Kết nối tới OGK-Server: TLS 1.2+, ghim chứng chỉ (certificate pinning), token ngắn hạn + refresh."""
import hashlib
import logging
import ssl
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

log = logging.getLogger("ogk.client")


class PinError(Exception):
    """Chứng chỉ máy chủ không khớp dấu vân tay đã ghim — từ chối kết nối."""


class Revoked(Exception):
    """Thiết bị đã bị thu hồi phía máy chủ."""


def fetch_server_cert(server_url: str, expected_pin: str) -> str:
    """Lúc ghép đôi: lấy chứng chỉ máy chủ và chỉ chấp nhận nếu SHA-256 khớp mã phụ huynh nhập."""
    u = urlparse(server_url)
    if u.scheme != "https":
        raise PinError("Agent chỉ kết nối qua HTTPS")
    pem = ssl.get_server_certificate((u.hostname, u.port or 443), timeout=10)
    digest = hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()
    if digest != expected_pin.strip().lower().replace(":", ""):
        raise PinError(f"Dấu vân tay chứng chỉ không khớp (máy chủ gửi {digest})")
    return pem


def pinned_ssl_context(cert_file: Path) -> ssl.SSLContext:
    """Chỉ tin đúng chứng chỉ đã ghim; không dùng kho CA của hệ điều hành."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname = False  # danh tính máy chủ được bảo đảm bằng chính chứng chỉ đã ghim
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    ctx.load_verify_locations(cafile=str(cert_file))
    return ctx


def _peer_fingerprint(response: httpx.Response) -> str | None:
    stream = response.extensions.get("network_stream")
    ssl_obj = stream.get_extra_info("ssl_object") if stream else None
    der = ssl_obj.getpeercert(True) if ssl_obj else None
    return hashlib.sha256(der).hexdigest() if der else None


class ServerClient:
    def __init__(self, store, data_dir: Path, http: httpx.Client | None = None):
        self.store = store
        self.data_dir = Path(data_dir)
        self._http = http          # tiêm sẵn khi kiểm thử
        self._injected = http is not None
        self._access: str | None = None
        self._access_exp = 0.0
        self._lock = threading.RLock()

    # ----- cấu hình -----
    @property
    def server_url(self) -> str:
        return self.store.get("server_url", "")

    @property
    def paired(self) -> bool:
        return bool(self.store.get("device_id")) and not self.store.get("revoked", False)

    @property
    def cert_file(self) -> Path:
        return self.data_dir / "server_pinned.crt"

    def ssl_context(self) -> ssl.SSLContext:
        return pinned_ssl_context(self.cert_file)

    def _check_pin(self, response: httpx.Response) -> None:
        pin = self.store.get("server_pin")
        got = _peer_fingerprint(response)
        if pin and got != pin:
            response.close()
            raise PinError("Chứng chỉ máy chủ không khớp dấu vân tay đã ghim")

    def http(self) -> httpx.Client:
        with self._lock:
            if self._http is None:
                self._http = httpx.Client(base_url=self.server_url, verify=self.ssl_context(), timeout=10.0,
                                          event_hooks={"response": [self._check_pin]})
            return self._http

    def close(self) -> None:
        if self._http is not None and not self._injected:
            self._http.close()
            self._http = None

    # ----- ghép đôi và token -----
    def enroll(self, server_url: str, code: str, pin: str, fingerprint: str, device_name: str) -> dict:
        server_url = server_url.rstrip("/")
        if not self._injected:
            pem = fetch_server_cert(server_url, pin)
            self.cert_file.write_text(pem, encoding="ascii")
        self.store.set("server_url", server_url)
        self.store.set("server_pin", pin.strip().lower().replace(":", ""))
        self.close()
        r = self.http().post("/api/enroll", json={"code": code.strip().upper(), "fingerprint": fingerprint,
                                                  "device_name": device_name})
        if r.status_code != 200:
            raise RuntimeError(_detail(r))
        data = r.json()
        self.store.set("device_id", data["device_id"])
        self.store.set("child_id", data["child_id"])
        self.store.set("policy_public_key", data["policy_public_key"])
        self.store.set_secret("refresh_token", data["refresh_token"])
        self.store.set("revoked", False)
        self._access, self._access_exp = data["access_token"], time.monotonic() + data["access_expires_in"]
        return data

    def _refresh(self) -> None:
        r = self.http().post("/api/token/refresh", json={
            "device_id": self.store.get("device_id"), "refresh_token": self.store.get_secret("refresh_token") or ""})
        if r.status_code == 401:
            self.store.set("revoked", True)
            raise Revoked(_detail(r))
        r.raise_for_status()
        data = r.json()
        self.store.set_secret("refresh_token", data["refresh_token"])
        self._access, self._access_exp = data["access_token"], time.monotonic() + data["access_expires_in"]

    def auth_header(self) -> dict:
        with self._lock:
            if not self._access or time.monotonic() > self._access_exp - 60:
                self._refresh()
            return {"Authorization": f"Bearer {self._access}"}

    def request(self, method: str, path: str, json=None):
        """Gọi API có xác thực; tự làm mới token một lần nếu gặp 401."""
        for attempt in (0, 1):
            r = self.http().request(method, path, json=json, headers=self.auth_header())
            if r.status_code == 401 and attempt == 0:
                with self._lock:
                    self._access = None
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"{r.status_code}: {_detail(r)}")
            return r.json()


def _detail(r: httpx.Response) -> str:
    try:
        return str(r.json().get("detail", r.text))
    except ValueError:
        return r.text[:200]
