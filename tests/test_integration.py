"""Kịch bản tích hợp: agent ↔ máy chủ ↔ dashboard phụ huynh."""
import json
import socket
import threading
import time

import pytest
from conftest import ALL_DAY, PASSWORD, FakePlatform, ParentSession, enroll_agent, field, new_client, run_seconds
from sqlalchemy import select

from ogk_server.db import SessionLocal
from ogk_server.models import AuditLog, ChildRequest, Device, Event


def events_of(child_id: int) -> list[Event]:
    with SessionLocal() as db:
        return list(db.scalars(select(Event).where(Event.child_id == child_id)))


def test_enrollment_heartbeat_and_signed_policy(tmp_path, parent):
    """KB1 — Ghép đôi bằng mã 8 ký tự, nhịp tim, tải chính sách có chữ ký."""
    child = parent.add_child()
    agent = enroll_agent(tmp_path, parent, child)
    agent.sync_once()
    assert agent.policy["version"] == 1 and agent.policy["child_id"] == child
    assert agent.server_ok and agent.clock.synced
    # mã ghép chỉ dùng được một lần
    code = parent.enroll_code(child)
    assert len(code) == 8
    r = new_client().post("/api/enroll", json={"code": code, "fingerprint": "y" * 32, "device_name": "PC khác"})
    assert r.status_code == 200
    r = new_client().post("/api/enroll", json={"code": code, "fingerprint": "z" * 32, "device_name": "PC lạ"})
    assert r.status_code == 400
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditLog.action).where(AuditLog.child_id == child)))
    assert {"enroll_code_created", "device_enrolled"} <= actions      # điểm ghi nhận sự đồng ý của cha mẹ


def test_policy_change_reaches_agent_and_is_audited(tmp_path, parent):
    """KB2 — Đổi chính sách trên dashboard: agent nhận ở nhịp tim kế tiếp; nhật ký có giá trị cũ/mới và IP."""
    child = parent.add_child()
    agent = enroll_agent(tmp_path, parent, child)
    agent.sync_once()
    parent.set_time(child, weekday=45, weekend=60)
    parent.post(f"/children/{child}/policy/web", block="ogk-block-09.example.com", safesearch="1", block_doh="1",
                blocked_categories="social")
    agent.sync_once()
    assert agent.policy["version"] == 3
    assert agent.policy["quota"]["weekday_min"] == 45
    assert agent.policy["domains"]["block"] == ["ogk-block-09.example.com"]
    with SessionLocal() as db:
        log = db.scalar(select(AuditLog).where(AuditLog.child_id == child, AuditLog.action == "policy_time"))
    assert json.loads(log.old_value)["quota"]["weekday_min"] == 90
    assert json.loads(log.new_value)["quota"]["weekday_min"] == 45
    assert log.ip and log.actor.startswith("Mẹ")
    # trẻ xem được chính nhật ký này (NT5)
    audit = agent.client.request("GET", "/api/child/audit")["audit"]
    assert any(a["action"] == "policy_time" for a in audit) and "ip" not in audit[0]


def test_offline_buffer_syncs_in_batches_without_duplicates(tmp_path, parent):
    """KB3 — Mất mạng: sự kiện được đệm; đồng bộ lại theo lô, gửi trùng không bị đếm hai lần."""
    child = parent.add_child()
    agent = enroll_agent(tmp_path, parent, child)
    agent.sync_once()
    for i in range(450):
        agent.store.add_event(agent.clock.now(), "domain_query", f"trang{i % 7}.example.com")
    batch = agent.store.pending_events(200)
    first = agent.client.request("POST", "/api/events", {"events": batch})
    assert first == {"accepted": 200, "duplicates": 0, "rejected": 0}
    # mạng rớt trước khi agent kịp xóa hàng đợi -> gửi lại đúng lô đó
    again = agent.client.request("POST", "/api/events", {"events": batch})
    assert again["accepted"] == 0 and again["duplicates"] == 200
    assert agent.flush_events() == 450 and agent.store.count_events() == 0
    assert len(events_of(child)) == 450
    # NT2: máy chủ từ chối subject là URL đầy đủ
    bad = {"uid": "url-event-0001", "ts": int(time.time()), "type": "domain_query",
           "subject": "https://example.com/bai-viet?id=1"}
    assert agent.client.request("POST", "/api/events", {"events": [bad]})["rejected"] == 1


def test_child_request_approved_adds_time(tmp_path, parent):
    """KB4 — 'Xin thêm giờ': yêu cầu tới phụ huynh, được đồng ý, agent cộng giờ và có phản hồi cho trẻ."""
    child = parent.add_child()
    parent.set_time(child, weekday=1, weekend=1)
    agent = enroll_agent(tmp_path, parent, child)
    agent.sync_once()
    run_seconds(agent, 130)
    assert agent.state == "locked"
    agent.child_request("more_time", "", "Con cần làm xong bài Toán", 30)
    with SessionLocal() as db:
        req = db.scalar(select(ChildRequest).where(ChildRequest.child_id == child))
    assert "Toán" not in req.message_enc                     # lời nhắn được mã hóa khi lưu
    page = parent.http.get(f"/children/{child}?tab=requests").text
    assert "Con cần làm xong bài Toán" in page
    parent.post(f"/requests/{req.id}/resolve", decision="approve", minutes="20", note="Con làm xong rồi nghỉ nhé")
    agent.sync_once()
    run_seconds(agent, 1)
    assert agent.state == "ok" and agent.usage["bonus_sec"] == 20 * 60
    mine = agent.client.request("GET", "/api/requests")["requests"][0]
    assert mine["status"] == "approved" and "nghỉ nhé" in mine["note"]
    agent.flush_events()
    assert {"unlock_request", "override_granted", "locked"} <= {e.type for e in events_of(child)}


def test_wipe_deletes_server_data_and_agent_cache(tmp_path, parent):
    """KB5 — 'Xóa toàn bộ dữ liệu của con tôi': xóa trên server và trong bộ đệm của agent."""
    child = parent.add_child()
    agent = enroll_agent(tmp_path, parent, child)
    agent.sync_once()
    run_seconds(agent, 30)
    for i in range(20):
        agent.store.add_event(agent.clock.now(), "domain_query", f"t{i}.example.com")
    agent.sync_once()
    assert len(events_of(child)) >= 20
    for i in range(5):
        agent.store.add_event(agent.clock.now(), "domain_query", f"cho-gui-{i}.example.com")
    assert parent.post(f"/children/{child}/wipe", confirm="sai").headers["location"].count("err=")
    parent.post(f"/children/{child}/wipe", confirm="XOA")
    assert events_of(child) == []
    assert agent.store.count_events() == 5
    agent.handle_command(agent.client.request("POST", "/api/heartbeat", {
        "day": agent.day, "used_today_sec": 0})["commands"][0])
    assert agent.store.count_events() == 0
    report = agent.client.request("GET", "/api/child/report")
    assert report["top_domains"] == [] and report["week_minutes"] == 0


def test_idor_csrf_and_role_checks(parent):
    """KB6 — Phân quyền: phụ huynh B không đọc/ghi được dữ liệu của phụ huynh A; thiếu CSRF bị từ chối."""
    child = parent.add_child()
    code = parent.enroll_code(child)
    device = new_client().post("/api/enroll", json={"code": code, "fingerprint": "q" * 32}).json()
    other = ParentSession()
    assert other.http.get(f"/children/{child}").status_code == 404
    assert other.http.get(f"/children/{child}/report.csv").status_code == 404
    assert other.post(f"/children/{child}/policy/time", weekday_min="1440").status_code == 404
    assert other.post(f"/devices/{device['device_id']}/command", cmd="unlock").status_code == 404
    assert other.post(f"/children/{child}/wipe", confirm="XOA").status_code == 404
    assert other.http.get("/admin").status_code == 403
    # thiếu hoặc sai CSRF token
    assert parent.http.post(f"/children/{child}/policy/time", data={"weekday_min": "5"}).status_code == 403
    assert parent.http.post(f"/children/{child}/wipe", data={"csrf_token": "sai", "confirm": "XOA"}).status_code == 403
    # token thiết bị của trẻ này không xem được gì ngoài dữ liệu của chính trẻ
    headers = {"Authorization": "Bearer " + device["access_token"]}
    assert new_client().get("/api/child/report", headers=headers).status_code == 200
    assert new_client().get("/api/child/report").status_code == 401
    # gỡ thiết bị -> token bị thu hồi ngay
    parent.post(f"/devices/{device['device_id']}/revoke")
    assert new_client().get("/api/policy", headers=headers).status_code == 401
    r = new_client().post("/api/token/refresh", json={"device_id": device["device_id"],
                                                      "refresh_token": device["refresh_token"]})
    assert r.status_code == 401


def test_login_lockout_session_cookie_and_logout():
    """KB7 — Xác thực: mật khẩu >= 10 ký tự, khóa 15 phút sau 5 lần sai, cookie an toàn, đăng xuất hủy phiên."""
    p = ParentSession()
    c = new_client()
    pre = field(c.get("/register").text, "pre")
    short = c.post("/register", data={"pre": pre, "email": "ngan@test.vn", "display_name": "A",
                                      "password": "ngan123", "password2": "ngan123"})
    assert short.status_code == 400 and "tối thiểu 10" in short.text
    pre = field(c.get("/login").text, "pre")
    for _ in range(5):
        assert c.post("/login", data={"pre": pre, "email": p.email, "password": "sai-mat-khau"}).status_code == 401
    locked = c.post("/login", data={"pre": pre, "email": p.email, "password": PASSWORD})
    assert locked.status_code == 429 and "tạm khóa" in locked.text          # đúng mật khẩu vẫn bị khóa tạm
    # cookie phiên: HttpOnly, Secure, SameSite=Lax
    q = ParentSession()
    c2 = new_client()
    pre = field(c2.get("/login").text, "pre")
    ok = c2.post("/login", data={"pre": pre, "email": q.email, "password": PASSWORD}, follow_redirects=False)
    cookie = [h for h in ok.headers.get_list("set-cookie") if h.startswith("ogk_session=")][0].lower()
    assert "httponly" in cookie and "secure" in cookie and "samesite=lax" in cookie
    token = c2.cookies.get("ogk_session")
    csrf = field(c2.get("/").text, "csrf_token")
    c2.post("/logout", data={"csrf_token": csrf}, follow_redirects=False)
    stolen = new_client()
    stolen.cookies.set("ogk_session", token)
    assert stolen.get("/", follow_redirects=False).status_code == 303      # phiên đã bị hủy phía máy chủ


def test_uninstall_requires_parent_password(tmp_path, parent):
    """KB8 — Gỡ cài đặt hợp pháp: cần mật khẩu phụ huynh, có ghi sự kiện gỡ."""
    child = parent.add_child()
    agent = enroll_agent(tmp_path, parent, child)
    with pytest.raises(RuntimeError, match="403"):
        agent.client.request("POST", "/api/device/uninstall", {"password": "doan-mo-thoi"})
    assert agent.client.request("POST", "/api/device/uninstall", {"password": PASSWORD}) == {"ok": True}
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.child_id == child,
                                                AuditLog.action == "device_uninstalled")) is not None
        assert db.get(Device, agent.store.get("device_id")).revoked


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_urgent_command_over_websocket_with_tls_pinning(tmp_path, parent):
    """KB9 — Máy chủ thật (Uvicorn + TLS): ghim chứng chỉ, lệnh 'khóa ngay' qua WebSocket tới agent < 5 giây."""
    import uvicorn

    from ogk_agent.client import PinError, ServerClient
    from ogk_agent.core import Agent
    from ogk_agent.store import Store
    from ogk_server import config, tls

    tls.ensure_cert()
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config("ogk_server.main:app", host="127.0.0.1", port=port, log_level="warning",
                                           ssl_certfile=str(config.CERT_FILE), ssl_keyfile=str(config.KEY_FILE),
                                           lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 15
    while not server.started and time.time() < deadline:
        time.sleep(0.05)
    assert server.started
    url = f"https://127.0.0.1:{port}"
    try:
        child = parent.add_child()
        parent.set_time(child, weekday=600, weekend=600, schedule=ALL_DAY)
        # sai dấu vân tay -> agent từ chối ghép đôi
        wrong = ServerClient(Store(tmp_path / "wrong" / "a.sqlite3"), tmp_path / "wrong")
        with pytest.raises(PinError):
            wrong.enroll(url, parent.enroll_code(child), "00" * 32, "f" * 32, "PC")
        agent = Agent(tmp_path / "agent", platform=FakePlatform(), enable_dns=False)
        agent.client.enroll(url, parent.enroll_code(child), tls.cert_fingerprint(), "f" * 32, "PC thật")
        agent.sync_once()
        assert agent.policy is not None
        ws_thread = threading.Thread(target=agent._ws_loop, daemon=True)
        ws_thread.start()
        deadline = time.time() + 10
        while not agent.ws_connected and time.time() < deadline:
            time.sleep(0.05)
        assert agent.ws_connected
        agent.tray_tick({"idle": 0, "locked": False, "icon_ok": True})
        agent.tick()
        assert agent.state == "ok"
        started = time.time()
        r = parent.post(f"/devices/{agent.store.get('device_id')}/command", cmd="lock")
        assert "WebSocket" in __import__("urllib.parse").parse.unquote(r.headers["location"])
        while agent.state != "locked" and time.time() - started < 5:
            time.sleep(0.02)
        latency = time.time() - started
        assert agent.state == "locked" and agent.lock_reason == "parent" and latency < 5
        print(f"\nĐộ trễ lệnh khẩn qua WebSocket: {latency * 1000:.0f} ms")
        # cộng thêm 15 phút và mở khóa cũng đi qua kênh này
        parent.post(f"/devices/{agent.store.get('device_id')}/command", cmd="unlock")
        deadline = time.time() + 5
        while agent.state != "ok" and time.time() < deadline:
            time.sleep(0.02)
        assert agent.state == "ok"
        # chứng chỉ máy chủ bị thay (tấn công xen giữa) -> từ chối kết nối
        agent.store.set("server_pin", "ab" * 32)
        agent.client.close()
        with pytest.raises(PinError):
            agent.client.request("GET", "/api/policy")
        agent.stop_ev.set()
    finally:
        server.should_exit = True
        thread.join(timeout=10)
