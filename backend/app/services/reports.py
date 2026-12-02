"""Dashboard figures, reports and the daily Telegram report."""
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..enums import MOVEMENT_TYPES, ORDER_SOURCES
from ..models import (
    Alert,
    Approval,
    AuditHead,
    BusinessDay,
    CashMovement,
    Closing,
    ConsumptionEntry,
    Device,
    Order,
    OrderLine,
    Payment,
    Shift,
    Store,
    Supplier,
    User,
)
from ..serialize import out
from .audit import chain_for
from .business_day import current_day, to_local
from .closing import compute
from .notifier import send_telegram

ZERO = Decimal("0")


def store_live(db: Session, store: Store) -> dict:
    """Live tile figures for one store's current business day."""
    day = current_day(db, store)
    if day is None:
        day = db.execute(select(BusinessDay).where(BusinessDay.store_id == store.id)
                         .order_by(BusinessDay.business_date.desc())).scalars().first()
    result = {"store_id": store.id, "name_ar": store.name_ar, "name_en": store.name_en, "code": store.code,
              "sales_source": store.sales_source, "business_date": None, "day_status": None}
    devices = db.execute(select(Device).where(Device.store_id == store.id, Device.status == "approved")).scalars().all()
    now = datetime.now(UTC)
    online = sum(1 for d in devices if d.last_seen_at and now - d.last_seen_at < timedelta(minutes=3))
    result.update({"devices_total": len(devices), "devices_online": online})
    if day is None:
        zeros = {k: ZERO for k in ("net_sales", "gross_sales", "cash_sales", "card_sales", "platform_sales", "refunds",
                                    "discounts", "consumption_total", "expenses", "withdrawals", "cancelled_value")}
        return out(result | zeros | {"order_count": 0, "open_orders": 0, "pending_approvals": 0, "active_staff": 0,
                                     "alerts": {}, "by_source": {}})
    f = compute(db, store, day)
    closing = db.execute(select(Closing).where(Closing.business_day_id == day.id, Closing.status != "superseded")
                         .order_by(Closing.version.desc())).scalars().first()
    orders_open = db.execute(select(func.count()).select_from(Order).where(
        Order.business_day_id == day.id, Order.status.in_(("draft", "in_kitchen")))).scalar()
    pending = db.execute(select(func.count()).select_from(Approval).where(
        Approval.store_id == store.id, Approval.status == "pending")).scalar()
    active_staff = db.execute(select(func.count()).select_from(Shift).where(
        Shift.store_id == store.id, Shift.status == "open")).scalar()
    alerts = dict(db.execute(select(Alert.level, func.count()).where(
        Alert.store_id == store.id, Alert.ack_at.is_(None)).group_by(Alert.level)).all())
    expenses = db.execute(select(func.coalesce(func.sum(CashMovement.amount), 0)).where(
        CashMovement.business_day_id == day.id, CashMovement.direction == "out",
        CashMovement.type != "withdrawal", CashMovement.status.in_(("recorded", "confirmed")))).scalar()
    result.update({
        "business_date": day.business_date, "day_status": day.status, "day_opened_at": day.opened_at,
        "gross_sales": f["gross_sales"], "net_sales": f["net_sales"], "discounts": f["discounts"],
        "refunds": f["refunds"], "cash_sales": f["cash_sales"] - f["cash_refunds"], "card_sales": f["card_sales"],
        "platform_sales": f["platform_sales"], "bank_sales": f["bank_sales"], "order_count": f["order_count"],
        "cancelled_count": f["cancelled_count"], "cancelled_value": f["cancelled_value"],
        "consumption_total": f["consumption_total"], "expenses": Decimal(expenses),
        "withdrawals": f["withdrawals_confirmed"] + f["withdrawals_unconfirmed"],
        "withdrawals_unconfirmed": f["withdrawals_unconfirmed"], "expected_cash": f["expected_cash"],
        "counted_cash": closing.counted_cash if closing else None,
        "closing_status": closing.status if closing else None, "closing_id": closing.id if closing else None,
        "variance": closing.variance if closing and closing.variance is not None else None,
        "open_orders": orders_open, "pending_approvals": pending, "active_staff": active_staff,
        "alerts": alerts, "by_source": f.get("by_source", {}),
    })
    return out(result)


def dashboard(db: Session, store_ids: list[int]) -> dict:
    stores = db.execute(select(Store).where(Store.id.in_(store_ids), Store.active.is_(True))
                        .order_by(Store.id)).scalars().all()
    tiles = [store_live(db, s) for s in stores]
    keys = ("gross_sales", "net_sales", "cash_sales", "card_sales", "platform_sales", "refunds", "discounts",
            "consumption_total", "expenses", "withdrawals", "cancelled_value")
    total = {k: sum((Decimal(t.get(k) or 0) for t in tiles), ZERO) for k in keys}
    total["order_count"] = sum(int(t.get("order_count") or 0) for t in tiles)
    total["pending_approvals"] = sum(int(t.get("pending_approvals") or 0) for t in tiles)
    total["open_orders"] = sum(int(t.get("open_orders") or 0) for t in tiles)
    total["active_staff"] = sum(int(t.get("active_staff") or 0) for t in tiles)
    critical = db.execute(select(func.count()).select_from(Alert).where(
        Alert.ack_at.is_(None), Alert.level == "critical",
        (Alert.store_id.in_(store_ids)) | (Alert.store_id.is_(None)))).scalar()
    unreconciled = db.execute(select(func.count()).select_from(Closing).where(
        Closing.store_id.in_(store_ids),
        Closing.status.in_(("submitted_shortage", "submitted_exceptions", "submitted_surplus")))).scalar()
    unclosed = db.execute(select(func.count()).select_from(BusinessDay).where(
        BusinessDay.store_id.in_(store_ids), BusinessDay.status == "unclosed")).scalar()
    total.update({"critical_alerts": critical, "unreconciled_closings": unreconciled, "unclosed_days": unclosed})
    return out({"stores": tiles, "total": total, "generated_at": datetime.now(UTC)})


def sales_report(db: Session, store_ids: list[int], start: date, end: date) -> dict:
    """Sales by store, source, payment method, hour, employee and item for a date range (SALMA POS data)."""
    orders = db.execute(select(Order).where(Order.store_id.in_(store_ids), Order.business_date >= start,
                                            Order.business_date <= end)).scalars().all()
    users = dict(db.execute(select(User.id, User.full_name)).all())
    by_store = defaultdict(lambda: {"count": 0, "net": ZERO})
    by_source = defaultdict(lambda: {"count": 0, "net": ZERO})
    by_hour = defaultdict(lambda: {"count": 0, "net": ZERO})
    by_employee = defaultdict(lambda: {"count": 0, "net": ZERO, "cancel_requests": 0, "refunds": ZERO})
    by_item = defaultdict(lambda: {"qty": ZERO, "net": ZERO})
    by_method = defaultdict(lambda: ZERO)
    by_day = defaultdict(lambda: ZERO)
    paid_ids = []
    for o in orders:
        net = o.paid_total - o.refunded_total
        if o.paid_total > 0:
            paid_ids.append(o.id)
            by_store[o.store_id]["count"] += 1
            by_store[o.store_id]["net"] += net
            by_source[o.source]["count"] += 1
            by_source[o.source]["net"] += net
            h = to_local(o.paid_at or o.created_at).hour
            by_hour[h]["count"] += 1
            by_hour[h]["net"] += net
            by_employee[users.get(o.created_by, "?")]["count"] += 1
            by_employee[users.get(o.created_by, "?")]["net"] += net
            by_employee[users.get(o.created_by, "?")]["refunds"] += o.refunded_total
            by_day[str(o.business_date)] += net
            for l in o.lines:
                if l.status == "active":
                    by_item[l.name_ar]["qty"] += l.qty
                    by_item[l.name_ar]["net"] += l.line_total
    pays = db.execute(select(Payment).where(Payment.store_id.in_(store_ids), Payment.business_date >= start,
                                            Payment.business_date <= end)).scalars().all()
    for p in pays:
        by_method[p.method] += p.amount
    reqs = db.execute(select(Approval).where(Approval.store_id.in_(store_ids),
                                             Approval.requested_at >= datetime.combine(start, datetime.min.time(), UTC) - timedelta(days=1))).scalars().all()
    for a in reqs:
        if a.type in ("cancel_order", "remove_line", "cancel_paid", "refund"):
            by_employee[users.get(a.requested_by, "?")]["cancel_requests"] += 1
    return out({
        "range": {"start": start, "end": end},
        "by_store": dict(by_store), "by_source": {k: v | {"label": ORDER_SOURCES.get(k)} for k, v in by_source.items()},
        "by_hour": {str(k): v for k, v in sorted(by_hour.items())}, "by_employee": dict(by_employee),
        "by_item": dict(sorted(by_item.items(), key=lambda kv: kv[1]["net"], reverse=True)[:30]),
        "by_method": dict(by_method), "by_day": dict(sorted(by_day.items())),
    })


def money_report(db: Session, store_ids: list[int], start: date, end: date) -> dict:
    """Cash-outs by type, withdrawals per partner, consumption per person, supplier balances, advances."""
    users = dict(db.execute(select(User.id, User.full_name)).all())
    mvs = db.execute(select(CashMovement).where(CashMovement.store_id.in_(store_ids),
                                                CashMovement.business_date >= start,
                                                CashMovement.business_date <= end)).scalars().all()
    by_type = defaultdict(lambda: ZERO)
    withdrawals = defaultdict(lambda: {"confirmed": ZERO, "unconfirmed": ZERO})
    for m in mvs:
        if m.status in ("denied",):
            continue
        by_type[m.type] += m.amount
        if m.type == "withdrawal":
            withdrawals[users.get(m.person_user_id, "?")][
                "confirmed" if m.status == "confirmed" else "unconfirmed"] += m.amount
    cons = db.execute(select(ConsumptionEntry).where(ConsumptionEntry.store_id.in_(store_ids),
                                                     ConsumptionEntry.business_date >= start,
                                                     ConsumptionEntry.business_date <= end)).scalars().all()
    from ..models import Beneficiary

    bens = dict(db.execute(select(Beneficiary.id, Beneficiary.name)).all())
    consumption = defaultdict(lambda: {"approved": ZERO, "pending": ZERO, "denied": ZERO})
    for c in cons:
        consumption[bens.get(c.beneficiary_id, "?")][c.status] += c.amount
    # supplier balances (all time): invoice totals minus paid
    sup_rows = db.execute(select(CashMovement).where(CashMovement.store_id.in_(store_ids),
                                                     CashMovement.supplier_id.isnot(None),
                                                     CashMovement.status != "denied")).scalars().all()
    suppliers = dict(db.execute(select(Supplier.id, Supplier.name)).all())
    balances = defaultdict(lambda: {"invoiced": ZERO, "paid": ZERO})
    for m in sup_rows:
        b = balances[suppliers.get(m.supplier_id, "?")]
        if m.type == "supplier_purchase":
            b["invoiced"] += m.invoice_total if m.invoice_total is not None else m.amount
        b["paid"] += m.amount
    for b in balances.values():
        b["outstanding"] = b["invoiced"] - b["paid"]
    adv = db.execute(select(CashMovement).where(CashMovement.type == "advance",
                                                CashMovement.store_id.in_(store_ids),
                                                CashMovement.status.in_(("recorded", "confirmed")))).scalars().all()
    advances = defaultdict(lambda: ZERO)
    for m in adv:
        advances[m.person_name or users.get(m.person_user_id, "?")] += m.amount
    vat_in = sum((m.vat_amount or ZERO for m in mvs if m.type == "supplier_purchase" and m.status != "denied"), ZERO)
    return out({
        "range": {"start": start, "end": end},
        "by_type": {k: {"label": MOVEMENT_TYPES[k][:2], "total": v} for k, v in by_type.items()},
        "withdrawals": dict(withdrawals), "consumption": dict(consumption), "supplier_balances": dict(balances),
        "advances": dict(advances), "input_vat": vat_in,
    })


def pnl(db: Session, store_ids: list[int], start: date, end: date) -> dict:
    """Simple P&L per store: net sales − expenses − wages. Owner withdrawals are excluded (equity)."""
    result = {}
    for sid in store_ids:
        store = db.get(Store, sid)
        net = ZERO
        vat_out = ZERO
        days = db.execute(select(BusinessDay).where(BusinessDay.store_id == sid, BusinessDay.business_date >= start,
                                                    BusinessDay.business_date <= end)).scalars().all()
        for d in days:
            f = compute(db, store, d)
            net += f["net_sales"]
            vat_out += f["vat"]
        mvs = db.execute(select(CashMovement).where(CashMovement.store_id == sid, CashMovement.business_date >= start,
                                                    CashMovement.business_date <= end,
                                                    CashMovement.status.in_(("recorded", "confirmed")))).scalars().all()
        purchases = sum((m.amount for m in mvs if m.type == "supplier_purchase"), ZERO)
        wages = sum((m.amount for m in mvs if m.type in ("wage", "overtime")), ZERO)
        opex = sum((m.amount for m in mvs if m.type in ("operating_expense", "reimbursement")), ZERO)
        vat_in = sum((m.vat_amount or ZERO for m in mvs if m.type == "supplier_purchase"), ZERO)
        result[store.name_ar] = {
            "net_sales": net, "net_sales_ex_vat": net - vat_out, "purchases": purchases, "wages": wages,
            "operating_expenses": opex, "result": net - vat_out - purchases - wages - opex,
            "vat_output": vat_out, "vat_input": vat_in, "vat_payable": vat_out - vat_in,
        }
    return out(result)


def send_daily_report(db: Session, store: Store, closing: Closing) -> None:
    f = closing.figures or {}
    head = db.get(AuditHead, chain_for(store.id))
    lines = [
        f"📋 تقفيل {store.name_ar} — {closing.business_date}",
        f"الحالة: {closing.status}",
        f"صافي المبيعات: {f.get('net_sales')} درهم",
        f"كاش: {f.get('cash_sales')} | بطاقة: {f.get('card_sales')} | منصات: {f.get('platform_sales')}",
        f"مرتجعات: {f.get('refunds')} | خصومات: {f.get('discounts')}",
        f"مصروفات: {f.get('cashouts')} | سحوبات مؤكدة: {f.get('withdrawals_confirmed')} | غير مؤكدة: {f.get('withdrawals_unconfirmed')}",
        f"استهلاك: {f.get('consumption_total')}",
        f"المتوقع في الدرج: {f.get('expected_cash')} | المعدود: {f.get('counted_cash')} | الفرق: {f.get('variance')}",
    ]
    if head:
        lines.append(f"🔐 بصمة سجل التدقيق: {head.seq}:{head.hash[:16]}")
    send_telegram(db, "\n".join(lines))
