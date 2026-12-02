"""Phase 0 tripwire against a mocked Loyverse API (prompt tests 25, 26)."""
import json
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select

from app.db import session_factory
from app.models import Alert, ExtReceipt, Store
from app.services import loyverse


def ts(minutes_ago):
    return (datetime.now(UTC) - timedelta(minutes=minutes_ago)).isoformat().replace("+00:00", "Z")


def receipt(number, kind="SALE", total=25.0, employee="emp-1", minutes_ago=60, cancelled=None, pay_type="CASH",
            refund_for=None, discount=0):
    return {"receipt_number": number, "receipt_type": kind, "refund_for": refund_for, "store_id": "lv-store-1",
            "pos_device_id": "dev-25", "employee_id": employee, "receipt_date": ts(minutes_ago),
            "created_at": ts(minutes_ago), "cancelled_at": cancelled, "total_money": total, "total_tax": 1.19,
            "total_discount": discount,
            "payments": [{"type": pay_type, "name": "Cash" if pay_type == "CASH" else "Card", "money_amount": total}],
            "line_items": [{"item_name": "Affogato", "quantity": 1, "total_money": total}]}


def mock(receipts):
    def handler(request: httpx.Request):
        path = request.url.path
        if path.endswith("/receipts"):
            return httpx.Response(200, json={"receipts": receipts})
        if path.endswith("/employees"):
            return httpx.Response(200, json={"employees": [{"id": "emp-owner", "name": "Owner", "is_owner": True},
                                                           {"id": "emp-1", "name": "Maikel"}]})
        if path.endswith("/stores"):
            return httpx.Response(200, json={"stores": [{"id": "lv-store-1", "name": "OFF CAFE"}]})
        if path.endswith("/pos_devices"):
            return httpx.Response(200, json={"pos_devices": [{"id": "dev-25", "name": "POS 1"}]})
        if path.endswith("/shifts"):
            return httpx.Response(200, json={"shifts": [{"id": "sh1", "store_id": "lv-store-1", "closed_at": ts(5),
                                                         "expected_cash": 300, "actual_cash": 250,
                                                         "cash_movements": [{"type": "PAY_OUT", "money_amount": 150,
                                                                             "comment": "boss", "created_at": ts(30)}]}]})
        return httpx.Response(200, json={})
    return httpx.MockTransport(handler)


def setup_store(w):
    with session_factory()() as db:
        s = db.get(Store, w.s1)
        s.loyverse_store_id = "lv-store-1"
        s.sales_source = "loyverse"
        db.commit()


def types():
    with session_factory()() as db:
        return [a.type for a in db.execute(select(Alert)).scalars()]


def test_25_26_refund_cancel_gap_owner_and_shift_alerts(w):
    setup_store(w)
    loyverse.transport = mock([
        receipt("25-10773"), receipt("25-10774"), receipt("25-10776"),  # 10775 missing
        receipt("25-10777", kind="REFUND", refund_for="25-10774"),
        receipt("22-29878", employee="emp-owner"),
        receipt("22-29879", cancelled=ts(10), discount=12),
    ])
    try:
        with session_factory()() as db:
            res = loyverse.sync(db)
    finally:
        loyverse.transport = None
    assert res["ok"] and res["receipts"] == 6 and res["gaps"] == ["25-10775"]
    t = types()
    for expected in ("loyverse_refund", "loyverse_cancelled", "loyverse_gap", "loyverse_owner_login",
                     "loyverse_discount", "loyverse_payout", "loyverse_shift_short"):
        assert expected in t, expected
    with session_factory()() as db:
        r = db.execute(select(ExtReceipt).where(ExtReceipt.receipt_number == "25-10777")).scalar_one()
        assert r.store_id == w.s1 and r.employee_name == "Maikel" and r.device_prefix == "25"


def test_webhook_and_closing_uses_loyverse_sales(w, client):
    setup_store(w)
    loyverse.transport = mock([])
    try:
        bad = client.post("/api/integrations/loyverse/webhook/wrong", json={"receipts": []})
        assert bad.status_code == 404
        r = client.post("/api/integrations/loyverse/webhook/hook-secret", json={"receipts": [
            receipt("25-1", total=100.0), receipt("25-2", total=50.0, pay_type="NONINTEGRATEDCARD"),
            receipt("25-3", kind="REFUND", total=20.0, refund_for="25-1")]})
        assert r.status_code == 200 and r.json()["received"] == 3
    finally:
        loyverse.transport = None
    cashier = w.pin(w.tok_pos1, "0101")
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    c = cashier.post(f"/api/closings/{c['id']}/count", {"breakdown": {"50": 1, "20": 1, "10": 1}})
    f = c["figures"]
    assert f["sales_source"] == "loyverse"
    assert f["net_sales"] == "130.00" and f["cash_sales"] == "100.00" and f["cash_refunds"] == "20.00"
    assert f["expected_cash"] == "80.00" and f["variance"] == "0.00"
    rep = w.owner().get("/api/reports/loyverse?start=2020-01-01&end=2100-01-01")
    assert rep["events"][0]["type"] == "refund"


def test_blind_monitoring_alert(w):
    with session_factory()() as db:
        loyverse.blind_check(db)
        db.commit()
    assert "monitoring_blind" in types()
