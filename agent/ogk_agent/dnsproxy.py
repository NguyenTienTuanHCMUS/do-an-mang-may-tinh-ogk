"""DNS proxy cục bộ (mặc định 127.0.0.1:53, UDP + TCP) có lọc theo chính sách."""
import logging
import socket
import socketserver
import struct
import threading
import time

from dnslib import AAAA, CNAME, QTYPE, RCODE, RR, A, DNSRecord

from .dnsfilter import Decision, decide, normalize

log = logging.getLogger("ogk.dns")
SINKHOLE_V4 = "127.0.0.1"  # trang giải thích lý do chặn chạy tại đây (cổng 80)


class DnsProxy:
    def __init__(self, get_policy, upstreams, on_decision=None, host="127.0.0.1", port=53):
        self.get_policy = get_policy
        self.upstreams = list(upstreams) or ["1.1.1.1", "8.8.8.8"]
        self.on_decision = on_decision or (lambda name, decision: None)
        self.host, self.port = host, port
        self._cache: dict[tuple, tuple[float, bytes]] = {}
        self._cache_lock = threading.Lock()
        self._bad: dict[str, float] = {}
        self._servers: list[socketserver.BaseServer] = []
        self.stats = {"queries": 0, "blocked": 0, "rewritten": 0, "upstream_fail": 0}

    # ----- xử lý một truy vấn -----
    def resolve(self, data: bytes) -> bytes | None:
        try:
            req = DNSRecord.parse(data)
        except Exception:
            return None
        if not req.questions:
            return None
        qname = normalize(str(req.q.qname))
        qtype = QTYPE.get(req.q.qtype, str(req.q.qtype))
        decision = decide(qname, self.get_policy())
        self.stats["queries"] += 1
        try:
            self.on_decision(qname, decision)
        except Exception:
            log.exception("on_decision lỗi")
        if decision.action == "nxdomain":
            self.stats["blocked"] += 1
            reply = req.reply()
            reply.header.rcode = RCODE.NXDOMAIN
            return reply.pack()
        if decision.action == "block":
            self.stats["blocked"] += 1
            reply = req.reply()
            if qtype == "A":  # trỏ về trang giải thích cục bộ thay vì giả vờ lỗi mạng
                reply.add_answer(RR(req.q.qname, QTYPE.A, rdata=A(SINKHOLE_V4), ttl=10))
            return reply.pack()
        if decision.action == "rewrite":
            self.stats["rewritten"] += 1
            return self._rewrite(req, qtype, decision)
        return self._forward(data, qname, req.q.qtype)

    def _rewrite(self, req: DNSRecord, qtype: str, decision: Decision) -> bytes:
        """SafeSearch: trả CNAME sang miền cưỡng chế và kèm địa chỉ của miền đó."""
        reply = req.reply()
        if qtype not in ("A", "AAAA"):
            return reply.pack()  # không trả bản ghi HTTPS/SVCB để trình duyệt không đi đường khác
        reply.add_answer(RR(req.q.qname, QTYPE.CNAME, rdata=CNAME(decision.target), ttl=300))
        sub = DNSRecord.question(decision.target, qtype)
        raw = self._forward(sub.pack(), decision.target, req.q.qtype)
        try:
            for rr in DNSRecord.parse(raw).rr:
                if rr.rtype == QTYPE.A:
                    reply.add_answer(RR(decision.target, QTYPE.A, rdata=A(str(rr.rdata)), ttl=min(rr.ttl, 300)))
                elif rr.rtype == QTYPE.AAAA:
                    reply.add_answer(RR(decision.target, QTYPE.AAAA, rdata=AAAA(str(rr.rdata)), ttl=min(rr.ttl, 300)))
        except Exception:
            reply.header.rcode = RCODE.SERVFAIL
        return reply.pack()

    def _forward(self, data: bytes, qname: str, qtype: int) -> bytes:
        key = (qname, qtype)
        now = time.monotonic()
        with self._cache_lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return data[:2] + hit[1][2:]  # giữ nguyên ID của truy vấn
        candidates = [u for u in self.upstreams if self._bad.get(u, 0) <= now] or list(self.upstreams)
        for upstream in candidates:
            try:
                resp = self._ask(upstream, data)
            except OSError:
                self._bad[upstream] = now + 60  # upstream không trả lời: tạm bỏ qua 60 giây
                continue
            self._remember(key, resp, now)
            return resp
        self.stats["upstream_fail"] += 1
        try:
            reply = DNSRecord.parse(data).reply()
            reply.header.rcode = RCODE.SERVFAIL
            return reply.pack()
        except Exception:
            return data

    @staticmethod
    def _ask(upstream: str, data: bytes, timeout: float = 2.0) -> bytes:
        family = socket.AF_INET6 if ":" in upstream else socket.AF_INET
        with socket.socket(family, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.sendto(data, (upstream, 53))
            resp, _ = s.recvfrom(4096)
        if len(resp) > 3 and resp[2] & 0x02:  # cờ TC: câu trả lời bị cắt, hỏi lại bằng TCP
            with socket.create_connection((upstream, 53), timeout=timeout) as t:
                t.sendall(struct.pack("!H", len(data)) + data)
                size = struct.unpack("!H", _recv_exact(t, 2))[0]
                resp = _recv_exact(t, size)
        return resp

    def _remember(self, key, resp: bytes, now: float) -> None:
        try:
            rec = DNSRecord.parse(resp)
            ttl = min([rr.ttl for rr in rec.rr] or [30])
        except Exception:
            return
        ttl = max(5, min(ttl, 300))
        with self._cache_lock:
            if len(self._cache) > 5000:
                self._cache.clear()
            self._cache[key] = (now + ttl, resp)

    def flush_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()

    # ----- máy chủ UDP/TCP -----
    def start(self) -> None:
        proxy = self

        class UdpHandler(socketserver.BaseRequestHandler):
            def handle(self):
                data, sock = self.request
                resp = proxy.resolve(data)
                if resp:
                    sock.sendto(resp, self.client_address)

        class TcpHandler(socketserver.BaseRequestHandler):
            def handle(self):
                try:
                    self.request.settimeout(5)
                    size = struct.unpack("!H", _recv_exact(self.request, 2))[0]
                    resp = proxy.resolve(_recv_exact(self.request, size))
                    if resp:
                        self.request.sendall(struct.pack("!H", len(resp)) + resp)
                except (OSError, struct.error):
                    pass

        socketserver.ThreadingUDPServer.daemon_threads = True
        socketserver.ThreadingTCPServer.daemon_threads = True
        socketserver.ThreadingTCPServer.allow_reuse_address = True

        class Udp6(socketserver.ThreadingUDPServer):
            address_family = socket.AF_INET6

        class Tcp6(socketserver.ThreadingTCPServer):
            address_family = socket.AF_INET6

        # Bắt buộc mở được UDP IPv4; TCP và IPv6 (::1) là phần bổ sung.
        self._servers.append(socketserver.ThreadingUDPServer((self.host, self.port), UdpHandler))
        extras = [(socketserver.ThreadingTCPServer, self.host, TcpHandler)]
        if self.host == "127.0.0.1":
            extras += [(Udp6, "::1", UdpHandler), (Tcp6, "::1", TcpHandler)]
        for cls, host, handler in extras:
            try:
                self._servers.append(cls((host, self.port), handler))
            except OSError as exc:
                log.warning("Không mở được %s tại %s:%s (%s)", cls.__name__, host, self.port, exc)
        for srv in self._servers:
            threading.Thread(target=srv.serve_forever, name="ogk-dns", daemon=True).start()
        log.info("DNS proxy lắng nghe tại %s:%s, upstream %s", self.host, self.port, self.upstreams)

    def stop(self) -> None:
        for srv in self._servers:
            srv.shutdown()
            srv.server_close()
        self._servers.clear()


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise OSError("kết nối đóng sớm")
        buf += chunk
    return buf
