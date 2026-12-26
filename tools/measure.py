"""Công cụ đo cho phụ lục M4 (mỗi phép đo tối thiểu 30 mẫu).

  python tools/measure.py dns --server 127.0.0.1 --port 53      # độ trễ DNS qua agent
  python tools/measure.py dns --server 192.168.1.1 --port 53    # độ trễ DNS không qua agent (upstream)
  python tools/measure.py domains                               # bộ 60 tên miền nghiệm thu, qua cổng 53 thật
  python tools/measure.py agent --seconds 60                    # CPU và RAM (mở PowerShell quyền Administrator)
  python tools/measure.py lan --email <email phụ huynh>         # độ trễ chính sách, lệnh khẩn (chạy trên MÁY CON, Administrator)
"""
import argparse
import csv
import getpass
import json
import os
import re
import sqlite3
import ssl
import statistics
import time
from pathlib import Path

DOMAINS = ["olm.vn", "hoc24.vn", "vi.wikipedia.org", "khanacademy.org", "vnexpress.net", "moet.gov.vn",
           "code.org", "scratch.mit.edu", "tuoitre.vn", "vtv.vn"]


def percentile(values: list[float], p: float) -> float:
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def measure_dns(server: str, port: int, samples: int) -> None:
    from dnslib import DNSRecord
    times, errors = [], 0
    for i in range(samples):
        # thêm nhãn ngẫu nhiên để tránh trúng bộ đệm: đo đường đi đầy đủ tới upstream
        name = DOMAINS[i % len(DOMAINS)] if i % 2 else f"m{int(time.time() * 1000) % 100000}-{i}.example.com"
        start = time.perf_counter()
        try:
            DNSRecord.question(name).send(server, port, timeout=5)
            times.append((time.perf_counter() - start) * 1000)
        except OSError:
            errors += 1
        time.sleep(0.05)
    print(f"DNS {server}:{port} — {len(times)} mẫu, {errors} lỗi")
    if times:
        print(f"  p50 = {percentile(times, 0.5):.1f} ms   p95 = {percentile(times, 0.95):.1f} ms   "
              f"trung bình = {statistics.mean(times):.1f} ms   lớn nhất = {max(times):.1f} ms")


def measure_domains(server: str, port: int) -> None:
    """Hỏi agent từng tên miền của bộ nghiệm thu. Nhóm 'simulated' phải được thêm vào danh sách chặn trước."""
    from dnslib import QTYPE, RCODE, DNSRecord
    path = Path(__file__).resolve().parent.parent / "tests" / "data" / "test_domains.csv"
    wrong, right = [], {"block": 0, "allow": 0}
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        try:
            reply = DNSRecord.parse(DNSRecord.question(row["domain"]).send(server, port, timeout=8))
        except OSError:
            wrong.append(f"{row['domain']}: không trả lời")
            continue
        ips = [str(rr.rdata) for rr in reply.rr if rr.rtype == QTYPE.A]
        # Miền DoH bị chặn bằng NXDOMAIN, các miền khác bằng 127.0.0.1 (NXDOMAIN thật không tính là chặn)
        blocked = reply.header.rcode == RCODE.NXDOMAIN if row["group"] == "doh" else "127.0.0.1" in ips
        if row["expected"] == ("block" if blocked else "allow") and (blocked or ips):
            right[row["expected"]] += 1
        else:
            wrong.append(f"{row['domain']} (cần {row['expected']}): {ips or RCODE.get(reply.header.rcode)}")
    for kind, text in (("block", "Chặn đúng"), ("allow", "Cho qua đúng")):
        print(f"{text}: {right[kind]}/{sum(r['expected'] == kind for r in rows)}")
    print("Sai khác:", *(wrong or ["không có"]), sep="\n  ")


def measure_agent(seconds: int) -> None:
    import psutil
    procs = [p for p in psutil.process_iter(["name", "cmdline"])
             if any(k in " ".join(p.info["cmdline"] or []) for k in ("service_main.py", "ogk_agent", "ogk-agent.exe"))
             and "measure.py" not in " ".join(p.info["cmdline"] or [])]
    if not procs:
        print("Không thấy tiến trình agent đang chạy.")
        return
    for p in procs:
        p.cpu_percent(None)
    cpu, ram = [], []
    for _ in range(seconds):
        time.sleep(1)
        cpu.append(sum(p.cpu_percent(None) for p in procs if p.is_running()))
        ram.append(sum(p.memory_info().rss for p in procs if p.is_running()) / 1e6)
    print(f"Agent ({len(procs)} tiến trình) — {len(cpu)} mẫu, mỗi mẫu 1 giây")
    print(f"  CPU: trung bình {statistics.mean(cpu):.2f}%  p95 {percentile(cpu, 0.95):.2f}%  lớn nhất {max(cpu):.2f}%")
    print(f"  RAM: trung bình {statistics.mean(ram):.1f} MB  lớn nhất {max(ram):.1f} MB")


def measure_lan(email: str, samples: int) -> None:
    """Đo từ lúc gửi yêu cầu lên máy chủ tới lúc agent trên máy này áp dụng xong (cùng một đồng hồ).

    Mỗi lần khóa được mở lại ngay nên Windows không khóa thật (agent chờ 3 giây trước khi khóa).
    """
    import httpx
    data = Path(os.environ.get("OGK_AGENT_DIR") or Path(os.environ["ProgramData"]) / "OGK")
    api = json.loads((data / "public" / "local_api.json").read_text(encoding="utf-8"))
    local = httpx.Client(base_url=f"http://127.0.0.1:{api['port']}", headers={"X-OGK-Token": api["token"]})
    db = sqlite3.connect(data / "agent.sqlite3")
    server, child, device = (json.loads(db.execute("SELECT value FROM kv WHERE key=?", (k,)).fetchone()[0])
                             for k in ("server_url", "child_id", "device_id"))
    db.close()
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # chỉ tin chứng chỉ agent đã ghim lúc ghép đôi
    tls.check_hostname = False
    tls.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    tls.load_verify_locations(cafile=str(data / "server_pinned.crt"))
    web = httpx.Client(base_url=server, verify=tls, timeout=15)

    def hidden(html: str, name: str) -> str:
        return re.search(rf'name="{name}" value="([^"]+)"', html).group(1)

    password = os.environ.get("OGK_PASSWORD") or getpass.getpass("Mật khẩu phụ huynh: ")
    web.post("/login", data={"pre": hidden(web.get("/login").text, "pre"), "email": email, "password": password})
    home = web.get("/")
    if home.status_code != 200:
        raise SystemExit("Đăng nhập không được: kiểm tra email và mật khẩu.")
    csrf = hidden(home.text, "csrf_token")

    def timed(url: str, form: dict, applied) -> float | None:
        start = time.perf_counter()
        if web.post(url, data={"csrf_token": csrf, **form}).status_code != 303:
            raise SystemExit("Máy chủ từ chối: tài khoản này không quản lý máy con đang đo.")
        while time.perf_counter() - start < 65:
            if applied(local.get("/status").json()):
                return (time.perf_counter() - start) * 1000
            time.sleep(0.005)
        return None

    policy, command = [], []
    for _ in range(samples):
        before = local.get("/status").json()["policy_version"]
        # op lạ: máy chủ phát hành lại đúng chính sách cũ với số phiên bản mới, không đổi luật nào
        policy.append(timed(f"/children/{child}/policy/apps", {"op": "measure"},
                            lambda s: s["policy_version"] > before))
        command.append(timed(f"/devices/{device}/command", {"cmd": "lock"}, lambda s: s["lock_reason"] == "parent"))
        timed(f"/devices/{device}/command", {"cmd": "unlock"}, lambda s: s["lock_reason"] != "parent")
        time.sleep(0.5)
    for name, values in (("Chính sách", policy), ("Lệnh khóa", command)):
        ok = [v for v in values if v is not None]
        print(f"{name} qua {server} — {len(ok)} mẫu, {len(values) - len(ok)} lần quá 65 giây")
        if ok:
            print(f"  p50 = {percentile(ok, 0.5):.1f} ms   p95 = {percentile(ok, 0.95):.1f} ms   "
                  f"trung bình = {statistics.mean(ok):.1f} ms   lớn nhất = {max(ok):.1f} ms")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dns")
    d.add_argument("--server", default="127.0.0.1")
    d.add_argument("--port", type=int, default=53)
    d.add_argument("--samples", type=int, default=60)
    t = sub.add_parser("domains")
    t.add_argument("--server", default="127.0.0.1")
    t.add_argument("--port", type=int, default=53)
    a = sub.add_parser("agent")
    a.add_argument("--seconds", type=int, default=60)
    n = sub.add_parser("lan")
    n.add_argument("--email", required=True)
    n.add_argument("--samples", type=int, default=30)
    args = ap.parse_args()
    if args.cmd == "dns":
        measure_dns(args.server, args.port, args.samples)
    elif args.cmd == "domains":
        measure_domains(args.server, args.port)
    elif args.cmd == "agent":
        measure_agent(args.seconds)
    else:
        measure_lan(args.email, args.samples)
