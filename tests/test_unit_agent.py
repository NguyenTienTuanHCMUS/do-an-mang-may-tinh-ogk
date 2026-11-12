"""Unit test: đồng hồ, lịch tuần, hạn mức, kiểm soát ứng dụng, kho cục bộ, chữ ký chính sách."""
import shutil

from conftest import ALL_DAY, FakePlatform, FakeTime, enroll_agent, run_seconds

from ogk_agent import timekeeper as tk
from ogk_agent.appcontrol import AppMatcher, HashCache, ProcInfo, file_sha256
from ogk_agent.core import verify_policy
from ogk_agent.store import Store

TZ = 420
MONDAY_8AM = 1_799_629_200  # 2027-01-11 08:00 (Thứ 2) giờ Việt Nam


def test_schedule_matrix_and_time_until_block():
    sched = ["0" * 14 + "1" * 28 + "0" * 6] * 7          # được dùng 07:00–21:00
    assert tk.weekday(MONDAY_8AM, TZ) == 0
    assert tk.schedule_allowed(sched, MONDAY_8AM, TZ)
    assert not tk.schedule_allowed(sched, MONDAY_8AM - 2 * 3600, TZ)       # 06:00
    assert tk.secs_until_schedule_block(sched, MONDAY_8AM, TZ) == 13 * 3600
    assert tk.secs_until_schedule_block(sched, MONDAY_8AM + 13 * 3600, TZ) == 0
    assert tk.secs_until_schedule_block(ALL_DAY, MONDAY_8AM, TZ) == float("inf")


def test_quota_differs_between_weekday_and_weekend():
    pol = {"tz_offset_min": TZ, "quota": {"weekday_min": 90, "weekend_min": 120}}
    assert tk.quota_seconds(pol, MONDAY_8AM) == 90 * 60
    assert tk.quota_seconds(pol, MONDAY_8AM + 5 * 86400) == 120 * 60       # Thứ 7


def test_effective_clock_ignores_system_clock_changes():
    t = FakeTime()
    clock = tk.EffectiveClock(t.wall, t.mono)
    t.advance(100)
    before = clock.now()
    t.wall_now -= 3 * 3600                                # trẻ lùi đồng hồ 3 giờ
    assert clock.now() == before                          # thời gian hiệu dụng không đổi
    assert "lệch" in clock.check_wall()
    assert clock.check_wall() is None                     # chỉ báo một lần cho mỗi lần chỉnh


def test_effective_clock_never_goes_back_after_restart():
    t = FakeTime()
    last = t.wall_now
    t.wall_now -= 3 * 3600                                # lùi giờ rồi khởi động lại agent
    clock = tk.EffectiveClock(t.wall, t.mono, last_effective=last)
    assert clock.now() >= last
    assert clock.check_wall() is not None


def test_renamed_executable_is_detected_by_sha256(tmp_path):
    """Tiêu chí F2: đổi tên notepad.exe thành game.exe vẫn bị nhận diện."""
    original = tmp_path / "notepad.exe"
    original.write_bytes(b"MZ" + b"noi dung tep thuc thi gia lap" * 50)
    renamed = tmp_path / "game.exe"
    shutil.copy(original, renamed)
    other = tmp_path / "paint.exe"
    other.write_bytes(b"MZ khac hoan toan")
    hashes = HashCache()
    policy = {"apps": {"mode": "blocklist", "rules": [
        {"name": "notepad.exe", "sha256": "", "action": "block", "group": "other", "reason": ""}]}}
    matcher = AppMatcher(policy, {file_sha256(str(original)): "notepad.exe"})
    assert matcher.check("notepad.exe", str(original), hashes.get).why == "name"
    verdict = matcher.check("game.exe", str(renamed), hashes.get)
    assert verdict.blocked and verdict.why == "hash"
    assert not matcher.check("paint.exe", str(other), hashes.get).blocked


def test_explicit_hash_rule_and_original_filename():
    policy = {"apps": {"mode": "blocklist", "rules": [
        {"name": "", "sha256": "ab" * 32, "action": "block", "group": "games", "reason": "13+"},
        {"name": "roblox.exe", "sha256": "", "action": "block", "group": "games", "reason": ""}]}}
    matcher = AppMatcher(policy)
    assert matcher.check("hoctap.exe", "c:\\x\\hoctap.exe", lambda p: "ab" * 32).why == "hash"
    by_original = matcher.check("baitap.exe", "c:\\x\\baitap.exe", lambda p: "cd" * 32, lambda p: "Roblox.exe")
    assert by_original.blocked and by_original.why == "original_name"


def test_allowlist_mode_spares_system_and_listed_apps():
    policy = {"apps": {"mode": "allowlist", "rules": [
        {"name": "scratch.exe", "sha256": "", "action": "allow", "group": "education", "reason": ""}]}}
    matcher = AppMatcher(policy, system_dirs=("C:\\Windows",))
    assert not matcher.check("scratch.exe", "d:\\apps\\scratch.exe", lambda p: "").blocked
    assert not matcher.check("notepad.exe", "C:\\Windows\\System32\\notepad.exe", lambda p: "").blocked
    assert matcher.check("la.exe", "d:\\tai-ve\\la.exe", lambda p: "").why == "allowlist"


def test_store_event_queue_and_wipe_keeps_today_counter(tmp_path):
    store = Store(tmp_path / "s.sqlite3")
    uid = store.add_event(1000, "app_stop", "chrome.exe", 60, 1)
    store.add_event(1001, "domain_query", "olm.vn")
    assert [e["uid"] for e in store.pending_events()][0] == uid
    store.usage_put("2027-01-10", {"used_sec": 500.0, "bonus_sec": 0, "groups": {}})
    store.usage_put("2027-01-11", {"used_sec": 900.0, "bonus_sec": 0, "groups": {"games": 100}})
    store.wipe("2027-01-11")
    assert store.count_events() == 0
    assert store.usage_get("2027-01-10")["used_sec"] == 0
    assert store.usage_get("2027-01-11") == {"used_sec": 900.0, "bonus_sec": 0, "groups": {}}
    store.set_secret("refresh_token", "bi-mat")
    assert store.get_secret("refresh_token") == "bi-mat" and store.get("refresh_token") != "bi-mat"


def test_tampered_policy_signature_is_rejected(tmp_path, parent):
    child = parent.add_child()
    agent = enroll_agent(tmp_path, parent, child)
    data = agent.client.request("GET", "/api/policy")
    key = agent.store.get("policy_public_key")
    assert verify_policy(data["policy"], data["signature"], key)
    forged = {**data["policy"], "quota": {"weekday_min": 1440, "weekend_min": 1440}}
    assert not verify_policy(forged, data["signature"], key)
    assert not agent.accept_policy(forged, data["signature"])
    assert agent.policy is None and agent.alerts[-1]["kind"] == "policy_rejected"


def _ready_agent(tmp_path, parent, weekday=3, schedule=None, platform=None, **budgets):
    child = parent.add_child()
    parent.set_time(child, weekday=weekday, weekend=weekday, schedule=schedule, **budgets)
    agent = enroll_agent(tmp_path, parent, child, platform=platform)
    agent.sync_once()
    assert agent.policy is not None
    return agent, child


def test_quota_three_minutes_warns_then_locks_on_time(tmp_path, parent):
    """Tiêu chí F1: đặt quota 3 phút, hệ thống cảnh báo, ân hạn 60 giây rồi khóa đúng hạn."""
    agent, _ = _ready_agent(tmp_path, parent, weekday=3)
    run_seconds(agent, 125)
    assert agent.state == "ok" and 50 <= agent.until_lock <= 60
    assert any(n["kind"] == "warning" for n in agent.notices)             # cảnh báo trước 1 phút
    run_seconds(agent, 60)
    assert agent.state == "grace"                                        # hết giờ: 60 giây để lưu bài
    run_seconds(agent, 50)
    assert agent.state == "grace"
    run_seconds(agent, 8)
    assert agent.state == "locked" and agent.lock_reason == "quota"
    run_seconds(agent, 4)
    assert agent.status()["do_lock"] is True
    types = [e["type"] for e in agent.store.pending_events()]
    assert "quota_warning" in types and "locked" in types


def test_idle_and_locked_time_is_not_counted(tmp_path, parent):
    agent, _ = _ready_agent(tmp_path, parent, weekday=60)
    run_seconds(agent, 100)
    run_seconds(agent, 200, idle=400)        # không thao tác quá 5 phút
    run_seconds(agent, 200, locked=True)     # máy đang ở màn hình khóa
    assert 99 <= agent.usage["used_sec"] <= 101


def test_setting_clock_back_three_hours_does_not_add_quota(tmp_path, parent):
    """Tiêu chí F1: lùi đồng hồ 3 giờ, quota không tăng và sự việc được ghi nhận."""
    agent, _ = _ready_agent(tmp_path, parent, weekday=60)
    run_seconds(agent, 300)
    used, day, remaining = agent.usage["used_sec"], agent.day, agent.until_lock
    assert agent.alerts == []
    agent.fake_time.wall_now -= 3 * 3600
    run_seconds(agent, 20)
    assert agent.day == day and agent.usage["used_sec"] >= used
    assert agent.until_lock < remaining
    assert any(a["kind"] == "clock_tamper" for a in agent.alerts)


def test_outside_schedule_locks_within_five_seconds(tmp_path, parent):
    """Tiêu chí F1: ngoài khung giờ cho phép, máy bị khóa trong 5 giây."""
    agent, _ = _ready_agent(tmp_path, parent, weekday=600, schedule=["0" * 48] * 7)
    run_seconds(agent, 1)
    assert agent.state == "locked" and agent.lock_reason == "schedule"
    run_seconds(agent, 4)
    assert agent.status()["do_lock"] is True
    assert "khung giờ" in agent.status()["lock_text"]


def test_blocked_app_is_killed_with_explanation(tmp_path, parent):
    platform = FakePlatform()
    agent, child = _ready_agent(tmp_path, parent, weekday=600, platform=platform)
    parent.post(f"/children/{child}/policy/apps", op="add", name="Notepad.exe", action="block", group="other",
                reason="Demo")
    agent.sync_once()
    platform.hashes = {"c:\\win\\notepad.exe": "11" * 32, "d:\\game.exe": "11" * 32, "d:\\ok.exe": "22" * 32}
    platform.procs = [ProcInfo(10, "notepad.exe", "c:\\win\\notepad.exe", "be", 1.0),
                      ProcInfo(11, "ok.exe", "d:\\ok.exe", "be", 1.0)]
    agent.scan_apps()
    platform.procs.append(ProcInfo(12, "game.exe", "d:\\game.exe", "be", 2.0))   # bản đổi tên
    agent.fake_time.advance(10)
    agent.scan_apps()
    assert platform.killed == ["notepad.exe", "game.exe"]
    notice = [n for n in agent.notices if n["kind"] == "blocked_app"][-1]
    assert "đổi tên" in notice["text"] and "Luật do" in notice["text"]
    assert [e["subject"] for e in agent.store.pending_events() if e["type"] == "blocked_app"] == [
        "notepad.exe", "game.exe"]


def test_group_budget_counts_independently(tmp_path, parent):
    """NÊN CÓ: ngân sách theo nhóm — trò chơi 1 phút, hạn mức chung vẫn còn."""
    platform = FakePlatform()
    agent, child = _ready_agent(tmp_path, parent, weekday=600, platform=platform, games=1)
    parent.post(f"/children/{child}/policy/apps", op="add", name="tro-choi.exe", action="allow", group="games")
    agent.sync_once()
    platform.procs = [ProcInfo(20, "tro-choi.exe", "d:\\tro-choi.exe", "be", 1.0),
                      ProcInfo(21, "winword.exe", "d:\\winword.exe", "be", 1.0)]
    run_seconds(agent, 40, fg_pid=21)
    run_seconds(agent, 50, fg_pid=20)
    agent.scan_apps()
    assert platform.killed == []
    run_seconds(agent, 15, fg_pid=20)
    agent.scan_apps()
    assert platform.killed == ["tro-choi.exe"]
    assert agent.state == "ok" and 60 <= agent.usage["groups"]["games"] <= 66
    assert 104 <= agent.usage["used_sec"] <= 106
