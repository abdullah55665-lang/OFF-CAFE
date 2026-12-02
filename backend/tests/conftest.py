import os
import uuid
from datetime import time
from decimal import Decimal

os.environ.setdefault("SALMA_DATABASE_URL", "postgresql+psycopg://salma:salma@localhost:5432/salma_test")
os.environ["SALMA_ENVIRONMENT"] = "test"
os.environ["SALMA_RUN_JOBS"] = "false"
os.environ["SALMA_UPLOAD_DIR"] = "/tmp/salma-test-uploads"
os.environ["SALMA_LOYVERSE_TOKEN"] = "test-token"
os.environ["SALMA_LOYVERSE_WEBHOOK_SECRET"] = "hook-secret"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.db import Base, get_engine, session_factory
from app.main import app
from app.models import Beneficiary, Category, Device, Item, Store, Terminal, User, UserStore
from app.schema_guard import install_guards
from app.security import hash_secret, token_digest


@pytest.fixture()
def db_reset():
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        install_guards(conn)
    yield


class Actor:
    def __init__(self, client: TestClient, device_token: str | None, name: str):
        self.c = client
        self.name = name
        self.headers = {}
        if device_token:
            self.headers["X-Device-Token"] = device_token
        self.secret = None

    def req(self, method: str, url: str, expect: int | None = 200, **kw):
        r = self.c.request(method, url, headers=self.headers, **kw)
        if expect is not None:
            assert r.status_code == expect, f"{method} {url} -> {r.status_code}: {r.text[:800]}"
        return r.json() if r.headers.get("content-type", "").startswith("application/json") else r

    def get(self, url, expect=200, **kw):
        return self.req("GET", url, expect, **kw)

    def post(self, url, json=None, expect=200, **kw):
        return self.req("POST", url, expect, json=json if json is not None else {}, **kw)

    def patch(self, url, json=None, expect=200, **kw):
        return self.req("PATCH", url, expect, json=json or {}, **kw)


class World:
    """Three stores, a Master Owner, a manager (approver candidate), cashiers, kitchen, devices."""

    def __init__(self, client: TestClient):
        self.client = client
        with session_factory()() as db:
            self.master = User(full_name="Abdullah", username="owner", employee_code="0001", role="master",
                               is_master=True, is_partner=True, password_hash=hash_secret("owner-pass-123"),
                               pin_hash=hash_secret("9999"))
            db.add(self.master)
            stores = []
            for code, ar, en, prefix in (("OFFCAFE", "أوف كافيه", "OFF CAFE", "OFF"),
                                         ("RUKN", "ركن المزاج", "RUKN AL MAZAJ", "RKN"),
                                         ("LATENIGHT", "ليت نايت", "LATE NIGHT", "LTN")):
                s = Store(code=code, name_ar=ar, name_en=en, receipt_prefix=prefix, closing_late_time=time(3, 0),
                          hard_cutover_time=time(5, 0), shortage_tolerance=Decimal("5"), cashout_limit=Decimal("500"))
                db.add(s)
                stores.append(s)
            db.flush()
            self.stores = stores
            self.s1, self.s2, self.s3 = (s.id for s in stores)

            def user(name, code, role, store_ids, username=None, partner=False):
                u = User(full_name=name, employee_code=code, role=role, username=username, is_partner=partner,
                         pin_hash=hash_secret("1234"),
                         password_hash=hash_secret("pass-word-1") if username else None)
                db.add(u)
                db.flush()
                for sid in store_ids:
                    db.add(UserStore(user_id=u.id, store_id=sid))
                return u

            self.cashier = user("Maikel", "0101", "cashier", [self.s1])
            self.cashier2 = user("Kader", "0102", "cashier", [self.s1])
            self.cashier_s2 = user("Ishaq", "0201", "cashier", [self.s2])
            self.cashier_s3 = user("Saif", "0301", "cashier", [self.s3])
            self.kitchen = user("Chef", "0103", "kitchen", [self.s1])
            self.manager = user("Manager", "0104", "store_manager", [self.s1], username="manager")
            self.partner = user("Boss Ali", "0105", "general_manager", [self.s1, self.s2, self.s3],
                                username="bossali", partner=True)
            self.terminals = {}
            self.items = {}
            for s in stores:
                t1 = Terminal(store_id=s.id, name="Network 1", tid=f"T1-{s.code}")
                t2 = Terminal(store_id=s.id, name="Network 2", tid=f"T2-{s.code}")
                db.add_all([t1, t2])
                cat = Category(store_id=s.id, name_ar="مشروبات", name_en="Drinks")
                db.add(cat)
                db.flush()
                self.terminals[s.id] = (t1.id, t2.id)
                its = {}
                for key, ar, en, price in (("coffee", "قهوة", "Coffee", "9.00"), ("pasta", "باستا", "Pasta", "35.00"),
                                           ("acai", "أساي", "Acai", "35.00"), ("big", "طلب عينة", "Sample", "1562.00"),
                                           ("t1", "عينة بطاقة 1", "Card sample 1", "1617.00"),
                                           ("t2", "عينة بطاقة 2", "Card sample 2", "1899.00")):
                    it = Item(store_id=s.id, category_id=cat.id, name_ar=ar, name_en=en, price=Decimal(price),
                              channel_prices={"talabat": str(Decimal(price) + 5)})
                    db.add(it)
                    db.flush()
                    its[key] = it.id
                self.items[s.id] = its
            self.ben_hamid = Beneficiary(name="حميد", kind="management", daily_allowance=Decimal("40"))
            db.add(self.ben_hamid)
            db.flush()
            self.ben_cashier = Beneficiary(name="Maikel", user_id=self.cashier.id, kind="employee",
                                           daily_allowance=Decimal("10"))
            db.add(self.ben_cashier)

            def device(name, kind, store_id=None, owner=None):
                tok = f"tok-{uuid.uuid4().hex}"
                db.add(Device(name=name, kind=kind, store_id=store_id, owner_user_id=owner, token_hash=token_digest(tok),
                              status="approved", approved_by=None))
                return tok

            self.tok_pos1 = device("POS-1 OFF", "pos", self.s1)
            self.tok_pos1b = device("POS-2 OFF", "pos", self.s1)
            self.tok_pos2 = device("POS RUKN", "pos", self.s2)
            self.tok_pos3 = device("POS LATE", "pos", self.s3)
            self.tok_kds1 = device("KDS OFF", "kds", self.s1)
            self.tok_bridge1 = device("Bridge OFF", "print_bridge", self.s1)
            db.flush()
            self.tok_owner_phone = device("Owner iPhone", "personal", None, self.master.id)
            self.tok_manager_phone = device("Manager phone", "personal", None, self.manager.id)
            self.tok_partner_phone = device("Boss Ali phone", "personal", None, self.partner.id)
            db.commit()
            self.ben_hamid_id = self.ben_hamid.id
            self.ben_cashier_id = self.ben_cashier.id
            self.master_id, self.manager_id, self.partner_id = self.master.id, self.manager.id, self.partner.id
            self.cashier_id, self.cashier2_id = self.cashier.id, self.cashier2.id

    def pin(self, device_token: str, code: str, pin: str = "1234") -> Actor:
        a = Actor(self.client, device_token, code)
        data = a.post("/api/auth/pin-login", {"employee_code": code, "pin": pin})
        a.headers["Authorization"] = f"Bearer {data['token']}"
        a.secret = pin
        a.me = data
        return a

    def login(self, device_token: str, username: str, password: str, secret: str) -> Actor:
        a = Actor(self.client, device_token, username)
        data = a.post("/api/auth/login", {"username": username, "password": password})
        a.headers["Authorization"] = f"Bearer {data['token']}"
        a.secret = secret
        a.me = data
        return a

    def owner(self) -> Actor:
        return self.login(self.tok_owner_phone, "owner", "owner-pass-123", "9999")

    def manager_actor(self) -> Actor:
        return self.login(self.tok_manager_phone, "manager", "pass-word-1", "1234")

    def partner_actor(self) -> Actor:
        return self.login(self.tok_partner_phone, "bossali", "pass-word-1", "1234")


@pytest.fixture()
def client(db_reset):
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def w(client):
    from app.services import notifier

    notifier._sent_log.clear()
    return World(client)
