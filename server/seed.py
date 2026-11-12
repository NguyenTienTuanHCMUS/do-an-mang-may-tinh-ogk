"""Tạo dữ liệu mẫu: tài khoản demo, một trẻ, 7 ngày số liệu giả lập.   python server/seed.py"""
import json
import random
import sys
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sqlalchemy import select  # noqa: E402

from ogk_server.db import SessionLocal  # noqa: E402
from ogk_server.migrate import run_migrations  # noqa: E402
from ogk_server.models import Child, DailyUsage, Device, Event, Parent  # noqa: E402
from ogk_server.policy import default_body, publish_policy  # noqa: E402
from ogk_server.report import day_start_ts, local_date  # noqa: E402
from ogk_server.security import encrypt_field, hash_password  # noqa: E402

# Tài khoản CHỈ dùng để demo trong phòng lab — đổi mật khẩu nếu triển khai thật.
DEMO_PARENT = ("demo@ogk.local", "Mẹ Demo", "DemoParent#2026")
DEMO_ADMIN = ("admin@ogk.local", "Quản trị viên", "AdminOGK#2026")


def main() -> None:
    run_migrations()
    rnd = random.Random(2026)
    now = int(time.time())
    with SessionLocal() as db:
        if db.scalar(select(Parent).where(Parent.email == DEMO_PARENT[0])):
            print("Dữ liệu mẫu đã có sẵn.")
            return
        parent = Parent(email=DEMO_PARENT[0], display_name=DEMO_PARENT[1],
                        password_hash=hash_password(DEMO_PARENT[2]), role="parent", created_at=now)
        admin = Parent(email=DEMO_ADMIN[0], display_name=DEMO_ADMIN[1],
                       password_hash=hash_password(DEMO_ADMIN[2]), role="admin", created_at=now)
        db.add_all([parent, admin])
        db.flush()
        child = Child(parent_id=parent.id, name_enc=encrypt_field("Bé Na"), birth_year=local_date().year - 9,
                      created_at=now)
        db.add(child)
        db.flush()
        body = default_body()
        # Không seed sẵn luật chặn ứng dụng thật (tránh đóng nhầm Notepad trên máy đang phát triển);
        # kịch bản demo "đổi tên notepad.exe" được hướng dẫn trong README.
        body["domains"]["block"] = ["ogk-block-01.example.com"]
        pol = publish_policy(db, child, body, parent, "127.0.0.1", "child_created")
        dev = Device(id=uuid.uuid4().hex, child_id=child.id, name="Máy mẫu (giả lập)",
                     fingerprint_hash="0" * 64, created_at=now, last_seen=now - 3600, revoked=False,
                     status_json=json.dumps({"state": "ok"}))
        db.add(dev)
        apps = ["chrome.exe", "winword.exe", "scratch.exe", "mspaint.exe", "powerpnt.exe", "code.exe"]
        domains = ["olm.vn", "hoc24.vn", "vioedu.vn", "wikipedia.org", "youtube.com", "google.com",
                   "khanacademy.org", "violympic.vn", "scratch.mit.edu", "vnexpress.net"]
        blocked = ["facebook.com", "tiktok.com", "roblox.com", "ogk-block-01.example.com"]
        today = local_date()
        for back in range(7):
            day = today.fromordinal(today.toordinal() - back)
            start = day_start_ts(day)
            used = rnd.randint(35, 95) * 60
            db.add(DailyUsage(child_id=child.id, device_id=dev.id, day=day.isoformat(), used_sec=used,
                              groups_json="{}"))
            t = start + 17 * 3600
            for app in rnd.sample(apps, 4):
                dur = rnd.randint(300, 1500)
                db.add(Event(uid=uuid.uuid4().hex, ts=t, device_id=dev.id, child_id=child.id,
                             type="app_start", subject=app, policy_id=pol.id))
                db.add(Event(uid=uuid.uuid4().hex, ts=t + dur, device_id=dev.id, child_id=child.id,
                             type="app_stop", subject=app, duration_sec=dur, policy_id=pol.id))
                t += dur
            for _ in range(rnd.randint(15, 30)):
                db.add(Event(uid=uuid.uuid4().hex, ts=start + rnd.randint(17 * 3600, 20 * 3600),
                             device_id=dev.id, child_id=child.id, type="domain_query",
                             subject=rnd.choice(domains), policy_id=pol.id))
            for _ in range(rnd.randint(0, 3)):
                db.add(Event(uid=uuid.uuid4().hex, ts=start + rnd.randint(17 * 3600, 20 * 3600),
                             device_id=dev.id, child_id=child.id, type="blocked_domain",
                             subject=rnd.choice(blocked), policy_id=pol.id))
        db.commit()
    print("Đã tạo dữ liệu mẫu.")
    print(f"  Phụ huynh demo : {DEMO_PARENT[0]} / {DEMO_PARENT[2]}")
    print(f"  Quản trị viên  : {DEMO_ADMIN[0]} / {DEMO_ADMIN[2]}")


if __name__ == "__main__":
    main()
