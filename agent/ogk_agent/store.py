"""Kho dữ liệu cục bộ (SQLite): bản sao chính sách gần nhất, hàng đợi sự kiện, bộ đếm theo ngày."""
import base64
import json
import sqlite3
import threading
import uuid
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS events (
    uid TEXT PRIMARY KEY, ts INTEGER, type TEXT, subject TEXT, duration_sec INTEGER, policy_id INTEGER);
CREATE TABLE IF NOT EXISTS usage (
    day TEXT PRIMARY KEY, used_sec REAL, bonus_sec INTEGER, groups TEXT);
CREATE TABLE IF NOT EXISTS commands_done (id INTEGER PRIMARY KEY, ts INTEGER);
"""


def _dpapi(data: bytes, protect: bool) -> bytes:
    """DPAPI phạm vi máy: token chỉ giải mã được trên chính máy này. Ngoài Windows thì giữ nguyên (để test)."""
    try:
        import win32crypt
    except ImportError:
        return data
    if protect:
        return win32crypt.CryptProtectData(data, "ogk", None, None, None, 0x4)  # CRYPTPROTECT_LOCAL_MACHINE
    return win32crypt.CryptUnprotectData(data, None, None, None, 0x4)[1]


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)
        self._lock = threading.RLock()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    # ----- khóa/giá trị -----
    def get(self, key: str, default=None):
        with self._lock:
            row = self._db.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key: str, value) -> None:
        with self._lock:
            self._db.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                             (key, json.dumps(value, ensure_ascii=False)))

    def delete(self, key: str) -> None:
        with self._lock:
            self._db.execute("DELETE FROM kv WHERE key=?", (key,))

    def set_secret(self, key: str, value: str) -> None:
        self.set(key, base64.b64encode(_dpapi(value.encode(), True)).decode())

    def get_secret(self, key: str) -> str | None:
        raw = self.get(key)
        if not raw:
            return None
        try:
            return _dpapi(base64.b64decode(raw), False).decode()
        except Exception:
            return None

    # ----- hàng đợi sự kiện (đệm khi mất mạng) -----
    def add_event(self, ts: float, etype: str, subject: str, duration_sec: int = 0, policy_id=None) -> str:
        uid = uuid.uuid4().hex  # khóa chống trùng khi đồng bộ theo lô
        with self._lock:
            self._db.execute("INSERT INTO events VALUES(?,?,?,?,?,?)",
                             (uid, int(ts), etype, subject[:100], int(duration_sec), policy_id))
        return uid

    def pending_events(self, limit: int = 200) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT uid,ts,type,subject,duration_sec,policy_id FROM events "
                                    "ORDER BY ts LIMIT ?", (limit,)).fetchall()
        keys = ("uid", "ts", "type", "subject", "duration_sec", "policy_id")
        return [dict(zip(keys, r)) for r in rows]

    def remove_events(self, uids: list[str]) -> None:
        with self._lock:
            self._db.executemany("DELETE FROM events WHERE uid=?", [(u,) for u in uids])

    def count_events(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    # ----- bộ đếm theo ngày -----
    def usage_get(self, day: str) -> dict:
        with self._lock:
            row = self._db.execute("SELECT used_sec,bonus_sec,groups FROM usage WHERE day=?", (day,)).fetchone()
        if not row:
            return {"used_sec": 0.0, "bonus_sec": 0, "groups": {}}
        return {"used_sec": row[0], "bonus_sec": row[1], "groups": json.loads(row[2] or "{}")}

    def usage_put(self, day: str, usage: dict) -> None:
        with self._lock:
            self._db.execute(
                "INSERT INTO usage(day,used_sec,bonus_sec,groups) VALUES(?,?,?,?) ON CONFLICT(day) DO UPDATE SET "
                "used_sec=excluded.used_sec, bonus_sec=excluded.bonus_sec, groups=excluded.groups",
                (day, usage["used_sec"], usage["bonus_sec"], json.dumps(usage["groups"])))

    # ----- lệnh đã xử lý (để không thực hiện hai lần) -----
    def command_done(self, cmd_id: int) -> bool:
        with self._lock:
            return self._db.execute("SELECT 1 FROM commands_done WHERE id=?", (cmd_id,)).fetchone() is not None

    def command_mark(self, cmd_id: int, ts: float) -> None:
        with self._lock:
            self._db.execute("INSERT OR IGNORE INTO commands_done VALUES(?,?)", (cmd_id, int(ts)))

    # ----- quyền riêng tư -----
    def purge(self, cutoff_ts: float, cutoff_day: str) -> None:
        """Tự động xóa dữ liệu quá hạn lưu trữ."""
        with self._lock:
            self._db.execute("DELETE FROM events WHERE ts < ?", (int(cutoff_ts),))
            self._db.execute("DELETE FROM usage WHERE day < ?", (cutoff_day,))
            self._db.execute("DELETE FROM commands_done WHERE ts < ?", (int(cutoff_ts),))

    def wipe(self, keep_day: str) -> None:
        """'Xóa toàn bộ dữ liệu của con tôi': xóa hàng đợi sự kiện và lịch sử; giữ bộ đếm hôm nay
        để việc xóa dữ liệu không trở thành cách đặt lại hạn mức."""
        with self._lock:
            self._db.execute("DELETE FROM events")
            self._db.execute("DELETE FROM usage WHERE day <> ?", (keep_day,))
            self._db.execute("UPDATE usage SET groups='{}' WHERE day = ?", (keep_day,))
