"""API cho OGK-Agent: /enroll, /token, /heartbeat, /policy, /events, /commands, /requests, /child."""
import json
import re
import time
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config
from .db import SessionLocal, get_db
from .hub import hub, pending_commands
from .models import (EVENT_TYPES, AuditLog, Child, ChildRequest, Command, DailyUsage, Device,
                     EnrollCode, Event, Parent)
from .policy import current_policy
from .report import audit_rows, build_report, fmt_ts
from .security import (decrypt_field, encrypt_field, make_access_token, new_secret_token,
                       policy_public_key_b64, sha256_hex, verify_access_token, verify_password)

router = APIRouter(prefix="/api")

ALERT_KINDS = {"clock_tamper", "dns_changed", "policy_rejected", "offline_expired", "tray_missing"}
STATUS_KEYS = {"state", "lock_reason", "tray_ok", "dns_ok", "agent_version", "offline_days"}


def _device_from_token(db: Session, auth: str | None) -> Device:
    if not auth or not auth.lower().startswith("bearer "):
        raise HTTPException(401, "Thiếu token")
    device_id = verify_access_token(auth[7:].strip())
    dev = db.get(Device, device_id) if device_id else None
    if dev is None or dev.revoked:  # kiểm tra danh sách thu hồi ở mọi yêu cầu
        raise HTTPException(401, "Token không hợp lệ hoặc thiết bị đã bị thu hồi")
    return dev


def current_device(request: Request, db: Session = Depends(get_db)) -> Device:
    return _device_from_token(db, request.headers.get("authorization"))


def _issue_tokens(dev: Device) -> dict:
    refresh = new_secret_token()
    dev.refresh_hash = sha256_hex(refresh)
    dev.refresh_expires = int(time.time()) + config.REFRESH_TOKEN_SEC
    return {"access_token": make_access_token(dev.id), "access_expires_in": config.ACCESS_TOKEN_SEC,
            "refresh_token": refresh}


# ---------- Ghép đôi ----------
class EnrollIn(BaseModel):
    code: str = Field(min_length=8, max_length=8)
    fingerprint: str = Field(min_length=16, max_length=128)
    device_name: str = Field(default="Máy tính", max_length=60)


@router.post("/enroll")
def enroll(body: EnrollIn, request: Request, db: Session = Depends(get_db)):
    now = int(time.time())
    row = db.get(EnrollCode, body.code.upper())
    if row is None or row.used_at or row.expires_at < now:
        raise HTTPException(400, "Mã ghép không đúng hoặc đã hết hạn")
    row.used_at = now
    fp_hash = sha256_hex(body.fingerprint)
    for old in db.scalars(select(Device).where(Device.child_id == row.child_id,
                                               Device.fingerprint_hash == fp_hash)):
        old.revoked = True  # ghép lại cùng một máy: thu hồi bản ghi cũ
    dev = Device(id=uuid.uuid4().hex, child_id=row.child_id, name=body.device_name.strip() or "Máy tính",
                 fingerprint_hash=fp_hash, created_at=now, last_seen=now)
    db.add(dev)
    tokens = _issue_tokens(dev)
    db.add(AuditLog(ts=now, parent_id=row.parent_id, actor="Thiết bị " + dev.name,
                    ip=request.client.host if request.client else "", child_id=row.child_id,
                    action="device_enrolled", new_value=json.dumps({"device": dev.name}, ensure_ascii=False)))
    db.commit()
    return {"device_id": dev.id, "child_id": dev.child_id, "policy_public_key": policy_public_key_b64(),
            "server_time": time.time(), **tokens}


class RefreshIn(BaseModel):
    device_id: str = Field(max_length=32)
    refresh_token: str = Field(max_length=128)


@router.post("/token/refresh")
def refresh_token(body: RefreshIn, db: Session = Depends(get_db)):
    dev = db.get(Device, body.device_id)
    if (dev is None or dev.revoked or dev.refresh_expires < time.time()
            or dev.refresh_hash != sha256_hex(body.refresh_token)):
        raise HTTPException(401, "Refresh token không hợp lệ hoặc thiết bị đã bị thu hồi")
    tokens = _issue_tokens(dev)  # xoay vòng refresh token
    db.commit()
    return tokens


@router.get("/time")
def server_time():
    return {"server_time": time.time()}


# ---------- Nhịp tim ----------
class Alert(BaseModel):
    kind: str = Field(max_length=24)
    detail: str = Field(default="", max_length=120)


class HeartbeatIn(BaseModel):
    policy_version: int = 0
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    used_today_sec: int = Field(ge=0, le=86400)
    group_used: dict[str, int] = {}
    status: dict = {}
    alerts: list[Alert] = Field(default=[], max_length=20)


@router.post("/heartbeat")
def heartbeat(body: HeartbeatIn, request: Request, dev: Device = Depends(current_device),
              db: Session = Depends(get_db)):
    now = int(time.time())
    dev.last_seen = now
    dev.policy_version_seen = body.policy_version
    status = {k: v for k, v in body.status.items()
              if k in STATUS_KEYS and isinstance(v, (str, int, float, bool)) and len(str(v)) <= 60}
    dev.status_json = json.dumps(status, ensure_ascii=False)
    usage = db.scalar(select(DailyUsage).where(
        DailyUsage.child_id == dev.child_id, DailyUsage.device_id == dev.id, DailyUsage.day == body.day))
    groups = {str(k)[:20]: int(v) for k, v in list(body.group_used.items())[:10]}
    if usage is None:
        usage = DailyUsage(child_id=dev.child_id, device_id=dev.id, day=body.day)
        db.add(usage)
    usage.used_sec = max(usage.used_sec or 0, body.used_today_sec)  # bộ đếm chỉ tăng
    usage.groups_json = json.dumps(groups)
    for a in body.alerts:
        if a.kind in ALERT_KINDS:
            db.add(AuditLog(ts=now, actor="Agent trên " + dev.name,
                            ip=request.client.host if request.client else "", child_id=dev.child_id,
                            action="alert:" + a.kind, new_value=a.detail))
    other = db.scalar(select(func.coalesce(func.sum(DailyUsage.used_sec), 0)).where(
        DailyUsage.child_id == dev.child_id, DailyUsage.day == body.day,
        DailyUsage.device_id != dev.id)) or 0
    pol = current_policy(db, dev.child_id)
    commands = pending_commands(db, dev.id)
    db.commit()
    return {"server_time": time.time(), "policy_version": pol.version if pol else 0,
            "commands": commands, "used_other_devices_sec": int(other)}


@router.get("/policy")
def get_policy(dev: Device = Depends(current_device), db: Session = Depends(get_db)):
    pol = current_policy(db, dev.child_id)
    if pol is None:
        raise HTTPException(404, "Chưa có chính sách")
    return {"policy": json.loads(pol.doc_json), "signature": pol.signature}


# ---------- Sự kiện (đồng bộ theo lô, có khóa chống trùng) ----------
class EventIn(BaseModel):
    uid: str = Field(min_length=8, max_length=64)
    ts: int = Field(ge=0)
    type: Literal[EVENT_TYPES]  # type: ignore[valid-type]
    subject: str = Field(max_length=100)
    duration_sec: int = Field(default=0, ge=0, le=86400)
    policy_id: int | None = None


class EventsIn(BaseModel):
    events: list[EventIn] = Field(max_length=500)


_URL_RE = re.compile(r"[/\\?#]|://")


@router.post("/events")
def post_events(body: EventsIn, dev: Device = Depends(current_device), db: Session = Depends(get_db)):
    now = int(time.time())
    uids = [e.uid for e in body.events]
    existing = set(db.scalars(select(Event.uid).where(Event.uid.in_(uids)))) if uids else set()
    accepted = duplicates = rejected = 0
    for e in body.events:
        if e.uid in existing:
            duplicates += 1
            continue
        subject = e.subject.strip().lower()
        if not subject or _URL_RE.search(subject):  # NT2: không nhận URL đầy đủ hay đường dẫn
            rejected += 1
            continue
        existing.add(e.uid)
        db.add(Event(uid=e.uid, ts=min(e.ts, now + 300), device_id=dev.id, child_id=dev.child_id,
                     type=e.type, subject=subject, duration_sec=e.duration_sec, policy_id=e.policy_id))
        accepted += 1
    db.commit()
    return {"accepted": accepted, "duplicates": duplicates, "rejected": rejected}


class AckIn(BaseModel):
    ids: list[int] = Field(max_length=200)


def _ack(db: Session, device_id: str, ids: list[int]) -> None:
    now = int(time.time())
    for cmd in db.scalars(select(Command).where(Command.device_id == device_id, Command.id.in_(ids))):
        if not cmd.acked_at:
            cmd.acked_at = now
    db.commit()


@router.post("/commands/ack")
def ack_commands(body: AckIn, dev: Device = Depends(current_device), db: Session = Depends(get_db)):
    _ack(db, dev.id, body.ids)
    return {"ok": True}


@router.websocket("/ws")
async def ws_commands(ws: WebSocket):
    """Kênh lệnh khẩn. Xác thực bằng header Authorization trong lúc bắt tay."""
    db = SessionLocal()
    try:
        try:
            dev = _device_from_token(db, ws.headers.get("authorization"))
        except HTTPException:
            await ws.close(code=4401)
            return
        device_id = dev.id
        await ws.accept()
        hub.attach(device_id, ws)
        for cmd in pending_commands(db, device_id):
            await ws.send_text(json.dumps({"type": "command", "command": cmd}))
        try:
            while True:
                msg = json.loads(await ws.receive_text())
                if msg.get("type") == "ack":
                    _ack(db, device_id, [int(i) for i in msg.get("ids", [])][:200])
                elif msg.get("type") == "ping":
                    await ws.send_text(json.dumps({"type": "pong", "server_time": time.time()}))
        except (WebSocketDisconnect, ValueError):
            pass
        finally:
            hub.detach(device_id, ws)
    finally:
        db.close()


# ---------- Tiếng nói của trẻ (NT3) ----------
class RequestIn(BaseModel):
    type: Literal["more_time", "unblock"]
    subject: str = Field(default="", max_length=100)
    message: str = Field(default="", max_length=300)
    minutes: int = Field(default=15, ge=5, le=120)


def _request_dict(r: ChildRequest) -> dict:
    return {"id": r.id, "type": r.type, "subject": r.subject, "message": decrypt_field(r.message_enc),
            "minutes": r.minutes, "status": r.status, "note": r.note,
            "created": fmt_ts(r.created_at), "resolved": fmt_ts(r.resolved_at)}


@router.post("/requests")
def create_request(body: RequestIn, dev: Device = Depends(current_device), db: Session = Depends(get_db)):
    pending = db.scalar(select(func.count()).select_from(ChildRequest).where(
        ChildRequest.child_id == dev.child_id, ChildRequest.status == "pending")) or 0
    if pending >= 20:
        raise HTTPException(429, "Đang có quá nhiều yêu cầu chờ ba mẹ trả lời")
    subject = body.subject.strip().lower()
    if _URL_RE.search(subject):
        subject = re.sub(r"^[a-z]+://", "", subject).split("/")[0].split("?")[0]
    req = ChildRequest(child_id=dev.child_id, device_id=dev.id, type=body.type, subject=subject,
                       message_enc=encrypt_field(body.message.strip()), minutes=body.minutes,
                       created_at=int(time.time()))
    db.add(req)
    db.commit()
    return _request_dict(req)


@router.get("/requests")
def list_requests(dev: Device = Depends(current_device), db: Session = Depends(get_db)):
    rows = db.scalars(select(ChildRequest).where(ChildRequest.child_id == dev.child_id)
                      .order_by(ChildRequest.id.desc()).limit(30)).all()
    return {"requests": [_request_dict(r) for r in rows]}


# ---------- Vai trò child-view: trẻ xem cùng báo cáo và nhật ký thay đổi luật (NT5) ----------
@router.get("/child/report")
def child_report(dev: Device = Depends(current_device), db: Session = Depends(get_db)):
    return build_report(db, dev.child_id)


@router.get("/child/audit")
def child_audit(dev: Device = Depends(current_device), db: Session = Depends(get_db)):
    return {"audit": audit_rows(db, dev.child_id, limit=50, with_ip=False)}


# ---------- Gỡ cài đặt hợp pháp: cần mật khẩu phụ huynh ----------
class UninstallIn(BaseModel):
    password: str = Field(max_length=200)


@router.post("/device/uninstall")
def uninstall(body: UninstallIn, request: Request, dev: Device = Depends(current_device),
              db: Session = Depends(get_db)):
    child = db.get(Child, dev.child_id)
    parent = db.get(Parent, child.parent_id)
    now = int(time.time())
    if parent.locked_until > now:
        raise HTTPException(429, "Tài khoản đang bị khóa tạm, thử lại sau")
    if not verify_password(parent.password_hash, body.password):
        parent.failed_logins += 1
        if parent.failed_logins >= config.LOGIN_MAX_FAILS:
            parent.failed_logins, parent.locked_until = 0, now + config.LOGIN_LOCK_SEC
        db.commit()
        raise HTTPException(403, "Sai mật khẩu phụ huynh")
    parent.failed_logins = 0
    dev.revoked = True
    db.add(AuditLog(ts=now, parent_id=parent.id, actor=parent.display_name,
                    ip=request.client.host if request.client else "", child_id=child.id,
                    action="device_uninstalled", old_value=json.dumps({"device": dev.name}, ensure_ascii=False)))
    db.commit()
    return {"ok": True}
