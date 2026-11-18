"""Dashboard phụ huynh (web, có đăng nhập). Mọi thao tác ghi đều kiểm tra CSRF và quyền sở hữu."""
import csv
import hmac
import io
import json
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import config
from .db import get_db
from .hub import command_dict, create_command, hub
from .models import (CATEGORIES, CATEGORY_LABELS, AuditLog, Child, ChildRequest, Command, DailyUsage,
                     Device, DomainCategory, EnrollCode, Event, Parent, Policy, WebSession)
from .policy import (APP_GROUP_LABELS, APP_GROUPS, PERMANENT_EXEMPT, current_body, current_policy,
                     default_body, norm_domain, publish_policy)
from .report import (ACTION_LABELS, audit_rows, build_report, day_start_ts, fmt_ts, local_date,
                     status_of, wipe_child_data)
from .security import (decrypt_field, encrypt_field, hash_password, new_secret_token, sha256_hex,
                       verify_password)
from .tls import cert_fingerprint

router = APIRouter()
templates = Jinja2Templates(directory=str(config.ROOT_DIR / "dashboard" / "templates"))
templates.env.filters["ts"] = fmt_ts
templates.env.globals.update(CATEGORY_LABELS=CATEGORY_LABELS, APP_GROUP_LABELS=APP_GROUP_LABELS)


_STATIC_DIR = config.ROOT_DIR / "dashboard" / "static"


def asset(path: str) -> str:
    """Đường dẫn /static kèm ?v=<mtime> để trình duyệt tải lại khi file đổi."""
    try:
        v = int((_STATIC_DIR / path).stat().st_mtime)
    except OSError:
        v = 0
    return f"/static/{path}?v={v}"


templates.env.globals["asset"] = asset

SESSION_COOKIE = "ogk_session"
PRE_COOKIE = "ogk_pre"
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # bỏ ký tự dễ nhầm (0/O, 1/I)


@dataclass
class Ctx:
    parent: Parent
    sess: WebSession
    db: Session
    ip: str


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def get_ctx(request: Request, db: Session = Depends(get_db)) -> Ctx:
    """Xác thực phiên từ cookie; phiên được lưu và hủy phía máy chủ."""
    token = request.cookies.get(SESSION_COOKIE)
    sess = db.get(WebSession, sha256_hex(token)) if token else None
    parent = db.get(Parent, sess.parent_id) if sess and sess.expires_at > time.time() else None
    if parent is None or parent.disabled:
        raise HTTPException(303, headers={"Location": "/login"})
    return Ctx(parent, sess, db, client_ip(request))


async def get_ctx_csrf(request: Request, ctx: Ctx = Depends(get_ctx)) -> Ctx:
    """Chống CSRF cho mọi thao tác ghi: token gắn với phiên, so sánh hằng thời gian."""
    form = await request.form()
    token = form.get("csrf_token") or request.headers.get("x-csrf-token") or ""
    if not hmac.compare_digest(str(token), ctx.sess.csrf):
        raise HTTPException(403, "CSRF token không hợp lệ")
    return ctx


def require_admin(ctx: Ctx) -> None:
    if ctx.parent.role != "admin":
        raise HTTPException(403, "Chỉ quản trị viên")


def render(request: Request, name: str, ctx: Ctx | None = None, status: int = 200, **data):
    data.update(parent=ctx.parent if ctx else None, csrf=ctx.sess.csrf if ctx else "",
                msg=request.query_params.get("msg"), err=request.query_params.get("err"))
    resp = templates.TemplateResponse(request, name, data, status_code=status)
    resp.headers["Cache-Control"] = "no-store"
    return resp


def go(url: str, msg: str | None = None, err: str | None = None) -> RedirectResponse:
    sep = "&" if "?" in url else "?"
    if msg:
        url += f"{sep}msg={quote(msg)}"
    elif err:
        url += f"{sep}err={quote(err)}"
    return RedirectResponse(url, status_code=303)


def audit(ctx: Ctx, action: str, child_id: int | None = None, old=None, new=None) -> None:
    ctx.db.add(AuditLog(
        ts=int(time.time()), parent_id=ctx.parent.id, actor=ctx.parent.display_name, ip=ctx.ip,
        child_id=child_id, action=action,
        old_value=json.dumps(old, ensure_ascii=False) if old is not None else "",
        new_value=json.dumps(new, ensure_ascii=False) if new is not None else ""))


# ---------- Kiểm tra quyền sở hữu ngay ở tầng truy vấn (chống IDOR) ----------
def own_child(ctx: Ctx, child_id: int) -> Child:
    child = ctx.db.scalar(select(Child).where(Child.id == child_id, Child.parent_id == ctx.parent.id))
    if child is None:
        raise HTTPException(404, "Không tìm thấy")
    return child


def own_device(ctx: Ctx, device_id: str) -> Device:
    dev = ctx.db.scalar(select(Device).join(Child, Child.id == Device.child_id)
                        .where(Device.id == device_id, Child.parent_id == ctx.parent.id))
    if dev is None:
        raise HTTPException(404, "Không tìm thấy")
    return dev


def own_request(ctx: Ctx, request_id: int) -> ChildRequest:
    req = ctx.db.scalar(select(ChildRequest).join(Child, Child.id == ChildRequest.child_id)
                        .where(ChildRequest.id == request_id, Child.parent_id == ctx.parent.id))
    if req is None:
        raise HTTPException(404, "Không tìm thấy")
    return req


# ---------- Đăng ký / đăng nhập / đăng xuất ----------
def _pre_token_page(request: Request, name: str, status: int = 200, **data):
    pre = request.cookies.get(PRE_COOKIE) or secrets.token_urlsafe(24)
    resp = render(request, name, None, status, pre=pre, **data)
    resp.set_cookie(PRE_COOKIE, pre, httponly=True, secure=config.COOKIE_SECURE, samesite="strict",
                    max_age=3600)
    return resp


async def _check_pre(request: Request) -> dict:
    form = await request.form()
    pre = request.cookies.get(PRE_COOKIE) or ""
    if not pre or not hmac.compare_digest(str(form.get("pre", "")), pre):
        raise HTTPException(403, "Phiên biểu mẫu không hợp lệ, hãy tải lại trang")
    return form


def _start_session(db: Session, parent: Parent, ip: str) -> RedirectResponse:
    token = new_secret_token()
    now = int(time.time())
    db.add(WebSession(id=sha256_hex(token), parent_id=parent.id, csrf=secrets.token_urlsafe(24), ip=ip,
                      created_at=now, expires_at=now + config.SESSION_HOURS * 3600))
    db.commit()
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, secure=config.COOKIE_SECURE, samesite="lax",
                    max_age=config.SESSION_HOURS * 3600, path="/")
    return resp


@router.get("/login")
def login_page(request: Request):
    return _pre_token_page(request, "login.html")


@router.post("/login")
async def login(request: Request, db: Session = Depends(get_db)):
    form = await _check_pre(request)
    email = str(form.get("email", "")).strip().lower()
    password = str(form.get("password", ""))
    now = int(time.time())
    parent = db.scalar(select(Parent).where(Parent.email == email))
    if parent and parent.locked_until > now:
        mins = (parent.locked_until - now) // 60 + 1
        return _pre_token_page(request, "login.html", 429,
                               error=f"Tài khoản tạm khóa do nhập sai nhiều lần. Thử lại sau {mins} phút.")
    ok = verify_password(parent.password_hash if parent else None, password)
    if not ok or parent.disabled:
        if parent:
            parent.failed_logins += 1
            if parent.failed_logins >= config.LOGIN_MAX_FAILS:  # khóa tạm 15 phút sau 5 lần sai
                parent.failed_logins, parent.locked_until = 0, now + config.LOGIN_LOCK_SEC
                db.add(AuditLog(ts=now, parent_id=parent.id, actor=parent.display_name,
                                ip=client_ip(request), action="login_locked"))
            db.commit()
        return _pre_token_page(request, "login.html", 401, error="Email hoặc mật khẩu không đúng.")
    parent.failed_logins = 0
    return _start_session(db, parent, client_ip(request))


@router.get("/register")
def register_page(request: Request):
    return _pre_token_page(request, "register.html")


@router.post("/register")
async def register(request: Request, db: Session = Depends(get_db)):
    form = await _check_pre(request)
    email = str(form.get("email", "")).strip().lower()
    name = str(form.get("display_name", "")).strip()[:60]
    password = str(form.get("password", ""))
    error = None
    if not _EMAIL_RE.match(email) or len(email) > 120:
        error = "Email không hợp lệ."
    elif not name:
        error = "Hãy nhập tên hiển thị (ví dụ: Mẹ Lan)."
    elif len(password) < config.MIN_PASSWORD_LEN:
        error = f"Mật khẩu cần tối thiểu {config.MIN_PASSWORD_LEN} ký tự."
    elif password != str(form.get("password2", "")):
        error = "Hai lần nhập mật khẩu không khớp."
    elif db.scalar(select(Parent).where(Parent.email == email)):
        error = "Email này đã được đăng ký."
    if error:
        return _pre_token_page(request, "register.html", 400, error=error, email=email, display_name=name)
    parent = Parent(email=email, display_name=name, password_hash=hash_password(password),
                    role="parent", created_at=int(time.time()))
    db.add(parent)
    db.flush()
    return _start_session(db, parent, client_ip(request))


@router.post("/logout")
async def logout(ctx: Ctx = Depends(get_ctx_csrf)):
    ctx.db.delete(ctx.sess)  # hủy phiên phía máy chủ
    ctx.db.commit()
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


# ---------- Trang chủ ----------
def _device_view(dev: Device) -> dict:
    st = status_of(dev)
    online = time.time() - dev.last_seen < config.DEVICE_ONLINE_SEC
    return {"id": dev.id, "name": dev.name, "online": online, "last_seen": dev.last_seen,
            "state": st.get("state", "?"), "lock_reason": st.get("lock_reason", ""),
            "policy_version": dev.policy_version_seen, "tray_ok": st.get("tray_ok"),
            "dns_ok": st.get("dns_ok"), "agent_version": st.get("agent_version", "")}


@router.get("/")
def home(request: Request, ctx: Ctx = Depends(get_ctx)):
    db = ctx.db
    today = local_date().isoformat()
    children = []
    for child in db.scalars(select(Child).where(Child.parent_id == ctx.parent.id).order_by(Child.id)):
        body = current_body(db, child.id)
        used = db.scalar(select(func.coalesce(func.sum(DailyUsage.used_sec), 0)).where(
            DailyUsage.child_id == child.id, DailyUsage.day == today)) or 0
        weekend = local_date().weekday() >= 5
        children.append({
            "id": child.id, "name": decrypt_field(child.name_enc), "birth_year": child.birth_year,
            "used_min": round(used / 60),
            "quota_min": body["quota"]["weekend_min" if weekend else "weekday_min"],
            "devices": [_device_view(d) for d in db.scalars(
                select(Device).where(Device.child_id == child.id, Device.revoked == False))],  # noqa: E712
            "pending": db.scalar(select(func.count()).select_from(ChildRequest).where(
                ChildRequest.child_id == child.id, ChildRequest.status == "pending")) or 0,
        })
    return render(request, "home.html", ctx, children=children, year=local_date().year)


@router.post("/children")
async def create_child(request: Request, ctx: Ctx = Depends(get_ctx_csrf)):
    form = await request.form()
    name = str(form.get("name", "")).strip()[:40]
    try:
        birth_year = int(form.get("birth_year", 0))
    except ValueError:
        birth_year = 0
    year = local_date().year
    if not name or not year - 18 <= birth_year <= year - 3:
        return go("/", err="Hãy nhập tên và năm sinh hợp lệ của trẻ.")
    child = Child(parent_id=ctx.parent.id, name_enc=encrypt_field(name), birth_year=birth_year,
                  created_at=int(time.time()))
    ctx.db.add(child)
    ctx.db.flush()
    publish_policy(ctx.db, child, default_body(), ctx.parent, ctx.ip, "child_created")
    ctx.db.commit()
    return go(f"/children/{child.id}?tab=devices", msg="Đã tạo hồ sơ với chính sách mặc định cho trẻ 6–11 tuổi.")


# ---------- Trang chi tiết của một trẻ ----------
TABS = ("report", "time", "apps", "web", "devices", "requests", "audit", "data")


@router.get("/children/{child_id}")
def child_page(child_id: int, request: Request, tab: str = "report", page: int = 1,
               ctx: Ctx = Depends(get_ctx)):
    db = ctx.db
    child = own_child(ctx, child_id)
    tab = tab if tab in TABS else "report"
    pol = current_policy(db, child.id)
    body = json.loads(pol.body_json) if pol else default_body()
    data = {"child": {"id": child.id, "name": decrypt_field(child.name_enc), "birth_year": child.birth_year},
            "tab": tab, "body": body, "policy_version": pol.version if pol else 0,
            "pending": db.scalar(select(func.count()).select_from(ChildRequest).where(
                ChildRequest.child_id == child.id, ChildRequest.status == "pending")) or 0}
    if tab == "report":
        rep = build_report(db, child.id)
        weekend = local_date().weekday() >= 5
        data.update(rep=rep, quota_min=body["quota"]["weekend_min" if weekend else "weekday_min"],
                    max_daily=max([d["minutes"] for d in rep["daily"]] + [1]),
                    max_weekly=max([w["minutes"] for w in rep["weekly"]] + [1]))
    elif tab == "time":
        data.update(groups=APP_GROUPS)
    elif tab == "apps":
        seen = db.execute(select(Event.subject, func.count()).where(
            Event.child_id == child.id, Event.type == "app_start")
            .group_by(Event.subject).order_by(func.count().desc()).limit(30)).all()
        data.update(groups=APP_GROUPS, seen_apps=[s for s, _ in seen])
    elif tab == "web":
        counts = dict(db.execute(select(DomainCategory.category, func.count())
                                 .group_by(DomainCategory.category)).all())
        data.update(categories=CATEGORIES, cat_counts=counts, exempt=PERMANENT_EXEMPT)
    elif tab == "devices":
        devs = db.scalars(select(Device).where(Device.child_id == child.id, Device.revoked == False)  # noqa: E712
                          .order_by(Device.created_at)).all()
        code = db.scalar(select(EnrollCode).where(
            EnrollCode.child_id == child.id, EnrollCode.used_at == 0, EnrollCode.expires_at > time.time())
            .order_by(EnrollCode.created_at.desc()))
        data.update(devices=[_device_view(d) for d in devs], code=code, fingerprint=cert_fingerprint(),
                    setup_available=(config.ROOT_DIR / "dist" / "OGK-Setup.exe").exists(),
                    server_url=str(request.base_url).rstrip("/"),
                    code_minutes=(int(code.expires_at - time.time()) // 60 + 1) if code else 0)
    elif tab == "requests":
        rows = db.scalars(select(ChildRequest).where(ChildRequest.child_id == child.id)
                          .order_by(ChildRequest.id.desc()).limit(50)).all()
        data.update(requests=[{"r": r, "message": decrypt_field(r.message_enc)} for r in rows])
    elif tab == "audit":
        page = max(1, page)
        data.update(audit=audit_rows(db, child.id, limit=30, offset=(page - 1) * 30), page=page)
    elif tab == "data":
        data.update(retention=config.RETENTION_DAYS,
                    n_events=db.scalar(select(func.count()).select_from(Event).where(
                        Event.child_id == child.id)) or 0)
    return render(request, "child.html", ctx, **data)


async def _notify_policy(ctx: Ctx, child_id: int, version: int) -> None:
    await hub.notify_child(ctx.db, child_id, {"type": "policy", "version": version})


@router.post("/children/{child_id}/policy/time")
async def policy_time(child_id: int, request: Request, ctx: Ctx = Depends(get_ctx_csrf)):
    child = own_child(ctx, child_id)
    form = await request.form()
    body = current_body(ctx.db, child.id)
    try:
        body["quota"] = {"weekday_min": int(form.get("weekday_min", 90)),
                         "weekend_min": int(form.get("weekend_min", 120))}
        body["schedule"] = [str(form.get(f"sched_{i}", "")) for i in range(7)]
        body["group_budgets"] = {g: form.get(f"budget_{g}") for g in APP_GROUPS
                                 if str(form.get(f"budget_{g}", "")).strip() != ""}
        pol = publish_policy(ctx.db, child, body, ctx.parent, ctx.ip, "policy_time")
    except ValueError as exc:
        ctx.db.rollback()
        return go(f"/children/{child.id}?tab=time", err=str(exc))
    ctx.db.commit()
    await _notify_policy(ctx, child.id, pol.version)
    return go(f"/children/{child.id}?tab=time", msg=f"Đã lưu. Chính sách phiên bản {pol.version} sẽ có hiệu lực trong 60 giây.")


@router.post("/children/{child_id}/policy/apps")
async def policy_apps(child_id: int, request: Request, ctx: Ctx = Depends(get_ctx_csrf)):
    child = own_child(ctx, child_id)
    form = await request.form()
    body = current_body(ctx.db, child.id)
    op = form.get("op")
    try:
        if op == "add":
            body["apps"]["rules"].append({
                "name": str(form.get("name", "")), "sha256": str(form.get("sha256", "")),
                "action": str(form.get("action", "block")), "group": str(form.get("group", "other")),
                "reason": str(form.get("reason", ""))})
        elif op == "delete":
            idx = int(form.get("index", -1))
            if 0 <= idx < len(body["apps"]["rules"]):
                body["apps"]["rules"].pop(idx)
        elif op == "mode":
            body["apps"]["mode"] = str(form.get("mode", "blocklist"))
        pol = publish_policy(ctx.db, child, body, ctx.parent, ctx.ip, "policy_apps")
    except ValueError as exc:
        ctx.db.rollback()
        return go(f"/children/{child.id}?tab=apps", err=str(exc))
    ctx.db.commit()
    await _notify_policy(ctx, child.id, pol.version)
    return go(f"/children/{child.id}?tab=apps", msg=f"Đã lưu luật ứng dụng (phiên bản {pol.version}).")


def _lines(value) -> list[str]:
    return [x for x in re.split(r"[\s,;]+", str(value or "")) if x]


@router.post("/children/{child_id}/policy/web")
async def policy_web(child_id: int, request: Request, ctx: Ctx = Depends(get_ctx_csrf)):
    child = own_child(ctx, child_id)
    form = await request.form()
    body = current_body(ctx.db, child.id)
    body["domains"] = {
        "block": _lines(form.get("block")), "allow": _lines(form.get("allow")),
        "blocked_categories": form.getlist("blocked_categories"),
        "block_uncategorized": form.get("block_uncategorized") == "1",
    }
    body["school_domains"] = _lines(form.get("school_domains"))
    body["safesearch"] = form.get("safesearch") == "1"
    body["block_doh"] = form.get("block_doh") == "1"
    try:
        pol = publish_policy(ctx.db, child, body, ctx.parent, ctx.ip, "policy_web")
    except ValueError as exc:
        ctx.db.rollback()
        return go(f"/children/{child.id}?tab=web", err=str(exc))
    ctx.db.commit()
    await _notify_policy(ctx, child.id, pol.version)
    return go(f"/children/{child.id}?tab=web", msg=f"Đã lưu luật website (phiên bản {pol.version}).")


# ---------- Thiết bị: ghép đôi, lệnh khẩn, thu hồi ----------
@router.post("/children/{child_id}/enroll-code")
async def new_enroll_code(child_id: int, ctx: Ctx = Depends(get_ctx_csrf)):
    child = own_child(ctx, child_id)
    now = int(time.time())
    code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(8))
    for old in ctx.db.scalars(select(EnrollCode).where(EnrollCode.child_id == child.id, EnrollCode.used_at == 0,
                                                       EnrollCode.expires_at > now)):
        old.expires_at = now - 1  # mỗi lúc chỉ một mã còn hiệu lực cho mỗi trẻ
    ctx.db.add(EnrollCode(code=code, child_id=child.id, parent_id=ctx.parent.id, consent_ip=ctx.ip,
                          created_at=now, expires_at=now + config.ENROLL_CODE_SEC))
    # Điểm ghi nhận sự đồng ý của cha mẹ (Nghị định 13/2023/NĐ-CP)
    audit(ctx, "enroll_code_created", child.id, new={"consent": True, "expires_in_min": 10})
    ctx.db.commit()
    return go(f"/children/{child.id}?tab=devices", msg="Đã tạo mã ghép, có hiệu lực 10 phút.")


@router.post("/devices/{device_id}/command")
async def device_command(device_id: str, request: Request, ctx: Ctx = Depends(get_ctx_csrf)):
    dev = own_device(ctx, device_id)
    form = await request.form()
    ctype = str(form.get("cmd", ""))
    if ctype not in ("lock", "unlock", "add_time"):
        raise HTTPException(400, "Lệnh không hợp lệ")
    payload = {}
    if ctype == "add_time":
        payload["minutes"] = max(5, min(int(form.get("minutes", 15)), 120))
    cmd = create_command(ctx.db, dev.id, ctype, payload)
    audit(ctx, "command_" + ctype, dev.child_id, new={"device": dev.name, **payload})
    ctx.db.commit()
    pushed = await hub.send(dev.id, {"type": "command", "command": command_dict(cmd)})
    note = "đã gửi ngay qua WebSocket" if pushed else "máy đang ngoại tuyến, lệnh sẽ tới ở nhịp tim kế tiếp"
    return go(f"/children/{dev.child_id}?tab=devices", msg=f"Lệnh {ACTION_LABELS['command_' + ctype].lower()}: {note}.")


@router.post("/devices/{device_id}/revoke")
async def device_revoke(device_id: str, ctx: Ctx = Depends(get_ctx_csrf)):
    dev = own_device(ctx, device_id)
    dev.revoked = True  # đưa vào danh sách thu hồi: mọi token của máy này mất hiệu lực
    audit(ctx, "device_revoked", dev.child_id, old={"device": dev.name})
    ctx.db.commit()
    ws = hub.conns.get(dev.id)
    if ws is not None:
        await hub.send(dev.id, {"type": "revoked"})
    return go(f"/children/{dev.child_id}?tab=devices", msg="Đã gỡ thiết bị khỏi tài khoản.")


# ---------- Yêu cầu của trẻ ----------
@router.post("/requests/{request_id}/resolve")
async def resolve_request(request_id: int, request: Request, ctx: Ctx = Depends(get_ctx_csrf)):
    req = own_request(ctx, request_id)
    form = await request.form()
    if req.status != "pending":
        return go(f"/children/{req.child_id}?tab=requests", err="Yêu cầu này đã được trả lời.")
    approve = form.get("decision") == "approve"
    req.status = "approved" if approve else "denied"
    req.note = str(form.get("note", "")).strip()[:300]
    req.resolved_at = int(time.time())
    pushes, policy_version = [], None
    if approve and req.type == "more_time":
        req.minutes = max(5, min(int(form.get("minutes", req.minutes or 15)), 120))
        for dev in ctx.db.scalars(select(Device).where(Device.child_id == req.child_id,
                                                       Device.revoked == False)):  # noqa: E712
            cmd = create_command(ctx.db, dev.id, "add_time", {"minutes": req.minutes, "request_id": req.id})
            pushes.append((dev.id, command_dict(cmd)))
    elif approve and req.type == "unblock" and req.subject:
        child = own_child(ctx, req.child_id)
        body = current_body(ctx.db, child.id)
        dom = norm_domain(req.subject)
        if dom and not req.subject.endswith(".exe"):
            body["domains"]["block"] = [d for d in body["domains"]["block"] if d != dom]
            if dom not in body["domains"]["allow"]:
                body["domains"]["allow"].append(dom)
        else:
            body["apps"]["rules"] = [r for r in body["apps"]["rules"]
                                     if not (r["name"] == req.subject and r["action"] == "block")]
        policy_version = publish_policy(ctx.db, child, body, ctx.parent, ctx.ip, "policy_update").version
    audit(ctx, "request_approved" if approve else "request_denied", req.child_id,
          new={"type": req.type, "subject": req.subject, "minutes": req.minutes, "note": req.note})
    ctx.db.commit()
    for device_id, cmd in pushes:
        await hub.send(device_id, {"type": "command", "command": cmd})
    if policy_version:
        await _notify_policy(ctx, req.child_id, policy_version)
    return go(f"/children/{req.child_id}?tab=requests", msg="Đã trả lời yêu cầu của con.")


# ---------- Xuất báo cáo tuần ra CSV ----------
@router.get("/children/{child_id}/report.csv")
def report_csv(child_id: int, ctx: Ctx = Depends(get_ctx)):
    child = own_child(ctx, child_id)
    since = day_start_ts(local_date()) - 6 * 86400
    rows = ctx.db.execute(
        select(Event.ts, Event.type, Event.subject, Event.duration_sec)
        .where(Event.child_id == child.id, Event.ts >= since).order_by(Event.ts)).all()
    agg: dict[tuple, list] = {}
    for ts, etype, subject, dur in rows:
        key = (local_date(ts).isoformat(), etype, subject)
        item = agg.setdefault(key, [0, 0])
        item[0] += 1
        item[1] += dur or 0
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["ngay", "loai_su_kien", "doi_tuong", "so_lan", "tong_thoi_luong_giay"])
    for (day, etype, subject), (count, dur) in sorted(agg.items()):
        w.writerow([day, etype, subject, count, dur])
    usage = ctx.db.execute(select(DailyUsage.day, func.sum(DailyUsage.used_sec)).where(
        DailyUsage.child_id == child.id, DailyUsage.day >= local_date(since).isoformat())
        .group_by(DailyUsage.day).order_by(DailyUsage.day)).all()
    for day, used in usage:
        w.writerow([day, "tong_thoi_gian_su_dung", "", "", used])
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="bao-cao-tuan-{child.id}-{local_date().isoformat()}.csv"'})


# ---------- Quyền riêng tư: xóa dữ liệu ----------
@router.post("/children/{child_id}/wipe")
async def wipe_child(child_id: int, request: Request, ctx: Ctx = Depends(get_ctx_csrf)):
    child = own_child(ctx, child_id)
    form = await request.form()
    if str(form.get("confirm", "")).strip().upper() != "XOA":
        return go(f"/children/{child.id}?tab=data", err="Hãy gõ XOA để xác nhận.")
    wipe_child_data(ctx.db, child.id)
    pushes = []
    for dev in ctx.db.scalars(select(Device).where(Device.child_id == child.id, Device.revoked == False)):  # noqa: E712
        cmd = create_command(ctx.db, dev.id, "wipe", {}, ttl=30 * 86400)
        pushes.append((dev.id, command_dict(cmd)))
    audit(ctx, "data_wiped", child.id)
    ctx.db.commit()
    for device_id, cmd in pushes:
        await hub.send(device_id, {"type": "command", "command": cmd})
    return go(f"/children/{child.id}?tab=data",
              msg="Đã xóa toàn bộ dữ liệu trên máy chủ; lệnh xóa bộ đệm đã gửi tới các thiết bị.")


@router.post("/children/{child_id}/delete")
async def delete_child(child_id: int, request: Request, ctx: Ctx = Depends(get_ctx_csrf)):
    child = own_child(ctx, child_id)
    form = await request.form()
    if str(form.get("confirm", "")).strip().upper() != "XOA":
        return go(f"/children/{child.id}?tab=data", err="Hãy gõ XOA để xác nhận.")
    db = ctx.db
    wipe_child_data(db, child.id)
    device_ids = list(db.scalars(select(Device.id).where(Device.child_id == child.id)))
    if device_ids:
        db.execute(delete(Command).where(Command.device_id.in_(device_ids)))
    db.execute(delete(Device).where(Device.child_id == child.id))
    db.execute(delete(EnrollCode).where(EnrollCode.child_id == child.id))
    db.execute(delete(Policy).where(Policy.child_id == child.id))
    db.execute(delete(AuditLog).where(AuditLog.child_id == child.id))
    db.delete(child)
    db.commit()
    for device_id in device_ids:
        await hub.send(device_id, {"type": "revoked"})
    return go("/", msg="Đã xóa hồ sơ và toàn bộ dữ liệu của trẻ.")


# ---------- Quản trị viên: chỉ quản lý tài khoản, KHÔNG xem dữ liệu của trẻ ----------
@router.get("/admin")
def admin_page(request: Request, ctx: Ctx = Depends(get_ctx)):
    require_admin(ctx)
    db = ctx.db
    now = time.time()
    parents = [{"p": p, "locked": p.locked_until > now,
                "children": db.scalar(select(func.count()).select_from(Child).where(
                    Child.parent_id == p.id)) or 0}
               for p in db.scalars(select(Parent).order_by(Parent.id))]
    stats = {"devices": db.scalar(select(func.count()).select_from(Device).where(Device.revoked == False)) or 0,  # noqa: E712
             "events": db.scalar(select(func.count()).select_from(Event)) or 0,
             "categories": db.scalar(select(func.count()).select_from(DomainCategory)) or 0}
    return render(request, "admin.html", ctx, parents=parents, stats=stats)


@router.post("/admin/parents/{parent_id}/toggle")
async def admin_toggle(parent_id: int, ctx: Ctx = Depends(get_ctx_csrf)):
    require_admin(ctx)
    target = ctx.db.get(Parent, parent_id)
    if target is None or target.id == ctx.parent.id:
        raise HTTPException(400, "Không thể thao tác trên tài khoản này")
    target.disabled = not target.disabled
    target.locked_until = 0
    if target.disabled:
        ctx.db.execute(delete(WebSession).where(WebSession.parent_id == target.id))
    audit(ctx, "admin_toggle_parent", None, new={"email": target.email, "disabled": target.disabled})
    ctx.db.commit()
    return go("/admin", msg="Đã cập nhật tài khoản.")
