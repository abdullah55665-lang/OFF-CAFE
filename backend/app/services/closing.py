"""Daily closing (section 10): the paper sheet, calculated by SALMA.

Expected cash = Opening cash + Cash sales + Cash pay-ins − Cash refunds − All cash-outs
                (including confirmed owner/partner withdrawals)
Variance       = Counted cash − Expected cash
Evidence-based = Card Z totals + Platform totals + Bank transfers + (Counted − Opening)
                 + Cash-outs − Pay-ins + Cash refunds
"""
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import Ctx
from ..deps import require_store_device
from ..enums import CASH_DENOMINATIONS, ORDER_SOURCES, PLATFORM_SOURCES
from ..errors import fail
from ..models import (
    Approval,
    BusinessDay,
    CashMovement,
    Closing,
    ConsumptionEntry,
    ExtReceipt,
    Order,
    Payment,
    PlatformTotal,
    Receipt,
    Store,
    Terminal,
    User,
    ZReport,
)
from ..serialize import D, out
from .alerts import raise_alert
from .audit import log_event
from .business_day import current_day, get_or_open_day
from .events import emit
from .permissions import require

ZERO = Decimal("0")


def _sum(values) -> Decimal:
    return sum((Decimal(v) for v in values), ZERO)


def previous_counted(db: Session, store: Store, day: BusinessDay) -> Decimal:
    prev = db.execute(
        select(Closing).where(Closing.store_id == store.id, Closing.business_date < day.business_date,
                              Closing.status.notin_(("draft", "superseded")))
        .order_by(Closing.business_date.desc(), Closing.version.desc())
    ).scalars().first()
    return prev.counted_cash if prev and prev.counted_cash is not None else ZERO


def compute(db: Session, store: Store, day: BusinessDay, closing: Closing | None = None) -> dict:
    f: dict = {"sales_source": store.sales_source}
    card_by_terminal: dict[str, Decimal] = defaultdict(lambda: ZERO)
    card_count_by_terminal: dict[str, int] = defaultdict(int)
    platform_recorded: dict[str, Decimal] = defaultdict(lambda: ZERO)
    platform_count: dict[str, int] = defaultdict(int)
    by_source: dict[str, dict] = {}
    if store.sales_source == "loyverse":
        recs = db.execute(select(ExtReceipt).where(ExtReceipt.store_id == store.id,
                                                   ExtReceipt.business_date == day.business_date)).scalars().all()
        sales = [r for r in recs if r.receipt_type == "SALE" and r.cancelled_at is None]
        refunds = [r for r in recs if r.receipt_type == "REFUND" and r.cancelled_at is None]
        cancelled = [r for r in recs if r.cancelled_at is not None]
        f["gross_sales"] = _sum(r.total + r.discount for r in sales)
        f["discounts"] = _sum(r.discount for r in sales)
        f["refunds"] = _sum(r.total for r in refunds)
        f["cash_sales"] = _sum(r.cash_amount for r in sales)
        f["cash_refunds"] = _sum(r.cash_amount for r in refunds)
        card_by_terminal["all"] = _sum(r.card_amount for r in sales) - _sum(r.card_amount for r in refunds)
        card_count_by_terminal["all"] = sum(1 for r in sales if r.card_amount > 0)
        f["bank_sales"] = ZERO
        f["other_sales"] = _sum(r.other_amount for r in sales) - _sum(r.other_amount for r in refunds)
        f["order_count"] = len(sales)
        f["refund_count"] = len(refunds)
        f["cancelled_count"] = len(cancelled)
        f["cancelled_value"] = _sum(r.total for r in cancelled)
        f["open_kitchen_orders"] = []
    else:
        orders = db.execute(select(Order).where(Order.business_day_id == day.id)).scalars().all()
        paid = [o for o in orders if o.paid_total > 0]
        f["gross_sales"] = _sum(o.subtotal for o in paid)
        f["discounts"] = _sum(o.discount for o in paid)
        pays = db.execute(select(Payment).where(Payment.business_day_id == day.id)).scalars().all()
        f["refunds"] = -_sum(p.amount for p in pays if p.kind == "refund")
        f["cash_sales"] = _sum(p.amount for p in pays if p.method == "cash" and p.kind in ("payment", "reversal"))
        f["cash_refunds"] = -_sum(p.amount for p in pays if p.method == "cash" and p.kind == "refund")
        for p in pays:
            if p.method == "card":
                card_by_terminal[str(p.terminal_id)] += p.amount
                if p.kind == "payment":
                    card_count_by_terminal[str(p.terminal_id)] += 1
                elif p.kind == "reversal":
                    card_count_by_terminal[str(p.terminal_id)] -= 1
            elif p.method == "platform":
                platform_recorded[p.platform] += p.amount
        f["bank_sales"] = _sum(p.amount for p in pays if p.method == "bank")
        f["other_sales"] = ZERO
        for o in paid:
            if o.source in PLATFORM_SOURCES:
                platform_count[o.source] += 1
                if not any(p.method == "platform" for p in o.payments):
                    # paid at the counter (cash/card) but still a platform order
                    pass
        for o in orders:
            src = by_source.setdefault(o.source, {"count": 0, "net": ZERO, "cancelled": 0})
            if o.paid_total > 0:
                src["count"] += 1
                src["net"] += o.paid_total - o.refunded_total
            if o.status == "cancelled":
                src["cancelled"] += 1
        f["order_count"] = len(paid)
        f["refund_count"] = sum(1 for o in orders if o.refunded_total > 0)
        cancelled = [o for o in orders if o.status == "cancelled" and o.first_kitchen_at is not None]
        f["cancelled_count"] = len(cancelled)
        f["cancelled_value"] = _sum(
            _sum(l.line_total for l in o.lines if l.kitchen_round_id) for o in cancelled)
        f["open_kitchen_orders"] = [
            {"id": o.id, "number": o.number, "total": o.total, "status": o.status, "car_plate": o.car_plate,
             "source": o.source}
            for o in orders if o.status in ("draft", "in_kitchen") and o.rounds
        ]
    f["net_sales"] = f["gross_sales"] - f["discounts"] - f["refunds"]
    f["card_sales"] = _sum(card_by_terminal.values())
    f["platform_sales"] = _sum(platform_recorded.values())
    f["by_source"] = by_source
    f["vat"] = (f["net_sales"] * Decimal(5) / Decimal(105)).quantize(Decimal("0.01"))

    cons = db.execute(select(ConsumptionEntry).where(ConsumptionEntry.store_id == store.id,
                                                     ConsumptionEntry.business_date == day.business_date,
                                                     ConsumptionEntry.status != "denied")).scalars().all()
    f["consumption_total"] = _sum(c.amount for c in cons)
    f["consumption_pending"] = _sum(c.amount for c in cons if c.status == "pending")

    mvs = db.execute(select(CashMovement).where(CashMovement.business_day_id == day.id)).scalars().all()
    cash_mvs = [m for m in mvs if m.payment_method == "cash"]
    counted_status = ("recorded", "confirmed")
    f["cashouts"] = _sum(m.amount for m in cash_mvs if m.direction == "out" and m.type != "withdrawal"
                         and m.status in counted_status)
    f["withdrawals_confirmed"] = _sum(m.amount for m in cash_mvs if m.type == "withdrawal" and m.status == "confirmed")
    f["withdrawals_unconfirmed"] = _sum(m.amount for m in cash_mvs if m.type == "withdrawal" and m.status == "unconfirmed")
    f["cashouts_pending"] = _sum(m.amount for m in cash_mvs if m.status == "pending_approval")
    f["payins"] = _sum(m.amount for m in cash_mvs if m.direction == "in" and m.status in counted_status)
    f["noncash_expenses"] = _sum(m.amount for m in mvs if m.payment_method != "cash" and m.status in counted_status)
    f["cashouts_without_evidence"] = sum(1 for m in mvs if m.type in ("supplier_purchase", "operating_expense",
                                                                       "reimbursement") and not m.photo_file_id)
    f["opening_cash"] = closing.opening_cash if closing is not None else previous_counted(db, store, day)
    f["expected_cash"] = (f["opening_cash"] + f["cash_sales"] + f["payins"] - f["cash_refunds"]
                          - f["cashouts"] - f["withdrawals_confirmed"])

    # Card machines and platforms entered at closing
    terminals = db.execute(select(Terminal).where(Terminal.store_id == store.id, Terminal.active.is_(True))
                           .order_by(Terminal.id)).scalars().all()
    zs = db.execute(select(ZReport).where(ZReport.closing_id == closing.id)).scalars().all() if closing else []
    zmap = {z.terminal_id: z for z in zs}
    f["machines"] = []
    for t in terminals:
        key = str(t.id) if store.sales_source == "salma" else "all"
        z = zmap.get(t.id)
        f["machines"].append({
            "terminal_id": t.id, "name": t.name, "tid": t.tid,
            "z_total": z.total if z else None, "z_count": z.txn_count if z else None,
            "batch_no": z.batch_no if z else None, "photo_file_id": z.photo_file_id if z else None,
            "recorded_total": card_by_terminal.get(key, ZERO) if store.sales_source == "salma" else None,
            "recorded_count": card_count_by_terminal.get(key, 0) if store.sales_source == "salma" else None,
        })
    f["z_total"] = _sum(z.total for z in zs)
    if store.sales_source == "loyverse":
        f["card_check"] = {"recorded": card_by_terminal.get("all", ZERO), "z_total": f["z_total"],
                           "difference": f["z_total"] - card_by_terminal.get("all", ZERO)}
    pts = db.execute(select(PlatformTotal).where(PlatformTotal.closing_id == closing.id)).scalars().all() if closing else []
    pmap = {p.platform: p for p in pts}
    f["platforms"] = []
    for plat in sorted(PLATFORM_SOURCES):
        p = pmap.get(plat)
        f["platforms"].append({
            "platform": plat, "label": ORDER_SOURCES[plat], "entered_total": p.total if p else None,
            "entered_count": p.order_count if p else None,
            "recorded_total": by_source.get(plat, {}).get("net", ZERO) if store.sales_source == "salma" else None,
            "recorded_count": by_source.get(plat, {}).get("count", 0) if store.sales_source == "salma" else None,
        })
    f["platform_entered_total"] = _sum(p.total for p in pts)

    counted = closing.counted_cash if closing is not None else None
    if counted is not None:
        f["counted_cash"] = counted
        f["variance"] = counted - f["expected_cash"]
        platform_evidence = f["platform_entered_total"] if store.sales_source == "salma" else ZERO
        f["evidence_sales"] = (f["z_total"] + platform_evidence + f["bank_sales"]
                               + (counted - f["opening_cash"]) + f["cashouts"] + f["withdrawals_confirmed"]
                               - f["payins"] + f["cash_refunds"])
        f["evidence_gap"] = f["evidence_sales"] - f["net_sales"]
    return f


def open_items(db: Session, store: Store, day: BusinessDay, figures: dict) -> dict:
    pending = db.execute(select(Approval).where(Approval.store_id == store.id, Approval.status == "pending")).scalars().all()
    unconfirmed = db.execute(select(CashMovement).where(CashMovement.business_day_id == day.id,
                                                        CashMovement.type == "withdrawal",
                                                        CashMovement.status == "unconfirmed")).scalars().all()
    return {
        "open_kitchen_orders": figures.get("open_kitchen_orders", []),
        "pending_approvals": [{"id": a.id, "type": a.type, "amount": a.amount, "order_id": a.order_id} for a in pending],
        "unconfirmed_withdrawals": [{"id": m.id, "amount": m.amount, "person_user_id": m.person_user_id} for m in unconfirmed],
    }


def registers(db: Session, store: Store, day: BusinessDay) -> dict:
    users = dict(db.execute(select(User.id, User.full_name)).all())
    from ..models import Beneficiary, Supplier
    from .cash import movement_out

    suppliers = dict(db.execute(select(Supplier.id, Supplier.name)).all())
    bens = dict(db.execute(select(Beneficiary.id, Beneficiary.name)).all())
    mvs = db.execute(select(CashMovement).where(CashMovement.business_day_id == day.id)
                     .order_by(CashMovement.id)).scalars().all()
    cons = db.execute(select(ConsumptionEntry).where(ConsumptionEntry.store_id == store.id,
                                                     ConsumptionEntry.business_date == day.business_date)
                      .order_by(ConsumptionEntry.id)).scalars().all()
    receipts = []
    if store.sales_source == "salma":
        rows = db.execute(select(Receipt, Order).join(Order, Order.id == Receipt.order_id)
                          .where(Receipt.store_id == store.id, Receipt.business_date == day.business_date)
                          .order_by(Receipt.receipt_no)).all()
        for rec, o in rows:
            methods = sorted({p.method for p in o.payments if p.kind == "payment"})
            receipts.append({
                "receipt_number": rec.receipt_number, "kind": rec.kind, "order_id": o.id, "order_number": o.number,
                "time": rec.issued_at, "source": o.source, "employee": users.get(rec.issued_by),
                "device_id": rec.device_id, "car_plate": o.car_plate, "amount": rec.total, "methods": methods,
                "order_status": o.status,
            })
    else:
        rows = db.execute(select(ExtReceipt).where(ExtReceipt.store_id == store.id,
                                                   ExtReceipt.business_date == day.business_date)
                          .order_by(ExtReceipt.receipt_date)).scalars().all()
        for r in rows:
            receipts.append({
                "receipt_number": r.receipt_number, "kind": r.receipt_type.lower(), "time": r.receipt_date,
                "employee": r.employee_name, "device_id": r.pos_device_id, "amount": r.total,
                "methods": [p.get("name") for p in (r.payments or [])], "cancelled": r.cancelled_at is not None,
            })
    return {
        "cash_outs": [movement_out(m, users, suppliers) for m in mvs if m.direction == "out"],
        "pay_ins": [movement_out(m, users, suppliers) for m in mvs if m.direction == "in"],
        "consumption": [out({"id": c.id, "beneficiary": bens.get(c.beneficiary_id), "amount": c.amount,
                             "items": c.items_text, "type": c.type, "status": c.status, "note": c.note,
                             "order_id": c.order_id, "created_by": users.get(c.created_by), "time": c.created_at})
                        for c in cons],
        "receipts": out(receipts),
    }


HIDDEN_UNTIL_COUNT = ("cash_sales", "cash_refunds", "expected_cash", "card_sales", "machines_recorded")


def closing_view(db: Session, store: Store, closing: Closing, reveal: bool | None = None) -> dict:
    day = db.get(BusinessDay, closing.business_day_id)
    figures = closing.figures if closing.status not in ("draft",) and closing.figures else compute(db, store, day, closing)
    counted = closing.count_submitted_at is not None
    reveal = counted if reveal is None else reveal
    shown = dict(figures)
    if not reveal:
        for k in ("cash_sales", "cash_refunds", "expected_cash", "card_sales", "net_sales", "gross_sales",
                  "variance", "evidence_sales", "evidence_gap", "card_check"):
            shown.pop(k, None)
        shown["machines"] = [{k: v for k, v in m.items() if not k.startswith("recorded")} for m in figures.get("machines", [])]
        shown["platforms"] = [{k: v for k, v in p.items() if not k.startswith("recorded")} for p in figures.get("platforms", [])]
    users = dict(db.execute(select(User.id, User.full_name)).all())
    return out({
        "id": closing.id, "store_id": store.id, "store_name_ar": store.name_ar, "store_name_en": store.name_en,
        "business_date": closing.business_date, "version": closing.version, "status": closing.status,
        "day_status": day.status, "day_opened_at": day.opened_at, "day_closed_at": day.closed_at,
        "revealed": reveal, "counted": counted, "counted_cash": closing.counted_cash,
        "count_breakdown": closing.count_breakdown, "counts_history": closing.counts_history,
        "declared_net_sales": closing.declared_net_sales, "explanation": closing.explanation,
        "packaging": closing.packaging, "submitted_by": users.get(closing.submitted_by),
        "submitted_at": closing.submitted_at, "acknowledged_by": users.get(closing.acknowledged_by),
        "acknowledged_at": closing.acknowledged_at, "ack_note": closing.ack_note, "review_note": closing.review_note,
        "tolerance": store.shortage_tolerance, "denominations": CASH_DENOMINATIONS,
        "figures": shown, "open_items": open_items(db, store, day, figures), "registers": registers(db, store, day),
    })


def get_or_create_closing(db: Session, ctx: Ctx, store: Store, business_date=None) -> Closing:
    require(db, ctx.user, "closing.perform", store.id)
    if business_date is not None:
        day = db.execute(select(BusinessDay).where(BusinessDay.store_id == store.id,
                                                   BusinessDay.business_date == business_date)).scalar_one_or_none()
        if day is None:
            raise fail(404, "day_not_found", "لا يوجد يوم عمل بهذا التاريخ", "No business day on that date")
    else:
        day = current_day(db, store)
        if day is None:
            unclosed = db.execute(select(BusinessDay).where(BusinessDay.store_id == store.id,
                                                            BusinessDay.status == "unclosed")
                                  .order_by(BusinessDay.business_date)).scalars().first()
            day = unclosed or get_or_open_day(db, store)
    closing = db.execute(select(Closing).where(Closing.business_day_id == day.id, Closing.status != "superseded")
                         .order_by(Closing.version.desc())).scalars().first()
    if closing is None:
        closing = Closing(store_id=store.id, business_day_id=day.id, business_date=day.business_date, version=1,
                          status="draft", opening_cash=previous_counted(db, store, day))
        db.add(closing)
        db.flush()
        log_event(db, ctx, "closing.started", store_id=store.id, entity_type="closing", entity_id=closing.id,
                  business_date=day.business_date, after={"opening_cash": closing.opening_cash})
    return closing


def _draft(closing: Closing) -> None:
    if closing.status != "draft":
        raise fail(409, "closing_submitted", "تم إرسال هذا التقفيل ولا يمكن تعديله، أنشئ نسخة تصحيح",
                   "This closing was submitted and cannot be edited; create a correction version")


def submit_count(db: Session, ctx: Ctx, closing: Closing, breakdown: dict) -> Closing:
    require(db, ctx.user, "closing.perform", closing.store_id)
    require_store_device(ctx, closing.store_id)
    _draft(closing)
    total = ZERO
    clean = {}
    for denom, qty in (breakdown or {}).items():
        if denom not in CASH_DENOMINATIONS:
            raise fail(400, "bad_denomination", f"فئة غير معروفة: {denom}", f"Unknown denomination: {denom}")
        q = int(qty or 0)
        if q < 0:
            raise fail(400, "bad_qty", "العدد لا يمكن أن يكون سالباً", "Count cannot be negative")
        if q:
            clean[denom] = q
            total += Decimal(denom) * q
    now = datetime.now(UTC)
    history = list(closing.counts_history or [])
    history.append({"at": now.isoformat(), "by": ctx.user_id, "total": str(total), "breakdown": clean,
                    "recount": closing.count_submitted_at is not None})
    closing.counts_history = history
    closing.count_breakdown = clean
    closing.counted_cash = total
    closing.counted_by = ctx.user_id
    if closing.count_submitted_at is None:
        closing.count_submitted_at = now
    db.flush()
    log_event(db, ctx, "closing.counted", store_id=closing.store_id, entity_type="closing", entity_id=closing.id,
              after={"counted": total, "breakdown": clean, "recount": history[-1]["recount"]}, amount=total,
              business_date=closing.business_date)
    return closing


def add_z_report(db: Session, ctx: Ctx, closing: Closing, data: dict) -> ZReport:
    require(db, ctx.user, "closing.perform", closing.store_id)
    require_store_device(ctx, closing.store_id)
    _draft(closing)
    term = db.get(Terminal, data.get("terminal_id"))
    if term is None or term.store_id != closing.store_id:
        raise fail(400, "terminal_required", "اختر ماكينة البطاقة", "Choose the card machine")
    if db.execute(select(ZReport).where(ZReport.closing_id == closing.id, ZReport.terminal_id == term.id)).first():
        raise fail(409, "z_exists", "تم إدخال تقرير Z لهذه الماكينة مسبقاً", "A Z report for this machine is already entered")
    z = ZReport(closing_id=closing.id, store_id=closing.store_id, terminal_id=term.id, batch_no=data.get("batch_no"),
                txn_count=int(data.get("txn_count") or 0), total=D(data.get("total")),
                photo_file_id=data.get("photo_file_id"), entered_by=ctx.user_id)
    db.add(z)
    db.flush()
    log_event(db, ctx, "closing.z_report", store_id=closing.store_id, entity_type="closing", entity_id=closing.id,
              after={"terminal": term.name, "total": z.total, "count": z.txn_count, "batch": z.batch_no,
                     "photo": bool(z.photo_file_id)}, amount=z.total, business_date=closing.business_date)
    return z


def add_platform_total(db: Session, ctx: Ctx, closing: Closing, data: dict) -> PlatformTotal:
    require(db, ctx.user, "closing.perform", closing.store_id)
    require_store_device(ctx, closing.store_id)
    _draft(closing)
    plat = data.get("platform")
    if plat not in PLATFORM_SOURCES:
        raise fail(400, "bad_platform", "منصة غير معروفة", "Unknown platform")
    if db.execute(select(PlatformTotal).where(PlatformTotal.closing_id == closing.id,
                                              PlatformTotal.platform == plat)).first():
        raise fail(409, "platform_exists", "تم إدخال إجمالي هذه المنصة مسبقاً", "This platform total is already entered")
    p = PlatformTotal(closing_id=closing.id, store_id=closing.store_id, platform=plat,
                      order_count=int(data.get("order_count") or 0), total=D(data.get("total")),
                      photo_file_id=data.get("photo_file_id"), entered_by=ctx.user_id)
    db.add(p)
    db.flush()
    log_event(db, ctx, "closing.platform_total", store_id=closing.store_id, entity_type="closing",
              entity_id=closing.id, after={"platform": plat, "total": p.total, "count": p.order_count},
              amount=p.total, business_date=closing.business_date)
    return p


def shortage_message(expected: Decimal, counted: Decimal) -> tuple[str, str]:
    short = expected - counted
    ar = (f"لا يمكن اعتماد الإقفال: حسب الفواتير المسجّلة اليوم يجب أن يكون في الدرج {expected} درهم، "
          f"والمبلغ المعدود {counted} درهم، والعجز {short} درهم.")
    en = (f"Cannot approve: today's recorded receipts require AED {expected} in the drawer; "
          f"you counted AED {counted}; shortage AED {short}.")
    return ar, en


def likely_causes(figures: dict, items: dict) -> list[dict]:
    causes = []
    if items["pending_approvals"]:
        causes.append({"ar": "طلبات بانتظار الموافقة", "en": "Orders pending approval"})
    if figures.get("withdrawals_unconfirmed", ZERO) > 0:
        causes.append({"ar": f"سحوبات غير مؤكدة بقيمة {figures['withdrawals_unconfirmed']} درهم",
                       "en": f"Unconfirmed withdrawals of AED {figures['withdrawals_unconfirmed']}"})
    if figures.get("cashouts_pending", ZERO) > 0:
        causes.append({"ar": f"مصروفات بانتظار الموافقة بقيمة {figures['cashouts_pending']} درهم",
                       "en": f"Cash-outs pending approval: AED {figures['cashouts_pending']}"})
    for m in figures.get("machines", []):
        if m.get("z_total") is not None and m.get("recorded_total") is not None and m["z_total"] < m["recorded_total"]:
            causes.append({"ar": f"دفعات بطاقة مسجلة أكثر من تقرير ماكينة {m['name']} (ربما كاش سُجّل بطاقة)",
                           "en": f"More card payments recorded than machine {m['name']} Z report (cash rung as card?)"})
    if figures.get("open_kitchen_orders"):
        causes.append({"ar": "طلبات أُرسلت للمطبخ ولم تُدفع", "en": "Kitchen orders not paid"})
    return causes


def submit(db: Session, ctx: Ctx, closing: Closing, declared_net_sales=None, explanation: str | None = None,
           force: bool = False, packaging: dict | None = None) -> Closing:
    from .approvals import request_approval

    require(db, ctx.user, "closing.perform", closing.store_id)
    require_store_device(ctx, closing.store_id)
    _draft(closing)
    if closing.count_submitted_at is None or closing.counted_cash is None:
        raise fail(400, "count_required", "عدّ الدرج أولاً", "Count the drawer first")
    store = db.get(Store, closing.store_id)
    day = db.get(BusinessDay, closing.business_day_id)
    if packaging:
        closing.packaging = packaging
    figures = compute(db, store, day, closing)
    items = open_items(db, store, day, figures)
    variance = figures["variance"]
    tol = store.shortage_tolerance
    shortage = variance < -tol
    surplus = variance > tol
    has_exceptions = bool(items["open_kitchen_orders"] or items["pending_approvals"])
    if (shortage or has_exceptions) and not force:
        msg_ar, msg_en = shortage_message(figures["expected_cash"], figures["counted_cash"]) if shortage else (
            "لا يمكن اعتماد الإقفال: توجد طلبات مطبخ غير مدفوعة أو طلبات موافقة معلقة.",
            "Cannot approve: there are unpaid kitchen orders or pending approvals.")
        raise fail(409, "closing_blocked", msg_ar, msg_en, shortage=str(-variance) if shortage else "0",
                   expected=str(figures["expected_cash"]), counted=str(figures["counted_cash"]),
                   causes=out(likely_causes(figures, items)), open_items=out(items))
    if (shortage or has_exceptions) and not (explanation or "").strip():
        raise fail(400, "explanation_required", "اكتب شرحاً للعجز أو الاستثناءات قبل الإرسال",
                   "Write an explanation for the shortage or exceptions before submitting")
    if declared_net_sales not in (None, ""):
        closing.declared_net_sales = D(declared_net_sales)
    closing.explanation = explanation
    closing.figures = out(figures)
    closing.expected_cash = figures["expected_cash"]
    closing.variance = variance
    closing.net_sales = figures["net_sales"]
    closing.submitted_by = ctx.user_id
    closing.submitted_at = datetime.now(UTC)
    closing.device_id = ctx.device_id
    if shortage:
        closing.status = "submitted_shortage"
    elif has_exceptions:
        closing.status = "submitted_exceptions"
    elif surplus:
        closing.status = "submitted_surplus"
    else:
        closing.status = "submitted_ok"
    day.status = "closed"
    day.closed_at = closing.submitted_at
    db.flush()
    log_event(db, ctx, "closing.submitted", store_id=store.id, entity_type="closing", entity_id=closing.id,
              after={"status": closing.status, "expected": figures["expected_cash"], "counted": figures["counted_cash"],
                     "variance": variance, "net_sales": figures["net_sales"], "declared": closing.declared_net_sales},
              amount=variance, business_date=closing.business_date, reason=explanation)
    who = ctx.user.full_name
    if shortage:
        msg_ar, _ = shortage_message(figures["expected_cash"], figures["counted_cash"])
        request_approval(db, ctx, "shortage", store.id, amount=-variance, closing_id=closing.id,
                         reason_text=f"{msg_ar}\n{explanation}")
    elif has_exceptions:
        raise_alert(db, store_id=store.id, level="high", type="closing_exceptions",
                    title_ar=f"تقفيل {closing.business_date} أُرسل مع استثناءات",
                    title_en=f"Closing {closing.business_date} submitted with exceptions",
                    body_ar=f"الكاشير: {who}\n{explanation}", data={"closing_id": closing.id})
    elif surplus:
        raise_alert(db, store_id=store.id, level="medium", type="closing_surplus",
                    title_ar=f"زيادة في الدرج {variance} درهم ({closing.business_date})",
                    title_en=f"Drawer surplus AED {variance} ({closing.business_date})",
                    data={"closing_id": closing.id})
    _post_submit_checks(db, store, closing, figures)
    emit(db, "closing.submitted", store.id, {"closing_id": closing.id, "status": closing.status,
                                             "business_date": str(closing.business_date)})
    from .reports import send_daily_report

    send_daily_report(db, store, closing)
    return closing


def _post_submit_checks(db: Session, store: Store, closing: Closing, f: dict) -> None:
    for m in f["machines"]:
        if m["recorded_total"] is not None:
            recorded = Decimal(m["recorded_total"])
            if m["z_total"] is None and recorded > 0:
                raise_alert(db, store_id=store.id, level="high", type="z_missing",
                            title_ar=f"لم يُدخل تقرير Z لماكينة {m['name']} رغم وجود دفعات بطاقة {recorded} درهم",
                            title_en=f"No Z report for machine {m['name']} although AED {recorded} card payments were recorded",
                            data={"closing_id": closing.id, "terminal_id": m["terminal_id"]})
            elif m["z_total"] is not None and Decimal(m["z_total"]) != recorded:
                diff = Decimal(m["z_total"]) - recorded
                raise_alert(db, store_id=store.id, level="high", type="card_mismatch",
                            title_ar=f"فرق بين تقرير Z لماكينة {m['name']} والبطاقات المسجلة: {diff} درهم",
                            title_en=f"Machine {m['name']} Z report differs from recorded card payments by AED {diff}",
                            data={"closing_id": closing.id, "terminal_id": m["terminal_id"], "z": str(m["z_total"]),
                                  "recorded": str(recorded)})
            if m["z_count"] is not None and m["recorded_count"] is not None and m["z_count"] != m["recorded_count"]:
                raise_alert(db, store_id=store.id, level="medium", type="card_count_mismatch",
                            title_ar=f"عدد عمليات ماكينة {m['name']} ({m['z_count']}) لا يطابق المسجل ({m['recorded_count']})",
                            title_en=f"Machine {m['name']} transaction count {m['z_count']} vs recorded {m['recorded_count']}",
                            data={"closing_id": closing.id})
    if "card_check" in f and f["z_total"] and f["card_check"]["difference"] != 0:
        raise_alert(db, store_id=store.id, level="high", type="card_mismatch",
                    title_ar=f"فرق بين تقارير Z وبطاقات Loyverse: {f['card_check']['difference']} درهم",
                    title_en=f"Z reports differ from Loyverse card payments by AED {f['card_check']['difference']}",
                    data={"closing_id": closing.id})
    for p in f["platforms"]:
        if p["entered_total"] is not None and p["recorded_total"] is not None:
            diff = Decimal(p["entered_total"]) - Decimal(p["recorded_total"])
            if diff != 0 or (p["entered_count"] or 0) != (p["recorded_count"] or 0):
                raise_alert(db, store_id=store.id, level="high", type="platform_mismatch",
                            title_ar=f"فرق في {p['label'][0]}: الجهاز {p['entered_total']} ({p['entered_count']} طلب) مقابل المسجل {p['recorded_total']} ({p['recorded_count']} طلب)",
                            title_en=f"{p['label'][1]} mismatch: terminal {p['entered_total']} ({p['entered_count']}) vs recorded {p['recorded_total']} ({p['recorded_count']})",
                            data={"closing_id": closing.id, "platform": p["platform"]})
    if closing.declared_net_sales is not None and closing.declared_net_sales != f["net_sales"]:
        raise_alert(db, store_id=store.id, level="medium", type="declared_mismatch",
                    title_ar=f"صافي المبيعات المكتوب {closing.declared_net_sales} يختلف عن المحسوب {f['net_sales']}",
                    title_en=f"Declared net sales {closing.declared_net_sales} differ from calculated {f['net_sales']}",
                    data={"closing_id": closing.id})
    if f.get("evidence_gap") is not None and abs(Decimal(f["evidence_gap"])) > store.shortage_tolerance:
        gap = Decimal(f["evidence_gap"])
        raise_alert(db, store_id=store.id, level="high", type="evidence_gap",
                    title_ar=("المبيعات المثبتة بالأدلة أقل من المسجلة بـ " if gap < 0 else "المبيعات المثبتة بالأدلة أعلى من المسجلة بـ ")
                    + f"{abs(gap)} درهم",
                    title_en=("Evidence-based sales are lower than recorded by AED " if gap < 0 else
                              "Evidence-based sales are higher than recorded (possible unrung sales) by AED ") + f"{abs(gap)}",
                    data={"closing_id": closing.id})
    if f.get("cashouts_without_evidence"):
        raise_alert(db, store_id=store.id, level="medium", type="cashout_no_evidence",
                    title_ar=f"{f['cashouts_without_evidence']} مصروفات بدون صورة فاتورة",
                    title_en=f"{f['cashouts_without_evidence']} expenses without a receipt photo",
                    data={"closing_id": closing.id}, group_key=f"noevidence:{closing.id}")


def acknowledge(db: Session, ctx: Ctx, closing: Closing, note: str | None) -> Closing:
    if not ctx.user.is_master:
        require(db, ctx.user, "approve.shortage", closing.store_id)
    if closing.status not in ("submitted_ok", "submitted_surplus", "submitted_exceptions"):
        raise fail(409, "cannot_ack", "لا يمكن اعتماد هذا التقفيل من هنا (العجز يُعتمد من الموافقات)",
                   "This closing cannot be acknowledged here (shortages are cleared in approvals)")
    closing.status = "acknowledged"
    closing.acknowledged_by = ctx.user_id
    closing.acknowledged_at = datetime.now(UTC)
    closing.ack_note = note
    log_event(db, ctx, "closing.acknowledged", store_id=closing.store_id, entity_type="closing",
              entity_id=closing.id, reason=note, business_date=closing.business_date)
    emit(db, "closing.updated", closing.store_id, {"closing_id": closing.id, "status": closing.status})
    return closing


def revise(db: Session, ctx: Ctx, closing: Closing, reason: str) -> Closing:
    require(db, ctx.user, "closing.review", closing.store_id)
    if closing.status in ("draft", "superseded"):
        raise fail(409, "cannot_revise", "لا يمكن تصحيح هذه النسخة", "This version cannot be corrected")
    if not reason:
        raise fail(400, "reason_required", "اكتب سبب التصحيح", "Write the reason for the correction")
    new = Closing(store_id=closing.store_id, business_day_id=closing.business_day_id,
                  business_date=closing.business_date, version=closing.version + 1, supersedes_id=closing.id,
                  status="draft", opening_cash=closing.opening_cash, counted_cash=closing.counted_cash,
                  count_breakdown=closing.count_breakdown, counts_history=list(closing.counts_history or []),
                  count_submitted_at=closing.count_submitted_at, counted_by=closing.counted_by,
                  packaging=closing.packaging)
    closing.status = "superseded"
    db.add(new)
    db.flush()
    for z in db.execute(select(ZReport).where(ZReport.closing_id == closing.id)).scalars().all():
        db.add(ZReport(closing_id=new.id, store_id=z.store_id, terminal_id=z.terminal_id, batch_no=z.batch_no,
                       txn_count=z.txn_count, total=z.total, photo_file_id=z.photo_file_id, entered_by=z.entered_by))
    for p in db.execute(select(PlatformTotal).where(PlatformTotal.closing_id == closing.id)).scalars().all():
        db.add(PlatformTotal(closing_id=new.id, store_id=p.store_id, platform=p.platform, order_count=p.order_count,
                             total=p.total, photo_file_id=p.photo_file_id, entered_by=p.entered_by))
    db.flush()
    log_event(db, ctx, "closing.revised", store_id=closing.store_id, entity_type="closing", entity_id=new.id,
              before={"closing_id": closing.id, "version": closing.version}, reason=reason,
              business_date=closing.business_date)
    return new
