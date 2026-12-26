"""Lõi OGK-Agent: áp chính sách, đếm thời gian dùng thật, chặn ứng dụng, đồng bộ với máy chủ.

Chạy được ở hai chế độ: dịch vụ Windows (LocalSystem) hoặc console để phát triển/kiểm thử.
"""
import base64
import json
import logging
import math
import secrets
import threading
import time
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import __version__
from . import timekeeper as tk
from .appcontrol import AppMatcher, Verdict, block_reason
from .client import PinError, Revoked, ServerClient
from .dnsfilter import Decision, reason_text, registrable
from .store import Store

log = logging.getLogger("ogk.agent")

WARN_THRESHOLDS = (600, 300, 60)   # cảnh báo trước 10, 5, 1 phút
GRACE_SEC = 60                     # ân hạn để trẻ lưu bài
IDLE_LIMIT_SEC = 300               # không thao tác quá 5 phút thì ngừng đếm
LOCK_NOTICE_SEC = 3                # hiện lý do 3 giây rồi mới khóa (tổng < 5 giây)
HEARTBEAT_SEC = 60
RETENTION_DAYS = 90
LOCAL_API_PORT = 47615

LOCK_TEXT = {
    "parent": "Ba mẹ đã tạm khóa máy từ xa.",
    "schedule": "Bây giờ không nằm trong khung giờ được dùng máy của lịch tuần.",
    "quota": "Em đã dùng hết thời gian dùng máy của hôm nay.",
}


def canonical_json(doc: dict) -> bytes:
    return json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def verify_policy(doc: dict, signature_b64: str, public_key_b64: str) -> bool:
    """Kiểm chữ ký Ed25519 của chính sách; sai chữ ký thì agent từ chối áp dụng."""
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64))
        key.verify(base64.b64decode(signature_b64), canonical_json(doc))
        return True
    except (InvalidSignature, ValueError, TypeError):
        return False


class Agent:
    def __init__(self, data_dir, *, service_mode=False, dns_port=53, enable_dns=True, dry_lock=False,
                 http=None, wall=time.time, mono=time.monotonic, platform=None, on_fatal=None):
        self.data_dir = Path(data_dir)
        (self.data_dir / "public").mkdir(parents=True, exist_ok=True)
        self.service_mode, self.dns_port, self.enable_dns, self.dry_lock = service_mode, dns_port, enable_dns, dry_lock
        self.store = Store(self.data_dir / "agent.sqlite3")
        self.client = ServerClient(self.store, self.data_dir, http)
        self.platform = platform
        self.mono = mono
        self.clock = tk.EffectiveClock(wall, mono, self.store.get("last_effective", 0.0))
        self.on_fatal = on_fatal
        self.lock = threading.RLock()
        self.stop_ev = threading.Event()
        self.kick = threading.Event()
        self.local_token = secrets.token_urlsafe(24)

        self.policy: dict | None = None
        self.matcher = AppMatcher(None)
        self.state = "init"
        self.lock_reason: str | None = None
        self.manual_lock = bool(self.store.get("manual_lock", False))
        self.sched_override_until = float(self.store.get("sched_override_until", 0.0))
        self.grace_until: float | None = None
        self.do_lock = False
        self._lock_notice_m: float | None = None
        self._lock_episode = False
        self.warned: set[int] = set()
        self.day = ""
        self.usage = {"used_sec": 0.0, "bonus_sec": 0, "groups": {}}
        self.other_devices_sec = 0
        self.until_lock = 0.0
        self.quota_sec = 0

        self.tray_report: dict | None = None
        self.notices: list[dict] = []
        self._notice_id = 0
        self.alerts: list[dict] = self.store.get("alerts", [])
        self._acks: set[int] = set()
        self._throttle: dict[str, float] = {}
        self._fg_acc: dict[str, float] = {}
        self._fg_seen: dict[str, float] = {}
        self._fg_flush_at = 0.0
        self._proc_cache: dict[tuple, Verdict] = {}
        self._last_m = mono()
        self._ticks = 0
        self.server_ok = False
        self.ws_connected = False
        self.dns = None
        self.dns_ok = False
        self._threads: list[threading.Thread] = []
        self._servers = []
        self._offline_alerted = False

        self._load_cached_policy()
        if self.clock.tamper_detail:
            self._alert("clock_tamper", self.clock.check_wall() or "")

    # ================= chính sách =================
    @property
    def paired(self) -> bool:
        return self.client.paired

    def _load_cached_policy(self) -> None:
        cached = self.store.get("policy")
        if not cached:
            return
        if verify_policy(cached["doc"], cached["signature"], self.store.get("policy_public_key", "")):
            self._apply_policy(cached["doc"])
        else:
            log.error("Chính sách trong bộ đệm sai chữ ký — bỏ qua")
            self._alert("policy_rejected", "bản lưu cục bộ sai chữ ký")

    def _apply_policy(self, doc: dict) -> None:
        with self.lock:
            self.policy = doc
            learned = self.store.get("learned_hashes", {})
            dirs = self.platform.system_dirs() if self.platform else ()
            self.matcher = AppMatcher(doc, learned, dirs)
            if self.platform:  # học trước mã băm của các tệp mang tên bị chặn
                for name in list(self.matcher.block_names):
                    for path in self.platform.find_exe(name):
                        digest = self.platform.exe_hash(path)
                        if digest:
                            self.matcher.learned.setdefault(digest, name)
                self.store.set("learned_hashes", self.matcher.learned)
            self._proc_cache.clear()
            if self.dns:
                self.dns.flush_cache()

    def accept_policy(self, doc: dict, signature: str) -> bool:
        """Nhận chính sách mới: phải đúng chữ ký, đúng trẻ và không lùi phiên bản."""
        if not verify_policy(doc, signature, self.store.get("policy_public_key", "")):
            self._alert("policy_rejected", f"phiên bản {doc.get('version')} sai chữ ký")
            return False
        if doc.get("child_id") != self.store.get("child_id"):
            self._alert("policy_rejected", "chính sách của trẻ khác")
            return False
        if self.policy and doc.get("version", 0) < self.policy.get("version", 0):
            self._alert("policy_rejected", "phiên bản cũ hơn bản đang dùng")
            return False
        self.store.set("policy", {"doc": doc, "signature": signature})
        self._apply_policy(doc)
        return True

    def dns_policy(self) -> dict | None:
        return self.policy if self.paired else None

    # ================= ghi nhận =================
    def _event(self, etype: str, subject: str, duration: int = 0) -> None:
        self.store.add_event(self.clock.now(), etype, subject, duration,
                             self.policy.get("policy_id") if self.policy else None)

    def _notice(self, kind: str, title: str, text: str, subject: str = "") -> None:
        self._notice_id += 1
        self.notices.append({"id": self._notice_id, "kind": kind, "title": title, "text": text,
                             "subject": subject, "at": self.mono()})
        del self.notices[:-30]

    def _alert(self, kind: str, detail: str) -> None:
        self.alerts.append({"kind": kind, "detail": detail[:120]})
        del self.alerts[:-20]
        self.store.set("alerts", self.alerts)
        log.warning("Cảnh báo %s: %s", kind, detail)

    def _throttled(self, key: str, seconds: float) -> bool:
        now = self.mono()
        if now - self._throttle.get(key, -1e9) < seconds:
            return True
        self._throttle[key] = now
        if len(self._throttle) > 2000:
            self._throttle.clear()
        return False

    @property
    def set_by(self) -> str:
        return (self.policy or {}).get("set_by", "ba mẹ")

    # ================= vòng lặp mỗi giây =================
    def _session_active(self, m: float) -> bool:
        """Trẻ đang thật sự dùng máy: có phiên, không khóa màn hình, có thao tác trong 5 phút gần nhất."""
        rep = self.tray_report
        if rep and m - rep["at"] < 5:
            return not rep["locked"] and rep["idle"] < IDLE_LIMIT_SEC
        if self.service_mode and self.platform:
            return self.platform.user_logged_in()  # Tray UI vắng mặt: tạm coi là đang dùng, watchdog sẽ mở lại
        return False

    def tick(self) -> None:
        with self.lock:
            m = self.mono()
            dt = max(0.0, min(m - self._last_m, 5.0))  # chặn bước nhảy lớn (ngủ máy, treo)
            self._last_m = m
            eff = self.clock.now()
            self._ticks += 1
            if self._ticks % 10 == 0:
                detail = self.clock.check_wall()
                if detail:
                    self._alert("clock_tamper", detail)
                self.store.set("last_effective", eff)
                self._persist_usage()
            pol = self.policy
            if pol is None or not self.paired:
                self.state, self.lock_reason, self.do_lock = "unpaired", None, False
                return
            tz = pol.get("tz_offset_min", 420)
            day = tk.local_day(eff, tz)
            if day != self.day:
                self._rollover(day, eff)
            active = self._session_active(m)
            if active:
                self.usage["used_sec"] += dt
            self._track_foreground(active, dt, eff)

            self.quota_sec = tk.quota_seconds(pol, eff) + self.usage["bonus_sec"]
            remaining = self.quota_sec - (self.usage["used_sec"] + self.other_devices_sec)
            in_schedule = tk.schedule_allowed(pol["schedule"], eff, tz)
            overridden = eff < self.sched_override_until
            if in_schedule:
                until_sched = tk.secs_until_schedule_block(pol["schedule"], eff, tz)
            else:
                until_sched = self.sched_override_until - eff if overridden else 0.0
            self.until_lock = max(0.0, min(remaining, until_sched))
            if self.manual_lock:
                reason = "parent"
            elif not in_schedule and not overridden:
                reason = "schedule"
            elif remaining <= 0:
                reason = "quota"
            else:
                reason = None
            self._advance_state(reason, active, m)

    def _advance_state(self, reason: str | None, active: bool, m: float) -> None:
        prev = self.state
        self.lock_reason = reason
        if reason is None:
            self.state, self.grace_until, self._lock_episode = "ok", None, False
            self.do_lock, self._lock_notice_m = False, None
            self._warn(self.until_lock)
            return
        if reason != "parent" and prev == "ok" and active and self.grace_until is None:
            self.grace_until = m + GRACE_SEC
            self._notice("grace", "Hết giờ rồi!", "Em có 60 giây để lưu bài trước khi máy khóa.")
        if reason != "parent" and self.grace_until is not None and m < self.grace_until:
            self.state = "grace"
            return
        self.state = "locked"
        if not self._lock_episode:
            self._lock_episode = True
            self._event("locked", reason)
        if not active:
            self.do_lock, self._lock_notice_m = False, None
            return
        if self._lock_notice_m is None:
            self._lock_notice_m = m  # Tray UI hiện màn hình giải thích trước khi khóa
        elif m - self._lock_notice_m >= LOCK_NOTICE_SEC:
            self.do_lock = True
            if m - self._lock_notice_m >= LOCK_NOTICE_SEC + 4 and not self.dry_lock and self.platform:
                self.platform.lock_fallback()  # Tray UI không khóa được thì dịch vụ tự khóa
                self._lock_notice_m = m

    def _warn(self, until: float) -> None:
        self.warned = {t for t in self.warned if until <= t + 30}
        for t in sorted(WARN_THRESHOLDS):
            if until <= t:
                if t not in self.warned:
                    self.warned.update(x for x in WARN_THRESHOLDS if x >= t)
                    minutes = max(1, math.ceil(until / 60))
                    self._event("quota_warning", f"{t // 60}_min")
                    self._notice("warning", f"Còn khoảng {minutes} phút",
                                 "Sắp hết giờ dùng máy. Em nhớ lưu bài nhé!")
                break

    def _rollover(self, day: str, eff: float) -> None:
        if self.day:
            self._persist_usage()
            self._flush_foreground(eff)
        self.day = day
        self.usage = self.store.usage_get(day)
        self.warned = set()
        self.other_devices_sec = 0
        self.store.purge(eff - RETENTION_DAYS * 86400,
                         tk.local_day(eff - RETENTION_DAYS * 86400, self.policy.get("tz_offset_min", 420)))

    def _persist_usage(self) -> None:
        if self.day:
            self.store.usage_put(self.day, self.usage)

    # ----- ứng dụng đang ở trước: chỉ lấy TÊN tệp thực thi và thời lượng -----
    def _track_foreground(self, active: bool, dt: float, eff: float) -> None:
        rep = self.tray_report
        name = ""
        if active and rep and rep.get("fg_pid") and rep["fg_pid"] != rep.get("pid") and self.platform:
            name = (self.platform.proc_name(rep["fg_pid"]) or "").lower()
        if name:
            if name not in self._fg_acc and eff - self._fg_seen.get(name, 0) > 600:
                self._event("app_start", name)
            self._fg_acc[name] = self._fg_acc.get(name, 0.0) + dt
            self._fg_seen[name] = eff
            group = self.matcher.group_of(name)
            if group:  # ngân sách theo nhóm ứng dụng: bộ đếm độc lập với hạn mức chung
                self.usage["groups"][group] = self.usage["groups"].get(group, 0.0) + dt
        if eff - self._fg_flush_at >= 300:
            self._flush_foreground(eff)

    def _flush_foreground(self, eff: float) -> None:
        for name, seconds in self._fg_acc.items():
            if seconds >= 1:
                self._event("app_stop", name, int(seconds))
        self._fg_acc.clear()
        self._fg_flush_at = eff

    # ================= kiểm soát ứng dụng =================
    def scan_apps(self) -> None:
        pol, matcher = self.policy, self.matcher
        if pol is None or not self.paired or not self.platform:
            return
        budgets = pol.get("group_budgets", {})
        with self.lock:
            used = dict(self.usage["groups"])
        exhausted = {g for g, mins in budgets.items() if used.get(g, 0) >= mins * 60}
        alive = {}
        learned_before = len(matcher.learned)
        for p in self.platform.processes():
            key = (p.pid, p.create_time)
            verdict = self._proc_cache.get(key)
            if verdict is None:
                verdict = matcher.check(p.name, p.exe, self.platform.exe_hash, self.platform.original_name)
            alive[key] = verdict
            if not verdict.blocked and verdict.group and verdict.group in exhausted:
                verdict = Verdict(True, verdict.rule, "group_budget", verdict.group)
            if verdict.blocked:
                self._block_app(p, verdict)
        self._proc_cache = alive
        if len(matcher.learned) != learned_before:
            self.store.set("learned_hashes", matcher.learned)

    def _block_app(self, proc, verdict: Verdict) -> None:
        """Kết thúc tiến trình và LUÔN giải thích lý do cho trẻ (không im lặng)."""
        name = proc.name.lower()
        killed = self.platform.kill(proc.pid, proc.name)
        with self.lock:
            if killed and not self._throttled("app:" + name, 5):
                self._event("blocked_app", name)
                self._notice("blocked_app", f"Đã đóng ứng dụng {proc.name}",
                             block_reason(verdict, name, self.set_by), name)

    # ================= DNS =================
    def on_dns_decision(self, qname: str, decision: Decision) -> None:
        if "." not in qname or qname.endswith((".arpa", ".local", ".lan", ".home")):
            return
        subject = registrable(qname)  # NT2: chỉ ghi tên miền cấp hai, không ghi URL
        if decision.action == "block":
            if not self._throttled("blk:" + subject, 60):
                with self.lock:
                    self._event("blocked_domain", subject)
                    self._notice("blocked_domain", f"Trang {subject} đã bị chặn",
                                 reason_text(decision, self.set_by), subject)
        elif decision.action in ("allow", "rewrite") and decision.reason != "no_policy":
            if not self._throttled("dom:" + subject, 600):
                with self.lock:
                    self._event("domain_query", subject)

    def block_page_text(self, host: str) -> tuple[str, str]:
        from .dnsfilter import decide
        decision = decide(host, self.dns_policy())
        return registrable(host), reason_text(decision, self.set_by)

    # ================= lệnh từ phụ huynh =================
    def handle_command(self, cmd: dict) -> None:
        with self.lock:
            cid = int(cmd["id"])
            self._acks.add(cid)
            if self.store.command_done(cid):
                return
            ctype, payload, eff = cmd["type"], cmd.get("payload") or {}, self.clock.now()
            if ctype == "lock":
                self.manual_lock = True
                self.store.set("manual_lock", True)
            elif ctype == "unlock":
                self.manual_lock = False
                self.store.set("manual_lock", False)
                self._event("override_granted", "unlock")
                self._notice("info", "Ba mẹ đã mở khóa máy", "Em có thể dùng máy tiếp trong giới hạn của hôm nay.")
            elif ctype == "add_time":
                minutes = max(1, min(int(payload.get("minutes", 15)), 240))
                self.usage["bonus_sec"] += minutes * 60
                pol = self.policy
                if pol and not tk.schedule_allowed(pol["schedule"], eff, pol.get("tz_offset_min", 420)):
                    self.sched_override_until = max(self.sched_override_until, eff) + minutes * 60
                    self.store.set("sched_override_until", self.sched_override_until)
                self._event("override_granted", "add_time", minutes * 60)
                self._notice("info", f"Em được thêm {minutes} phút", f"{self.set_by} đã đồng ý cho em thêm giờ.")
            elif ctype == "wipe":
                self.store.wipe(self.day)
                self._fg_acc.clear()
                self.usage["groups"] = {}
                self._notice("info", "Dữ liệu đã được xóa", "Ba mẹ đã xóa toàn bộ dữ liệu sử dụng đã ghi nhận về em.")
            self.store.command_mark(cid, eff)
            self._persist_usage()
        self.tick()  # áp dụng ngay, không chờ giây kế tiếp

    # ================= đồng bộ với máy chủ =================
    def sync_once(self) -> None:
        if not self.paired:
            return
        with self.lock:
            body = {
                "policy_version": self.policy.get("version", 0) if self.policy else 0,
                "day": self.day or tk.local_day(self.clock.now(), 420),
                "used_today_sec": int(min(self.usage["used_sec"], 86400)),
                "group_used": {g: int(v) for g, v in self.usage["groups"].items()},
                "status": {"state": self.state, "lock_reason": self.lock_reason or "",
                           "tray_ok": self._tray_ok(), "dns_ok": self.dns_ok, "agent_version": __version__,
                           "offline_days": 0},
                "alerts": list(self.alerts),
            }
            sent_alerts = len(self.alerts)
        try:
            resp = self.client.request("POST", "/api/heartbeat", body)
        except Revoked:
            log.warning("Thiết bị đã bị thu hồi — ngừng áp dụng chính sách")
            self.server_ok = False
            return
        with self.lock:
            self.server_ok = True
            self.clock.sync_server(resp["server_time"])  # đối chiếu thời gian máy chủ mỗi nhịp tim
            self.store.set("last_contact", resp["server_time"])
            self._offline_alerted = False
            self.other_devices_sec = int(resp.get("used_other_devices_sec", 0))
            del self.alerts[:sent_alerts]
            self.store.set("alerts", self.alerts)
        for cmd in resp.get("commands", []):
            self.handle_command(cmd)
        if resp.get("policy_version", 0) != (self.policy or {}).get("version", 0):
            self.fetch_policy()
        self.flush_events()
        if self._acks:
            ids = sorted(self._acks)
            self.client.request("POST", "/api/commands/ack", {"ids": ids})
            self._acks.difference_update(ids)

    def fetch_policy(self) -> bool:
        data = self.client.request("GET", "/api/policy")
        return self.accept_policy(data["policy"], data["signature"])

    def flush_events(self) -> int:
        """Đồng bộ theo lô; mỗi sự kiện mang khóa chống trùng nên gửi lại không bị đếm hai lần."""
        total = 0
        while True:
            batch = self.store.pending_events(200)
            if not batch:
                return total
            self.client.request("POST", "/api/events", {"events": batch})
            self.store.remove_events([e["uid"] for e in batch])
            total += len(batch)

    def offline_days(self) -> float:
        last = self.store.get("last_contact", 0)
        return max(0.0, (self.clock.now() - last) / 86400) if last else 0.0

    def _sync_loop(self) -> None:
        self.stop_ev.wait(3)  # chờ vòng lặp đếm giờ và Tray UI kịp báo trạng thái đầu tiên
        while not self.stop_ev.is_set():
            try:
                self.sync_once()
            except PinError as exc:
                self.server_ok = False
                log.error("Từ chối kết nối: %s", exc)
            except Exception as exc:
                self.server_ok = False
                log.info("Ngoại tuyến (%s) — tiếp tục áp chính sách trong bộ đệm", exc)
                self._check_offline_expiry()
            self.kick.wait(HEARTBEAT_SEC)
            self.kick.clear()

    def _check_offline_expiry(self) -> None:
        """Chính sách hết hạn: sau N ngày mất kết nối vẫn GIỮ chính sách đã ký gần nhất (không mở toang,
        không khóa hẳn máy) và báo cho trẻ + phụ huynh biết."""
        grace = (self.policy or {}).get("offline_grace_days", 7)
        if self.paired and self.offline_days() > grace and not self._offline_alerted:
            self._offline_alerted = True
            with self.lock:
                self._alert("offline_expired", f"mất kết nối máy chủ hơn {grace} ngày")
                self._notice("info", "Máy lâu rồi chưa kết nối được với ba mẹ",
                             "Các luật cũ vẫn đang được áp dụng. Em nhờ ba mẹ kiểm tra mạng giúp nhé.")

    def _ws_loop(self) -> None:
        """Kênh lệnh khẩn: giữ kết nối WebSocket để nhận lệnh trong < 5 giây."""
        from websockets.sync.client import connect
        import hashlib
        backoff = 2
        while not self.stop_ev.is_set():
            if not self.paired or not self.client.server_url.startswith("https://"):
                self.stop_ev.wait(5)
                continue
            try:
                url = "wss://" + self.client.server_url[len("https://"):] + "/api/ws"
                with connect(url, ssl=self.client.ssl_context(), additional_headers=self.client.auth_header(),
                             open_timeout=10) as ws:
                    der = ws.socket.getpeercert(True)
                    if hashlib.sha256(der).hexdigest() != self.store.get("server_pin"):
                        raise PinError("WebSocket: chứng chỉ không khớp dấu vân tay đã ghim")
                    backoff, self.ws_connected = 2, True
                    while not self.stop_ev.is_set():
                        try:
                            raw = ws.recv(timeout=20)
                        except TimeoutError:
                            ws.send(json.dumps({"type": "ping"}))
                            continue
                        msg = json.loads(raw)
                        if msg.get("type") == "command":
                            self.handle_command(msg["command"])
                            ws.send(json.dumps({"type": "ack", "ids": [msg["command"]["id"]]}))
                        elif msg.get("type") == "policy":
                            self.kick.set()
                        elif msg.get("type") == "revoked":
                            self.store.set("revoked", True)
                            break
            except Exception as exc:
                log.debug("WebSocket ngắt: %s", exc)
            finally:
                self.ws_connected = False
            self.stop_ev.wait(backoff)
            backoff = min(backoff * 2, 30)

    # ================= giao tiếp với Tray UI =================
    def _tray_ok(self) -> bool:
        rep = self.tray_report
        return bool(rep and self.mono() - rep["at"] < 10 and rep.get("icon_ok"))

    def tray_tick(self, report: dict) -> dict:
        with self.lock:
            self.tray_report = {
                "at": self.mono(), "idle": float(report.get("idle", 0)), "locked": bool(report.get("locked")),
                "fg_pid": int(report.get("fg_pid") or 0), "pid": int(report.get("pid") or 0),
                "icon_ok": bool(report.get("icon_ok")),
            }
            return self.status(int(report.get("since", 0)))

    def status(self, since: int = 0) -> dict:
        with self.lock:
            m = self.mono()
            budgets = (self.policy or {}).get("group_budgets", {})
            return {
                "paired": self.paired and self.policy is not None,
                "state": self.state, "lock_reason": self.lock_reason,
                "lock_text": LOCK_TEXT.get(self.lock_reason or "", ""),
                "set_by": self.set_by,
                "remaining_sec": int(self.until_lock), "quota_sec": int(self.quota_sec),
                "used_sec": int(self.usage["used_sec"] + self.other_devices_sec),
                "grace_left": int(max(0, (self.grace_until or m) - m)) if self.state == "grace" else 0,
                "do_lock": self.do_lock, "dry_lock": self.dry_lock,
                "server_ok": self.server_ok, "offline_days": round(self.offline_days(), 1),
                "groups": [{"group": g, "used_min": int(self.usage["groups"].get(g, 0) // 60), "budget_min": b}
                           for g, b in budgets.items()],
                "notices": [{k: n[k] for k in ("id", "kind", "title", "text", "subject")}
                            for n in self.notices if n["id"] > since and m - n["at"] < 60],
                "policy_version": (self.policy or {}).get("version", 0),
            }

    def child_request(self, rtype: str, subject: str, message: str, minutes: int = 15) -> dict:
        """Tiếng nói của trẻ (NT3): 'Xin thêm giờ' / 'Em nghĩ bị chặn nhầm'."""
        resp = self.client.request("POST", "/api/requests", {
            "type": rtype, "subject": subject[:100], "message": message[:300], "minutes": minutes})
        with self.lock:
            self._event("unlock_request", "more_time" if rtype == "more_time" else (registrable(subject) or "unblock"))
        self.kick.set()
        return resp

    def today_report(self) -> dict:
        """Cùng bộ báo cáo mà phụ huynh xem (NT5); mất mạng thì trả số liệu cục bộ."""
        local = {"used_min": int((self.usage["used_sec"] + self.other_devices_sec) // 60),
                 "quota_min": int(self.quota_sec // 60), "online": True}
        try:
            return {**self.client.request("GET", "/api/child/report"), **local}
        except Exception:
            return {**local, "online": False}

    # ================= vòng đời =================
    def _loop(self, fn, interval: float, name: str) -> None:
        def run():
            while not self.stop_ev.wait(interval):
                try:
                    fn()
                except Exception:
                    log.exception("Lỗi trong %s", name)
        t = threading.Thread(target=run, name=name, daemon=True)
        t.start()
        self._threads.append(t)

    def start(self) -> None:
        from . import localapi
        log.info("OGK-Agent %s khởi động (service=%s, dns_port=%s)", __version__, self.service_mode, self.dns_port)
        if self.enable_dns:
            self._start_dns()
        self._servers.append(localapi.start_local_api(self, LOCAL_API_PORT))
        if self.enable_dns:
            page = localapi.start_block_page(self)
            if page:
                self._servers.append(page)
        self._loop(self.tick, 1.0, "ogk-tick")
        self._loop(self.scan_apps, 2.0, "ogk-apps")
        for target, name in ((self._sync_loop, "ogk-sync"), (self._ws_loop, "ogk-ws")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)
        if self.service_mode:
            self._loop(self._guard_dns, 30.0, "ogk-dnsguard")
            self._tray_fails = 0
            self._loop(self._tray_watchdog, 5.0, "ogk-traywatch")

    def _start_dns(self) -> None:
        from . import winutil
        from .dnsproxy import DnsProxy
        adapters = winutil.get_adapter_dns()
        upstreams = self._upstreams(adapters)
        self.dns = DnsProxy(self.dns_policy, upstreams, self.on_dns_decision, port=self.dns_port)
        try:
            self.dns.start()
            self.dns_ok = True
        except OSError as exc:
            log.error("Không mở được DNS proxy cổng %s: %s", self.dns_port, exc)
            self.dns = None
            return
        if self.service_mode:
            self._dns_set: set[str] = set()
            self._fw_upstreams: list[str] = []
            self._guard_dns()

    def _upstreams(self, adapters: dict) -> list[str]:
        """Upstream = DNS do mạng (DHCP) cấp, rồi DNS tĩnh cũ, cuối cùng mới tới máy chủ công cộng dự phòng."""
        from . import winutil
        found = winutil.upstream_candidates(adapters)
        for s in winutil.dhcp_dns_servers() + self.store.get("dns_static", []):
            if s not in found:
                found.append(s)
        return found + [s for s in ("1.1.1.1", "8.8.8.8") if s not in found]

    def _guard_dns(self) -> None:
        """Trỏ DNS của mọi card mạng về 127.0.0.1 và giữ nguyên như vậy. Nếu một card đã được đặt mà bị đổi
        lại (đổi DNS thủ công) thì đặt lại và ghi cảnh báo. Đồng thời cập nhật upstream khi đổi mạng."""
        from . import winutil
        if not self.dns_ok:
            return
        adapters = winutil.get_adapter_dns()
        original = self.store.get("dns_original", {})
        changed = []
        for idx, servers in adapters.items():
            foreign = [s for s in servers if not winutil.is_loopback(s)]
            if not foreign and servers:
                self._dns_set.add(idx)
                continue
            if idx in self._dns_set:
                self._alert("dns_changed", f"DNS bị đổi sang {','.join(foreign)[:60]}, đã đặt lại")
            else:
                original[idx] = servers  # ghi nhớ để trả lại khi agent dừng hoặc gỡ cài đặt
            changed.append(idx)
            self._dns_set.add(idx)
        if changed:
            self.store.set("dns_original", original)
            static = [s for s in winutil.upstream_candidates(adapters) if s not in winutil.dhcp_dns_servers()]
            if static:
                self.store.set("dns_static", static)
            winutil.set_local_dns(changed)
        upstreams = self._upstreams(adapters)
        if upstreams != self._fw_upstreams:
            self.dns.upstreams = upstreams
            winutil.firewall_apply(upstreams)  # chặn cổng 53/853 đi thẳng ra ngoài, chỉ agent được hỏi upstream
            self._fw_upstreams = upstreams

    def _tray_watchdog(self) -> None:
        """Không có chế độ ẩn: nếu không hiển thị được biểu tượng khay thì mở lại; vẫn không được thì TỰ DỪNG."""
        if not self.platform.user_logged_in() or self._tray_ok():
            self._tray_fails = 0
            return
        self._tray_fails += 1
        if self._tray_fails in (1, 4, 8, 12):
            self.platform.launch_tray()
        elif self._tray_fails >= 18:  # ~90 giây
            self._alert("tray_missing", "không hiển thị được biểu tượng khay hệ thống, agent tự dừng")
            try:
                self.sync_once()
            except Exception:
                pass
            log.error("Không hiển thị được biểu tượng khay — agent tự dừng (không có chế độ ẩn)")
            if self.on_fatal:
                threading.Thread(target=self.on_fatal, daemon=True).start()

    def stop(self) -> None:
        if self.stop_ev.is_set():
            return
        self.stop_ev.set()
        self.kick.set()
        with self.lock:
            self._flush_foreground(self.clock.now())
            self._persist_usage()
            self.store.set("last_effective", self.clock.now())
        for srv in self._servers:
            try:
                srv.shutdown()
            except Exception:
                pass
        if self.dns:
            self.dns.stop()
        if self.service_mode and self.dns_ok:
            from . import winutil
            winutil.restore_dns(self.store.get("dns_original", {}))  # không để máy mất mạng khi agent dừng
            winutil.firewall_remove()
        self.client.close()
        log.info("OGK-Agent đã dừng")
