"""Orders, kitchen and printing."""
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..context import Ctx
from ..db import get_db
from ..deps import get_ctx, require_user
from ..errors import fail
from ..models import AuditEvent, KitchenRound, Order, PrintJob, Receipt, Store
from ..serialize import order_out, out, qty_str
from ..services import orders as svc
from ..services.audit import log_event
from ..services.business_day import current_day
from ..services.events import emit
from ..services.permissions import require, user_store_ids

router = APIRouter(prefix="/api", tags=["pos"])


def _store(db: Session, store_id: int) -> Store:
    s = db.get(Store, store_id)
    if s is None or not s.active:
        raise fail(404, "store_not_found", "المطعم غير موجود", "Store not found")
    return s


def _order(db: Session, ctx: Ctx, order_id: str, lock: bool = True) -> Order:
    o = svc.load_order(db, order_id, lock=lock)
    require(db, ctx.user, "orders.view", o.store_id)
    return o


class LineIn(BaseModel):
    item_id: int
    qty: str = "1"
    note: str | None = None


class OrderIn(BaseModel):
    store_id: int
    source: str = "in_store"
    dining: str | None = None
    car_plate: str | None = None
    car_desc: str | None = None
    external_order_id: str | None = None
    customer_name: str | None = None
    notes: str | None = None
    lines: list[LineIn] = []
    send_to_kitchen: bool = False


@router.post("/orders")
def create_order(body: OrderIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    store = _store(db, body.store_id)
    order = svc.create_order(db, ctx, store, source=body.source, dining=body.dining, car_plate=body.car_plate,
                             car_desc=body.car_desc, external_order_id=body.external_order_id,
                             customer_name=body.customer_name, notes=body.notes,
                             lines=[l.model_dump() for l in body.lines])
    if body.send_to_kitchen and order.lines:
        svc.send_to_kitchen(db, ctx, order)
    db.commit()
    return order_out(order, svc.users_map(db))


@router.get("/orders")
def list_orders(store_id: int | None = None, status: str | None = None, business_date: date | None = None,
                q: str | None = None, source: str | None = None, open_only: bool = False,
                limit: int = Query(100, le=500), ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    ids = [s for s in user_store_ids(db, ctx.user) if store_id in (None, s)]
    ids = [s for s in ids if _can_view(db, ctx, s)]
    query = select(Order).where(Order.store_id.in_(ids))
    if business_date:
        query = query.where(Order.business_date == business_date)
    elif not q:
        days = []
        for sid in ids:
            d = current_day(db, db.get(Store, sid))
            if d:
                days.append(d.id)
        if open_only:
            query = query.where(Order.status.in_(("draft", "in_kitchen")))
        else:
            since = datetime.now(UTC) - timedelta(hours=36)
            query = query.where(or_(Order.business_day_id.in_(days or [-1]), Order.created_at >= since))
    if status:
        query = query.where(Order.status == status)
    if source:
        query = query.where(Order.source == source)
    if q:
        like = f"%{q.strip()}%"
        rec_orders = select(Receipt.order_id).where(Receipt.receipt_number.ilike(like))
        conds = [Order.car_plate.ilike(like), Order.external_order_id.ilike(like), Order.id.in_(rec_orders)]
        if q.strip().isdigit():
            conds.append(Order.number == int(q.strip()))
        query = query.where(or_(*conds))
    orders = db.execute(query.order_by(Order.created_at.desc()).limit(limit)).scalars().all()
    users = svc.users_map(db)
    rec = {r.order_id: r.receipt_number for r in db.execute(
        select(Receipt).where(Receipt.order_id.in_([o.id for o in orders]), Receipt.kind == "sale")).scalars()}
    result = []
    for o in orders:
        d = order_out(o, users)
        d["receipt_number"] = rec.get(o.id)
        result.append(d)
    return result


def _can_view(db: Session, ctx: Ctx, store_id: int) -> bool:
    from ..services.permissions import has_right

    return has_right(db, ctx.user, "orders.view", store_id)


@router.get("/orders/{order_id}")
def get_order(order_id: str, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id, lock=False)
    d = order_out(o, svc.users_map(db))
    d["receipts"] = out([{"receipt_number": r.receipt_number, "kind": r.kind, "total": r.total, "vat": r.vat,
                          "issued_at": r.issued_at} for r in db.execute(
        select(Receipt).where(Receipt.order_id == o.id).order_by(Receipt.receipt_no)).scalars()])
    from ..models import Approval

    appr_ids = [str(a) for a in db.execute(select(Approval.id).where(Approval.order_id == o.id)).scalars()]
    events = db.execute(select(AuditEvent).where(or_(
        AuditEvent.entity_id == o.id,
        (AuditEvent.entity_type == "approval") & AuditEvent.entity_id.in_(appr_ids or ["-"]))
    ).order_by(AuditEvent.id)).scalars()
    d["timeline"] = out([{"id": e.id, "type": e.event_type, "actor": e.actor_name, "device_id": e.device_id,
                          "at": e.ts_utc, "after": e.after, "before": e.before, "amount": e.amount,
                          "reason": e.reason, "approval_id": e.approval_id} for e in events])
    from ..services.approvals import approval_out

    users = svc.users_map(db)
    d["approvals"] = [approval_out(db, a, users) for a in db.execute(
        select(Approval).where(Approval.order_id == o.id).order_by(Approval.id)).scalars()]
    d["print_jobs"] = out([{"id": j.id, "kind": j.kind, "status": j.status, "created_at": j.created_at,
                            "sent_at": j.sent_at, "error": j.error} for j in db.execute(
        select(PrintJob).where(PrintJob.order_id == o.id).order_by(PrintJob.id)).scalars()])
    return d


@router.post("/orders/{order_id}/lines")
def add_line(order_id: str, body: LineIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    svc.add_line(db, ctx, o, body.item_id, body.qty, body.note)
    db.commit()
    return order_out(o, svc.users_map(db))


class ReasonIn(BaseModel):
    reason: str | None = None


@router.post("/orders/{order_id}/lines/{line_id}/remove")
def remove_line(order_id: str, line_id: int, body: ReasonIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    result = svc.remove_line(db, ctx, o, line_id, body.reason)
    db.commit()
    return {"result": result, "order": order_out(o, svc.users_map(db))}


@router.post("/orders/{order_id}/lines/{line_id}/remake")
def remake(order_id: str, line_id: int, body: ReasonIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    svc.remake_line(db, ctx, o, line_id, body.reason or "")
    db.commit()
    return order_out(o, svc.users_map(db))


@router.post("/orders/{order_id}/kitchen")
def to_kitchen(order_id: str, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    svc.send_to_kitchen(db, ctx, o)
    db.commit()
    return order_out(o, svc.users_map(db))


class DiscountIn(BaseModel):
    amount: str
    reason: str | None = None


@router.post("/orders/{order_id}/discount")
def discount(order_id: str, body: DiscountIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    result = svc.set_discount(db, ctx, o, body.amount, body.reason)
    db.commit()
    return {"result": result, "order": order_out(o, svc.users_map(db))}


class AllocationIn(BaseModel):
    method: str
    amount: str
    terminal_id: int | None = None
    reference: str | None = None


class PayIn(BaseModel):
    allocations: list[AllocationIn]
    idempotency_key: str = Field(min_length=8, max_length=64)


@router.post("/orders/{order_id}/pay")
def pay(order_id: str, body: PayIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    o, rec = svc.pay(db, ctx, o, [a.model_dump() for a in body.allocations], body.idempotency_key)
    db.commit()
    d = order_out(o, svc.users_map(db))
    d["receipt"] = out({"receipt_number": rec.receipt_number, "total": rec.total, "vat": rec.vat,
                        "issued_at": rec.issued_at}) if rec else None
    return d


class ConsumptionIn(BaseModel):
    beneficiary_id: int
    type: str = Field(default="employee_meal", pattern="^(employee_meal|management|complimentary|pay_later)$")
    note: str | None = None


@router.post("/orders/{order_id}/consumption")
def consumption(order_id: str, body: ConsumptionIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    result = svc.settle_consumption(db, ctx, o, body.beneficiary_id, body.type, body.note)
    db.commit()
    return {"result": result, "order": order_out(o, svc.users_map(db))}


@router.post("/orders/{order_id}/cancel")
def cancel(order_id: str, body: ReasonIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    result = svc.request_cancel(db, ctx, o, body.reason)
    db.commit()
    return {"result": result, "order": order_out(o, svc.users_map(db))}


class RefundIn(BaseModel):
    amount: str
    method: str | None = None
    reason: str | None = None


@router.post("/orders/{order_id}/refund")
def refund(order_id: str, body: RefundIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    result = svc.request_refund(db, ctx, o, body.amount, body.method, body.reason)
    db.commit()
    return {"result": result, "order": order_out(o, svc.users_map(db))}


class PaymentChangeIn(BaseModel):
    payment_id: int
    new_method: str
    terminal_id: int | None = None
    reason: str | None = None


@router.post("/orders/{order_id}/payment-change")
def payment_change(order_id: str, body: PaymentChangeIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    result = svc.request_payment_change(db, ctx, o, body.payment_id, body.new_method, body.terminal_id, body.reason)
    db.commit()
    return {"result": result, "order": order_out(o, svc.users_map(db))}


@router.post("/orders/{order_id}/reprint")
def reprint(order_id: str, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    o = _order(db, ctx, order_id)
    svc.reprint(db, ctx, o)
    db.commit()
    return order_out(o, svc.users_map(db))


# --- Kitchen display ---------------------------------------------------------------

@router.get("/kitchen")
def kitchen(store_id: int, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    require(db, ctx.user, "kitchen.view", store_id)
    since = datetime.now(UTC) - timedelta(hours=14)
    rounds = db.execute(select(KitchenRound).where(
        KitchenRound.store_id == store_id, KitchenRound.sent_at >= since,
        or_(KitchenRound.status.in_(("new", "preparing", "ready")),
            KitchenRound.status_at >= datetime.now(UTC) - timedelta(minutes=20)))
        .order_by(KitchenRound.sent_at)).scalars().all()
    users = svc.users_map(db)
    result = []
    for r in rounds:
        o = r.order
        result.append(out({
            "round_id": r.id, "round_no": r.round_no, "status": r.status, "sent_at": r.sent_at,
            "status_at": r.status_at, "order_id": o.id, "order_number": o.number, "source": o.source,
            "car_plate": o.car_plate, "car_desc": o.car_desc, "external_order_id": o.external_order_id,
            "order_status": o.status, "sent_by": users.get(r.sent_by),
            "lines": [{"name_ar": l.name_ar, "name_en": l.name_en, "qty": qty_str(l.qty), "note": l.note,
                       "status": l.status} for l in o.lines if l.kitchen_round_id == r.id],
        }))
    return result


class KitchenStatusIn(BaseModel):
    status: str


@router.post("/kitchen/rounds/{round_id}/status")
def kitchen_status(round_id: int, body: KitchenStatusIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    svc.set_kitchen_status(db, ctx, round_id, body.status)
    db.commit()
    return {"ok": True}


# --- Print bridge (small service on the restaurant LAN) --------------------------------

def _bridge(ctx: Ctx) -> int:
    d = ctx.device
    if d is None or d.kind != "print_bridge" or d.status != "approved":
        raise fail(403, "bridge_only", "هذا المسار لجهاز الطباعة فقط", "Print bridge only")
    return d.store_id


@router.get("/print/jobs")
def print_jobs(ctx: Ctx = Depends(get_ctx), db: Session = Depends(get_db)):
    store_id = _bridge(ctx)
    jobs = db.execute(select(PrintJob).where(PrintJob.store_id == store_id, PrintJob.status.in_(("queued", "failed")),
                                             PrintJob.attempts < 5).order_by(PrintJob.id).limit(20)).scalars().all()
    return [{"id": j.id, "kind": j.kind, "station": j.station, "payload": j.payload} for j in jobs]


class PrintAckIn(BaseModel):
    ok: bool
    error: str | None = None


@router.post("/print/jobs/{job_id}/ack")
def print_ack(job_id: int, body: PrintAckIn,
              ctx: Ctx = Depends(get_ctx),
              db: Session = Depends(get_db)):
    store_id = _bridge(ctx)
    j = db.get(PrintJob, job_id)
    if j is None or j.store_id != store_id:
        raise fail(404, "not_found", "غير موجود", "Not found")
    j.attempts += 1
    if body.ok:
        j.status, j.sent_at, j.error = "sent_to_printer", datetime.now(UTC), None
    else:
        j.status, j.error = "failed", (body.error or "")[:255]
        if j.attempts >= 3:
            from ..services.alerts import raise_alert

            raise_alert(db, store_id=store_id, level="operational", type="print_failed",
                        title_ar="فشل الطباعة في المطبخ", title_en="Kitchen printing failed",
                        body_ar=j.error, data={"job_id": j.id, "order_id": j.order_id}, group_key=f"print_fail:{store_id}")
    log_event(db, ctx, "print.ack", store_id=store_id, entity_type="print_job", entity_id=j.id,
              after={"status": j.status, "error": j.error})
    emit(db, "print.status", store_id, {"id": j.id, "order_id": j.order_id, "status": j.status})
    db.commit()
    return {"ok": True}
