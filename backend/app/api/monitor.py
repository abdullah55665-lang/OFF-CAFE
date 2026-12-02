"""Approvals inbox, alerts, owner dashboard, reports, audit log, live stream, Loyverse integration."""
import asyncio
import secrets
import time
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import false, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..context import Ctx
from ..db import get_db, session_factory
from ..deps import require_master, require_user
from ..errors import fail
from ..models import Alert, Approval, AuditEvent, ExtReceipt, User
from ..serialize import out
from ..services import approvals as appr_svc
from ..services import loyverse
from ..services.alerts import alert_dict
from ..services.audit import log_event, verify_all
from ..services.events import bus
from ..services.permissions import has_right, user_store_ids
from ..services.reports import dashboard, money_report, pnl, sales_report

router = APIRouter(prefix="/api", tags=["monitor"])


# --- Approvals ---------------------------------------------------------------------------

@router.get("/approvals")
def list_approvals(status: str = "pending", ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    ids = user_store_ids(db, ctx.user)
    q = select(Approval).where(Approval.store_id.in_(ids))
    if status != "all":
        q = q.where(Approval.status == status)
    rows = db.execute(q.order_by(Approval.id.desc()).limit(200)).scalars().all()
    users = dict(db.execute(select(User.id, User.full_name)).all())
    result = []
    for a in rows:
        can = appr_svc.can_decide(db, ctx.user, a)
        mine = a.requested_by == ctx.user_id
        if not (can or mine or has_right(db, ctx.user, "reports.view", a.store_id)):
            continue
        d = appr_svc.approval_out(db, a, users)
        d["can_decide"] = can and a.status == "pending"
        result.append(d)
    return result


class DecisionIn(BaseModel):
    approve: bool
    note: str | None = None
    secret: str


@router.post("/approvals/{approval_id}/decide")
def decide(approval_id: int, body: DecisionIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    a = appr_svc.decide(db, ctx, approval_id, body.approve, body.note, body.secret)
    db.commit()
    users = dict(db.execute(select(User.id, User.full_name)).all())
    return appr_svc.approval_out(db, a, users)


class BulkDecisionIn(BaseModel):
    ids: list[int]
    approve: bool
    note: str | None = None
    secret: str


@router.post("/approvals/bulk")
def bulk_decide(body: BulkDecisionIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    results = []
    for aid in body.ids:
        try:
            appr_svc.decide(db, ctx, aid, body.approve, body.note, body.secret)
            db.commit()
            results.append({"id": aid, "ok": True})
        except Exception as exc:  # report per item, keep going
            db.rollback()
            detail = getattr(exc, "detail", {"en": str(exc)})
            results.append({"id": aid, "ok": False, "error": detail})
    return results


# --- Alerts ------------------------------------------------------------------------------

@router.get("/alerts")
def list_alerts(level: str | None = None, open_only: bool = True, store_id: int | None = None, limit: int = 200,
                ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    ids = [s for s in user_store_ids(db, ctx.user) if has_right(db, ctx.user, "alerts.view", s)]
    if store_id:
        ids = [s for s in ids if s == store_id]
    q = select(Alert).where(or_(Alert.store_id.in_(ids), Alert.store_id.is_(None) if ctx.user.is_master else false()))
    if level:
        q = q.where(Alert.level == level)
    if open_only:
        q = q.where(Alert.ack_at.is_(None))
    rows = db.execute(q.order_by(Alert.last_at.desc()).limit(min(limit, 500))).scalars()
    return [out(alert_dict(a)) for a in rows]


@router.get("/alerts/{alert_id}")
def get_alert(alert_id: int, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    a = db.get(Alert, alert_id)
    if a is None or (a.store_id and not has_right(db, ctx.user, "alerts.view", a.store_id)) or \
            (a.store_id is None and not ctx.user.is_master):
        raise fail(404, "not_found", "التنبيه غير موجود", "Alert not found")
    return out(alert_dict(a))


class AckIn(BaseModel):
    note: str | None = None


@router.post("/alerts/{alert_id}/ack")
def ack_alert(alert_id: int, body: AckIn, ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    a = db.get(Alert, alert_id)
    if a is None or (a.store_id and not has_right(db, ctx.user, "alerts.view", a.store_id)) or \
            (a.store_id is None and not ctx.user.is_master):
        raise fail(404, "not_found", "التنبيه غير موجود", "Alert not found")
    if a.level == "critical" and not (ctx.user.is_master or has_right(db, ctx.user, "reports.view", a.store_id)):
        raise fail(403, "forbidden", "التنبيهات الحرجة يغلقها المالك أو المدير", "Critical alerts are closed by the owner or a manager")
    a.ack_at = datetime.now(UTC)
    a.ack_by = ctx.user_id
    a.ack_note = body.note
    log_event(db, ctx, "alert.acknowledged", store_id=a.store_id, entity_type="alert", entity_id=a.id, reason=body.note)
    db.commit()
    return out(alert_dict(a))


# --- Dashboard and reports -------------------------------------------------------------------

def _report_stores(db: Session, ctx: Ctx, store_id: int | None) -> list[int]:
    ids = [s for s in user_store_ids(db, ctx.user) if has_right(db, ctx.user, "reports.view", s)]
    if store_id:
        ids = [s for s in ids if s == store_id]
    if not ids:
        raise fail(403, "forbidden", "ليس لديك صلاحية التقارير", "You cannot view reports")
    return ids


@router.get("/dashboard")
def get_dashboard(ctx: Ctx = Depends(require_user), db: Session = Depends(get_db)):
    return dashboard(db, _report_stores(db, ctx, None))


@router.get("/reports/sales")
def report_sales(start: date, end: date, store_id: int | None = None, ctx: Ctx = Depends(require_user),
                 db: Session = Depends(get_db)):
    return sales_report(db, _report_stores(db, ctx, store_id), start, end)


@router.get("/reports/money")
def report_money(start: date, end: date, store_id: int | None = None, ctx: Ctx = Depends(require_user),
                 db: Session = Depends(get_db)):
    return money_report(db, _report_stores(db, ctx, store_id), start, end)


@router.get("/reports/pnl")
def report_pnl(start: date, end: date, store_id: int | None = None, ctx: Ctx = Depends(require_user),
               db: Session = Depends(get_db)):
    return pnl(db, _report_stores(db, ctx, store_id), start, end)


@router.get("/reports/loyverse")
def report_loyverse(start: date, end: date, store_id: int | None = None, ctx: Ctx = Depends(require_user),
                    db: Session = Depends(get_db)):
    """Phase 0 view: refunds, cancellations and sales per device/employee from synced Loyverse receipts."""
    ids = _report_stores(db, ctx, store_id)
    rows = db.execute(select(ExtReceipt).where(or_(ExtReceipt.store_id.in_(ids), ExtReceipt.store_id.is_(None)),
                                               ExtReceipt.business_date >= start,
                                               ExtReceipt.business_date <= end)).scalars().all()
    by_device: dict = {}
    by_employee: dict = {}
    by_day: dict = {}
    events = []
    for r in rows:
        dev = by_device.setdefault(r.device_prefix or "?", {"sales": 0, "refunds": 0, "cancelled": 0, "count": 0})
        emp = by_employee.setdefault(r.employee_name or "?", {"sales": 0, "refunds": 0, "cancelled": 0, "count": 0})
        day = by_day.setdefault(str(r.business_date), {"gross": 0, "refunds": 0, "cancelled": 0, "net": 0})
        amount = float(r.total)
        if r.cancelled_at:
            dev["cancelled"] += amount
            emp["cancelled"] += amount
            day["cancelled"] += amount
            events.append(r)
        elif r.receipt_type == "REFUND":
            dev["refunds"] += amount
            emp["refunds"] += amount
            day["refunds"] += amount
            events.append(r)
        else:
            dev["sales"] += amount
            emp["sales"] += amount
            day["gross"] += float(r.total + r.discount)
            day["net"] += amount
            dev["count"] += 1
            emp["count"] += 1
    for d in by_day.values():
        d["net"] -= d["refunds"]
    return out({
        "by_device": by_device, "by_employee": by_employee, "by_day": dict(sorted(by_day.items())),
        "events": [{"receipt_number": r.receipt_number, "type": "cancelled" if r.cancelled_at else "refund",
                    "total": r.total, "employee": r.employee_name, "device": r.device_prefix, "at": r.receipt_date,
                    "refund_for": r.refund_for, "items": r.line_items} for r in events],
    })


# --- Audit log ----------------------------------------------------------------------------

@router.get("/audit")
def audit_search(store_id: int | None = None, q: str | None = None, event_type: str | None = None,
                 actor_user_id: int | None = None, device_id: int | None = None, start: date | None = None,
                 end: date | None = None, limit: int = 200, ctx: Ctx = Depends(require_user),
                 db: Session = Depends(get_db)):
    ids = [s for s in user_store_ids(db, ctx.user) if has_right(db, ctx.user, "audit.view", s)]
    if not ids and not ctx.user.is_master:
        raise fail(403, "forbidden", "ليس لديك صلاحية سجل التدقيق", "You cannot view the audit log")
    query = select(AuditEvent)
    if not ctx.user.is_master:
        query = query.where(AuditEvent.store_id.in_(ids))
    if store_id:
        query = query.where(AuditEvent.store_id == store_id)
    if event_type:
        query = query.where(AuditEvent.event_type.ilike(f"{event_type}%"))
    if actor_user_id:
        query = query.where(AuditEvent.actor_user_id == actor_user_id)
    if device_id:
        query = query.where(AuditEvent.device_id == device_id)
    if start:
        query = query.where(AuditEvent.ts_utc >= datetime.combine(start, datetime.min.time(), UTC) - timedelta(hours=4))
    if end:
        query = query.where(AuditEvent.ts_utc < datetime.combine(end, datetime.min.time(), UTC) + timedelta(hours=20))
    if q:
        query = query.where(or_(AuditEvent.entity_id.ilike(f"%{q}%"), AuditEvent.reason.ilike(f"%{q}%"),
                                AuditEvent.actor_name.ilike(f"%{q}%")))
    rows = db.execute(query.order_by(AuditEvent.id.desc()).limit(min(limit, 1000))).scalars()
    return [out({"id": e.id, "chain": e.chain, "seq": e.seq, "type": e.event_type, "entity_type": e.entity_type,
                 "entity_id": e.entity_id, "store_id": e.store_id, "actor": e.actor_name, "actor_role": e.actor_role,
                 "device_id": e.device_id, "ip": e.ip, "at": e.ts_utc, "business_date": e.business_date,
                 "before": e.before, "after": e.after, "amount": e.amount, "reason": e.reason,
                 "approval_id": e.approval_id, "hash": e.hash[:16]}) for e in rows]


@router.get("/audit/verify")
def audit_verify(ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    return verify_all(db)


# --- Live stream (SSE) ------------------------------------------------------------------------

_tickets: dict[str, tuple[int, float]] = {}


@router.post("/stream/ticket")
def stream_ticket(ctx: Ctx = Depends(require_user)):
    """EventSource cannot send headers, so it gets a one-time ticket valid for 60 seconds."""
    now = time.time()
    for k, (_, exp) in list(_tickets.items()):
        if exp < now:
            _tickets.pop(k, None)
    t = secrets.token_urlsafe(24)
    _tickets[t] = (ctx.session.id, now + 60)
    return {"ticket": t}


@router.get("/stream")
async def stream(ticket: str, request: Request):
    from ..models import AuthSession

    entry = _tickets.pop(ticket, None)
    if entry is None or entry[1] < time.time():
        raise fail(401, "bad_ticket", "انتهت صلاحية الاتصال المباشر", "Live connection ticket expired")
    with session_factory()() as db:
        sess = db.get(AuthSession, entry[0])
        user = db.get(User, sess.user_id) if sess else None
        if user is None or sess.revoked_at is not None:
            raise fail(401, "session_expired", "انتهت الجلسة", "Session expired")
        store_ids = {s for s in user_store_ids(db, user)
                     if has_right(db, user, "orders.view", s) or has_right(db, user, "kitchen.view", s)}
        see_global = user.is_master
    sub = bus.subscribe(store_ids, see_global)

    async def gen():
        try:
            yield "event: hello\ndata: {}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(sub.queue.get(), timeout=20)
                    yield f"data: {msg}\n\n"
                except TimeoutError:
                    yield ": ping\n\n"
        finally:
            bus.unsubscribe(sub)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --- Loyverse ----------------------------------------------------------------------------------

@router.post("/integrations/loyverse/webhook/{secret}")
async def loyverse_webhook(secret: str, request: Request):
    expected = get_settings().loyverse_webhook_secret
    if not expected or not secrets.compare_digest(secret, expected):
        raise fail(404, "not_found", "غير موجود", "Not found")
    payload = await request.json()
    receipts = payload.get("receipts") or ([payload["receipt"]] if payload.get("receipt") else [])
    with session_factory()() as db:
        for r in receipts:
            loyverse.upsert_receipt(db, r)
        loyverse.check_gaps(db)
        db.commit()
    return {"ok": True, "received": len(receipts)}


class SyncIn(BaseModel):
    days: int | None = None


@router.post("/integrations/loyverse/sync")
def loyverse_sync(body: SyncIn, ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    if not loyverse.configured():
        raise fail(400, "not_configured", "لم يتم إدخال مفتاح Loyverse في إعدادات الخادم",
                   "The Loyverse token is not set on the server")
    return loyverse.sync(db, full_days=min(body.days or 0, 90) or None)


@router.get("/integrations/loyverse/refs")
def loyverse_refs(ctx: Ctx = Depends(require_master), db: Session = Depends(get_db)):
    from ..models import ExtRef

    rows = db.execute(select(ExtRef).where(ExtRef.kind.in_(("store", "employee", "pos_device"))).order_by(ExtRef.kind)).scalars()
    return [{"kind": r.kind, "id": r.ext_id, "name": r.name} for r in rows]
