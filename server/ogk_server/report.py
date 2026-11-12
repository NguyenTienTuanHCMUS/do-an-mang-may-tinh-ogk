"""Tổng hợp báo cáo: phụ huynh và trẻ xem CÙNG một bộ dữ liệu (NT5)."""
import datetime as dt
import json
import time

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import config
from .models import AuditLog, ChildRequest, Command, DailyUsage, EnrollCode, Event, WebSession

_TZ = dt.timezone(dt.timedelta(minutes=config.TZ_OFFSET_MIN))
_WEEKDAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]


def local_date(ts: float | None = None) -> dt.date:
    return dt.datetime.fromtimestamp(ts if ts is not None else time.time(), _TZ).date()


def day_start_ts(day: dt.date) -> int:
    return int(dt.datetime(day.year, day.month, day.day, tzinfo=_TZ).timestamp())


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(ts, _TZ).strftime("%d/%m/%Y %H:%M") if ts else ""


def build_report(db: Session, child_id: int, now: float | None = None) -> dict:
    today = local_date(now)
    days = [today - dt.timedelta(days=i) for i in range(6, -1, -1)]
    first28 = today - dt.timedelta(days=27)
    usage = dict(db.execute(
        select(DailyUsage.day, func.sum(DailyUsage.used_sec))
        .where(DailyUsage.child_id == child_id, DailyUsage.day >= first28.isoformat())
        .group_by(DailyUsage.day)).all())
    daily = [{"day": d.isoformat(), "label": _WEEKDAYS[d.weekday()] + " " + d.strftime("%d/%m"),
              "minutes": round(usage.get(d.isoformat(), 0) / 60)} for d in days]
    weekly = []
    monday = today - dt.timedelta(days=today.weekday())
    for w in range(3, -1, -1):
        start = monday - dt.timedelta(weeks=w)
        total = sum(usage.get((start + dt.timedelta(days=i)).isoformat(), 0) for i in range(7))
        weekly.append({"label": "Tuần " + start.strftime("%d/%m"), "minutes": round(total / 60)})
    since = day_start_ts(days[0])
    base = (Event.child_id == child_id, Event.ts >= since)
    top_apps = db.execute(
        select(Event.subject, func.sum(Event.duration_sec)).where(*base, Event.type == "app_stop")
        .group_by(Event.subject).order_by(func.sum(Event.duration_sec).desc()).limit(10)).all()
    top_domains = db.execute(
        select(Event.subject, func.count()).where(*base, Event.type == "domain_query")
        .group_by(Event.subject).order_by(func.count().desc()).limit(10)).all()
    top_blocked = db.execute(
        select(Event.subject, Event.type, func.count())
        .where(*base, Event.type.in_(("blocked_app", "blocked_domain")))
        .group_by(Event.subject, Event.type).order_by(func.count().desc()).limit(10)).all()
    blocked_week = db.scalar(select(func.count()).select_from(Event).where(
        *base, Event.type.in_(("blocked_app", "blocked_domain")))) or 0
    blocked_today = db.scalar(select(func.count()).select_from(Event).where(
        Event.child_id == child_id, Event.ts >= day_start_ts(today),
        Event.type.in_(("blocked_app", "blocked_domain")))) or 0
    return {
        "today": today.isoformat(),
        "today_minutes": daily[-1]["minutes"],
        "week_minutes": sum(d["minutes"] for d in daily),
        "daily": daily, "weekly": weekly,
        "top_apps": [{"name": s, "minutes": round((v or 0) / 60, 1)} for s, v in top_apps],
        "top_domains": [{"name": s, "count": c} for s, c in top_domains],
        "top_blocked": [{"name": s, "kind": "app" if t == "blocked_app" else "web", "count": c}
                        for s, t, c in top_blocked],
        "blocked_week": blocked_week, "blocked_today": blocked_today,
    }


def audit_rows(db: Session, child_id: int, limit: int = 50, offset: int = 0, with_ip: bool = True) -> list[dict]:
    rows = db.scalars(select(AuditLog).where(AuditLog.child_id == child_id)
                      .order_by(AuditLog.id.desc()).limit(limit).offset(offset)).all()
    out = []
    for r in rows:
        item = {"ts": r.ts, "when": fmt_ts(r.ts), "actor": r.actor, "action": r.action,
                "action_label": ACTION_LABELS.get(r.action, r.action),
                "old": _short(r.old_value), "new": _short(r.new_value)}
        if with_ip:
            item["ip"] = r.ip
        out.append(item)
    return out


ACTION_LABELS = {
    "child_created": "Tạo hồ sơ trẻ", "policy_time": "Đổi hạn mức / lịch tuần",
    "policy_apps": "Đổi luật ứng dụng", "policy_web": "Đổi luật website",
    "policy_update": "Cập nhật chính sách", "enroll_code_created": "Tạo mã ghép (đồng ý của cha mẹ)",
    "device_enrolled": "Ghép thiết bị", "device_revoked": "Gỡ thiết bị khỏi tài khoản",
    "device_uninstalled": "Gỡ cài đặt trên máy trẻ", "command_lock": "Khóa máy ngay",
    "command_unlock": "Mở khóa", "command_add_time": "Cộng thêm giờ",
    "request_approved": "Đồng ý yêu cầu của con", "request_denied": "Từ chối yêu cầu của con",
    "data_wiped": "Xóa toàn bộ dữ liệu của con", "alert:clock_tamper": "Cảnh báo: đồng hồ máy bị chỉnh",
    "alert:dns_changed": "Cảnh báo: DNS bị đổi, đã đặt lại", "alert:policy_rejected": "Cảnh báo: chính sách sai chữ ký bị từ chối",
    "alert:offline_expired": "Cảnh báo: máy mất kết nối quá lâu", "alert:tray_missing": "Cảnh báo: không hiển thị được biểu tượng, agent tự dừng",
    "login_locked": "Tài khoản bị khóa tạm do nhập sai mật khẩu",
}


def _short(value: str, n: int = 400) -> str:
    return value if len(value) <= n else value[:n] + "…"


def purge_old_data(db: Session, now: float | None = None) -> dict:
    """Tác vụ tự động xóa dữ liệu quá hạn lưu trữ (90 ngày)."""
    now = int(now or time.time())
    cutoff = now - config.RETENTION_DAYS * 86400
    cutoff_day = local_date(cutoff).isoformat()
    n = {}
    n["events"] = db.execute(delete(Event).where(Event.ts < cutoff)).rowcount
    n["usage"] = db.execute(delete(DailyUsage).where(DailyUsage.day < cutoff_day)).rowcount
    n["requests"] = db.execute(delete(ChildRequest).where(ChildRequest.created_at < cutoff)).rowcount
    n["commands"] = db.execute(delete(Command).where(Command.created_at < now - 7 * 86400)).rowcount
    n["audit"] = db.execute(delete(AuditLog).where(
        AuditLog.ts < now - config.AUDIT_RETENTION_DAYS * 86400)).rowcount
    db.execute(delete(WebSession).where(WebSession.expires_at < now))
    db.execute(delete(EnrollCode).where(EnrollCode.expires_at < now - 86400))
    db.commit()
    return n


def wipe_child_data(db: Session, child_id: int) -> None:
    """Xóa toàn bộ dữ liệu sử dụng của một trẻ trên server (không commit)."""
    db.execute(delete(Event).where(Event.child_id == child_id))
    db.execute(delete(DailyUsage).where(DailyUsage.child_id == child_id))
    db.execute(delete(ChildRequest).where(ChildRequest.child_id == child_id))


def status_of(device) -> dict:
    try:
        return json.loads(device.status_json or "{}")
    except ValueError:
        return {}
