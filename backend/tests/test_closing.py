"""Cash, withdrawals, consumption and daily closing (prompt tests 7-11, 20-22, 27, 28, 33, 34)."""
import io
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.db import session_factory
from app.models import Alert, BusinessDay, Closing, Store
from app.services import jobs


def key():
    return uuid.uuid4().hex


def pay_item(cashier, w, item, method="cash", terminal=None, store=None):
    store = store or w.s1
    o = cashier.post("/api/orders", {"store_id": store, "lines": [{"item_id": w.items[store][item]}]})
    alloc = {"method": method, "amount": o["total"]}
    if terminal:
        alloc["terminal_id"] = terminal
    return cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [alloc], "idempotency_key": key()})


def alerts(type_):
    with session_factory()() as db:
        return db.execute(select(Alert).where(Alert.type == type_)).scalars().all()


def count_body(amount_map):
    return {"breakdown": amount_map}


def test_09_closing_ok_and_blind_count(w):
    cashier = w.pin(w.tok_pos1, "0101")
    pay_item(cashier, w, "pasta")  # 35 cash
    t1, _ = w.terminals[w.s1]
    pay_item(cashier, w, "coffee", "card", t1)  # 9 card
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    assert c["revealed"] is False and "expected_cash" not in c["figures"] and "cash_sales" not in c["figures"]
    assert c["registers"]["receipts"][0]["receipt_number"] == "OFF-000001"
    c = cashier.post(f"/api/closings/{c['id']}/count", count_body({"20": 1, "10": 1, "5": 1}))
    assert c["revealed"] is True and c["figures"]["expected_cash"] == "35.00" and c["figures"]["variance"] == "0.00"
    cashier.post(f"/api/closings/{c['id']}/z-reports", {"terminal_id": t1, "total": "9.00", "txn_count": 1})
    c = cashier.post(f"/api/closings/{c['id']}/submit", {"declared_net_sales": "44"})
    assert c["status"] == "submitted_ok" and c["figures"]["net_sales"] == "44.00"
    # submitted closing cannot be changed
    cashier.post(f"/api/closings/{c['id']}/count", count_body({"50": 1}), expect=409)
    # next sale goes to the next business day
    pay_item(cashier, w, "coffee")
    with session_factory()() as db:
        days = db.execute(select(BusinessDay).where(BusinessDay.store_id == w.s1).order_by(BusinessDay.business_date)).scalars().all()
        assert len(days) == 2 and days[0].status == "closed" and days[1].business_date == days[0].business_date + timedelta(days=1)
    # PDF (test 20)
    owner = w.owner()
    r = owner.get(f"/api/closings/{c['id']}/pdf")
    assert r.headers["content-type"] == "application/pdf" and r.content[:4] == b"%PDF"
    from app.services.pdf import closing_html

    with session_factory()() as db:
        html = closing_html(db, db.get(Store, w.s1), db.get(Closing, c["id"]))
    assert "44.00" in html and "فواتير اليوم" in html and "OFF-000001" in html


def test_27_sample_sheet_1_december_is_blocked_with_arabic_message(w):
    """1 Dec paper sheet: opening 4, cash sales 1562, card 3516, cash-outs 1484 -> expected 82, counted 54, short 28."""
    with session_factory()() as db:
        store = db.get(Store, w.s1)
        prev = BusinessDay(store_id=store.id, business_date=date(2026, 11, 30), opened_at=datetime(2026, 11, 30, 6, tzinfo=UTC),
                           status="closed", closed_at=datetime(2026, 11, 30, 21, tzinfo=UTC))
        db.add(prev)
        db.flush()
        db.add(Closing(store_id=store.id, business_day_id=prev.id, business_date=prev.business_date, status="acknowledged",
                       counted_cash=Decimal("4"), count_submitted_at=prev.closed_at))
        db.commit()
    cashier = w.pin(w.tok_pos1, "0101")
    t1, t2 = w.terminals[w.s1]
    pay_item(cashier, w, "big")  # 1562 cash
    pay_item(cashier, w, "t1", "card", t1)  # 1617
    pay_item(cashier, w, "t2", "card", t2)  # 1899
    for typ, amount, extra in (("supplier_purchase", "150", {"supplier_name": "Ali Borman Fruits & Veg"}),
                               ("supplier_purchase", "49", {"supplier_name": "Al Furath Water"}),
                               ("operating_expense", "50", {"description": "Petrol"}),
                               ("supplier_purchase", "190", {"supplier_name": "Capital Market"}),
                               ("overtime", "30", {"person_name": "Abdulrahman"}),
                               ("overtime", "45", {"person_name": "Maikel"}),
                               ("overtime", "50", {"person_name": "Kader"}),
                               ("advance", "100", {"person_name": "Siraj"}),
                               ("float_adjust", "70", {"description": "yesterday change"}),
                               ("wage", "300", {"person_name": "Munna (weekly)"})):
        cashier.post("/api/cash/movements", {"store_id": w.s1, "type": typ, "amount": amount, **extra})
    cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "withdrawal", "amount": "450",
                                         "person_user_id": w.partner_id})
    partner = w.partner_actor()
    partner.post(f"/api/cash/movements/{partner.get('/api/cash/my-withdrawals')[0]['id']}/confirm", {"secret": "1234"})
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    c = cashier.post(f"/api/closings/{c['id']}/count", count_body({"50": 1, "1": 4}))  # 54
    f = c["figures"]
    assert f["opening_cash"] == "4.00" and f["cashouts"] == "1034.00" and f["withdrawals_confirmed"] == "450.00"
    assert f["expected_cash"] == "82.00" and f["variance"] == "-28.00"
    cashier.post(f"/api/closings/{c['id']}/z-reports", {"terminal_id": t1, "total": "1617.00", "txn_count": 1})
    cashier.post(f"/api/closings/{c['id']}/z-reports", {"terminal_id": t2, "total": "1899.00", "txn_count": 1})
    r = cashier.post(f"/api/closings/{c['id']}/submit", {}, expect=409)
    assert r["detail"]["ar"] == ("لا يمكن اعتماد الإقفال: حسب الفواتير المسجّلة اليوم يجب أن يكون في الدرج 82.00 درهم، "
                                 "والمبلغ المعدود 54.00 درهم، والعجز 28.00 درهم.")
    assert r["detail"]["shortage"] == "28.00"
    cashier.post(f"/api/closings/{c['id']}/submit", {"force": True}, expect=400)  # explanation required
    c = cashier.post(f"/api/closings/{c['id']}/submit", {"force": True, "explanation": "لا أعرف السبب"})
    assert c["status"] == "submitted_shortage"
    owner = w.owner()
    appr = [a for a in owner.get("/api/approvals") if a["type"] == "shortage"][0]
    assert appr["amount"] == "28.00"
    owner.post(f"/api/approvals/{appr['id']}/decide", {"approve": True, "note": "deduct from cashier", "secret": "9999"})
    assert owner.get(f"/api/closings/{c['id']}")["status"] == "acknowledged"


def test_34_unconfirmed_withdrawal_counts_as_shortage_until_confirmed(w):
    cashier = w.pin(w.tok_pos1, "0101")
    pay_item(cashier, w, "pasta")  # 35
    cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "withdrawal", "amount": "30",
                                         "person_user_id": w.partner_id})
    assert alerts("withdrawal_unconfirmed")
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    c = cashier.post(f"/api/closings/{c['id']}/count", count_body({"5": 1}))
    assert c["figures"]["expected_cash"] == "35.00" and c["figures"]["withdrawals_unconfirmed"] == "30.00"
    r = cashier.post(f"/api/closings/{c['id']}/submit", {}, expect=409)
    assert any("غير مؤكدة" in x["ar"] for x in r["detail"]["causes"])
    # the cashier cannot confirm a partner's withdrawal
    mv = cashier.get(f"/api/cash/movements?store_id={w.s1}")[0]
    cashier.post(f"/api/cash/movements/{mv['id']}/confirm", {"secret": "1234"}, expect=403)
    partner = w.partner_actor()
    partner.post(f"/api/cash/movements/{mv['id']}/confirm", {"secret": "bad"}, expect=401)
    partner.post(f"/api/cash/movements/{mv['id']}/confirm", {"secret": "1234"})
    c = cashier.get(f"/api/closings/{c['id']}")
    assert c["figures"]["expected_cash"] == "5.00" and c["figures"]["variance"] == "0.00"
    assert cashier.post(f"/api/closings/{c['id']}/submit", {})["status"] == "submitted_ok"


def test_08_cashout_above_limit_and_self_payment_need_approval(w):
    cashier = w.pin(w.tok_pos1, "0101")
    m = cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "operating_expense", "amount": "600",
                                             "description": "AC repair"})
    assert m["status"] == "pending_approval"
    m2 = cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "overtime", "amount": "40",
                                              "person_user_id": w.cashier_id})
    assert m2["status"] == "pending_approval"
    cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "wage", "amount": "40"}, expect=400)
    cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "supplier_purchase", "amount": "40"}, expect=400)
    owner = w.owner()
    pend = [a for a in owner.get("/api/approvals") if a["type"] == "cashout"]
    assert len(pend) == 2
    owner.post(f"/api/approvals/{pend[0]['id']}/decide", {"approve": False, "secret": "9999"})
    assert alerts("cashout_denied")


def test_33_overtime_without_attendance_alerts(w):
    cashier = w.pin(w.tok_pos1, "0101")
    cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "overtime", "amount": "45",
                                         "person_user_id": w.cashier2_id})
    assert alerts("overtime_no_attendance")
    kader = w.pin(w.tok_pos1b, "0102")
    kader.post("/api/shifts/open", {"store_id": w.s1})
    n = len(alerts("overtime_no_attendance"))
    cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "overtime", "amount": "45",
                                         "person_user_id": w.cashier2_id})
    assert len(alerts("overtime_no_attendance")) == n


def test_11_z_report_mismatch_and_card_rung_as_cash_hint(w):
    cashier = w.pin(w.tok_pos1, "0101")
    t1, t2 = w.terminals[w.s1]
    pay_item(cashier, w, "pasta", "card", t1)
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    cashier.post(f"/api/closings/{c['id']}/count", count_body({}))
    cashier.post(f"/api/closings/{c['id']}/z-reports", {"terminal_id": t1, "total": "20.00", "txn_count": 1})
    cashier.post(f"/api/closings/{c['id']}/z-reports", {"terminal_id": t1, "total": "20.00"}, expect=409)
    cashier.post(f"/api/closings/{c['id']}/submit", {})
    mism = alerts("card_mismatch")
    assert mism and mism[0].data["z"] == "20.00" and mism[0].data["recorded"] == "35.00"
    assert alerts("evidence_gap")


def test_12_platform_totals_mismatch(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = cashier.post("/api/orders", {"store_id": w.s1, "source": "talabat", "external_order_id": "6845",
                                     "lines": [{"item_id": w.items[w.s1]["pasta"]}]})
    cashier.post(f"/api/orders/{o['id']}/pay", {"allocations": [{"method": "platform", "amount": "40.00"}],
                                                "idempotency_key": key()})
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    cashier.post(f"/api/closings/{c['id']}/count", count_body({}))
    cashier.post(f"/api/closings/{c['id']}/platforms", {"platform": "talabat", "total": "564.42", "order_count": 12})
    cashier.post(f"/api/closings/{c['id']}/submit", {})
    assert alerts("platform_mismatch")


def test_07_unpaid_kitchen_order_alert_and_blocks_reconciled_closing(w):
    cashier = w.pin(w.tok_pos1, "0101")
    o = cashier.post("/api/orders", {"store_id": w.s1, "source": "drive_thru", "car_plate": "A 1",
                                     "lines": [{"item_id": w.items[w.s1]["coffee"]}], "send_to_kitchen": True})
    with session_factory()() as db:
        jobs.run_once(db, datetime.now(UTC) + timedelta(minutes=31))
    al = alerts("unpaid_kitchen_order")
    assert al and al[0].data["order_id"] == o["id"]
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    assert c["open_items"]["open_kitchen_orders"][0]["number"] == o["number"]
    cashier.post(f"/api/closings/{c['id']}/count", count_body({}))
    r = cashier.post(f"/api/closings/{c['id']}/submit", {}, expect=409)
    assert r["detail"]["code"] == "closing_blocked"
    c = cashier.post(f"/api/closings/{c['id']}/submit", {"force": True, "explanation": "customer drove off"})
    assert c["status"] == "submitted_exceptions"


def test_surplus_is_recorded_and_alerted(w):
    cashier = w.pin(w.tok_pos1, "0101")
    pay_item(cashier, w, "coffee")
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    cashier.post(f"/api/closings/{c['id']}/count", count_body({"20": 1}))
    c = cashier.post(f"/api/closings/{c['id']}/submit", {})
    assert c["status"] == "submitted_surplus" and alerts("closing_surplus")


def test_recount_is_recorded_and_revision_versions(w):
    cashier = w.pin(w.tok_pos1, "0101")
    pay_item(cashier, w, "coffee")
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    cashier.post(f"/api/closings/{c['id']}/count", count_body({"5": 1}))
    c = cashier.post(f"/api/closings/{c['id']}/count", count_body({"5": 1, "1": 4}))
    assert len(c["counts_history"]) == 2 and c["counts_history"][1]["recount"] is True
    c = cashier.post(f"/api/closings/{c['id']}/submit", {})
    manager = w.manager_actor()
    new = manager.post(f"/api/closings/{c['id']}/revise", {"note": "Z typed wrong"})
    assert new["version"] == 2 and new["status"] == "draft"
    assert manager.get(f"/api/closings/{c['id']}")["status"] == "superseded"


def test_21_expense_with_photo(w):
    cashier = w.pin(w.tok_pos1, "0101")
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 100
    r = cashier.c.post("/api/files", headers=cashier.headers, files={"file": ("bill.png", io.BytesIO(png), "image/png")})
    assert r.status_code == 200
    fid = r.json()["id"]
    m = cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "supplier_purchase", "amount": "150",
                                             "supplier_name": "Ali Borman", "invoice_no": "1402", "invoice_total": "167.90",
                                             "vat_amount": "8.00", "photo_file_id": fid})
    assert m["has_evidence"] and m["supplier_name"] == "Ali Borman"
    cashier.post("/api/cash/movements", {"store_id": w.s1, "type": "supplier_purchase", "amount": "10",
                                         "supplier_name": "Ali Borman", "invoice_no": "1402"})
    assert alerts("duplicate_invoice")
    rep = w.owner().get(f"/api/reports/money?start=2020-01-01&end=2100-01-01")
    assert rep["supplier_balances"]["Ali Borman"]["outstanding"] == "17.90"
    bad = cashier.c.post("/api/files", headers=cashier.headers, files={"file": ("x.exe", io.BytesIO(b"MZ"), "application/x-msdownload")})
    assert bad.status_code == 400


def test_22_shift_handover(w):
    a = w.pin(w.tok_pos1, "0101")
    sh = a.post("/api/shifts/open", {"store_id": w.s1})
    assert a.post("/api/shifts/open", {"store_id": w.s1})["id"] == sh["id"]
    b = w.pin(w.tok_pos1b, "0102")
    b.post(f"/api/shifts/{sh['id']}/close", {}, expect=403)
    closed = a.post(f"/api/shifts/{sh['id']}/close", {"handover_to": w.cashier2_id, "handover_count": "120"})
    assert closed["status"] == "closed"


def test_manual_consumption_for_loyverse_stores(w):
    cashier = w.pin(w.tok_pos1, "0101")
    r = cashier.post("/api/consumption", {"store_id": w.s1, "beneficiary_id": w.ben_hamid_id, "amount": "34",
                                          "items_text": "باستا"})
    assert r["status"] == "approved"
    r = cashier.post("/api/consumption", {"store_id": w.s1, "beneficiary_id": w.ben_hamid_id, "amount": "20",
                                          "items_text": "قهوة"})
    assert r["status"] == "pending"  # 54 > allowance 40
    c = cashier.get(f"/api/closings/current?store_id={w.s1}")
    assert c["figures"]["consumption_total"] == "54.00" and len(c["registers"]["consumption"]) == 2
