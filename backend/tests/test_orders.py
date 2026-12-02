"""Order lifecycle, kitchen, payments, receipts (prompt tests 1-7, 12, 13, 18, 29, 30)."""
import uuid

from sqlalchemy import select

from app.db import session_factory
from app.models import Alert, PrintJob, Receipt


def key():
    return uuid.uuid4().hex


def new_order(cashier, w, store=None, **extra):
    store = store or w.s1
    body = {"store_id": store, "source": "in_store", "lines": [{"item_id": w.items[store]["coffee"], "qty": "2"}]}
    body.update(extra)
    return cashier.post("/api/orders", body)


def alerts(type_=None):
    with session_factory()() as db:
        q = select(Alert)
        if type_:
            q = q.where(Alert.type == type_)
        return db.execute(q).scalars().all()


def test_01_create_order_and_send_to_kitchen(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w)
    assert o["status"] == "draft" and o["total"] == "18.00" and o["number"] == 1
    o = cashier.post(f"/api/orders/{o['id']}/kitchen")
    assert o["status"] == "in_kitchen" and len(o["rounds"]) == 1
    kitchen = w.pin(w.tok_kds1, "0103")
    tickets = kitchen.get(f"/api/kitchen?store_id={w.s1}")
    assert tickets[0]["order_number"] == 1 and tickets[0]["lines"][0]["qty"] == "2"
    with session_factory()() as db:
        job = db.execute(select(PrintJob)).scalar_one()
        assert "ORDER #1" in job.payload and job.status == "queued"


def test_drive_through_requires_car_plate(w):
    cashier = w.pin(w.tok_pos1, "0101")
    r = cashier.post("/api/orders", {"store_id": w.s1, "source": "drive_thru",
                                     "lines": [{"item_id": w.items[w.s1]["coffee"]}]}, expect=400)
    assert r["detail"]["code"] == "car_required"
    o = new_order(cashier, w, source="drive_thru", car_plate="Dubai A 12345", send_to_kitchen=True)
    assert o["car_plate"] == "Dubai A 12345" and o["dining"] == "drive_thru"
    with session_factory()() as db:
        assert "CAR: Dubai A 12345" in db.execute(select(PrintJob)).scalar_one().payload


def test_02_03_cancel_after_kitchen_needs_owner_and_deny_preserves(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w, send_to_kitchen=True)
    # no reason -> rejected; with reason -> approval request, critical alert
    cashier.post(f"/api/orders/{o['id']}/cancel", {}, expect=400)
    r = cashier.post(f"/api/orders/{o['id']}/cancel", {"reason": "customer left"})
    assert r["result"]["status"] == "pending_approval"
    assert r["order"]["status"] == "in_kitchen" and r["order"]["pending_approval"] is True
    assert any(a.level == "critical" for a in alerts("approval_cancel_order"))
    # cashier cannot pay while pending
    cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "18.00"}],
                                                "idempotency_key": key()}, expect=409)
    owner = w.owner()
    appr = owner.get("/api/approvals")[0]
    assert appr["can_decide"] and appr["order_number"] == o["number"]
    owner.post(f"/api/approvals/{appr['id']}/decide", {"approve": False, "note": "pay it", "secret": "wrong"}, expect=401)
    owner.post(f"/api/approvals/{appr['id']}/decide", {"approve": False, "note": "pay it", "secret": "9999"})
    o2 = cashier.get(f"/api/orders/{o['id']}")
    assert o2["status"] == "in_kitchen" and not o2["pending_approval"]
    assert [e["type"] for e in o2["timeline"]].count("approval.decided") == 1
    # second request, approved -> cancelled, kitchen gets a cancel ticket
    r = cashier.post(f"/api/orders/{o['id']}/cancel", {"reason": "wrong order"})
    owner.post(f"/api/approvals/{r['result']['approval_id']}/decide", {"approve": True, "secret": "9999"})
    o3 = cashier.get(f"/api/orders/{o['id']}")
    assert o3["status"] == "cancelled" and o3["rounds"][0]["status"] == "cancelled"
    assert any(j["kind"] == "cancel" for j in o3["print_jobs"])


def test_remove_item_before_kitchen_is_free_after_needs_approval(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w)
    o = cashier.post(f"/api/orders/{o['id']}/lines", {"item_id": w.items[w.s1]["pasta"]})
    pasta = o["lines"][1]["id"]
    r = cashier.post(f"/api/orders/{o['id']}/lines/{pasta}/remove", {})
    assert r["result"]["status"] == "removed" and r["order"]["total"] == "18.00"
    cashier.post(f"/api/orders/{o['id']}/kitchen")
    coffee = o["lines"][0]["id"]
    r = cashier.post(f"/api/orders/{o['id']}/lines/{coffee}/remove", {"reason": "mistake"})
    assert r["result"]["status"] == "pending_approval"
    assert r["order"]["total"] == "18.00"  # still counts until approved


def test_04_05_paid_receipt_cancel_and_refund(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w, send_to_kitchen=True)
    t1, _ = w.terminals[w.s1]
    paid = cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [
        {"method": "cash", "amount": "8.00"}, {"method": "card", "amount": "10.00", "terminal_id": t1}],
        "idempotency_key": key()})
    assert paid["status"] == "paid" and paid["receipt"]["receipt_number"] == "OFF-000001"
    # cancelling a paid receipt -> approval, never direct
    r = cashier.post(f"/api/orders/{o['id']}/cancel", {"reason": "customer complaint"})
    assert r["result"]["status"] == "pending_approval"
    owner = w.owner()
    owner.post(f"/api/approvals/{r['result']['approval_id']}/decide", {"approve": True, "secret": "9999"})
    o2 = cashier.get(f"/api/orders/{o['id']}")
    assert o2["status"] == "refunded" and o2["refunded_total"] == "18.00"
    refunds = [p for p in o2["payments"] if p["kind"] == "refund"]
    assert sorted(p["amount"] for p in refunds) == ["-10.00", "-8.00"]
    assert [r_["kind"] for r_ in o2["receipts"]] == ["sale", "refund"]
    assert o2["receipts"][1]["receipt_number"] == "OFF-000002"


def test_partial_refund_flow(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w)
    cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "18.00"}],
                                                "idempotency_key": key()})
    cashier.post(f"/api/orders/{o['id']}/refund", {"amount": "50", "reason": "x"}, expect=400)
    r = cashier.post(f"/api/orders/{o['id']}/refund", {"amount": "9", "reason": "one coffee cold"})
    owner = w.owner()
    owner.post(f"/api/approvals/{r['result']['approval_id']}/decide", {"approve": True, "secret": "9999"})
    o2 = cashier.get(f"/api/orders/{o['id']}")
    assert o2["status"] == "paid" and o2["refunded_total"] == "9.00"


def test_receipts_are_gapless_and_idempotent(w):
    cashier = w.pin(w.tok_pos1, "0101")
    k = key()
    o = new_order(cashier, w)
    a = cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "18.00"}], "idempotency_key": k})
    b = cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "18.00"}], "idempotency_key": k})
    assert a["receipt"]["receipt_number"] == b["receipt"]["receipt_number"]
    for _ in range(3):
        o = new_order(cashier, w)
        cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "18.00"}], "idempotency_key": key()})
    with session_factory()() as db:
        nos = sorted(db.execute(select(Receipt.receipt_no).where(Receipt.store_id == w.s1)).scalars())
    assert nos == [1, 2, 3, 4]


def test_payment_amount_must_match_and_card_needs_terminal(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w)
    cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "10"}], "idempotency_key": key()}, expect=400)
    r = cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "card", "amount": "18"}], "idempotency_key": key()}, expect=400)
    assert r["detail"]["code"] == "terminal_required"


def test_06_consumption_rules(w):
    cashier = w.pin(w.tok_pos1, "0101")
    # beneficiary within allowance (40) -> approved
    o = new_order(cashier, w)
    r = cashier.post(f"/api/orders/{o['id']}/consumption", {"beneficiary_id": w.ben_hamid_id, "type": "management"})
    assert r["result"]["status"] == "approved" and r["order"]["status"] == "consumption"
    # cashier's own meal above own allowance (10) -> pending approval, cannot self-approve
    o = new_order(cashier, w)
    r = cashier.post(f"/api/orders/{o['id']}/consumption", {"beneficiary_id": w.ben_cashier_id})
    assert r["result"]["status"] == "pending"
    cashier.post(f"/api/approvals/{r['result']['approval_id']}/decide", {"approve": True, "secret": "1234"}, expect=403)
    # owner denies -> order must be paid
    owner = w.owner()
    owner.post(f"/api/approvals/{r['result']['approval_id']}/decide", {"approve": False, "secret": "9999"})
    assert cashier.get(f"/api/orders/{o['id']}")["status"] == "draft"
    # unknown beneficiary -> blocked
    o = new_order(cashier, w)
    cashier.post(f"/api/orders/{o['id']}/consumption", {"beneficiary_id": 9999}, expect=403)


def test_12_platform_order_duplicate_external_id(w):
    cashier = w.pin(w.tok_pos1, "0101")
    body = {"store_id": w.s1, "source": "talabat", "external_order_id": "6846",
            "lines": [{"item_id": w.items[w.s1]["pasta"]}]}
    o = cashier.post("/api/orders", body)
    assert o["total"] == "40.00"  # talabat channel price
    r = cashier.post("/api/orders", body, expect=409)
    assert r["detail"]["code"] == "duplicate_external_id"
    assert alerts("duplicate_external_id")
    cashier.post("/api/orders", {**body, "external_order_id": ""}, expect=400)
    paid = cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "platform", "amount": "40.00"}],
                                                       "idempotency_key": key()})
    assert paid["payments"][0]["platform"] == "talabat"


def test_13_printer_failure_is_not_reported_as_success(w, client):
    from tests.conftest import Actor

    cashier = w.pin(w.tok_pos1, "0101")
    new_order(cashier, w, send_to_kitchen=True)
    bridge = Actor(client, w.tok_bridge1, "bridge")
    jobs = bridge.get("/api/print/jobs")
    assert len(jobs) == 1
    for _ in range(3):
        bridge.post(f"/api/print/jobs/{jobs[0]['id']}/ack", {"ok": False, "error": "printer offline"})
    with session_factory()() as db:
        job = db.get(PrintJob, jobs[0]["id"])
        assert job.status == "failed" and job.sent_at is None
    assert alerts("print_failed")
    bridge.post(f"/api/print/jobs/{jobs[0]['id']}/ack", {"ok": True})
    with session_factory()() as db:
        assert db.get(PrintJob, jobs[0]["id"]).status == "sent_to_printer"
    # cashier devices cannot use the bridge API
    cashier.get("/api/print/jobs", expect=403)


def test_18_three_stores_at_once(w):
    actors = [(w.pin(w.tok_pos1, "0101"), w.s1), (w.pin(w.tok_pos2, "0201"), w.s2), (w.pin(w.tok_pos3, "0301"), w.s3)]
    for a, sid in actors:
        o = new_order(a, w, store=sid)
        a.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "18.00"}], "idempotency_key": key()})
    dash = w.owner().get("/api/dashboard")
    assert [t["net_sales"] for t in dash["stores"]] == ["18.00", "18.00", "18.00"]
    assert dash["total"]["net_sales"] == "54.00"
    # a cashier cannot sell in another store
    a1 = actors[0][0]
    a1.post("/api/orders", {"store_id": w.s2, "lines": []}, expect=403)


def test_29_pay_first_then_kitchen_and_extra_round(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w, source="drive_thru", car_plate="AD 5 777")
    o = cashier.post(f"/api/orders/{o['id']}/lines", {"item_id": w.items[w.s1]["acai"]})
    o = cashier.post(f"/api/orders/{o['id']}/kitchen")
    assert len(o["rounds"]) == 1
    o = cashier.post(f"/api/orders/{o['id']}/lines", {"item_id": w.items[w.s1]["coffee"]})
    o = cashier.post(f"/api/orders/{o['id']}/kitchen")
    assert [r["round_no"] for r in o["rounds"]] == [1, 2]
    paid = cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": o["total"]}],
                                                       "idempotency_key": key()})
    assert paid["status"] == "paid"
    # pay-first: paid order, then kitchen
    o2 = new_order(cashier, w)
    cashier.post(f"/api/orders/{o2['id']}/pay", {"allocations": [{"method": "cash", "amount": "18.00"}], "idempotency_key": key()})
    o2 = cashier.post(f"/api/orders/{o2['id']}/kitchen")
    assert o2["status"] == "paid" and len(o2["rounds"]) == 1
    # paid orders cannot get new lines
    cashier.post(f"/api/orders/{o2['id']}/lines", {"item_id": w.items[w.s1]["coffee"]}, expect=409)


def test_30_payment_method_change_requires_approval(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w)
    paid = cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "18.00"}], "idempotency_key": key()})
    pid = paid["payments"][0]["id"]
    t1, _ = w.terminals[w.s1]
    r = cashier.post(f"/api/orders/{o['id']}/payment-change", {"payment_id": pid, "new_method": "card",
                                                              "terminal_id": t1, "reason": "customer paid by card"})
    assert r["result"]["status"] == "pending_approval"
    w.owner().post(f"/api/approvals/{r['result']['approval_id']}/decide", {"approve": True, "secret": "9999"})
    kinds = [(p["kind"], p["method"], p["amount"]) for p in cashier.get(f"/api/orders/{o['id']}")["payments"]]
    assert ("reversal", "cash", "-18.00") in kinds and ("payment", "card", "18.00") in kinds


def test_remake_keeps_charge_and_records_waste(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w, send_to_kitchen=True)
    line = o["lines"][0]["id"]
    o = cashier.post(f"/api/orders/{o['id']}/lines/{line}/remake", {"reason": "spilled"})
    assert o["total"] == "18.00" and o["waste_total"] == "18.00" and len(o["rounds"]) == 2


def test_reprint_counted_and_alerted(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w, send_to_kitchen=True)
    cashier.post(f"/api/orders/{o['id']}/reprint")
    o = cashier.post(f"/api/orders/{o['id']}/reprint")
    assert o["reprint_count"] == 2
    assert alerts("reprint_repeated")


def test_discount_needs_approval_by_default(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w)
    r = cashier.post(f"/api/orders/{o['id']}/discount", {"amount": "3", "reason": "regular"})
    assert r["result"]["status"] == "pending_approval"
    w.owner().post(f"/api/approvals/{r['result']['approval_id']}/decide", {"approve": True, "secret": "9999"})
    assert cashier.get(f"/api/orders/{o['id']}")["total"] == "15.00"


def test_order_search_by_car_plate_and_receipt(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = new_order(cashier, w, source="drive_thru", car_plate="SHJ 3 4567")
    cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "cash", "amount": "18.00"}], "idempotency_key": key()})
    assert cashier.get("/api/orders?q=4567")[0]["id"] == o["id"]
    assert cashier.get("/api/orders?q=OFF-000001")[0]["id"] == o["id"]
