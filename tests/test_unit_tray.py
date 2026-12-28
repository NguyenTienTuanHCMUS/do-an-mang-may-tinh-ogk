"""Tray UI phải tiếp tục báo cho dịch vụ khi đồng hồ Windows bị lùi (nếu im lặng, agent sẽ tự dừng)."""
import ctypes
import sys
import threading
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="chỉ có trên Windows")


def test_tick_continues_after_clock_moved_back(monkeypatch):
    import _tkinter

    from ogk_agent import tray

    class TclTime(ctypes.Structure):
        _fields_ = [("sec", ctypes.c_long), ("usec", ctypes.c_long)]

    proc = ctypes.CFUNCTYPE(None, ctypes.POINTER(TclTime), ctypes.c_void_p)
    tcl = ctypes.CDLL(f"tcl{_tkinter.TCL_VERSION.replace('.', '')}t.dll")
    old_get, old_scale, old_data = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    tcl.Tcl_QueryTimeProc(ctypes.byref(old_get), ctypes.byref(old_scale), ctypes.byref(old_data))
    shift = [0]

    def fake_now(out, _):  # đồng hồ riêng của Tcl; không chỉnh giờ của máy
        now = time.time() + shift[0]
        out[0].sec, out[0].usec = int(now), int(now % 1 * 1e6)

    fake_get, fake_scale = proc(fake_now), proc(lambda *_: None)
    ticks = []

    def call(self, method, path, body=None, timeout=3):
        ticks.append(time.monotonic())
        if len(ticks) == 5:
            self.root.quit()

    monkeypatch.setattr(tray.TrayApp, "call", call)
    monkeypatch.setattr(tray.TrayApp, "start_icon", lambda self: None)
    tcl.Tcl_SetTimeProc(fake_get, fake_scale, None)
    app = tray.TrayApp()
    # Lùi giờ GIỮA hai nhịp: nhịp kế tiếp đã được hẹn theo giờ cũ.
    back = threading.Timer(1.7, lambda: shift.__setitem__(0, -3 * 3600))
    app.root.bind("<<GiveUp>>", lambda _: app.root.quit())
    give_up = threading.Timer(8, lambda: app.root.event_generate("<<GiveUp>>"))
    for t in (back, give_up):
        t.start()
    try:
        app.run()
    finally:
        for t in (back, give_up):
            t.cancel()
            t.join()
        app.root.destroy()
        tcl.Tcl_SetTimeProc(old_get, old_scale, old_data)
    assert len(ticks) == 5


def test_tick_continues_while_message_box_is_open(monkeypatch):
    """Hộp "Đã gửi" mở từ trong một nhịp; vòng lặp lồng bên dưới giống vòng lặp của hộp thông báo Windows."""
    import tkinter as tk

    from ogk_agent import tray

    ticks = []
    monkeypatch.setattr(tray.TrayApp, "call", lambda self, *a, **k: ticks.append(time.monotonic()))
    monkeypatch.setattr(tray.TrayApp, "start_icon", lambda self: None)
    app = tray.TrayApp()
    seen = []

    def modal():
        closed = tk.BooleanVar(app.root)
        app.root.after(3500, lambda: closed.set(True))
        app.root.wait_variable(closed)
        seen.append(len(ticks))
        app.root.quit()

    app.queue.put(modal)
    app.run()
    app.root.destroy()
    assert seen[0] >= 2
