"""Kiểm soát ứng dụng: đối chiếu tên tiến trình KÈM mã băm SHA-256 và tên gốc của tệp thực thi."""
import hashlib
import logging
import os
from dataclasses import dataclass

log = logging.getLogger("ogk.apps")

GROUP_TEXT = {"education": "Học tập", "entertainment": "Giải trí", "social": "Mạng xã hội",
              "games": "Trò chơi", "other": "Khác"}


@dataclass
class ProcInfo:
    pid: int
    name: str
    exe: str
    username: str = ""
    create_time: float = 0.0


@dataclass
class Verdict:
    blocked: bool
    rule: dict | None = None
    why: str = ""      # name | hash | original_name | allowlist | group_budget
    group: str = ""


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class HashCache:
    """Tránh băm lại tệp chưa đổi: khóa theo (đường dẫn, mtime, kích thước)."""

    def __init__(self, hasher=file_sha256):
        self._hasher = hasher
        self._cache: dict[str, tuple[float, int, str]] = {}

    def get(self, path: str) -> str:
        if not path:
            return ""
        try:
            st = os.stat(path)
            hit = self._cache.get(path)
            if hit and hit[0] == st.st_mtime and hit[1] == st.st_size:
                return hit[2]
            digest = self._hasher(path)
            self._cache[path] = (st.st_mtime, st.st_size, digest)
            return digest
        except OSError:
            return ""


class AppMatcher:
    """Áp luật ứng dụng của chính sách lên một tiến trình."""

    def __init__(self, policy: dict | None, learned_hashes: dict[str, str] | None = None,
                 system_dirs: tuple[str, ...] = ()):
        apps = (policy or {}).get("apps", {})
        self.mode = apps.get("mode", "blocklist")
        self.rules = apps.get("rules", [])
        self.block_names = {r["name"]: r for r in self.rules if r["action"] == "block" and r.get("name")}
        self.block_hashes = {r["sha256"]: r for r in self.rules if r["action"] == "block" and r.get("sha256")}
        self.allow_names = {r["name"]: r for r in self.rules if r["action"] == "allow" and r.get("name")}
        self.allow_hashes = {r["sha256"]: r for r in self.rules if r["action"] == "allow" and r.get("sha256")}
        # mã băm agent tự học cho các luật chỉ có tên: {sha256: tên trong luật}
        self.learned = dict(learned_hashes or {})
        self.system_dirs = tuple(d.lower().rstrip("\\") + "\\" for d in system_dirs if d)
        self.needs_hash = bool(self.block_names or self.block_hashes or self.allow_hashes)

    def group_of(self, name: str) -> str:
        rule = self.block_names.get(name) or self.allow_names.get(name)
        return rule["group"] if rule else ""

    def check(self, name: str, exe: str, get_hash, get_original=lambda p: "") -> Verdict:
        name = (name or "").lower()
        sha = get_hash(exe) if (self.needs_hash and exe) else ""
        # Luật cho phép tường minh theo mã băm thắng luật chặn theo tên
        if sha and sha in self.allow_hashes:
            return Verdict(False, self.allow_hashes[sha], group=self.allow_hashes[sha]["group"])
        if sha and sha in self.block_hashes:
            return Verdict(True, self.block_hashes[sha], "hash", self.block_hashes[sha]["group"])
        if name in self.block_names:
            rule = self.block_names[name]
            if sha:
                self.learned.setdefault(sha, name)  # học mã băm để bắt bản đổi tên sau này
            return Verdict(True, rule, "name", rule["group"])
        if sha and sha in self.learned and self.learned[sha] in self.block_names:
            rule = self.block_names[self.learned[sha]]
            return Verdict(True, rule, "hash", rule["group"])
        if self.block_names and exe:
            original = (get_original(exe) or "").lower()
            if original and original != name and original in self.block_names:
                rule = self.block_names[original]
                return Verdict(True, rule, "original_name", rule["group"])
        if name in self.allow_names:
            return Verdict(False, self.allow_names[name], group=self.allow_names[name]["group"])
        if self.mode == "allowlist" and exe and not exe.lower().startswith(self.system_dirs):
            return Verdict(True, None, "allowlist")
        return Verdict(False)


def block_reason(verdict: Verdict, name: str, set_by: str) -> str:
    """Lời giải thích cho trẻ khi một ứng dụng bị đóng (NT4)."""
    if verdict.why == "group_budget":
        text = f"Hôm nay em đã dùng hết thời gian dành cho nhóm “{GROUP_TEXT.get(verdict.group, verdict.group)}”."
    elif verdict.why == "allowlist":
        text = "Ứng dụng này chưa có trong danh sách được phép."
    elif verdict.why in ("hash", "original_name"):
        text = f"Đây chính là ứng dụng “{verdict.rule['name']}” đã bị chặn, dù tệp được đổi tên."
    else:
        text = "Ứng dụng này nằm trong danh sách chặn."
    if verdict.rule and verdict.rule.get("reason"):
        text += " Lý do: " + verdict.rule["reason"] + "."
    return f"{text} Luật do {set_by} đặt."
