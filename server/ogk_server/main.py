"""Ứng dụng FastAPI: ghép các router, rate limit theo IP, header bảo mật, tác vụ xóa dữ liệu quá hạn."""
import asyncio
import contextlib
import logging

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__, api, config, web
from .db import SessionLocal
from .migrate import run_migrations
from .report import purge_old_data
from .security import rate_limiter

log = logging.getLogger("ogk.server")
_LOGIN_PATHS = {"/login", "/register", "/api/enroll", "/api/token/refresh", "/api/device/uninstall"}


async def _retention_loop():
    """Tác vụ tự động xóa dữ liệu quá 90 ngày: chạy khi khởi động và mỗi 6 giờ."""
    while True:
        try:
            with SessionLocal() as db:
                removed = purge_old_data(db)
            if any(removed.values()):
                log.info("Đã xóa dữ liệu quá hạn: %s", removed)
        except Exception:
            log.exception("Lỗi tác vụ xóa dữ liệu quá hạn")
        await asyncio.sleep(6 * 3600)


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI):
    run_migrations()
    task = asyncio.create_task(_retention_loop())
    yield
    task.cancel()


app = FastAPI(title="OGK-Server", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    ip = request.client.host if request.client else "?"
    sensitive = request.method == "POST" and request.url.path in _LOGIN_PATHS
    limit = config.RATE_LOGIN_PER_MIN if sensitive else config.RATE_API_PER_MIN
    if not rate_limiter.allow(f"{ip}:{'auth' if sensitive else 'all'}", limit):
        return JSONResponse({"detail": "Quá nhiều yêu cầu, vui lòng thử lại sau một phút."}, status_code=429)
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'")
    if config.COOKIE_SECURE:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


@app.get("/healthz")
def healthz():
    return {"ok": True, "version": __version__}


SETUP_FILE = config.ROOT_DIR / "dist" / "OGK-Setup.exe"


@app.get("/download/OGK-Setup.exe")
def download_setup():
    """Bộ cài cho máy của trẻ (tạo bằng tools/build_exe.py). Không chứa bí mật nên tải không cần đăng nhập."""
    if not SETUP_FILE.exists():
        return JSONResponse({"detail": "Chưa có bộ cài. Chạy tools/build_exe.py trên máy chủ."}, status_code=404)
    return FileResponse(SETUP_FILE, media_type="application/vnd.microsoft.portable-executable",
                        filename="OGK-Setup.exe")


app.mount("/static", StaticFiles(directory=str(config.ROOT_DIR / "dashboard" / "static")), name="static")
app.include_router(api.router)
app.include_router(web.router)
