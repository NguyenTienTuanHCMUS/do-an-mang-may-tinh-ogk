"""Migration tối giản: mỗi bước chạy đúng một lần, ghi nhận trong bảng schema_migrations."""
import csv
import time

from sqlalchemy import select, text

from . import config
from .db import Base, SessionLocal, engine
from .models import CATEGORIES, DomainCategory


def _m001_initial(conn) -> None:
    from . import models  # noqa: F401  (đăng ký bảng)
    Base.metadata.create_all(conn)


def _m002_seed_categories(conn) -> None:
    """Nạp bảng phân loại tên miền (>= 200 mục) từ data/domain_categories.csv."""
    load_categories()


MIGRATIONS = [("001_initial", _m001_initial), ("002_seed_categories", _m002_seed_categories)]


def load_categories() -> int:
    path = config.ROOT_DIR / "data" / "domain_categories.csv"
    if not path.exists():
        return 0
    count = 0
    with SessionLocal() as db, open(path, encoding="utf-8", newline="") as f:
        known = set(db.scalars(select(DomainCategory.domain)))
        for row in csv.DictReader(f):
            domain, cat = row["domain"].strip().lower(), row["category"].strip()
            if domain and cat in CATEGORIES and domain not in known:
                db.add(DomainCategory(domain=domain, category=cat))
                known.add(domain)
                count += 1
        db.commit()
    return count


def run_migrations() -> None:
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations "
                          "(name TEXT PRIMARY KEY, applied_at INTEGER)"))
        done = {r[0] for r in conn.execute(text("SELECT name FROM schema_migrations"))}
    for name, fn in MIGRATIONS:
        if name in done:
            continue
        with engine.begin() as conn:
            fn(conn)
            conn.execute(text("INSERT INTO schema_migrations (name, applied_at) VALUES (:n, :t)"),
                         {"n": name, "t": int(time.time())})


if __name__ == "__main__":
    run_migrations()
    print("Đã áp dụng migration.")
