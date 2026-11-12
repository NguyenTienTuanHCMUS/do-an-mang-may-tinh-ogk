"""Kênh WebSocket đẩy lệnh khẩn (khóa ngay, mở khóa, cộng giờ) tới agent trong < 5 giây."""
import json
import time

from fastapi import WebSocket
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Command, Device


class Hub:
    def __init__(self):
        self.conns: dict[str, WebSocket] = {}

    def attach(self, device_id: str, ws: WebSocket) -> None:
        self.conns[device_id] = ws

    def detach(self, device_id: str, ws: WebSocket) -> None:
        if self.conns.get(device_id) is ws:
            self.conns.pop(device_id, None)

    async def send(self, device_id: str, msg: dict) -> bool:
        ws = self.conns.get(device_id)
        if ws is None:
            return False
        try:
            await ws.send_text(json.dumps(msg, ensure_ascii=False))
            return True
        except Exception:
            self.detach(device_id, ws)
            return False

    async def notify_child(self, db: Session, child_id: int, msg: dict) -> None:
        for dev in db.scalars(select(Device).where(Device.child_id == child_id, Device.revoked == False)):  # noqa: E712
            await self.send(dev.id, msg)


hub = Hub()


def command_dict(cmd: Command) -> dict:
    return {"id": cmd.id, "type": cmd.type, "payload": json.loads(cmd.payload_json or "{}"),
            "created_at": cmd.created_at}


def create_command(db: Session, device_id: str, ctype: str, payload: dict | None = None,
                   ttl: int = 86400) -> Command:
    now = int(time.time())
    cmd = Command(device_id=device_id, type=ctype, payload_json=json.dumps(payload or {}),
                  created_at=now, expires_at=now + ttl)
    db.add(cmd)
    db.flush()
    return cmd


def pending_commands(db: Session, device_id: str) -> list[dict]:
    now = int(time.time())
    rows = db.scalars(select(Command).where(
        Command.device_id == device_id, Command.acked_at == 0, Command.expires_at > now)
        .order_by(Command.id)).all()
    return [command_dict(c) for c in rows]
