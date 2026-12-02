"""Approval workflow (D-1, D-9, POS-10..12).

Rules enforced here, server-side:
- the approver holds the exact right, for that store, within the amount limit, not expired;
- nobody approves their own request;
- approvals come only from the approver's own registered personal device (never the requesting device);
- step-up: the approver re-enters their PIN or password for every decision.
"""
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import Ctx
from ..enums import APPROVAL_TYPES, ORDER_SOURCES
from ..errors import fail
from ..models import Approval, CashMovement, Closing, ConsumptionEntry, Order, Payment, Store, User
from ..serialize import D, out
from .alerts import raise_alert
from .audit import log_event
from .events import emit
from .permissions import approvers_for, has_right

TYPE_LABELS = {
    "cancel_order": ("إلغاء طلب بعد طباعة المطبخ", "Cancel order after kitchen print"),
    "remove_line": ("حذف صنف بعد طباعة المطبخ", "Remove item after kitchen print"),
    "refund": ("مرتجع", "Refund"),
    "cancel_paid": ("إلغاء فاتورة مدفوعة", "Cancel a paid receipt"),
    "discount": ("خصم", "Discount"),
    "payment_change": ("تغيير طريقة الدفع", "Payment method change"),
    "consumption": ("استهلاك فوق المسموح", "Consumption above allowance"),
    "cashout": ("صرف من الدرج فوق الحد", "Cash-out above limit"),
    "shortage": ("اعتماد عجز", "Clear a cash shortage"),
}
CRITICAL_TYPES = {"cancel_order", "remove_line", "refund", "cancel_paid", "payment_change", "shortage"}


def approval_out(db: Session, a: Approval, users: dict | None = None) -> dict:
    users = users or {}
    order = db.get(Order, a.order_id) if a.order_id else None
    return out({
        "id": a.id, "store_id": a.store_id, "type": a.type, "type_label": TYPE_LABELS.get(a.type), "status": a.status,
        "order_id": a.order_id, "order_number": order.number if order else None,
        "order_source": order.source if order else None, "car_plate": order.car_plate if order else None,
        "line_id": a.line_id, "movement_id": a.movement_id, "closing_id": a.closing_id,
        "consumption_id": a.consumption_id, "amount": a.amount, "reason_code": a.reason_code,
        "reason_text": a.reason_text, "payload": a.payload, "requested_by": a.requested_by,
        "requested_by_name": users.get(a.requested_by), "requested_device_id": a.requested_device_id,
        "requested_at": a.requested_at, "decided_by": a.decided_by, "decided_by_name": users.get(a.decided_by),
        "decided_at": a.decided_at, "decision_note": a.decision_note,
        "minutes_since_kitchen": (
            int((a.requested_at - order.first_kitchen_at).total_seconds() // 60)
            if order and order.first_kitchen_at and a.requested_at else None),
    })


def request_approval(db: Session, ctx: Ctx, type: str, store_id: int, *, amount: Decimal = Decimal("0"),
                     order: Order | None = None, line_id: int | None = None, movement_id: int | None = None,
                     closing_id: int | None = None, consumption_id: int | None = None,
                     reason_code: str | None = None, reason_text: str | None = None, payload: dict | None = None,
                     level: str | None = None) -> Approval:
    if type not in APPROVAL_TYPES:
        raise ValueError(type)
    appr = Approval(store_id=store_id, type=type, order_id=order.id if order else None, line_id=line_id,
                    movement_id=movement_id, closing_id=closing_id, consumption_id=consumption_id,
                    amount=D(amount), reason_code=reason_code, reason_text=reason_text, payload=payload or {},
                    requested_by=ctx.user_id, requested_device_id=ctx.device_id,
                    requested_at=datetime.now(UTC))
    db.add(appr)
    db.flush()
    log_event(db, ctx, "approval.requested", store_id=store_id, entity_type="approval", entity_id=appr.id,
              after={"type": type, "order_id": appr.order_id, "line_id": line_id, "reason": reason_text},
              amount=appr.amount, approval_id=appr.id, business_date=order.business_date if order else None)
    label = TYPE_LABELS[type]
    who = ctx.user.full_name if ctx.user else "SYSTEM"
    order_part_ar = f" — طلب #{order.number}" if order else ""
    order_part_en = f" — order #{order.number}" if order else ""
    car = f" — سيارة {order.car_plate}" if order and order.car_plate else ""
    src = f" — {ORDER_SOURCES[order.source][0]}" if order else ""
    raise_alert(
        db, store_id=store_id, level=level or ("critical" if type in CRITICAL_TYPES else "high"),
        type=f"approval_{type}",
        title_ar=f"طلب موافقة: {label[0]}{order_part_ar} — {appr.amount} درهم",
        title_en=f"Approval needed: {label[1]}{order_part_en} — AED {appr.amount}",
        body_ar=f"الموظف: {who}{src}{car}\nالسبب: {reason_text or '-'}",
        body_en=f"Employee: {who}\nReason: {reason_text or '-'}",
        data={"approval_id": appr.id, "order_id": appr.order_id},
    )
    users = dict(db.execute(select(User.id, User.full_name)).all())
    emit(db, "approval.created", store_id, approval_out(db, appr, users))
    return appr


def _right_for(appr: Approval) -> str:
    return APPROVAL_TYPES[appr.type]


def can_decide(db: Session, user: User, appr: Approval) -> bool:
    return user.id != appr.requested_by and has_right(db, user, _right_for(appr), appr.store_id, appr.amount)


def decide(db: Session, ctx: Ctx, approval_id: int, approve: bool, note: str | None, secret: str | None) -> Approval:
    from ..api.auth import verify_step_up

    appr = db.execute(select(Approval).where(Approval.id == approval_id).with_for_update()).scalar_one_or_none()
    if appr is None:
        raise fail(404, "approval_not_found", "طلب الموافقة غير موجود", "Approval not found")
    if appr.status != "pending":
        raise fail(409, "already_decided", "تم اتخاذ قرار في هذا الطلب مسبقاً", "This request was already decided")
    user = ctx.user
    if user.id == appr.requested_by:
        raise fail(403, "own_request", "لا يمكنك الموافقة على طلبك أنت", "You cannot approve your own request")
    if not has_right(db, user, _right_for(appr), appr.store_id, appr.amount):
        raise fail(403, "no_approval_right", "ليس لديك صلاحية الموافقة على هذا الطلب أو هذا المبلغ",
                   "You do not hold the right to approve this request or this amount")
    dev = ctx.device
    if dev is None or dev.status != "approved" or dev.kind != "personal" or dev.owner_user_id != user.id:
        raise fail(403, "personal_device_required", "الموافقة فقط من جهازك الشخصي المعتمد",
                   "Approvals are only accepted from your own approved personal device")
    if appr.requested_device_id is not None and dev.id == appr.requested_device_id:
        raise fail(403, "same_device", "لا يمكن الموافقة من نفس الجهاز الذي أرسل الطلب",
                   "Cannot approve on the device that raised the request")
    if not verify_step_up(user, secret):
        raise fail(401, "step_up_failed", "أدخل رقمك السري أو كلمة المرور لتأكيد القرار",
                   "Enter your PIN or password to confirm the decision")
    appr.status = "approved" if approve else "denied"
    appr.decided_by = user.id
    appr.decided_device_id = dev.id
    appr.decided_at = datetime.now(UTC)
    appr.decision_note = note
    if approve:
        _apply(db, ctx, appr)
    else:
        _deny(db, ctx, appr)
    log_event(db, ctx, "approval.decided", store_id=appr.store_id, entity_type="approval", entity_id=appr.id,
              after={"type": appr.type, "decision": appr.status, "note": note, "order_id": appr.order_id},
              amount=appr.amount, approval_id=appr.id)
    users = dict(db.execute(select(User.id, User.full_name)).all())
    emit(db, "approval.decided", appr.store_id, approval_out(db, appr, users))
    return appr


def _refresh_pending(order: Order, db: Session) -> None:
    from .orders import recalc

    recalc(order)
    other = db.execute(select(Approval.id).where(Approval.order_id == order.id, Approval.status == "pending")).first()
    order.pending_approval = bool(other) or order.pending_approval


def _apply(db: Session, ctx: Ctx, appr: Approval) -> None:
    from .orders import _ticket_text, next_receipt, publish_order, queue_print, recalc

    now = datetime.now(UTC)
    order = db.get(Order, appr.order_id) if appr.order_id else None
    store = db.get(Store, appr.store_id)
    if appr.type == "remove_line":
        line = next(l for l in order.lines if l.id == appr.line_id)
        line.status, line.removed_by, line.removed_at = "removed", ctx.user_id, now
        recalc(order)
        queue_print(db, order, "change", _ticket_text(db, order, len(order.rounds), [line], "REMOVED / ملغي"))
        _refresh_pending(order, db)
    elif appr.type == "cancel_order":
        removed = [l for l in order.lines if l.status in ("active", "pending_removal")]
        for l in removed:
            l.status, l.removed_by, l.removed_at = "removed", ctx.user_id, now
        for r in order.rounds:
            if r.status not in ("done",):
                r.status, r.status_at = "cancelled", now
        order.status, order.cancelled_at = "cancelled", now
        recalc(order)
        order.pending_approval = False
        queue_print(db, order, "cancel", _ticket_text(db, order, len(order.rounds), removed, "CANCELLED / ملغي"))
    elif appr.type in ("cancel_paid", "refund"):
        remaining = order.paid_total - order.refunded_total
        amount = remaining if appr.type == "cancel_paid" else D(appr.payload.get("amount"))
        amount = min(amount, remaining)
        _refund(db, ctx, order, amount, appr.payload.get("method"), appr)
        order.refunded_total += amount
        if order.refunded_total >= order.paid_total:
            order.status = "refunded"
            order.cancelled_at = now
            for r in order.rounds:
                if r.status not in ("done", "cancelled"):
                    r.status, r.status_at = "cancelled", now
        next_receipt(db, store, order, "refund", -amount, ctx)
        order.pending_approval = False
    elif appr.type == "discount":
        order.discount = D(appr.payload.get("discount"))
        recalc(order)
        _refresh_pending(order, db)
        order.pending_approval = any(l.status == "pending_removal" for l in order.lines)
    elif appr.type == "payment_change":
        orig = db.get(Payment, appr.payload["payment_id"])
        db.add(Payment(order_id=order.id, store_id=order.store_id, business_day_id=orig.business_day_id,
                       business_date=orig.business_date, kind="reversal", method=orig.method, amount=-orig.amount,
                       terminal_id=orig.terminal_id, platform=orig.platform,
                       idempotency_key=f"appr{appr.id}:rev", approval_id=appr.id, created_by=ctx.user_id,
                       device_id=ctx.device_id))
        db.add(Payment(order_id=order.id, store_id=order.store_id, business_day_id=orig.business_day_id,
                       business_date=orig.business_date, kind="payment", method=appr.payload["new_method"],
                       amount=orig.amount, terminal_id=appr.payload.get("terminal_id"),
                       idempotency_key=f"appr{appr.id}:new", approval_id=appr.id, created_by=ctx.user_id,
                       device_id=ctx.device_id))
        order.pending_approval = False
    elif appr.type == "consumption":
        entry = db.get(ConsumptionEntry, appr.consumption_id)
        entry.status = "approved"
    elif appr.type == "cashout":
        mv = db.get(CashMovement, appr.movement_id)
        mv.status = "recorded"
    elif appr.type == "shortage":
        closing = db.get(Closing, appr.closing_id)
        closing.status = "acknowledged"
        closing.acknowledged_by = ctx.user_id
        closing.acknowledged_at = now
        closing.ack_note = appr.decision_note
    db.flush()
    if order is not None:
        publish_order(db, order)


def _refund(db: Session, ctx: Ctx, order: Order, amount: Decimal, method: str | None, appr: Approval) -> None:
    """Refund in the method(s) originally paid, newest payment first, unless a method is given."""
    payments = [p for p in order.payments if p.kind == "payment"]
    left = amount
    i = 0
    for p in sorted(payments, key=lambda p: p.id, reverse=True):
        if left <= 0:
            break
        if method and p.method != method:
            continue
        part = min(left, p.amount)
        db.add(Payment(order_id=order.id, store_id=order.store_id, business_day_id=order.business_day_id,
                       business_date=order.business_date, kind="refund", method=p.method, amount=-part,
                       terminal_id=p.terminal_id, platform=p.platform, idempotency_key=f"appr{appr.id}:ref{i}",
                       approval_id=appr.id, created_by=ctx.user_id, device_id=ctx.device_id))
        left -= part
        i += 1
    if left > 0:
        # Requested method did not cover it; refund the rest in cash and say so in the audit log.
        db.add(Payment(order_id=order.id, store_id=order.store_id, business_day_id=order.business_day_id,
                       business_date=order.business_date, kind="refund", method="cash", amount=-left,
                       idempotency_key=f"appr{appr.id}:ref{i}", approval_id=appr.id, created_by=ctx.user_id,
                       device_id=ctx.device_id))
    db.flush()


def _deny(db: Session, ctx: Ctx, appr: Approval) -> None:
    from .orders import publish_order, recalc

    order = db.get(Order, appr.order_id) if appr.order_id else None
    if appr.type == "remove_line":
        line = next(l for l in order.lines if l.id == appr.line_id)
        line.status = "active"
        recalc(order)
    elif appr.type == "consumption":
        entry = db.get(ConsumptionEntry, appr.consumption_id)
        entry.status = "denied"
        # The food must now be paid for: the order goes back to unpaid.
        order.status = "in_kitchen" if order.rounds else "draft"
        order.beneficiary_id = None
    elif appr.type == "cashout":
        mv = db.get(CashMovement, appr.movement_id)
        mv.status = "denied"
        raise_alert(db, store_id=appr.store_id, level="high", type="cashout_denied",
                    title_ar=f"رفض صرف {mv.amount} درهم — المبلغ سيظهر كعجز إن كان خرج من الدرج",
                    title_en=f"Cash-out of AED {mv.amount} denied — it will show as a shortage if the cash left the drawer",
                    data={"movement_id": mv.id})
    if order is not None:
        recalc(order)
        other = db.execute(select(Approval.id).where(Approval.order_id == order.id, Approval.status == "pending",
                                                     Approval.id != appr.id)).first()
        order.pending_approval = bool(other) or any(l.status == "pending_removal" for l in order.lines)
        publish_order(db, order)
    db.flush()
