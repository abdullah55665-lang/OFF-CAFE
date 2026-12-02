"""Drawer movements, expenses, owner/partner withdrawals, shifts (sections 9.2–9.5)."""
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..context import Ctx
from ..deps import require_store_device
from ..enums import MOVEMENT_TYPES
from ..errors import fail
from ..models import BusinessDay, CashMovement, Closing, Shift, Store, Supplier, User
from ..serialize import D, out
from .alerts import raise_alert
from .audit import log_event
from .business_day import get_or_open_day
from .events import emit
from .permissions import has_right, require

PERSON_TYPES = {"wage", "overtime", "advance", "reimbursement"}
EVIDENCE_TYPES = {"supplier_purchase", "operating_expense", "reimbursement"}


def movement_out(m: CashMovement, users: dict | None = None, suppliers: dict | None = None) -> dict:
    users = users or {}
    suppliers = suppliers or {}
    label = MOVEMENT_TYPES.get(m.type, (m.type, m.type, "out"))
    return out({
        "id": m.id, "store_id": m.store_id, "business_date": m.business_date, "type": m.type,
        "type_label": [label[0], label[1]], "direction": m.direction, "payment_method": m.payment_method,
        "amount": m.amount, "description": m.description, "category": m.category, "supplier_id": m.supplier_id,
        "supplier_name": suppliers.get(m.supplier_id), "invoice_no": m.invoice_no, "invoice_date": m.invoice_date,
        "invoice_total": m.invoice_total, "vat_amount": m.vat_amount, "person_user_id": m.person_user_id,
        "person_name": m.person_name or users.get(m.person_user_id), "status": m.status,
        "confirmed_by": m.confirmed_by, "confirmed_at": m.confirmed_at, "photo_file_id": m.photo_file_id,
        "after_count": m.after_count, "created_by": m.created_by, "created_by_name": users.get(m.created_by),
        "created_at": m.created_at, "has_evidence": bool(m.photo_file_id),
    })


def _today_closing(db: Session, day: BusinessDay) -> Closing | None:
    return db.execute(select(Closing).where(Closing.business_day_id == day.id, Closing.status != "superseded")
                      .order_by(Closing.version.desc())).scalars().first()


def record_movement(db: Session, ctx: Ctx, store: Store, data: dict) -> CashMovement:
    from .approvals import request_approval

    require(db, ctx.user, "cash.record", store.id)
    require_store_device(ctx, store.id)
    mtype = data.get("type")
    if mtype not in MOVEMENT_TYPES:
        raise fail(400, "bad_type", "نوع الحركة غير معروف", "Unknown movement type")
    direction = MOVEMENT_TYPES[mtype][2]
    method = data.get("payment_method") or "cash"
    if method not in ("cash", "card", "bank"):
        raise fail(400, "bad_method", "طريقة الدفع غير صحيحة", "Invalid payment method")
    if mtype in ("withdrawal", "pay_in", "advance", "float_adjust") and method != "cash":
        raise fail(400, "cash_only", "هذا النوع نقدي فقط", "This type is cash only")
    amount = D(data.get("amount"))
    if amount <= 0:
        raise fail(400, "bad_amount", "المبلغ غير صحيح", "Invalid amount")
    day = get_or_open_day(db, store)
    m = CashMovement(store_id=store.id, business_day_id=day.id, business_date=day.business_date, type=mtype,
                     direction=direction, payment_method=method, amount=amount,
                     description=(data.get("description") or "").strip() or None, category=data.get("category"),
                     invoice_no=data.get("invoice_no"), photo_file_id=data.get("photo_file_id"),
                     created_by=ctx.user_id, device_id=ctx.device_id, status="recorded")
    if data.get("invoice_date"):
        m.invoice_date = date.fromisoformat(str(data["invoice_date"]))
    if data.get("invoice_total") not in (None, ""):
        m.invoice_total = D(data["invoice_total"])
    if data.get("vat_amount") not in (None, ""):
        m.vat_amount = D(data["vat_amount"])

    if mtype in ("supplier_purchase", "supplier_payment"):
        sid = data.get("supplier_id")
        if not sid and data.get("supplier_name"):
            name = data["supplier_name"].strip()
            sup = db.execute(select(Supplier).where(Supplier.name == name)).scalar_one_or_none()
            if sup is None:
                sup = Supplier(name=name, trn=data.get("supplier_trn"))
                db.add(sup)
                db.flush()
            sid = sup.id
        if not sid:
            raise fail(400, "supplier_required", "اختر المورد أو اكتب اسمه", "Choose or type the supplier")
        m.supplier_id = sid
        if m.invoice_no:
            dup = db.execute(select(CashMovement).where(CashMovement.supplier_id == sid,
                                                        CashMovement.invoice_no == m.invoice_no)).scalars().first()
            if dup is not None:
                raise_alert(db, store_id=store.id, level="medium", type="duplicate_invoice",
                            title_ar=f"رقم فاتورة مكرر من نفس المورد: {m.invoice_no}",
                            title_en=f"Duplicate invoice number from the same supplier: {m.invoice_no}",
                            data={"movement_id": dup.id})

    if mtype in PERSON_TYPES:
        if data.get("person_user_id"):
            person = db.get(User, int(data["person_user_id"]))
            if person is None:
                raise fail(404, "person_not_found", "الموظف غير موجود", "Employee not found")
            m.person_user_id = person.id
        m.person_name = (data.get("person_name") or "").strip() or None
        if not m.person_user_id and not m.person_name:
            raise fail(400, "person_required", "حدد الموظف أو الشخص", "Choose the employee or person")

    needs_approval = False
    if mtype == "withdrawal":
        partner_id = data.get("person_user_id") or data.get("partner_user_id")
        partner = db.get(User, int(partner_id)) if partner_id else None
        if partner is None or not (partner.is_partner or partner.is_master):
            raise fail(400, "partner_required", "اختر الشريك الذي سحب المبلغ", "Choose the partner who took the cash")
        m.person_user_id = partner.id
        m.status = "confirmed" if partner.id == ctx.user_id else "unconfirmed"
        if m.status == "confirmed":
            m.confirmed_by, m.confirmed_at = ctx.user_id, datetime.now(UTC)
    elif mtype in PERSON_TYPES and m.person_user_id == ctx.user_id:
        needs_approval = True  # nobody pays themselves alone
    elif direction == "out" and method == "cash" and amount > store.cashout_limit:
        needs_approval = True
    if needs_approval:
        m.status = "pending_approval"

    closing = _today_closing(db, day)
    if closing is not None and closing.count_submitted_at is not None:
        m.after_count = True
    db.add(m)
    db.flush()
    log_event(db, ctx, "cash.movement", store_id=store.id, entity_type="cash_movement", entity_id=m.id,
              after={"type": mtype, "method": method, "status": m.status, "person": m.person_user_id or m.person_name,
                     "supplier_id": m.supplier_id, "invoice_no": m.invoice_no, "evidence": bool(m.photo_file_id)},
              amount=amount, business_date=day.business_date)
    if needs_approval:
        request_approval(db, ctx, "cashout", store.id, amount=amount, movement_id=m.id,
                         reason_text=f"{MOVEMENT_TYPES[mtype][0]}: {m.description or m.person_name or ''}",
                         level="high")
    if mtype == "withdrawal" and m.status == "unconfirmed":
        partner = db.get(User, m.person_user_id)
        raise_alert(db, store_id=store.id, level="high", type="withdrawal_unconfirmed",
                    title_ar=f"سحب باسم {partner.full_name} بقيمة {amount} درهم بانتظار تأكيده",
                    title_en=f"Withdrawal of AED {amount} in the name of {partner.full_name} awaits confirmation",
                    data={"movement_id": m.id, "partner_user_id": partner.id})
    if m.after_count:
        raise_alert(db, store_id=store.id, level="medium", type="cashout_after_count",
                    title_ar=f"تسجيل صرف بعد عدّ الدرج: {amount} درهم", title_en=f"Cash-out entered after the count: AED {amount}",
                    data={"movement_id": m.id})
    if mtype == "overtime" and m.person_user_id:
        worked = db.execute(select(Shift.id).where(Shift.user_id == m.person_user_id,
                                                   Shift.business_day_id == day.id)).first()
        if not worked:
            raise_alert(db, store_id=store.id, level="high", type="overtime_no_attendance",
                        title_ar=f"صرف أوفر تايم {amount} درهم بدون حضور مسجل لنفس اليوم",
                        title_en=f"Overtime of AED {amount} paid without attendance that day",
                        data={"movement_id": m.id, "user_id": m.person_user_id})
    emit(db, "cash.movement", store.id, movement_out(m))
    return m


def confirm_withdrawal(db: Session, ctx: Ctx, movement_id: int, secret: str | None) -> CashMovement:
    from ..api.auth import verify_step_up

    m = db.get(CashMovement, movement_id)
    if m is None or m.type != "withdrawal":
        raise fail(404, "not_found", "السحب غير موجود", "Withdrawal not found")
    if m.status != "unconfirmed":
        raise fail(409, "already", "تم تأكيد هذا السحب مسبقاً", "Already confirmed")
    is_self = m.person_user_id == ctx.user_id
    if not is_self and not has_right(db, ctx.user, "confirm.withdrawal_other", m.store_id, m.amount):
        raise fail(403, "not_yours", "فقط الشريك نفسه يؤكد سحبه", "Only the partner can confirm their own withdrawal")
    if not verify_step_up(ctx.user, secret):
        raise fail(401, "step_up_failed", "أدخل رقمك السري أو كلمة المرور للتأكيد", "Enter your PIN or password to confirm")
    m.status = "confirmed"
    m.confirmed_by = ctx.user_id
    m.confirmed_at = datetime.now(UTC)
    log_event(db, ctx, "cash.withdrawal_confirmed", store_id=m.store_id, entity_type="cash_movement", entity_id=m.id,
              amount=m.amount, business_date=m.business_date)
    emit(db, "cash.movement", m.store_id, movement_out(m))
    return m


def open_shift(db: Session, ctx: Ctx, store: Store) -> Shift:
    require(db, ctx.user, "pos.sell", store.id)
    require_store_device(ctx, store.id)
    existing = db.execute(select(Shift).where(Shift.user_id == ctx.user_id, Shift.store_id == store.id,
                                              Shift.status == "open")).scalars().first()
    if existing is not None:
        return existing
    day = get_or_open_day(db, store)
    sh = Shift(store_id=store.id, business_day_id=day.id, user_id=ctx.user_id, device_id=ctx.device_id,
               opened_at=datetime.now(UTC), status="open")
    db.add(sh)
    db.flush()
    log_event(db, ctx, "shift.opened", store_id=store.id, entity_type="shift", entity_id=sh.id,
              business_date=day.business_date)
    emit(db, "shift.changed", store.id, {"shift_id": sh.id, "user_id": ctx.user_id, "status": "open"})
    return sh


def close_shift(db: Session, ctx: Ctx, shift_id: int, handover_to: int | None = None,
                handover_count: Decimal | None = None) -> Shift:
    sh = db.get(Shift, shift_id)
    if sh is None or sh.status != "open":
        raise fail(404, "shift_not_found", "الوردية غير موجودة أو مغلقة", "Shift not found or already closed")
    if sh.user_id != ctx.user_id and not has_right(db, ctx.user, "closing.review", sh.store_id):
        raise fail(403, "not_your_shift", "لا يمكنك إغلاق وردية شخص آخر", "You cannot close another person's shift")
    sh.status = "closed"
    sh.closed_at = datetime.now(UTC)
    sh.handover_to = handover_to
    sh.handover_count = D(handover_count) if handover_count is not None else None
    log_event(db, ctx, "shift.closed", store_id=sh.store_id, entity_type="shift", entity_id=sh.id,
              after={"handover_to": handover_to, "handover_count": sh.handover_count})
    emit(db, "shift.changed", sh.store_id, {"shift_id": sh.id, "user_id": sh.user_id, "status": "closed"})
    return sh
