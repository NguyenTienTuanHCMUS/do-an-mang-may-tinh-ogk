"""API cục bộ 127.0.0.1 (có token) để Tray UI nói chuyện với dịch vụ, và trang giải thích khi web bị chặn."""
import hmac
import html
import json
import logging
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

log = logging.getLogger("ogk.local")

ABOUT_TEXT = {
    "title": "Ứng dụng này ghi nhận gì về em?",
    "collects": [
        "Tên ứng dụng em mở (ví dụ: chrome.exe) và em dùng trong bao lâu.",
        "Tên trang web em vào, chỉ phần tên chính (ví dụ: youtube.com).",
        "Hôm nay em đã dùng máy bao nhiêu phút.",
        "Những lần một ứng dụng hay trang web bị chặn, và những lần em xin thêm giờ.",
    ],
    "never": [
        "Không đọc tin nhắn, thư hay bài làm của em.",
        "Không ghi lại em gõ phím gì.",
        "Không chụp ảnh màn hình, không bật camera hay micro.",
        "Không ghi địa chỉ đầy đủ của trang web hay tên cửa sổ.",
        "Không chạy lén: biểu tượng la bàn luôn hiện ở góc màn hình khi ứng dụng đang chạy.",
    ],
    "rights": [
        "Em xem được đúng những gì ba mẹ xem ở mục “Hôm nay em đã dùng gì”.",
        "Em xem được ba mẹ đã đổi luật nào, lúc nào.",
        "Em có thể bấm “Xin thêm giờ” hoặc “Em nghĩ bị chặn nhầm” để nói với ba mẹ.",
        "Dữ liệu tự xóa sau 90 ngày. Ba mẹ có thể xóa hết bất cứ lúc nào.",
        "Nếu em cần giúp đỡ, em luôn gọi được Tổng đài 111 (miễn phí) và vào được trang của trường.",
    ],
}


def _make_handler(agent):
    class Handler(BaseHTTPRequestHandler):
        server_version = "OGK-Local"

        def log_message(self, *args):
            pass

        def _send(self, code: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self) -> bool:
            # Chỉ nhận yêu cầu có token cục bộ và đúng Host loopback (chống trang web gọi lén).
            token = self.headers.get("X-OGK-Token", "")
            host = (self.headers.get("Host") or "").split(":")[0]
            return hmac.compare_digest(token, agent.local_token) and host in ("127.0.0.1", "localhost")

        def _body(self) -> dict:
            length = min(int(self.headers.get("Content-Length") or 0), 65536)
            try:
                return json.loads(self.rfile.read(length) or b"{}") if length else {}
            except ValueError:
                return {}

        def _handle(self, method: str) -> None:
            if not self._authorized():
                return self._send(403, {"error": "forbidden"})
            try:
                path = self.path.split("?")[0]
                if method == "POST" and path == "/tick":
                    return self._send(200, agent.tray_tick(self._body()))
                if method == "GET" and path == "/status":
                    return self._send(200, agent.status())
                if method == "GET" and path == "/about":
                    return self._send(200, ABOUT_TEXT)
                if method == "GET" and path == "/today":
                    return self._send(200, agent.today_report())
                if method == "GET" and path == "/audit":
                    return self._send(200, agent.client.request("GET", "/api/child/audit"))
                if method == "GET" and path == "/requests":
                    return self._send(200, agent.client.request("GET", "/api/requests"))
                if method == "POST" and path == "/request":
                    b = self._body()
                    return self._send(200, agent.child_request(
                        str(b.get("type", "more_time")), str(b.get("subject", "")), str(b.get("message", "")),
                        int(b.get("minutes", 15))))
                self._send(404, {"error": "not found"})
            except Exception as exc:
                self._send(502, {"error": "Chưa kết nối được tới máy chủ của ba mẹ. Em thử lại sau nhé.",
                                 "detail": str(exc)[:200]})

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

    return Handler


def start_local_api(agent, port: int) -> ThreadingHTTPServer:
    ThreadingHTTPServer.daemon_threads = True
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), _make_handler(agent))
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(agent))
    info = {"port": server.server_address[1], "token": agent.local_token, "pid": os.getpid()}
    # Tệp nằm trong thư mục public (Users chỉ đọc) để Tray UI trong phiên của trẻ đọc được.
    (agent.data_dir / "public" / "local_api.json").write_text(json.dumps(info), encoding="utf-8")
    threading.Thread(target=server.serve_forever, name="ogk-local", daemon=True).start()
    log.info("API cục bộ tại 127.0.0.1:%s", info["port"])
    return server


_BLOCK_PAGE = """<!doctype html><html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Trang đã bị chặn</title>
<style>body{{font-family:"Segoe UI",sans-serif;background:#eef3ff;color:#1d2433;display:grid;place-items:center;
min-height:100vh;margin:0}}main{{background:#fff;max-width:520px;padding:32px;border-radius:20px;text-align:center;
box-shadow:0 8px 30px #0002}}h1{{font-size:1.5rem}}.big{{font-size:4rem}}p{{font-size:1.1rem;line-height:1.5}}
small{{color:#667085}}</style></head><body><main><div class="big">🧭</div>
<h1>Trang <b>{domain}</b> đã bị chặn</h1><p>{reason}</p>
<p>Nếu em nghĩ trang này bị chặn nhầm, hãy bấm vào biểu tượng la bàn ở góc màn hình rồi chọn
<b>“Em nghĩ trang này bị chặn nhầm”</b> để nói với ba mẹ.</p>
<small>Đây không phải lỗi mạng. Ứng dụng đồng hành OGK hiển thị thông báo này.</small></main></body></html>"""


def start_block_page(agent):
    """Trang giải thích tại 127.0.0.1:80 — nơi các tên miền bị chặn được trỏ về (NT4: không giả vờ lỗi mạng)."""
    class Page(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            host = (self.headers.get("Host") or "").split(":")[0].lower()
            domain, reason = agent.block_page_text(host)
            body = _BLOCK_PAGE.format(domain=html.escape(domain), reason=html.escape(reason)).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_POST = do_HEAD = do_GET

    try:
        server = ThreadingHTTPServer(("127.0.0.1", 80), Page)
    except OSError as exc:
        log.warning("Không mở được trang giải thích ở cổng 80 (%s); vẫn thông báo qua Tray UI", exc)
        return None
    threading.Thread(target=server.serve_forever, name="ogk-blockpage", daemon=True).start()
    return server
