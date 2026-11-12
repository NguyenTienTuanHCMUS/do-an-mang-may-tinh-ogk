"""Mô hình dữ liệu: 1 phụ huynh : n trẻ : m thiết bị. Thời gian lưu dạng epoch giây (UTC)."""
from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

EVENT_TYPES = (
    "app_start", "app_stop", "domain_query", "blocked_app", "blocked_domain",
    "quota_warning", "locked", "unlock_request", "override_granted",
)
CATEGORIES = ("education", "entertainment", "social", "games", "age_inappropriate", "uncategorized")
CATEGORY_LABELS = {
    "education": "Giáo dục",
    "entertainment": "Giải trí",
    "social": "Mạng xã hội",
    "games": "Trò chơi",
    "age_inappropriate": "Không phù hợp lứa tuổi",
    "uncategorized": "Chưa phân loại",
}


class Parent(Base):
    __tablename__ = "parents"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(120), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(60))
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(12), default="parent")  # parent | admin
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[int] = mapped_column(Integer)


class WebSession(Base):
    """Phiên đăng nhập phía máy chủ; id = SHA-256 của token trong cookie."""
    __tablename__ = "web_sessions"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.id"), index=True)
    csrf: Mapped[str] = mapped_column(String(64))
    ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer)


class Child(Base):
    __tablename__ = "children"
    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.id"), index=True)
    name_enc: Mapped[str] = mapped_column(Text)  # AES-GCM
    birth_year: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[int] = mapped_column(Integer)


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    fingerprint_hash: Mapped[str] = mapped_column(String(64))  # băm bí mật thiết bị
    refresh_hash: Mapped[str] = mapped_column(String(64), default="")
    refresh_expires: Mapped[int] = mapped_column(Integer, default=0)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)  # danh sách thu hồi
    last_seen: Mapped[int] = mapped_column(Integer, default=0)
    policy_version_seen: Mapped[int] = mapped_column(Integer, default=0)
    status_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[int] = mapped_column(Integer)


class EnrollCode(Base):
    """Mã ghép 8 ký tự, hạn 10 phút. Việc tạo mã là điểm ghi nhận sự đồng ý của cha mẹ."""
    __tablename__ = "enroll_codes"
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"))
    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.id"))
    consent_ip: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer)
    used_at: Mapped[int] = mapped_column(Integer, default=0)


class Policy(Base):
    __tablename__ = "policies"
    __table_args__ = (UniqueConstraint("child_id", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    body_json: Mapped[str] = mapped_column(Text)   # phần phụ huynh cấu hình
    doc_json: Mapped[str] = mapped_column(Text)    # tài liệu đầy đủ gửi cho agent
    signature: Mapped[str] = mapped_column(Text)   # chữ ký Ed25519 (base64)
    created_at: Mapped[int] = mapped_column(Integer)


class DomainCategory(Base):
    __tablename__ = "domain_categories"
    domain: Mapped[str] = mapped_column(String(120), primary_key=True)
    category: Mapped[str] = mapped_column(String(24), index=True)


class Event(Base):
    """Lược đồ sự kiện tối thiểu: ts, device_id, child_id, type, subject, duration_sec, policy_id.
    uid chỉ là khóa chống trùng (idempotency key) khi đồng bộ theo lô."""
    __tablename__ = "events"
    __table_args__ = (Index("ix_events_child_ts", "child_id", "ts"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    uid: Mapped[str] = mapped_column(String(64), unique=True)
    ts: Mapped[int] = mapped_column(Integer)
    device_id: Mapped[str] = mapped_column(String(32))
    child_id: Mapped[int] = mapped_column(Integer)
    type: Mapped[str] = mapped_column(String(20))
    subject: Mapped[str] = mapped_column(String(100))
    duration_sec: Mapped[int] = mapped_column(Integer, default=0)
    policy_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class DailyUsage(Base):
    """Tổng thời lượng dùng máy theo ngày (lấy từ nhịp tim) để vẽ biểu đồ và tính quota liên thiết bị."""
    __tablename__ = "daily_usage"
    __table_args__ = (UniqueConstraint("child_id", "device_id", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    child_id: Mapped[int] = mapped_column(Integer, index=True)
    device_id: Mapped[str] = mapped_column(String(32))
    day: Mapped[str] = mapped_column(String(10))  # YYYY-MM-DD theo giờ VN
    used_sec: Mapped[int] = mapped_column(Integer, default=0)
    groups_json: Mapped[str] = mapped_column(Text, default="{}")


class ChildRequest(Base):
    __tablename__ = "child_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    child_id: Mapped[int] = mapped_column(Integer, index=True)
    device_id: Mapped[str] = mapped_column(String(32))
    type: Mapped[str] = mapped_column(String(12))  # more_time | unblock
    subject: Mapped[str] = mapped_column(String(100), default="")
    message_enc: Mapped[str] = mapped_column(Text, default="")  # AES-GCM
    minutes: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending|approved|denied
    note: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[int] = mapped_column(Integer)
    resolved_at: Mapped[int] = mapped_column(Integer, default=0)


class Command(Base):
    __tablename__ = "commands"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(String(32), index=True)
    type: Mapped[str] = mapped_column(String(16))  # lock|unlock|add_time|wipe
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[int] = mapped_column(Integer)
    acked_at: Mapped[int] = mapped_column(Integer, default=0)


class AuditLog(Base):
    """Nhật ký kiểm toán: ai, lúc nào, từ IP nào, giá trị cũ và mới."""
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[int] = mapped_column(Integer, index=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    actor: Mapped[str] = mapped_column(String(80))
    ip: Mapped[str] = mapped_column(String(64), default="")
    child_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(40))
    old_value: Mapped[str] = mapped_column(Text, default="")
    new_value: Mapped[str] = mapped_column(Text, default="")
