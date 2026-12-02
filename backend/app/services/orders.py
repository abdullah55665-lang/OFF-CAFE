"""Order lifecycle (section 7.3 of the master prompt).

Nothing is ever deleted. Before kitchen print the cashier may remove items (logged);
after kitchen print every removal/cancellation becomes an approval request.
"""
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from ..context import Ctx
from ..deps import require_store_device
from ..enums import ORDER_SOURCES, PAYMENT_METHODS, PLATFORM_SOURCES
from ..errors import fail
from ..models import (
    Beneficiary,
    ConsumptionEntry,
    Item,
    KitchenRound,
    Order,
    OrderCounter,
    OrderLine,
    Payment,
    PrintJob,
    Receipt,
    ReceiptSequence,
    Store,
    Terminal,
    User,
)
from ..serialize import D, order_out, qty_str
from .alerts import raise_alert
from .audit import log_event
from .business_day import get_or_open_day, to_local
from .events import emit
from .permissions import require

CENT = Decimal("0.01")


def vat_of(total: Decimal) -> Decimal:
    return (total * Decimal(5) / Decimal(105)).quantize(CENT)


def load_order(db: Session, order_id: str, lock: bool = False) -> Order:
    q = select(Order).where(Order.id == order_id)
    if lock:
        q = q.with_for_update()
    order = db.execute(q).scalar_one_or_none()
    if order is None:
        raise fail(404, "order_not_found", "الطلب غير موجود", "Order not found")
    return order


def recalc(order: Order) -> None:
    subtotal = sum((l.line_total for l in order.lines if l.status in ("active", "pending_removal")), Decimal("0"))
    order.subtotal = subtotal
    order.total = max(subtotal - (order.discount or Decimal("0")), Decimal("0"))
    order.pending_approval = any(l.status == "pending_removal" for l in order.lines)


def _snapshot(order: Order) -> dict:
    return {
        "status": order.status, "total": order.total, "subtotal": order.subtotal, "discount": order.discount,
        "paid_total": order.paid_total, "refunded_total": order.refunded_total,
        "lines": [{"id": l.id, "name": l.name_en, "qty": l.qty, "total": l.line_total, "status": l.status} for l in order.lines],
    }


def users_map(db: Session) -> dict[int, str]:
    return dict(db.execute(select(User.id, User.full_name)).all())


def publish_order(db: Session, order: Order, event: str = "order.updated") -> None:
    emit(db, event, order.store_id, order_out(order, users_map(db)))


def _item_price(item: Item, source: str) -> Decimal:
    p = (item.channel_prices or {}).get(source)
    return D(p) if p not in (None, "") else item.price


def _next_order_number(db: Session, business_day_id: int) -> int:
    db.execute(
        text("INSERT INTO order_counters (business_day_id, last_number) VALUES (:d, 0) ON CONFLICT DO NOTHING"),
        {"d": business_day_id},
    )
    counter = db.execute(
        select(OrderCounter).where(OrderCounter.business_day_id == business_day_id).with_for_update()
    ).scalar_one()
    counter.last_number += 1
    return counter.last_number


def _guard_selling(db: Session, ctx: Ctx, store_id: int) -> None:
    require(db, ctx.user, "pos.sell", store_id)
    require_store_device(ctx, store_id)


def create_order(db: Session, ctx: Ctx, store: Store, *, source: str = "in_store", dining: str | None = None,
                 car_plate: str | None = None, car_desc: str | None = None, external_order_id: str | None = None,
                 customer_name: str | None = None, notes: str | None = None, lines: list[dict] | None = None,
                 is_demo: bool = False) -> Order:
    _guard_selling(db, ctx, store.id)
    if source not in ORDER_SOURCES:
        raise fail(400, "bad_source", "مصدر الطلب غير معروف", "Unknown order source")
    car_plate = (car_plate or "").strip() or None
    car_desc = (car_desc or "").strip() or None
    if source == "drive_thru":
        dining = "drive_thru"
        if store.require_car_plate and not (car_plate or car_desc):
            raise fail(400, "car_required", "أدخل رقم السيارة أو وصفها لطلبات السيارات",
                       "Enter the car plate or description for drive-through orders")
    if source in PLATFORM_SOURCES:
        dining = dining or "delivery"
        external_order_id = (external_order_id or "").strip() or None
        if not external_order_id:
            raise fail(400, "external_id_required", "أدخل رقم الطلب من المنصة", "Enter the platform order number")
        dup = db.execute(select(Order).where(
            Order.store_id == store.id, Order.source == source, Order.external_order_id == external_order_id,
            Order.status != "cancelled")).scalars().first()
        if dup is not None:
            raise_alert(db, store_id=store.id, level="high", type="duplicate_external_id",
                        title_ar=f"محاولة تكرار طلب {ORDER_SOURCES[source][0]} رقم {external_order_id}",
                        title_en=f"Duplicate {ORDER_SOURCES[source][1]} order number {external_order_id}",
                        data={"order_id": dup.id, "external_order_id": external_order_id, "by": ctx.user_id})
            db.commit()
            raise fail(409, "duplicate_external_id", "رقم طلب المنصة مسجل مسبقاً", "This platform order number is already recorded",
                       order_id=dup.id)
    day = get_or_open_day(db, store)
    order = Order(
        store_id=store.id, business_day_id=day.id, business_date=day.business_date,
        number=_next_order_number(db, day.id), source=source, dining=dining or "takeaway",
        car_plate=car_plate, car_desc=car_desc, external_order_id=external_order_id,
        customer_name=customer_name, notes=notes, status="draft", created_by=ctx.user_id,
        device_id=ctx.device_id, is_demo=is_demo,
    )
    db.add(order)
    db.flush()
    for ln in lines or []:
        _add_line(db, ctx, order, ln["item_id"], D(ln.get("qty", 1)), ln.get("note"))
    recalc(order)
    log_event(db, ctx, "order.created", store_id=store.id, entity_type="order", entity_id=order.id,
              after=_snapshot(order) | {"number": order.number, "source": source, "car_plate": car_plate,
                                         "external_order_id": external_order_id},
              amount=order.total, business_date=order.business_date)
    db.flush()
    publish_order(db, order, "order.created")
    return order


def _add_line(db: Session, ctx: Ctx, order: Order, item_id: int, qty: Decimal, note: str | None) -> OrderLine:
    item = db.get(Item, item_id)
    if item is None or item.store_id != order.store_id or not item.active:
        raise fail(404, "item_not_found", "الصنف غير موجود في منيو هذا المطعم", "Item not on this store's menu")
    if qty <= 0 or qty > 999:
        raise fail(400, "bad_qty", "الكمية غير صحيحة", "Invalid quantity")
    price = _item_price(item, order.source)
    line = OrderLine(order_id=order.id, item_id=item.id, name_ar=item.name_ar, name_en=item.name_en, qty=qty,
                     unit_price=price, line_total=(price * qty).quantize(CENT), note=note, added_by=ctx.user_id,
                     status="active")
    order.lines.append(line)
    db.flush()
    return line


def _editable(order: Order) -> None:
    if order.status not in ("draft", "in_kitchen"):
        raise fail(409, "order_closed", "لا يمكن تعديل طلب مدفوع أو ملغي، أنشئ طلباً جديداً",
                   "A paid or cancelled order cannot be edited; create a new order")


def add_line(db: Session, ctx: Ctx, order: Order, item_id: int, qty, note: str | None = None) -> OrderLine:
    _guard_selling(db, ctx, order.store_id)
    _editable(order)
    line = _add_line(db, ctx, order, item_id, D(qty), note)
    recalc(order)
    log_event(db, ctx, "order.line_added", store_id=order.store_id, entity_type="order", entity_id=order.id,
              after={"line_id": line.id, "item": line.name_en, "qty": line.qty, "total": line.line_total},
              amount=line.line_total, business_date=order.business_date)
    publish_order(db, order)
    return line


def remove_line(db: Session, ctx: Ctx, order: Order, line_id: int, reason: str | None = None) -> dict:
    from .approvals import request_approval

    _guard_selling(db, ctx, order.store_id)
    _editable(order)
    line = next((l for l in order.lines if l.id == line_id), None)
    if line is None or line.status != "active":
        raise fail(404, "line_not_found", "الصنف غير موجود في الطلب", "Line not found on this order")
    if line.kitchen_round_id is None:
        line.status = "removed"
        line.removed_by = ctx.user_id
        line.removed_at = datetime.now(UTC)
        recalc(order)
        log_event(db, ctx, "order.line_removed", store_id=order.store_id, entity_type="order", entity_id=order.id,
                  before={"line_id": line.id, "item": line.name_en, "total": line.line_total},
                  reason=reason or "before kitchen print", amount=line.line_total, business_date=order.business_date)
        publish_order(db, order)
        return {"status": "removed"}
    if not reason:
        raise fail(400, "reason_required", "اكتب سبب الحذف", "Write the reason for removal")
    line.status = "pending_removal"
    recalc(order)
    approval = request_approval(db, ctx, "remove_line", order.store_id, amount=line.line_total, order=order,
                                line_id=line.id, reason_text=reason)
    publish_order(db, order)
    return {"status": "pending_approval", "approval_id": approval.id}


def set_discount(db: Session, ctx: Ctx, order: Order, amount, reason: str | None) -> dict:
    from .approvals import request_approval

    _guard_selling(db, ctx, order.store_id)
    _editable(order)
    amount = D(amount)
    if amount < 0 or amount > order.subtotal:
        raise fail(400, "bad_discount", "قيمة الخصم غير صحيحة", "Invalid discount amount")
    store = db.get(Store, order.store_id)
    sent = order.first_kitchen_at is not None
    if not sent and amount <= store.cashier_discount_limit:
        before = order.discount
        order.discount = amount
        recalc(order)
        log_event(db, ctx, "order.discount", store_id=order.store_id, entity_type="order", entity_id=order.id,
                  before={"discount": before}, after={"discount": amount}, reason=reason, amount=amount,
                  business_date=order.business_date)
        publish_order(db, order)
        return {"status": "applied"}
    if not reason:
        raise fail(400, "reason_required", "اكتب سبب الخصم", "Write the reason for the discount")
    approval = request_approval(db, ctx, "discount", order.store_id, amount=amount, order=order,
                                reason_text=reason, payload={"discount": str(amount)})
    order.pending_approval = True
    publish_order(db, order)
    return {"status": "pending_approval", "approval_id": approval.id}


def _ticket_text(db: Session, order: Order, round_no: int, lines: list[OrderLine], header: str) -> str:
    store = db.get(Store, order.store_id)
    user = db.get(User, order.created_by)
    when = to_local(datetime.now(UTC)).strftime("%Y-%m-%d %H:%M")
    src = ORDER_SOURCES.get(order.source, (order.source, order.source))
    rows = [
        f"{store.name_en} / {store.name_ar}",
        header,
        f"ORDER #{order.number}  ROUND {round_no}",
        f"{src[1]} / {src[0]}",
    ]
    if order.car_plate or order.car_desc:
        rows.append(f"CAR: {order.car_plate or ''} {order.car_desc or ''}".strip())
    if order.external_order_id:
        rows.append(f"EXT: {order.external_order_id}")
    rows.append("-" * 32)
    for l in lines:
        rows.append(f"{qty_str(l.qty)} x {l.name_en}")
        rows.append(f"    {l.name_ar}")
        if l.note:
            rows.append(f"    * {l.note}")
    rows.append("-" * 32)
    rows.append(f"{user.full_name if user else ''}  {when}")
    rows.append(f"ID {order.id[:8]}")
    return "\n".join(rows)


def queue_print(db: Session, order: Order, kind: str, payload: str, round_id: int | None = None) -> PrintJob:
    job = PrintJob(store_id=order.store_id, order_id=order.id, kitchen_round_id=round_id, kind=kind, payload=payload)
    db.add(job)
    db.flush()
    emit(db, "print.queued", order.store_id, {"id": job.id, "order_id": order.id, "kind": kind})
    return job


def send_to_kitchen(db: Session, ctx: Ctx, order: Order) -> KitchenRound:
    _guard_selling(db, ctx, order.store_id)
    if order.status not in ("draft", "in_kitchen", "paid"):
        raise fail(409, "order_closed", "لا يمكن إرسال هذا الطلب للمطبخ", "This order cannot be sent to the kitchen")
    new_lines = [l for l in order.lines if l.status == "active" and l.kitchen_round_id is None]
    if not new_lines:
        raise fail(400, "nothing_to_send", "لا توجد أصناف جديدة لإرسالها", "No new items to send")
    now = datetime.now(UTC)
    rnd = KitchenRound(order_id=order.id, store_id=order.store_id, round_no=len(order.rounds) + 1,
                       sent_by=ctx.user_id, device_id=ctx.device_id, status="new", sent_at=now, status_at=now)
    order.rounds.append(rnd)
    db.flush()
    for l in new_lines:
        l.kitchen_round_id = rnd.id
    if order.status == "draft":
        order.status = "in_kitchen"
    if order.first_kitchen_at is None:
        order.first_kitchen_at = now
    queue_print(db, order, "kitchen", _ticket_text(db, order, rnd.round_no, new_lines, "KITCHEN / المطبخ"), rnd.id)
    log_event(db, ctx, "kitchen.sent", store_id=order.store_id, entity_type="order", entity_id=order.id,
              after={"round": rnd.round_no, "lines": [l.id for l in new_lines], "car_plate": order.car_plate},
              amount=sum((l.line_total for l in new_lines), Decimal("0")), business_date=order.business_date)
    emit(db, "kitchen.round", order.store_id, {"order_id": order.id, "round_id": rnd.id, "round_no": rnd.round_no})
    publish_order(db, order)
    return rnd


KITCHEN_FLOW = {"new": {"preparing", "ready", "done"}, "preparing": {"ready", "done"}, "ready": {"done"}}


def set_kitchen_status(db: Session, ctx: Ctx, round_id: int, status: str) -> KitchenRound:
    rnd = db.get(KitchenRound, round_id)
    if rnd is None:
        raise fail(404, "round_not_found", "طلب المطبخ غير موجود", "Kitchen ticket not found")
    require(db, ctx.user, "kitchen.view", rnd.store_id)
    if status not in KITCHEN_FLOW.get(rnd.status, set()):
        raise fail(409, "bad_transition", "لا يمكن تغيير الحالة بهذا الشكل", "Invalid status change")
    rnd.status = status
    rnd.status_at = datetime.now(UTC)
    order = rnd.order
    if order.status == "paid" and all(r.status in ("done", "cancelled") for r in order.rounds):
        order.status = "completed"
        order.completed_at = rnd.status_at
    log_event(db, ctx, "kitchen.status", store_id=rnd.store_id, entity_type="order", entity_id=order.id,
              after={"round": rnd.round_no, "status": status}, business_date=order.business_date)
    emit(db, "kitchen.round", rnd.store_id, {"order_id": order.id, "round_id": rnd.id, "status": status})
    publish_order(db, order)
    return rnd


def next_receipt(db: Session, store: Store, order: Order, kind: str, total: Decimal, ctx: Ctx) -> Receipt:
    db.execute(text("INSERT INTO receipt_sequences (store_id, last_no) VALUES (:s, 0) ON CONFLICT DO NOTHING"),
               {"s": store.id})
    seq = db.execute(select(ReceiptSequence).where(ReceiptSequence.store_id == store.id).with_for_update()).scalar_one()
    seq.last_no += 1
    prefix = store.receipt_prefix or store.code[:3].upper()
    rec = Receipt(store_id=store.id, receipt_no=seq.last_no, receipt_number=f"{prefix}-{seq.last_no:06d}",
                  order_id=order.id, kind=kind, total=total, vat=vat_of(total), business_date=order.business_date,
                  issued_by=ctx.user_id, device_id=ctx.device_id)
    db.add(rec)
    db.flush()
    emit(db, "receipt.created", store.id, {"id": rec.id, "receipt_number": rec.receipt_number,
                                           "order_id": order.id, "kind": kind, "total": str(total)})
    return rec


def _check_terminal(db: Session, store_id: int, terminal_id) -> Terminal:
    term = db.get(Terminal, terminal_id) if terminal_id else None
    if term is None or term.store_id != store_id or not term.active:
        raise fail(400, "terminal_required", "اختر ماكينة البطاقة التي تم الدفع عليها",
                   "Choose the card machine the payment was taken on")
    return term


def pay(db: Session, ctx: Ctx, order: Order, allocations: list[dict], idempotency_key: str) -> tuple[Order, Receipt | None]:
    _guard_selling(db, ctx, order.store_id)
    if not idempotency_key or len(idempotency_key) < 8:
        raise fail(400, "idempotency_required", "مفتاح العملية مطلوب", "Idempotency key required")
    existing = db.execute(select(Payment).where(Payment.idempotency_key == f"{idempotency_key}:0")).scalar_one_or_none()
    if existing is not None:
        rec = db.execute(select(Receipt).where(Receipt.order_id == order.id, Receipt.kind == "sale")).scalars().first()
        return order, rec
    if order.status not in ("draft", "in_kitchen"):
        raise fail(409, "not_payable", "هذا الطلب مدفوع أو مغلق", "This order is already paid or closed")
    if order.pending_approval:
        raise fail(409, "pending_approval", "يوجد طلب موافقة معلّق على هذا الطلب، انتظر القرار",
                   "This order has a pending approval; wait for the decision")
    active = [l for l in order.lines if l.status == "active"]
    if not active:
        raise fail(400, "empty_order", "الطلب فارغ", "The order is empty")
    due = order.total - order.paid_total
    if not allocations:
        raise fail(400, "payment_required", "حدد طريقة الدفع", "Choose a payment method")
    total = Decimal("0")
    store = db.get(Store, order.store_id)
    rows = []
    for i, a in enumerate(allocations):
        method = a.get("method")
        amount = D(a.get("amount"))
        if method not in PAYMENT_METHODS or amount <= 0:
            raise fail(400, "bad_payment", "طريقة أو مبلغ دفع غير صحيح", "Invalid payment method or amount")
        terminal_id = None
        platform = None
        if method == "card":
            terminal_id = _check_terminal(db, order.store_id, a.get("terminal_id")).id
        if method == "platform":
            if order.source not in PLATFORM_SOURCES:
                raise fail(400, "platform_mismatch", "دفع المنصة متاح فقط لطلبات المنصات",
                           "Platform payment is only for platform orders")
            platform = order.source
        total += amount
        rows.append(Payment(order_id=order.id, store_id=order.store_id, business_day_id=order.business_day_id,
                            business_date=order.business_date, kind="payment", method=method, amount=amount,
                            terminal_id=terminal_id, platform=platform, reference=a.get("reference"),
                            idempotency_key=f"{idempotency_key}:{i}", created_by=ctx.user_id, device_id=ctx.device_id))
    if total != due:
        raise fail(400, "amount_mismatch", f"مجموع الدفع {total} لا يساوي المطلوب {due}",
                   f"Payments total {total} does not equal the amount due {due}", due=str(due))
    for p in rows:
        db.add(p)
    order.paid_total += total
    order.status = "paid"
    order.paid_at = datetime.now(UTC)
    if order.rounds and all(r.status in ("done", "cancelled") for r in order.rounds):
        order.status = "completed"
        order.completed_at = order.paid_at
    db.flush()
    rec = next_receipt(db, store, order, "sale", total, ctx)
    log_event(db, ctx, "payment.recorded", store_id=order.store_id, entity_type="order", entity_id=order.id,
              after={"receipt": rec.receipt_number, "allocations": [
                  {"method": p.method, "amount": p.amount, "terminal_id": p.terminal_id} for p in rows]},
              amount=total, business_date=order.business_date)
    publish_order(db, order, "order.paid")
    return order, rec


def settle_consumption(db: Session, ctx: Ctx, order: Order, beneficiary_id: int, ctype: str,
                       note: str | None) -> dict:
    from .approvals import request_approval

    require(db, ctx.user, "consumption.record", order.store_id)
    require_store_device(ctx, order.store_id)
    if order.status not in ("draft", "in_kitchen") or order.pending_approval:
        raise fail(409, "not_settleable", "لا يمكن تسجيل هذا الطلب كاستهلاك", "This order cannot be settled as consumption")
    ben = db.get(Beneficiary, beneficiary_id)
    if ben is None or not ben.active or (ben.store_id not in (None, order.store_id)):
        raise fail(403, "beneficiary_blocked", "هذا الشخص غير موجود في قائمة الاستهلاك المعتمدة",
                   "This person is not on the approved consumption list")
    amount = order.total
    used_today = db.execute(select(func.coalesce(func.sum(ConsumptionEntry.amount), 0)).where(
        ConsumptionEntry.beneficiary_id == ben.id, ConsumptionEntry.business_date == order.business_date,
        ConsumptionEntry.status != "denied")).scalar()
    within = (Decimal(used_today) + amount) <= ben.daily_allowance
    self_service = ben.user_id is not None and ben.user_id == ctx.user_id
    status = "approved" if within else "pending"
    entry = ConsumptionEntry(store_id=order.store_id, business_day_id=order.business_day_id,
                             business_date=order.business_date, beneficiary_id=ben.id, order_id=order.id,
                             type=ctype, amount=amount, status=status, note=note,
                             items_text=", ".join(f"{qty_str(l.qty)}x {l.name_ar}" for l in order.lines if l.status == "active"),
                             created_by=ctx.user_id, device_id=ctx.device_id)
    db.add(entry)
    order.status = "consumption"
    order.beneficiary_id = ben.id
    db.flush()
    log_event(db, ctx, "consumption.recorded", store_id=order.store_id, entity_type="order", entity_id=order.id,
              after={"beneficiary": ben.name, "type": ctype, "status": status, "self": self_service},
              amount=amount, business_date=order.business_date)
    result = {"status": status, "entry_id": entry.id}
    if status == "pending":
        appr = request_approval(db, ctx, "consumption", order.store_id, amount=amount, order=order,
                                consumption_id=entry.id,
                                reason_text=f"{ben.name}: {entry.items_text}", level="high")
        result["approval_id"] = appr.id
    publish_order(db, order)
    return result


def request_cancel(db: Session, ctx: Ctx, order: Order, reason: str | None) -> dict:
    from .approvals import request_approval

    _guard_selling(db, ctx, order.store_id)
    if order.status in ("cancelled", "refunded", "consumption"):
        raise fail(409, "already_closed", "الطلب مغلق مسبقاً", "The order is already closed")
    if order.pending_approval:
        raise fail(409, "pending_approval", "يوجد طلب موافقة معلّق على هذا الطلب", "This order already has a pending approval")
    if order.status == "draft" and not order.rounds:
        now = datetime.now(UTC)
        for l in order.lines:
            if l.status == "active":
                l.status, l.removed_by, l.removed_at = "removed", ctx.user_id, now
        before = _snapshot(order)
        order.status = "cancelled"
        order.cancelled_at = now
        recalc(order)
        log_event(db, ctx, "order.cancelled", store_id=order.store_id, entity_type="order", entity_id=order.id,
                  before=before, reason=reason or "before kitchen print", amount=before["total"],
                  business_date=order.business_date)
        publish_order(db, order)
        return {"status": "cancelled"}
    if not reason:
        raise fail(400, "reason_required", "اكتب سبب الإلغاء", "Write the reason for cancelling")
    if order.status in ("paid", "completed"):
        approval = request_approval(db, ctx, "cancel_paid", order.store_id, amount=order.paid_total - order.refunded_total,
                                    order=order, reason_text=reason)
    else:
        approval = request_approval(db, ctx, "cancel_order", order.store_id, amount=order.total, order=order,
                                    reason_text=reason)
    order.pending_approval = True
    publish_order(db, order)
    return {"status": "pending_approval", "approval_id": approval.id}


def request_refund(db: Session, ctx: Ctx, order: Order, amount, method: str | None, reason: str | None) -> dict:
    from .approvals import request_approval

    _guard_selling(db, ctx, order.store_id)
    amount = D(amount)
    if order.status not in ("paid", "completed"):
        raise fail(409, "not_refundable", "المرتجع فقط للطلبات المدفوعة", "Only paid orders can be refunded")
    if amount <= 0 or amount > order.paid_total - order.refunded_total:
        raise fail(400, "bad_amount", "مبلغ المرتجع غير صحيح", "Invalid refund amount")
    if not reason:
        raise fail(400, "reason_required", "اكتب سبب المرتجع", "Write the reason for the refund")
    if order.pending_approval:
        raise fail(409, "pending_approval", "يوجد طلب موافقة معلّق على هذا الطلب", "This order already has a pending approval")
    approval = request_approval(db, ctx, "refund", order.store_id, amount=amount, order=order, reason_text=reason,
                                payload={"amount": str(amount), "method": method})
    order.pending_approval = True
    publish_order(db, order)
    return {"status": "pending_approval", "approval_id": approval.id}


def request_payment_change(db: Session, ctx: Ctx, order: Order, payment_id: int, new_method: str,
                           terminal_id: int | None, reason: str | None) -> dict:
    from .approvals import request_approval

    _guard_selling(db, ctx, order.store_id)
    pay_row = next((p for p in order.payments if p.id == payment_id and p.kind == "payment"), None)
    if pay_row is None:
        raise fail(404, "payment_not_found", "الدفعة غير موجودة", "Payment not found")
    if new_method not in ("cash", "card", "bank") or new_method == pay_row.method and terminal_id == pay_row.terminal_id:
        raise fail(400, "bad_method", "طريقة الدفع الجديدة غير صحيحة", "Invalid new payment method")
    if new_method == "card":
        _check_terminal(db, order.store_id, terminal_id)
    from ..models import BusinessDay

    day = db.get(BusinessDay, order.business_day_id)
    if day.status == "closed":
        raise fail(409, "day_closed", "لا يمكن تغيير طريقة الدفع بعد التقفيل", "Payment method cannot change after closing")
    if not reason:
        raise fail(400, "reason_required", "اكتب السبب", "Write the reason")
    approval = request_approval(db, ctx, "payment_change", order.store_id, amount=pay_row.amount, order=order,
                                reason_text=reason, payload={"payment_id": payment_id, "new_method": new_method,
                                                             "terminal_id": terminal_id})
    order.pending_approval = True
    publish_order(db, order)
    return {"status": "pending_approval", "approval_id": approval.id}


def remake_line(db: Session, ctx: Ctx, order: Order, line_id: int, reason: str) -> OrderLine:
    """Wrong item / spilled drink: a free remake goes to the kitchen; the original stays charged."""
    _guard_selling(db, ctx, order.store_id)
    line = next((l for l in order.lines if l.id == line_id), None)
    if line is None or line.kitchen_round_id is None or line.status != "active":
        raise fail(400, "not_remakable", "إعادة التحضير فقط لصنف أُرسل للمطبخ", "Only items already sent to the kitchen can be remade")
    if not reason:
        raise fail(400, "reason_required", "اكتب سبب إعادة التحضير", "Write the reason for the remake")
    if order.status in ("cancelled", "refunded"):
        raise fail(409, "order_closed", "الطلب مغلق", "The order is closed")
    remake = OrderLine(order_id=order.id, item_id=line.item_id, name_ar=f"{line.name_ar} (إعادة)",
                       name_en=f"{line.name_en} (remake)", qty=line.qty, unit_price=Decimal("0"),
                       line_total=Decimal("0"), note=reason, added_by=ctx.user_id, status="waste", waste_reason=reason)
    order.lines.append(remake)
    waste_value = line.line_total
    order.waste_total += waste_value
    db.flush()
    now = datetime.now(UTC)
    rnd = KitchenRound(order_id=order.id, store_id=order.store_id, round_no=len(order.rounds) + 1,
                       sent_by=ctx.user_id, device_id=ctx.device_id, status="new", sent_at=now, status_at=now)
    order.rounds.append(rnd)
    db.flush()
    remake.kitchen_round_id = rnd.id
    queue_print(db, order, "kitchen", _ticket_text(db, order, rnd.round_no, [remake], "REMAKE / إعادة تحضير"), rnd.id)
    log_event(db, ctx, "order.remake", store_id=order.store_id, entity_type="order", entity_id=order.id,
              after={"line_id": line.id, "item": line.name_en, "reason": reason}, amount=waste_value,
              business_date=order.business_date)
    store = db.get(Store, order.store_id)
    if order.waste_total > store.waste_alert_limit:
        raise_alert(db, store_id=order.store_id, level="medium", type="waste_high",
                    title_ar=f"هدر مرتفع على الطلب #{order.number}: {order.waste_total} درهم",
                    title_en=f"High waste on order #{order.number}: AED {order.waste_total}",
                    data={"order_id": order.id}, group_key=f"waste:{order.id}")
    emit(db, "kitchen.round", order.store_id, {"order_id": order.id, "round_id": rnd.id})
    publish_order(db, order)
    return remake


def reprint(db: Session, ctx: Ctx, order: Order) -> PrintJob:
    require(db, ctx.user, "orders.view", order.store_id)
    order.reprint_count += 1
    lines = [l for l in order.lines if l.status in ("active", "pending_removal") and l.kitchen_round_id]
    job = queue_print(db, order, "reprint", _ticket_text(db, order, len(order.rounds), lines,
                                                         f"REPRINT #{order.reprint_count} / إعادة طباعة"))
    log_event(db, ctx, "order.reprint", store_id=order.store_id, entity_type="order", entity_id=order.id,
              after={"count": order.reprint_count}, business_date=order.business_date)
    if order.reprint_count >= 2:
        raise_alert(db, store_id=order.store_id, level="medium", type="reprint_repeated",
                    title_ar=f"إعادة طباعة متكررة للطلب #{order.number} ({order.reprint_count} مرات)",
                    title_en=f"Repeated reprint of order #{order.number} ({order.reprint_count} times)",
                    data={"order_id": order.id, "by": ctx.user_id}, group_key=f"reprint:{order.id}")
    publish_order(db, order)
    return job
