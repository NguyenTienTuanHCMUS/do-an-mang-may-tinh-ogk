"""Chạy OGK-Server bằng Uvicorn + TLS.   python server/run.py [--http] [--port 8443]"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main() -> None:
    ap = argparse.ArgumentParser(description="OGK-Server")
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--http", action="store_true",
                    help="Chạy HTTP không TLS (CHỈ để thử nhanh trên localhost; agent sẽ từ chối)")
    args = ap.parse_args()
    if args.http:
        os.environ["OGK_COOKIE_SECURE"] = "0"

    import uvicorn
    from ogk_server import config, tls

    host, port = args.host or config.HOST, args.port or config.PORT
    kwargs = {}
    if not args.http:
        tls.ensure_cert()
        kwargs = {"ssl_certfile": str(config.CERT_FILE), "ssl_keyfile": str(config.KEY_FILE)}
        print("Dấu vân tay chứng chỉ (SHA-256) để ghép thiết bị:")
        print("  " + tls.cert_fingerprint())
    scheme = "http" if args.http else "https"
    print(f"Dashboard phụ huynh: {scheme}://localhost:{port}/")
    if host == "0.0.0.0":
        import socket
        try:
            addresses = sorted(set(socket.gethostbyname_ex(socket.gethostname())[2]))
        except OSError:
            addresses = []
        for ip in addresses:  # địa chỉ để máy của trẻ và điện thoại trong LAN kết nối tới
            print(f"  Trong mạng LAN   : {scheme}://{ip}:{port}/")
    uvicorn.run("ogk_server.main:app", host=host, port=port, log_level="info", **kwargs)


if __name__ == "__main__":
    main()
