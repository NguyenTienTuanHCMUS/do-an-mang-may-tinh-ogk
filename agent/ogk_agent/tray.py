"""Tray UI — giao diện của trẻ, chạy trong phiên người dùng (quyền user), luôn hiện ở khay hệ thống.

Không có nút Thoát và không có chế độ ẩn. Nếu không hiển thị được biểu tượng, chương trình thoát và
dịch vụ sẽ tự dừng (xem core._tray_watchdog).
"""
import ctypes
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import urllib.request
from tkinter import messagebox, ttk

from PIL import Image, ImageDraw, ImageFont

from . import winutil
from .localapi import ABOUT_TEXT
from .paths import data_dir

FONT = "Segoe UI"
BG, INK, MUTED, BRAND, GOOD, WARN, BAD = "#f4f7ff", "#1d2433", "#667085", "#2f6fed", "#1a9a5b", "#e08a00", "#d1373f"
GROUP_TEXT = {"education": "Học tập", "entertainment": "Giải trí", "social": "Mạng xã hội",
              "games": "Trò chơi", "other": "Khác"}
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))  # không đi qua proxy hệ thống


def fmt_minutes(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes >= 60:
        return f"{minutes // 60} giờ {minutes % 60} phút"
    return f"{minutes} phút"


class TrayApp:
    def __init__(self):
        self.api_file = data_dir() / "public" / "local_api.json"
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("OGK")
        self.queue: queue.Queue = queue.Queue()
        self.status: dict = {}
        self.since = 0
        self.icon = None
        self.icon_ok = False
        self._icon_key = None
        self.windows: dict[str, tk.Toplevel] = {}
        self.toasts: list[tk.Toplevel] = []
        self.overlay: tk.Toplevel | None = None
        self.banner: tk.Toplevel | None = None
        self._lock_cooldown = 0
        self._greeted = False
        self._tick_due = False
        style = ttk.Style(self.root)
        style.configure("TButton", font=(FONT, 11), padding=6)
        style.configure("Big.TButton", font=(FONT, 12, "bold"), padding=10)

    # ---------- gọi API cục bộ của dịch vụ ----------
    def call(self, method: str, path: str, body: dict | None = None, timeout: float = 3):
        try:
            info = json.loads(self.api_file.read_text(encoding="utf-8"))
            req = urllib.request.Request(
                f"http://127.0.0.1:{info['port']}{path}", method=method,
                data=json.dumps(body).encode() if body is not None else None,
                headers={"X-OGK-Token": info["token"], "Content-Type": "application/json"})
            with _opener.open(req, timeout=timeout) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            try:
                return json.loads(exc.read())
            except Exception:
                return None
        except Exception:
            return None

    def run_async(self, work, done) -> None:
        """Chạy việc chậm (gọi máy chủ) ở luồng phụ, trả kết quả về luồng giao diện."""
        threading.Thread(target=lambda: self.queue.put(lambda r=work(): done(r)), daemon=True).start()

    # ---------- biểu tượng khay ----------
    def _icon_image(self, color: str, text: str) -> Image.Image:
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.ellipse((2, 2, 62, 62), fill=color)
        try:
            font = ImageFont.truetype("segoeuib.ttf", 30 if len(text) <= 2 else 22)
        except OSError:
            font = ImageFont.load_default()
        box = d.textbbox((0, 0), text, font=font)
        d.text(((64 - (box[2] - box[0])) / 2 - box[0], (64 - (box[3] - box[1])) / 2 - box[1]), text,
               fill="white", font=font)
        return img

    def start_icon(self) -> None:
        import pystray
        post = lambda fn: (lambda *_: self.queue.put(fn))  # noqa: E731 — callback chạy ở luồng của pystray
        menu = pystray.Menu(
            pystray.MenuItem("Còn bao nhiêu thời gian?", post(self.show_status), default=True),
            pystray.MenuItem("Hôm nay em đã dùng gì", post(self.show_today)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Xin thêm giờ", post(self.ask_more_time)),
            pystray.MenuItem("Em nghĩ trang này bị chặn nhầm", post(lambda: self.report_wrong_block(""))),
            pystray.MenuItem("Các yêu cầu em đã gửi", post(self.show_requests)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Ứng dụng này ghi nhận gì về em", post(self.show_about)),
            pystray.MenuItem("Ba mẹ đã đổi luật gì", post(self.show_audit)),
        )
        self.icon = pystray.Icon("ogk", self._icon_image(MUTED, "…"), "OGK — đang khởi động", menu)
        self.icon.run_detached()
        self.icon_ok = True

    def update_icon(self) -> None:
        st = self.status
        if not st:
            key = (MUTED, "…", "OGK — đang chờ dịch vụ")
        elif not st.get("paired"):
            key = (MUTED, "?", "OGK — chưa ghép với tài khoản của ba mẹ")
        elif st["state"] == "locked":
            key = (BAD, "0", "OGK — đang trong giờ khóa máy")
        else:
            minutes = st["remaining_sec"] // 60
            color = GOOD if minutes > 10 else WARN if minutes > 1 else BAD
            key = (color, str(minutes) if minutes < 100 else "99+", f"OGK — còn {fmt_minutes(st['remaining_sec'])}")
        if key != self._icon_key and self.icon is not None:
            self._icon_key = key
            self.icon.icon = self._icon_image(key[0], key[1])
            self.icon.title = key[2]

    # ---------- vòng lặp mỗi giây ----------
    def tick(self) -> None:
        self._tick_due = False
        while True:
            try:
                self.queue.get_nowait()()
            except queue.Empty:
                break
            except Exception as exc:  # không để một cửa sổ lỗi làm dừng Tray UI
                print("Lỗi giao diện:", exc, file=sys.stderr)
        st = self.call("POST", "/tick", {
            "idle": winutil.idle_seconds(), "locked": winutil.desktop_locked(),
            "fg_pid": winutil.foreground_pid(), "pid": os.getpid(), "icon_ok": self.icon_ok,
            "since": self.since}, timeout=2)
        self.status = st or {}
        if st:
            if not self._greeted and self.icon_ok:
                self._greeted = True
                self.icon.notify("Ứng dụng đồng hành OGK đang chạy. Bấm vào biểu tượng này để xem ứng dụng "
                                 "ghi nhận gì về em.", "Chào em!")
            for n in st.get("notices", []):
                self.since = max(self.since, n["id"])
                if n["kind"] != "grace":
                    self.toast(n)
            self.apply_state(st)
        self.update_icon()
        self.refresh_status_window()

    def apply_state(self, st: dict) -> None:
        if st["state"] == "grace":
            self.show_banner(st["grace_left"])
        elif self.banner is not None:
            self.banner.destroy()
            self.banner = None
        if st["state"] == "locked":
            self.show_overlay(st)
            self._lock_cooldown = max(0, self._lock_cooldown - 1)
            if st.get("do_lock") and not st.get("dry_lock") and self._lock_cooldown == 0:
                self._lock_cooldown = 5
                winutil.lock_workstation()
        elif self.overlay is not None:
            self.overlay.destroy()
            self.overlay = None

    # ---------- thông báo và màn hình khóa có giải thích ----------
    def toast(self, n: dict) -> None:
        win = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        colors = {"blocked_app": BAD, "blocked_domain": BAD, "warning": WARN, "info": GOOD}
        frame = tk.Frame(win, bg="white", highlightbackground=colors.get(n["kind"], BRAND), highlightthickness=3)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=n["title"], font=(FONT, 12, "bold"), bg="white", fg=INK, anchor="w",
                 wraplength=340, justify="left").pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(frame, text=n["text"], font=(FONT, 10), bg="white", fg=INK, anchor="w",
                 wraplength=340, justify="left").pack(fill="x", padx=12, pady=(0, 8))
        row = tk.Frame(frame, bg="white")
        row.pack(fill="x", padx=12, pady=(0, 10))
        if n["kind"] in ("blocked_app", "blocked_domain"):
            ttk.Button(row, text="Em nghĩ bị chặn nhầm",
                       command=lambda: (close(), self.report_wrong_block(n.get("subject", "")))).pack(side="left")
        ttk.Button(row, text="Đã hiểu", command=lambda: close()).pack(side="right")

        def close():
            if win in self.toasts:
                self.toasts.remove(win)
            win.destroy()

        win.update_idletasks()
        w, h = 370, win.winfo_reqheight()
        x = self.root.winfo_screenwidth() - w - 16
        y = self.root.winfo_screenheight() - 60 - (h + 8) * (len(self.toasts) % 4 + 1)
        win.geometry(f"{w}x{h}+{x}+{y}")
        self.toasts.append(win)
        win.after(12000, lambda: win.winfo_exists() and close())

    def show_banner(self, seconds_left: int) -> None:
        if self.banner is None:
            self.banner = tk.Toplevel(self.root)
            self.banner.overrideredirect(True)
            self.banner.attributes("-topmost", True)
            self.banner.configure(bg=WARN)
            self.banner_label = tk.Label(self.banner, font=(FONT, 16, "bold"), bg=WARN, fg="white", padx=24, pady=12)
            self.banner_label.pack()
        self.banner_label.configure(text=f"⏰ Hết giờ rồi! Em còn {seconds_left} giây để lưu bài.")
        self.banner.update_idletasks()
        w = self.banner.winfo_reqwidth()
        self.banner.geometry(f"+{(self.root.winfo_screenwidth() - w) // 2}+24")

    def show_overlay(self, st: dict) -> None:
        """Trước khi khóa luôn nói rõ lý do và ai đặt luật (NT4)."""
        if self.overlay is not None and self.overlay.winfo_exists():
            return
        win = self.overlay = tk.Toplevel(self.root)
        win.attributes("-fullscreen", True)
        win.attributes("-topmost", True)
        win.configure(bg="#1d2b53")
        win.protocol("WM_DELETE_WINDOW", lambda: None)
        box = tk.Frame(win, bg="#1d2b53")
        box.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(box, text="🧭", font=(FONT, 60), bg="#1d2b53", fg="white").pack()
        tk.Label(box, text="Đến giờ nghỉ máy rồi", font=(FONT, 30, "bold"), bg="#1d2b53", fg="white").pack(pady=8)
        tk.Label(box, text=st.get("lock_text", ""), font=(FONT, 16), bg="#1d2b53", fg="white",
                 wraplength=700).pack(pady=4)
        tk.Label(box, text=f"Luật này do {st.get('set_by', 'ba mẹ')} đặt. Máy sẽ về màn hình khóa sau vài giây.",
                 font=(FONT, 13), bg="#1d2b53", fg="#c9d4f5", wraplength=700).pack(pady=4)
        row = tk.Frame(box, bg="#1d2b53")
        row.pack(pady=24)
        ttk.Button(row, text="Xin thêm giờ", style="Big.TButton", command=self.ask_more_time).pack(side="left", padx=8)
        ttk.Button(row, text="Xem ba mẹ đã đặt luật gì", style="Big.TButton",
                   command=self.show_audit).pack(side="left", padx=8)
        if st.get("dry_lock"):
            ttk.Button(row, text="Đóng (chế độ chạy thử, không khóa thật)", command=win.withdraw).pack(side="left", padx=8)
        tk.Label(box, text="Cần giúp đỡ khẩn cấp? Em luôn có thể gọi 111 (bảo vệ trẻ em), 113, 114, 115.",
                 font=(FONT, 11), bg="#1d2b53", fg="#c9d4f5").pack(pady=8)

    # ---------- cửa sổ ----------
    def window(self, key: str, title: str, size: str = "520x560") -> tk.Frame | None:
        old = self.windows.get(key)
        if old is not None and old.winfo_exists():
            old.destroy()
        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry(size)
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        win.after(300, lambda: win.winfo_exists() and win.attributes("-topmost", False))
        self.windows[key] = win
        frame = tk.Frame(win, bg=BG, padx=18, pady=14)
        frame.pack(fill="both", expand=True)
        return frame

    @staticmethod
    def label(parent, text, size=11, bold=False, color=INK, **pack):
        lbl = tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"), bg=parent["bg"],
                       fg=color, anchor="w", justify="left", wraplength=470)
        lbl.pack(fill="x", **pack)
        return lbl

    def show_status(self) -> None:
        f = self.window("status", "OGK — Thời gian của em", "440x470")
        self.status_big = self.label(f, "", 26, True, BRAND)
        self.status_sub = self.label(f, "", 11, color=MUTED)
        self.status_bar = ttk.Progressbar(f, maximum=100)
        self.status_bar.pack(fill="x", pady=10)
        self.status_groups = self.label(f, "", 10, color=MUTED)
        for text, cmd in (("⏰ Xin thêm giờ", self.ask_more_time), ("📊 Hôm nay em đã dùng gì", self.show_today),
                          ("🙋 Em nghĩ trang này bị chặn nhầm", lambda: self.report_wrong_block("")),
                          ("🔎 Ứng dụng này ghi nhận gì về em", self.show_about),
                          ("📜 Ba mẹ đã đổi luật gì", self.show_audit)):
            ttk.Button(f, text=text, command=cmd).pack(fill="x", pady=3)
        self.refresh_status_window()

    def refresh_status_window(self) -> None:
        win = self.windows.get("status")
        if win is None or not win.winfo_exists():
            return
        st = self.status
        if not st:
            self.status_big.configure(text="Đang chờ dịch vụ…")
            return
        if not st.get("paired"):
            self.status_big.configure(text="Chưa ghép đôi")
            self.status_sub.configure(text="Máy này chưa được ghép với tài khoản của ba mẹ.")
            return
        if st["state"] == "locked":
            self.status_big.configure(text="Đang giờ nghỉ máy", fg=BAD)
            self.status_sub.configure(text=f"{st['lock_text']} Luật do {st['set_by']} đặt.")
        else:
            self.status_big.configure(text=f"Còn {fmt_minutes(st['remaining_sec'])}", fg=BRAND)
            self.status_sub.configure(
                text=f"Hôm nay em đã dùng {fmt_minutes(st['used_sec'])} trên {fmt_minutes(st['quota_sec'])}. "
                     + ("" if st.get("server_ok") else "Đang ngoại tuyến, luật cũ vẫn áp dụng."))
        self.status_bar["value"] = min(100, st["used_sec"] * 100 / max(1, st["quota_sec"]))
        groups = [f"{GROUP_TEXT.get(g['group'], g['group'])}: {g['used_min']}/{g['budget_min']} phút"
                  for g in st.get("groups", [])]
        self.status_groups.configure(text=("Theo nhóm — " + " · ".join(groups)) if groups else "")

    def show_about(self) -> None:
        f = self.window("about", ABOUT_TEXT["title"], "560x640")
        self.label(f, ABOUT_TEXT["title"], 16, True, BRAND, pady=(0, 6))
        for title, key, color in (("✅ Ứng dụng CÓ ghi nhận", "collects", INK), ("🚫 Ứng dụng KHÔNG BAO GIỜ làm", "never", BAD),
                                  ("💬 Quyền của em", "rights", GOOD)):
            self.label(f, title, 12, True, color, pady=(10, 2))
            for line in ABOUT_TEXT[key]:
                self.label(f, "•  " + line, 11)

    def show_today(self) -> None:
        f = self.window("today", "Hôm nay em đã dùng gì", "560x680")
        self.label(f, "Hôm nay em đã dùng gì", 16, True, BRAND)
        wait = self.label(f, "Đang tải…", 11, color=MUTED)

        def done(rep):
            if not f.winfo_exists():
                return
            wait.destroy()
            if not rep:
                self.label(f, "Chưa lấy được dữ liệu từ dịch vụ.", 11, color=BAD)
                return
            self.label(f, f"🕒 Em đã dùng máy {rep['used_min']} phút, hôm nay được dùng {rep['quota_min']} phút.", 12, True)
            if not rep.get("online"):
                self.label(f, "Đang ngoại tuyến nên chưa xem được biểu đồ. Đây là số liệu trên máy này.", 10, color=MUTED)
                return
            self.label(f, "7 ngày gần đây (phút)", 11, True, pady=(10, 0))
            canvas = tk.Canvas(f, height=130, bg="white", highlightthickness=0)
            canvas.pack(fill="x", pady=4)
            top = max([d["minutes"] for d in rep["daily"]] + [1])
            for i, d in enumerate(rep["daily"]):
                x = 20 + i * 70
                h = int(80 * d["minutes"] / top)
                canvas.create_rectangle(x, 100 - h, x + 40, 100, fill=BRAND, width=0)
                canvas.create_text(x + 20, 92 - h, text=str(d["minutes"]), font=(FONT, 9))
                canvas.create_text(x + 20, 114, text=d["label"], font=(FONT, 8), fill=MUTED)
            self.label(f, "🧩 Ứng dụng em dùng nhiều nhất", 11, True, pady=(8, 0))
            self.label(f, "\n".join(f"{i + 1}. {a['name']} — {a['minutes']} phút" for i, a in
                                    enumerate(rep["top_apps"][:5])) or "Chưa có.", 10)
            self.label(f, "🌐 Trang web em vào nhiều nhất", 11, True, pady=(8, 0))
            self.label(f, "\n".join(f"{i + 1}. {a['name']} — {a['count']} lượt" for i, a in
                                    enumerate(rep["top_domains"][:5])) or "Chưa có.", 10)
            self.label(f, f"🚫 Hôm nay có {rep['blocked_today']} lần bị chặn ({rep['blocked_week']} lần trong tuần).",
                       11, True, pady=(8, 0))
            self.label(f, "Ba mẹ cũng nhìn thấy đúng những con số này, không hơn.", 10, color=MUTED, pady=(8, 0))

        self.run_async(lambda: self.call("GET", "/today", timeout=12), done)

    def _list_window(self, key, title, path, render) -> None:
        f = self.window(key, title, "600x560")
        self.label(f, title, 16, True, BRAND)
        text = tk.Text(f, font=(FONT, 10), bg="white", wrap="word", relief="flat", padx=10, pady=10)
        text.pack(fill="both", expand=True, pady=8)
        text.insert("end", "Đang tải…")

        def done(data):
            if not text.winfo_exists():
                return
            text.delete("1.0", "end")
            text.insert("end", render(data) if data and "error" not in data
                        else (data or {}).get("error", "Chưa lấy được dữ liệu."))
            text.configure(state="disabled")

        self.run_async(lambda: self.call("GET", path, timeout=12), done)

    def show_audit(self) -> None:
        def render(data):
            rows = data.get("audit", [])
            if not rows:
                return "Ba mẹ chưa đổi luật nào."
            return "\n\n".join(
                f"{r['when']} — {r['actor']}\n   {r['action_label']}"
                + (f"\n   Trước: {r['old']}" if r["old"] not in ("", "{}") else "")
                + (f"\n   Sau:   {r['new']}" if r["new"] not in ("", "{}") else "") for r in rows)
        self._list_window("audit", "Ba mẹ đã đổi luật gì", "/audit", render)

    def show_requests(self) -> None:
        labels = {"pending": "⏳ Đang chờ ba mẹ trả lời", "approved": "✅ Ba mẹ đồng ý", "denied": "❌ Ba mẹ chưa đồng ý"}

        def render(data):
            rows = data.get("requests", [])
            if not rows:
                return "Em chưa gửi yêu cầu nào."
            return "\n\n".join(
                f"{r['created']} — " + (f"Xin thêm {r['minutes']} phút" if r["type"] == "more_time"
                                        else f"Bị chặn nhầm: {r['subject']}")
                + f"\n   {labels.get(r['status'], r['status'])}"
                + (f" — ba mẹ nhắn: “{r['note']}”" if r["note"] else "") for r in rows)
        self._list_window("requests", "Các yêu cầu em đã gửi", "/requests", render)

    def _send_request(self, win_key: str, body: dict) -> None:
        def done(resp):
            if resp and "id" in resp:
                messagebox.showinfo("Đã gửi", "Yêu cầu của em đã được gửi cho ba mẹ. Em xem câu trả lời ở mục "
                                              "“Các yêu cầu em đã gửi”.", parent=self.root)
                win = self.windows.get(win_key)
                if win is not None and win.winfo_exists():
                    win.destroy()
            else:
                messagebox.showwarning("Chưa gửi được", (resp or {}).get(
                    "error", "Chưa kết nối được tới máy chủ của ba mẹ. Em thử lại sau nhé."), parent=self.root)
        self.run_async(lambda: self.call("POST", "/request", body, timeout=12), done)

    def ask_more_time(self) -> None:
        f = self.window("more", "Xin thêm giờ", "440x360")
        self.label(f, "Xin thêm giờ", 16, True, BRAND)
        self.label(f, "Em muốn xin thêm bao nhiêu phút?", 11, pady=(8, 2))
        minutes = tk.IntVar(value=15)
        row = tk.Frame(f, bg=BG)
        row.pack(fill="x")
        for m in (15, 30, 60):
            tk.Radiobutton(row, text=f"{m} phút", variable=minutes, value=m, bg=BG, font=(FONT, 11)).pack(side="left", padx=6)
        self.label(f, "Em muốn nói gì với ba mẹ? (ví dụ: con cần làm xong bài Toán)", 11, pady=(12, 2))
        entry = tk.Text(f, height=4, font=(FONT, 11), wrap="word")
        entry.pack(fill="x")
        ttk.Button(f, text="Gửi cho ba mẹ", style="Big.TButton", command=lambda: self._send_request("more", {
            "type": "more_time", "minutes": minutes.get(), "message": entry.get("1.0", "end").strip()})).pack(pady=14)
        if self.overlay is not None and self.overlay.winfo_exists():
            self.windows["more"].lift(self.overlay)

    def report_wrong_block(self, subject: str) -> None:
        f = self.window("wrong", "Em nghĩ trang này bị chặn nhầm", "460x380")
        self.label(f, "Em nghĩ bị chặn nhầm", 16, True, BRAND)
        self.label(f, "Tên trang web hoặc ứng dụng (ví dụ: olm.vn)", 11, pady=(8, 2))
        name = tk.Entry(f, font=(FONT, 12))
        name.insert(0, subject)
        name.pack(fill="x")
        self.label(f, "Vì sao em cần dùng nó?", 11, pady=(12, 2))
        entry = tk.Text(f, height=4, font=(FONT, 11), wrap="word")
        entry.pack(fill="x")

        def send():
            if not name.get().strip():
                messagebox.showwarning("Thiếu tên", "Em hãy ghi tên trang web hoặc ứng dụng nhé.", parent=self.root)
                return
            self._send_request("wrong", {"type": "unblock", "subject": name.get().strip(),
                                         "message": entry.get("1.0", "end").strip()})
        ttk.Button(f, text="Gửi cho ba mẹ", style="Big.TButton", command=send).pack(pady=14)

    def run(self) -> int:
        try:
            self.start_icon()
        except Exception as exc:
            # Không hiển thị được biểu tượng thì không chạy lén: báo cho dịch vụ rồi thoát.
            print("Không hiển thị được biểu tượng khay:", exc, file=sys.stderr)
            self.call("POST", "/tick", {"icon_ok": False, "pid": os.getpid()})
            return 3
        self.root.bind("<<Tick>>", lambda _: self.tick())
        threading.Thread(target=self._beat, daemon=True).start()
        self.root.mainloop()
        return 0

    def _beat(self) -> None:
        """Nhịp mỗi giây. Không dùng root.after: Tcl hẹn theo giờ Windows nên lùi giờ là Tray UI đứng im,
        dịch vụ tưởng biểu tượng đã mất và tự dừng."""
        while True:
            time.sleep(1)
            if self._tick_due:  # nhịp trước chưa chạy: không dồn thêm
                continue
            self._tick_due = True
            try:
                # when="tail": không chờ xử lý xong, nên hộp thông báo đang mở cũng không chặn nhịp sau.
                self.root.event_generate("<<Tick>>", when="tail")
            except (RuntimeError, tk.TclError):  # cửa sổ chính chưa sẵn sàng hoặc đã đóng
                self._tick_due = False


def main() -> int:
    # Chỉ một Tray UI cho mỗi phiên người dùng.
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW(None, False, "Local\\OGK-Tray-UI")
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        return 0
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    return TrayApp().run()


if __name__ == "__main__":
    sys.exit(main())
