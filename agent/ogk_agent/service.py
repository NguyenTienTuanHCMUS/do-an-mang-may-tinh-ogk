"""Dịch vụ Windows 'OGKAgent' (LocalSystem). Tự khởi động cùng Windows; SCM tự khởi động lại khi bị kết thúc.

Dịch vụ hiển thị công khai trong services.msc với tên và mô tả rõ ràng — không ẩn tiến trình, không ẩn dịch vụ.
"""
import logging
import logging.handlers
import sys
from pathlib import Path

import win32event
import win32service
import win32serviceutil

from .paths import AGENT_DIR, data_dir
from .winutil import SERVICE_NAME

DISPLAY_NAME = "OGK Agent - Đồng hành cùng con"
DESCRIPTION = ("Ứng dụng hỗ trợ phụ huynh quản lý thời gian dùng máy của trẻ một cách minh bạch: "
               "luôn hiện biểu tượng ở khay hệ thống, chỉ ghi nhận tên ứng dụng, tên miền và thời lượng.")


def setup_logging(directory: Path, console: bool = False) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.handlers.RotatingFileHandler(
        directory / "agent.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")]
    if console:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
                        handlers=handlers, force=True)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


class OGKService(win32serviceutil.ServiceFramework):
    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = DISPLAY_NAME
    _svc_description_ = DESCRIPTION

    def __init__(self, args):
        super().__init__(args)
        self.stop_event = win32event.CreateEvent(None, 0, 0, None)

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING, waitHint=60000)
        win32event.SetEvent(self.stop_event)

    def SvcDoRun(self):
        from .core import Agent
        from .winutil import WinPlatform
        setup_logging(data_dir())
        agent = Agent(data_dir(), service_mode=True, platform=WinPlatform(True, AGENT_DIR),
                      on_fatal=lambda: win32event.SetEvent(self.stop_event))
        try:
            agent.start()
            win32event.WaitForSingleObject(self.stop_event, win32event.INFINITE)
        except Exception:
            logging.getLogger("ogk.service").exception("Dịch vụ gặp lỗi")
            raise
        finally:
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING, waitHint=60000)
            agent.stop()


def run_as_service() -> None:
    """Điểm vào khi được Service Control Manager khởi chạy."""
    import servicemanager
    servicemanager.Initialize()
    servicemanager.PrepareToHostSingle(OGKService)
    servicemanager.StartServiceCtrlDispatcher()


def install_service(binpath: str) -> None:
    """binpath: dòng lệnh SCM chạy, ví dụ '"C:\\...\\ogk-agent.exe" service' (xem paths.command)."""
    scm = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_ALL_ACCESS)
    try:
        svc = win32service.CreateService(
            scm, SERVICE_NAME, DISPLAY_NAME, win32service.SERVICE_ALL_ACCESS,
            win32service.SERVICE_WIN32_OWN_PROCESS, win32service.SERVICE_AUTO_START,
            win32service.SERVICE_ERROR_NORMAL, binpath, None, 0, None, None, None)
        try:
            win32service.ChangeServiceConfig2(svc, win32service.SERVICE_CONFIG_DESCRIPTION, DESCRIPTION)
            # Service Recovery Options: tự khởi động lại sau 5 giây nếu tiến trình bị kết thúc.
            win32service.ChangeServiceConfig2(svc, win32service.SERVICE_CONFIG_FAILURE_ACTIONS, {
                "ResetPeriod": 86400, "RebootMsg": "", "Command": "",
                "Actions": [(win32service.SC_ACTION_RESTART, 5000)] * 3})
        finally:
            win32service.CloseServiceHandle(svc)
    finally:
        win32service.CloseServiceHandle(scm)


def remove_service() -> None:
    try:
        win32serviceutil.StopService(SERVICE_NAME)
        win32serviceutil.WaitForServiceStatus(SERVICE_NAME, win32service.SERVICE_STOPPED, 90)
    except Exception:
        pass
    try:
        win32serviceutil.RemoveService(SERVICE_NAME)
    except Exception:
        pass


def service_state() -> str:
    try:
        state = win32serviceutil.QueryServiceStatus(SERVICE_NAME)[1]
    except Exception:
        return "chưa cài"
    return {win32service.SERVICE_RUNNING: "đang chạy", win32service.SERVICE_STOPPED: "đã dừng",
            win32service.SERVICE_START_PENDING: "đang khởi động",
            win32service.SERVICE_STOP_PENDING: "đang dừng"}.get(state, str(state))
