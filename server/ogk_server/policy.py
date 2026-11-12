"""Chính sách: mặc định cho trẻ 6–11 tuổi, kiểm tra hợp lệ, đánh số phiên bản, ký và ghi nhật ký."""
import copy
import json
import re
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .models import CATEGORIES, AuditLog, Child, DomainCategory, Parent, Policy
from .security import sign_policy

# NT6: danh sách miễn chặn vĩnh viễn — không luật nào được chặn các miền này.
PERMANENT_EXEMPT = ("tongdai111.vn", "treem.gov.vn", "moet.gov.vn")
APP_GROUPS = ("education", "entertainment", "social", "games", "other")
APP_GROUP_LABELS = {"education": "Học tập", "entertainment": "Giải trí", "social": "Mạng xã hội",
                    "games": "Trò chơi", "other": "Khác"}
_DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")


def default_body() -> dict:
    """Chính sách mặc định cho trẻ 6–11 tuổi."""
    allowed = "0" * 14 + "1" * 28 + "0" * 6  # cho phép 07:00–21:00
    return {
        "tz_offset_min": config.TZ_OFFSET_MIN,
        "quota": {"weekday_min": 90, "weekend_min": 120},
        "schedule": [allowed] * 7,  # 7 ngày (Thứ 2..CN) × 48 ô 30 phút, '1' = được dùng
        "group_budgets": {"games": 45},  # phút/ngày theo nhóm ứng dụng; không có = không giới hạn
        "apps": {"mode": "blocklist", "rules": []},
        "domains": {
            "block": [], "allow": [],
            "blocked_categories": ["social", "games", "age_inappropriate"],
            "block_uncategorized": False,
        },
        "school_domains": [],
        "safesearch": True,
        "block_doh": True,
        # Lựa chọn khi mất kết nối quá N ngày: giữ nguyên chính sách đã ký gần nhất (fail-closed với
        # việc lọc), không khóa hẳn máy; agent báo cho trẻ và phụ huynh biết.
        "offline_grace_days": 7,
    }


def norm_domain(value: str) -> str | None:
    d = value.strip().lower()
    d = re.sub(r"^[a-z]+://", "", d).split("/")[0].split("?")[0].split(":")[0]
    d = d.lstrip("*.").rstrip(".")
    if d.startswith("www."):
        d = d[4:]
    return d if _DOMAIN_RE.match(d) and len(d) <= 100 else None


def is_exempt(domain: str, extra: tuple | list = ()) -> bool:
    return any(domain == e or domain.endswith("." + e) for e in (*PERMANENT_EXEMPT, *extra))


def _domain_list(values) -> list[str]:
    out = []
    for v in values or []:
        d = norm_domain(str(v))
        if d and d not in out:
            out.append(d)
    return out[:500]


def validate_body(body: dict) -> dict:
    """Làm sạch dữ liệu phụ huynh nhập; ném ValueError nếu sai định dạng."""
    base = default_body()
    out = copy.deepcopy(base)
    q = body.get("quota", {})
    for k in ("weekday_min", "weekend_min"):
        v = int(q.get(k, base["quota"][k]))
        if not 0 <= v <= 1440:
            raise ValueError("Hạn mức phải từ 0 đến 1440 phút")
        out["quota"][k] = v
    sched = body.get("schedule", base["schedule"])
    if len(sched) != 7 or any(not re.fullmatch(r"[01]{48}", str(r)) for r in sched):
        raise ValueError("Lịch tuần phải là ma trận 7×48")
    out["schedule"] = [str(r) for r in sched]
    out["group_budgets"] = {}
    for g, v in (body.get("group_budgets") or {}).items():
        if g in APP_GROUPS and v is not None and str(v) != "":
            v = int(v)
            if not 0 <= v <= 1440:
                raise ValueError("Ngân sách nhóm phải từ 0 đến 1440 phút")
            out["group_budgets"][g] = v
    apps = body.get("apps", {})
    out["apps"]["mode"] = "allowlist" if apps.get("mode") == "allowlist" else "blocklist"
    rules = []
    for r in (apps.get("rules") or [])[:300]:
        name = str(r.get("name", "")).strip().lower()[:80]
        sha = str(r.get("sha256", "")).strip().lower()
        if sha and not _SHA_RE.match(sha):
            raise ValueError("SHA-256 phải gồm 64 ký tự hex")
        if not name and not sha:
            continue
        if any(c in name for c in "/\\?*"):
            raise ValueError("Tên ứng dụng chỉ là tên tệp, ví dụ game.exe")
        rules.append({
            "name": name, "sha256": sha,
            "action": "allow" if r.get("action") == "allow" else "block",
            "group": r.get("group") if r.get("group") in APP_GROUPS else "other",
            "reason": str(r.get("reason", "")).strip()[:120],
        })
    out["apps"]["rules"] = rules
    dom = body.get("domains", {})
    out["school_domains"] = _domain_list(body.get("school_domains"))
    out["domains"]["allow"] = _domain_list(dom.get("allow"))
    out["domains"]["block"] = [d for d in _domain_list(dom.get("block"))
                               if not is_exempt(d, out["school_domains"])]
    out["domains"]["blocked_categories"] = [c for c in CATEGORIES
                                            if c in (dom.get("blocked_categories") or []) and c != "education"]
    out["domains"]["block_uncategorized"] = bool(dom.get("block_uncategorized"))
    out["safesearch"] = bool(body.get("safesearch", True))
    out["block_doh"] = bool(body.get("block_doh", True))
    days = int(body.get("offline_grace_days", base["offline_grace_days"]))
    out["offline_grace_days"] = max(1, min(days, 60))
    return out


def current_policy(db: Session, child_id: int) -> Policy | None:
    return db.scalar(select(Policy).where(Policy.child_id == child_id).order_by(Policy.version.desc()).limit(1))


def current_body(db: Session, child_id: int) -> dict:
    pol = current_policy(db, child_id)
    return json.loads(pol.body_json) if pol else default_body()


def _diff(old: dict, new: dict) -> tuple[dict, dict]:
    keys = [k for k in new if old.get(k) != new.get(k)]
    return {k: old.get(k) for k in keys}, {k: new.get(k) for k in keys}


def publish_policy(db: Session, child: Child, body: dict, actor: Parent | None, ip: str,
                   action: str = "policy_update") -> Policy:
    """Tạo phiên bản chính sách mới, ký Ed25519 và ghi nhật ký giá trị cũ/mới. Không commit."""
    body = validate_body(body)
    prev = current_policy(db, child.id)
    old_body = json.loads(prev.body_json) if prev else {}
    now = int(time.time())
    pol = Policy(child_id=child.id, version=(prev.version + 1 if prev else 1),
                 body_json=json.dumps(body, ensure_ascii=False), doc_json="", signature="", created_at=now)
    db.add(pol)
    db.flush()  # lấy policy_id trước khi ký
    categories = {r.domain: r.category for r in db.scalars(select(DomainCategory))}
    doc = {
        "policy_id": pol.id, "child_id": child.id, "version": pol.version, "issued_at": now,
        "set_by": actor.display_name if actor else "Hệ thống (mặc định)",
        "categories": categories, **body,
    }
    pol.doc_json = json.dumps(doc, ensure_ascii=False)
    pol.signature = sign_policy(doc)
    old_d, new_d = _diff(old_body, body)
    db.add(AuditLog(
        ts=now, parent_id=actor.id if actor else None,
        actor=actor.display_name if actor else "Hệ thống", ip=ip, child_id=child.id, action=action,
        old_value=json.dumps(old_d, ensure_ascii=False), new_value=json.dumps(new_d, ensure_ascii=False)))
    return pol
