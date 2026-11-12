"""Sinh chứng chỉ TLS tự ký cho môi trường phòng lab và tính dấu vân tay để agent ghim (pinning)."""
import datetime as dt
import hashlib
import ipaddress
import os
import socket

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from . import config


def _local_names() -> tuple[list[str], list[str]]:
    names, ips = {"localhost"}, {"127.0.0.1"}
    host = socket.gethostname()
    names.add(host)
    try:
        ips.update(socket.gethostbyname_ex(host)[2])
    except OSError:
        pass
    for extra in os.environ.get("OGK_TLS_HOSTS", "").split(","):
        extra = extra.strip()
        if not extra:
            continue
        try:
            ipaddress.ip_address(extra)
            ips.add(extra)
        except ValueError:
            names.add(extra)
    return sorted(names), sorted(ips)


def ensure_cert() -> None:
    if config.CERT_FILE.exists() and config.KEY_FILE.exists():
        return
    config.CERT_FILE.parent.mkdir(parents=True, exist_ok=True)
    key = ec.generate_private_key(ec.SECP256R1())
    names, ips = _local_names()
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "OGK-Server (lab)")])
    san = [x509.DNSName(n) for n in names] + [x509.IPAddress(ipaddress.ip_address(i)) for i in ips]
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject).issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=825))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, key_cert_sign=True, crl_sign=False, content_commitment=False,
            key_encipherment=False, data_encipherment=False, key_agreement=False,
            encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    config.KEY_FILE.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    config.CERT_FILE.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def cert_fingerprint() -> str:
    """SHA-256 của chứng chỉ (DER), dạng hex — phụ huynh nhập khi ghép thiết bị."""
    if not config.CERT_FILE.exists():
        return ""
    cert = x509.load_pem_x509_certificate(config.CERT_FILE.read_bytes())
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()
