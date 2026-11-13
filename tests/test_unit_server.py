"""Unit test phía máy chủ: mật khẩu, token, mã hóa, rate limit, kiểm tra chính sách, xóa dữ liệu quá hạn."""
import time

import pytest

from ogk_server import config, security
from ogk_server.db import SessionLocal
from ogk_server.models import Event
from ogk_server.policy import default_body, norm_domain, validate_body
from ogk_server.report import purge_old_data


def test_password_is_hashed_with_argon2id():
    digest = security.hash_password("MatKhauThu#2026")
    assert digest.startswith("$argon2id$")
    assert security.verify_password(digest, "MatKhauThu#2026")
    assert not security.verify_password(digest, "sai-mat-khau")
    assert not security.verify_password(None, "bat-ky")          # tài khoản không tồn tại


def test_access_token_expires_after_15_minutes():
    token = security.make_access_token("dev1", now=1000)
    assert security.verify_access_token(token, now=1000 + 14 * 60) == "dev1"
    assert security.verify_access_token(token, now=1000 + 16 * 60) is None
    forged = token.replace("dev1", "dev2")
    assert security.verify_access_token(forged, now=1000) is None


def test_sensitive_fields_are_encrypted_with_aes_gcm():
    a, b = security.encrypt_field("Bé Na"), security.encrypt_field("Bé Na")
    assert a != b and "Na" not in a                               # nonce ngẫu nhiên, không lộ bản rõ
    assert security.decrypt_field(a) == "Bé Na"
    assert len(config.DATA_KEY) == 32


def test_rate_limiter_sliding_window():
    rl = security.RateLimiter()
    assert all(rl.allow("ip", 5, 60, now=t) for t in range(5))
    assert not rl.allow("ip", 5, 60, now=5)
    assert rl.allow("ip-khac", 5, 60, now=5)
    assert rl.allow("ip", 5, 60, now=61)


def test_policy_validation_rejects_bad_input_and_protects_exempt_domains():
    body = default_body()
    body["domains"]["block"] = ["https://Example.com/duong-dan?x=1", "tongdai111.vn", "khong hop le"]
    clean = validate_body(body)
    assert clean["domains"]["block"] == ["example.com"]           # bỏ URL, bỏ miền miễn chặn vĩnh viễn
    assert len(clean["schedule"]) == 7 and all(len(r) == 48 for r in clean["schedule"])
    bad = default_body()
    bad["schedule"] = ["1" * 47] * 7
    with pytest.raises(ValueError):
        validate_body(bad)
    bad = default_body()
    bad["quota"]["weekday_min"] = 5000
    with pytest.raises(ValueError):
        validate_body(bad)
    assert norm_domain("*.Tro-Choi.vn/") == "tro-choi.vn"


def test_default_policy_for_ages_6_to_11():
    body = default_body()
    assert body["quota"] == {"weekday_min": 90, "weekend_min": 120}
    assert set(body["domains"]["blocked_categories"]) == {"social", "games", "age_inappropriate"}
    assert body["safesearch"] and body["block_doh"]


def test_retention_job_deletes_data_older_than_90_days():
    now = int(time.time())
    with SessionLocal() as db:
        db.add(Event(uid="old-event-0001", ts=now - 91 * 86400, device_id="d", child_id=999999,
                     type="domain_query", subject="olm.vn"))
        db.add(Event(uid="new-event-0001", ts=now - 89 * 86400, device_id="d", child_id=999999,
                     type="domain_query", subject="olm.vn"))
        db.commit()
        purge_old_data(db)
        left = [e.uid for e in db.query(Event).filter(Event.child_id == 999999)]
    assert left == ["new-event-0001"]


def test_setup_download_is_public_and_404_when_not_built(tmp_path, monkeypatch):
    from conftest import new_client
    from ogk_server import main
    monkeypatch.setattr(main, "SETUP_FILE", tmp_path / "OGK-Setup.exe")
    assert new_client().get("/download/OGK-Setup.exe").status_code == 404
    (tmp_path / "OGK-Setup.exe").write_bytes(b"MZ-gia-lap")
    r = new_client().get("/download/OGK-Setup.exe")
    assert r.status_code == 200 and r.content == b"MZ-gia-lap"
    assert "attachment" in r.headers["content-disposition"]
