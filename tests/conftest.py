"""Cấu hình pytest: máy chủ dùng CSDL tạm, agent dùng nền tảng giả lập và đồng hồ giả."""
import json
import os
import re
import sys
import tempfile
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_TMP = Path(tempfile.mkdtemp(prefix="ogk-test-"))
os.environ["OGK_DATA_DIR"] = str(_TMP / "server")
os.environ["OGK_ENV_FILE"] = str(_TMP / "server.env")
os.environ["OGK_RATE_LOGIN"] = "100000"
os.environ["OGK_RATE_API"] = "100000"
sys.path.insert(0, str(ROOT / "server"))
sys.path.insert(0, str(ROOT / "agent"))
warnings.filterwarnings("ignore", message=".*httpx.*")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from ogk_agent.appcontrol import ProcInfo  # noqa: E402
from ogk_agent.core import Agent  # noqa: E402
from ogk_server.main import app  # noqa: E402

PASSWORD = "MatKhauThu#2026"
ALL_DAY = ["1" * 48] * 7


@pytest.fixture(scope="session", autouse=True)
def _server():
    with TestClient(app, base_url="https://testserver") as c:  # chạy lifespan: migration + seed phân loại
        yield c


def new_client() -> TestClient:
    return TestClient(app, base_url="https://testserver")


def field(html: str, name: str) -> str:
    return re.search(rf'name="{name}" value="([^"]+)"', html).group(1)


class ParentSession:
    """Một phụ huynh đã đăng nhập dashboard."""
    _n = 0

    def __init__(self, email: str | None = None):
        ParentSession._n += 1
        self.email = email or f"phuhuynh{ParentSession._n}@test.vn"
        self.http = new_client()
        pre = field(self.http.get("/register").text, "pre")
        r = self.http.post("/register", data={"pre": pre, "email": self.email, "display_name": f"Mẹ {ParentSession._n}",
                                              "password": PASSWORD, "password2": PASSWORD}, follow_redirects=False)
        assert r.status_code == 303, r.text
        self.csrf = field(self.http.get("/").text, "csrf_token")

    def post(self, url: str, **data):
        return self.http.post(url, data={"csrf_token": self.csrf, **data}, follow_redirects=False)

    def add_child(self, name: str = "Bé Thử") -> int:
        r = self.post("/children", name=name, birth_year="2017")
        return int(re.search(r"/children/(\d+)", r.headers["location"]).group(1))

    def enroll_code(self, child_id: int) -> str:
        self.post(f"/children/{child_id}/enroll-code")
        return re.search(r'data-copy="([A-Z0-9]{8})"', self.http.get(f"/children/{child_id}?tab=devices").text).group(1)

    def set_time(self, child_id: int, weekday=90, weekend=120, schedule=None, **budgets):
        sched = schedule or ALL_DAY
        data = {"weekday_min": str(weekday), "weekend_min": str(weekend),
                **{f"sched_{i}": sched[i] for i in range(7)}, **{f"budget_{g}": str(v) for g, v in budgets.items()}}
        r = self.post(f"/children/{child_id}/policy/time", **data)
        assert r.status_code == 303 and "err=" not in r.headers["location"], r.headers
        return r


class FakeTime:
    def __init__(self, start: float | None = None):
        import time
        self.wall_now, self.mono_now = (time.time() if start is None else start), 1000.0

    def wall(self) -> float:
        return self.wall_now

    def mono(self) -> float:
        return self.mono_now

    def advance(self, seconds: float) -> None:
        self.wall_now += seconds
        self.mono_now += seconds


class FakePlatform:
    """Thay cho Windows trong kiểm thử: danh sách tiến trình và mã băm do test quyết định."""
    service_mode = False

    def __init__(self):
        self.procs: list[ProcInfo] = []
        self.hashes: dict[str, str] = {}
        self.originals: dict[str, str] = {}
        self.killed: list[str] = []
        self.locks = 0
        self.installed: dict[str, list[str]] = {}

    def system_dirs(self):
        return ("c:\\windows",)

    def processes(self):
        return list(self.procs)

    def proc_name(self, pid):
        return next((p.name for p in self.procs if p.pid == pid), "")

    def kill(self, pid, name):
        self.killed.append(name)
        self.procs = [p for p in self.procs if p.pid != pid]
        return True

    def exe_hash(self, path):
        return self.hashes.get(path, "")

    def original_name(self, path):
        return self.originals.get(path, "")

    def find_exe(self, name):
        return self.installed.get(name, [])

    def user_logged_in(self):
        return True

    def lock_fallback(self):
        self.locks += 1

    def launch_tray(self):
        return True


def enroll_agent(tmp_path, parent: ParentSession, child_id: int, clock: FakeTime | None = None,
                 platform: FakePlatform | None = None) -> Agent:
    """Tạo agent dùng TestClient làm kênh HTTP và ghép với tài khoản phụ huynh."""
    clock = clock or FakeTime()
    agent = Agent(tmp_path / "agent", http=new_client(), wall=clock.wall, mono=clock.mono,
                  platform=platform or FakePlatform(), enable_dns=False)
    agent.fake_time = clock
    agent.client.enroll("https://testserver", parent.enroll_code(child_id), "00", "fp-" + "x" * 30, "PC thử")
    return agent


def run_seconds(agent: Agent, seconds: int, idle: float = 0, locked: bool = False, fg_pid: int = 0) -> None:
    """Mô phỏng Tray UI báo trạng thái mỗi giây trong `seconds` giây."""
    for _ in range(seconds):
        agent.fake_time.advance(1)
        agent.tray_tick({"idle": idle, "locked": locked, "fg_pid": fg_pid, "pid": 1, "icon_ok": True})
        agent.tick()


@pytest.fixture
def parent():
    return ParentSession()


def load_json(text: str) -> dict:
    return json.loads(text) if text else {}
