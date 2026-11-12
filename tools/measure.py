"""Công cụ đo cho phụ lục M4 (mỗi phép đo tối thiểu 30 mẫu).

  python tools/measure.py dns --server 127.0.0.1 --port 53      # độ trễ DNS qua agent
  python tools/measure.py dns --server 192.168.1.1 --port 53    # độ trễ DNS không qua agent (upstream)
  python tools/measure.py agent --seconds 60                    # CPU và RAM của tiến trình agent
"""
import argparse
import statistics
import time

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


def measure_agent(seconds: int) -> None:
    import psutil
    procs = [p for p in psutil.process_iter(["name", "cmdline"])
             if any(k in " ".join(p.info["cmdline"] or []) for k in ("service_main.py", "ogk_agent"))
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


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dns")
    d.add_argument("--server", default="127.0.0.1")
    d.add_argument("--port", type=int, default=53)
    d.add_argument("--samples", type=int, default=60)
    a = sub.add_parser("agent")
    a.add_argument("--seconds", type=int, default=60)
    args = ap.parse_args()
    measure_dns(args.server, args.port, args.samples) if args.cmd == "dns" else measure_agent(args.seconds)
