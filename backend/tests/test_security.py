"""Permissions, devices, approvals security, audit chain, DB guards, business day, jobs
(prompt tests 15-17, 19, 28, 31, 32, 37, 38)."""
import uuid
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

from app.db import get_engine, session_factory
from app.models import Alert, BusinessDay, Device, Store
from app.services import jobs, notifier
from app.services.audit import verify_all
from app.services.business_day import business_date_for_ts, get_or_open_day
from tests.conftest import Actor


def key():
    return uuid.uuid4().hex


def alerts(type_):
    with session_factory()() as db:
        return db.execute(select(Alert).where(Alert.type == type_)).scalars().all()


def kitchen_order(w, cashier):
    o = cashier.post("/api/orders", {"store_id": w.s1, "lines": [{"item_id": w.items[w.s1]["pasta"]}],
                                     "send_to_kitchen": True})
    return cashier.post(f"/api/orders/{o['id']}/cancel", {"reason": "test"})["result"]["approval_id"]


def test_37_grants_limited_by_store_amount_expiry_and_own_request(w):
    owner = w.owner()
    manager = w.manager_actor()
    cashier = w.pin(w.tok_pos1, "0101")
    # no right yet
    aid = kitchen_order(w, cashier)
    manager.post(f"/api/approvals/{aid}/decide", {"approve": True, "secret": "1234"}, expect=403)
    # grant needs owner step-up
    owner.post("/api/admin/grants", {"user_id": w.manager_id, "right": "approve.cancel_after_kitchen",
                                     "store_id": w.s1, "max_amount": "50", "secret": "nope"}, expect=401)
    g = owner.post("/api/admin/grants", {"user_id": w.manager_id, "right": "approve.cancel_after_kitchen",
                                         "store_id": w.s1, "max_amount": "50", "secret": "9999"})
    manager.post(f"/api/approvals/{aid}/decide", {"approve": True, "secret": "1234"})  # 35 <= 50 OK
    # amount above limit
    o = cashier.post("/api/orders", {"store_id": w.s1, "lines": [{"item_id": w.items[w.s1]["big"]}], "send_to_kitchen": True})
    big = cashier.post(f"/api/orders/{o['id']}/cancel", {"reason": "x"})["result"]["approval_id"]
    manager.post(f"/api/approvals/{big}/decide", {"approve": True, "secret": "1234"}, expect=403)
    # another store
    other = w.pin(w.tok_pos2, "0201")
    o2 = other.post("/api/orders", {"store_id": w.s2, "lines": [{"item_id": w.items[w.s2]["coffee"]}], "send_to_kitchen": True})
    a2 = other.post(f"/api/orders/{o2['id']}/cancel", {"reason": "x"})["result"]["approval_id"]
    manager.post(f"/api/approvals/{a2}/decide", {"approve": True, "secret": "1234"}, expect=403)
    # expiry
    owner.post(f"/api/admin/grants/{g['id']}/revoke", {"secret": "9999"})
    owner.post("/api/admin/grants", {"user_id": w.manager_id, "right": "approve.cancel_after_kitchen",
                                     "store_id": w.s1, "expires_at": (datetime.now(UTC) - timedelta(minutes=1)).isoformat(),
                                     "secret": "9999"})
    aid3 = kitchen_order(w, cashier)
    manager.post(f"/api/approvals/{aid3}/decide", {"approve": True, "secret": "1234"}, expect=403)
    # every grant/revoke is in the audit log
    types = [e["type"] for e in owner.get("/api/audit?event_type=rights")]
    assert types.count("rights.granted") == 2 and types.count("rights.revoked") == 1


def test_own_request_cannot_be_approved(w):
    owner = w.owner()
    owner.post("/api/admin/grants", {"user_id": w.manager_id, "right": "approve.cancel_after_kitchen",
                                     "secret": "9999"})
    manager_pos = w.pin(w.tok_pos1, "0104")
    aid = kitchen_order(w, manager_pos)
    manager = w.manager_actor()
    r = manager.post(f"/api/approvals/{aid}/decide", {"approve": True, "secret": "1234"}, expect=403)
    assert r["detail"]["code"] == "own_request"


def test_38_only_master_grants_rights(w):
    manager = w.manager_actor()
    r = manager.post("/api/admin/grants", {"user_id": w.cashier_id, "right": "approve.refund", "secret": "1234"},
                     expect=403)
    assert r["detail"]["code"] == "master_only"
    manager.patch(f"/api/admin/users/{w.master_id}", {"active": False}, expect=403)


def test_32_approvals_need_personal_device_and_step_up(w, client):
    cashier = w.pin(w.tok_pos1, "0101")
    aid = kitchen_order(w, cashier)
    # owner logging in on the POS device (password works there) cannot approve from it
    owner_on_pos = w.login(w.tok_pos1b, "owner", "owner-pass-123", "9999")
    r = owner_on_pos.post(f"/api/approvals/{aid}/decide", {"approve": True, "secret": "9999"}, expect=403)
    assert r["detail"]["code"] == "personal_device_required"
    owner = w.owner()
    owner.post(f"/api/approvals/{aid}/decide", {"approve": True, "secret": ""}, expect=401)
    owner.post(f"/api/approvals/{aid}/decide", {"approve": True, "secret": "9999"})
    owner.post(f"/api/approvals/{aid}/decide", {"approve": True, "secret": "9999"}, expect=409)


def test_15_store_isolation_and_audit_is_append_only(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = cashier.post("/api/orders", {"store_id": w.s1, "lines": [{"item_id": w.items[w.s1]["coffee"]}]})
    cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "9.00"}],
                                                "idempotency_key": key()})
    cashier.get(f"/api/kitchen?store_id={w.s2}", expect=403)
    cashier.get(f"/api/closings/current?store_id={w.s2}", expect=403)
    cashier.get("/api/dashboard", expect=403)
    cashier.get("/api/audit", expect=403)
    # PIN sign-in on another store's device is refused
    Actor(w.client, w.tok_pos2, "x").post("/api/auth/pin-login", {"employee_code": "0101", "pin": "1234"}, expect=403)
    with get_engine().connect() as conn:
        for sql in ("UPDATE audit_events SET reason='x'", "DELETE FROM audit_events", "TRUNCATE audit_events",
                    "UPDATE payments SET amount=0", "DELETE FROM orders"):
            with pytest.raises(DBAPIError):
                with conn.begin():
                    conn.execute(text(sql))


def test_16_audit_tampering_is_detected(w):
    cashier = w.pin(w.tok_pos1, "0101")
    cashier.post("/api/orders", {"store_id": w.s1, "lines": [{"item_id": w.items[w.s1]["coffee"]}]})
    with session_factory()() as db:
        assert all(r["ok"] for r in verify_all(db))
    with get_engine().begin() as conn:  # an attacker with DB superuser rights
        conn.execute(text("ALTER TABLE audit_events DISABLE TRIGGER audit_events_no_change"))
        conn.execute(text("UPDATE audit_events SET amount = 1 WHERE event_type = 'order.created'"))
        conn.execute(text("ALTER TABLE audit_events ENABLE TRIGGER audit_events_no_change"))
    with session_factory()() as db:
        results = verify_all(db)
        assert any(not r["ok"] for r in results)
        jobs.check_audit(db, datetime.now(UTC))
        db.commit()
    assert alerts("audit_chain_broken")


def test_17_critical_alert_goes_to_telegram_queue(w):
    cashier = w.pin(w.tok_pos1, "0101")
    kitchen_order(w, cashier)
    assert any("طلب موافقة" in m["text"] for m in notifier._sent_log)


def test_lockout_after_wrong_pins(w):
    a = Actor(w.client, w.tok_pos1, "x")
    for _ in range(5):
        a.post("/api/auth/pin-login", {"employee_code": "0101", "pin": "0000"}, expect=401)
    r = a.post("/api/auth/pin-login", {"employee_code": "0101", "pin": "1234"}, expect=423)
    assert r["detail"]["code"] == "locked" and alerts("auth_lockout")


def test_master_cannot_use_pin_on_pos_and_pending_device_flow(w):
    a = Actor(w.client, w.tok_pos1, "x")
    with session_factory()() as db:
        from app.models import User
        from app.security import hash_secret
        u = db.get(User, w.master_id)
        u.employee_code = "0001"
        db.commit()
    a.post("/api/auth/pin-login", {"employee_code": "0001", "pin": "9999"}, expect=403)
    # new personal device: manager cannot use it until approved; master approves
    reg = Actor(w.client, None, "new").post("/api/devices/register", {"name": "Manager new phone", "kind": "personal"})
    newdev = Actor(w.client, reg["device_token"], "new")
    r = newdev.post("/api/auth/login", {"username": "manager", "password": "pass-word-1"}, expect=403)
    assert r["detail"]["code"] == "device_pending"
    owner = w.owner()
    owner.post(f"/api/admin/devices/{reg['device']['id']}/decision", {"approve": True})
    data = newdev.post("/api/auth/login", {"username": "manager", "password": "pass-word-1"})
    assert data["device"]["owner_user_id"] == w.manager_id


def test_31_device_offline_while_others_online(w):
    now = datetime.now(UTC)
    with session_factory()() as db:
        devs = db.execute(select(Device).where(Device.store_id == w.s1, Device.kind == "pos")).scalars().all()
        devs[0].last_seen_at = now - timedelta(seconds=30)
        devs[1].last_seen_at = now - timedelta(minutes=8)
        db.commit()
        jobs.check_devices(db, now)
        db.commit()
    assert alerts("device_offline_selective")


def test_19_business_day_rules_and_late_closing(w):
    tz_off = timedelta(hours=4)
    with session_factory()() as db:
        store = db.get(Store, w.s1)

        def local(y, m, d, hh, mm):
            return datetime(y, m, d, hh, mm, tzinfo=UTC) - tz_off

        d1 = get_or_open_day(db, store, local(2026, 12, 1, 18, 0))
        assert d1.business_date == date(2026, 12, 1)
        for hh, mm in ((23, 30), (0, 30), (2, 30)):
            day = date(2026, 12, 1) if hh >= 18 else date(2026, 12, 2)
            got = get_or_open_day(db, store, local(day.year, day.month, day.day, hh, mm))
            assert got.id == d1.id
        db.commit()
        # 03:00 -> late alert, 05:00 -> unclosed
        jobs.check_days(db, local(2026, 12, 2, 3, 5))
        db.commit()
        assert db.get(BusinessDay, d1.id).late_alerted
        jobs.check_days(db, local(2026, 12, 2, 5, 1))
        db.commit()
        assert db.get(BusinessDay, d1.id).status == "unclosed"
        d2 = get_or_open_day(db, store, local(2026, 12, 2, 7, 0))
        assert d2.business_date == date(2026, 12, 2)
        # a day closed at 01:10: a sale at 01:30 belongs to the next date
        d2.status, d2.closed_at = "closed", local(2026, 12, 3, 1, 10)
        db.commit()
        assert business_date_for_ts(db, store, local(2026, 12, 3, 0, 50)) == date(2026, 12, 2)
        assert business_date_for_ts(db, store, local(2026, 12, 3, 1, 30)) == date(2026, 12, 3)
        d3 = get_or_open_day(db, store, local(2026, 12, 3, 1, 30))
        assert d3.business_date == date(2026, 12, 3)
    assert alerts("closing_late") and alerts("day_unclosed")


def test_approval_reminder_job(w):
    cashier = w.pin(w.tok_pos1, "0101")
    kitchen_order(w, cashier)
    with session_factory()() as db:
        jobs.check_approvals(db, datetime.now(UTC) + timedelta(minutes=16))
        db.commit()
    assert alerts("approval_waiting")


def test_idle_staff_session_locks(w):
    cashier = w.pin(w.tok_pos1, "0101")
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE auth_sessions SET last_seen_at = now() - interval '20 minutes'"))
    r = cashier.get("/api/auth/me", expect=401)
    assert r["detail"]["code"] == "idle_locked"
