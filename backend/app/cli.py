"""Command line: database setup, first owner, sample data.

    python -m app.cli init-db
    python -m app.cli bootstrap --name "Abdullah" --username abdullah --password '...' --pin 1234
    python -m app.cli seed-demo          # development only: demo staff, menu, terminals, devices
"""
import argparse
import sys
from datetime import time
from decimal import Decimal

from sqlalchemy import select, text

from .config import get_settings
from .context import Ctx
from .db import Base, get_engine, session_factory
from .models import Beneficiary, Category, Device, Item, Store, Terminal, User, UserStore
from .schema_guard import install_guards
from .security import hash_secret, token_digest
from .services.audit import log_event

STORES = [
    ("OFFCAFE", "أوف كافيه", "OFF CAFE", "OFF"),
    ("RUKN", "ركن المزاج", "RUKN AL MAZAJ", "RKN"),
    ("LATENIGHT", "ليت نايت", "LATE NIGHT", "LTN"),
]

# Items and prices read from the owner's Loyverse screenshot (OFF CAFE, 2 Dec 2026).
OFF_CAFE_MENU = [
    ("مشروبات باردة", "Cold drinks", [
        ("سفن أب", "7 up", "4.00"), ("سفن أب دايت", "7 up Diet", "4.00"), ("قهوة باردة 9", "9 Cold coffee", "9.00"),
        ("عصير تفاح", "Apple cider", "20.00")]),
    ("مشروبات ساخنة", "Hot drinks", [
        ("قهوة ساخنة 9", "9 Hot coffee", "9.00"), ("أمريكانو سنجل", "Americano single", "16.00"),
        ("أفوقاتو", "Affogato", "25.00")]),
    ("حلويات", "Desserts", [("أساي", "Acai", "35.00")]),
    ("باستا", "Pasta", [
        ("باستا ألفريدو مكس", "Alfredo mix pasta", "35.00"),
        ("باستا ألفريدو روبيان صوص مكس", "Alfredo pasta shrimp mix sauce", "39.00"),
        ("باستا ألفريدو روبيان صوص أبيض", "Alfredo pasta shrimp white sauce", "39.00"),
        ("باستا ألفريدو بيضاء", "Alfredo white pasta", "35.00")]),
]


def init_db() -> None:
    engine = get_engine()
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        install_guards(conn)
    print("database ready")


def drop_db() -> None:
    if get_settings().environment == "production":
        sys.exit("refusing to drop a production database")
    with get_engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    print("database dropped")


def bootstrap(name: str, username: str, password: str, pin: str) -> None:
    with session_factory()() as db:
        if db.execute(select(User).where(User.is_master.is_(True))).first():
            sys.exit("a Master Owner already exists")
        master = User(full_name=name, username=username.lower(), employee_code="0001", role="master", is_master=True,
                      is_partner=True, password_hash=hash_secret(password), pin_hash=hash_secret(pin), language="ar")
        db.add(master)
        db.flush()
        for code, ar, en, prefix in STORES:
            if not db.execute(select(Store).where(Store.code == code)).first():
                db.add(Store(code=code, name_ar=ar, name_en=en, receipt_prefix=prefix, closing_late_time=time(3, 0),
                             hard_cutover_time=time(5, 0)))
        db.flush()
        log_event(db, Ctx(user=master), "system.bootstrap", after={"master": name, "stores": [s[2] for s in STORES]})
        db.commit()
    print(f"Master Owner '{username}' created with the three stores")


def seed_demo() -> None:
    """Development data, clearly labelled DEMO. Never run in production."""
    if get_settings().environment == "production":
        sys.exit("refusing to seed demo data in production")
    with session_factory()() as db:
        master = db.execute(select(User).where(User.is_master.is_(True))).scalar_one_or_none()
        if master is None:
            sys.exit("run bootstrap first")
        stores = {s.code: s for s in db.execute(select(Store)).scalars()}
        staff = [
            ("DEMO Maikel", "0101", "cashier", ["OFFCAFE"], None),
            ("DEMO Kader", "0102", "cashier", ["OFFCAFE", "RUKN"], None),
            ("DEMO Siraj", "0103", "kitchen", ["OFFCAFE"], None),
            ("DEMO Saif", "0201", "store_manager", ["OFFCAFE"], "saif"),
            ("DEMO Boss Ali", "0301", "general_manager", ["OFFCAFE", "RUKN", "LATENIGHT"], "bossali"),
        ]
        users = {}
        for name, code, role, codes, username in staff:
            u = db.execute(select(User).where(User.employee_code == code)).scalar_one_or_none()
            if u is None:
                u = User(full_name=name, employee_code=code, role=role, username=username, pin_hash=hash_secret("1234"),
                         password_hash=hash_secret("demo-pass-1") if username else None,
                         is_partner=name.endswith("Boss Ali"))
                db.add(u)
                db.flush()
                for c in codes:
                    db.add(UserStore(user_id=u.id, store_id=stores[c].id))
            users[code] = u
        for code, store in stores.items():
            if not db.execute(select(Terminal).where(Terminal.store_id == store.id)).first():
                db.add(Terminal(store_id=store.id, name="Network 1", tid=f"DEMO-{code}-1"))
                db.add(Terminal(store_id=store.id, name="Network 2", tid=f"DEMO-{code}-2"))
            if not db.execute(select(Category).where(Category.store_id == store.id)).first():
                for sort, (cat_ar, cat_en, items) in enumerate(OFF_CAFE_MENU):
                    cat = Category(store_id=store.id, name_ar=cat_ar, name_en=cat_en, sort=sort)
                    db.add(cat)
                    db.flush()
                    for i, (ar, en, price) in enumerate(items):
                        db.add(Item(store_id=store.id, category_id=cat.id, name_ar=ar, name_en=en, price=Decimal(price),
                                    channel_prices={"talabat": str((Decimal(price) * Decimal("1.15")).quantize(Decimal("1")))},
                                    sort=i))
        for name, allowance in (("حميد", "40"), ("خلفان", "40"), ("عبدالله", "60"), ("بوس علي", "100")):
            if not db.execute(select(Beneficiary).where(Beneficiary.name == name)).first():
                db.add(Beneficiary(name=name, kind="management", daily_allowance=Decimal(allowance)))
        for code in ("0101", "0102", "0103"):
            u = users[code]
            if not db.execute(select(Beneficiary).where(Beneficiary.user_id == u.id)).first():
                db.add(Beneficiary(name=u.full_name, user_id=u.id, kind="employee", daily_allowance=Decimal("15")))
        # Demo devices with fixed tokens so the local preview works immediately.
        demo_devices = [("DEMO POS OFF CAFE", "pos", "OFFCAFE", None, "demo-pos-offcafe-token-000000000001"),
                        ("DEMO Kitchen OFF CAFE", "kds", "OFFCAFE", None, "demo-kds-offcafe-token-000000000001"),
                        ("DEMO Owner phone", "personal", None, master.id, "demo-owner-phone-token-00000000001")]
        for name, kind, store_code, owner, token in demo_devices:
            if not db.execute(select(Device).where(Device.token_hash == token_digest(token))).first():
                db.add(Device(name=name, kind=kind, store_id=stores[store_code].id if store_code else None,
                              owner_user_id=owner, token_hash=token_digest(token), status="approved",
                              approved_by=master.id))
        db.commit()
    print("demo data ready (staff PIN 1234; DEMO devices approved)")


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="salma")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    sub.add_parser("drop-db")
    b = sub.add_parser("bootstrap")
    b.add_argument("--name", required=True)
    b.add_argument("--username", required=True)
    b.add_argument("--password", required=True)
    b.add_argument("--pin", required=True)
    sub.add_parser("seed-demo")
    args = p.parse_args(argv)
    if args.cmd == "init-db":
        init_db()
    elif args.cmd == "drop-db":
        drop_db()
    elif args.cmd == "bootstrap":
        if len(args.password) < 10:
            sys.exit("password must be at least 10 characters")
        bootstrap(args.name, args.username, args.password, args.pin)
    elif args.cmd == "seed-demo":
        seed_demo()


if __name__ == "__main__":
    main()
