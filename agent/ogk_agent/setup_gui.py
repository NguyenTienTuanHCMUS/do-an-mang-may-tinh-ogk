"""Bộ cài có giao diện (OGK-Setup.exe): cài, ghép đôi và gỡ OGK-Agent mà không cần dùng dòng lệnh.

Chạy với quyền Administrator (bản .exe có manifest yêu cầu quyền này nên Windows tự hỏi UAC).
"""
import json
import queue
import re
import shutil
import socket
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from . import __version__
from .paths import AGENT_DIR, AGENT_EXE, FROZEN, SETUP_EXE, command, data_dir, default_install_dir

FONT = "Segoe UI"
BG, INK, MUTED, BRAND, BAD = "#f4f7ff", "#1d2433", "#667085", "#2f6fed", "#d1373f"

NOTICE = ("OGK là công cụ đồng hành, không phải phần mềm theo dõi lén. Chỉ cài trên máy tính của con bạn "
          "và hãy nói cho con biết. Biểu tượng của ứng dụng luôn hiện ở khay hệ thống; ứng dụng chỉ ghi nhận "
          "tên ứng dụng, tên trang web và thời lượng sử dụng — không đọc tin nhắn, không ghi phím, không chụp màn hình.")


def bundled_config() -> dict:
    """Địa chỉ máy chủ và dấu vân tay được đóng sẵn khi build (xem tools/build_exe.py)."""
    base = Path(getattr(sys, "_MEIPASS", AGENT_DIR))
    try:
        return json.loads((base / "setup_config.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


class SetupApp:
    def __init__(self, mode: str):
        from . import installer, service, winutil
        self.installer, self.service, self.winutil = installer, service, winutil
        self.install_dir = default_install_dir() if FROZEN else AGENT_DIR
        self.config = bundled_config()
        self.queue: queue.Queue = queue.Queue()
        self.busy = False
        self.root = tk.Tk()
        self.root.title(f"OGK — Cài đặt cho máy của con (phiên bản {__version__})")
        self.root.geometry("600x640")
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        style = ttk.Style(self.root)
        style.configure("TButton", font=(FONT, 11), padding=6)
        style.configure("Big.TButton", font=(FONT, 12, "bold"), padding=10)
        self.frame = tk.Frame(self.root, bg=BG, padx=22, pady=16)
        self.frame.pack(fill="both", expand=True)
        installed = service.service_state() != "chưa cài"
        if mode == "uninstall":
            self.page_uninstall()
        elif installed:
            self.page_installed()
        else:
            self.page_install()
        self.root.after(100, self.pump)

    # ---------- tiện ích giao diện ----------
    def clear(self) -> None:
        for w in self.frame.winfo_children():
            w.destroy()

    def label(self, text, size=11, bold=False, color=INK, **pack):
        lbl = tk.Label(self.frame, text=text, font=(FONT, size, "bold" if bold else "normal"), bg=BG, fg=color,
                       anchor="w", justify="left", wraplength=550)
        lbl.pack(fill="x", **pack)
        return lbl

    def entry(self, caption: str, value: str = "", show: str = "", mono: bool = False) -> tk.Entry:
        self.label(caption, 10, color=MUTED, pady=(8, 2))
        e = tk.Entry(self.frame, font=("Consolas" if mono else FONT, 11), show=show)
        e.insert(0, value)
        e.pack(fill="x", ipady=4)
        return e

    def log_box(self) -> None:
        self.log_text = tk.Text(self.frame, height=8, font=("Consolas", 9), bg="white", relief="flat", wrap="word")
        self.log_text.pack(fill="both", expand=True, pady=(12, 0))

    def log(self, text: str) -> None:
        self.queue.put(("log", text))

    def pump(self) -> None:
        while True:
            try:
                kind, payload = self.queue.get_nowait()
            except queue.Empty:
                break
            if kind == "log" and hasattr(self, "log_text") and self.log_text.winfo_exists():
                self.log_text.insert("end", payload + "\n")
                self.log_text.see("end")
            elif kind == "call":
                payload()
        self.root.after(100, self.pump)

    def run_task(self, work, on_done) -> None:
        """Chạy việc chậm ở luồng phụ; on_done(lỗi hoặc None) chạy lại ở luồng giao diện."""
        self.busy = True

        def target():
            try:
                work()
                err = None
            except Exception as exc:  # hiển thị cho người dùng thay vì làm sập bộ cài
                err = exc
            self.queue.put(("call", lambda: self._finish(on_done, err)))
        threading.Thread(target=target, daemon=True).start()

    def _finish(self, on_done, err) -> None:
        self.busy = False
        on_done(err)

    def close(self) -> None:
        if self.busy:
            messagebox.showwarning("Đang xử lý", "Vui lòng đợi thao tác hiện tại hoàn tất.", parent=self.root)
            return
        self.root.destroy()

    # ---------- trang cài đặt ----------
    def page_install(self) -> None:
        self.clear()
        self.label("Cài OGK cho máy của con", 17, True, BRAND)
        self.label(NOTICE, 10, color=MUTED, pady=(4, 6))
        self.label("Trên dashboard của phụ huynh: mở hồ sơ của con → tab Thiết bị → Tạo mã ghép, rồi nhập vào đây.",
                   10, pady=(0, 2))
        self.e_server = self.entry("Địa chỉ máy chủ", self.config.get("server", "https://"))
        self.e_code = self.entry("Mã ghép (8 ký tự, hạn 10 phút)", mono=True)
        self.e_pin = self.entry("Dấu vân tay chứng chỉ (SHA-256)", self.config.get("pin", ""), mono=True)
        self.e_name = self.entry("Tên máy hiển thị trên dashboard", socket.gethostname())
        self.consent = tk.BooleanVar(value=False)
        tk.Checkbutton(self.frame, variable=self.consent, bg=BG, font=(FONT, 10), anchor="w", justify="left",
                       wraplength=530, text="Tôi là cha/mẹ hoặc người giám hộ, máy này là máy của con tôi "
                                            "và con đã được thông báo.").pack(fill="x", pady=(10, 0))
        self.btn = ttk.Button(self.frame, text="Cài đặt", style="Big.TButton", command=self.do_install)
        self.btn.pack(pady=(10, 0))
        self.log_box()
        self.e_code.focus_set()

    def do_install(self) -> None:
        server = self.e_server.get().strip().rstrip("/")
        code = self.e_code.get().strip().upper()
        pin = re.sub(r"[\s:]", "", self.e_pin.get()).lower()
        name = self.e_name.get().strip()
        problem = None
        if not self.consent.get():
            problem = "Hãy tick ô xác nhận phía trên."
        elif not re.fullmatch(r"https://[^\s/]+(:\d+)?", server):
            problem = "Địa chỉ máy chủ phải có dạng https://địa-chỉ:8443"
        elif not re.fullmatch(r"[A-Z0-9]{8}", code):
            problem = "Mã ghép gồm đúng 8 ký tự chữ và số."
        elif not re.fullmatch(r"[0-9a-f]{64}", pin):
            problem = "Dấu vân tay gồm 64 ký tự 0-9, a-f (sao chép từ trang ghép thiết bị)."
        if problem:
            messagebox.showwarning("Thiếu thông tin", problem, parent=self.root)
            return
        self.btn.configure(state="disabled")
        inst, d = self.installer, self.install_dir

        def work():
            inst.require_admin()
            inst.stop_running(d, self.log)
            if FROZEN:  # chép ogk-agent.exe (đóng kèm) và chính bộ cài vào Program Files
                d.mkdir(parents=True, exist_ok=True)
                shutil.copy2(Path(sys._MEIPASS) / AGENT_EXE, d / AGENT_EXE)
                if Path(sys.executable).resolve() != (d / SETUP_EXE).resolve():
                    shutil.copy2(sys.executable, d / SETUP_EXE)
                self.log(f"Đã chép chương trình vào {d}")
            self.winutil.secure_data_dir(data_dir())
            self.log("Đang ghép đôi với máy chủ…")
            try:
                result = inst.enroll(server, code, pin, name)
            except Exception as exc:
                raise inst.InstallError(_enroll_error(exc)) from exc
            self.log(f"Ghép đôi thành công (thiết bị {result['device_id'][:8]}…).")
            inst.register(command("service", base=d), command("tray", base=d), self.log)
            if FROZEN:
                inst.register_uninstall_entry(d)

        def done(err):
            if err:
                self.log("LỖI: " + str(err))
                messagebox.showerror("Chưa cài được", str(err), parent=self.root)
                self.btn.configure(state="normal")
                return
            messagebox.showinfo("Hoàn tất", "Đã cài xong. Biểu tượng tròn có số phút còn lại sẽ hiện ở khay hệ thống "
                                            "(góc phải thanh taskbar) trong vài giây.", parent=self.root)
            self.page_installed()

        self.run_task(work, done)

    # ---------- đã cài ----------
    def page_installed(self) -> None:
        self.clear()
        self.label("OGK đã được cài trên máy này", 17, True, BRAND)
        paired = self.installer.is_paired()
        self.label(f"Dịch vụ: {self.service.service_state()}  ·  Ghép đôi: {'rồi' if paired else 'chưa'}",
                   11, pady=(8, 4))
        self.label("Muốn ghép lại với mã mới (ví dụ đổi tài khoản phụ huynh) thì chọn Cài lại. "
                   "Gỡ cài đặt cần mật khẩu tài khoản phụ huynh.", 10, color=MUTED, pady=(0, 14))
        ttk.Button(self.frame, text="Cài lại / ghép lại", command=self.page_install).pack(fill="x", pady=3)
        ttk.Button(self.frame, text="Gỡ cài đặt", command=self.page_uninstall).pack(fill="x", pady=3)
        ttk.Button(self.frame, text="Đóng", command=self.close).pack(fill="x", pady=3)

    # ---------- gỡ cài đặt ----------
    def page_uninstall(self) -> None:
        self.clear()
        self.label("Gỡ OGK khỏi máy này", 17, True, BAD)
        paired = self.installer.is_paired()
        if paired:
            self.label("Nhập mật khẩu tài khoản phụ huynh. Máy chủ sẽ xác nhận và ghi lại việc gỡ cài đặt.",
                       10, pady=(4, 0))
            self.e_pw = self.entry("Mật khẩu phụ huynh", show="•")
            self.offline = tk.BooleanVar(value=False)
            tk.Checkbutton(self.frame, variable=self.offline, bg=BG, font=(FONT, 10), anchor="w", justify="left",
                           wraplength=530, text="Máy chủ không còn hoạt động — gỡ ngoại tuyến bằng quyền Administrator "
                                                "(ghi vào Windows Event Log)").pack(fill="x", pady=(8, 0))
        else:
            self.label("Thiết bị đã được gỡ khỏi tài khoản (hoặc chưa ghép), nên không cần mật khẩu.", 10, pady=(4, 0))
        self.purge = tk.BooleanVar(value=True)
        tk.Checkbutton(self.frame, variable=self.purge, bg=BG, font=(FONT, 10), anchor="w",
                       text="Xóa luôn dữ liệu cục bộ của ứng dụng").pack(fill="x", pady=(4, 0))
        self.btn = ttk.Button(self.frame, text="Gỡ cài đặt", style="Big.TButton", command=self.do_uninstall)
        self.btn.pack(pady=(12, 0))
        self.log_box()

    def do_uninstall(self) -> None:
        password = self.e_pw.get() if hasattr(self, "e_pw") and self.e_pw.winfo_exists() else None
        offline = bool(getattr(self, "offline", tk.BooleanVar(value=False)).get())
        if password is not None and not password and not offline:
            messagebox.showwarning("Thiếu mật khẩu", "Hãy nhập mật khẩu tài khoản phụ huynh.", parent=self.root)
            return
        self.btn.configure(state="disabled")
        purge, d = self.purge.get(), self.install_dir

        def work():
            self.installer.require_admin()
            self.installer.uninstall(password, offline, purge, d, self.log)

        def done(err):
            if err:
                self.log("LỖI: " + str(err))
                messagebox.showerror("Chưa gỡ được", str(err), parent=self.root)
                self.btn.configure(state="normal")
                return
            if FROZEN:
                self.installer.remove_install_dir_later(d)
            messagebox.showinfo("Hoàn tất", "Đã gỡ OGK khỏi máy này. DNS và tường lửa đã được trả về như cũ.",
                                parent=self.root)
            self.root.destroy()

        self.run_task(work, done)

    def run(self) -> None:
        self.root.mainloop()


def _enroll_error(exc: Exception) -> str:
    from .client import PinError
    text = str(exc)
    if isinstance(exc, PinError):
        return "Dấu vân tay chứng chỉ không khớp với máy chủ. Hãy sao chép lại đúng dấu vân tay trên trang ghép."
    if "hết hạn" in text or "không đúng" in text:
        return "Mã ghép không đúng hoặc đã hết hạn. Hãy tạo mã mới trên dashboard."
    if isinstance(exc, (OSError, TimeoutError)) or "connect" in text.lower() or "timed out" in text.lower():
        return ("Không kết nối được máy chủ. Kiểm tra địa chỉ, mạng, và máy chủ đã mở cổng 8443 chưa. "
                f"Chi tiết: {text[:150]}")
    return text[:300]


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    mode = "uninstall" if argv and argv[0].lower() == "uninstall" else "install"
    from . import winutil
    if not winutil.is_admin():
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Cần quyền Administrator",
                             "Hãy chạy bộ cài bằng quyền Administrator (chuột phải → Run as administrator).")
        return 1
    SetupApp(mode).run()
    return 0
